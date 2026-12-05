"""Independent row comparisons. Never print row keys or payment data."""

from collections import Counter

from scripts.rage_migration.plan import require


async def validate(rage, panel, target, at, payment_zone):
    source_users = await rage.fetch("""
        SELECT u.telegram_id,u.telegram_username,u.created_at,
               CASE u.status WHEN 'suspended' THEN 'blocked' ELSE u.status END AS status,
               i.telegram_id AS inviter,coalesce(l.wallet,0) AS wallet,coalesce(l.comp,0) AS comp
        FROM users u LEFT JOIN referral_registrations r ON r.user_id=u.id LEFT JOIN users i ON i.id=r.inviter_id
        LEFT JOIN (SELECT user_id,sum(amount_minor) wallet,sum(amount_minor) FILTER(WHERE kind='compensation') comp
                   FROM referral_ledger GROUP BY 1) l ON l.user_id=u.id ORDER BY u.telegram_id
    """)
    users = await target.fetch("""
        SELECT u.telegram_id,u.username,u.created_at,u.status,i.telegram_id,u.balance_kopeks,u.imported_withdrawal_credit
        FROM public.users u LEFT JOIN public.users i ON i.id=u.referred_by_id ORDER BY u.telegram_id
    """)
    require(
        [tuple(r) for r in users] == [tuple(r) for r in source_users], 'per-user identity, balance or referral mismatch'
    )
    unverified = await target.fetchval("""
        SELECT count(*) FROM users u WHERE u.remnawave_id IS NOT NULL AND NOT EXISTS
        (SELECT FROM subscriptions s WHERE s.user_id=u.id AND s.remnawave_id=u.remnawave_id)
    """)
    require(not unverified, 'panel owner without verified subscription')
    source_payments = await rage.fetch(
        """
        SELECT u.telegram_id,p.provider,p.provider_order_id,p.amount_minor,CASE WHEN p.paid_at_raw ~ '(Z|[+-][0-9]{2}(:?[0-9]{2})?)$' AND p.paid_at_raw ~ '[T ]'
                    THEN p.paid_at_raw::timestamptz ELSE p.paid_at_raw::timestamp AT TIME ZONE $1 END
        FROM business_source.payment_evidence p JOIN business_source.identity_links l USING(source_user_id)
        JOIN users u ON u.id=l.current_user_id WHERE p.provider_status=1 ORDER BY 1,2,3
    """,
        str(payment_zone),
    )
    payments = await target.fetch("""
        SELECT u.telegram_id,t.payment_method,t.external_id,-t.amount_kopeks,t.completed_at
        FROM transactions t JOIN users u ON u.id=t.user_id
        WHERE t.type='subscription_payment' AND t.payment_method IS NOT NULL AND t.payment_method<>'balance'
              AND t.is_completed ORDER BY 1,2,3
    """)
    require([tuple(r) for r in payments] == [tuple(r) for r in source_payments], 'per-payment mismatch')
    source_panel = {
        r['id']: r
        for r in await panel.fetch("""
        SELECT id,telegram_id,short_uuid,vless_uuid,expire_at AT TIME ZONE 'UTC' ends, status,hwid_device_limit,traffic_limit_bytes
        FROM users
    """)
    }
    local_rights = {
        r['telegram_id']: r['expires_at']
        for r in await rage.fetch("""
        SELECT u.telegram_id,e.expires_at FROM effective_entitlements e JOIN users u ON u.id=e.user_id WHERE e.status='active'
    """)
    }
    subscriptions = await target.fetch("""
        SELECT s.remnawave_id,u.telegram_id,u.status AS user_status,s.end_date,s.status,s.remnawave_short_uuid,
               s.subscription_url,s.device_limit,s.traffic_limit_gb,s.autopay_enabled,u.remnawave_id owner
        FROM subscriptions s JOIN users u ON u.id=s.user_id
    """)
    protocol_ids = Counter(p['vless_uuid'] for p in source_panel.values())
    covered = set()
    for sub in subscriptions:
        p = source_panel[sub['remnawave_id']]
        protocol_uuid = p['vless_uuid']
        require(protocol_uuid and protocol_uuid.int and protocol_ids[protocol_uuid] == 1, 'ambiguous VPN protocol UUID')
        require(
            p['telegram_id'] in (None, sub['telegram_id']) and p['id'] == sub['owner'], 'subscription owner changed'
        )
        require(
            sub['remnawave_short_uuid'] == p['short_uuid']
            and sub['subscription_url'] == 'https://sub.vpnrage.ru/api/sub/' + p['short_uuid'],
            'personal code changed',
        )
        require(
            sub['device_limit'] == p['hwid_device_limit']
            and sub['traffic_limit_gb'] * 2**30 == p['traffic_limit_bytes']
            and not sub['autopay_enabled'],
            'limits or autopay changed',
        )
        ends = p['ends']
        local = local_rights.get(sub['telegram_id'])
        blocked = sub['user_status'] != 'active' or p['status'] == 'DISABLED'
        if local and local > at and not blocked:
            ends = local if p['status'] == 'EXPIRED' else max(local, ends)
        require(ends == sub['end_date'], 'incorrect subscription end')
        live = (p['status'] == 'ACTIVE' and p['ends'] > at) or (local is not None and local > at)
        if blocked:
            require(sub['status'] == 'disabled', 'disabled right changed')
        elif p['status'] == 'LIMITED':
            require(sub['status'] == 'limited', 'limited right changed')
        else:
            require((sub['status'] in {'active', 'trial'}) == live, 'access status changed')
        covered.add(p['id'])
    require(
        all(p['id'] in covered for p in source_panel.values() if p['telegram_id'] is not None), 'missing subscription'
    )
    # Verify both historic URL roles, including revoked devices. Recovery must never stand in for paid access.
    source_devices = await rage.fetch("""
        SELECT l.role,d.id::text device,u.telegram_id,l.remna_user_id,d.revoked_at
        FROM devices d JOIN users u ON u.id=d.user_id JOIN (
            SELECT 'panel.profile' role,device_id,remna_user_id FROM remna_profile_links
            UNION ALL SELECT 'panel.recovery',device_id,remna_user_id FROM remna_recovery_links
        ) l ON l.device_id=d.id
    """)
    expected = {
        (
            d['role'],
            d['device'],
            d['telegram_id'],
            d['remna_user_id'],
            source_panel[d['remna_user_id']]['short_uuid'],
            d['revoked_at'],
        )
        for d in source_devices
    }
    mapped = await target.fetch("""
        SELECT f.kind,f.source_key,u.telegram_id,(f.data::jsonb->>'remna_user_id')::bigint,
               f.data::jsonb->>'short_uuid',(f.data::jsonb->>'revoked_at')::timestamptz
        FROM rage_import.facts f JOIN users u ON u.id=(f.data::jsonb->>'target_user')::bigint
        WHERE f.kind IN ('panel.profile','panel.recovery')
    """)
    require(
        len(mapped) == len(source_devices) and set(map(tuple, mapped)) == expected, 'per-device personal code mismatch'
    )
    return {
        'users': len(users),
        'payments': len(payments),
        'subscriptions': len(subscriptions),
        'vless_uuids': len(covered),
        'device_profile_codes': len(mapped),
    }
