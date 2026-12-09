-- Synthetic accounts only. Never execute against hosted database.
\set ON_ERROR_STOP on
begin;
insert into auth.users(id,email) values
('00000000-0000-4000-8000-000000000001','backup-player@example.invalid'),
('00000000-0000-4000-8000-000000000002','backup-creator@example.invalid');
update public.profiles set role='developer' where id='00000000-0000-4000-8000-000000000002';
insert into public.games(id,owner,paused) values
('00000000-0000-4000-8000-000000000101','00000000-0000-4000-8000-000000000002',false);
insert into public.game_favorites(user_id,game_id) values('00000000-0000-4000-8000-000000000001','neon');
insert into storage.objects(bucket_id,name) values('arena-private','00000000-0000-4000-8000-000000000002/synthetic.zip');
commit;
