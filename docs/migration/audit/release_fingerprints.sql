-- Run with psql -XAtq -v ON_ERROR_STOP=1 on both frozen copies of the bot DB.
BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL TIME ZONE 'UTC';
SET LOCAL DateStyle = 'ISO, YMD';
SET LOCAL bytea_output = 'hex';
SELECT format(
    'SELECT %L, count(*), encode(sha256(convert_to(coalesce(string_agg(h, '''' ORDER BY h COLLATE "C"), ''''), ''UTF8'')), ''hex'')
     FROM (SELECT encode(sha256(convert_to(to_jsonb(t)::text, ''UTF8'')), ''hex'') AS h FROM %I.%I t) r',
    schemaname || '.' || tablename, schemaname, tablename
) FROM pg_tables WHERE schemaname IN ('public', 'rage_import') ORDER BY schemaname COLLATE "C", tablename COLLATE "C"
\gexec
SELECT format('SELECT %L, last_value, is_called FROM %I.%I',
              schemaname || '.' || sequencename, schemaname, sequencename)
FROM pg_sequences WHERE schemaname IN ('public', 'rage_import') ORDER BY schemaname COLLATE "C", sequencename COLLATE "C"
\gexec
COMMIT;
