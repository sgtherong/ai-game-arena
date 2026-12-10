-- Additive release. Run arena_version_read_cutover.sql after the client switch.
begin;

alter table arena_internal.showcase112
  add column release_notes text not null default '' check (char_length(release_notes) <= 500);

create view arena_internal.published_version_rows with (security_invoker = true) as
select v.id, v.game_id, v.name, v.label, v.genre, v.description, v.kind, v.created,
       v.url, v.path, v.thumb_path, v.ai_package_sha,
       case when v.ai_status = 'passed' then v.ai_score end as ai_score,
       case when v.cqs_status in ('completed', 'legacy') then v.cqs_status end as cqs_status,
       case when v.cqs_status = 'completed' then v.cqs_score end as cqs_score,
       case when v.cqs_status = 'completed' then v.cqs_grade end as cqs_grade,
       v.release_class,
       case when v.runtime_status = 'passed' then v.rqs_score end as rqs_score
from public.games g
join public.versions v on v.id = g.active and v.game_id = g.id
left join public.profiles p on p.id = g.owner
where v.status = 'approved' and not g.paused
  and (g.owner is null or (p.id is not null and not p.suspended));

revoke all on arena_internal.published_version_rows from public, anon, authenticated;

create function arena_internal.published_versions()
returns jsonb language sql stable security definer set search_path = '' as $$
  select coalesce(jsonb_agg(jsonb_build_object(
    'id', v.id, 'game_id', v.game_id, 'name', v.name, 'label', v.label,
    'genre', v.genre, 'description', v.description, 'kind', v.kind,
    'created', v.created, 'thumb_path', v.thumb_path,
    'ai_score', v.ai_score, 'cqs_status', v.cqs_status, 'cqs_score', v.cqs_score,
    'cqs_grade', v.cqs_grade, 'release_class', v.release_class, 'rqs_score', v.rqs_score
  ) order by v.game_id), '[]'::jsonb)
  from arena_internal.published_version_rows v
$$;

create function arena_internal.published_version_play(p_game text, p_version uuid, p_play uuid)
returns jsonb language sql stable security definer set search_path = '' as $$
  select jsonb_build_object('release_notes', coalesce(s.release_notes, ''),
    'url', case when v.kind = 'url' then v.url end)
    || case when v.kind = 'zip' and p_play is not null and exists (
      select 1 from public.plays p
      join public.profiles a on a.id = p.user_id and not a.suspended
      join public.games g on g.id = v.game_id and g.owner is distinct from p.user_id
      where p.id = p_play and p.user_id = auth.uid() and p.version_id = v.id and p.ended is null
    ) then jsonb_build_object('path', v.path, 'ai_package_sha', v.ai_package_sha)
    else '{}'::jsonb end
  from arena_internal.published_version_rows v
  left join arena_internal.showcase112 s on s.version_id = v.id
  where v.game_id = p_game and v.id = p_version
$$;

create function arena_internal.version_reviews(p_admin boolean, p_version uuid, p_status text, p_limit integer)
returns jsonb language plpgsql stable security definer set search_path = '' as $$
declare caller uuid := auth.uid();
begin
  if p_admin and not arena_internal.is_admin() then
    raise exception 'Active administrator required' using errcode = '42501';
  end if;
  if not coalesce(p_admin, false) and not exists (
    select 1 from public.profiles p
    where p.id = caller and not p.suspended and p.role in ('developer', 'admin')
  ) then return '[]'::jsonb; end if;

  return (
    select coalesce(jsonb_agg(jsonb_build_object(
      'id', v.id, 'game_id', v.game_id, 'name', v.name, 'label', v.label, 'genre', v.genre,
      'description', v.description, 'kind', v.kind, 'url', v.url, 'path', v.path,
      'thumb_path', v.thumb_path, 'status', v.status, 'created', v.created,
      'notes', v.notes, 'reason', v.reason, 'ai_status', v.ai_status, 'ai_score', v.ai_score,
      'ai_attempts', v.ai_attempts, 'ai_report', v.ai_report, 'ai_package_sha', v.ai_package_sha,
      'cqs_status', v.cqs_status, 'cqs_score', v.cqs_score, 'cqs_grade', v.cqs_grade,
      'cqs_checked_at', v.cqs_checked_at, 'release_class', v.release_class,
      'runtime_status', v.runtime_status, 'runtime_checked_at', v.runtime_checked_at, 'rqs_score', v.rqs_score
    ) order by v.created asc, v.id), '[]'::jsonb)
    from (
      select v.* from public.versions v join public.games g on g.id = v.game_id
      where (p_admin is true or g.owner = caller)
        and (p_version is null or v.id = p_version)
        and (p_status is null or v.status = p_status)
      order by v.created desc, v.id
      limit least(1000, greatest(1, coalesce(p_limit, 1000)))
    ) v
  );
end
$$;

create function arena_internal.published_version_asset(p_path text)
returns boolean language sql stable security definer set search_path = '' as $$
  select exists (select 1 from arena_internal.published_version_rows v
                 where p_path in (v.path, v.thumb_path))
$$;

create or replace function arena_internal.showcase_settings112(p_version uuid)
returns jsonb language plpgsql stable security definer set search_path = '' as $$
declare settings arena_internal.showcase112;
begin
  if not exists (
    select 1 from public.versions v join public.games g on g.id = v.game_id
    join public.profiles p on p.id = g.owner
    where v.id = p_version and g.owner = auth.uid() and not p.suspended
      and p.role in ('developer', 'admin')
  ) then raise exception 'Game owner required'; end if;
  select * into settings from arena_internal.showcase112 where version_id = p_version;
  return jsonb_build_object('creator_name', coalesce(settings.creator_name, ''),
    'gallery_enabled', coalesce(cardinality(settings.gallery_paths) > 0, false),
    'release_notes', coalesce(settings.release_notes, ''));
end
$$;

create function arena_internal.showcase_publish(p_version uuid, p_creator text, p_gallery boolean, p_release_notes text)
returns jsonb language plpgsql security definer set search_path = '' as $$
begin
  perform arena_internal.showcase_save112(p_version, p_creator, p_gallery);
  update arena_internal.showcase112 set release_notes = trim(coalesce(p_release_notes, ''))
  where version_id = p_version;
  return arena_internal.showcase_settings112(p_version);
end
$$;

create function public.published_versions()
returns jsonb language sql stable security invoker set search_path = '' as $$
  select arena_internal.published_versions()
$$;
create function public.published_version_play(p_game text, p_version uuid, p_play uuid default null)
returns jsonb language sql stable security invoker set search_path = '' as $$
  select arena_internal.published_version_play(p_game, p_version, p_play)
$$;
create function public.version_reviews(p_admin boolean default false, p_version uuid default null,
                                      p_status text default null, p_limit integer default 1000)
returns jsonb language sql stable security invoker set search_path = '' as $$
  select arena_internal.version_reviews(p_admin, p_version, p_status, p_limit)
$$;
create function public.showcase_publish(p_version uuid, p_creator text, p_gallery boolean, p_release_notes text)
returns jsonb language sql security invoker set search_path = '' as $$
  select arena_internal.showcase_publish(p_version, p_creator, p_gallery, p_release_notes)
$$;

revoke all on function arena_internal.published_versions(), public.published_versions(),
  arena_internal.published_version_play(text, uuid, uuid), public.published_version_play(text, uuid, uuid),
  arena_internal.published_version_asset(text),
  arena_internal.version_reviews(boolean, uuid, text, integer), public.version_reviews(boolean, uuid, text, integer),
  arena_internal.showcase_publish(uuid, text, boolean, text), public.showcase_publish(uuid, text, boolean, text)
from public, anon, authenticated;

grant execute on function arena_internal.published_versions(), public.published_versions(),
  arena_internal.published_version_play(text, uuid, uuid), public.published_version_play(text, uuid, uuid)
to anon, authenticated;
grant execute on function arena_internal.version_reviews(boolean, uuid, text, integer), public.version_reviews(boolean, uuid, text, integer),
  arena_internal.showcase_publish(uuid, text, boolean, text), public.showcase_publish(uuid, text, boolean, text)
to authenticated;

notify pgrst, 'reload schema';
commit;
