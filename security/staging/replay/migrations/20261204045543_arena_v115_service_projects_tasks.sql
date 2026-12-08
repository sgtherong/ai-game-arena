
create table arena_internal.service_teams115(
 id uuid primary key default gen_random_uuid(), name text not null unique check(char_length(name) between 2 and 80),
 service text not null check(service in ('localization','qa','lqa','cs_cm','monitoring','audio','marketing','hosting','publishing')), enabled boolean not null default true
);
insert into arena_internal.service_teams115(name,service) values ('Localization','localization'),('Functional QA','qa'),('LQA','lqa'),('CS / CM','cs_cm'),('Monitoring','monitoring'),('Audio','audio'),('Marketing','marketing'),('Hosting','hosting'),('Publishing','publishing');
create table arena_internal.service_members115(
 team_id uuid not null references arena_internal.service_teams115(id),user_id uuid not null references public.profiles(id),display_name text not null check(char_length(display_name) between 2 and 80), primary key(team_id,user_id)
);
create table arena_internal.service_projects115(
 deal_id uuid primary key references arena_internal.growth_deals114(id),title text not null check(char_length(title) between 3 and 120),created_at timestamptz not null default now()
);
create table arena_internal.service_tasks115(
 id uuid primary key default gen_random_uuid(),deal_id uuid not null references arena_internal.service_projects115(deal_id),team_id uuid not null references arena_internal.service_teams115(id),
 assignee uuid references public.profiles(id),title text not null check(char_length(title) between 3 and 150),brief text not null check(char_length(brief) between 3 and 2000),start_date date not null,due_date date not null,
 budget_krw bigint not null check(budget_krw between 0 and 1000000000),status text not null default 'todo' check(status in ('todo','working','blocked','review','done')),
 progress integer not null default 0 check(progress between 0 and 100),deliverable text not null default '' check(char_length(deliverable)<=1000),review_note text not null default '' check(char_length(review_note)<=1000),
 revision integer not null default 0,updated_at timestamptz not null default now(),check(start_date<=due_date),check((status='done' and progress=100) or (status<>'done' and progress<100))
);
alter table arena_internal.growth_costs114 add column task_id uuid references arena_internal.service_tasks115(id);
create index service_tasks115_deal on arena_internal.service_tasks115(deal_id);
create index service_tasks115_assignee on arena_internal.service_tasks115(assignee);
create index growth_costs115_task on arena_internal.growth_costs114(task_id);
alter table arena_internal.service_teams115 enable row level security;
alter table arena_internal.service_members115 enable row level security;
alter table arena_internal.service_projects115 enable row level security;
alter table arena_internal.service_tasks115 enable row level security;
revoke all on arena_internal.service_teams115,arena_internal.service_members115,arena_internal.service_projects115,arena_internal.service_tasks115 from public,anon,authenticated;
create function arena_internal.service_cost_guard115() returns trigger language plpgsql security definer set search_path='' as $$
declare d arena_internal.growth_deals114; t arena_internal.service_tasks115; allocated bigint; unallocated bigint; actual bigint;begin
 select * into d from arena_internal.growth_deals114 where id=new.deal_id for update;
 if not found or d.status<>'active' then raise exception 'Active agreement required';end if;
 if new.task_id is null then
  select coalesce(sum(budget_krw),0) into allocated from arena_internal.service_tasks115 where deal_id=d.id;
  select coalesce(sum(amount_krw),0) into unallocated from arena_internal.growth_costs114 where deal_id=d.id and task_id is null;
  if allocated+unallocated+new.amount_krw>d.budget_krw then raise exception 'Cost exceeds unallocated agreement budget';end if;
 else
  select * into t from arena_internal.service_tasks115 where id=new.task_id and deal_id=d.id;
  if not found or t.status='todo' or not exists(select 1 from arena_internal.service_teams115 where id=t.team_id and service=new.service) then raise exception 'Task cost must match started task and service';end if;
  select coalesce(sum(amount_krw),0) into actual from arena_internal.growth_costs114 where task_id=t.id;
  if actual+new.amount_krw>t.budget_krw then raise exception 'Task budget exceeded';end if;
 end if;
 return new;end$$;
create trigger service_cost_guard115 before insert on arena_internal.growth_costs114 for each row execute function arena_internal.service_cost_guard115();
create function arena_internal.service_center115() returns jsonb language plpgsql stable security definer set search_path='' as $$
declare u uuid:=auth.uid();a boolean:=arena_internal.is_admin();begin
 if not exists(select 1 from public.profiles where id=u and not suspended) then raise exception 'Active account required';end if;
 return jsonb_build_object('admin',a,
 'teams',case when a then coalesce((select jsonb_agg(to_jsonb(t)||jsonb_build_object('members',coalesce((select jsonb_agg(jsonb_build_object('user_id',m.user_id,'display_name',m.display_name) order by m.display_name) from arena_internal.service_members115 m where m.team_id=t.id),'[]'::jsonb)) order by t.name) from arena_internal.service_teams115 t),'[]'::jsonb) else '[]'::jsonb end,
 'agreements',case when a then coalesce((select jsonb_agg(jsonb_build_object('id',d.id,'name',v.name,'version',v.label,'budget_krw',d.budget_krw,'start_month',d.start_month,'end_month',d.end_month,'scope',d.scope) order by v.name) from arena_internal.growth_deals114 d join public.versions v on v.id=d.version_id where d.status='active' and not exists(select 1 from arena_internal.service_projects115 p where p.deal_id=d.id)),'[]'::jsonb) else '[]'::jsonb end,
 'projects',coalesce((select jsonb_agg(jsonb_build_object('deal_id',p.deal_id,'title',p.title,'game',v.name,'version',v.label,'status',d.status,'own',d.owner_id=u,'start_month',d.start_month,'end_month',d.end_month,'scope',case when a or d.owner_id=u then d.scope end,'budget_krw',case when a or d.owner_id=u then d.budget_krw end,'allocated_krw',case when a or d.owner_id=u then (select coalesce(sum(t.budget_krw),0) from arena_internal.service_tasks115 t where t.deal_id=d.id) end,'actual_krw',case when a or d.owner_id=u then (select coalesce(sum(c.amount_krw),0) from arena_internal.growth_costs114 c where c.deal_id=d.id) end,'unallocated_actual_krw',case when a or d.owner_id=u then (select coalesce(sum(c.amount_krw),0) from arena_internal.growth_costs114 c where c.deal_id=d.id and c.task_id is null) end,
 'tasks',coalesce((select jsonb_agg(jsonb_build_object('id',t.id,'team_id',t.team_id,'team',tm.name,'service',tm.service,'title',t.title,'brief',t.brief,'start_date',t.start_date,'due_date',t.due_date,'status',t.status,'progress',t.progress,'revision',t.revision,'can_work',a or (t.assignee=u and tm.enabled and exists(select 1 from arena_internal.service_members115 m where m.team_id=t.team_id and m.user_id=u)),'assignee',case when a then t.assignee end,'assignee_name',case when a then (select m.display_name from arena_internal.service_members115 m where m.team_id=t.team_id and m.user_id=t.assignee) end,'budget_krw',case when a or d.owner_id=u then t.budget_krw end,'actual_krw',case when a or d.owner_id=u then (select coalesce(sum(c.amount_krw),0) from arena_internal.growth_costs114 c where c.task_id=t.id) end,'deliverable',case when a or t.assignee=u or (d.owner_id=u and t.status='done') then t.deliverable end,'review_note',case when a or t.assignee=u then t.review_note end) order by t.due_date,t.title) from arena_internal.service_tasks115 t join arena_internal.service_teams115 tm on tm.id=t.team_id where t.deal_id=d.id and (a or d.owner_id=u or (t.assignee=u and tm.enabled and exists(select 1 from arena_internal.service_members115 m where m.team_id=t.team_id and m.user_id=u)))),'[]'::jsonb)) order by p.created_at desc) from arena_internal.service_projects115 p join arena_internal.growth_deals114 d on d.id=p.deal_id join public.versions v on v.id=d.version_id where a or d.owner_id=u or exists(select 1 from arena_internal.service_tasks115 t join arena_internal.service_members115 m on m.team_id=t.team_id and m.user_id=u join arena_internal.service_teams115 tm on tm.id=t.team_id and tm.enabled where t.deal_id=d.id and t.assignee=u)),'[]'::jsonb));
end$$;
create function arena_internal.service_action115(p_action text,p_data jsonb) returns jsonb language plpgsql security definer set search_path='' as $$
declare u uuid:=auth.uid();a boolean:=arena_internal.is_admin();d arena_internal.growth_deals114;t arena_internal.service_tasks115;tm arena_internal.service_teams115;k uuid;tid uuid;uid uuid;label text;svc text;brief text;memo text;state text;st date;due date;mon date;nextmon date;amount bigint;allocation bigint;spent bigint;pr integer;rev integer;begin
 if not exists(select 1 from public.profiles where id=u and not suspended) then raise exception 'Active account required';end if;
 if p_action in ('team','member','remove_member') then
  if not a then raise exception 'Admin required';end if;
  if p_action='team' then
   insert into arena_internal.service_teams115(name,service) values(trim(p_data->>'name'),p_data->>'service') returning id into k;
  else
   k:=(p_data->>'team_id')::uuid;uid:=(p_data->>'user_id')::uuid;
   if p_action='member' then
    if not exists(select 1 from public.profiles where id=uid and not suspended) then raise exception 'Existing active account required';end if;
    insert into arena_internal.service_members115(team_id,user_id,display_name) values(k,uid,trim(p_data->>'display_name')) on conflict(team_id,user_id) do update set display_name=excluded.display_name;
   else
    if exists(select 1 from arena_internal.service_tasks115 where team_id=k and assignee=uid and status<>'done') then raise exception 'Reassign open tasks before removing member';end if;
    delete from arena_internal.service_members115 where team_id=k and user_id=uid;
   end if;
  end if;
 elsif p_action='project' or p_action='task' then
  if not a then raise exception 'Admin required';end if;
  k:=(p_data->>'deal_id')::uuid;select * into d from arena_internal.growth_deals114 where id=k for update;
  if not found or d.status<>'active' then raise exception 'Active agreement required';end if;
  if (p_data->>'confirm') is distinct from 'yes' then raise exception 'Scope confirmation required';end if;
  if p_action='project' then insert into arena_internal.service_projects115(deal_id,title) values(k,trim(p_data->>'title'));
  else
   tid:=(p_data->>'team_id')::uuid;uid:=nullif(p_data->>'assignee','')::uuid;st:=(p_data->>'start_date')::date;due:=(p_data->>'due_date')::date;amount:=(p_data->>'budget_krw')::bigint;
   if not exists(select 1 from arena_internal.service_teams115 where id=tid and enabled) then raise exception 'Active team required';end if;
   if uid is not null and not exists(select 1 from arena_internal.service_members115 m join public.profiles p on p.id=m.user_id and not p.suspended where m.team_id=tid and m.user_id=uid) then raise exception 'Assignee must belong to team';end if;
   if st is null or due is null or st<d.start_month or due>=d.end_month+interval '1 month' or due<st or amount is null or amount<0 then raise exception 'Dates or budget outside agreement';end if;
   select coalesce(sum(budget_krw),0) into allocation from arena_internal.service_tasks115 where deal_id=k;
   select coalesce(sum(amount_krw),0) into spent from arena_internal.growth_costs114 where deal_id=k and task_id is null;
   if allocation+spent+amount>d.budget_krw then raise exception 'Agreement allocation exceeded';end if;
   insert into arena_internal.service_tasks115(deal_id,team_id,assignee,title,brief,start_date,due_date,budget_krw) values(k,tid,uid,trim(p_data->>'title'),trim(p_data->>'brief'),st,due,amount) returning id into k;
  end if;
 else
  k:=(p_data->>'task_id')::uuid;
  select * into t from arena_internal.service_tasks115 where id=k;
  if not found then raise exception 'Task unavailable';end if;
  select * into d from arena_internal.growth_deals114 where id=t.deal_id for update;
  select * into t from arena_internal.service_tasks115 where id=k for update;
  select * into tm from arena_internal.service_teams115 where id=t.team_id;
  if not a and not (t.assignee is not distinct from u and tm.enabled and exists(select 1 from arena_internal.service_members115 where team_id=t.team_id and user_id=u)) then raise exception 'Task unavailable';end if;
  if d.status<>'active' then raise exception 'Agreement is not active';end if;
  if p_action<>'cost' and (p_data->>'revision')::int is distinct from t.revision then raise exception 'Task changed; reload first';end if;
  if p_action='assign' then
   if not a or t.status='done' then raise exception 'Open task admin assignment required';end if;
   uid:=nullif(p_data->>'assignee','')::uuid;
   if uid is not null and not exists(select 1 from arena_internal.service_members115 m join public.profiles p on p.id=m.user_id and not p.suspended where m.team_id=t.team_id and m.user_id=uid) then raise exception 'Assignee must belong to team';end if;
   st:=(p_data->>'start_date')::date;due:=(p_data->>'due_date')::date;
   if st is null or due is null or st<d.start_month or due>=d.end_month+interval '1 month' or due<st then raise exception 'Dates outside agreement';end if;
   update arena_internal.service_tasks115 set assignee=uid,start_date=st,due_date=due,revision=revision+1,updated_at=now() where id=k;
  elsif p_action='progress' then
   state:=p_data->>'status';pr:=(p_data->>'progress')::int;
   if t.status not in ('todo','working','blocked') or state not in ('working','blocked') or pr is null or pr not between 0 and 99 then raise exception 'Invalid progress transition';end if;
   update arena_internal.service_tasks115 set status=state,progress=pr,revision=revision+1,updated_at=now() where id=k;
  elsif p_action='submit' then
   memo:=trim(coalesce(p_data->>'deliverable',''));
   if t.status not in ('working','blocked') or char_length(memo) not between 3 and 1000 then raise exception 'Started task and deliverable reference required';end if;
   update arena_internal.service_tasks115 set status='review',progress=99,deliverable=memo,revision=revision+1,updated_at=now() where id=k;
  elsif p_action in ('approve','return') then
   memo:=trim(coalesce(p_data->>'note',''));
   if not a or t.status<>'review' or char_length(memo) not between 1 and 1000 or (p_action='approve' and (p_data->>'confirm') is distinct from 'yes') then raise exception 'Admin review and explicit confirmation required';end if;
   update arena_internal.service_tasks115 set status=case when p_action='approve' then 'done' else 'working' end,progress=case when p_action='approve' then 100 else 90 end,review_note=memo,revision=revision+1,updated_at=now() where id=k;
  elsif p_action='cost' then
   if not a or (p_data->>'confirm') is distinct from 'yes' then raise exception 'Admin actual cost confirmation required';end if;
   mon:=(p_data->>'month')::date;amount:=(p_data->>'amount_krw')::bigint;memo:=trim(coalesce(p_data->>'memo',''));
   select coalesce(max(m.month)+interval '1 month',d.start_month)::date into nextmon from arena_internal.growth_months114 m where m.deal_id=d.id;
   if mon is null or mon<>nextmon or mon>d.end_month or mon>date_trunc('month',now() at time zone 'UTC')::date or amount is null or amount<=0 or char_length(memo) not between 1 and 500 then raise exception 'Valid unclosed month, amount and evidence required';end if;
   insert into arena_internal.growth_costs114(deal_id,month,service,amount_krw,memo,task_id) values(d.id,mon,tm.service,amount,memo,k);
  else raise exception 'Unknown action';end if;
 end if;
 insert into public.admin_audit(actor,action,target,detail) values(u,'service_'||p_action,k::text,'Recorded');
 return jsonb_build_object('id',k,'action',p_action);
end$$;
create function public.service_center115() returns jsonb language sql stable security invoker set search_path='' as $$select arena_internal.service_center115()$$;
create function public.service_action115(p_action text,p_data jsonb) returns jsonb language sql security invoker set search_path='' as $$select arena_internal.service_action115($1,$2)$$;
revoke all on function arena_internal.service_cost_guard115(),arena_internal.service_center115(),arena_internal.service_action115(text,jsonb),public.service_center115(),public.service_action115(text,jsonb) from public,anon,authenticated;
grant execute on function arena_internal.service_center115(),arena_internal.service_action115(text,jsonb),public.service_center115(),public.service_action115(text,jsonb) to authenticated;
notify pgrst,'reload schema';
