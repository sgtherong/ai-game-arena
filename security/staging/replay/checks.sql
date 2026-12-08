-- Catalog invariants and synthetic role tests; no production data.
\set ON_ERROR_STOP on
begin;
create schema lab;
grant usage on schema lab to anon,authenticated;
create function lab.ok(label text,result boolean) returns void language plpgsql security invoker set search_path='' as $$
begin if result is distinct from true then raise exception 'FAIL: %',label;end if;raise notice 'PASS: %',label;end$$;
create function lab.denied(label text,statement text,expected_state text,expected_message text default null) returns void language plpgsql security invoker set search_path='' as $$
declare denied boolean:=false;
begin
 begin execute statement;exception when others then
 if sqlstate<>expected_state or (expected_message is not null and sqlerrm<>expected_message) then raise;end if;
 denied:=true;
 end;
 perform lab.ok(label,denied);
end$$;
select lab.ok('19 public tables with RLS',(select count(*)=19 and bool_and(c.relrowsecurity) from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname='public' and c.relkind='r'));
select lab.ok('14 internal tables with RLS',(select count(*)=14 and bool_and(c.relrowsecurity) from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname='arena_internal' and c.relkind='r'));
select lab.ok('one internal view',(select count(*)=1 from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname='arena_internal' and c.relkind='v'));
select lab.ok('zero public views',(select count(*)=0 from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname='public' and c.relkind in ('v','m')));
select lab.ok('63 public functions, no SECURITY DEFINER',(select count(*)=63 and not bool_or(p.prosecdef) from pg_proc p join pg_namespace n on n.oid=p.pronamespace where n.nspname='public'));
select lab.ok('71 internal functions, 67 SECURITY DEFINER',(select count(*)=71 and count(*) filter(where p.prosecdef)=67 from pg_proc p join pg_namespace n on n.oid=p.pronamespace where n.nspname='arena_internal'));
select lab.ok('no direct ordinary role public table writes',not exists(select 1 from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname='public' and c.relkind='r' and (has_table_privilege('anon',c.oid,'INSERT,UPDATE,DELETE') or has_table_privilege('authenticated',c.oid,'INSERT,UPDATE,DELETE'))));
select lab.ok('no direct ordinary role internal reads or writes',not exists(select 1 from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname='arena_internal' and c.relkind in ('r','v') and (has_table_privilege('anon',c.oid,'SELECT,INSERT,UPDATE,DELETE') or has_table_privilege('authenticated',c.oid,'SELECT,INSERT,UPDATE,DELETE'))));
select lab.ok('private package bucket with 2 MiB limit',(select not public and file_size_limit=2097152 from storage.buckets where id='arena-private'));
select lab.ok('only seeded demo games',(select count(*)=3 from public.games));
select lab.ok('no real accounts',(select count(*)=0 from auth.users));
insert into auth.users(id,email) values
('00000000-0000-4000-8000-000000000001','player-a@example.invalid'),
('00000000-0000-4000-8000-000000000002','player-b@example.invalid'),
('00000000-0000-4000-8000-000000000003','creator-a@example.invalid'),
('00000000-0000-4000-8000-000000000004','creator-b@example.invalid'),
('00000000-0000-4000-8000-000000000005','admin@example.invalid'),
('00000000-0000-4000-8000-000000000006','suspended@example.invalid'),
('00000000-0000-4000-8000-000000000007','suspended-admin@example.invalid');
select lab.ok('profile trigger creates 7 accounts',(select count(*)=7 from public.profiles));
update public.profiles set role='developer' where id in ('00000000-0000-4000-8000-000000000003','00000000-0000-4000-8000-000000000004','00000000-0000-4000-8000-000000000006');
update public.profiles set role='admin' where id in ('00000000-0000-4000-8000-000000000005','00000000-0000-4000-8000-000000000007');
update public.profiles set suspended=true where id in ('00000000-0000-4000-8000-000000000006','00000000-0000-4000-8000-000000000007');
insert into public.games(id,owner,paused) values
('00000000-0000-4000-8000-000000000101','00000000-0000-4000-8000-000000000003',false),
('00000000-0000-4000-8000-000000000102','00000000-0000-4000-8000-000000000004',false);
insert into storage.objects(bucket_id,name) values
('arena-private','00000000-0000-4000-8000-000000000003/a.zip'),
('arena-private','00000000-0000-4000-8000-000000000004/b.zip');
insert into public.game_favorites(user_id,game_id) values('00000000-0000-4000-8000-000000000002','neon');
-- Anonymous
set local role anon;
select set_config('request.jwt.claim.sub','',true);
select lab.ok('anon sees demos only',(select count(*)=3 from public.games));
select lab.ok('anon cannot see unpublished packages',(select count(*)=0 from storage.objects));
select lab.denied('anon cannot read profiles','select * from public.profiles','42501');
select lab.denied('anon cannot invoke favorite RPC',$$select public.favorite_set('neon',true)$$,'42501');
-- Player
reset role;
set local role authenticated;
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000001',true);
select lab.ok('player sees own profile only',(select count(*)=1 from public.profiles));
select lab.ok('player cannot see other favorites',(select count(*)=0 from public.game_favorites));
select lab.denied('player cannot grant self admin',$$update public.profiles set role='admin'$$,'42501');
select lab.denied('player cannot invoke admin update',$$select public.admin_member_update('00000000-0000-4000-8000-000000000002','developer',false)$$,'P0001','Admin required; self changes prohibited');
select public.favorite_set('neon',true);
select public.favorite_set('neon',true);
select lab.ok('favorite RPC idempotent',(select count(*)=1 from public.game_favorites));
select lab.ok('player cannot see admin audit',(select count(*)=0 from public.admin_audit));
-- Creator
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000003',true);
select lab.ok('creator sees own unpublished game and demos',(select count(*)=4 from public.games));
select lab.ok('creator sees own package only',(select count(*)=1 from storage.objects));
select lab.denied('creator cannot insert into another folder',$$insert into storage.objects(bucket_id,name) values('arena-private','00000000-0000-4000-8000-000000000004/blocked.zip')$$,'42501');
insert into storage.objects(bucket_id,name) values('arena-private','00000000-0000-4000-8000-000000000003/new.zip');
select lab.ok('creator own upload allowed',(select count(*)=2 from storage.objects));
-- Suspended
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000006',true);
select lab.denied('suspended creator upload denied',$$insert into storage.objects(bucket_id,name) values('arena-private','00000000-0000-4000-8000-000000000006/blocked.zip')$$,'42501');
select lab.denied('suspended creator favorite denied',$$select public.favorite_set('neon',true)$$,'P0001','Active account required');
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000007',true);
select lab.ok('suspended admin cannot access audit',not public.is_admin() and (select count(*)=0 from public.admin_audit));
-- Administrator
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000005',true);
select lab.ok('active admin sees all games',(select count(*)=5 from public.games));
select lab.denied('admin cannot self-edit',$$select public.admin_member_update('00000000-0000-4000-8000-000000000005','developer',false)$$,'P0001','Admin required; self changes prohibited');
select lab.denied('admin cannot grant admin',$$select public.admin_member_update('00000000-0000-4000-8000-000000000002','admin',false)$$,'P0001','Invalid role');
select public.admin_member_update('00000000-0000-4000-8000-000000000002','developer',false);
select lab.ok('admin action recorded',(select count(*)=1 from public.admin_audit where action='member_update'));
reset role;
select lab.ok('role update applied',(select role='developer' from public.profiles where id='00000000-0000-4000-8000-000000000002'));
rollback;
\echo PASS: replay catalog and selected role matrix
