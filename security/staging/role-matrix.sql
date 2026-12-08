-- Synthetic only. No production user records or credentials.
\set ON_ERROR_STOP on
begin;
insert into public.profiles(id,role,suspended) values
('00000000-0000-4000-8000-000000000001','player',false),
('00000000-0000-4000-8000-000000000002','player',false),
('00000000-0000-4000-8000-000000000003','developer',false),
('00000000-0000-4000-8000-000000000004','developer',false),
('00000000-0000-4000-8000-000000000005','admin',false),
('00000000-0000-4000-8000-000000000006','developer',true),
('00000000-0000-4000-8000-000000000007','admin',true);
insert into public.games(id,owner,active,paused) values
('public-game','00000000-0000-4000-8000-000000000003','10000000-0000-4000-8000-000000000001',false),
('draft-game','00000000-0000-4000-8000-000000000004',null,false),
('paused-game','00000000-0000-4000-8000-000000000004','10000000-0000-4000-8000-000000000003',true);
insert into public.versions(id,game_id,status,path,thumb_path) values
('10000000-0000-4000-8000-000000000001','public-game','approved','00000000-0000-4000-8000-000000000003/public.zip',null),
('10000000-0000-4000-8000-000000000002','draft-game','pending','00000000-0000-4000-8000-000000000004/draft.zip',null),
('10000000-0000-4000-8000-000000000003','paused-game','approved','00000000-0000-4000-8000-000000000004/paused.zip',null),
('10000000-0000-4000-8000-000000000004','public-game','superseded','00000000-0000-4000-8000-000000000003/old.zip',null);
insert into storage.objects(bucket_id,name) select 'arena-private',path from public.versions;
insert into storage.objects(bucket_id,name) values('other-bucket','00000000-0000-4000-8000-000000000003/other.zip');
insert into public.game_favorites values('00000000-0000-4000-8000-000000000002','public-game');
insert into public.admin_audit(actor,action,target,detail) values('00000000-0000-4000-8000-000000000005','fixture','fixture','synthetic');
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
-- Anonymous
set local role anon;
select set_config('request.jwt.claim.sub','',true);
select lab.ok('anon sees only visible game',(select count(*) from public.games)=1);
select lab.ok('anon sees only approved visible version',(select count(*) from public.versions)=1);
select lab.ok('anon reads only approved package in modeled policy',(select count(*) from storage.objects)=1);
select lab.denied('anon cannot read profiles','select * from public.profiles','42501');
select lab.denied('anon cannot execute favorite RPC',$$select public.favorite_set('public-game',true)$$,'42501');
-- Player A
reset role;
set local role authenticated;
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000001',true);
select lab.ok('player sees own profile only',(select count(*) from public.profiles)=1);
select lab.ok('player cannot see player B favorites',(select count(*) from public.game_favorites)=0);
select lab.denied('player cannot modify role directly',$$update public.profiles set role='admin'$$,'42501');
select lab.denied('player cannot invoke admin update',$$select public.admin_member_update('00000000-0000-4000-8000-000000000002','developer',false)$$,'P0001','Admin required; self changes prohibited');
select lab.denied('player cannot upload package',$$insert into storage.objects(bucket_id,name) values('arena-private','00000000-0000-4000-8000-000000000001/test.zip')$$,'42501');
select public.favorite_set('public-game',true);
select lab.ok('player can favorite visible game',(select count(*) from public.game_favorites)=1);
select public.favorite_set('public-game',true);
select lab.ok('favorite idempotent',(select count(*) from public.game_favorites)=1);
select lab.denied('player cannot favorite hidden game',$$select public.favorite_set('draft-game',true)$$,'P0001','Game unavailable');
select lab.ok('player cannot see admin audit',(select count(*) from public.admin_audit)=0);
-- Player B
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000002',true);
select lab.ok('player B sees own favorites only',(select count(*) from public.game_favorites)=1 and not exists(select 1 from public.game_favorites where user_id='00000000-0000-4000-8000-000000000001'));
-- Developer A
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000003',true);
select lab.ok('creator A cannot see creator B draft or paused game',(select count(*) from public.games)=1);
select lab.ok('creator A can see own superseded version',(select count(*) from public.versions)=2);
insert into storage.objects(bucket_id,name) values('arena-private','00000000-0000-4000-8000-000000000003/new.zip');
select lab.ok('creator A upload own folder',(select count(*) from storage.objects where name like '%/new.zip')=1);
select lab.denied('creator A cannot upload to creator B folder',$$insert into storage.objects(bucket_id,name) values('arena-private','00000000-0000-4000-8000-000000000004/bad.zip')$$,'42501');
select lab.denied('creator A cannot upload other bucket',$$insert into storage.objects(bucket_id,name) values('other-bucket','00000000-0000-4000-8000-000000000003/bad.zip')$$,'42501');
with changed as (update storage.objects set name='renamed.zip' where name like '%/new.zip' returning id) select lab.ok('storage UPDATE blocked by absence of RLS policy',count(*)=0) from changed;
with changed as (delete from storage.objects where name like '%/new.zip' returning id) select lab.ok('storage DELETE blocked by absence of RLS policy',count(*)=0) from changed;
-- Developer B
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000004',true);
select lab.ok('creator B sees own draft and paused game',(select count(*) from public.games)=3);
select lab.ok('creator B can see own unpublished package',(select count(*) from storage.objects)=3);
select lab.ok('creator B cannot read creator A unreviewed upload',not exists(select 1 from storage.objects where name like '%/new.zip'));
-- Suspended developer
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000006',true);
select lab.denied('suspended developer upload denied',$$insert into storage.objects(bucket_id,name) values('arena-private','00000000-0000-4000-8000-000000000006/test.zip')$$,'42501');
select lab.denied('suspended favorite RPC denied',$$select public.favorite_set('public-game',true)$$,'P0001','Active account required');
-- Suspended administrator
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000007',true);
select lab.ok('suspended admin not privileged',not public.is_admin());
select lab.ok('suspended admin audit hidden',(select count(*) from public.admin_audit)=0);
select lab.denied('suspended admin member update denied',$$select public.admin_member_update('00000000-0000-4000-8000-000000000002','developer',false)$$,'P0001','Admin required; self changes prohibited');
-- Active administrator
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000005',true);
select lab.ok('admin sees all games',(select count(*) from public.games)=3);
select lab.ok('admin sees audit',(select count(*) from public.admin_audit)=1);
select lab.denied('admin cannot self-edit',$$select public.admin_member_update('00000000-0000-4000-8000-000000000005','developer',false)$$,'P0001','Admin required; self changes prohibited');
select lab.denied('admin cannot grant admin role',$$select public.admin_member_update('00000000-0000-4000-8000-000000000002','admin',false)$$,'P0001','Invalid role');
select public.admin_member_update('00000000-0000-4000-8000-000000000002','developer',false);
select lab.ok('authorized admin update adds audit',(select count(*) from public.admin_audit)=2);
reset role;
select lab.ok('authorized member role change persisted',(select role from public.profiles where id='00000000-0000-4000-8000-000000000002')='developer');
rollback;
\echo PASS: synthetic RLS and RPC role matrix; not full Supabase staging
