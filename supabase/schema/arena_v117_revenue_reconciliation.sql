
create table arena_internal.settlement_reviews117(
 id uuid primary key default gen_random_uuid(),deal_id uuid not null references arena_internal.growth_deals114(id),
 month date not null check(month=date_trunc('month',month)::date),revision integer not null check(revision>0),
 kind text not null check(kind in ('initial','correction')),
 status text not null default 'submitted' check(status in ('submitted','verified','acknowledged','returned','disputed','finalized')),
 gross_krw bigint not null check(gross_krw between 0 and 1000000000000),
 fees_krw bigint not null check(fees_krw>=0),refunds_krw bigint not null check(refunds_krw>=0),
 evidence_ref text not null check(char_length(evidence_ref) between 5 and 200),
 source_note text not null check(char_length(source_note) between 3 and 1000),
 reason text not null default '' check(char_length(reason)<=500),
 calculation jsonb,review_note text not null default '',response_note text not null default '',
 submitted_by uuid not null references public.profiles(id),verified_by uuid references public.profiles(id),acknowledged_by uuid references public.profiles(id),finalized_by uuid references public.profiles(id),
 created_at timestamptz not null default now(),updated_at timestamptz not null default now(),
 unique(deal_id,month,revision),check(fees_krw+refunds_krw<=gross_krw)
);
create unique index settlement_open117 on arena_internal.settlement_reviews117(deal_id) where status in ('submitted','verified','acknowledged');
alter table arena_internal.settlement_reviews117 enable row level security;
revoke all on arena_internal.settlement_reviews117 from public,anon,authenticated;
-- Original statements remain immutable. Latest finalized correction replaces the reporting values only.
create view arena_internal.settlement_effective117 with (security_invoker=true) as
select m.deal_id,m.month,
 coalesce(c.gross_krw,m.gross_krw) gross_krw,coalesce(c.fees_krw,m.fees_krw) fees_krw,coalesce(c.refunds_krw,m.refunds_krw) refunds_krw,
 coalesce((c.calculation->>'net_krw')::bigint,m.net_krw) net_krw,
 coalesce((c.calculation->>'recoup_krw')::bigint,m.recoup_krw) recoup_krw,
 coalesce((c.calculation->>'latis_share_krw')::bigint,m.latis_share_krw) latis_share_krw,
 coalesce((c.calculation->>'developer_krw')::bigint,m.developer_krw) developer_krw,
 coalesce(c.evidence_ref,m.evidence_ref) evidence_ref,m.created_at,coalesce(c.revision,0) correction_revision
from arena_internal.growth_months114 m
left join lateral(select r.* from arena_internal.settlement_reviews117 r where r.deal_id=m.deal_id and r.month=m.month and r.kind='correction' and r.status='finalized' order by r.revision desc limit 1)c on true;
revoke all on arena_internal.settlement_effective117 from public,anon,authenticated;
create function arena_internal.settlement_calc117(p_deal uuid,p_month date,p_gross bigint,p_fees bigint,p_refunds bigint) returns jsonb language plpgsql stable security definer set search_path='' as $$
declare d arena_internal.growth_deals114;spent bigint;recovered bigint;net bigint;recoup bigint;take bigint;begin
select * into d from arena_internal.growth_deals114 where id=p_deal;
if not found or d.share_pct is null or d.recoup_pct is null or p_gross is null or p_fees is null or p_refunds is null or p_gross not between 0 and 1000000000000 or p_fees<0 or p_refunds<0 or p_fees>p_gross or p_refunds>p_gross-p_fees then raise exception 'Invalid settlement amounts';end if;
select coalesce(sum(amount_krw),0) into spent from arena_internal.growth_costs114 where deal_id=p_deal and month<=p_month;
select coalesce(sum(recoup_krw),0) into recovered from arena_internal.settlement_effective117 where deal_id=p_deal and month<p_month;
net:=p_gross-p_fees-p_refunds;
recoup:=least(greatest(spent-recovered,0),floor(net::numeric*d.recoup_pct/100)::bigint);
take:=floor((net-recoup)::numeric*d.share_pct/100)::bigint;
return jsonb_build_object('net_krw',net,'recoup_krw',recoup,'latis_share_krw',take,'developer_krw',net-recoup-take,'cost_to_date_krw',spent,'prior_recoup_krw',recovered,'share_pct',d.share_pct,'recoup_pct',d.recoup_pct);
end$$;
create function arena_internal.settlement_center117() returns jsonb language plpgsql stable security definer set search_path='' as $$
declare u uuid:=auth.uid();a boolean:=arena_internal.is_admin();begin
if not exists(select 1 from public.profiles where id=u and not suspended and role in ('developer','admin')) then raise exception 'Developer account required';end if;
return jsonb_build_object('admin',a,'deals',coalesce((select jsonb_agg(jsonb_build_object('id',d.id,'name',v.name,'version',v.label,'own',d.owner_id=u,'status',d.status,'start_month',d.start_month,'end_month',d.end_month,'channels',d.channels,'share_pct',d.share_pct,'recoup_pct',d.recoup_pct,'next_month',coalesce((select max(m.month)+interval '1 month' from arena_internal.growth_months114 m where m.deal_id=d.id),d.start_month)::date,'latest_month',(select max(m.month) from arena_internal.growth_months114 m where m.deal_id=d.id),'originals',coalesce((select jsonb_agg(to_jsonb(m) order by m.month) from arena_internal.growth_months114 m where m.deal_id=d.id),'[]'::jsonb),'months',coalesce((select jsonb_agg(to_jsonb(m) order by m.month) from arena_internal.settlement_effective117 m where m.deal_id=d.id),'[]'::jsonb),'costs',coalesce((select jsonb_agg(jsonb_build_object('month',c.month,'amount_krw',c.amount) order by c.month) from (select month,sum(amount_krw) amount from arena_internal.growth_costs114 where deal_id=d.id group by month)c),'[]'::jsonb),'reviews',coalesce((select jsonb_agg(to_jsonb(r)-'submitted_by'-'verified_by'-'acknowledged_by'-'finalized_by' order by r.month desc,r.revision desc) from arena_internal.settlement_reviews117 r where r.deal_id=d.id),'[]'::jsonb)) order by d.created_at desc) from arena_internal.growth_deals114 d join public.versions v on v.id=d.version_id where d.status in ('active','closed') and (a or d.owner_id=u)),'[]'::jsonb));
end$$;
create function arena_internal.settlement_action117(p_action text,p_data jsonb) returns jsonb language plpgsql security definer set search_path='' as $$
declare u uuid:=auth.uid();a boolean:=arena_internal.is_admin();d arena_internal.growth_deals114;r arena_internal.settlement_reviews117;k uuid;rid uuid;mon date;latest date;nextmon date;kind text;gross bigint;fees bigint;refunds bigint;ref text;source text;memo text;reason text;calc jsonb;rev integer;begin
if not exists(select 1 from public.profiles where id=u and not suspended and role in ('developer','admin')) then raise exception 'Developer account required';end if;
if p_action='submit' then
 k:=(p_data->>'deal_id')::uuid;
else
 rid:=(p_data->>'review_id')::uuid;select deal_id into k from arena_internal.settlement_reviews117 where id=rid;
end if;
select * into d from arena_internal.growth_deals114 where id=k for update;
if not found or (not a and d.owner_id<>u) then raise exception 'Agreement unavailable';end if;
if d.status<>'active' then raise exception 'Active agreement required';end if;
select max(month) into latest from arena_internal.growth_months114 where deal_id=k;
nextmon:=coalesce((latest+interval '1 month')::date,d.start_month);
if p_action='submit' then
 if exists(select 1 from arena_internal.settlement_reviews117 where deal_id=k and status in ('submitted','verified','acknowledged')) then raise exception 'Resolve open review first';end if;
 kind:=p_data->>'kind';mon:=(p_data->>'month')::date;gross:=(p_data->>'gross_krw')::bigint;fees:=(p_data->>'fees_krw')::bigint;refunds:=(p_data->>'refunds_krw')::bigint;ref:=trim(coalesce(p_data->>'evidence_ref',''));source:=trim(coalesce(p_data->>'source_note',''));reason:=trim(coalesce(p_data->>'reason',''));
 if kind is null or kind not in ('initial','correction') or mon is null or mon<d.start_month or mon>d.end_month or mon>=date_trunc('month',now() at time zone 'UTC')::date or (kind='initial' and mon is distinct from nextmon) or (kind='correction' and (mon is distinct from latest or char_length(reason)<5)) or char_length(ref) not between 5 and 200 or char_length(source) not between 3 and 1000 or char_length(reason)>500 or (p_data->>'confirm') is distinct from 'yes' then raise exception 'Invalid evidence, period or confirmation';end if;
 calc:=arena_internal.settlement_calc117(k,mon,gross,fees,refunds);
 select coalesce(max(revision),0)+1 into rev from arena_internal.settlement_reviews117 where deal_id=k and month=mon;
 insert into arena_internal.settlement_reviews117(deal_id,month,revision,kind,gross_krw,fees_krw,refunds_krw,evidence_ref,source_note,reason,calculation,submitted_by) values(k,mon,rev,kind,gross,fees,refunds,ref,source,reason,calc,u) returning id into rid;
else
 select * into r from arena_internal.settlement_reviews117 where id=rid and deal_id=k for update;
 if not found or r.status not in ('submitted','verified','acknowledged') then raise exception 'Review unavailable';end if;
 memo:=trim(coalesce(p_data->>'note',''));
 if p_action='verify' then
  if not a or u=d.owner_id or r.status<>'submitted' or char_length(memo) not between 1 and 1000 or (p_data->>'confirm') is distinct from 'yes' then raise exception 'Independent administrator verification required';end if;
  calc:=arena_internal.settlement_calc117(k,r.month,r.gross_krw,r.fees_krw,r.refunds_krw);
  update arena_internal.settlement_reviews117 set status='verified',calculation=calc,verified_by=u,review_note=memo,updated_at=now() where id=rid;
 elsif p_action='ack' or p_action='dispute' then
  if u<>d.owner_id or r.status<>'verified' or (p_action='ack' and (p_data->>'confirm') is distinct from 'yes') or (p_action='dispute' and char_length(memo) not between 1 and 1000) then raise exception 'Developer response required';end if;
  update arena_internal.settlement_reviews117 set status=case when p_action='ack' then 'acknowledged' else 'disputed' end,acknowledged_by=case when p_action='ack' then u end,response_note=memo,updated_at=now() where id=rid;
 elsif p_action='return' then
  if not a or u=d.owner_id or char_length(memo) not between 1 and 1000 then raise exception 'Independent administrator return reason required';end if;
  update arena_internal.settlement_reviews117 set status='returned',response_note=memo,updated_at=now() where id=rid;
 elsif p_action='finalize' then
  if not a or u=d.owner_id or r.status<>'acknowledged' or r.acknowledged_by is distinct from d.owner_id or r.verified_by is null or r.verified_by=d.owner_id or (p_data->>'confirm') is distinct from 'yes' then raise exception 'Verified and developer-acknowledged statement required';end if;
  if (r.kind='initial' and r.month is distinct from nextmon) or (r.kind='correction' and r.month is distinct from latest) then raise exception 'Period changed; return review';end if;
  calc:=arena_internal.settlement_calc117(k,r.month,r.gross_krw,r.fees_krw,r.refunds_krw);
  if calc is distinct from r.calculation then raise exception 'Calculation changed; return and resubmit';end if;
  update arena_internal.settlement_reviews117 set status='finalized',finalized_by=u,updated_at=now() where id=rid;
  if r.kind='initial' then
   insert into arena_internal.growth_months114(deal_id,month,gross_krw,fees_krw,refunds_krw,net_krw,recoup_krw,latis_share_krw,developer_krw,evidence_ref) values(k,r.month,r.gross_krw,r.fees_krw,r.refunds_krw,(calc->>'net_krw')::bigint,(calc->>'recoup_krw')::bigint,(calc->>'latis_share_krw')::bigint,(calc->>'developer_krw')::bigint,r.evidence_ref);
  end if;
 else raise exception 'Unknown settlement action';end if;
end if;
insert into public.admin_audit(actor,action,target,detail) values(u,'settlement_'||p_action,rid::text,'Recorded');
return jsonb_build_object('id',rid,'action',p_action);
end$$;
-- Legacy direct settlement cannot bypass independent verification.
create function arena_internal.settlement_insert_guard117() returns trigger language plpgsql security definer set search_path='' as $$
begin
if not exists(select 1 from arena_internal.settlement_reviews117 r where r.deal_id=new.deal_id and r.month=new.month and r.kind='initial' and r.status='finalized' and r.gross_krw=new.gross_krw and r.fees_krw=new.fees_krw and r.refunds_krw=new.refunds_krw and r.evidence_ref=new.evidence_ref and (r.calculation->>'net_krw')::bigint=new.net_krw and (r.calculation->>'recoup_krw')::bigint=new.recoup_krw and (r.calculation->>'latis_share_krw')::bigint=new.latis_share_krw and (r.calculation->>'developer_krw')::bigint=new.developer_krw) then raise exception 'Use verified Revenue Share Center workflow';end if;return new;end$$;
create trigger settlement_insert_guard117 before insert on arena_internal.growth_months114 for each row execute function arena_internal.settlement_insert_guard117();
create function arena_internal.settlement_cost_freeze117() returns trigger language plpgsql security definer set search_path='' as $$
begin
perform 1 from arena_internal.growth_deals114 where id=new.deal_id for update;
if exists(select 1 from arena_internal.settlement_reviews117 r where r.deal_id=new.deal_id and r.month>=new.month and r.status in ('verified','acknowledged')) then raise exception 'Return verified settlement before changing cost';end if;return new;end$$;
create trigger settlement_cost_freeze117 before insert on arena_internal.growth_costs114 for each row execute function arena_internal.settlement_cost_freeze117();
create function arena_internal.settlement_close_guard117() returns trigger language plpgsql security definer set search_path='' as $$
begin if new.status='closed' and old.status is distinct from 'closed' and exists(select 1 from arena_internal.settlement_reviews117 where deal_id=new.id and status in ('submitted','verified','acknowledged','disputed') and not exists(select 1 from arena_internal.settlement_reviews117 x where x.deal_id=new.id and x.month=settlement_reviews117.month and x.revision>settlement_reviews117.revision and x.status='finalized')) then raise exception 'Resolve settlement reviews before closing agreement';end if;return new;end$$;
create trigger settlement_close_guard117 before update of status on arena_internal.growth_deals114 for each row execute function arena_internal.settlement_close_guard117();
-- Existing dashboards consume effective amounts, not stale originals.
do $$declare src text;updated text;begin select pg_get_functiondef('arena_internal.growth_center114()'::regprocedure) into src;updated:=replace(src,'from arena_internal.growth_months114 m','from arena_internal.settlement_effective117 m');if updated=src then raise exception 'Dashboard anchor missing';end if;execute updated;end$$;
create function public.settlement_center117() returns jsonb language sql stable security invoker set search_path='' as $$select arena_internal.settlement_center117()$$;
create function public.settlement_action117(p_action text,p_data jsonb) returns jsonb language sql security invoker set search_path='' as $$select arena_internal.settlement_action117($1,$2)$$;
revoke all on function arena_internal.settlement_calc117(uuid,date,bigint,bigint,bigint),arena_internal.settlement_insert_guard117(),arena_internal.settlement_cost_freeze117(),arena_internal.settlement_close_guard117(),arena_internal.settlement_center117(),arena_internal.settlement_action117(text,jsonb),public.settlement_center117(),public.settlement_action117(text,jsonb) from public,anon,authenticated;
grant execute on function arena_internal.settlement_center117(),arena_internal.settlement_action117(text,jsonb),public.settlement_center117(),public.settlement_action117(text,jsonb) to authenticated;
notify pgrst,'reload schema';
