#!/usr/bin/env bash
# CI-only: dedicated disposable Docker runner; never run against the platform host.
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
REPO="$PWD"
OLD=21023a15653132f5836a2267172ec1f2cbb35e1e
NEW="$(git rev-parse HEAD)"
test "$OLD" != "$NEW"
git fetch --no-tags --depth=1 origin "$OLD"
test "$(git rev-parse "$OLD^{commit}")" = "$OLD"
test -z "$(docker --context default ps -aq --filter label=com.docker.compose.project=agn-infra-preview)"
TMP="$(mktemp -d)"
ROOT="$TMP/infra-preview"
mkdir "$ROOT"
git show "$OLD:infrastructure/deploy.py" > "$TMP/old-deploy.py"
IMAGE="$(docker --context default image inspect nginx:1.28-alpine --format '{{index .RepoDigests 0}}')"
old() { python3 "$TMP/old-deploy.py" --root "$ROOT" --repo "$REPO" "$@"; }
new() { python3 "$REPO/infrastructure/deploy.py" --root "$ROOT" --repo "$REPO" "$@"; }
cleanup() {
  if test -f "$ROOT/state.json"; then new stop || return; fi
  rm -rf -- "$TMP"
}
trap cleanup EXIT
assert_release() {
  python3 - "$ROOT" "$1" "$2" "${3:-}" <<'PY'
import json, pathlib, sys, urllib.request
root, sha, version, previous = sys.argv[1:]
root = pathlib.Path(root)
state = json.loads((root / "state.json").read_text())
current = pathlib.Path(state["current"])
meta = json.loads((current / "deployment.json").read_text())
assert meta["commit"] == sha and meta["application_baseline"] == version
assert meta["production_enabled"] is False and meta["mode"] == "offline-preview"
assert (current / "web/config.js").read_text() == "window.ARENA_CONFIG = {}; // Infrastructure preview: no Supabase connection.\n"
if previous:
    assert json.loads((pathlib.Path(state["previous"]) / "deployment.json").read_text())["commit"] == previous
with urllib.request.build_opener(urllib.request.ProxyHandler({})).open("http://127.0.0.1:18082/release.json", timeout=5) as response:
    public = json.load(response)
assert public["commit"] == sha and public["application_baseline"] == version
assert public["mode"] == "offline-preview"
PY
}
old deploy --commit "$OLD" --image "$IMAGE"
old verify
assert_release "$OLD" 1.2.2
new prepare --commit "$NEW" --image "$IMAGE"
assert_release "$OLD" 1.2.2
new deploy --commit "$NEW" --image "$IMAGE"
new verify
assert_release "$NEW" 1.2.3 "$OLD"
new rollback
new verify
old verify
assert_release "$OLD" 1.2.2 "$NEW"
new rollback
new verify
assert_release "$NEW" 1.2.3 "$OLD"
echo "PASS: exact v1.2.2 to v1.2.3 upgrade, rollback and reactivation"
