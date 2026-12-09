-- Metadata-only query. No application rows, secrets, table names or function bodies.
-- Run only on an explicitly selected authorized database.
begin read only;
set local statement_timeout='10s';
set local search_path=pg_catalog;
with rel as (
 select n.nspname as schema_name,c.oid,c.relrowsecurity,c.relkind
 from pg_catalog.pg_class c join pg_catalog.pg_namespace n on n.oid=c.relnamespace
 where n.nspname in ('public','arena_internal') and c.relkind in ('r','p','v','m')
), funcs as (
 select n.nspname as schema_name,p.prosecdef
 from pg_catalog.pg_proc p join pg_catalog.pg_namespace n on n.oid=p.pronamespace
 where n.nspname in ('public','arena_internal') and p.prokind='f'
), scopes as (
 select nspname as name from pg_catalog.pg_namespace where nspname in ('public','arena_internal')
), counts as (
 select s.name as schema_name,
 (select count(*) from rel r where r.schema_name=s.name and r.relkind in ('r','p')) as tables,
 (select count(*) from rel r where r.schema_name=s.name and r.relkind in ('r','p') and r.relrowsecurity) as rls_tables,
 (select count(*) from rel r where r.schema_name=s.name and r.relkind in ('v','m')) as views,
 (select count(*) from funcs f where f.schema_name=s.name) as functions,
 (select count(*) from funcs f where f.schema_name=s.name and f.prosecdef) as security_definer,
 (select count(*) from rel r where r.schema_name=s.name and r.relkind in ('r','p') and exists(
   select 1 from unnest(array['anon','authenticated']) a(role_name)
   cross join unnest(array['INSERT','UPDATE','DELETE','TRUNCATE']) v(priv)
   where pg_catalog.has_table_privilege(a.role_name,r.oid,v.priv)
 )) as ordinary_role_writable_tables
 from scopes s
)
select jsonb_build_object('schema',1,'source','postgres_catalog_query','environment','unclassified',
 'captured_at',to_char(clock_timestamp() at time zone 'UTC','YYYY-MM-DD"T"HH24:MI:SS"Z"'),
 'migration_count',null::integer,
 'schemas',coalesce((select jsonb_agg(to_jsonb(c) order by schema_name) from counts c),'[]'::jsonb),
 'auth_storage_verified',false,'backup_restore_verified',false,'publication_authority',false) as snapshot;
commit;
