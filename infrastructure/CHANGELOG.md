# v1.1.8 — Infrastructure & Deployment (candidate)
- Dedicated localhost-only offline preview; application baseline v1.1.7 unchanged.
- Immutable commit/digest release inventory; explicit static allowlist; SHA-256 files and HTTP verification.
- Non-root constrained nginx, read-only filesystem, capability removal, bounded logs, restart and health checks.
- Serialized activation, release metadata, UTC history and rollback to previous local release.
- CI exercises clean deployment, tampering, second release and rollback. No production database or host credentials.
- Staging/production activation deliberately disabled until isolation, security and approval gates pass.
