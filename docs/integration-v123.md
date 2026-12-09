# v1.2.3 integration candidate

Application baseline: 1.2.3. Infrastructure engine remains 1.1.8. Offline preview only; production_enabled remains false. No production schema migration, credentials, external listeners or recurring infrastructure spend introduced.

Release gate: exact previously active v1.2.2 commit 21023a15653132f5836a2267172ec1f2cbb35e1e -> current candidate -> v1.2.2 rollback -> candidate reactivation in a disposable CI runner. Verify actual HTTP release identity, immutable files, isolation and previous-release identity after every transition. CI is not host activation evidence.

Operator gate: verify current service and approved image, preserve existing releases and private backup evidence, prepare candidate without replacing active service, then activate only after CI succeeds. Only the dedicated offline preview may be recreated; legacy service must remain unchanged. Verify backup summary privately; inspect and test systemd sandbox before enabling timer. Local backup only; offsite recovery and production database restoration remain unverified. Do not publish backup references, manifests, operational snapshots or credentials. Browser access remains outside scope.
