
alter table public.versions add column ai_status text not null default 'waiting' check(ai_status in ('waiting','running','passed','blocked','error','legacy')), add column ai_score integer check(ai_score between 0 and 100), add column ai_report jsonb, add column ai_checked_at timestamptz, add column ai_attempts integer not null default 0, add column ai_job uuid, add column ai_package_sha text;
update public.versions set ai_status='legacy' where status<>'pending';
create function arena_internal.ai_approval_gate() returns trigger language plpgsql security invoker set search_path='' as $$begin
if new.status='approved' and old.status is distinct from 'approved' and (new.ai_status<>'passed' or new.ai_package_sha is null or new.kind<>'zip') then raise exception 'AI screening must pass before manual approval';end if;
return new;end$$;
revoke all on function arena_internal.ai_approval_gate() from public,anon,authenticated;
create trigger ai_approval_gate before update on public.versions for each row execute function arena_internal.ai_approval_gate();
create function public.ai_review_begin(p_version uuid,p_user uuid) returns jsonb language plpgsql security invoker set search_path='' as $$declare v public.versions;g public.games;j uuid;begin
if current_user<>'service_role' then raise exception 'Worker only';end if;
select * into v from public.versions where id=p_version for update;
if not found or v.status<>'pending' then raise exception 'Pending version required';end if;
select * into g from public.games where id=v.game_id;
if not exists(select 1 from public.profiles p where p.id=p_user and not p.suspended and (p.role='admin' or (p.id=g.owner and p.role='developer'))) then raise exception 'Not authorized';end if;
if v.ai_status in ('passed','blocked') or v.ai_attempts>=3 or (v.ai_status='running' and v.ai_checked_at>now()-interval '5 minutes') then raise exception 'Review not available';end if;
if (select count(*) from public.versions z join public.games h on h.id=z.game_id where h.owner=g.owner and z.ai_checked_at>now()-interval '1 day')>=10 then raise exception 'Daily review limit';end if;
j=gen_random_uuid();update public.versions set ai_status='running',ai_job=j,ai_attempts=ai_attempts+1,ai_checked_at=now() where id=p_version;
return jsonb_build_object('job',j,'kind',v.kind,'path',v.path,'name',v.name,'description',v.description,'genre',v.genre);end$$;
create function public.ai_review_finish(p_version uuid,p_job uuid,p_status text,p_score integer,p_report jsonb,p_sha text) returns void language plpgsql security invoker set search_path='' as $$begin
if current_user<>'service_role' then raise exception 'Worker only';end if;
if p_status not in ('passed','blocked','error') or (p_status='passed' and (p_score is null or p_score<75 or p_sha is null or length(p_sha)<>64)) or length(p_report::text)>12000 then raise exception 'Invalid review';end if;
update public.versions set ai_status=p_status,ai_score=p_score,ai_report=p_report,ai_package_sha=p_sha,ai_checked_at=now() where id=p_version and ai_job=p_job and ai_status='running' and status='pending';if not found then raise exception 'Review expired';end if;end$$;
revoke all on function public.ai_review_begin(uuid,uuid),public.ai_review_finish(uuid,uuid,text,integer,jsonb,text) from public,anon,authenticated;
grant execute on function public.ai_review_begin(uuid,uuid),public.ai_review_finish(uuid,uuid,text,integer,jsonb,text) to service_role;
grant select,update on public.versions to service_role;grant select on public.games,public.profiles to service_role;
notify pgrst,'reload schema';