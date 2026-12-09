-- Disposable replay only. Never apply to a hosted database.
\set ON_ERROR_STOP on
begin;
create schema lab;
grant usage on schema lab to anon,authenticated,service_role;
create function lab.ok(label text,result boolean) returns void language plpgsql security invoker set search_path='' as $$
begin if result is distinct from true then raise exception 'FAIL: %',label;end if;raise notice 'PASS: %',label;end$$;
create function lab.denied(label text,statement text,expected_state text,expected_message text default null) returns void language plpgsql security invoker set search_path='' as $$
declare denied boolean:=false;
begin begin execute statement;exception when others then
 if sqlstate<>expected_state or (expected_message is not null and sqlerrm<>expected_message) then raise;end if;denied:=true;
 end;perform lab.ok(label,denied);end$$;

select lab.ok('worker RPCs inaccessible to browser roles, executable by worker',
 bool_and(not has_function_privilege('anon',f,'EXECUTE') and not has_function_privilege('authenticated',f,'EXECUTE') and has_function_privilege('service_role',f,'EXECUTE')))
from unnest(array['public.ai_review_begin(uuid,uuid)','public.ai_review_finish(uuid,uuid,text,integer,jsonb,text)',
'public.cqs_begin(uuid,uuid)','public.cqs_finish(uuid,uuid,jsonb,jsonb)','public.runtime_claim()','public.runtime_finish(uuid,uuid,text,jsonb)',
'public.ai_reserve99(text,uuid,text)','public.ai_finish99(uuid,boolean,integer,integer)','public.ai_budget_defer99(text,uuid,uuid)']) f;
select lab.ok('runtime lease and package digest hidden at column grant layer',
 not has_column_privilege('authenticated','public.runtime_reviews','lease','SELECT') and
 not has_column_privilege('authenticated','public.runtime_reviews','package_sha','SELECT') and
 has_column_privilege('authenticated','public.runtime_reviews','report','SELECT'));
select lab.ok('private CQS history not directly readable',
 not has_table_privilege('authenticated','arena_internal.cqs_evidence_history104','SELECT'));
insert into auth.users(id,email) values
('00000000-0000-4000-8000-000000000001','player@example.invalid'),
('00000000-0000-4000-8000-000000000002','creator-a@example.invalid'),
('00000000-0000-4000-8000-000000000003','creator-b@example.invalid'),
('00000000-0000-4000-8000-000000000004','admin@example.invalid'),
('00000000-0000-4000-8000-000000000005','suspended-admin@example.invalid');
update public.profiles set role='developer' where id in ('00000000-0000-4000-8000-000000000002','00000000-0000-4000-8000-000000000003');
update public.profiles set role='admin' where id in ('00000000-0000-4000-8000-000000000004','00000000-0000-4000-8000-000000000005');
update public.profiles set suspended=true where id='00000000-0000-4000-8000-000000000005';
insert into public.games(id,owner) values
('readiness-a','00000000-0000-4000-8000-000000000002'),('readiness-b','00000000-0000-4000-8000-000000000003');
insert into public.versions(id,game_id,label,name,genre,description,kind,path,thumb_path) values
('10000000-0000-4000-8000-000000000001','readiness-a','1','Fixture A','Arcade','Synthetic fixture','zip','00000000-0000-4000-8000-000000000002/a.zip','00000000-0000-4000-8000-000000000002/a.png'),
('10000000-0000-4000-8000-000000000002','readiness-b','1','Fixture B','Arcade','Synthetic fixture','zip','00000000-0000-4000-8000-000000000003/b.zip','00000000-0000-4000-8000-000000000003/b.png');
insert into public.cqs_reviews(version_id,owner_id,screenshot_paths,controls,concept,ai_use) values
('10000000-0000-4000-8000-000000000001','00000000-0000-4000-8000-000000000002',array['a.png','b.png','c.png'],'controls','synthetic concept','none'),
('10000000-0000-4000-8000-000000000002','00000000-0000-4000-8000-000000000003',array['d.png','e.png','f.png'],'controls','synthetic concept','none');
insert into public.runtime_reviews(version_id,owner_id,requested_by,package_sha,lease) values
('10000000-0000-4000-8000-000000000001','00000000-0000-4000-8000-000000000002','00000000-0000-4000-8000-000000000004',repeat('a',64),gen_random_uuid()),
('10000000-0000-4000-8000-000000000002','00000000-0000-4000-8000-000000000003','00000000-0000-4000-8000-000000000004',repeat('b',64),gen_random_uuid());
insert into storage.objects(bucket_id,name) values
('arena-private','00000000-0000-4000-8000-000000000002/a.zip'),
('arena-private','00000000-0000-4000-8000-000000000003/b.zip');
set local role anon;
select set_config('request.jwt.claim.sub','',true);
select lab.denied('anonymous CQS rows denied','select version_id from public.cqs_reviews','42501');
select lab.denied('anonymous runtime rows denied','select version_id from public.runtime_reviews','42501');
select lab.ok('anonymous cannot see draft package',(select count(*)=0 from storage.objects where name like '%/a.zip' or name like '%/b.zip'));
reset role;
set local role authenticated;
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000001',true);
select lab.ok('player sees no private CQS or runtime reviews',not exists(select version_id from public.cqs_reviews) and not exists(select version_id from public.runtime_reviews));
select lab.denied('player cannot forge SQS result',$$select public.ai_review_finish(gen_random_uuid(),gen_random_uuid(),'passed',100,'{}'::jsonb,repeat('a',64))$$,'42501');
select lab.denied('player cannot forge CQS result',$$select public.cqs_finish(gen_random_uuid(),gen_random_uuid(),'{}'::jsonb,'{}'::jsonb)$$,'42501');
select lab.denied('player cannot claim QA worker lease','select public.runtime_claim()','42501');
select lab.denied('player cannot call private admin dashboard','select arena_internal.qa_dashboard99()','P0001','Admin required');
select lab.denied('player cannot call settlement center','select public.settlement_center117()','P0001','Developer account required');
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000002',true);
select lab.ok('creator A reads only own CQS review',(select count(*)=1 and bool_and(owner_id=auth.uid()) from public.cqs_reviews));
select lab.ok('creator A reads only own runtime review',(select count(version_id)=1 and bool_and(owner_id=auth.uid()) from public.runtime_reviews));
select lab.denied('creator cannot read worker lease','select lease from public.runtime_reviews','42501');
select lab.denied('creator cannot modify AI status',$$update public.versions set ai_status='passed' where game_id='readiness-a'$$,'42501');
select lab.denied('creator cannot modify CQS score',$$update public.versions set cqs_score=100 where game_id='readiness-a'$$,'42501');
select lab.denied('creator cannot directly edit review evidence',$$update public.cqs_reviews set controls='forged'$$,'42501');
select lab.denied('creator cannot reset foreign evidence',$$select public.cqs_reset104('10000000-0000-4000-8000-000000000002')$$,'P0001','Game owner required');
select lab.denied('direct internal reset has same ownership guard',$$select arena_internal.cqs_reset104('10000000-0000-4000-8000-000000000002')$$,'P0001','Game owner required');
select lab.denied('creator cannot request admin QA',$$select public.runtime_request('10000000-0000-4000-8000-000000000001')$$,'P0001','Admin required');
select lab.denied('creator cannot update AI budget',$$select public.qa_limits99(100,1000,true)$$,'P0001','Admin required');
select lab.ok('creator A can read own package only',(select count(*)=1 and bool_and(name like auth.uid()::text||'/%') from storage.objects));
select lab.denied('creator cannot upload in foreign folder',$$insert into storage.objects(bucket_id,name) values('arena-private','00000000-0000-4000-8000-000000000003/forged.zip')$$,'42501');
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000003',true);
select lab.ok('creator B isolation symmetric',(select count(*)=1 and bool_and(owner_id=auth.uid()) from public.cqs_reviews) and (select count(version_id)=1 and bool_and(owner_id=auth.uid()) from public.runtime_reviews));
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000005',true);
select lab.denied('suspended admin cannot request QA',$$select public.runtime_request('10000000-0000-4000-8000-000000000001')$$,'P0001','Admin required');
select lab.ok('suspended admin cannot see others reviews',not exists(select version_id from public.cqs_reviews) and not exists(select version_id from public.runtime_reviews));
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000004',true);
select lab.ok('active admin sees both review rows',(select count(*)=2 from public.cqs_reviews) and (select count(version_id)=2 from public.runtime_reviews));
select lab.denied('admin browser cannot call worker finish',$$select public.runtime_finish(gen_random_uuid(),gen_random_uuid(),repeat('a',64),'{}'::jsonb)$$,'42501');
select lab.denied('admin cannot approve unscreened ZIP',$$select public.review_version('10000000-0000-4000-8000-000000000001',true,'fixture')$$,'P0001');
reset role;
select lab.ok('denied actions leave versions pending and scores unchanged',(select count(*)=2 and bool_and(status='pending' and ai_status='waiting' and cqs_score is null) from public.versions where game_id in ('readiness-a','readiness-b')));
-- Detect the known historical suspended-owner visibility gap without asserting
-- any hosted database behavior. Tighten only these review policies in the lab.
update public.profiles set suspended=true where id='00000000-0000-4000-8000-000000000002';
set local role authenticated;
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000002',true);
select lab.ok('baseline suspended-owner review visibility reproduced',(select count(*)=1 from public.cqs_reviews) and (select count(version_id)=1 from public.runtime_reviews));
reset role;
alter policy cqs_owner_read on public.cqs_reviews using(arena_internal.is_admin() or (owner_id=auth.uid() and exists(select 1 from public.profiles p where p.id=auth.uid() and not p.suspended and p.role in ('developer','admin'))));
alter policy runtime_owner_read on public.runtime_reviews using(arena_internal.is_admin() or (owner_id=auth.uid() and exists(select 1 from public.profiles p where p.id=auth.uid() and not p.suspended and p.role in ('developer','admin'))));
set local role authenticated;
select lab.ok('candidate suspended owner cannot read reviews',not exists(select version_id from public.cqs_reviews) and not exists(select version_id from public.runtime_reviews));
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000003',true);
select lab.ok('candidate active owner still sees own reviews',(select count(*)=1 from public.cqs_reviews) and (select count(version_id)=1 from public.runtime_reviews));
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000004',true);
select lab.ok('candidate active admin still sees both reviews',(select count(*)=2 from public.cqs_reviews) and (select count(version_id)=2 from public.runtime_reviews));
reset role;
rollback;
\echo PASS: readiness review isolation, worker boundaries and rolled-back suspended-owner policy candidate
