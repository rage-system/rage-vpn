WITH trial AS (
    SELECT user_id FROM trial_redemptions UNION
    SELECT l.current_user_id FROM business_source.order_history h JOIN business_source.identity_links l USING(source_user_id)
    WHERE h.status='paid' AND h.provider='trial-3d'
), grants AS (
    SELECT user_id, min(issued_at) AS first_grant FROM (
        SELECT user_id, created_at AS issued_at FROM trial_redemptions
        UNION ALL SELECT user_id, granted_at FROM tester_lifetime_grants WHERE revoked_at IS NULL
        UNION ALL SELECT b.user_id, b.paid_at FROM billing_orders b JOIN orders o ON o.id=b.order_id
                  WHERE b.kind='subscription' AND o.status='paid'
        UNION ALL SELECT l.current_user_id, h.paid_at FROM business_source.order_history h
                  JOIN business_source.identity_links l USING(source_user_id)
                  WHERE h.status='paid' AND (h.kind='subscription' OR h.provider='trial-3d')
    ) g GROUP BY user_id
), paid AS (
    SELECT o.user_id FROM orders o JOIN billing_orders b ON b.order_id=o.id
    WHERE o.status='paid' AND b.kind='subscription' AND o.amount_minor>0
    UNION SELECT l.current_user_id FROM business_source.payment_evidence p JOIN business_source.identity_links l USING(source_user_id)
    WHERE p.provider_status=1
), wallet AS (
    SELECT user_id,sum(amount_minor)::bigint balance,
        sum(amount_minor) FILTER(WHERE kind='compensation')::bigint credit FROM referral_ledger GROUP BY user_id
)
SELECT u.id,u.telegram_id,u.telegram_username,u.created_at,u.status,m.first_name,m.promo_opt_out,m.bot_blocked,
    m.return_stopped_at,l.language_code,l.blocked_at,r.inviter_id,a.limit_remna_user_id,s.remna_user_id native_id,
    d.synchronization_enabled,d.delivery_enabled,g.first_grant,e.plan_id,e.status right_status,e.expires_at,e.lifetime_tester,
    x.referral_percent,coalesce(w.balance,0) balance,coalesce(w.credit,0) credit,
    t.user_id IS NOT NULL AS trial,p.user_id IS NOT NULL AS paid
FROM users u LEFT JOIN marketing_users m ON m.user_id=u.id LEFT JOIN user_language_policy l ON l.user_id=u.id
LEFT JOIN referral_registrations r ON r.user_id=u.id LEFT JOIN remna_accounts a ON a.user_id=u.id
LEFT JOIN native_account_snapshots s ON s.user_id=u.id LEFT JOIN restored_customer_admissions d ON d.user_id=u.id
LEFT JOIN effective_entitlements e ON e.user_id=u.id LEFT JOIN admin_user_settings x ON x.user_id=u.id
LEFT JOIN grants g ON g.user_id=u.id
LEFT JOIN wallet w ON w.user_id=u.id LEFT JOIN trial t ON t.user_id=u.id LEFT JOIN paid p ON p.user_id=u.id
ORDER BY u.id
