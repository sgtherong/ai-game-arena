\set ON_ERROR_STOP on
begin;

create schema lab;
grant usage on schema lab to anon, authenticated, service_role;
create function lab.ok(label text, result boolean) returns void language plpgsql security invoker set search_path='' as $$
begin
  if result is distinct from true then raise exception 'FAIL: %',label; end if;
  raise notice 'PASS: %',label;
end
$$;
create function lab.denied(label text, statement text, expected_state text) returns void
language plpgsql security invoker set search_path='' as $$
begin
  execute statement;
  raise exception 'FAIL: %',label;
exception when others then
  if sqlstate <> expected_state then raise; end if;
  raise notice 'PASS: %',label;
end
$$;

insert into auth.users(id,email) values
('00000000-0000-4000-8000-000000000081','reader@example.invalid'),
('00000000-0000-4000-8000-000000000082','author-a@example.invalid'),
('00000000-0000-4000-8000-000000000083','author-b@example.invalid'),
('00000000-0000-4000-8000-000000000084','reviewer@example.invalid'),
('00000000-0000-4000-8000-000000000085','paused-author@example.invalid');
update public.profiles set role='developer' where right(id::text,2) in ('82','83','85');
update public.profiles set role='admin' where right(id::text,2)='84';
update public.profiles set suspended=true where right(id::text,2)='85';

insert into public.games(id,owner,paused) values
('version-read-a','00000000-0000-4000-8000-000000000082',false),
('version-read-b','00000000-0000-4000-8000-000000000083',false),
('version-read-hidden','00000000-0000-4000-8000-000000000085',false),
('version-read-paused','00000000-0000-4000-8000-000000000082',true);
insert into public.versions
  (id,game_id,label,name,genre,description,kind,status,url,path,thumb_path,notes,reason,ai_report,ai_package_sha)
values
('10000000-0000-4000-8000-000000000081','version-read-a','1','Synthetic ZIP','Arcade','Fixture','zip','approved',null,
 '00000000-0000-4000-8000-000000000082/active.zip','00000000-0000-4000-8000-000000000082/thumb.png',
 'fixture-private-notes','fixture-private-reason','{"reason":"fixture-private-report"}',repeat('a',64)),
('10000000-0000-4000-8000-000000000082','version-read-a','2','Pending ZIP','Arcade','Fixture','zip','pending',null,
 '00000000-0000-4000-8000-000000000082/draft.zip',null,null,null,null,null),
('10000000-0000-4000-8000-000000000083','version-read-b','1','Synthetic HTTPS','Puzzle','Fixture','url','approved',
 'https://example.invalid/game',null,null,null,null,null,null),
('10000000-0000-4000-8000-000000000084','version-read-a','0','Inactive approved row','Arcade','Fixture','zip','approved',null,
 '00000000-0000-4000-8000-000000000082/inactive.zip',null,null,null,null,null),
('10000000-0000-4000-8000-000000000085','version-read-hidden','1','Suspended owner','Puzzle','Fixture','url','approved',
 'https://example.invalid/hidden',null,null,null,null,null,null),
('10000000-0000-4000-8000-000000000086','version-read-paused','1','Paused game','Puzzle','Fixture','url','approved',
 'https://example.invalid/paused',null,null,null,null,null,null);
update public.games g set active=v.id from public.versions v where g.id=v.game_id and v.label='1' and g.id like 'version-read-%';

insert into storage.objects(bucket_id,name) values
('arena-private','00000000-0000-4000-8000-000000000082/active.zip'),
('arena-private','00000000-0000-4000-8000-000000000082/thumb.png'),
('arena-private','00000000-0000-4000-8000-000000000082/draft.zip'),
('arena-private','00000000-0000-4000-8000-000000000082/inactive.zip');
insert into arena_internal.showcase112(version_id,creator_name,release_notes)
values ('10000000-0000-4000-8000-000000000081','Fixture Studio','Fixture public change');

select lab.ok('no effective browser table or column SELECT',
  not has_table_privilege('anon','public.versions','SELECT')
  and not has_any_column_privilege('anon','public.versions','SELECT')
  and not has_table_privilege('authenticated','public.versions','SELECT')
  and not has_any_column_privilege('authenticated','public.versions','SELECT'));
select lab.ok('each browser RPC runs as invoker with empty search path',(
  select count(*)=4 and bool_and(not p.prosecdef and p.proconfig @> array['search_path=""'])
  from pg_proc p join pg_namespace n on n.oid=p.pronamespace
  where n.nspname='public' and p.proname in ('published_versions','published_version_play','version_reviews','showcase_publish')));

set local role anon;
select set_config('request.jwt.claim.sub','',true);
select lab.denied('anon raw versions query denied','select * from public.versions','42501');
select lab.denied('anon private RPC denied','select public.version_reviews()','42501');
select lab.ok('anon public catalog and detail agree on exact active row',(
  select count(*)=2 and bool_and(item->>'id'=public.game_detail112(item->>'game_id')->>'version_id')
  from jsonb_array_elements(public.published_versions()) item where item->>'game_id' like 'version-read-%'));
select lab.ok('anon catalog omits raw fields and review markers',
  public.published_versions()::text not like '%fixture-private-%'
  and not exists (select 1 from jsonb_array_elements(public.published_versions()) item
  where item ?| array['notes','reason','ai_report','ai_job','ai_package_sha','path']));
select lab.ok('public play returns reviewed notes and excludes package material without play',
  public.published_version_play('version-read-a','10000000-0000-4000-8000-000000000081')
    = '{"release_notes":"Fixture public change","url":null}'::jsonb);
select lab.ok('HTTPS playback remains available to anon',
  public.published_version_play('version-read-b','10000000-0000-4000-8000-000000000083')->>'url'
    = 'https://example.invalid/game');
select lab.ok('public storage policy still reads active assets only',(
  select count(*)=2 from storage.objects where name like '00000000-0000-4000-8000-000000000082/%'));
reset role;

set local role authenticated;
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000081',true);
select lab.denied('player raw explicit column denied','select ai_report from public.versions','42501');
select lab.denied('player protected table embed denied','select g.id,v.notes from public.games g join public.versions v on v.id=g.active','42501');
select lab.denied('player cannot request admin projection','select public.version_reviews(true)','42501');
select lab.ok('player cannot read private versions',public.version_reviews()='[]'::jsonb);
select public.start_play('10000000-0000-4000-8000-000000000081') as synthetic_play \gset
select lab.ok('player gets the reviewed digest only for own open play',
  public.published_version_play('version-read-a','10000000-0000-4000-8000-000000000081',:'synthetic_play')->>'ai_package_sha'=repeat('a',64));

select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000082',true);
select lab.ok('developer sees own history and reports through private RPC',
  public.version_reviews(false,'10000000-0000-4000-8000-000000000081')->0->'ai_report'->>'reason'='fixture-private-report');
select lab.ok('developer cannot select another developer version',
  public.version_reviews(false,'10000000-0000-4000-8000-000000000083')='[]'::jsonb);
select lab.ok('developer cannot use another user open play',
  not (public.published_version_play('version-read-a','10000000-0000-4000-8000-000000000081',:'synthetic_play') ? 'path'));
select lab.denied('developer cannot set another version release text',
  $$select public.showcase_publish('10000000-0000-4000-8000-000000000083','fixture',false,'fixture')$$,'P0001');
select lab.ok('developer can update explicit public release text',
  public.showcase_publish('10000000-0000-4000-8000-000000000081','Fixture Studio',false,'Updated public note')->>'release_notes'
    = 'Updated public note');

select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000084',true);
select lab.ok('admin has pending queue and private notes via protected RPC',(
  select count(*)=1 from jsonb_array_elements(public.version_reviews(true,null,'pending',100)) item
  where item->>'game_id'='version-read-a'));
select lab.denied('admin browser still cannot select unrestricted version rows','select * from public.versions','42501');
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000085',true);
select lab.ok('suspended owner cannot read owner projection',public.version_reviews()='[]'::jsonb);
reset role;

set local role service_role;
select lab.ok('service role retains review source SELECT',
  (select ai_report->>'reason'='fixture-private-report' from public.versions
   where id='10000000-0000-4000-8000-000000000081'));
reset role;

select set_config('request.jwt.claim.sub','',true);
update public.versions
set ai_status='passed', ai_score=90, ai_package_sha=repeat('b',64),
    cqs_status='completed', cqs_score=80, cqs_grade='A', release_class='service'
where id='10000000-0000-4000-8000-000000000082';
set local role authenticated;
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000084',true);
select public.review_version('10000000-0000-4000-8000-000000000082',true,'Synthetic approval');
reset role;
select lab.ok('review RPC records approval and supersedes previous version',
  exists(select 1 from public.admin_audit where action='version_approved'
         and target='10000000-0000-4000-8000-000000000082')
  and (select status='superseded' from public.versions where id='10000000-0000-4000-8000-000000000081'));
set local role anon;
select set_config('request.jwt.claim.sub','',true);
select lab.ok('catalog and detail switch to the same replacement version',
  public.game_detail112('version-read-a')->>'version_id'='10000000-0000-4000-8000-000000000082'
  and exists(select 1 from jsonb_array_elements(public.published_versions()) item
    where item->>'game_id'='version-read-a' and item->>'id'='10000000-0000-4000-8000-000000000082'));
select lab.ok('old public play and package access are withdrawn',
  public.published_version_play('version-read-a','10000000-0000-4000-8000-000000000081') is null
  and not exists(select 1 from storage.objects where name like '%/active.zip'));
reset role;
rollback;
\echo PASS: version grants, public reads, private role checks and storage cutover
