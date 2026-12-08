-- DISPOSABLE POSTGRES ONLY. NOT a Supabase service or production migration.
\set ON_ERROR_STOP on
begin;
create role anon nologin;
create role authenticated nologin;
create role service_role nologin bypassrls;
create schema auth;
create schema storage;
grant usage on schema public,auth,storage to anon,authenticated,service_role;
create table auth.users(id uuid primary key,email text,created_at timestamptz default now(),email_confirmed_at timestamptz);
create function auth.uid() returns uuid language sql stable set search_path='' as
$$select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid$$;
create table storage.buckets(id text primary key,name text not null,public boolean default false,file_size_limit bigint,allowed_mime_types text[]);
create table storage.objects(id uuid primary key default gen_random_uuid(),bucket_id text references storage.buckets(id),name text not null,owner uuid,metadata jsonb,unique(bucket_id,name));
alter table storage.objects enable row level security;
grant select on storage.objects to anon,authenticated;
grant insert,update,delete on storage.objects to authenticated;
create function storage.foldername(name text) returns text[] language sql immutable set search_path='' as
$$select (string_to_array(name,'/'))[1:greatest(cardinality(string_to_array(name,'/'))-1,0)]$$;
commit;
