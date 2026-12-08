-- Disposable candidate tests, never run in production.
\set ON_ERROR_STOP on
begin;
create schema lab;
grant usage on schema lab to anon,authenticated,agn_scan_writer;
create function lab.ok(label text,result boolean) returns void language plpgsql security invoker set search_path='' as $$
begin if result is distinct from true then raise exception 'FAIL: %',label;end if;raise notice 'PASS: %',label;end$$;
create function lab.denied(label text,statement text,expected_state text,expected_message text default null) returns void language plpgsql security invoker set search_path='' as $$
declare denied boolean:=false;
begin begin execute statement;exception when others then
 if sqlstate<>expected_state or (expected_message is not null and sqlerrm<>expected_message) then raise;end if;denied:=true;
 end;perform lab.ok(label,denied);end$$;
insert into auth.users(id,email) values ('00000000-0000-4000-8000-000000000001','owner@example.invalid'),('00000000-0000-4000-8000-000000000002','admin@example.invalid'),('00000000-0000-4000-8000-000000000003','other@example.invalid');
update public.profiles set role='developer' where id='00000000-0000-4000-8000-000000000001';
update public.profiles set role='admin' where id='00000000-0000-4000-8000-000000000002';
insert into public.games(id,owner) values('00000000-0000-4000-8000-000000000101','00000000-0000-4000-8000-000000000001');
insert into storage.objects(id,bucket_id,name) values('10000000-0000-4000-8000-000000000001','arena-private','00000000-0000-4000-8000-000000000001/game.zip');
insert into public.versions(id,game_id,label,name,genre,description,kind,path,ai_status,ai_package_sha,ai_score,cqs_status,cqs_score,release_class) values
('20000000-0000-4000-8000-000000000001','00000000-0000-4000-8000-000000000101','1','Synthetic','Arcade','Synthetic test','zip','00000000-0000-4000-8000-000000000001/game.zip','passed',repeat('a',64),90,'completed',80,'prototype');
select lab.ok('legacy demo remains approved',(select count(*)=3 from public.versions where kind='demo' and status='approved'));
set local role authenticated;
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000002',true);
select lab.denied('existing approval RPC blocked without receipt',$$select public.review_version('20000000-0000-4000-8000-000000000001',true,'test')$$,'P0001','Security approval required');
select lab.ok('failed approval leaves no active version',(select active is null from public.games where id='00000000-0000-4000-8000-000000000101'));
select lab.denied('admin cannot directly insert scanner receipt','insert into arena_internal.security_scan121(version_id) values(null)','42501');
select lab.denied('admin cannot read private receipt table','select * from arena_internal.security_scan121','42501');
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000001',true);
select lab.denied('developer cannot accept security review',$$select arena_internal.security_review121('20000000-0000-4000-8000-000000000001',true,'test')$$,'P0001','Security administrator required');
reset role;
select set_config('request.jwt.claim.sub','',true);
set local role agn_scan_writer;
insert into arena_internal.security_scan121(version_id,object_id,package_path,sha,outcome,image) values
('20000000-0000-4000-8000-000000000001','10000000-0000-4000-8000-000000000001','00000000-0000-4000-8000-000000000001/game.zip',repeat('a',64),'detected','clamav/clamav@sha256:'||repeat('b',64));
select lab.denied('scanner cannot edit receipt','update arena_internal.security_scan121 set outcome=''no_detection''','42501');
select lab.denied('scanner cannot read receipt','select * from arena_internal.security_scan121','42501');
select lab.denied('scanner cannot forge recorded time','insert into arena_internal.security_scan121(recorded_at) values(now())','42501');
reset role;
set local role authenticated;
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000002',true);
select lab.denied('detected receipt cannot be accepted',$$select arena_internal.security_review121('20000000-0000-4000-8000-000000000001',true,'test')$$,'P0001','Fresh matching clean receipt required');
reset role;
select set_config('request.jwt.claim.sub','',true);
set local role agn_scan_writer;
insert into arena_internal.security_scan121(version_id,object_id,package_path,sha,outcome,image) values
('20000000-0000-4000-8000-000000000001','10000000-0000-4000-8000-000000000001','00000000-0000-4000-8000-000000000001/game.zip',repeat('c',64),'no_detection','clamav/clamav@sha256:'||repeat('b',64));
reset role;
set local role authenticated;
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000002',true);
select lab.denied('mismatched AI package hash rejected',$$select arena_internal.security_review121('20000000-0000-4000-8000-000000000001',true,'test')$$,'P0001','Fresh matching clean receipt required');
reset role;
select set_config('request.jwt.claim.sub','',true);
set local role agn_scan_writer;
insert into arena_internal.security_scan121(version_id,object_id,package_path,sha,outcome,image) values
('20000000-0000-4000-8000-000000000001','10000000-0000-4000-8000-000000000001','00000000-0000-4000-8000-000000000001/game.zip',repeat('a',64),'no_detection','clamav/clamav@sha256:'||repeat('b',64));
reset role;
set local role authenticated;
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000002',true);
select lab.denied('clean scan without review cannot publish',$$select public.review_version('20000000-0000-4000-8000-000000000001',true,'test')$$,'P0001','Security approval required');
select arena_internal.security_review121('20000000-0000-4000-8000-000000000001',true,'fixture acceptance');
select lab.denied('duplicate review rejected',$$select arena_internal.security_review121('20000000-0000-4000-8000-000000000001',true,'again')$$,'23505');
reset role;
select set_config('request.jwt.claim.sub','',true);
update arena_internal.security_scan121 set recorded_at=clock_timestamp()-interval '25 hours' where id=(select max(id) from arena_internal.security_scan121);
set local role authenticated;
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000002',true);
select lab.denied('stale scan cannot publish',$$select public.review_version('20000000-0000-4000-8000-000000000001',true,'test')$$,'P0001','Security approval required');
reset role;
select set_config('request.jwt.claim.sub','',true);
update arena_internal.security_scan121 set recorded_at=clock_timestamp() where id=(select max(id) from arena_internal.security_scan121);
update storage.objects set id='10000000-0000-4000-8000-000000000002' where id='10000000-0000-4000-8000-000000000001';
set local role authenticated;
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000002',true);
select lab.denied('replaced storage object identity rejected',$$select public.review_version('20000000-0000-4000-8000-000000000001',true,'test')$$,'P0001','Security approval required');
reset role;
select set_config('request.jwt.claim.sub','',true);
update storage.objects set id='10000000-0000-4000-8000-000000000001' where id='10000000-0000-4000-8000-000000000002';
set local role agn_scan_writer;
insert into arena_internal.security_scan121(version_id,object_id,package_path,sha,outcome,image) values
('20000000-0000-4000-8000-000000000001','10000000-0000-4000-8000-000000000001','00000000-0000-4000-8000-000000000001/game.zip',repeat('a',64),'scan_error','clamav/clamav@sha256:'||repeat('b',64));
reset role;
set local role authenticated;
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000002',true);
select lab.denied('new error invalidates previous accepted scan',$$select public.review_version('20000000-0000-4000-8000-000000000001',true,'test')$$,'P0001','Security approval required');
reset role;
select set_config('request.jwt.claim.sub','',true);
set local role agn_scan_writer;
insert into arena_internal.security_scan121(version_id,object_id,package_path,sha,outcome,image) values
('20000000-0000-4000-8000-000000000001','10000000-0000-4000-8000-000000000001','00000000-0000-4000-8000-000000000001/game.zip',repeat('a',64),'no_detection','clamav/clamav@sha256:'||repeat('b',64));
reset role;
set local role authenticated;
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000002',true);
select arena_internal.security_review121('20000000-0000-4000-8000-000000000001',true,'fixture rescan review');
select public.review_version('20000000-0000-4000-8000-000000000001',true,'fixture only');
select lab.ok('valid review permits existing approval RPC',(select status='approved' from public.versions where id='20000000-0000-4000-8000-000000000001'));
select lab.ok('security and publication audit recorded',(select count(*)=3 from public.admin_audit where action in ('security_review121','version_approved')));
reset role;
select set_config('request.jwt.claim.sub','',true);
select lab.denied('approved version identity cannot change',$$update public.versions set path='modified.zip' where id='20000000-0000-4000-8000-000000000001'$$,'P0001','Approved package identity immutable');
set local role anon;
select lab.ok('published fixture is visible',(select count(*)=1 from public.versions where id='20000000-0000-4000-8000-000000000001'));
reset role;
rollback;
\echo PASS: staging publication gate candidate
