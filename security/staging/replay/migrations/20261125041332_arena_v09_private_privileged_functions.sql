create schema arena_internal;
revoke all on schema arena_internal from public,anon,authenticated;
grant usage on schema arena_internal to anon,authenticated;
do $block$
declare f record; arglist text; sig text; calltext text; privsig text; roles text;
begin
for f in select oid,proname,pronargs,proretset,provolatile,pg_get_function_identity_arguments(oid) ident,pg_get_function_arguments(oid) args,pg_get_function_result(oid) result,has_function_privilege('anon',oid,'EXECUTE') a,has_function_privilege('authenticated',oid,'EXECUTE') u from pg_proc where pronamespace='public'::regnamespace and prosecdef and proname in ('ad_save','admin_member_update','admin_members','admin_overview','admin_pause_game','apply_publishing','arena_can_upload','arena_game_visible','arena_write_guard','assign_test','become_developer','challenge_board','challenge_create','challenge_finalize','challenge_join','end_play','favorite_set','follow_set','gps_v06','is_admin','leaderboard','log_version_review','mission_claim','new_profile','portal_record','rate_game','review_publishing','review_version','start_play','submit_version','support_save','traffic_summary','version_metrics') order by proname
loop
sig:=format('public.%I(%s)',f.proname,f.ident);
privsig:=format('arena_internal.%I(%s)',f.proname,f.ident);
execute 'alter function '||sig||' set schema arena_internal';
execute 'revoke execute on function '||privsig||' from public,anon,authenticated';
if f.a then execute 'grant execute on function '||privsig||' to anon'; end if;
if f.u then execute 'grant execute on function '||privsig||' to authenticated'; end if;
if f.result='trigger' then continue; end if;
select coalesce(string_agg('$'||i::text,',' order by i),'') into arglist from generate_series(1,f.pronargs) i;
calltext:=case when f.proretset then 'select * from ' else 'select ' end||format('arena_internal.%I(%s)',f.proname,arglist);
execute format('create function public.%I(%s) returns %s language sql %s security invoker set search_path = %L as %L',f.proname,f.args,f.result,case f.provolatile when 's' then 'stable' when 'i' then 'immutable' else 'volatile' end,'',calltext);
execute 'revoke execute on function '||sig||' from public,anon,authenticated';
if f.a then execute 'grant execute on function '||sig||' to anon'; end if;
if f.u then execute 'grant execute on function '||sig||' to authenticated'; end if;
end loop;
end $block$;
notify pgrst,'reload schema';