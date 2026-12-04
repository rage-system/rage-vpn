-- Запускать psql -XAtq -v ON_ERROR_STOP=1 в отдельном сокете тестового кластера.
-- Вывод — Markdown без данных строк. Секции физических разделов включены в родителя.
BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL search_path=pg_catalog;
SELECT format('SELECT %L || count(*)::text || %L FROM %I.%I',
 '### ' || n.nspname || '.' || c.relname || E'\n\nСтрок: ', E'\n',
 n.nspname,c.relname) || E';\n' ||
 format('SELECT %L', 'Поля (' || 'обязательные отмечены знаком !): ' ||
 (SELECT string_agg(a.attname || ' ' || format_type(a.atttypid,a.atttypmod) ||
 CASE WHEN a.attnotnull THEN '!' ELSE '' END, ', ' ORDER BY a.attnum)
 FROM pg_attribute a WHERE a.attrelid=c.oid AND a.attnum>0 AND NOT a.attisdropped) || E'\n') || E';\n' ||
 format('SELECT %L', 'Ограничения: ' || coalesce((SELECT string_agg(
 regexp_replace(pg_get_constraintdef(k.oid), '''[^'']*''', '''…''', 'g'), ' · ' ORDER BY k.conname)
 FROM pg_constraint k WHERE k.conrelid=c.oid AND k.contype IN ('p','f','u','c','x')), '—') || E'\n') || E';\n' ||
 format('SELECT %L', 'Индексы: ' || coalesce((SELECT string_agg(
 regexp_replace(pg_get_indexdef(i.indexrelid), '''[^'']*''', '''…''','g'), ' · ' ORDER BY i.indexrelid::regclass::text)
 FROM pg_index i WHERE i.indrelid=c.oid), '—') || E'\n') || ';'
FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
WHERE n.nspname NOT LIKE 'pg_%' AND n.nspname<>'information_schema'
 AND c.relkind IN ('r','v','p','m') AND NOT c.relispartition
ORDER BY n.nspname,c.relname
\gexec
COMMIT;
