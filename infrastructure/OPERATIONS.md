# AI GAMENOVENT v1.1.8 — 운영 명세 / Operations manual

## Architecture / 구성
Dedicated offline infrastructure candidate, not connected staging. Existing preview and public Pages remain independent. Local HTTP on 127.0.0.1:18082 only; no reverse proxy, tunnel or firewall change. 0.5 CPU, 128 MiB RAM, 64 PIDs, 16 MiB tmpfs, logs 10 MiB x 3, UID/GID 101, read-only mount and filesystem. Host prerequisites: Linux, Python 3, Git, Docker Compose v2, approved digest-pinned nginx image with wget; operator must already have Docker rights. Docker rights are effectively root-level; do not grant casually.
별도 오프라인 검증 환경이며 운영 DB 미연결. 기존 서비스와 포트 분리. 외부 코드·ZIP·서버 실행 금지. 서버 세부 IP/계정/내부 경로 및 비밀키는 공개 저장소에 기록하지 않는다.

## Install / 설치
1. Fetch and review exact candidate commit on a clean checkout (do not reset existing checkout).
2. Verify existing service health independently; record existing image digest and check disk/free RAM; ensure 18082 unused. Check Docker context default points to local host. Review compose and script.
3. Set ROOT to a dedicated absolute directory ending in infra-preview; use only one such directory per host because project/port are fixed. Set REPO to checkout, SHA to reviewed full commit, IMAGE to an already installed nginx RepoDigest (nginx@sha256:...).
4. Run python3 infrastructure/deploy.py --root "$ROOT" --repo "$REPO" prepare --commit "$SHA" --image "$IMAGE". This builds tracked allowlisted files without running Docker. Original config.js is intentionally replaced; all other web inputs are copied from git blobs. Release metadata and health files are generated.
5. Run same command with deploy instead of prepare. This validates manifest and image, starts candidate and checks health and all HTTP hashes plus denied internal paths. Verify with python3 infrastructure/deploy.py --root "$ROOT" verify.
6. status displays current/previous and Compose status; rollback switches to previous verified release; stop removes candidate container/network only, preserves release/state. Initial deployment has no prior managed rollback target. Existing legacy preview is not a managed release.
7. After a subsequent approved release, exercise rollback and verify. If failure restoration also fails, preserve files and history, inspect candidate logs, stop candidate if needed; do not touch legacy preview. Brief downtime during container replacement is expected.
8. Reboot test only in agreed maintenance window with console/SSH recovery. Check both existing and candidate endpoints after reboot.

## Environment gates / 환경 분리
- Offline preview (implemented): no API credentials; CSP denies connections; only built-in first-party games; no real DB transactions. Browser features dependent on auth and third-party scripts may not work. Do not treat as full functional staging.
- Staging (design only): separate Supabase project or isolated local instance with synthetic accounts/data; separate auth redirects, keys, storage and worker queues; separate host/project/port and origin. Never clone real personal data or reuse production service keys. Verify RLS via anon/user/admin test matrix. Approve network and cost before provisioning.
- Production (design only): separate approved DNS/TLS and ingress; separate configuration, DB credentials, quotas, storage, worker isolation and disaster recovery. CI and staging approval, verified backups and restore, rollback drill, security approval, monitoring and capacity checks required. Current GitHub Pages remains unchanged. Never deploy production via this tool.
- Staging/production configuration deliberately absent; no automatic fallback to live config. DB schema rollback is separate from web rollback.

## Operations / 운영
Daily: verify, docker stats --no-stream, df -h, free -h, docker system df, check candidate logs with docker compose -p agn-infra-preview -f <release>/compose.yaml (supply pinned AGN_IMAGE) or docker logs on verified candidate ID. Investigate sustained >80% disk or memory, restart loops, unhealthy containers; don't globally prune Docker. Retain current/previous and review older releases before manual deletion. History JSONL grows over time: archive periodically, keep restricted; no automated deletion. SHA-256 detects corruption, not malicious replacement of manifest and files together; trust reviewed Git commit and approved image digest. Host operator integrity, image vulnerability scanning and signed provenance are separate gates.
장애 대응: status → verify → 로그 확인 → rollback → verify. 기존 서비스 이상 시 별도 기존 운영 절차 사용. 배포 이력(state.json, history.jsonl), manifest.json 및 원본 Git SHA를 보존. 운영 DB 백업/복구 및 RLS 권한 심사는 별도 버전에서 진행.

## Release checklist / 배포 체크리스트
- [ ] Exact Git commit reviewed; CI success on same SHA; image digest approved/scanned.
- [ ] Existing endpoint healthy; free disk >2 GiB; resources sufficient; port free or owned by candidate.
- [ ] No live keys, no database changes, no public listener/tunnel; SSH preserved.
- [ ] Prepare checksums, Compose config, non-root/read-only/capability/limits and health verified.
- [ ] HTTP byte hashes, blocked internal paths, existing endpoint after deployment verified.
- [ ] Rollback and reboot checks completed; record UTC history and operator approval.
- [ ] Before production: distinct DB, authentication, RLS tests, malware/abuse controls, backups, TLS and security approval.
