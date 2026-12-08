-- LAB ONLY. Conservative observation-only mode, not production migration.
\set ON_ERROR_STOP on
begin;
create table arena_internal.portal_observations121(
 id uuid primary key, actor uuid not null references auth.users(id),
 event_type text not null check(event_type in ('pv','start')),
 route text not null check(route in ('home','games','rank','challenge','missions','hall','play')),
 game_id text references public.games(id), recorded_at timestamptz not null default clock_timestamp()
);
alter table arena_internal.portal_observations121 enable row level security;
revoke all on arena_internal.portal_observations121 from public,anon,authenticated,service_role;
create index portal_observation_actor121 on arena_internal.portal_observations121(actor,recorded_at);
-- Existing public invoker wrappers and grants remain. All client telemetry is untrusted,
-- including first-party browser games. Do not mint official evidence from it.
create or replace function arena_internal.start_play(p_version uuid) returns uuid
language plpgsql security definer set search_path='' as $$
declare u uuid:=auth.uid(); x uuid; t timestamptz:=clock_timestamp();
begin
 if u is null or not exists(select 1 from public.profiles where id=u and not suspended) then raise exception 'Active account required';end if;
 perform pg_advisory_xact_lock(hashtextextended(u::text,0));
 perform 1 from public.games g join public.versions v on v.id=g.active and v.game_id=g.id
 where v.id=p_version and v.status='approved' and v.kind in ('demo','zip') and not g.paused and g.owner is distinct from u
 and (g.owner is null or exists(select 1 from public.profiles p where p.id=g.owner and not p.suspended)) for share of g;
 if not found then raise exception 'Published playable game required';end if;
 update public.plays set ended=t,seconds=0,inputs=0,completed=false where user_id=u and ended is null and started<=t-interval '30 minutes';
 if exists(select 1 from public.plays where user_id=u and ended is null) then raise exception 'One active observation allowed';end if;
 if (select count(*) from public.plays where user_id=u and started>t-interval '1 hour')>=20 or
    (select count(*) from public.plays where user_id=u and started>t-interval '24 hours')>=60 then raise exception 'Observation rate limit';end if;
 insert into public.plays(user_id,version_id,started) values(u,p_version,t) returning id into x;
 return x;
end$$;
create or replace function arena_internal.end_play(p_id uuid,p_seconds integer,p_inputs integer,p_completed boolean) returns void
language plpgsql security definer set search_path='' as $$
declare u uuid:=auth.uid(); t timestamptz:=clock_timestamp();
begin
 if u is null or not exists(select 1 from public.profiles where id=u and not suspended) then raise exception 'Active account required';end if;
 if p_seconds is null or p_seconds not between 0 and 3600 or p_inputs is null or p_inputs not between 0 and 100000 or p_completed is null then raise exception 'Invalid observation';end if;
 perform pg_advisory_xact_lock(hashtextextended(u::text,0));
 -- Never credit client-supplied input or completion. Time is a bounded elapsed observation only.
 update public.plays set ended=t,seconds=least(p_seconds,1800,greatest(0,floor(extract(epoch from t-started))::integer)),inputs=0,completed=false
 where id=p_id and user_id=u and ended is null;
 if not found then raise exception 'Invalid observation session';end if;
end$$;
-- Until a trusted gameplay authority exists, fail closed for NEW official ratings/rewards/awards.
-- Existing historical values are not certified, erased or recomputed in this candidate.
create or replace function arena_internal.rate_game(p_version uuid,p_stars integer,p_recommend boolean,p_review text) returns void
language plpgsql security definer set search_path='' as $$
begin
 if auth.uid() is null then raise exception 'Active account required';end if;
 raise exception 'Verified gameplay required';
end$$;
create or replace function arena_internal.mission_claim(p_assignment uuid) returns integer
language plpgsql security definer set search_path='' as $$
begin
 if auth.uid() is null then raise exception 'Active account required';end if;
 raise exception 'Verified gameplay required';
end$$;
create or replace function arena_internal.assign_test() returns jsonb
language plpgsql security definer set search_path='' as $$
begin
 if auth.uid() is null then raise exception 'Active account required';end if;
 raise exception 'Verified gameplay required';
end$$;
create or replace function arena_internal.challenge_finalize(p_challenge uuid) returns integer
language plpgsql security definer set search_path='' as $$
begin
 if auth.uid() is null or not arena_internal.is_admin() then raise exception 'Admin required';end if;
 raise exception 'Verified gameplay required';
end$$;
-- Separate, non-billable observations. Anonymous analytics and ad events are deliberately paused.
-- Caller-supplied visitor UUID is not the quota or identity key.
create or replace function arena_internal.portal_record(p_id uuid,p_visitor uuid,p_type text,p_route text,p_game text default null,p_ad uuid default null) returns boolean
language plpgsql security definer set search_path='' as $$
declare u uuid:=auth.uid(); t timestamptz:=clock_timestamp();
begin
 if u is null or p_id is null or p_type is null or p_route is null or p_ad is not null or p_type not in ('pv','start') or p_route not in ('home','games','rank','challenge','missions','hall','play') or not exists(select 1 from public.profiles where id=u and not suspended) then return false;end if;
 if p_route='play' then
  if p_game is null or not arena_internal.arena_game_visible(p_game) then return false;end if;
 elsif p_game is not null or p_type='start' then return false;end if;
 if p_type='start' and not exists(select 1 from public.plays p join public.games g on g.active=p.version_id where p.user_id=u and g.id=p_game and p.ended is null and p.started>t-interval '2 minutes') then return false;end if;
 perform pg_advisory_xact_lock(hashtextextended(u::text,121));
 if (select count(*) from arena_internal.portal_observations121 where actor=u and recorded_at>t-interval '1 minute')>=20 or
    (select count(*) from arena_internal.portal_observations121 where actor=u and recorded_at>t-interval '24 hours')>=120 then return false;end if;
 if exists(select 1 from arena_internal.portal_observations121 where actor=u and event_type=p_type and route=p_route and game_id is not distinct from p_game and recorded_at>t-interval '3 seconds') then return false;end if;
 insert into arena_internal.portal_observations121(id,actor,event_type,route,game_id,recorded_at) values(p_id,u,p_type,p_route,p_game,t) on conflict(id) do nothing;
 return found;
end$$;
-- Explicit ACL checks; no new public privileged endpoints.
revoke all on function arena_internal.start_play(uuid),arena_internal.end_play(uuid,integer,integer,boolean),arena_internal.rate_game(uuid,integer,boolean,text),arena_internal.mission_claim(uuid),arena_internal.assign_test(),arena_internal.challenge_finalize(uuid) from public,anon;
revoke all on function arena_internal.portal_record(uuid,uuid,text,text,text,uuid) from public;
commit;
