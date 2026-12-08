-- Read-only metadata inspection. No data rows, secrets, DDL, or role impersonation.
begin read only;
select n.nspname as schema,c.relname as relation,c.relkind,c.relrowsecurity,
 has_table_privilege('anon',c.oid,'SELECT') as anon_read,
 has_table_privilege('anon',c.oid,'INSERT,UPDATE,DELETE') as anon_write,
 has_table_privilege('authenticated',c.oid,'SELECT') as authenticated_read,
 has_table_privilege('authenticated',c.oid,'INSERT,UPDATE,DELETE') as authenticated_write
from pg_class c join pg_namespace n on n.oid=c.relnamespace
where n.nspname in ('public','arena_internal') and c.relkind in ('r','p','v') order by 1,2;
select schemaname,tablename,policyname,roles,cmd,qual,with_check
from pg_policies where schemaname in ('public','arena_internal','storage') order by 1,2,3;
select n.nspname as schema,p.proname,pg_get_function_identity_arguments(p.oid) as args,p.prosecdef,
 has_function_privilege('anon',p.oid,'EXECUTE') as anon_execute,
 has_function_privilege('authenticated',p.oid,'EXECUTE') as authenticated_execute,
 p.proconfig
from pg_proc p join pg_namespace n on n.oid=p.pronamespace
where n.nspname in ('public','arena_internal') order by 1,2,3;
select id,public,file_size_limit,allowed_mime_types from storage.buckets where id='arena-private';
rollback;
