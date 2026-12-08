
create table public.ad_campaigns(
 id uuid primary key default gen_random_uuid(), title text not null check(length(title) between 1 and 100),
 body text not null check(length(body) between 1 and 300), target_url text not null check(length(target_url)<=1000 and target_url ~ '^https://[^[:space:]]+$'),
 placement text not null check(placement in ('home','games','play')), enabled boolean not null default false,
 starts_at timestamptz not null, ends_at timestamptz not null check(ends_at>starts_at),
 updated_at timestamptz not null default now()
);
alter table public.ad_campaigns enable row level security;
revoke all on public.ad_campaigns from anon,authenticated;
grant select on public.ad_campaigns to anon,authenticated;
create policy ad_read on public.ad_campaigns for select to anon,authenticated using((enabled and starts_at<=now() and ends_at>now()) or public.is_admin());
create table public.portal_events(
 id uuid primary key, visitor uuid not null, event_date date not null default (now() at time zone 'UTC')::date,
 event_type text not null check(event_type in ('pv','start','ad_impression','ad_click')),
 route text not null check(route in ('home','games','rank','challenge','missions','hall','play')),
 game_id text references public.games, ad_id uuid references public.ad_campaigns, created_at timestamptz not null default now(),
 check((event_type='pv' and ad_id is null and ((route='play' and game_id is not null) or (route<>'play' and game_id is null))) or
 (event_type='start' and route='play' and game_id is not null and ad_id is null) or
 (event_type in ('ad_impression','ad_click') and ad_id is not null and game_id is null))
);
alter table public.portal_events enable row level security;
revoke all on public.portal_events from anon,authenticated;
create index portal_events_day_type on public.portal_events(event_date,event_type);
create index portal_events_visitor_day on public.portal_events(visitor,event_date);
create function public.ad_save(p_id uuid,p_title text,p_body text,p_url text,p_placement text,p_enabled boolean,p_start timestamptz,p_end timestamptz) returns uuid language plpgsql security definer set search_path='' as $$declare x uuid;begin
if not public.is_admin() then raise exception 'Admin required';end if;
if p_url is null or p_url !~ '^https://[^[:space:]]+$' or p_url ~ '[<>"@]' then raise exception 'HTTPS destination required';end if;
if p_id is null then insert into public.ad_campaigns(title,body,target_url,placement,enabled,starts_at,ends_at) values(trim(p_title),trim(p_body),p_url,p_placement,p_enabled,p_start,p_end) returning id into x;
else update public.ad_campaigns set title=trim(p_title),body=trim(p_body),target_url=p_url,placement=p_placement,enabled=p_enabled,starts_at=p_start,ends_at=p_end,updated_at=now() where id=p_id returning id into x;if x is null then raise exception 'Campaign not found';end if;end if;
insert into public.admin_audit(actor,action,target,detail) values(auth.uid(),'ad_save',x::text,p_placement||' / enabled='||p_enabled);return x;end$$;
create function public.portal_record(p_id uuid,p_visitor uuid,p_type text,p_route text,p_game text default null,p_ad uuid default null) returns boolean language plpgsql security definer set search_path='' as $$declare d date:=(now() at time zone 'UTC')::date;begin
if p_id is null or p_visitor is null then return false;end if;
if p_route not in ('home','games','rank','challenge','missions','hall','play') or p_type not in ('pv','start','ad_impression','ad_click') then return false;end if;
if p_type in ('pv','start') and p_route='play' and (p_game is null or not public.arena_game_visible(p_game)) then return false;end if;
if p_type='start' and (auth.uid() is null or not exists(select 1 from public.plays p join public.games g on g.active=p.version_id where p.user_id=auth.uid() and g.id=p_game and p.started>now()-interval '2 minutes')) then return false;end if;
if p_type in ('ad_impression','ad_click') and not exists(select 1 from public.ad_campaigns a where a.id=p_ad and a.placement=p_route and a.enabled and a.starts_at<=now() and a.ends_at>now()) then return false;end if;
perform pg_advisory_xact_lock(hashtextextended(p_visitor::text,8));
if (select count(*) from public.portal_events where visitor=p_visitor and event_date=d)>=180 then return false;end if;
if exists(select 1 from public.portal_events where visitor=p_visitor and event_type=p_type and route=p_route and game_id is not distinct from p_game and ad_id is not distinct from p_ad and created_at>now()-interval '3 seconds') then return false;end if;
insert into public.portal_events(id,visitor,event_type,route,game_id,ad_id) values(p_id,p_visitor,p_type,p_route,p_game,p_ad) on conflict(id) do nothing;return found;end$$;
create function public.traffic_summary(p_days integer default 7) returns jsonb language plpgsql stable security definer set search_path='' as $$declare d integer:=least(greatest(coalesce(p_days,7),1),90);result jsonb;begin
if not public.is_admin() then raise exception 'Admin required';end if;
with ev as (select * from public.portal_events where event_date>=(now() at time zone 'UTC')::date-d+1),
daily as (select x::date as report_date,count(e.id) filter(where e.event_type='pv') as pv,count(distinct e.visitor) filter(where e.event_type='pv') as uv from generate_series(((now() at time zone 'UTC')::date-d+1)::timestamp,((now() at time zone 'UTC')::date)::timestamp,interval '1 day') x left join ev e on e.event_date=x::date group by x),
routes as (select route,count(*) as pv from ev where event_type='pv' group by route),
game_visits as (select game_id,event_date,visitor,bool_or(event_type='pv') viewed,bool_or(event_type='start') started from ev where game_id is not null and event_type in ('pv','start') group by game_id,event_date,visitor),
game_stats as (select game_id,count(*) filter(where viewed) viewers,count(*) filter(where viewed and started) starters from game_visits group by game_id),
ad_stats as (select ad_id,count(*) filter(where event_type='ad_impression') impressions,count(*) filter(where event_type='ad_click') clicks from ev where ad_id is not null group by ad_id)
select jsonb_build_object('pv',coalesce((select sum(pv) from daily),0),'daily_uv_sum',coalesce((select sum(uv) from daily),0),'daily',(select jsonb_agg(to_jsonb(daily) order by report_date) from daily),'routes',coalesce((select jsonb_agg(to_jsonb(routes) order by pv desc) from routes),'[]'::jsonb),'games',coalesce((select jsonb_agg(to_jsonb(game_stats)) from game_stats),'[]'::jsonb),'ads',coalesce((select jsonb_agg(to_jsonb(ad_stats)) from ad_stats),'[]'::jsonb)) into result;return result;end$$;
revoke execute on function public.ad_save(uuid,text,text,text,text,boolean,timestamptz,timestamptz),public.traffic_summary(integer),public.portal_record(uuid,uuid,text,text,text,uuid) from public,anon,authenticated;
grant execute on function public.ad_save(uuid,text,text,text,text,boolean,timestamptz,timestamptz),public.traffic_summary(integer) to authenticated;
grant execute on function public.portal_record(uuid,uuid,text,text,text,uuid) to anon,authenticated;
