-- Private restored Rage DB. The caller streams panel rows into temp table panel_profiles.
-- All SELECT results contain aggregates only. Run at the same explicit UTC cutoff as the import.
CREATE TEMP VIEW device_links AS
SELECT d.user_id,d.id AS device_id,d.revoked_at,l.remna_user_id AS panel_id,'profile' AS role
FROM devices d JOIN remna_profile_links l ON l.device_id=d.id
UNION ALL
SELECT d.user_id,d.id,d.revoked_at,l.remna_user_id,'recovery'
FROM devices d JOIN remna_recovery_links l ON l.device_id=d.id;

SELECT role,count(*) AS links,count(DISTINCT user_id) AS owners,count(*) FILTER (WHERE p.id IS NULL) AS missing_panel,
       count(*) FILTER (WHERE revoked_at IS NOT NULL) AS revoked,
       count(*) FILTER (WHERE r.limit_remna_user_id IS NULL) AS missing_control,
       count(*) FILTER (WHERE p.id=r.limit_remna_user_id) AS same_as_control
FROM device_links l LEFT JOIN panel_profiles p ON p.id=l.panel_id LEFT JOIN remna_accounts r USING(user_id)
GROUP BY role ORDER BY role;

WITH claims AS (
    SELECT user_id,panel_id FROM device_links
    UNION SELECT user_id,limit_remna_user_id FROM remna_accounts WHERE limit_remna_user_id IS NOT NULL
)
SELECT count(*) FILTER (WHERE owners>1) AS multiple_owners,count(*) FILTER (WHERE owners=0) AS unclaimed
FROM (SELECT p.id,count(DISTINCT c.user_id) AS owners FROM panel_profiles p LEFT JOIN claims c ON c.panel_id=p.id GROUP BY p.id) t;

CREATE TEMP VIEW active_owners AS
SELECT r.user_id,r.limit_remna_user_id,p.member
FROM remna_accounts r JOIN users u ON u.id=r.user_id JOIN panel_profiles p ON p.id=r.limit_remna_user_id
WHERE u.status='active' AND p.status='ACTIVE' AND p.expire_at > (:'asof'::timestamptz AT TIME ZONE 'UTC');

WITH coverage AS (
 SELECT o.user_id,o.member,count(l.panel_id) FILTER (WHERE l.role='profile') AS profiles,
        count(l.panel_id) FILTER (WHERE l.role='profile' AND l.revoked_at IS NULL) AS unrevoked,
        count(l.panel_id) FILTER (WHERE l.role='profile' AND l.revoked_at IS NULL AND p.member AND p.status='ACTIVE'
                                 AND p.expire_at > (:'asof'::timestamptz AT TIME ZONE 'UTC')) AS live_profiles,
        count(l.panel_id) FILTER (WHERE l.role='recovery' AND l.revoked_at IS NULL AND p.member AND p.status='ACTIVE'
                                 AND p.expire_at > (:'asof'::timestamptz AT TIME ZONE 'UTC')) AS live_recovery
 FROM active_owners o LEFT JOIN device_links l USING(user_id) LEFT JOIN panel_profiles p ON p.id=l.panel_id
 GROUP BY o.user_id,o.member
)
SELECT count(*) AS active_owners,count(*) FILTER (WHERE member) AS control_in_squad,
       count(*) FILTER (WHERE live_profiles=1) AS one_live_profile,count(*) FILTER (WHERE live_profiles>1) AS several,
       count(*) FILTER (WHERE profiles=0) AS no_profile,
       count(*) FILTER (WHERE profiles>0 AND unrevoked=0) AS all_revoked,
       count(*) FILTER (WHERE unrevoked>0 AND live_profiles=0) AS no_live_member,
       count(*) FILTER (WHERE live_profiles=0 AND live_recovery>0) AS only_recovery
FROM coverage;

SELECT count(*) AS runtime_devices,count(*) FILTER (WHERE p.id IS NOT NULL) AS matched_by_name,
       count(*) FILTER (WHERE p.id=explicit.remna_user_id) AS same_profile,
       count(*) FILTER (WHERE p.id IS NOT NULL AND explicit.remna_user_id IS NULL) AS extra_candidates,
       count(*) FILTER (WHERE p.id IS NOT NULL AND explicit.remna_user_id<>p.id) AS different_profile
FROM runtime_devices rd LEFT JOIN panel_profiles p ON p.name_hash=sha256(convert_to(rd.remna_username,'UTF8'))
LEFT JOIN remna_profile_links explicit ON explicit.device_id=rd.device_id;

SELECT count(*) AS delivery_records,count(*) FILTER (WHERE l.user_id=d.user_id) AS same_owner,
       count(*) FILTER (WHERE l.user_id<>d.user_id) AS conflicting_owner,count(*) FILTER (WHERE l.user_id IS NULL) AS no_link
FROM remna_profile_delivery d LEFT JOIN (SELECT DISTINCT user_id,panel_id FROM device_links) l ON l.panel_id=d.remna_user_id;

SELECT count(*) AS live_linked_profiles,
       count(*) FILTER (WHERE p.expire_at<c.expire_at) AS earlier_than_control,
       count(*) FILTER (WHERE p.expire_at=c.expire_at) AS same_end,
       count(*) FILTER (WHERE p.expire_at>c.expire_at) AS later_than_control
FROM active_owners o JOIN panel_profiles c ON c.id=o.limit_remna_user_id
JOIN device_links l USING(user_id) JOIN panel_profiles p ON p.id=l.panel_id
WHERE l.role='profile' AND l.revoked_at IS NULL AND p.member AND p.status='ACTIVE'
  AND p.expire_at > (:'asof'::timestamptz AT TIME ZONE 'UTC');

SELECT count(*) AS admission_claims,count(*) FILTER (WHERE NOT EXISTS
    (SELECT FROM device_links l WHERE l.user_id=a.user_id AND l.panel_id=pid)
    AND NOT EXISTS (SELECT FROM remna_accounts r WHERE r.user_id=a.user_id AND r.limit_remna_user_id=pid)
) AS additional_candidates
FROM restored_customer_admissions a CROSS JOIN unnest(a.panel_user_ids) AS p(pid);

-- Historical evidence of service through each role. Cutoff-day node totals are excluded.
SELECT count(*) FILTER (WHERE c.requested) AS controls_with_feed_request,
       count(*) FILTER (WHERE c.traffic) AS controls_with_node_traffic
FROM active_owners o JOIN panel_profiles c ON c.id=o.limit_remna_user_id;

SELECT count(*) FILTER (WHERE p.requested) AS profiles_with_feed_request,
       count(*) FILTER (WHERE p.traffic) AS profiles_with_node_traffic,
       count(DISTINCT o.user_id) FILTER (WHERE p.requested) AS owners_with_feed_request,
       count(DISTINCT o.user_id) FILTER (WHERE p.traffic) AS owners_with_node_traffic
FROM active_owners o JOIN device_links l USING(user_id) JOIN panel_profiles p ON p.id=l.panel_id
WHERE l.role='profile' AND l.revoked_at IS NULL AND p.member AND p.status='ACTIVE'
  AND p.expire_at > (:'asof'::timestamptz AT TIME ZONE 'UTC');
