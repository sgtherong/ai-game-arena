-- Restored synthetic database only. Tests do not persist changes.
\set ON_ERROR_STOP on
begin;
create schema lab_restore;
grant usage on schema lab_restore to anon,authenticated;
create function lab_restore.ok(label text,result boolean) returns void language plpgsql security invoker set search_path='' as $$
begin if result is distinct from true then raise exception 'FAIL: %',label;end if;raise notice 'PASS: %',label;end$$;
create function lab_restore.denied(label text,statement text) returns void language plpgsql security invoker set search_path='' as $$
declare denied boolean:=false;
begin
 begin execute statement;exception when insufficient_privilege then denied:=true;end;
 perform lab_restore.ok(label,denied);
end$$;
select lab_restore.ok('restored 19 public RLS tables',(select count(*)=19 and bool_and(c.relrowsecurity) from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname='public' and c.relkind='r'));
select lab_restore.ok('restored 14 internal RLS tables',(select count(*)=14 and bool_and(c.relrowsecurity) from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname='arena_internal' and c.relkind='r'));
select lab_restore.ok('restored 63 public functions without definer',(select count(*)=63 and not bool_or(p.prosecdef) from pg_proc p join pg_namespace n on n.oid=p.pronamespace where n.nspname='public'));
select lab_restore.ok('restored 71 internal functions, 67 definer',(select count(*)=71 and count(*) filter(where p.prosecdef)=67 from pg_proc p join pg_namespace n on n.oid=p.pronamespace where n.nspname='arena_internal'));
select lab_restore.ok('restored synthetic accounts',(select count(*)=2 from auth.users));
select lab_restore.ok('restored synthetic profiles',(select count(*)=2 from public.profiles));
select lab_restore.ok('restored demo and synthetic game',(select count(*)=4 from public.games));
select lab_restore.ok('restored private bucket',(select not public and file_size_limit=2097152 from storage.buckets where id='arena-private'));
select lab_restore.ok('restored storage metadata only',(select count(*)=1 from storage.objects));
select lab_restore.ok('restored favorite',(select count(*)=1 from public.game_favorites));
set local role anon;
select set_config('request.jwt.claim.sub','',true);
select lab_restore.ok('restored anon sees demos only',(select count(*)=3 from public.games));
select lab_restore.ok('restored anon sees no package metadata',(select count(*)=0 from storage.objects));
select lab_restore.denied('restored anon profile denial','select * from public.profiles');
reset role;
set local role authenticated;
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000001',true);
select lab_restore.ok('restored player sees own profile',(select count(*)=1 from public.profiles));
select lab_restore.ok('restored player sees own favorite',(select count(*)=1 from public.game_favorites));
select lab_restore.denied('restored player role write denial','update public.profiles set role=''admin''');
select public.favorite_set('neon',true);
select lab_restore.ok('restored favorite RPC idempotent',(select count(*)=1 from public.game_favorites));
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000002',true);
select lab_restore.ok('restored creator sees own package',(select count(*)=1 from storage.objects));
select lab_restore.ok('restored creator sees own game',(select count(*)=4 from public.games));
select lab_restore.denied('restored creator cross-folder denial',$$insert into storage.objects(bucket_id,name) values('arena-private','00000000-0000-4000-8000-000000000001/blocked.zip')$$);
rollback;
\echo PASS: 20 restored catalog/data/role assertions
