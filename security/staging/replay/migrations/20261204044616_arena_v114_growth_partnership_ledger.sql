
create table arena_internal.growth_deals114(
 id uuid primary key default gen_random_uuid(), game_id text not null references public.games(id), version_id uuid not null references public.versions(id), owner_id uuid not null references public.profiles(id),
 tier text not null check(tier in ('growth','publishing')), status text not null default 'applied' check(status in ('applied','reviewing','declined','offered','acknowledged','active','closed')),
 pitch text not null check(char_length(pitch) between 10 and 2000), eligibility jsonb not null, decision text not null default '',
 share_pct integer, recoup_pct integer, budget_krw bigint, start_month date, end_month date, scope text, channels text, external_ref text,
 created_at timestamptz not null default now(), updated_at timestamptz not null default now(),
 unique(version_id),
 check(share_pct is null or (tier='growth' and share_pct between 10 and 20) or (tier='publishing' and share_pct between 20 and 30)),
 check(recoup_pct is null or recoup_pct between 0 and 100),
 check(budget_krw is null or budget_krw between 0 and 1000000000)
);
create unique index growth_one_live114 on arena_internal.growth_deals114(game_id) where status not in ('declined','closed');
create table arena_internal.growth_costs114(
 id uuid primary key default gen_random_uuid(), deal_id uuid not null references arena_internal.growth_deals114(id), month date not null,
 service text not null check(service in ('localization','qa','lqa','cs_cm','monitoring','audio','marketing','hosting','publishing')),
 amount_krw bigint not null check(amount_krw between 1 and 1000000000), memo text not null check(char_length(memo) between 1 and 500), created_at timestamptz not null default now()
);
create table arena_internal.growth_months114(
 deal_id uuid not null references arena_internal.growth_deals114(id), month date not null, gross_krw bigint not null, fees_krw bigint not null, refunds_krw bigint not null, net_krw bigint not null,
 recoup_krw bigint not null, latis_share_krw bigint not null, developer_krw bigint not null, evidence_ref text not null, created_at timestamptz not null default now(),
 primary key(deal_id,month), check(net_krw=recoup_krw+latis_share_krw+developer_krw)
);
alter table arena_internal.growth_deals114 enable row level security;
alter table arena_internal.growth_costs114 enable row level security;
alter table arena_internal.growth_months114 enable row level security;
revoke all on arena_internal.growth_deals114,arena_internal.growth_costs114,arena_internal.growth_months114 from public,anon,authenticated;
create function arena_internal.growth_candidates114() returns jsonb language sql stable security definer set search_path='' as $$
select coalesce(jsonb_agg(to_jsonb(x) order by x.gps desc nulls last,x.name),'[]'::jsonb) from (
 select g.id game_id,v.id version_id,v.name,v.label,v.cqs_score,v.rqs_score,v.runtime_status,z.score gps,coalesce(z.players,0) players,coalesce(z.reviews,0) reviews,coalesce(z.assigned_players,0) assigned_players,coalesce(z.d1_eligible,0) d1_eligible,coalesce(z.eligible,false) gps_eligible,
 coalesce(v.ai_status='passed' and v.cqs_status='completed' and v.release_class='service' and v.cqs_score>=70 and v.runtime_status='passed' and z.eligible and z.score>=70,false) growth_ready,
 coalesce(v.ai_status='passed' and v.cqs_status='completed' and v.release_class='service' and v.cqs_score>=80 and v.runtime_status='passed' and v.rqs_score>=90 and z.eligible and z.score>=80 and z.players>=1000 and z.reviews>=100,false) publishing_ready
 from public.games g join public.versions v on g.active=v.id and v.game_id=g.id join public.profiles p on p.id=g.owner and not p.suspended left join arena_internal.gps_v06() z on z.version_id=v.id
 where not g.paused and v.status='approved' and v.kind='zip' and (g.owner=auth.uid() or arena_internal.is_admin())
) x
$$;
create function arena_internal.growth_center114() returns jsonb language plpgsql stable security definer set search_path='' as $$
declare u uuid:=auth.uid(); a boolean:=arena_internal.is_admin();begin
if not exists(select 1 from public.profiles where id=u and not suspended and role in ('developer','admin')) then raise exception 'Developer account required';end if;
return jsonb_build_object('admin',a,'candidates',arena_internal.growth_candidates114(),'deals',coalesce((select jsonb_agg(to_jsonb(d)-'owner_id'||jsonb_build_object('name',v.name,'version',v.label,'costs',coalesce((select jsonb_agg(to_jsonb(c) order by c.month,c.created_at) from arena_internal.growth_costs114 c where c.deal_id=d.id),'[]'::jsonb),'months',coalesce((select jsonb_agg(to_jsonb(m) order by m.month) from arena_internal.growth_months114 m where m.deal_id=d.id),'[]'::jsonb)) order by d.created_at desc) from arena_internal.growth_deals114 d join public.versions v on v.id=d.version_id where a or d.owner_id=u),'[]'::jsonb));
end$$;
create function arena_internal.growth_action114(p_action text,p_data jsonb) returns jsonb language plpgsql security definer set search_path='' as $$
declare u uuid:=auth.uid(); a boolean:=arena_internal.is_admin(); d arena_internal.growth_deals114; v public.versions; c jsonb; k uuid; g text; tier text; memo text; mon date; s date;e date;share integer;rec integer;budget bigint;amount bigint;gross bigint;fees bigint;refunds bigint;net bigint;spent bigint;recovered bigint;recoup bigint;take bigint;dev bigint;nextmon date;ref text;scope text;channels text;service text;begin
if not exists(select 1 from public.profiles where id=u and not suspended and role in ('developer','admin')) then raise exception 'Developer account required';end if;
if p_action='apply' then
 k:=(p_data->>'version_id')::uuid;tier:=p_data->>'tier';memo:=trim(coalesce(p_data->>'pitch',''));
 if tier not in ('growth','publishing') or char_length(memo) not between 10 and 2000 then raise exception 'Invalid application';end if;
 select v0.* into v from public.versions v0 join public.games g0 on g0.id=v0.game_id and g0.active=v0.id where v0.id=k and g0.owner=u and not g0.paused and v0.status='approved' for update of g0;
 if not found then raise exception 'Own active published version required';end if;
 select x into c from jsonb_array_elements(arena_internal.growth_candidates114()) x where x->>'version_id'=k::text;
 if not coalesce((c->>(tier||'_ready'))::boolean,false) then raise exception 'Program thresholds not met';end if;
 insert into arena_internal.growth_deals114(game_id,version_id,owner_id,tier,pitch,eligibility) values(v.game_id,k,u,tier,memo,c) returning id into k;
 insert into public.admin_audit(actor,action,target,detail) values(u,'growth_apply',k::text,tier);
 return jsonb_build_object('id',k);
end if;
k:=(p_data->>'deal_id')::uuid;select * into d from arena_internal.growth_deals114 where id=k for update;
if not found or (not a and d.owner_id<>u) then raise exception 'Deal unavailable';end if;
if p_action='acknowledge' then
 if d.owner_id<>u or d.status<>'offered' or p_data->>'confirm'<>'yes' then raise exception 'Owner acknowledgement required';end if;
 update arena_internal.growth_deals114 set status='acknowledged',updated_at=now() where id=k;
elsif not a then raise exception 'Admin required';
elsif p_action in ('review','decline') then
 memo:=trim(coalesce(p_data->>'note',''));if d.status not in ('applied','reviewing') or char_length(memo) not between 1 and 500 then raise exception 'Review note required';end if;
 update arena_internal.growth_deals114 set status=case when p_action='review' then 'reviewing' else 'declined' end,decision=memo,updated_at=now() where id=k;
elsif p_action='offer' then
 if d.status not in ('applied','reviewing') then raise exception 'Application not open';end if;
 share:=(p_data->>'share_pct')::int;rec:=(p_data->>'recoup_pct')::int;budget:=(p_data->>'budget_krw')::bigint;s:=(p_data->>'start_month')::date;e:=(p_data->>'end_month')::date;scope:=trim(coalesce(p_data->>'scope',''));channels:=trim(coalesce(p_data->>'channels',''));
 if share is null or rec is null or budget is null or s is null or e is null or s<>date_trunc('month',s)::date or e<>date_trunc('month',e)::date or s<date_trunc('month',now() at time zone 'UTC')::date or e<s or e>s+interval '23 months' or char_length(scope) not between 10 and 2000 or char_length(channels) not between 1 and 500 then raise exception 'Invalid proposal terms';end if;
 update arena_internal.growth_deals114 set status='offered',share_pct=share,recoup_pct=rec,budget_krw=budget,start_month=s,end_month=e,scope=scope,channels=channels,updated_at=now() where id=k;
elsif p_action='activate' then
 ref:=trim(coalesce(p_data->>'external_ref',''));if d.status<>'acknowledged' or p_data->>'confirm'<>'yes' or char_length(ref) not between 5 and 200 or d.start_month<date_trunc('month',now() at time zone 'UTC')::date then raise exception 'External signed agreement and budget approval required';end if;
 select x into c from jsonb_array_elements(arena_internal.growth_candidates114()) x where x->>'version_id'=d.version_id::text;
 if not coalesce((c->>(d.tier||'_ready'))::boolean,false) then raise exception 'Eligibility changed';end if;
 update arena_internal.growth_deals114 set status='active',external_ref=ref,updated_at=now() where id=k;
elsif p_action in ('cost','settle') then
 if d.status<>'active' then raise exception 'Active agreement record required';end if;
 mon:=(p_data->>'month')::date;
 select coalesce(max(m.month)+interval '1 month',d.start_month)::date into nextmon from arena_internal.growth_months114 m where m.deal_id=k;
 if mon is null or mon<>nextmon or mon>d.end_month or mon>date_trunc('month',now() at time zone 'UTC')::date then raise exception 'Use next unclosed agreement month';end if;
 if p_action='cost' then
 amount:=(p_data->>'amount_krw')::bigint;memo:=trim(coalesce(p_data->>'memo',''));service:=p_data->>'service';
 select coalesce(sum(c0.amount_krw),0) into spent from arena_internal.growth_costs114 c0 where c0.deal_id=k;
 if amount is null or amount<=0 or amount+spent>d.budget_krw then raise exception 'Approved cost budget exceeded';end if;
 insert into arena_internal.growth_costs114(deal_id,month,service,amount_krw,memo) values(k,mon,service,amount,memo);
 else
 if mon>=date_trunc('month',now() at time zone 'UTC')::date then raise exception 'Only completed months can be recorded';end if;
 gross:=(p_data->>'gross_krw')::bigint;fees:=(p_data->>'fees_krw')::bigint;refunds:=(p_data->>'refunds_krw')::bigint;ref:=trim(coalesce(p_data->>'evidence_ref',''));
 if gross is null or fees is null or refunds is null or gross not between 0 and 1000000000000 or fees<0 or refunds<0 or fees>gross or refunds>gross-fees or char_length(ref) not between 5 and 200 or p_data->>'confirm'<>'yes' then raise exception 'Valid reconciliation reference and confirmation required';end if;
 net:=gross-fees-refunds;
 select coalesce(sum(c0.amount_krw),0) into spent from arena_internal.growth_costs114 c0 where c0.deal_id=k and c0.month<=mon;
 select coalesce(sum(m.recoup_krw),0) into recovered from arena_internal.growth_months114 m where m.deal_id=k;
 recoup:=least(greatest(spent-recovered,0),floor(net::numeric*d.recoup_pct/100)::bigint);
 take:=floor((net-recoup)::numeric*d.share_pct/100)::bigint;dev:=net-recoup-take;
 insert into arena_internal.growth_months114 values(k,mon,gross,fees,refunds,net,recoup,take,dev,ref,now());
 end if;
elsif p_action='close' then
 if d.status<>'active' or not exists(select 1 from arena_internal.growth_months114 m where m.deal_id=k and m.month=d.end_month) or char_length(trim(coalesce(p_data->>'note',''))) not between 1 and 500 then raise exception 'All agreement months must be recorded before close';end if;
 update arena_internal.growth_deals114 set status='closed',decision=trim(p_data->>'note'),updated_at=now() where id=k;
else raise exception 'Unknown action';end if;
insert into public.admin_audit(actor,action,target,detail) values(u,'growth_'||p_action,k::text,case when p_action in ('review','decline','close') then coalesce(p_data->>'note','') else 'Recorded' end);
return jsonb_build_object('id',k,'action',p_action);
end$$;
create function public.growth_center114() returns jsonb language sql stable security invoker set search_path='' as $$select arena_internal.growth_center114()$$;
create function public.growth_action114(p_action text,p_data jsonb) returns jsonb language sql security invoker set search_path='' as $$select arena_internal.growth_action114($1,$2)$$;
revoke all on function arena_internal.growth_candidates114(),arena_internal.growth_center114(),arena_internal.growth_action114(text,jsonb),public.growth_center114(),public.growth_action114(text,jsonb) from public,anon,authenticated;
grant execute on function arena_internal.growth_center114(),arena_internal.growth_action114(text,jsonb),public.growth_center114(),public.growth_action114(text,jsonb) to authenticated;
notify pgrst,'reload schema';
