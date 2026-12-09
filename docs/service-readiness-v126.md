# v1.2.6 Service Readiness — Phase 1: administrator access candidate
Base: v1.2.5 integration b0586d73b8052da2fe9ff296410770474bde0818. All seven CI jobs passed. Host logs: Operations Center HTTP 200, private sources blocked, actual new backup verified and isolated drill passed, 4/5 active backups (4,080,236 bytes), both timers active, installed collector recognizes v1.2.5, 5/5 assistant topics passed, both existing services HTTP 200. No archive moved or deleted.

## Boundaries and decisions
Existing application account flow and role UI are distinct from the loopback-only static infrastructure management pages. HTTP 200 on loopback is not proof of authentication. The offline preview remains unchanged, and no real database, auth settings, SSH, firewall, DNS, tunnel, public listener, user account or password is modified by this phase. Browser access is still not verified from the operator's PC.

Candidate: a separate static origin protects every page and asset with server-side nginx HTTP Basic auth (except constant healthz and rejected dot paths), denies non-read methods on protected content, mounts an operator-provisioned password hash separately from web assets, and retains offline CSP/no-store. CI uses a random throwaway credential and SHA-512 crypt hash, never a real user credential; the isolated Docker listener is dynamically assigned on loopback only, nonroot/read-only, with resource limits and cleanup. Test-only hash file readable inside container, private host directory. Basic auth does not establish application RBAC, MFA, session revocation, individual audit or safe internet ingress; it must never be used over public plaintext HTTP. A real installation requires separately reviewed encrypted access (e.g. approved SSH path or TLS), credential lifecycle and access review. Do not use this CI fixture as a production password setup. No new paid service or host package.

## Host observation
security/admin_access_preflight.py uses fixed local GET requests and reports an observed challenge, open response or unknown. A challenge is not verified authentication; all production flags remain false. Host preflight must preserve existing container IDs, deployment state, both timers and v1.2.5 release. No installation or activation in Phase 1.

## Release gates
1. CI candidate positive and negative authorization tests; no real credential; host observation.
2. Approved secure administrator browser transport, individual identity and credential lifecycle; test actual unauthorized and authorized endpoints before activation.
3. Automated private report access/freshness, bounded data and no public publication.
4. Isolated staging role/RLS, RPC, storage and abuse tests; no production writes or real personal data.
5. Independent backup destination and restore drill; same-host archive is not disaster recovery. Existing 4/5 active backup sets: before a new activation require two free slots; actual archival requires explicit operator approval, chosen candidate, digest, verified vault and no deletion. Daily backup may reach 5/5 on Dec 10 03:30 KST if successful.
6. Production go/no-go: TLS, legal/contact, rollback, cost, isolation, monitoring and accountable human approval. Never claim service ready solely from local tests.

No change to active release metadata (1.2.5), old branch, systemd units, source allowlist or deployment script. Phase 1 is an isolated candidate only.
