# v1.1.8 — Infrastructure preview acceptance record / 인프라 검증 기록

Date: 2026-12-07 UTC. Evidence: GitHub Actions run and operator-provided terminal output. This public record intentionally omits internal addresses, accounts, paths, boot IDs and machine identifiers.

## English
**Status: offline infrastructure candidate validated on the target host; production approval pending.** The deployed commit remains `2fdf39aba72f4a92d2fe5a8bd44e727507467357` (application baseline v1.1.7). The existing public service and production database were not changed by this release. This record is documentation only, not a new deployed package.

- CI: [Infrastructure deployment QA #47736909751](https://github.com/sgtherong/ai-game-arena/actions/runs/47736909751), success on the deployed commit.
- Host deployment: pinned nginx digest `sha256:a8b39bd9cf0f83869a2162827a0caf6137ddf759d50a171451b335cecc87d236`; HTTP, health, allowlisted file SHA-256, denied internal paths and offline configuration verified.
- Runtime security: 15/15 checks passed; non-root UID/GID 101, zero effective capabilities, no-new-privileges, read-only filesystem/bind mounts, localhost-only published port, CPU 0.5, memory 128 MiB, 64 PID limit, 10 MB x 3 log rotation, unless-stopped.
- Manual rollback: release A → B (`28f21d7ca555d2f8666ecaf11173174a12d68443`) → A. Activation 9.72 s; rollback 9.23 s. Legacy container ID unchanged; HTTP 200 at checkpoints.
- Automatic rollback: intentionally invalid test release C (`72e923f9248282c725ed4881db28d1ae8f1fe598`) failed as expected. Attempt-to-failure 77.82 s, failure-to-verified-restore 9.80 s, total 87.63 s. State file checksum unchanged; auto_rollback_verified recorded; legacy container ID and start time unchanged. C is never a valid deployment target.
- Reboot: changed boot ID, successful remote reconnect, Docker/containerd active, both containers running and healthy with unless-stopped; HTTP 200 both; active commit A and post-reboot SHA-256 verification passed. No failed systemd units reported. Operator output at 09:33 UTC shows about one hour of uptime. No independent observation of the reboot or intervening manual actions.
- Final observed resources: ~3.3 GiB available RAM, ~21 GB free disk, 8.895 MiB candidate and 10.29 MiB legacy container memory, both 0.00% CPU at sample time. Not a load test.

## 한국어
**판정: 대상 서버의 오프라인 인프라 검증 통과. 정식 운영 승인은 별도.** 기존 공개 서비스 및 운영 DB에는 이번 릴리스 변경을 적용하지 않았다. 실제 배포 커밋은 위 A이며, 이 기록은 문서 변경일 뿐 서버 재배포가 아니다.
- GitHub Actions 성공, 이미지 Digest 고정, 배포 파일 및 HTTP SHA-256, 내부 파일 접근 차단 검증 통과.
- 실제 보안 설정 15/15 통과. Non-root, 권한 제거, 읽기 전용, 로컬 포트, CPU/RAM/PID 및 로그 제한 확인.
- 수동 롤백 A→B→A 통과. 신규 배포 9.72초, 복구 9.23초.
- 자동 롤백 C→A 통과. 실패 감지 77.82초, 복구 9.80초, 총 87.63초. 상태 파일 변경 없음, 자동 복구 이력 확인. C는 실패 테스트 전용이다.
- 서버 재부팅 후 Boot ID 변경, SSH 재접속, Docker/containerd 활성화, 두 컨테이너 Healthy, HTTP 200, 기존 활성 커밋 및 SHA-256 유지, 실패 systemd 유닛 0개 확인. 사용자가 제공한 결과 기준이며 자동 시작 중간 과정을 독립적으로 관찰하지는 않았다.
- 최종 관측 가용 RAM 약 3.3 GiB, 디스크 약 21 GB. 신규 컨테이너 메모리 8.895 MiB, 기존 10.29 MiB. 부하 테스트 결과는 아니다.

## Release disposition / 후속 승인
- Keep active release A; B is a valid test-only previous release; C is an invalid test-only release. Retain evidence; do not promote either test branch to main.
- Main / public Pages remains on v1.1.7 until an explicit promotion decision. No staging/production provisioning or schema migration in this release.
- Pending: separate staging project and synthetic data, browser + DB functional tests, granular RLS checks, password protection, SSH key and recovery access, firewall/ingress approval, network egress isolation, root-owned trusted deployment assets and manifest/provenance, malware/abuse defense, actual backups and restore, load testing and monitoring. Improve nginx preflight and failure detection latency; current rollback is deployment-time only, not continuous health-triggered recovery. Public repo must never contain host secrets.
- 다음: v1.1.9 Policy Center (KO/EN). 정책 문구의 법률 검토 및 승인 필요. 후속 보안 및 운영 준비 작업은 별도 추적한다.
