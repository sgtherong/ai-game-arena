-- Disposable synthetic source rows only. No production export.
\set ON_ERROR_STOP on
begin;
insert into auth.users(id,email) values
('00000000-0000-4000-8000-000000000001','owner@example.invalid'),
('00000000-0000-4000-8000-000000000002','reviewer@example.invalid');
update public.profiles set role='developer' where id='00000000-0000-4000-8000-000000000001';
update public.profiles set role='admin' where id='00000000-0000-4000-8000-000000000002';
insert into public.games(id,owner) values('00000000-0000-4000-8000-000000000101','00000000-0000-4000-8000-000000000001');
insert into storage.objects(id,bucket_id,name) values('10000000-0000-4000-8000-000000000001','arena-private','00000000-0000-4000-8000-000000000001/game.zip');
insert into public.versions(id,game_id,label,name,genre,description,kind,path,ai_status,ai_package_sha,ai_score,cqs_status,cqs_score,release_class) values
('20000000-0000-4000-8000-000000000001','00000000-0000-4000-8000-000000000101','1','Synthetic','Arcade','Synthetic test','zip','00000000-0000-4000-8000-000000000001/game.zip','passed',repeat('a',64),90,'completed',80,'prototype');
set local role agn_scan_writer;
insert into arena_internal.security_scan121(version_id,object_id,package_path,sha,outcome,image) values
('20000000-0000-4000-8000-000000000001','10000000-0000-4000-8000-000000000001','00000000-0000-4000-8000-000000000001/game.zip',repeat('a',64),'detected','clamav/clamav@sha256:'||repeat('b',64));
reset role;
set local role authenticated;
do $$begin perform set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000002',true);perform arena_internal.security_review121('20000000-0000-4000-8000-000000000001',false,'synthetic private review note');perform public.portal_record(gen_random_uuid(),gen_random_uuid(),'pv','home');end$$;
reset role;
-- Allowlisted fields only; no arbitrary free text or file paths.
select coalesce(json_agg(e order by e->>'id'),'[]'::json) from (
 select json_build_object('id','scan:'||id,'event','scan_'||outcome,'at',floor(extract(epoch from recorded_at))::bigint,'actor',null,'subject',version_id::text,'sha256',sha) e from arena_internal.security_scan121
 union all
 select json_build_object('id','review:'||r.scan_id,'event','review_'||r.decision,'at',floor(extract(epoch from r.reviewed_at))::bigint,'actor',r.reviewer::text,'subject',s.version_id::text,'sha256',s.sha) from arena_internal.security_review121 r join arena_internal.security_scan121 s on s.id=r.scan_id
 union all
 select json_build_object('id','admin:'||id,'event',action,'at',floor(extract(epoch from created))::bigint,'actor',actor::text,'subject',target,'sha256',null) from public.admin_audit where action in ('version_approved','version_rejected')
 union all
 select json_build_object('id','observation:'||id,'event','portal_observation','at',floor(extract(epoch from recorded_at))::bigint,'actor',actor::text,'subject',coalesce(game_id,'route:'||route),'sha256',null) from arena_internal.portal_observations121
) x;
rollback;
