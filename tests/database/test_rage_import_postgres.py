"""Native business operations with synthetic imported rights, two independent PostgreSQL sessions."""

import asyncio
import hashlib
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import func, select

from app.config import settings
from app.database.crud.freekassa import create_freekassa_payment
from app.database.crud.promocode import check_promocode_validity, get_promocode_by_code, promocode_code_exists
from app.database.crud.user import create_user, get_user_by_referral_code, get_user_by_telegram_id
from app.database.models import (
    ImportedDeviceSeat,
    ImportedPromoGrant,
    PromoCode,
    ReferralInviteAlias,
    Subscription,
    Transaction,
    User,
    WithdrawalRequest,
)
from app.services.freekassa_service import freekassa_service
from app.services.imported_device_seats import settle_expired_seats
from app.services.payment.freekassa import FreekassaPaymentMixin
from app.services.permission_service import PermissionService
from app.services.promocode_service import PromoCodeService
from app.services.referral_service import referral_payment_reward
from app.services.referral_withdrawal_service import ReferralWithdrawalService
from app.utils.promo_offer import get_user_active_promo_discount_percent
from scripts.rage_migration.plan import remember_promo_spelling, seat_end
from tests.fixtures.postgres_db import postgres_sessions


pytestmark = pytest.mark.postgres


@pytest.mark.parametrize(('remaining', 'expected'), [(1, 86400), (86400, 86400), (86401, 172800), (0, 0), (-1, -1)])
def test_seat_boundary(remaining, expected):
    at = datetime(2026, 1, 1, tzinfo=UTC)
    assert seat_end(at + timedelta(seconds=remaining), at) == at + timedelta(seconds=expected)
    assert seat_end(None, at) is None
    forever = datetime(9999, 12, 31, tzinfo=UTC)
    assert seat_end(forever, at) == forever


async def test_invite_trial_registration_and_permissions(postgres_database, monkeypatch):
    async with postgres_sessions(postgres_database, [User.__table__], 1) as (db,):
        owner = User(telegram_id=101, imported_trial_used=True)
        db.add(owner)
        await db.flush()
        alias = 'ref_' + 'q' * 24
        db.add(ReferralInviteAlias(code=alias, user_id=owner.id))
        await db.commit()
        assert (await get_user_by_referral_code(db, alias)).id == owner.id
        assert (await get_user_by_telegram_id(db, 101)).is_trial_already_used()
        assert not owner.has_had_paid_subscription
        newcomer = await create_user(db, 102, referred_by_id=owner.id)
        assert newcomer.referred_by_id == owner.id
        assert not (await get_user_by_telegram_id(db, 102)).is_trial_already_used()
        assert not (await PermissionService.check_permission(db, owner, 'withdrawals:approve'))[0]
        monkeypatch.setattr(settings, 'ADMIN_IDS', '102')
        assert (await PermissionService.check_permission(db, newcomer, 'users:edit'))[0]


@pytest.mark.parametrize('approve', [True, False])
async def test_reserved_withdrawal_resolved_once(postgres_database, monkeypatch, approve):
    service = ReferralWithdrawalService()
    monkeypatch.setattr(settings, 'REFERRAL_PROVIDER_FEE_BPS', 700)
    assert referral_payment_reward(10001, 50) == 4650
    async with postgres_sessions(postgres_database, [User.__table__]) as (a, b):
        u = User(telegram_id=101, balance_kopeks=11000, imported_withdrawal_credit=211000)
        a.add(u)
        await a.flush()
        w = WithdrawalRequest(user_id=u.id, amount_kopeks=200000, status='pending', imported_reserve=True)
        a.add(w)
        await a.commit()
        assert (await service.get_referral_balance_stats(a, u.id))['available_referral'] == 11000
        action = service.approve_request if approve else service.reject_request
        assert (await action(a, w.id, u.id))[0]
        assert not (await action(b, w.id, u.id))[0]
        await b.rollback()
        await a.refresh(u)
        assert u.balance_kopeks == (11000 if approve else 211000)
        assert (await service.get_referral_balance_stats(a, u.id))['available_referral'] == u.balance_kopeks


async def test_owner_cancels_imported_reserve_once(postgres_database):
    from fastapi import HTTPException

    from app.cabinet.routes.withdrawal import cancel_withdrawal

    async with postgres_sessions(postgres_database, [User.__table__], 1) as (db,):
        owner = User(telegram_id=101, balance_kopeks=11000)
        db.add(owner)
        await db.flush()
        request = WithdrawalRequest(user_id=owner.id, amount_kopeks=200000, status='pending', imported_reserve=True)
        db.add(request)
        await db.commit()
        assert await cancel_withdrawal(request.id, owner, db) == {'success': True}
        with pytest.raises(HTTPException) as failed:
            await cancel_withdrawal(request.id, owner, db)
        assert failed.value.status_code == 400
        assert owner.balance_kopeks == 211000
        assert await db.scalar(select(func.count()).select_from(Transaction)) == 1


async def test_duplicate_webhook_and_unknown_old_order(postgres_database, monkeypatch):
    processor = FreekassaPaymentMixin()
    monkeypatch.setattr(freekassa_service, '_shop_id', 42)
    monkeypatch.setattr(freekassa_service, '_secret2', 'synthetic')
    monkeypatch.setattr(freekassa_service, 'verify_webhook_ip', lambda ip: ip == '127.0.0.1')
    monkeypatch.setattr('app.database.crud.transaction.emit_transaction_side_effects', AsyncMock())
    referral = AsyncMock()
    monkeypatch.setattr('app.services.referral_service.process_referral_topup', referral)
    monkeypatch.setattr('app.services.payment.common.send_cart_notification_after_topup', AsyncMock())

    async def notify(db, order, amount):
        sig = hashlib.md5(f'42:{int(amount) if amount.is_integer() else amount}:synthetic:{order}'.encode()).hexdigest()
        try:
            return await processor.process_freekassa_webhook(
                db, merchant_id=42, amount=amount, order_id=order, sign=sig, intid='test-receipt', client_ip='127.0.0.1'
            )
        finally:
            await db.rollback()

    async with postgres_sessions(postgres_database, [User.__table__]) as (a, b):
        u = User(telegram_id=101, balance_kopeks=700)
        a.add(u)
        await a.commit()
        uid = u.id
        await create_freekassa_payment(a, user_id=uid, order_id='new-order', amount_kopeks=10000)
        assert not await notify(a, 'old-pending', 100.00)
        assert not await notify(a, 'new-order', 99.99)
        assert all(await asyncio.gather(notify(a, 'new-order', 100.00), notify(b, 'new-order', 100.00)))
        assert await a.scalar(select(User.balance_kopeks).where(User.id == uid)) == 10700
        assert await a.scalar(select(func.count()).select_from(Transaction)) == 1
        referral.assert_awaited_once()


@pytest.mark.parametrize('storage', ['native', 'verified_name', 'verified_import', 'old_hash'])
async def test_promo_case_reuses_one_campaign(postgres_database, storage):
    async with postgres_sessions(postgres_database, [User.__table__, PromoCode.__table__], 1) as (db,):
        spelling = 'Rage' if storage == 'old_hash' else 'RaGe'
        values = {}
        if storage != 'native':
            values = {'legacy_code_hash': hashlib.sha256(spelling.encode()).hexdigest(), 'legacy_terms': {}}
        if storage == 'verified_import':
            remember_promo_spelling(values, 'unverified label')
            assert values['legacy_terms'] == {}
            remember_promo_spelling(values, spelling)
        promo = PromoCode(
            code='INTERNAL' if storage in ('verified_import', 'old_hash') else spelling,
            type='discount',
            max_uses=10,
            balance_bonus_kopeks=15,
            **values,
        )
        user = User(id=1)
        db.add_all([user, promo])
        await db.commit()
        for code in ('Rage', 'RAGE', 'rage', 'rAgE'):
            assert (await check_promocode_validity(db, code))['promocode'].id == promo.id
            assert await promocode_code_exists(db, code)
        assert not await get_promocode_by_code(db, 'INTERNAL')
        assert not await get_promocode_by_code(db, 'ra_e')
        service = PromoCodeService()
        assert (await service.activate_promocode(db, user.id, 'rage'))['success']
        assert (await service.activate_promocode(db, user.id, 'RAGE'))['error'] == 'already_used_by_user'
        assert promo.current_uses == 1


async def test_case_collision_preserves_exact_campaigns(postgres_database):
    async with postgres_sessions(postgres_database, [PromoCode.__table__], 1) as (db,):
        original = PromoCode(code='RaGe', legacy_code_hash=hashlib.sha256(b'RaGe').hexdigest(), type='discount')
        other = PromoCode(code='RAGE', type='balance')
        db.add_all([original, other])
        await db.commit()
        assert await get_promocode_by_code(db, 'RaGe') is original
        assert await get_promocode_by_code(db, 'RAGE') is other
        assert await get_promocode_by_code(db, 'rage') is None
        assert await promocode_code_exists(db, 'rage', exclude_id=original.id)


async def test_hashed_offer_requires_grant_and_correct_period(postgres_database):
    now = datetime.now(UTC)
    async with postgres_sessions(postgres_database, [User.__table__, PromoCode.__table__], 1) as (db,):
        u = User(telegram_id=101)
        p = PromoCode(
            code='INTERNAL',
            legacy_code_hash=hashlib.sha256(b'Mixed').hexdigest(),
            type='discount',
            max_uses=1,
            balance_bonus_kopeks=30,
            valid_from=now - timedelta(days=1),
            legacy_terms={'monthly': True, 'periods': [30]},
        )
        db.add_all([u, p])
        await db.commit()
        service = PromoCodeService()
        assert not (await service.activate_promocode(db, u.id, 'INTERNAL'))['success']
        assert (await service.activate_promocode(db, u.id, 'MIXED'))['error'] == 'expired'
        assert not (await service.activate_promocode(db, u.id, 'Mixed'))['success']
        db.add(ImportedPromoGrant(promocode_id=p.id, user_id=u.id, saved=False, grant_until=now + timedelta(days=1)))
        await db.commit()
        assert (await service.activate_promocode(db, u.id, 'mIxEd'))['success']
        assert get_user_active_promo_discount_percent(u, period_days=30) == 30
        assert get_user_active_promo_discount_percent(u, period_days=90) == 0
        assert not (await service.activate_promocode(db, u.id, 'Mixed'))['success']


async def test_expired_slot_does_not_reduce_a_subsequent_purchase(postgres_database):
    now = datetime.now(UTC)
    async with postgres_sessions(postgres_database, [User.__table__], 1) as (db,):
        u = User(telegram_id=101)
        db.add(u)
        await db.flush()
        for i, cap in enumerate((3, 4)):
            sub = Subscription(
                user_id=u.id,
                status='active',
                remnawave_short_id=f'test{i}',
                device_limit=cap,
                end_date=now + timedelta(days=3),
            )
            db.add(sub)
            await db.flush()
            db.add(
                ImportedDeviceSeat(
                    subscription_id=sub.id,
                    slot=3,
                    original_limit=3,
                    original_end=sub.end_date,
                    expires_at=now,
                    state='active',
                )
            )
        await db.commit()
        await settle_expired_seats(db, now)
        await settle_expired_seats(db, now)
        assert list(await db.scalars(select(Subscription.device_limit).order_by(Subscription.id))) == [2, 4]
        assert list(await db.scalars(select(ImportedDeviceSeat.state).order_by(ImportedDeviceSeat.id))) == [
            'expired',
            'review',
        ]


async def test_miniapp_keeps_imported_code_when_selecting_subscription(postgres_database, monkeypatch):
    from app.webapi.routes import miniapp

    monkeypatch.setattr(miniapp, 'parse_webapp_init_data', lambda *_: {'user': {'id': 101}})
    monkeypatch.setattr(settings, 'MULTI_TARIFF_ENABLED', True)
    monkeypatch.setattr(settings, 'SALES_MODE', 'tariffs')
    monkeypatch.setattr(miniapp.promo_code_service.subscription_service, 'update_remnawave_user', AsyncMock())
    monkeypatch.setattr(miniapp.promo_code_service.subscription_service, 'sync_remnawave_user', AsyncMock())
    until = datetime.now(UTC) + timedelta(days=10)
    async with postgres_sessions(postgres_database, [User.__table__, PromoCode.__table__], 1) as (db,):
        user = User(id=1, telegram_id=101)
        promo = PromoCode(
            code='INTERNAL',
            type='subscription_days',
            subscription_days=3,
            legacy_code_hash=hashlib.sha256(b'RaGe').hexdigest(),
        )
        user.subscriptions = [
            Subscription(id=i, status='active', remnawave_short_id=f'test-{i}', end_date=until) for i in (1, 2)
        ]
        db.add_all([user, promo])
        await db.commit()
        choice = await miniapp.activate_promo_code(
            miniapp.MiniAppPromoCodeActivationRequest(initData='test', code='RaGe'), db
        )
        assert choice.error == 'select_subscription'
        assert choice.code == 'RaGe'
        assert {item.id for item in choice.eligible_subscriptions} == {1, 2}
        applied = await miniapp.activate_promo_code(
            miniapp.MiniAppPromoCodeActivationRequest(initData='test', code=choice.code, subscription_id=2), db
        )
        assert applied.success
        assert list(await db.scalars(select(Subscription.end_date).order_by(Subscription.id))) == [
            until,
            until + timedelta(days=3),
        ]


async def test_imported_days_grant_can_start_without_a_subscription(postgres_database, monkeypatch):
    from app.database.models import Tariff

    now = datetime.now(UTC)
    async with postgres_sessions(postgres_database, [User.__table__, PromoCode.__table__, Tariff.__table__], 1) as (
        db,
    ):
        u = User(telegram_id=101)
        tariff = Tariff(name='Synthetic', device_limit=2, traffic_limit_gb=0)
        code = PromoCode(
            code='INTERNAL',
            legacy_code_hash=hashlib.sha256(b'Grant').hexdigest(),
            type='subscription_days',
            max_uses=1,
            subscription_days=3,
            legacy_terms={'monthly': False},
            valid_from=now - timedelta(days=1),
        )
        db.add_all([u, tariff, code])
        await db.commit()
        monkeypatch.setattr(settings, 'TRIAL_TARIFF_ID', tariff.id)
        service = PromoCodeService()
        panel = AsyncMock(return_value=object())
        monkeypatch.setattr(service.subscription_service, 'sync_remnawave_user', panel)
        assert (await service.activate_promocode(db, u.id, 'Grant'))['success']
        assert not (await service.activate_promocode(db, u.id, 'Grant'))['success']
        sub = (await db.scalars(select(Subscription))).one()
        assert not sub.is_trial and not sub.autopay_enabled
        assert timedelta(days=3) <= sub.end_date - now < timedelta(days=3, minutes=1)
        assert sub.tariff_id == tariff.id and sub.device_limit == 2
        panel.assert_awaited_once()


async def test_import_guard_and_pin_prevent_panel_replacement(monkeypatch):
    from types import SimpleNamespace

    from app.external.remnawave_api import RemnaWaveAPI, RemnaWaveAPIError
    from app.services.panel_sync.identity import PanelIdentity
    from app.services.panel_sync.writer import push_subscription
    from app.utils.subscription_utils import get_display_subscription_link

    identity = {'id': 4, 'short_uuid': 'test', 'delivery': False, 'sync': False, 'review_expiry': False}
    sub = SimpleNamespace(imported_panel_identity=identity, remnawave_short_uuid='test')
    assert get_display_subscription_link(sub) is None
    api = AsyncMock()
    with pytest.raises(RemnaWaveAPIError):
        await push_subscription(api, SimpleNamespace(), sub)
    identity['sync'] = True
    with pytest.raises(RemnaWaveAPIError):
        await push_subscription(api, SimpleNamespace(), sub, identity=PanelIdentity(known_id=9))
    api.create_user.assert_not_called()
    api.update_user.assert_not_called()
    identity['delivery'] = True
    assert get_display_subscription_link(sub) == 'https://sub.vpnrage.ru/api/sub/test'
    monkeypatch.setattr(settings, 'REMNAWAVE_READ_ONLY', True)
    with pytest.raises(RemnaWaveAPIError, match='read-only'):
        await RemnaWaveAPI._make_request(api, 'PATCH', '/api/users')
    api.session.request.assert_not_called()


@pytest.mark.parametrize('imported', [True, False])
async def test_migrated_login_keeps_panel_identity(postgres_database, monkeypatch, imported):
    from aiogram.types import Chat, Message, User as TelegramUser
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from app.middlewares import auth

    monkeypatch.setattr(settings, 'REMNAWAVE_READ_ONLY', False)
    refresh = AsyncMock()
    monkeypatch.setattr(auth, '_refresh_remnawave_description', refresh)
    async with postgres_sessions(postgres_database, [User.__table__, Subscription.__table__], 1) as (db,):
        owner = User(telegram_id=101, first_name='Before', status='active', remnawave_id=9001, balance_kopeks=207)
        db.add(owner)
        await db.flush()
        end = datetime.now(UTC) + timedelta(days=3)
        db.add(
            Subscription(
                user_id=owner.id,
                status='active',
                end_date=end,
                remnawave_id=9001,
                remnawave_short_uuid='original',
                imported_panel_identity={'id': 9001, 'short_uuid': 'original', 'sync': False} if imported else None,
            )
        )
        await db.commit()
        user_id = owner.id
        monkeypatch.setattr(auth, 'AsyncSessionLocal', async_sessionmaker(db.bind, expire_on_commit=False))
        event = Message(
            message_id=1,
            date=datetime.now(UTC),
            chat=Chat(id=101, type='private'),
            from_user=TelegramUser(id=101, is_bot=False, first_name='After'),
            text='/menu',
        )

        async def handler(event, data):
            current = data['db_user']
            assert current.id == user_id and current.balance_kopeks == 207
            assert current.subscription.end_date == end and current.subscription.remnawave_short_uuid == 'original'
            return current.first_name

        assert await auth.AuthMiddleware()(handler, event, {}) == 'After'
        await asyncio.sleep(0)
        if imported:
            refresh.assert_not_awaited()
        else:
            refresh.assert_awaited_once()
        assert await db.scalar(select(func.count(User.id))) == 1
