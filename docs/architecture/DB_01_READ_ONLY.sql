BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;

SELECT version_num AS alembic_revision FROM public.alembic_version ORDER BY version_num;

SELECT attname AS column_name,
       format_type(atttypid, atttypmod) AS data_type,
       attnotnull AS not_null
FROM pg_attribute
WHERE attrelid = 'public.users'::regclass AND attnum > 0 AND NOT attisdropped
ORDER BY attnum;

SELECT conname AS constraint_name, pg_get_constraintdef(oid) AS definition
FROM pg_constraint
WHERE conrelid = 'public.users'::regclass
ORDER BY conname;

SELECT c.relname AS index_name,
       i.indisvalid AS valid,
       pg_get_indexdef(i.indexrelid) AS definition
FROM pg_index AS i
JOIN pg_class AS c ON c.oid = i.indexrelid
WHERE i.indrelid = 'public.users'::regclass
ORDER BY c.relname;

SELECT tgname AS trigger_name,
       tgenabled AS enabled,
       pg_get_triggerdef(oid) AS definition,
       pg_get_functiondef(tgfoid) AS function_definition
FROM pg_trigger
WHERE tgrelid = 'public.users'::regclass AND NOT tgisinternal
ORDER BY tgname;

SELECT 'username' AS identifier, count(*) AS duplicate_active_groups
FROM (
    SELECT username FROM public.users WHERE deleted_at IS NULL
    GROUP BY username HAVING count(*) > 1
) AS duplicates
UNION ALL
SELECT 'email', count(*)
FROM (
    SELECT email FROM public.users WHERE deleted_at IS NULL
    GROUP BY email HAVING count(*) > 1
) AS duplicates;

COMMIT;
