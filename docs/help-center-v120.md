# v1.2.0 Help & Documentation Center / 도움말 센터

## Public-safe catalog / 공개 가능한 안내
11 bilingual guides, 33 sections and 17 FAQs cover account/game/ranking, submissions, evaluation, growth, administration, settlement, architecture, deployment, recovery, security and planned MCP. UI supports search over both languages, role/topic filtering, guide/FAQ filtering, direct document links and policy cross-links. The catalog is Git-versioned and each guide has a revision and date. All text renders with textContent. No new dependencies, live APIs, account access, analytics or data collection. No real support submission or AI Q&A is implemented.
한·영 가이드 11종, 33개 단계, FAQ 17종. 검색·역할별 분류·가이드/FAQ 필터·개별 링크·관련 정책 연동. 질문 답변은 작성된 FAQ이며 AI 상담이나 실제 문의 접수는 제공하지 않는다.

## Operator-only information boundary / 운영 정보 보호
The public repository and static Pages are not confidential storage. Generic operator runbook is in infrastructure/OPERATIONS.md, not in the offline web allowlist. This exclusion is not access control for GitHub or Pages. Never commit actual internal endpoints, credentials, host identity or private topology. Store sensitive operating procedures in an approved private system, not here. Admin guide visibility does not grant admin privileges.
공개 저장소와 Pages는 비공개 보관소가 아니다. 일반 운영 매뉴얼은 오프라인 웹 배포 목록에서 제외하되, 실제 내부 정보와 비밀자료는 별도 승인된 비공개 보관소에 관리한다.

## Generic installation and recovery checklist / 일반 설치·복구 절차
1. Obtain approval, reviewed commit, successful CI on exact SHA, pinned approved image and current health baseline. Ensure resources and rollback target. Use clean separate checkout. Do not expose ports.
2. Use infrastructure/deploy.py with a dedicated offline root and reviewed commit/digest: prepare then verify metadata/manifest; deploy then verify/status. See infrastructure/OPERATIONS.md for generic command interface. No live DB changes.
3. Compare active commit, all web hashes, HTTP, existing service and access-denied paths. Record UTC time, CI reference and operator result.
4. If deployment fails, verify automatic rollback event and restored release; if needed use rollback with approved previous target. Do not repeatedly restart or delete files blindly. Database recovery is separate.
5. On incident, record impact, timestamp, version and redacted logs; escalate to approved operator, preserve evidence, verify recovery. Reboot only with approval and confirmed access/recovery route.
6. Update catalog and version in Git, review bilingual consistency, run tests before publication.
실제 서버 명령어는 승인된 운영 환경에서만 실행하고 운영 DB 변경·외부 공개·재부팅은 별도 승인한다. 복구 이후 Health Check, 활성 SHA, 파일 무결성 및 기존 서비스 상태를 확인한다.

## Limitations / 제한
This is an offline help catalog, not a role-protected CMS, support ticket platform, completed security manual or live MCP integration. Staging database, actual authenticated role workflows, incident contacts, retention, backup/restore and MCP endpoint are pending. Existing policy drafts remain non-effective. Help must not represent preview scores or settlement records as monetary entitlements.
