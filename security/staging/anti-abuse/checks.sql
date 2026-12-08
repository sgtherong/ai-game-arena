-- Synthetic accounts and fixtures only.
\set ON_ERROR_STOP on
begin;
create schema lab;
grant usage on schema lab to anon,authenticated;
create function lab.ok(label text,result boolean) returns void language plpgsql security invoker set search_path='' as $$
begin if result is distinct from true then raise exception 'FAIL: %',label;end if;raise notice 'PASS: %',label;end$$;
create function lab.denied(label text,statement text,expected_state text,expected_message text default null) returns void language plpgsql security invoker set search_path='' as $$
declare denied boolean:=false;
begin begin execute statement;exception when others then
 if sqlstate<>expected_state or (expected_message is not null and sqlerrm<>expected_message) then raise;end if;denied:=true;
 end;perform lab.ok(label,denied);end$$;
insert into auth.users(id,email) values
('00000000-0000-4000-8000-000000000001','player@example.invalid'),
('00000000-0000-4000-8000-000000000002','other@example.invalid'),
('00000000-0000-4000-8000-000000000003','admin@example.invalid'),
('00000000-0000-4000-8000-000000000004','suspended@example.invalid'),
('00000000-0000-4000-8000-000000000005','limited@example.invalid');
update public.profiles set role='admin' where id='00000000-0000-4000-8000-000000000003';
update public.profiles set suspended=true where id='00000000-0000-4000-8000-000000000004';
-- Seed a legacy record (not certified) and an expired active observation for the player.
insert into public.plays(user_id,version_id,started,ended,seconds,inputs,completed)
select '00000000-0000-4000-8000-000000000001',active,now()-interval '3 days',now()-interval '3 days'+interval '60 seconds',60,3,true from public.games where id='neon';
insert into public.plays(user_id,version_id,started)
select '00000000-0000-4000-8000-000000000001',active,now()-interval '31 minutes' from public.games where id='neon';
-- Seed 20 completed observations for rate limit without tripping legacy insert threshold.
insert into public.plays(user_id,version_id,started,ended,seconds,inputs,completed)
select '00000000-0000-4000-8000-000000000005',g.active,now()-interval '30 minutes',now()-interval '29 minutes',1,0,false from public.games g cross join generate_series(1,20) n where g.id='neon';
set local role anon;
select set_config('request.jwt.claim.sub','',true);
select lab.denied('anonymous cannot start play',$$select public.start_play((select active from public.games where id='neon'))$$,'42501');
select lab.ok('anonymous portal event ignored',not public.portal_record(gen_random_uuid(),gen_random_uuid(),'pv','home'));
reset role;
set local role authenticated;
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000001',true);
select public.start_play((select active from public.games where id='neon'));
select lab.ok('stale session retired and one active observation',(select count(*)=1 from public.plays where ended is null));
select lab.denied('parallel open session refused',$$select public.start_play((select active from public.games where id='orbit'))$$,'P0001','One active observation allowed');
select lab.denied('invalid telemetry refused',$$select public.end_play((select id from public.plays where ended is null),-1,1,true)$$,'P0001','Invalid observation');
select lab.ok('authenticated portal observation recorded',public.portal_record('10000000-0000-4000-8000-000000000001',gen_random_uuid(),'pv','home'));
select lab.ok('changing visitor ID does not bypass dedupe',not public.portal_record(gen_random_uuid(),gen_random_uuid(),'pv','home'));
select lab.ok('duplicate event id refused',not public.portal_record('10000000-0000-4000-8000-000000000001',gen_random_uuid(),'pv','games'));
select lab.ok('client ad click is non-billable and rejected',not public.portal_record(gen_random_uuid(),gen_random_uuid(),'ad_click','home',null,gen_random_uuid()));
select lab.ok('invalid route/game pairing rejected',not public.portal_record(gen_random_uuid(),gen_random_uuid(),'pv','home','neon'));
select lab.ok('valid start observation recorded',public.portal_record(gen_random_uuid(),gen_random_uuid(),'start','play','neon'));
select lab.denied('client cannot write observation table','insert into arena_internal.portal_observations121(id) values(gen_random_uuid())','42501');
select lab.denied('client cannot read private observations','select * from arena_internal.portal_observations121','42501');
select public.end_play((select id from public.plays where ended is null),3600,100000,true);
select lab.ok('claimed inputs and completion never credited',(select inputs=0 and completed=false and seconds<30 from public.plays order by started desc limit 1));
select lab.denied('session completion replay denied',$$select public.end_play((select id from public.plays order by started desc limit 1),1,1,true)$$,'P0001','Invalid observation session');
select lab.denied('legacy play does not authorize new rating',$$select public.rate_game((select active from public.games where id='neon'),5,true,'fixture')$$,'P0001','Verified gameplay required');
select lab.denied('internal rating route also denied',$$select arena_internal.rate_game((select active from public.games where id='neon'),5,true,'fixture')$$,'P0001','Verified gameplay required');
select lab.denied('mission reward paused',$$select public.mission_claim(gen_random_uuid())$$,'P0001','Verified gameplay required');
select lab.denied('new assignment paused','select public.assign_test()','P0001','Verified gameplay required');
-- Other user cannot finish known foreign session. Superuser captures synthetic ID.
reset role;
select id as foreign_id from public.plays where user_id='00000000-0000-4000-8000-000000000001' order by started desc limit 1 \gset
set local role authenticated;
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000002',true);
select lab.denied('other user cannot finalize foreign session',format('select public.end_play(%L,1,1,true)',:'foreign_id'),'P0001','Invalid observation session');
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000004',true);
select lab.denied('suspended account start denied',$$select public.start_play((select active from public.games where id='neon'))$$,'P0001','Active account required');
select lab.ok('suspended portal observation denied',not public.portal_record(gen_random_uuid(),gen_random_uuid(),'pv','home'));
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000005',true);
select lab.denied('hourly play quota enforced',$$select public.start_play((select active from public.games where id='neon'))$$,'P0001','Observation rate limit');
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000003',true);
select lab.denied('admin cannot finalize awards without verified evidence',$$select public.challenge_finalize(gen_random_uuid())$$,'P0001','Verified gameplay required');
reset role;
select set_config('request.jwt.claim.sub','',true);
-- Server-side fixtures establish 20 observations for a per-minute limit.
insert into arena_internal.portal_observations121(id,actor,event_type,route,recorded_at)
select gen_random_uuid(),'00000000-0000-4000-8000-000000000002','pv','home',clock_timestamp()-interval '10 seconds' from generate_series(1,20);
set local role authenticated;
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000002',true);
select lab.ok('visitor rotation cannot bypass account rate limit',not public.portal_record(gen_random_uuid(),gen_random_uuid(),'pv','games'));
reset role;
select lab.ok('no official traffic event created',(select count(*)=0 from public.portal_events));
select lab.ok('no official ratings or points created',(select count(*)=0 from public.ratings) and (select count(*)=0 from public.activity_points));
select lab.ok('legacy evidence not retroactively modified',(select count(*)=1 from public.plays where inputs>0 and completed));
rollback;
\echo PASS: anti-abuse observation-only candidate
