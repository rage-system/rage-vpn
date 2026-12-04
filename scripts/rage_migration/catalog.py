"""Schema signatures for the audited logical relations (data partitions may rotate)."""

import hashlib


RAGE_RELATIONS = [
    'public.users',
    'public.orders',
    'public.billing_orders',
    'public.plans',
    'public.effective_entitlements',
    'public.remna_accounts',
    'public.native_account_snapshots',
    'public.remna_profile_links',
    'public.remna_recovery_links',
    'public.devices',
    'public.restored_customer_admissions',
    'public.admin_device_seats',
    'public.paid_device_seats',
    'public.admin_promos',
    'public.business_promo_evidence',
    'public.promo_order_uses',
    'public.promo_redemptions',
    'public.saved_promos',
    'public.marketing_offer_grants',
    'public.marketing_users',
    'public.referral_accounts',
    'public.referral_invite_aliases',
    'public.referral_registrations',
    'public.referral_compensations',
    'public.referral_ledger',
    'public.referral_withdrawals',
    'public.referral_payout_details',
    'public.tester_lifetime_grants',
    'public.trial_redemptions',
    'public.admin_user_settings',
    'public.user_language_policy',
    'public.checkout_attempts',
    'public.payment_settings',
    'business_source.admin_promos',
    'business_source.identities',
    'business_source.identity_links',
    'business_source.order_history',
    'business_source.payment_evidence',
    'business_source.promo_uses',
]

PANEL_RELATIONS = [
    'public.users',
    'public.user_traffic',
    'public.internal_squads',
    'public.internal_squad_members',
    'public._prisma_migrations',
]


async def signature(connection, relations):
    rows = await connection.fetch(
        """
        WITH relations AS (
            SELECT c.oid, n.nspname || '.' || c.relname AS name FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
            WHERE n.nspname || '.' || c.relname=ANY($1::text[])
        )
        SELECT name, a.attname AS key, format_type(a.atttypid,a.atttypmod) || '/' || a.attnotnull::text AS definition
        FROM relations JOIN pg_attribute a ON a.attrelid=relations.oid WHERE a.attnum>0 AND NOT a.attisdropped
        UNION ALL SELECT name, conname, pg_get_constraintdef(k.oid)
        FROM relations JOIN pg_constraint k ON k.conrelid=relations.oid WHERE contype IN ('p','f','u','c')
        ORDER BY 1,2,3
    """,
        relations,
    )
    return hashlib.sha256('\n'.join('\t'.join(row) for row in rows).encode()).hexdigest()


async def target_columns_signature(connection):
    rows = await connection.fetch("""
        SELECT c.relname,a.attname,format_type(a.atttypid,a.atttypmod),a.attnotnull::text
        FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace JOIN pg_attribute a ON a.attrelid=c.oid
        WHERE n.nspname='public' AND c.relkind IN ('r','p') AND a.attnum>0 AND NOT a.attisdropped
        ORDER BY c.relname COLLATE "C",a.attname COLLATE "C"
    """)
    return hashlib.sha256('\n'.join('\t'.join(row) for row in rows).encode()).hexdigest()
