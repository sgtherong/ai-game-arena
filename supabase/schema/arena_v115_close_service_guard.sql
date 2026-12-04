create function arena_internal.service_close_guard115() returns trigger language plpgsql security definer set search_path='' as $$
begin
 if new.status='closed' and old.status is distinct from 'closed' and exists(select 1 from arena_internal.service_tasks115 where deal_id=new.id and status<>'done') then raise exception 'Complete all service tasks before closing agreement';end if;
 return new;
end$$;
create trigger service_close_guard115 before update of status on arena_internal.growth_deals114 for each row execute function arena_internal.service_close_guard115();
revoke all on function arena_internal.service_close_guard115() from public,anon,authenticated;
