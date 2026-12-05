-- Run with psql -v ON_ERROR_STOP=1 -v approved_plan=<verified hash> only on the working copy.
-- The sealed source and rehearsals keep their original guard.
BEGIN;
LOCK TABLE rage_import.run IN EXCLUSIVE MODE;
CREATE TEMP TABLE authorised_plan(hash text) ON COMMIT DROP;
INSERT INTO authorised_plan VALUES (:'approved_plan');
DO $release$
BEGIN
    IF current_database() <> 'remnawave_bot'
        OR (SELECT count(*) FROM rage_import.run) <> 1
        OR NOT EXISTS (SELECT FROM rage_import.run JOIN authorised_plan ON plan_hash=hash WHERE NOT runtime_released)
        OR NOT EXISTS (SELECT FROM pg_constraint WHERE conrelid='rage_import.run'::regclass
            AND conname='run_runtime_released_check' AND pg_get_constraintdef(oid)='CHECK ((NOT runtime_released))')
    THEN RAISE EXCEPTION 'Unexpected database, plan or import guard'; END IF;
    IF (SELECT count(*) FROM rage_import.facts WHERE kind='review.undelivered_order') <> 1
        OR (SELECT count(*) FROM rage_delivery.reviewed_payment) <> 1
        OR NOT EXISTS (
            SELECT FROM rage_import.facts f JOIN rage_delivery.reviewed_payment j
            ON j.order_hash=encode(sha256(convert_to(f.source_key,'UTF8')),'hex')
            JOIN subscriptions s ON s.id=j.subscription_id AND s.user_id=j.user_id AND s.remnawave_id=j.panel_id
            JOIN transactions t ON t.id=j.transaction_id AND t.user_id=j.user_id
            WHERE f.kind='review.undelivered_order' AND f.data::jsonb->>'event_id'=t.external_id
            AND (f.data::jsonb->>'amount_minor')::integer=24900 AND t.amount_kopeks=-24900 AND t.is_completed
            AND t.payment_method='freekassa' AND t.type='subscription_payment' AND s.status='active'
            AND s.device_limit=2 AND s.start_date=j.issued_at AND s.end_date=j.issued_at+interval '30 days')
    THEN RAISE EXCEPTION 'Historical paid obligation not reconciled'; END IF;
    IF EXISTS (SELECT FROM rage_delivery.guards)
        OR EXISTS (SELECT FROM subscriptions s JOIN users u ON u.id=s.user_id WHERE u.status='active'
            AND s.status IN ('active','trial') AND s.end_date>clock_timestamp()
            AND s.imported_panel_identity::jsonb @> '{"delivery":true,"sync":true}'
            AND (s.imported_panel_identity->>'public_code' IS NULL OR NOT EXISTS (
                SELECT FROM rage_delivery.aliases a WHERE a.subscription_id=s.id AND a.enabled
                  AND a.code_hash=encode(sha256(convert_to(s.imported_panel_identity->>'public_code','UTF8')),'hex'))))
        OR EXISTS (SELECT FROM subscriptions s WHERE s.imported_panel_identity::jsonb @> '{"delivery":false}'
            AND s.imported_panel_identity::jsonb ? 'public_code')
        OR (SELECT count(*) FROM system_settings WHERE key='REMNAWAVE_READ_ONLY' AND value='true')<>1
        OR (SELECT count(*) FROM system_settings WHERE key='REMNAWAVE_AUTO_SYNC_ENABLED' AND value='false')<>1
    THEN RAISE EXCEPTION 'Unresolved subscriptions or runtime settings'; END IF;
END $release$;
ALTER TABLE rage_import.run DROP CONSTRAINT run_runtime_released_check;
UPDATE system_settings SET value='false',updated_at=now() WHERE key='REMNAWAVE_READ_ONLY';
UPDATE rage_import.run SET runtime_released=true WHERE plan_hash IN (SELECT hash FROM authorised_plan);
COMMIT;
