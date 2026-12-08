
create table arena_internal.creator_profiles116(
 owner_id uuid primary key references public.profiles(id),
 slug text not null unique check(slug ~ '^[a-z0-9][a-z0-9-]{2,38}[a-z0-9]$'),
 display_name text not null check(char_length(display_name) between 2 and 80),
 bio text not null default '' check(char_length(bio)<=1000),
 published boolean not null default false,
 show_partnership boolean not null default false,
 hidden boolean not null default false,
 updated_at timestamptz not null default now(),
 check(slug not in ('gamenovent','latisgamehub','admin','support','system','official'))
);
create table arena_internal.creator_partner_consent116(
 deal_id uuid primary key references arena_internal.growth_deals114(id),
 approved boolean not null default false,
 updated_at timestamptz not null default now()
);
alter table arena_internal.creator_profiles116 enable row level security;
alter table arena_internal.creator_partner_consent116 enable row level security;
revoke all on arena_internal.creator_profiles116,arena_internal.creator_partner_consent116 from public,anon,authenticated;
create function arena_internal.creator_visible116(p_owner uuid) returns boolean language sql stable security definer set search_path='' as $$
select exists(select 1 from arena_internal.creator_profiles116 c join public.profiles p on p.id=c.owner_id where c.owner_id=p_owner and c.published and not c.hidden and not p.suspended and p.role in ('developer','admin'))
$$;
create function arena_internal.creator_save116(p_slug text,p_name text,p_bio text,p_public boolean,p_partner boolean) returns jsonb language plpgsql security definer set search_path='' as $$
declare u uuid:=auth.uid(); oldslug text; s text:=lower(trim(coalesce(p_slug,''))); n text:=trim(coalesce(p_name,'')); b text:=trim(coalesce(p_bio,''));begin
 if not exists(select 1 from public.profiles where id=u and not suspended and role in ('developer','admin')) then raise exception 'Developer account required';end if;
 if p_public is null or p_partner is null or n like '%@%' or s !~ '^[a-z0-9][a-z0-9-]{2,38}[a-z0-9]$' or char_length(n) not between 2 and 80 or char_length(b)>1000 then raise exception 'Invalid public profile';end if;
 select slug into oldslug from arena_internal.creator_profiles116 where owner_id=u for update;
 if oldslug is not null and oldslug<>s then raise exception 'Public handle cannot be changed';end if;
 insert into arena_internal.creator_profiles116(owner_id,slug,display_name,bio,published,show_partnership) values(u,s,n,b,p_public,p_partner)
 on conflict(owner_id) do update set display_name=excluded.display_name,bio=excluded.bio,published=excluded.published,show_partnership=excluded.show_partnership,updated_at=now();
 return jsonb_build_object('slug',s,'published',p_public);
end$$;
create function arena_internal.creator_settings116() returns jsonb language plpgsql stable security definer set search_path='' as $$
declare u uuid:=auth.uid();d arena_internal.creator_profiles116;begin
 if not exists(select 1 from public.profiles where id=u and not suspended and role in ('developer','admin')) then raise exception 'Developer account required';end if;
 select * into d from arena_internal.creator_profiles116 where owner_id=u;
 return jsonb_build_object('slug',d.slug,'display_name',d.display_name,'bio',d.bio,'published',coalesce(d.published,false),'show_partnership',coalesce(d.show_partnership,false),'hidden',coalesce(d.hidden,false));
end$$;
create function arena_internal.creator_directory116(p_query text default '') returns jsonb language sql stable security definer set search_path='' as $$
select coalesce(jsonb_agg(to_jsonb(x) order by x.display_name,x.slug),'[]'::jsonb) from (
 select c.slug,c.display_name,left(c.bio,180) bio,(select count(*) from public.games g join public.versions v on v.id=g.active and v.game_id=g.id where g.owner=c.owner_id and not g.paused and v.status='approved') game_count
 from arena_internal.creator_profiles116 c where arena_internal.creator_visible116(c.owner_id)
 and (strpos(lower(c.display_name),lower(left(coalesce(p_query,''),80)))>0 or strpos(c.slug,lower(left(coalesce(p_query,''),80)))>0 or coalesce(p_query,'')='')
 order by c.display_name,c.slug limit 50
) x
$$;
create function arena_internal.creator_public116(p_slug text) returns jsonb language sql stable security definer set search_path='' as $$
select jsonb_build_object('slug',c.slug,'display_name',c.display_name,'bio',c.bio,'own',c.owner_id=auth.uid(),
 'following',exists(select 1 from public.developer_follows f where f.user_id=auth.uid() and f.developer_id=c.owner_id),
 'followers',(select count(*) from public.developer_follows f join public.profiles p on p.id=f.user_id and not p.suspended where f.developer_id=c.owner_id and f.user_id<>c.owner_id),
 'games',coalesce((select jsonb_agg(jsonb_build_object('game_id',g.id,'name',v.name,'genre',v.genre,'version',v.label,'description',v.description,'release_class',v.release_class,'cqs',case when v.cqs_status='completed' then v.cqs_score end,'rqs',case when v.runtime_status='passed' then v.rqs_score end) order by v.created desc) from public.games g join public.versions v on v.id=g.active and v.game_id=g.id where g.owner=c.owner_id and not g.paused and v.status='approved'),'[]'::jsonb),
 'partnerships',case when c.show_partnership then coalesce((select jsonb_agg(jsonb_build_object('game_id',g.id,'game',v.name,'tier',d.tier,'status',d.status) order by v.name) from arena_internal.growth_deals114 d join arena_internal.creator_partner_consent116 a on a.deal_id=d.id and a.approved join public.games g on g.id=d.game_id and g.owner=c.owner_id and not g.paused join public.versions v on v.id=g.active and v.game_id=g.id and v.status='approved' where d.owner_id=c.owner_id and d.status in ('active','closed')),'[]'::jsonb) else '[]'::jsonb end)
from arena_internal.creator_profiles116 c where c.slug=p_slug and arena_internal.creator_visible116(c.owner_id)
$$;
create function arena_internal.creator_for_game116(p_game text) returns jsonb language sql stable security definer set search_path='' as $$
select jsonb_build_object('slug',c.slug,'display_name',c.display_name) from public.games g join public.versions v on v.id=g.active and v.game_id=g.id join arena_internal.creator_profiles116 c on c.owner_id=g.owner where g.id=p_game and not g.paused and v.status='approved' and arena_internal.creator_visible116(c.owner_id)
$$;
create function arena_internal.creator_follow116(p_slug text,p_enabled boolean) returns void language plpgsql security definer set search_path='' as $$
declare target uuid;begin
 if not exists(select 1 from public.profiles where id=auth.uid() and not suspended) or p_enabled is null then raise exception 'Active account required';end if;
 select owner_id into target from arena_internal.creator_profiles116 where slug=p_slug and (not p_enabled or arena_internal.creator_visible116(owner_id));
 if target is null or target=auth.uid() then raise exception 'Creator unavailable';end if;
 perform arena_internal.follow_set(target,p_enabled);
end$$;
create function arena_internal.creator_admin116() returns jsonb language plpgsql stable security definer set search_path='' as $$
begin if not arena_internal.is_admin() then raise exception 'Admin required';end if;
return jsonb_build_object('profiles',coalesce((select jsonb_agg(jsonb_build_object('slug',c.slug,'display_name',c.display_name,'published',c.published,'hidden',c.hidden,'show_partnership',c.show_partnership) order by c.updated_at desc) from arena_internal.creator_profiles116 c),'[]'::jsonb),'partnerships',coalesce((select jsonb_agg(jsonb_build_object('deal_id',d.id,'name',v.name,'tier',d.tier,'status',d.status,'approved',coalesce(a.approved,false)) order by v.name) from arena_internal.growth_deals114 d join public.versions v on v.id=d.version_id left join arena_internal.creator_partner_consent116 a on a.deal_id=d.id where d.status in ('active','closed')),'[]'::jsonb));end$$;
create function arena_internal.creator_moderate116(p_slug text,p_hide boolean,p_note text) returns void language plpgsql security definer set search_path='' as $$
begin if not arena_internal.is_admin() or p_hide is null or char_length(trim(coalesce(p_note,''))) not between 1 and 500 then raise exception 'Admin and moderation note required';end if;
 update arena_internal.creator_profiles116 set hidden=p_hide where slug=p_slug;if not found then raise exception 'Profile unavailable';end if;
 insert into public.admin_audit(actor,action,target,detail) values(auth.uid(),'creator_visibility',p_slug,trim(p_note));end$$;
create function arena_internal.creator_partner116(p_deal uuid,p_approve boolean,p_note text) returns void language plpgsql security definer set search_path='' as $$
begin if not arena_internal.is_admin() or p_approve is null or char_length(trim(coalesce(p_note,''))) not between 1 and 500 then raise exception 'Admin and publication note required';end if;
 if not exists(select 1 from arena_internal.growth_deals114 where id=p_deal and status in ('active','closed')) then raise exception 'Agreement unavailable';end if;
 insert into arena_internal.creator_partner_consent116(deal_id,approved) values(p_deal,p_approve) on conflict(deal_id) do update set approved=excluded.approved,updated_at=now();
 insert into public.admin_audit(actor,action,target,detail) values(auth.uid(),'creator_partner_visibility',p_deal::text,trim(p_note));end$$;
revoke all on function arena_internal.creator_visible116(uuid) from public,anon,authenticated;
create function public.creator_save116(p_slug text,p_name text,p_bio text,p_public boolean,p_partner boolean) returns jsonb language sql security invoker set search_path='' as $$select arena_internal.creator_save116($1,$2,$3,$4,$5)$$;
revoke all on function arena_internal.creator_save116(text,text,text,boolean,boolean),public.creator_save116(text,text,text,boolean,boolean) from public,anon,authenticated;
grant execute on function arena_internal.creator_save116(text,text,text,boolean,boolean),public.creator_save116(text,text,text,boolean,boolean) to authenticated;
create function public.creator_settings116() returns jsonb language sql security invoker set search_path='' as $$select arena_internal.creator_settings116()$$;
revoke all on function arena_internal.creator_settings116(),public.creator_settings116() from public,anon,authenticated;
grant execute on function arena_internal.creator_settings116(),public.creator_settings116() to authenticated;
create function public.creator_directory116(p_query text default '') returns jsonb language sql security invoker set search_path='' as $$select arena_internal.creator_directory116($1)$$;
revoke all on function arena_internal.creator_directory116(text),public.creator_directory116(text) from public,anon,authenticated;
grant execute on function arena_internal.creator_directory116(text),public.creator_directory116(text) to anon,authenticated;
create function public.creator_public116(p_slug text) returns jsonb language sql security invoker set search_path='' as $$select arena_internal.creator_public116($1)$$;
revoke all on function arena_internal.creator_public116(text),public.creator_public116(text) from public,anon,authenticated;
grant execute on function arena_internal.creator_public116(text),public.creator_public116(text) to anon,authenticated;
create function public.creator_for_game116(p_game text) returns jsonb language sql security invoker set search_path='' as $$select arena_internal.creator_for_game116($1)$$;
revoke all on function arena_internal.creator_for_game116(text),public.creator_for_game116(text) from public,anon,authenticated;
grant execute on function arena_internal.creator_for_game116(text),public.creator_for_game116(text) to anon,authenticated;
create function public.creator_follow116(p_slug text,p_enabled boolean) returns void language sql security invoker set search_path='' as $$select arena_internal.creator_follow116($1,$2)$$;
revoke all on function arena_internal.creator_follow116(text,boolean),public.creator_follow116(text,boolean) from public,anon,authenticated;
grant execute on function arena_internal.creator_follow116(text,boolean),public.creator_follow116(text,boolean) to authenticated;
create function public.creator_admin116() returns jsonb language sql security invoker set search_path='' as $$select arena_internal.creator_admin116()$$;
revoke all on function arena_internal.creator_admin116(),public.creator_admin116() from public,anon,authenticated;
grant execute on function arena_internal.creator_admin116(),public.creator_admin116() to authenticated;
create function public.creator_moderate116(p_slug text,p_hide boolean,p_note text) returns void language sql security invoker set search_path='' as $$select arena_internal.creator_moderate116($1,$2,$3)$$;
revoke all on function arena_internal.creator_moderate116(text,boolean,text),public.creator_moderate116(text,boolean,text) from public,anon,authenticated;
grant execute on function arena_internal.creator_moderate116(text,boolean,text),public.creator_moderate116(text,boolean,text) to authenticated;
create function public.creator_partner116(p_deal uuid,p_approve boolean,p_note text) returns void language sql security invoker set search_path='' as $$select arena_internal.creator_partner116($1,$2,$3)$$;
revoke all on function arena_internal.creator_partner116(uuid,boolean,text),public.creator_partner116(uuid,boolean,text) from public,anon,authenticated;
grant execute on function arena_internal.creator_partner116(uuid,boolean,text),public.creator_partner116(uuid,boolean,text) to authenticated;
notify pgrst,'reload schema';