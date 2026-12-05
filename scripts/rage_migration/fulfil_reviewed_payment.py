"""Fulfil the one reviewed FreeKassa order on a closed operational copy, without replaying a payment."""

import argparse
import asyncio
import hashlib
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, text

from app.database.database import AsyncSessionLocal
from app.database.models import ServerSquad, Subscription, SubscriptionServer, Tariff, Transaction, User
from app.external.remnawave_api import UserStatus
from app.services.remnawave_service import RemnaWaveService
from scripts.rage_migration.panel_only_delivery import public_feed_count
from scripts.rage_migration.plan import Conflict, require


async def fulfil(db, api, step, check_feed=public_feed_count):
    # The origin takes its own entitlement locks. Probe using committed data before locking the owner.
    witnessed = None
    if step == 'confirm':
        async with db.begin():
            detail = (
                await db.execute(
                    text("""SELECT s.remnawave_short_uuid, j.panel_id, s.end_date, j.issued_at
                FROM rage_delivery.reviewed_payment j JOIN subscriptions s ON s.id=j.subscription_id
                WHERE s.status='active'""")
                )
            ).one_or_none()
        if detail:
            native = await api.get_user_by_id(detail.panel_id, enrich_happ_links=False)
            if native and native.expire_at == detail.end_date:
                require(
                    native.vless_uuid
                    and await check_feed(detail.remnawave_short_uuid, expected_vless=native.vless_uuid) > 0,
                    'working public subscription not confirmed',
                )
                witnessed = (native.id, native.short_uuid, native.expire_at)
    async with db.begin():
        await db.execute(text("SELECT pg_advisory_xact_lock(hashtext('rage-reviewed-freekassa'))"))
        closed = await db.scalar(text('SELECT count(*)=1 AND NOT bool_or(runtime_released) FROM rage_import.run'))
        require(closed, 'expected a closed migration')
        fact = (
            (
                await db.execute(
                    text("""SELECT source_key,data::jsonb AS data FROM rage_import.facts
            WHERE kind='review.undelivered_order'""")
                )
            )
            .mappings()
            .one()
        )
        f = fact['data']
        require(
            f['provider'] == 'freekassa'
            and f['amount_minor'] == 24900
            and f['currency'] == 'RUB'
            and f['devices'] == 2
            and f['duration_days'] == 30
            and str(f['order_id']) == fact['source_key']
            and bool(f['event_id']),
            'unexpected paid order',
        )
        owner = await db.scalar(select(User).where(User.id == f['target_user']).with_for_update())
        require(owner and owner.telegram_id and owner.status == 'active', 'paid owner unavailable')
        tariff_id = await db.scalar(
            text("""SELECT (data::jsonb->>'tariff_id')::integer FROM rage_import.facts
            WHERE kind='plan' AND source_key=:key"""),
            {'key': str(f['plan_id'])},
        )
        tariff = await db.get(Tariff, tariff_id)
        require(
            tariff
            and tariff.is_active
            and tariff.name == 'Rage VPN'
            and tariff.traffic_limit_gb == 0
            and len(tariff.allowed_squads or []) == 1,
            'paid tariff changed',
        )
        squad = await db.scalar(
            select(ServerSquad).where(
                ServerSquad.squad_uuid == tariff.allowed_squads[0], ServerSquad.is_available.is_(True)
            )
        )
        require(squad, 'missing paid group')
        ref = hashlib.sha256(fact['source_key'].encode()).hexdigest()
        state = (
            (
                await db.execute(
                    text('SELECT * FROM rage_delivery.reviewed_payment WHERE order_hash=:ref FOR UPDATE'), {'ref': ref}
                )
            )
            .mappings()
            .one_or_none()
        )
        sub = await db.scalar(select(Subscription).where(Subscription.user_id == owner.id))
        tx = await db.scalar(
            select(Transaction).where(
                Transaction.payment_method == 'freekassa', Transaction.external_id == str(f['event_id'])
            )
        )
        if step == 'stage' and not state:
            require(
                sub is None and owner.remnawave_id is None and tx is None, 'prior subscription or transaction exists'
            )
            username = 'rage_paid_' + ref[:16]
            users = await api.find_users_by_telegram_id(owner.telegram_id)
            named = await api.get_user_by_username(username)
            if named:
                require(
                    [u.id for u in users] == [named.id]
                    and named.telegram_id == owner.telegram_id
                    and named.status == UserStatus.DISABLED,
                    'ambiguous interrupted creation',
                )
            else:
                require(not users, 'unlinked panel account already exists')
                initial_end = datetime.now(UTC).replace(microsecond=0) + timedelta(days=30)
                named = await api.create_user(
                    username=username,
                    expire_at=initial_end,
                    status=UserStatus.DISABLED,
                    hwid_device_limit=2,
                    traffic_limit_bytes=0,
                    telegram_id=owner.telegram_id,
                    active_internal_squads=tariff.allowed_squads,
                )
            require(
                named
                and named.status == UserStatus.DISABLED
                and named.telegram_id == owner.telegram_id
                and named.username == username
                and named.hwid_device_limit == 2
                and named.traffic_limit_bytes == 0
                and {v['uuid'] for v in named.active_internal_squads} == set(tariff.allowed_squads),
                'staged paid account not confirmed',
            )
            owner.remnawave_id = named.id
            sub = Subscription(
                user_id=owner.id,
                tariff_id=tariff.id,
                remnawave_id=named.id,
                remnawave_short_uuid=named.short_uuid,
                remnawave_short_id='r' + format(owner.id, 'x'),
                subscription_url='https://sub.vpnrage.ru/api/sub/' + named.short_uuid,
                status='pending',
                end_date=named.expire_at,
                is_trial=False,
                device_limit=2,
                traffic_limit_gb=0,
                connected_squads=list(tariff.allowed_squads),
                autopay_enabled=False,
            )
            db.add(sub)
            await db.flush()
            db.add(SubscriptionServer(subscription_id=sub.id, server_squad_id=squad.id, paid_price_kopeks=0))
            await db.execute(
                text("""INSERT INTO rage_delivery.reviewed_payment(order_hash,user_id,subscription_id,panel_id)
                VALUES(:ref,:uid,:sid,:pid)"""),
                {'ref': ref, 'uid': owner.id, 'sid': sub.id, 'pid': named.id},
            )
            return 'staged'
        require(
            state
            and sub
            and state['user_id'] == owner.id
            and state['subscription_id'] == sub.id
            and state['panel_id'] == sub.remnawave_id == owner.remnawave_id,
            'staged order mismatch',
        )
        p = await api.get_user_by_id(state['panel_id'], enrich_happ_links=False)
        require(
            p
            and p.id == state['panel_id']
            and p.telegram_id == owner.telegram_id
            and p.short_uuid == sub.remnawave_short_uuid
            and p.hwid_device_limit == 2
            and p.traffic_limit_bytes == 0
            and {v['uuid'] for v in p.active_internal_squads} == set(tariff.allowed_squads),
            'paid panel entitlement changed',
        )
        if state['transaction_id']:
            require(
                tx
                and tx.id == state['transaction_id']
                and tx.user_id == owner.id
                and tx.amount_kopeks == -24900
                and p.status == UserStatus.ACTIVE
                and p.expire_at == sub.end_date == state['issued_at'] + timedelta(days=30),
                'settled order no longer matches',
            )
            return 'already fulfilled'
        require(tx is None, 'existing unmatched payment')
        if step == 'stage':
            return 'staged'
        if step == 'activate':
            if p.status == UserStatus.DISABLED:
                p = await api.update_user(p.id, status=UserStatus.ACTIVE)
            require(
                p.status == UserStatus.ACTIVE and p.short_uuid == sub.remnawave_short_uuid, 'activation not confirmed'
            )
            sub.status = 'active'
            return 'awaiting public delivery'
        require(sub.status == 'active' and p.status == UserStatus.ACTIVE, 'paid subscription inactive')
        if not state['issued_at']:
            require(witnessed == (p.id, p.short_uuid, sub.end_date), 'first public issuance not verified')
            issued = datetime.now(UTC)
            issued = issued.replace(microsecond=(issued.microsecond // 1000) * 1000)
            await db.execute(
                text('UPDATE rage_delivery.reviewed_payment SET issued_at=:at WHERE order_hash=:ref'),
                {'at': issued, 'ref': ref},
            )
            return 'delivery timestamp recorded'
        end = state['issued_at'] + timedelta(days=30)
        if p.expire_at != end:
            p = await api.update_user(p.id, expire_at=end)
        require(
            p.expire_at == end and p.short_uuid == sub.remnawave_short_uuid and p.status == UserStatus.ACTIVE,
            'final 30-day issuance not confirmed',
        )
        if sub.end_date != end or sub.start_date != state['issued_at']:
            sub.start_date = state['issued_at']
            sub.end_date = end
            return 'final term recorded'
        require(witnessed == (p.id, p.short_uuid, end), 'final public issuance not verified')
        owner.has_had_paid_subscription = True
        paid = datetime.fromisoformat(f['paid_at'])
        tx = Transaction(
            user_id=owner.id,
            type='subscription_payment',
            amount_kopeks=-24900,
            payment_method='freekassa',
            external_id=str(f['event_id']),
            description='Историческая оплата Rage VPN',
            is_completed=True,
            created_at=paid,
            completed_at=paid,
        )
        db.add(tx)
        await db.flush()
        await db.execute(
            text('UPDATE rage_delivery.reviewed_payment SET transaction_id=:tid WHERE order_hash=:ref'),
            {'tid': tx.id, 'ref': ref},
        )
        return 'fulfilled'


async def run(step):
    async with AsyncSessionLocal() as db, RemnaWaveService().get_api_client() as api:
        result = await fulfil(db, api, step)
        while result in ('delivery timestamp recorded', 'final term recorded'):
            result = await fulfil(db, api, step)
        print(result)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('step', choices=['stage', 'activate', 'confirm'])
    try:
        asyncio.run(run(parser.parse_args().step))
    except Conflict as exc:
        raise SystemExit(str(exc)) from None
    except Exception as exc:
        raise SystemExit('settlement stopped: ' + type(exc).__name__) from None
