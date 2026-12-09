-- Synthetic catalog only, no row values emitted.
\set ON_ERROR_STOP on
set timezone='UTC';
select format('select %L,count(*),md5(coalesce(string_agg(md5(to_jsonb(t)::text), '','' order by md5(to_jsonb(t)::text)),'''')) from %I.%I t',n.nspname||'.'||c.relname,n.nspname,c.relname)
from pg_catalog.pg_class c join pg_catalog.pg_namespace n on n.oid=c.relnamespace
where n.nspname in ('public','arena_internal','auth','storage') and c.relkind in ('r','p')
order by n.nspname,c.relname
\gexec
