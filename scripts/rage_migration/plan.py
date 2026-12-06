"""Build a deterministic import plan from two read-only, repeatable-read snapshots."""

import hashlib
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path


PREFIX = '10000000-0000-4000-8000-'
DAY = timedelta(days=1)
GIB = 1024**3


class Conflict(ValueError):
    """Safe diagnostic. Messages contain categories only."""


def require(condition, reason):
    if not condition:
        raise Conflict(reason)


def json_text(value):
    return json.dumps(value, sort_keys=True, default=str, ensure_ascii=False, separators=(',', ':'))


def digest(value):
    return hashlib.sha256(json_text(value).encode()).hexdigest()


def seat_end(end, at):
    if end is None or end <= at or end.year == 9999:
        return end
    return at + (-((at - end) // DAY)) * DAY


@dataclass
class Plan:
    at: datetime
    tables: dict = field(default_factory=lambda: defaultdict(list))
    facts: list = field(default_factory=list)
    changes: list = field(default_factory=list)
    stats: Counter = field(default_factory=Counter)

    def add(self, table, **row):
        row.setdefault('id', len(self.tables[table]) + 1)
        self.tables[table].append(row)
        return row

    def fact(self, kind, key, details):
        self.facts.append((kind, str(key), json_text(details)))


def read_configuration():
    settings_path = Path(__file__).resolve().parents[2] / 'docs/migration/stage2.env.example'
    return dict(
        line.split('=', 1) for line in settings_path.read_text().splitlines() if line and not line.startswith('#')
    )


async def reviewed_order(rage, order_id):
    """Read the paid order approved for manual fulfilment on a closed test copy."""
    rows = await rage.fetch(
        """SELECT o.id order_id,o.user_id,o.plan_id,o.provider,o.amount_minor,o.currency,o.duration_days,
                  b.devices,b.paid_at,p.event_id,p.processed_at,e.status,e.expires_at
           FROM orders o JOIN billing_orders b ON b.order_id=o.id AND b.user_id=o.user_id
           JOIN payment_events p ON p.order_id=o.id AND p.provider=o.provider
           JOIN effective_entitlements e ON e.user_id=o.user_id AND e.plan_id=o.plan_id
           WHERE o.id=$1 AND o.provider='freekassa' AND o.status='paid' AND o.amount_minor>0 AND o.currency='RUB'
             AND b.kind='subscription' AND b.days=o.duration_days AND e.status='active'
             AND e.expires_at=b.paid_at+o.duration_days*interval '1 day'
             AND NOT EXISTS (SELECT FROM orders other WHERE other.user_id=o.user_id AND other.status='paid'
                             AND other.id<>o.id)
             AND EXISTS (SELECT FROM remna_access_events a WHERE a.user_id=o.user_id AND a.state='pending'
                         AND a.completed_at IS NULL)
             AND NOT EXISTS (SELECT FROM business_source.payment_evidence h
                             WHERE h.provider=o.provider AND h.provider_order_id=p.event_id)""",
        order_id,
    )
    require(len(rows) == 1, 'review order lacks unique settled payment and matching undelivered entitlement')
    return dict(rows[0])


async def build(rage, panel, at, payment_zone, panel_precision, review_order_id=None):
    plan = Plan(at)
    await validate_sources(rage)
    fee = await rage.fetchval('SELECT commission_percent FROM payment_settings WHERE id')
    require(fee is not None and 0 <= fee <= 100, 'missing or invalid referral provider fee')
    configuration = read_configuration()
    configuration['REFERRAL_PROVIDER_FEE_BPS'] = str(int(fee * 100))
    for key, value in sorted(configuration.items()):
        plan.add('system_settings', key=key, value=value, created_at=at, updated_at=at)
    people = await rage.fetch((Path(__file__).with_name('people.sql')).read_text())
    ids = {p['id']: i for i, p in enumerate(people, 1)}
    require(len(ids) == len(people), 'non-unique user projection')
    panel_rows = {
        p['id']: p
        for p in await panel.fetch("""
        SELECT u.id,telegram_id,status,short_uuid,expire_at AT TIME ZONE 'UTC' AS expiry,
               u.created_at AT TIME ZONE 'UTC' AS created,traffic_limit_bytes,hwid_device_limit,
               traffic_limit_strategy,external_squad_uuid,t.used_traffic_bytes,t.lifetime_used_traffic_bytes,
               ARRAY(SELECT internal_squad_uuid::text FROM internal_squad_members m
                     WHERE m.user_id=u.id ORDER BY internal_squad_uuid) squads
        FROM users u LEFT JOIN user_traffic t USING(id) ORDER BY u.id
    """)
    }
    for s in await panel.fetch('SELECT uuid::text, name FROM internal_squads ORDER BY uuid'):
        plan.add(
            'server_squads',
            squad_uuid=s['uuid'],
            display_name=s['name'],
            original_name=s['name'],
            is_available=True,
            is_trial_eligible=True,
            created_at=at,
            updated_at=at,
        )
    squads = {s['squad_uuid']: s['id'] for s in plan.tables['server_squads']}
    tariff_ids = await tariffs(plan, rage, squads)
    review = await reviewed_order(rage, review_order_id) if review_order_id else None
    owners = set()
    for person in people:
        pid = person['limit_remna_user_id']
        owner = panel_rows.get(pid)
        require(not pid or (owner and pid not in owners), 'missing or duplicated panel owner')
        if pid:
            owners.add(pid)
        require(not owner or owner['telegram_id'] in (None, person['telegram_id']), 'different panel owner')
        require(not person['native_id'] or person['native_id'] == pid, 'native owner mismatch')
        status = {'active': 'active', 'suspended': 'blocked', 'deleted': 'deleted'}.get(person['status'])
        require(status and person['telegram_id'] > 0 and person['balance'] >= 0, 'unrepresentable user or balance')
        locale = (person['language_code'] or 'ru').lower().split('-')[0]
        if locale == 'uk':
            locale = 'ua'
        if locale not in {'ru', 'en', 'fa', 'ua', 'zh'}:
            locale = 'ru'
        blocked = person['bot_blocked']
        prefs = {}
        if person['promo_opt_out'] or blocked:
            prefs.update(promo_offers_enabled=False)
        if person['return_stopped_at']:
            prefs['rage_return_stopped_at'] = person['return_stopped_at'].isoformat()
        if blocked:
            prefs.update(
                telegram_blocked=True,
                news_enabled=False,
                subscription_expiry_enabled=False,
                traffic_warning_enabled=False,
                balance_low_enabled=False,
            )
        user = plan.add(
            'users',
            telegram_id=person['telegram_id'],
            username=person['telegram_username'],
            first_name=person['first_name'],
            status=status,
            created_at=person['created_at'],
            updated_at=person['created_at'],
            last_activity=person['created_at'],
            auth_type='telegram',
            language=locale,
            referred_by_id=ids.get(person['inviter_id']),
            balance_kopeks=person['balance'],
            imported_withdrawal_credit=person['credit'],
            imported_trial_used=person['trial'],
            has_had_paid_subscription=person['paid'],
            remnawave_id=None,
            notification_settings=prefs,
            referral_commission_percent=person['referral_percent'],
            lifetime_used_traffic_bytes=0,
            referral_code='r' + person['id'].hex[:19],
        )
        plan.fact(
            'user',
            person['id'],
            {
                'id': user['id'],
                'language_code': person['language_code'],
                'language_blocked_at': person['blocked_at'],
                'source_hash': digest(dict(person)),
            },
        )
        require(not person['inviter_id'] or user['referred_by_id'], 'unresolved inviter')
        if review:
            under_review = person['id'] == review['user_id']
            user['restriction_subscription'] = under_review
            if under_review:
                require(
                    pid is None
                    and person['native_id'] is None
                    and person['paid']
                    and not person['trial']
                    and person['plan_id'] == review['plan_id']
                    and person['expires_at'] == review['expires_at']
                    and not any(p['telegram_id'] == person['telegram_id'] for p in panel_rows.values()),
                    'review order already linked or entitlement changed',
                )
                plan.fact('review.undelivered_order', review_order_id, review | {'target_user': user['id']})
                plan.stats['review.undelivered_order'] += 1
                continue
        require(not person['plan_id'] or owner, 'entitlement without panel owner')
        if not owner:
            require(not person['expires_at'] or person['expires_at'] <= at, 'live entitlement without panel owner')
            continue
        if not person['native_id'] and owner['telegram_id'] is None:
            require(not person['expires_at'] or person['expires_at'] <= at, 'unverified owner of live entitlement')
            require(
                owner['status'] != 'ACTIVE' or owner['expiry'] <= at,
                'unverified owner of live panel account',
            )
            plan.fact(
                'review.personal_code',
                person['id'],
                {'panel': pid, 'panel_status': owner['status'], 'panel_end': owner['expiry']},
            )
            plan.stats['review.personal_code'] += 1
            continue
        user['remnawave_id'] = pid
        user['lifetime_used_traffic_bytes'] = owner['lifetime_used_traffic_bytes']
        subscription(plan, person, user, owner, tariff_ids, squads, panel_precision)
    require(
        all(p['id'] in owners for p in panel_rows.values() if p['telegram_id'] is not None),
        'panel Telegram account without owner mapping',
    )
    require(not review or plan.stats['review.undelivered_order'] == 1, 'missing approved review user')
    plan.stats['panel_accounts'] = len(panel_rows)
    plan.stats['trial_history_users'] = sum(p['trial'] for p in people)
    plan.stats['referral_edges'] = sum(p['inviter_id'] is not None for p in people)
    plan.stats['positive_wallets'] = sum(p['balance'] > 0 for p in people)
    plan.stats['compensations_kopeks'] = sum(p['credit'] for p in people)
    plan.stats['panel_only_active_vs_local_expired'] = sum(
        p['expires_at'] is not None
        and p['expires_at'] <= at
        and p['limit_remna_user_id'] in panel_rows
        and panel_rows[p['limit_remna_user_id']]['status'] == 'ACTIVE'
        and panel_rows[p['limit_remna_user_id']]['expiry'] > at
        for p in people
    )
    await finances(plan, rage, ids, payment_zone)
    claims = await historical_rights(plan, rage, ids, panel_rows)
    require(set(claims) <= set(panel_rows), 'profile or recovery missing in panel')
    plan.stats['archived.panel_without_owner_or_device'] = len(set(panel_rows) - set(claims))
    await promos(plan, rage, ids)
    return plan


async def validate_sources(rage):
    checks = {
        'identity mismatch': """SELECT count(*) FROM business_source.identities i LEFT JOIN business_source.identity_links l
            USING(source_user_id) LEFT JOIN users u ON u.id=coalesce(l.current_user_id,i.source_user_id)
            WHERE u.telegram_id IS DISTINCT FROM i.telegram_id""",
        'invalid referral graph': """WITH RECURSIVE tree AS (
              SELECT user_id,inviter_id FROM referral_registrations WHERE inviter_id IS NOT NULL
              UNION ALL SELECT t.user_id,r.inviter_id FROM tree t JOIN referral_registrations r ON r.user_id=t.inviter_id
              WHERE r.inviter_id IS NOT NULL) CYCLE inviter_id SET cycle USING path SELECT count(*) FROM tree WHERE cycle""",
        'unconfirmed compensation': """SELECT count(*) FROM referral_compensations c FULL JOIN
            (SELECT * FROM referral_ledger WHERE kind='compensation') l ON c.event_key=l.compensation_key
            WHERE (c.user_id,c.amount_minor) IS DISTINCT FROM (l.user_id,l.amount_minor) OR c.amount_minor<=0""",
        'unknown ledger kind': """SELECT count(*) FROM referral_ledger WHERE kind NOT IN
            ('reward','compensation','purchase','withdrawal','withdrawal-release')""",
        'trial owner mismatch': """SELECT count(*) FROM trial_redemptions r JOIN users u ON u.id=r.user_id
            WHERE r.telegram_id<>u.telegram_id""",
    }
    for reason, query in checks.items():
        require(await rage.fetchval(query) == 0, reason)


async def tariffs(plan, rage, squads):
    rows = await rage.fetch('SELECT * FROM plans ORDER BY id')
    prices = {}
    mapping = {}
    for p in rows:
        key = str(p['id'])
        require(key.startswith(PREFIX), 'unknown plan namespace')
        suffix = int(key.removeprefix(PREFIX))
        require(suffix in {1, 2, 3, 4, 10, 30, 90, 180} and p['currency'] == 'RUB', 'unknown plan terms')
        if suffix in (30, 90, 180):
            require(
                p['duration_days'] == suffix and p['device_limit'] == 2 and p['amount_minor'] > 0,
                'commercial plan changed',
            )
            prices[str(suffix)] = p['amount_minor']
        mapping[p['id']] = 2 if suffix == 10 else 1
        plan.fact('plan', key, dict(p) | {'tariff_id': mapping[p['id']]})
    require(set(prices) == {'30', '90', '180'}, 'missing commercial periods')
    for name, lifetime in [('Rage VPN', False), ('Rage VPN · Бессрочный тестировщик', True)]:
        plan.add(
            'tariffs',
            name=name,
            is_active=not lifetime,
            device_limit=10 if lifetime else 2,
            period_prices={} if lifetime else prices,
            device_price_kopeks=None if lifetime else 12000,
            max_device_limit=10,
            traffic_limit_gb=0,
            allowed_squads=list(squads),
            show_in_gift=not lifetime,
            is_trial_available=not lifetime,
            trial_duration_days=3,
            created_at=plan.at,
            updated_at=plan.at,
        )
    return mapping


def subscription(plan, person, user, owner, tariffs, squads, precision):
    at = plan.at
    require(re.fullmatch(r'[A-Za-z0-9_-]{1,128}', owner['short_uuid'] or ''), 'invalid personal code')
    end = owner['expiry']
    panel_status = owner['status']
    require(panel_status in {'ACTIVE', 'EXPIRED', 'DISABLED', 'LIMITED'}, 'unknown panel status')
    local_end = person['expires_at']
    require(not local_end or person['right_status'] == 'active', 'unknown local entitlement status')
    blocked = user['status'] != 'active' or panel_status == 'DISABLED'
    if not blocked and local_end and local_end > at:
        if panel_status == 'EXPIRED' or local_end > end:
            end = local_end
    active = not blocked and ((panel_status == 'ACTIVE' and end > at) or (local_end and local_end > at))
    trial = str(person['plan_id']) == PREFIX + '000000000004'
    first_grant = person['first_grant']
    require(not trial or first_grant is not None, 'trial without documented activation')
    require(first_grant is None or first_grant <= end, 'documented activation after expiry')
    status = (
        'disabled'
        if blocked
        else 'limited'
        if panel_status == 'LIMITED'
        else ('trial' if trial else 'active')
        if active
        else 'expired'
    )
    limit = owner['traffic_limit_bytes']
    require(owner['used_traffic_bytes'] is not None and limit >= 0, 'missing panel traffic')
    require(limit % GIB == 0, 'owner has sub-GiB quota')
    require(owner['hwid_device_limit'] is not None, 'owner inherits HWID limit')
    row = plan.add(
        'subscriptions',
        user_id=user['id'],
        remnawave_id=owner['id'],
        remnawave_short_uuid=owner['short_uuid'],
        remnawave_short_id=f'r{user["id"]:x}',
        subscription_url='https://sub.vpnrage.ru/api/sub/' + owner['short_uuid'],
        imported_panel_identity={
            'id': owner['id'],
            'short_uuid': owner['short_uuid'],
            'sync': person['synchronization_enabled'] is not False,
            'delivery': person['delivery_enabled'] is not False,
            'review_expiry': end != owner['expiry'] or bool(active and panel_status == 'EXPIRED'),
            'lifetime': bool(person['lifetime_tester']),
        },
        is_trial=trial,
        status=status,
        start_date=first_grant,
        end_date=end,
        created_at=owner['created'],
        updated_at=at,
        device_limit=owner['hwid_device_limit'],
        traffic_limit_gb=limit // GIB,
        traffic_used_gb=owner['used_traffic_bytes'] / GIB,
        connected_squads=owner['squads'],
        autopay_enabled=False,
        tariff_id=tariffs[person['plan_id']] if person['plan_id'] else 1,
    )
    for code in owner['squads']:
        plan.add('subscription_servers', subscription_id=row['id'], server_squad_id=squads[code], connected_at=at)
    plan.stats['subscription.' + status] += 1
    plan.fact(
        'access',
        owner['id'],
        {
            'user': user['id'],
            'local_end': local_end,
            'panel_end': owner['expiry'],
            'first_documented_grant': person['first_grant'],
            'panel_created': owner['created'],
            'panel_status': panel_status,
            'target_end': end,
            'quota_bytes': limit,
            'hwid': owner['hwid_device_limit'],
            'external_squad': owner['external_squad_uuid'],
            'traffic_strategy': owner['traffic_limit_strategy'],
            'sync': person['synchronization_enabled'],
            'delivery': person['delivery_enabled'],
        },
    )
    if active and (end != owner['expiry'] or panel_status == 'EXPIRED'):
        target = end
        if end.microsecond % 1000:
            plan.stats['panel.submillisecond'] += 1
            if precision == 'review':
                plan.fact('review.panel_precision', owner['id'], {'exact_end': end})
                return
            target = end + timedelta(microseconds=1000 - end.microsecond % 1000)
        plan.changes.append(
            {
                'id': owner['id'],
                'before': owner['expiry'],
                'after': target,
                'status': panel_status,
                'new_status': 'ACTIVE' if panel_status == 'EXPIRED' else panel_status,
            }
        )
        plan.fact('review.panel_expiry', owner['id'], plan.changes[-1])


async def finances(plan, rage, ids, zone):
    evidence = await rage.fetch("""SELECT p.*, l.current_user_id FROM business_source.payment_evidence p
        LEFT JOIN business_source.identity_links l USING(source_user_id) WHERE provider_status=1
        ORDER BY source_system,provider_order_id""")
    for p in evidence:
        require(
            p['currency'] == 'RUB' and p['amount_minor'] > 0 and p['current_user_id'] in ids, 'invalid payment evidence'
        )
        raw = datetime.fromisoformat(p['paid_at_raw'])
        paid_at = raw if raw.tzinfo else raw.replace(tzinfo=zone) if zone else None
        row = plan.add(
            'transactions',
            user_id=ids[p['current_user_id']],
            type='subscription_payment',
            amount_kopeks=-p['amount_minor'],
            payment_method=p['provider'],
            external_id=p['provider_order_id'],
            description='Историческая оплата Rage VPN',
            is_completed=True,
            created_at=paid_at,
            completed_at=paid_at,
        )
        plan.fact(
            'payment', json_text([p['source_system'], p['provider_order_id']]), dict(p) | {'transaction_id': row['id']}
        )
        if paid_at is None:
            plan.stats['review.payment_timezone'] += 1
        plan.stats['payments_kopeks'] += p['amount_minor']
    for details in await rage.fetch('SELECT * FROM referral_payout_details ORDER BY user_id'):
        require(details['user_id'] in ids, 'payout details without owner')
        plan.fact('payout_details', details['user_id'], dict(details) | {'target_user': ids[details['user_id']]})
    withdrawals = {}
    for w in await rage.fetch('SELECT * FROM referral_withdrawals ORDER BY id'):
        status = {'pending': 'pending', 'paid': 'completed', 'cancelled': 'cancelled'}.get(w['status'])
        require(status and w['amount_minor'] > 0, 'invalid withdrawal')
        row = plan.add(
            'withdrawal_requests',
            user_id=ids[w['user_id']],
            amount_kopeks=w['amount_minor'],
            status=status,
            imported_reserve=status == 'pending',
            created_at=w['created_at'],
            updated_at=w['resolved_at'] or w['created_at'],
            processed_at=w['resolved_at'],
            payment_details=json_text([w['payout_phone'], w['payout_bank']]),
        )
        withdrawals[w['id']] = w
        plan.fact(
            'withdrawal', w['id'], {'id': row['id'], 'request': w['request_id'], 'revision': w['payout_revision']}
        )
    reserves = Counter()
    for entry in await rage.fetch("""SELECT l.*,o.user_id AS customer,r.inviter_id FROM referral_ledger l
            LEFT JOIN orders o ON o.id=l.order_id LEFT JOIN referral_registrations r ON r.user_id=o.user_id ORDER BY l.id"""):
        kind = entry['kind']
        amount = entry['amount_minor']
        require(
            (amount > 0) == (kind in {'reward', 'compensation', 'withdrawal-release'}) and amount != 0, 'ledger sign'
        )
        uid = ids[entry['user_id']]
        if kind == 'reward':
            require(entry['inviter_id'] == entry['user_id'] and entry['customer'] in ids, 'reward owner mismatch')
            plan.add(
                'referral_earnings',
                user_id=uid,
                referral_id=ids[entry['customer']],
                amount_kopeks=amount,
                created_at=entry['created_at'],
                reason='rage_reward',
            )
        if kind in {'withdrawal', 'withdrawal-release'}:
            w = withdrawals.get(entry['withdrawal_id'])
            require(
                w and w['user_id'] == entry['user_id'] and w['amount_minor'] == abs(amount),
                'withdrawal reserve mismatch',
            )
            reserves[w['id'], kind] += 1
        tx_type = {
            'reward': 'referral_reward',
            'compensation': 'referral_reward',
            'purchase': 'subscription_payment',
            'withdrawal': 'withdrawal',
            'withdrawal-release': 'refund',
        }[kind]
        tx = plan.add(
            'transactions',
            user_id=uid,
            type=tx_type,
            amount_kopeks=amount,
            payment_method=None,
            external_id=None,
            description='Rage VPN · ' + kind,
            is_completed=True,
            created_at=entry['created_at'],
            completed_at=entry['created_at'],
        )
        plan.fact('ledger', entry['id'], dict(entry) | {'transaction_id': tx['id']})
    for key, w in withdrawals.items():
        require(
            reserves[key, 'withdrawal'] == 1 and reserves[key, 'withdrawal-release'] == int(w['status'] == 'cancelled'),
            'missing or duplicate withdrawal movement',
        )
    plan.stats['payments'] = len(evidence)
    plan.stats['excluded_pending_orders'] = await rage.fetchval("SELECT count(*) FROM orders WHERE status='pending'")
    plan.stats['excluded_uncertain_attempts'] = await rage.fetchval(
        "SELECT count(*) FROM checkout_attempts WHERE state='uncertain'"
    )


def profile_evidence(binding, panel_user, target_user, seen_ids, owner_ids):
    pid = binding['remna_user_id']
    require(panel_user is not None and panel_user['id'] == pid, 'missing device profile in panel')
    require(pid not in owner_ids and pid not in seen_ids, 'ambiguous device profile in panel')
    require(
        panel_user['telegram_id'] in (None, target_user['telegram_id']),
        'different Telegram owner of device profile',
    )
    require(bool(re.fullmatch(r'[A-Za-z0-9_-]{1,128}', panel_user['short_uuid'] or '')), 'invalid device personal code')
    seen_ids.add(pid)
    return {
        **dict(binding),
        'target_user': target_user['id'],
        'short_uuid': panel_user['short_uuid'],
        'panel_status': panel_user['status'],
        'panel_end': panel_user['expiry'],
        'internal_squads': panel_user['squads'],
        'hwid_device_limit': panel_user['hwid_device_limit'],
    }


async def historical_rights(plan, rage, ids, panel_rows):
    for alias in await rage.fetch("""SELECT invite_code,user_id FROM referral_accounts
        UNION SELECT invite_code,user_id FROM referral_invite_aliases ORDER BY 1,2"""):
        require(re.fullmatch(r'[A-Za-z0-9_-]{24}', alias['invite_code']), 'unknown invite format')
        plan.tables['referral_invite_aliases'].append(
            {'code': 'ref_' + alias['invite_code'], 'user_id': ids[alias['user_id']]}
        )
    subscriptions = {s['user_id']: s for s in plan.tables['subscriptions']}
    seats = {}
    for s in await rage.fetch("""SELECT 'paid' kind,* FROM paid_device_seats UNION ALL
        SELECT 'admin',* FROM admin_device_seats ORDER BY 1,2,3"""):
        end = seat_end(s['expires_at'], plan.at)
        plan.fact(
            'seat.' + s['kind'], f'{s["user_id"]}/{s["slot"]}', dict(s) | {'end': end, 'owner': ids[s['user_id']]}
        )
        plan.stats['seats.' + s['kind']] += 1
        if end and end > plan.at:
            plan.stats['seats.active'] += 1
            key = ids[s['user_id']], s['slot']
            seats[key] = max(end, seats.get(key, end))
    for (uid, slot), end in sorted(seats.items()):
        sub = subscriptions.get(uid)
        require(sub is not None, 'active device seat without a verified owner subscription')
        plan.add(
            'imported_device_seats',
            subscription_id=sub['id'],
            slot=slot,
            expires_at=end,
            original_limit=sub['device_limit'],
            original_end=sub['end_date'],
            state='active',
        )
    claims = defaultdict(set)
    # Historical claims include quarantined identities that cannot be used at runtime.
    for owner in await rage.fetch(
        'SELECT user_id,limit_remna_user_id FROM remna_accounts WHERE limit_remna_user_id IS NOT NULL'
    ):
        claims[owner['limit_remna_user_id']].add(ids[owner['user_id']])
    owner_ids = set(claims)
    device_ids = set()
    target_users = {u['id']: u for u in plan.tables['users']}
    for p in await rage.fetch("""SELECT d.id,d.user_id,d.revoked_at,l.remna_user_id,'profile' role FROM devices d
            JOIN remna_profile_links l ON l.device_id=d.id UNION ALL SELECT d.id,d.user_id,d.revoked_at,
            l.remna_user_id,'recovery' FROM devices d JOIN remna_recovery_links l ON l.device_id=d.id ORDER BY 5,1"""):
        pid = p['remna_user_id']
        uid = ids[p['user_id']]
        data = profile_evidence(p, panel_rows.get(pid), target_users[uid], device_ids, owner_ids)
        claims[pid].add(uid)
        plan.fact('panel.' + p['role'], p['id'], data)
    for ident in await rage.fetch("""SELECT i.source_user_id,coalesce(l.current_user_id,i.source_user_id) owner,
            i.verified_panel_user_ids,i.chat_actor_confirmed,l.current_user_id IS NOT NULL explicit
            FROM business_source.identities i LEFT JOIN business_source.identity_links l USING(source_user_id)
            ORDER BY i.source_user_id"""):
        uid = ids[ident['owner']]
        require(
            all(claims[pid] == {uid} for pid in ident['verified_panel_user_ids']), 'historical panel owner mismatch'
        )
        plan.fact('identity', ident['source_user_id'], dict(ident) | {'id': uid})
    require(all(len(owners) == 1 for owners in claims.values()), 'panel profile with multiple owners')
    return claims


def remember_promo_spelling(campaign, spelling):
    code = (spelling or '').strip()
    if code and hashlib.sha256(code.encode()).hexdigest() == campaign['legacy_code_hash']:
        campaign['legacy_terms']['uppercase_code_hash'] = hashlib.sha256(code.upper().encode()).hexdigest()


async def promos(plan, rage, ids):
    campaigns = await rage.fetch("""SELECT id,code_hash,label,kind,days,discount_percent,max_uses,per_user_limit,
        target_user_id,allowed_days,first_payment_only,marketing_monthly,active,created_at,expires_at
        FROM admin_promos
        UNION ALL SELECT source_campaign_id,code_hash,label,kind,days,discount_percent,max_uses,per_user_limit,
        target_user_id,allowed_days,first_payment_only,marketing_monthly,active,imported_at,expires_at
        FROM business_source.admin_promos b WHERE NOT EXISTS (SELECT FROM admin_promos a WHERE a.code_hash=b.code_hash OR a.id=b.source_campaign_id)
        ORDER BY id""")
    by_id = {}
    by_hash = {}
    for c in campaigns:
        require(re.fullmatch('[0-9a-f]{64}', c['code_hash']) and c['per_user_limit'] == 1, 'unknown promo constraints')
        require(c['kind'] in {'days', 'discount', 'tester'}, 'unknown promo effect')
        require(not c['active'] or c['kind'] != 'tester', 'active lifetime promo requires review')
        row = plan.add(
            'promocodes',
            code='RAGE-' + c['id'].hex,
            legacy_code_hash=c['code_hash'],
            type='discount' if c['kind'] == 'discount' else 'subscription_days',
            subscription_days=c['days'] or 0 if c['kind'] == 'days' else 0,
            balance_bonus_kopeks=c['discount_percent'] or 0,
            current_uses=0,
            valid_from=c['created_at'],
            valid_until=None,
            created_at=c['created_at'],
            updated_at=plan.at,
            max_uses=c['max_uses'] or 2147483647,
            first_purchase_only=c['first_payment_only'],
            is_active=c['active'],
            legacy_terms={
                'target': ids[c['target_user_id']] if c['target_user_id'] else None,
                'monthly': c['marketing_monthly'],
                'periods': c['allowed_days'],
                'expires': c['expires_at'].isoformat() if c['expires_at'] else None,
            },
        )
        remember_promo_spelling(row, c['label'])
        by_id[c['id']] = row
        by_hash[c['code_hash']] = row
    for old in await rage.fetch('SELECT * FROM business_source.admin_promos ORDER BY source_campaign_id'):
        target = by_hash.get(old['code_hash'])
        if target:
            remember_promo_spelling(target, old['label'])
            by_id[old['source_campaign_id']] = target
        else:
            plan.stats['review.changed_campaign_hash'] += 1
            plan.fact('review.changed_campaign_hash', old['source_campaign_id'], {'hash': old['code_hash']})
        plan.fact(
            'historical_campaign',
            old['source_campaign_id'],
            {'id': target['id'] if target else None, 'source_hash': digest(dict(old))},
        )
    used = {}
    usage = await rage.fetch("""SELECT p.id campaign,r.user_id,r.created_at FROM promo_redemptions r
        JOIN admin_promos p ON p.id::text=r.campaign
        UNION ALL SELECT promo_id,user_id,used_at FROM promo_order_uses WHERE used_at IS NOT NULL
        UNION ALL SELECT source_campaign_id,current_user_id,observed_at FROM business_promo_evidence
        WHERE confirmation_status='accepted' AND source_campaign_id IS NOT NULL
        UNION ALL SELECT h.source_campaign_id,l.current_user_id,h.observed_at FROM business_source.promo_uses h
        JOIN business_source.identity_links l USING(source_user_id) WHERE h.source_campaign_id IS NOT NULL
        AND h.use_kind IN ('saved_used','redemption','order_used')
        ORDER BY 1,2,3""")
    for record in usage:
        c = by_id.get(record['campaign'])
        if c:
            key = (c['id'], ids[record['user_id']])
            used[key] = min(used.get(key, record['created_at']), record['created_at'])
    grants = {}
    for s in await rage.fetch('SELECT * FROM saved_promos ORDER BY user_id'):
        c = by_hash.get(s['code_hash'])
        if not c:
            plan.fact('review.saved_promo', s['user_id'], {'hash': s['code_hash'], 'used': bool(s['used_at'])})
            plan.stats['review.saved_promo'] += int(
                not s['used_at'] and (not s['expires_at'] or s['expires_at'] > plan.at)
            )
            continue
        remember_promo_spelling(c, s['code'])
        key = (c['id'], ids[s['user_id']])
        if s['used_at']:
            used[key] = min(used.get(key, s['used_at']), s['used_at'])
        else:
            grants[key] = {'saved': True, 'saved_until': s['expires_at'], 'grant_until': None, 'eligible_after': None}
    for r in await rage.fetch("""SELECT promo_id,g.user_id,max(expires_at) AS grant_until,
            m.last_discount_used_at + interval '90 days' AS eligible_after FROM marketing_offer_grants g
            JOIN marketing_users m ON m.user_id=g.user_id GROUP BY 1,2,m.last_discount_used_at ORDER BY 1,2"""):
        key = (by_id[r['promo_id']]['id'], ids[r['user_id']])
        grant = grants.setdefault(key, {'saved': False, 'saved_until': None})
        grant.update(grant_until=r['grant_until'], eligible_after=r['eligible_after'])
    for (
        record
    ) in await rage.fetch("""SELECT current_user_id,source_fact_key,source_campaign_id,kind,confirmation_status,
        observed_at FROM business_promo_evidence WHERE source_campaign_id IS NULL OR confirmation_status<>'accepted'
        ORDER BY source_fact_key,current_user_id"""):
        plan.fact(
            'promo_evidence', json_text([str(record['current_user_id']), record['source_fact_key']]), dict(record)
        )
    for (cid, uid), values in sorted(grants.items()):
        plan.tables['imported_promo_grants'].append({'promocode_id': cid, 'user_id': uid, **values})
    for (cid, uid), date in sorted(used.items()):
        plan.add('promocode_uses', promocode_id=cid, user_id=uid, used_at=date)
        plan.tables['promocodes'][cid - 1]['current_uses'] += 1
