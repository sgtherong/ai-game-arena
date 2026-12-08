# v1.2.1 staging RLS lab — host validation / 사내 서버 검증 기록

2026-12-08: operator-provided terminal log and CI #47980803297 confirm selected RLS/RPC matrix 36/36. On target host exact reviewed commit `c09a3cf1d3418769b1c4717883aadb5c98bda00f` and CI image digest verified; network none, no published ports or host binds, 512 MiB / 0.75 CPU / 128 PID limits. Test transaction rolled back and disposable container removed. Both web containers' IDs/start timestamps remained unchanged at checkpoints and both returned HTTP 200. Active v1.2.1 SHA a59e110746739d4e05de9c67476d16081feb73c6 preserved. Available RAM ~3.3 GiB, disk ~21 GB after lab. No production data or connection used. Not full Supabase Staging.

한·영 검증 기록: 실제 사내 서버에서 36개 항목 통과. 가상 계정으로 SQL 권한 검증 후 임시 DB 삭제, 기존 두 컨테이너 유지 및 HTTP 200. 실제 Supabase JWT/PostgREST/Storage API/전체 RPC 검증은 미완료.

## Next replay
24 historical migration statements retrieved from migration metadata, not a row dump. They are stored in a lab-only directory, outside Supabase migration discovery. Basic secret/identifier pattern review performed; no production rows or credentials copied. MD5 matches historical text for accidental integrity checking, not a signature. Replay uses local auth/storage compatibility shims and synthetic users; not a complete Supabase platform. Historical default seed data only. Do not execute this directory against any hosted database. Full platform staging and legal/operational gates remain pending.
