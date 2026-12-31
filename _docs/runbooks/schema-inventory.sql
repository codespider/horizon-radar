-- Read-only schema inventory for comparing a database with what migrations V001-V003 produce.
-- Usage: psql -X -v schema=<public|radar> -f _docs/runbooks/schema-inventory.sql <connection>
-- Only SELECTs; ordering is by name, never by column position (migrations append columns).
\pset tuples_only on
\pset pager off
\pset format unaligned
\echo '== columns: table.column type nullable default'
SELECT c.table_name || '.' || c.column_name || ' ' || c.data_type || ' ' || c.is_nullable || ' ' || coalesce(c.column_default, '-')
FROM information_schema.columns c
WHERE c.table_schema = :'schema' AND c.table_name IN ('ranked_stories', 'story_ratings')
ORDER BY c.table_name, c.column_name;
\echo '== constraints (primary keys, checks, anything else)'
SELECT rel.relname || ' ' || con.contype::text || ' ' || pg_get_constraintdef(con.oid)
FROM pg_constraint con
JOIN pg_class rel ON rel.oid = con.conrelid
JOIN pg_namespace ns ON ns.oid = rel.relnamespace
WHERE ns.nspname = :'schema' AND rel.relname IN ('ranked_stories', 'story_ratings')
ORDER BY rel.relname, con.contype, pg_get_constraintdef(con.oid);
\echo '== indexes (expected: only the two primary-key indexes)'
SELECT tablename || ' ' || regexp_replace(indexdef, ' ON \S+\.', ' ON ')
FROM pg_indexes
WHERE schemaname = :'schema' AND tablename IN ('ranked_stories', 'story_ratings')
ORDER BY tablename, indexname;
\echo '== tables in the schema (expected: ranked_stories, story_ratings, and flyway_schema_history only after adoption)'
SELECT tablename FROM pg_tables WHERE schemaname = :'schema' ORDER BY tablename;
\echo '== owners (compare by hand: local owner is radar, production is radar_dev)'
SELECT tablename || ' owner=' || tableowner FROM pg_tables WHERE schemaname = :'schema' ORDER BY tablename;
\echo '== grants (compare by hand with apps/api/sql/role.sql)'
SELECT table_name || ' ' || grantee || ' ' || privilege_type
FROM information_schema.role_table_grants
WHERE table_schema = :'schema' AND table_name IN ('ranked_stories', 'story_ratings')
  AND grantee NOT IN ('PUBLIC')
ORDER BY table_name, grantee, privilege_type;
