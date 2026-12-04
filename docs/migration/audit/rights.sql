-- Только восстановленная audit_rage. Требует psql -v asof=2026-12-04T09:50:45Z.
BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SELECT status, count(*), count(DISTINCT telegram_id) FROM users GROUP BY 1 ORDER BY 1;
SELECT count(*) AS duplicate_telegram FROM (SELECT telegram_id FROM users GROUP BY 1 HAVING count(*)>1) d;
SELECT count(*) FILTER(WHERE u.id IS NULL) AS conflicting_identity,
       count(*) FILTER(WHERE l.current_user_id IS NULL) AS no_explicit_link,
       count(*) FILTER(WHERE cardinality(i.verified_panel_user_ids)>1) AS multi_panel
FROM business_source.identities i LEFT JOIN users u ON u.id=i.source_user_id AND u.telegram_id=i.telegram_id
LEFT JOIN business_source.identity_links l USING(source_user_id);
SELECT ready,synchronization_enabled,delivery_enabled,count(*) FROM restored_customer_admissions GROUP BY 1,2,3 ORDER BY 1,2,3;
SELECT count(*) AS active_profiles, count(DISTINCT user_id) AS owners FROM devices WHERE revoked_at IS NULL;
SELECT count(*) AS multi_profile_owners FROM (SELECT user_id FROM devices WHERE revoked_at IS NULL GROUP BY 1 HAVING count(*)>1) d;
SELECT count(*) FILTER(WHERE e.user_id IS NULL) AS missing_local_right, count(*) AS native_accounts
FROM native_account_snapshots s LEFT JOIN effective_entitlements e USING(user_id);
SELECT count(*) AS pairs,count(*) FILTER(WHERE abs(extract(epoch FROM(e.expires_at-s.expires_at)))<1) AS subsecond,
 count(*) FILTER(WHERE abs(extract(epoch FROM(e.expires_at-s.expires_at)))>86400) AS over_day
FROM effective_entitlements e JOIN native_account_snapshots s USING(user_id);
SELECT status,lifetime_tester,count(*),count(*) FILTER(WHERE expires_at>:'asof'::timestamptz) AS future
FROM effective_entitlements GROUP BY 1,2 ORDER BY 1,2;
SELECT 'paid' AS seat_kind,count(*) AS seats,count(DISTINCT user_id) AS owners,
 count(*) FILTER(WHERE expires_at>:'asof'::timestamptz) AS current FROM paid_device_seats
UNION ALL SELECT 'admin',count(*),count(DISTINCT user_id),count(*) FILTER(WHERE expires_at>:'asof'::timestamptz) FROM admin_device_seats;
SELECT count(*) AS eligible_saved_promos FROM saved_promos s LEFT JOIN admin_promos p ON p.id=s.promo_id
WHERE s.used_at IS NULL AND (s.expires_at IS NULL OR s.expires_at>:'asof'::timestamptz) AND (s.promo_id IS NULL OR p.active);
SELECT count(*) AS nonnull_inviter, count(*) FILTER(WHERE i.id IS NULL) AS missing,
 count(*) FILTER(WHERE r.inviter_id=r.user_id) AS self_reference
FROM referral_registrations r LEFT JOIN users i ON i.id=r.inviter_id WHERE r.inviter_id IS NOT NULL;
WITH RECURSIVE chain(origin,inviter,seen,cycle) AS (
 SELECT user_id,inviter_id,ARRAY[user_id],false FROM referral_registrations WHERE inviter_id IS NOT NULL
 UNION ALL SELECT c.origin,r.inviter_id,c.seen||r.user_id,r.user_id=ANY(c.seen)
 FROM chain c JOIN referral_registrations r ON r.user_id=c.inviter WHERE NOT c.cycle AND r.inviter_id IS NOT NULL
)
SELECT count(DISTINCT origin) AS origins_with_cycle FROM chain WHERE cycle;
SELECT kind,count(*) FILTER(WHERE delivered_at IS NULL) AS undelivered FROM outbox GROUP BY 1 ORDER BY 1;
SELECT state,count(*) FROM remna_access_events GROUP BY 1 ORDER BY 1;
COMMIT;
