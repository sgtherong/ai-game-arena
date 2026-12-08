-- LAB ONLY: apply after 24 historical migrations in disposable PostgreSQL.
-- No production migration or deployed API. Scanner role is a test role.
\set ON_ERROR_STOP on
begin;
create role agn_scan_writer nologin;
grant usage on schema arena_internal to agn_scan_writer;
create table arena_internal.security_scan121(
 id bigint generated always as identity primary key,
 version_id uuid not null references public.versions(id),
 object_id uuid not null,
 package_path text not null check(length(package_path) between 1 and 512),
 sha text not null check(sha ~ '^[a-f0-9]{64}$'),
 outcome text not null check(outcome in ('no_detection','detected','scan_error','structure_rejected')),
 image text not null check(image ~ '^clamav/clamav@sha256:[a-f0-9]{64}$'),
 recorded_at timestamptz not null default clock_timestamp()
);
create table arena_internal.security_review121(
 scan_id bigint primary key references arena_internal.security_scan121(id),
 reviewer uuid not null references auth.users(id),
 decision text not null check(decision in ('accept','reject')),
 reason text not null check(length(trim(reason)) between 1 and 240),
 reviewed_at timestamptz not null default clock_timestamp()
);
alter table arena_internal.security_scan121 enable row level security;
alter table arena_internal.security_review121 enable row level security;
revoke all on arena_internal.security_scan121,arena_internal.security_review121 from public,anon,authenticated,service_role,agn_scan_writer;
grant insert(version_id,object_id,package_path,sha,outcome,image) on arena_internal.security_scan121 to agn_scan_writer;
create policy scan_writer_insert121 on arena_internal.security_scan121 for insert to agn_scan_writer with check(true);
-- Latest receipt only, matching the pending version, AI hash and storage metadata.
-- Metadata identity is NOT a proof of immutable blob bytes.
create function arena_internal.security_review121(p_version uuid,p_accept boolean,p_reason text) returns void
language plpgsql security definer set search_path='' as $$
declare v public.versions; s arena_internal.security_scan121; owner_id uuid;
begin
 if auth.uid() is null or not arena_internal.is_admin() then raise exception 'Security administrator required';end if;
 if p_accept is null or length(trim(coalesce(p_reason,''))) not between 1 and 240 then raise exception 'Decision and reason required';end if;
 select * into v from public.versions where id=p_version for update;
 if not found or v.status<>'pending' or v.kind<>'zip' then raise exception 'Pending ZIP required';end if;
 select owner into owner_id from public.games where id=v.game_id;
 if owner_id is null or owner_id=auth.uid() then raise exception 'Independent reviewer required';end if;
 select * into s from arena_internal.security_scan121 where version_id=v.id order by id desc limit 1;
 if not found then raise exception 'Scan receipt required';end if;
 if p_accept and (s.outcome<>'no_detection' or s.recorded_at>clock_timestamp() or s.recorded_at<clock_timestamp()-interval '24 hours' or s.package_path is distinct from v.path or s.sha is distinct from v.ai_package_sha or v.ai_status<>'passed' or not exists(select 1 from storage.objects o where o.bucket_id='arena-private' and o.name=v.path and o.id=s.object_id)) then raise exception 'Fresh matching clean receipt required';end if;
 insert into arena_internal.security_review121(scan_id,reviewer,decision,reason) values(s.id,auth.uid(),case when p_accept then 'accept' else 'reject' end,trim(p_reason));
 insert into public.admin_audit(actor,action,target,detail) values(auth.uid(),'security_review121',v.id::text,case when p_accept then 'accept' else 'reject' end);
end$$;
revoke all on function arena_internal.security_review121(uuid,boolean,text) from public,anon,authenticated,service_role;
grant execute on function arena_internal.security_review121(uuid,boolean,text) to authenticated;
-- Scanner inserts and approval transitions serialize on the same version row.
create function arena_internal.security_scan_lock121() returns trigger language plpgsql security definer set search_path='' as $$
begin
 perform 1 from public.versions where id=new.version_id and status='pending' and kind='zip' for update;
 if not found then raise exception 'Pending ZIP required';end if;
 return new;
end$$;
revoke all on function arena_internal.security_scan_lock121() from public,anon,authenticated,service_role,agn_scan_writer;
create trigger security_scan_lock121 before insert on arena_internal.security_scan121 for each row execute function arena_internal.security_scan_lock121();
create function arena_internal.security_approval_gate121() returns trigger language plpgsql security definer set search_path='' as $$
declare s arena_internal.security_scan121; rv arena_internal.security_review121; owner_id uuid;
begin
 if tg_op='UPDATE' then
  if old.status in ('approved','superseded') and (old.game_id,old.kind,old.path,old.ai_package_sha) is distinct from (new.game_id,new.kind,new.path,new.ai_package_sha) then raise exception 'Approved package identity immutable';end if;
  if old.status='approved' and new.status='approved' then return new;end if;
 end if;
 if new.status<>'approved' then return new;end if;
 if tg_op='INSERT' then raise exception 'Direct approved insert prohibited';end if;
 if auth.uid() is null or not arena_internal.is_admin() then raise exception 'Security administrator required';end if;
 select owner into owner_id from public.games where id=new.game_id;
 if owner_id is null or owner_id=auth.uid() then raise exception 'Independent publisher required';end if;
 select * into s from arena_internal.security_scan121 where version_id=new.id order by id desc limit 1;
 if not found then raise exception 'Security approval required';end if;
 select * into rv from arena_internal.security_review121 where scan_id=s.id;
 if not found or rv.decision<>'accept' or rv.reviewer=owner_id or not exists(select 1 from public.profiles p where p.id=rv.reviewer and p.role='admin' and not p.suspended) or s.outcome<>'no_detection' or s.recorded_at>clock_timestamp() or s.recorded_at<clock_timestamp()-interval '24 hours' or new.kind<>'zip' or new.ai_status<>'passed' or s.sha is distinct from new.ai_package_sha or s.package_path is distinct from new.path or not exists(select 1 from storage.objects o where o.bucket_id='arena-private' and o.name=new.path and o.id=s.object_id) then raise exception 'Security approval required';end if;
 return new;
end$$;
revoke all on function arena_internal.security_approval_gate121() from public,anon,authenticated,service_role;
create trigger security_approval_gate121 before insert or update on public.versions for each row execute function arena_internal.security_approval_gate121();
commit;
