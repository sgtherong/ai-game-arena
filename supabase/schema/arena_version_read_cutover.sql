-- Apply only after existing clients have switched to the narrow read APIs.
begin;

grant execute on function arena_internal.published_version_asset(text) to anon, authenticated;
alter policy arena_download on storage.objects to anon, authenticated using (
  bucket_id = 'arena-private' and (
    (storage.foldername(name))[1] = auth.uid()::text
    or arena_internal.is_admin()
    or arena_internal.published_version_asset(name)
  )
);

revoke select on public.versions from public, anon, authenticated;

do $$
declare column_names text;
begin
  select string_agg(quote_ident(attname), ', ' order by attnum) into column_names
  from pg_attribute where attrelid = 'public.versions'::regclass and attnum > 0 and not attisdropped;
  execute format('revoke select (%s) on public.versions from public, anon, authenticated', column_names);

  if exists (
    select 1 from (values ('anon'), ('authenticated')) browser(role_name)
    where has_table_privilege(browser.role_name, 'public.versions', 'SELECT')
       or has_any_column_privilege(browser.role_name, 'public.versions', 'SELECT')
  ) then
    raise exception 'Effective browser SELECT grant remains on public.versions';
  end if;
end
$$;

notify pgrst, 'reload schema';
commit;
