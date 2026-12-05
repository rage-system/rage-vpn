-- Private JSONL input, on a frozen operational copy. Never put the output in version control.
BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL TIME ZONE 'UTC';
\ir ../../../scripts/rage_migration/panel_only_candidates.sql
ORDER BY s.end_date DESC,s.id;
COMMIT;
