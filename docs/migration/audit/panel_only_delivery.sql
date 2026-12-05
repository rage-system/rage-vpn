-- Private JSONL input, on a frozen operational copy. Never put the output in version control.
BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL TIME ZONE 'UTC';
WITH source_users AS (
    SELECT source_key,(data::jsonb->>'id')::int AS uid FROM rage_import.facts WHERE kind='user'
), bound AS (
    SELECT DISTINCT data::jsonb->>'user_id' AS source_user
    FROM rage_import.facts WHERE kind IN ('panel.profile','panel.recovery')
)
SELECT json_build_object('id',s.remnawave_id,'subscription',s.id,'telegram',u.telegram_id,
       'code_hash',encode(sha256(convert_to(s.remnawave_short_uuid,'UTF8')),'hex'),
       'end',s.end_date,'hwid',s.device_limit,'quota',s.traffic_limit_gb::bigint*1073741824,
       'tariff',s.tariff_id,'squad',sq.squad_uuid)
FROM subscriptions s JOIN users u ON u.id=s.user_id JOIN source_users su ON su.uid=u.id
JOIN rage_import.facts f ON f.kind='access' AND f.source_key=s.remnawave_id::text
JOIN tariffs t ON t.id=s.tariff_id
JOIN server_squads sq ON t.allowed_squads::jsonb=jsonb_build_array(sq.squad_uuid)
LEFT JOIN bound b ON b.source_user=su.source_key
WHERE b.source_user IS NULL AND s.status='active' AND s.end_date>now() AND u.status='active'
  AND u.remnawave_id=s.remnawave_id AND u.telegram_id IS NOT NULL AND t.is_active AND sq.is_available
  AND s.imported_panel_identity->>'short_uuid'=s.remnawave_short_uuid
  AND (s.imported_panel_identity->>'id')::bigint=s.remnawave_id
  AND (s.imported_panel_identity->>'delivery')::boolean AND (s.imported_panel_identity->>'sync')::boolean
  AND NOT (s.imported_panel_identity->>'review_expiry')::boolean AND NOT s.is_trial
  AND NOT u.imported_trial_used AND NOT u.has_had_paid_subscription
  AND f.data::jsonb->>'local_end' IS NULL
  AND f.data::jsonb->>'panel_status'='ACTIVE' AND (f.data::jsonb->>'panel_end')::timestamptz=s.end_date
  AND (f.data::jsonb->>'hwid')::int=s.device_limit
  AND s.connected_squads::jsonb='[]'::jsonb
  AND NOT EXISTS (SELECT FROM subscription_servers ss WHERE ss.subscription_id=s.id)
ORDER BY s.end_date DESC,s.id;
COMMIT;
