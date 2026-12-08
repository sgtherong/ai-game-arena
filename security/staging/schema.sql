-- DISPOSABLE TEST DATABASE ONLY. Synthetic reduced schema, not a migration.
-- Never run against production or a connected Supabase instance.
\set ON_ERROR_STOP on
begin;
create role anon nologin;
create role authenticated nologin;
create schema auth;
create schema storage;
create schema arena_internal;
revoke all on schema arena_internal from public;
grant usage on schema public,auth,storage,arena_internal to anon,authenticated;
-- Compatibility shims: tests SQL authorization only, NOT JWT authentication.
create function auth.uid() returns uuid language sql stable set search_path='' as
$$select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid$$;
create function storage.foldername(name text) returns text[] language sql immutable set search_path='' as
$$select (string_to_array(name,'/'))[1:greatest(cardinality(string_to_array(name,'/'))-1,0)]$$;
create table public.profiles(id uuid primary key,role text not null check(role in ('player','developer','admin')),suspended boolean not null default false);
create table public.games(id text primary key,owner uuid references public.profiles(id),active uuid,paused boolean not null default false);
create table public.versions(id uuid primary key,game_id text not null references public.games(id),status text not null,path text,thumb_path text);
create table public.game_favorites(user_id uuid references public.profiles(id),game_id text references public.games(id),primary key(user_id,game_id));
create table public.admin_audit(id bigint generated always as identity primary key,actor uuid,action text,target text,detail text);
create table storage.objects(id uuid primary key default gen_random_uuid(),bucket_id text not null,name text not null,unique(bucket_id,name));
alter table public.profiles enable row level security;
alter table public.games enable row level security;
alter table public.versions enable row level security;
alter table public.game_favorites enable row level security;
alter table public.admin_audit enable row level security;
alter table storage.objects enable row level security;
grant select on public.games,public.versions to anon,authenticated;
grant select on public.profiles,public.game_favorites,public.admin_audit to authenticated;
grant select on storage.objects to anon,authenticated;
grant insert,update,delete on storage.objects to authenticated;
-- Selected function definitions and ACLs from app metadata, 2026-12-08.
CREATE OR REPLACE FUNCTION arena_internal.is_admin()
 RETURNS boolean
 LANGUAGE sql
 STABLE SECURITY DEFINER
 SET search_path TO ''
AS $function$select exists(select 1 from public.profiles where id=auth.uid() and role='admin' and not suspended)$function$;
revoke all on function arena_internal.is_admin() from public,anon,authenticated;
grant execute on function arena_internal.is_admin() to anon,authenticated;

CREATE OR REPLACE FUNCTION public.is_admin()
 RETURNS boolean
 LANGUAGE sql
 STABLE
 SET search_path TO ''
AS $function$select arena_internal.is_admin()$function$;
revoke all on function public.is_admin() from public,anon,authenticated;
grant execute on function public.is_admin() to anon,authenticated;

CREATE OR REPLACE FUNCTION arena_internal.arena_game_visible(p_game text)
 RETURNS boolean
 LANGUAGE sql
 STABLE SECURITY DEFINER
 SET search_path TO ''
AS $function$select exists(select 1 from public.games where id=p_game and not paused and active is not null)$function$;
revoke all on function arena_internal.arena_game_visible(p_game text) from public,anon,authenticated;
grant execute on function arena_internal.arena_game_visible(p_game text) to anon,authenticated;

CREATE OR REPLACE FUNCTION public.arena_game_visible(p_game text)
 RETURNS boolean
 LANGUAGE sql
 STABLE
 SET search_path TO ''
AS $function$select arena_internal.arena_game_visible($1)$function$;
revoke all on function public.arena_game_visible(p_game text) from public,anon,authenticated;
grant execute on function public.arena_game_visible(p_game text) to anon,authenticated;

CREATE OR REPLACE FUNCTION arena_internal.arena_can_upload()
 RETURNS boolean
 LANGUAGE sql
 STABLE SECURITY DEFINER
 SET search_path TO ''
AS $function$select exists(select 1 from public.profiles where id=auth.uid() and role in ('developer','admin') and not suspended)$function$;
revoke all on function arena_internal.arena_can_upload() from public,anon,authenticated;
grant execute on function arena_internal.arena_can_upload() to authenticated;

CREATE OR REPLACE FUNCTION public.arena_can_upload()
 RETURNS boolean
 LANGUAGE sql
 STABLE
 SET search_path TO ''
AS $function$select arena_internal.arena_can_upload()$function$;
revoke all on function public.arena_can_upload() from public,anon,authenticated;
grant execute on function public.arena_can_upload() to authenticated;

CREATE OR REPLACE FUNCTION arena_internal.favorite_set(p_game text, p_enabled boolean)
 RETURNS void
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO ''
AS $function$begin if not exists(select 1 from public.profiles where id=auth.uid() and not suspended) then raise exception 'Active account required';end if;if p_enabled is null then raise exception 'Invalid request';end if;if p_enabled then if not public.arena_game_visible(p_game) then raise exception 'Game unavailable';end if;insert into public.game_favorites(user_id,game_id) values(auth.uid(),p_game) on conflict do nothing;else delete from public.game_favorites where user_id=auth.uid() and game_id=p_game;end if;end$function$;
revoke all on function arena_internal.favorite_set(p_game text, p_enabled boolean) from public,anon,authenticated;
grant execute on function arena_internal.favorite_set(p_game text, p_enabled boolean) to authenticated;

CREATE OR REPLACE FUNCTION public.favorite_set(p_game text, p_enabled boolean)
 RETURNS void
 LANGUAGE sql
 SET search_path TO ''
AS $function$select arena_internal.favorite_set($1,$2)$function$;
revoke all on function public.favorite_set(p_game text, p_enabled boolean) from public,anon,authenticated;
grant execute on function public.favorite_set(p_game text, p_enabled boolean) to authenticated;

CREATE OR REPLACE FUNCTION arena_internal.admin_member_update(p_id uuid, p_role text, p_suspended boolean)
 RETURNS void
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO ''
AS $function$begin
if not public.is_admin() or p_id=auth.uid() then raise exception 'Admin required; self changes prohibited'; end if;
if p_role not in ('player','developer') or p_suspended is null then raise exception 'Invalid role'; end if;
update public.profiles set role=p_role,suspended=p_suspended where id=p_id and role<>'admin';if not found then raise exception 'Member not editable';end if;
insert into public.admin_audit(actor,action,target,detail) values(auth.uid(),'member_update',p_id::text,p_role||' / suspended='||p_suspended);end$function$;
revoke all on function arena_internal.admin_member_update(p_id uuid, p_role text, p_suspended boolean) from public,anon,authenticated;
grant execute on function arena_internal.admin_member_update(p_id uuid, p_role text, p_suspended boolean) to authenticated;

CREATE OR REPLACE FUNCTION public.admin_member_update(p_id uuid, p_role text, p_suspended boolean)
 RETURNS void
 LANGUAGE sql
 SET search_path TO ''
AS $function$select arena_internal.admin_member_update($1,$2,$3)$function$;
revoke all on function public.admin_member_update(p_id uuid, p_role text, p_suspended boolean) from public,anon,authenticated;
grant execute on function public.admin_member_update(p_id uuid, p_role text, p_suspended boolean) to authenticated;

-- Selected policy predicates from deployed app. Gallery policy is NOT modeled.
create policy audit_read on public.admin_audit for SELECT to authenticated using (arena_internal.is_admin());
create policy favorites_read on public.game_favorites for SELECT to authenticated using ((user_id = auth.uid()));
create policy game_read on public.games for SELECT to public using ((((active IS NOT NULL) AND (NOT paused)) OR (owner = auth.uid()) OR arena_internal.is_admin()));
create policy profile_read on public.profiles for SELECT to authenticated using ((id = auth.uid()));
create policy version_read on public.versions for SELECT to public using ((((status = 'approved'::text) AND arena_internal.arena_game_visible(game_id)) OR arena_internal.is_admin() OR (EXISTS ( SELECT 1
   FROM games g
  WHERE ((g.id = versions.game_id) AND (g.owner = auth.uid()))))));
create policy arena_download on storage.objects for SELECT to public using (((bucket_id = 'arena-private'::text) AND (((storage.foldername(name))[1] = (auth.uid())::text) OR arena_internal.is_admin() OR (EXISTS ( SELECT 1
   FROM versions v
  WHERE ((v.status = 'approved'::text) AND arena_internal.arena_game_visible(v.game_id) AND ((objects.name = v.path) OR (objects.name = v.thumb_path))))))));
create policy arena_upload on storage.objects for INSERT to authenticated with check (((bucket_id = 'arena-private'::text) AND ((storage.foldername(name))[1] = (auth.uid())::text) AND arena_internal.arena_can_upload()));
commit;
