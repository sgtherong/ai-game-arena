
create function arena_internal.creator_following116() returns jsonb language sql stable security definer set search_path='' as $$
select coalesce(jsonb_agg(jsonb_build_object('slug',c.slug,'display_name',c.display_name) order by c.display_name),'[]'::jsonb)
from public.developer_follows f join arena_internal.creator_profiles116 c on c.owner_id=f.developer_id
where f.user_id=auth.uid() and arena_internal.creator_visible116(c.owner_id)
and exists(select 1 from public.profiles p where p.id=auth.uid() and not p.suspended)
$$;
create function public.creator_following116() returns jsonb language sql stable security invoker set search_path='' as $$select arena_internal.creator_following116()$$;
revoke all on function arena_internal.creator_following116(),public.creator_following116() from public,anon,authenticated;
grant execute on function arena_internal.creator_following116(),public.creator_following116() to authenticated;
notify pgrst,'reload schema';
