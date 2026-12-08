# v1.2.0 Help Center — offline preview validation / 검증 기록

Date: 2026-12-08 UTC. Evidence: GitHub Actions logs and operator-provided terminal output. Internal host identifiers and secrets are intentionally excluded.

## Results / 결과
- Deployed application commit: `0192548cb43b1211bad31cfd78891394e71e9fb6`; infrastructure version 1.1.8; application baseline 1.2.0; offline preview only.
- [Help Center QA #47955029334](https://github.com/sgtherong/ai-game-arena/actions/runs/47955029334) completed successfully on the deployed SHA. Browser logs confirm 11 bilingual guides, 33 sections, 17 FAQs, topic and content filters, search, deep links, FAQ navigation, policy linkage, mobile and no external requests. Policy Center and existing desktop/mobile/admin mock-backed smoke tests passed. Isolated Docker deployment, resource limits, tamper rejection and automatic/manual rollback passed.
- Target-host source download: exact SHA matched; both existing HTTP endpoints returned 200; metadata confirmed production disabled, policy draft-only and help preview.
- Target-host deployment: attempt 00:43:30.529362 UTC; activation 00:43:40.512425 UTC (9.98 seconds). Release manager verification passed: HTTP, health, isolation-path checks, SHA-256. All four Help Center and all four Policy Center resources returned HTTP 200. Both portal menu markers present. Five internal file paths returned 404. Offline API configuration verified. Legacy container ID and start time unchanged at checkpoints; both endpoints HTTP 200.
- Candidate memory 2.18 MiB / 128 MiB, CPU 0.00%, legacy memory 10.29 MiB at sample time; not a capacity test.
- Previous release: `0052052164bf7353565f5f53bcea859f8542bf9f`. Host rollback drill not repeated for this version; CI rollback passed and previous v1.1.8 host drill is recorded separately.
- The operator provided STEP 3 output, not a separate STEP 2 terminal transcript. Release preparation was performed or reused by the deploy command and verified; catalog structure was verified in CI, not separately observed in STEP 2. Target-host interactive browser rendering has not been independently observed. No live DB tests or changes.

## 한국어
오프라인 Help Center 배포 검증 통과. CI에서 한·영 가이드 11종, 단계별 안내 33개, FAQ 17개, 검색·분류·링크·모바일·기존 플랫폼 회귀 검증 및 Docker 배포/롤백을 통과했다. 실제 서버에서는 배포 9.98초, Health 및 SHA-256 검증, Help/Policy 파일 각 4개 HTTP 200, 두 메뉴 존재, 내부 파일 5개 404, 기존 컨테이너 ID 및 시작 시간 유지, 오프라인 설정을 확인했다. 신규 컨테이너 메모리는 측정 시점 2.18 MiB. 별도 STEP 2 출력은 제공되지 않았으며 해당 단계의 독립 실행은 확인하지 않았다. 실제 서버 브라우저 확인 및 이번 버전 서버 롤백 재시험은 미실시.

## Pending / 남은 사항
Public-safe help is not a role-protected CMS, live support ticket system or working MCP integration. Full authenticated staging, persistent policy consent/admin publication, legal review, detailed operational manuals, actual support channels and production approval remain pending. Public repository contents must not be considered private. Main/public Pages remain unchanged.
Next: v1.2.1 Security Hardening; prioritize privileged deployment trust boundary, approved SSH access, environment separation, RLS tests, runtime isolation and malware/abuse controls. No firewall, SSH, public ingress or production DB changes without safe prerequisites and authorization.
