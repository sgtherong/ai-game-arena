# v1.1.9 Policy Center — implementation and approval gates / 구현 및 승인 기준

## Implemented / 구현
Eight bilingual review drafts: terms, privacy, submission, AI content/copyright, review/evaluation, enforcement/appeals, revenue/settlement and security. The catalog is Git-versioned in policies/catalog.js; each document has stable ID, draft revision, revision date, no effective date, legal review notes and prior preview links where available. The standalone page is reachable from the portal header, supports search/filter, language switch and deep links. No additional provider requests or credentials. The original three notices remain unchanged. The offline deployment allowlist includes all new assets.

정책 8종, 한·영 전환, 검색/분류, 문서별 버전·개정일·시행일(미정), 기존 안내 연결, 검토 체크리스트를 제공한다. Git 기록으로 초안 변경을 추적한다. 기존 정책 및 운영 데이터는 변경하지 않는다.

## Workflow sandbox / 모의 정책 관리
The memory-only sandbox simulates draft → review → approved → published → test acknowledgment; rejection returns to draft; duplicate acknowledgment is blocked. All states and records are simulation-only, without account identity, database, storage or external requests. Reload clears history. Actual document remains a non-effective draft regardless of simulated state. There is no actual policy publication, legal agreement, consent or authorization change.

모의 검토·반려·승인·게시·확인 기록은 새로고침하면 초기화된다. 법적 동의 및 실제 관리자 권한 기능이 아니다.

## Production gate / 정식 운영 전 필수 단계
Separate Supabase staging must be provisioned and approved before persistent workflow implementation/verification. Do not apply a schema to the existing production project merely to test this page.
- Policy catalog: stable policy ID, immutable version/content in both languages, content digest, created/reviewed/approved/effective timestamps, supersedes and publication state. Public read only for approved effective versions; immutable prior published content remains auditable.
- Review: server-side role checks, non-suspended authorized accounts, separate author/reviewer, approval and publication audit events, transactional version/effective-date transition; reject stale approvals and concurrent publish attempts. Actual legal approval must be recorded outside the demo.
- Agreement: authenticated user's own version-bound acknowledgment or explicit agreement, server-generated UTC timestamp, displayed language and document digest; unique user/policy/version record; no client-selected user ID. Separate mandatory terms, optional processing and separate specific consent. Privacy notice read receipt is not blanket consent. Withdrawal is a distinct event where applicable; define retention/deletion by law. No retroactive fictional records.
- RLS/privileges: anon only effective public policies, users only own records, authorized reviewers only relevant draft/admin actions, no public write, no user-editable metadata role checks; use transaction-safe RPCs as needed; test anon/user A/user B/admin/suspended, replay, version races, rollback, and cross-tenant isolation on synthetic data.
- UI: actual account consent / admin publishing interfaces remain blocked until backend and policy approval; do not connect this sandbox to production.
- Confirm legal operator identity, contact, age/jurisdictions, retention, processor/transfer disclosures, copyright claims, consumer rights and commercial contracts. Korean Privacy Act Articles 30 and 28-8: https://www.law.go.kr/lsLinkCommonInfo.do?lsJoLnkSeq=1006185717 and https://www.law.go.kr/LSW/lsLinkCommonInfo.do?chrClsCd=010202&lsJoLnkSeq=1029334869 (review references, not certification).

## Deployment / 배포
Use the updated release manager, because the v1.1.8 manager does not include new policy assets. Candidate stays localhost-only offline-preview; infrastructure version remains 1.1.8, application baseline becomes 1.1.9. Existing production main, GitHub Pages and DB remain untouched until explicit release approval. Follow v1.1.8 operations and verify previous release and rollback. Do not run any test-only failure commit on production.
