
alter table public.profiles add column if not exists suspended boolean not null default false;
alter table public.games add column if not exists paused boolean not null default false;
create table public.publishing_applications(id uuid primary key default gen_random_uuid(),game_id text not null references public.games,applicant uuid not null references auth.users, pitch text not null check(length(pitch) between 10 and 2000),status text not null default 'pending' check(status in ('pending','reviewing','accepted','declined')),note text not null default '' check(length(note)<=1000),created timestamptz not null default now(),updated timestamptz not null default now(),unique(game_id));
alter table public.publishing_applications enable row level security;
revoke all on public.publishing_applications from anon,authenticated;
grant select on public.publishing_applications to authenticated;
create policy application_read on public.publishing_applications for select to authenticated using(applicant=auth.uid() or public.is_admin());
create table public.admin_audit(id bigint generated always as identity primary key,actor uuid not null references auth.users,action text not null,target text not null,detail text not null default '',created timestamptz not null default now());
alter table public.admin_audit enable row level security;
revoke all on public.admin_audit from anon,authenticated;
grant select on public.admin_audit to authenticated;
create policy audit_read on public.admin_audit for select to authenticated using(public.is_admin());
create or replace function public.is_admin() returns boolean language sql stable security definer set search_path='' as $$select exists(select 1 from public.profiles where id=auth.uid() and role='admin' and not suspended)$$;
create function public.admin_overview() returns jsonb language plpgsql security definer set search_path='' as $$begin
if not public.is_admin() then raise exception 'Admin required'; end if;
return jsonb_build_object('members',(select count(*) from public.profiles),'developers',(select count(*) from public.profiles where role='developer'),'games',(select count(*) from public.games),'published',(select count(*) from public.games where active is not null and not paused),'pending',(select count(*) from public.versions where status='pending'),'plays',(select count(*) from public.plays where ended is not null),'ratings',(select count(*) from public.ratings),'applications',(select count(*) from public.publishing_applications where status in ('pending','reviewing')));
end$$;
create function public.admin_members(p_search text default '',p_offset integer default 0) returns table(id uuid,email text,role text,suspended boolean,created timestamptz,confirmed boolean) language plpgsql security definer set search_path='' as $$begin
if not public.is_admin() then raise exception 'Admin required'; end if;
return query select p.id,u.email::text,p.role,p.suspended,u.created_at,u.email_confirmed_at is not null from public.profiles p join auth.users u on u.id=p.id where coalesce(u.email,'') ilike '%'||left(coalesce(p_search,''),100)||'%' order by u.created_at desc,p.id limit 50 offset greatest(coalesce(p_offset,0),0);end$$;
create function public.admin_member_update(p_id uuid,p_role text,p_suspended boolean) returns void language plpgsql security definer set search_path='' as $$begin
if not public.is_admin() or p_id=auth.uid() then raise exception 'Admin required; self changes prohibited'; end if;
if p_role not in ('player','developer') or p_suspended is null then raise exception 'Invalid role'; end if;
update public.profiles set role=p_role,suspended=p_suspended where id=p_id and role<>'admin';if not found then raise exception 'Member not editable';end if;
insert into public.admin_audit(actor,action,target,detail) values(auth.uid(),'member_update',p_id::text,p_role||' / suspended='||p_suspended);end$$;
create function public.admin_pause_game(p_game text,p_pause boolean,p_reason text) returns void language plpgsql security definer set search_path='' as $$begin
if not public.is_admin() then raise exception 'Admin required';end if;
if p_pause is null or length(trim(coalesce(p_reason,''))) not between 1 and 500 then raise exception 'Reason required';end if;
update public.games set paused=p_pause where id=p_game;if not found then raise exception 'Game not found';end if;
insert into public.admin_audit(actor,action,target,detail) values(auth.uid(),case when p_pause then 'pause_game' else 'resume_game' end,p_game,p_reason);end$$;
create function public.apply_publishing(p_game text,p_pitch text) returns uuid language plpgsql security definer set search_path='' as $$declare x uuid;begin
if not exists(select 1 from public.profiles p join public.games g on g.owner=p.id where p.id=auth.uid() and not p.suspended and p.role in ('developer','admin') and g.id=p_game and g.active is not null and not g.paused) then raise exception 'Published game owner required';end if;
insert into public.publishing_applications(game_id,applicant,pitch) values(p_game,auth.uid(),trim(p_pitch)) returning id into x;return x;end$$;
create function public.review_publishing(p_id uuid,p_status text,p_note text) returns void language plpgsql security definer set search_path='' as $$begin
if not public.is_admin() then raise exception 'Admin required';end if;
if p_status not in ('reviewing','accepted','declined') or length(trim(coalesce(p_note,''))) not between 1 and 1000 then raise exception 'Decision note required';end if;
update public.publishing_applications set status=p_status,note=p_note,updated=now() where id=p_id and status in ('pending','reviewing');if not found then raise exception 'Application already decided or missing';end if;
insert into public.admin_audit(actor,action,target,detail) values(auth.uid(),'publishing_'||p_status,p_id::text,p_note);end$$;
revoke execute on function public.admin_overview(),public.admin_members(text,integer),public.admin_member_update(uuid,text,boolean),public.admin_pause_game(text,boolean,text),public.apply_publishing(text,text),public.review_publishing(uuid,text,text) from public,anon;
grant execute on function public.admin_overview(),public.admin_members(text,integer),public.admin_member_update(uuid,text,boolean),public.admin_pause_game(text,boolean,text),public.apply_publishing(text,text),public.review_publishing(uuid,text,text) to authenticated;
create function public.arena_write_guard() returns trigger language plpgsql security definer set search_path='' as $$begin
if auth.uid() is not null and exists(select 1 from public.profiles where id=auth.uid() and suspended) then raise exception 'Account suspended';end if;
if tg_table_name='plays' and tg_op='INSERT' then
perform pg_advisory_xact_lock(hashtextextended(new.user_id::text,0));
if exists(select 1 from public.games g join public.versions v on v.game_id=g.id where v.id=new.version_id and g.paused) then raise exception 'Game paused';end if;
if exists(select 1 from public.plays where user_id=new.user_id and ended is null and started>now()-interval '10 seconds') then raise exception 'Session already started';end if;
if (select count(*) from public.plays where user_id=new.user_id and started>now()-interval '1 hour')>=60 then raise exception 'Play rate limit';end if;
end if;return new;end$$;
revoke execute on function public.arena_write_guard() from public,anon,authenticated;
create trigger arena_guard_plays before insert or update on public.plays for each row execute function public.arena_write_guard();
create trigger arena_guard_ratings before insert or update on public.ratings for each row execute function public.arena_write_guard();
create trigger arena_guard_versions before insert or update on public.versions for each row execute function public.arena_write_guard();
create trigger arena_guard_profiles before update on public.profiles for each row execute function public.arena_write_guard();
create function public.arena_game_visible(p_game text) returns boolean language sql stable security definer set search_path='' as $$select exists(select 1 from public.games where id=p_game and not paused and active is not null)$$;
grant execute on function public.arena_game_visible(text) to anon,authenticated;
alter policy game_read on public.games using((active is not null and not paused) or owner=auth.uid() or public.is_admin());
alter policy version_read on public.versions using((status='approved' and public.arena_game_visible(game_id)) or public.is_admin() or exists(select 1 from public.games g where g.id=game_id and g.owner=auth.uid()));
create index if not exists arena_plays_user_started on public.plays(user_id,started desc);
create index if not exists arena_plays_version on public.plays(version_id);
