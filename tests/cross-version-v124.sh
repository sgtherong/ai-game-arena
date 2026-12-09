#!/usr/bin/env bash
# CI-only: dedicated disposable Docker runner; never run against the platform host.
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
REPO="$PWD"
OLD=6ec5f10d0abccd2f7467f542facf48c7e5870dfc
NEW="$(git rev-parse HEAD)"
test "$OLD" != "$NEW"
git fetch --no-tags --depth=1 origin "$OLD"
test "$(git rev-parse "$OLD^{commit}")" = "$OLD"
test -z "$(docker --context default ps -aq --filter label=com.docker.compose.project=agn-infra-preview)"
umask 077
TMP="$(mktemp -d "$REPO/.cross-v124-XXXXXX")"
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
assert_release "$OLD" 1.2.3
new prepare --commit "$NEW" --image "$IMAGE"
assert_release "$OLD" 1.2.3
new deploy --commit "$NEW" --image "$IMAGE"
new verify
assert_release "$NEW" 1.2.4 "$OLD"
new rollback
new verify
old verify
assert_release "$OLD" 1.2.3 "$NEW"
new rollback
new verify
assert_release "$NEW" 1.2.4 "$OLD"
echo "PASS: exact v1.2.3 to v1.2.4 upgrade, rollback and reactivation"
# Exercise the exact installed v1.2.3 backup implementation on real prepared releases.
mkdir "$TMP/scheduler" "$TMP/backups" "$TMP/backup-control" "$TMP/resource-history"
for file in backup_schedule.py backup_recovery.py backup_summary.py deploy.py snapshot.py resource_history.py
do
  git show "$OLD:infrastructure/$file" > "$TMP/scheduler/$file"
done
python3 -I -B - "$TMP" "$NEW" "$OLD" <<'PY'
import contextlib,json,pathlib,sys
root=pathlib.Path(sys.argv[1])
sys.path.insert(0,str(root/"scheduler"))
import backup_schedule as schedule
import backup_recovery as b
import backup_summary as summary
import resource_history as h
with contextlib.closing(h.connect(root/"resource-history",True)) as db:
    db.execute("insert into samples values(?,?,?,?,?,?,?,?)",(1796774400,1796774400,.1,85,69,0,1,1))
state=root/"infra-preview/state.json"
before=state.read_bytes()
x=schedule.run(root)
assert x["outcome"]=="verified"
ref=x["state"]["last_success"]
p=root/"backups"/ref["id"]
m=json.loads((p/"backup-manifest.json").read_text())
assert m["releases"]["current"]["commit"]==sys.argv[2]
assert m["releases"]["previous"]["commit"]==sys.argv[3]
assert m["production_db_included"] is False
assert m["resource_samples"]==1
assert b.verify_set(p,ref["sha256"])["verified"]
r=summary.summary(root)
assert r["storage_state"]=="observed" and len(r["sets"])==1
assert r["sets"][0]["integrity"]=="local_manifest_match"
assert r["schedule"]["status"]=="verified" and r["schedule_enabled_verified"] is False
assert state.read_bytes()==before
assert not any(p.name.startswith((".pending-",".drill-")) for p in (root/"backups").iterdir())
print("PASS: exact v1.2.3 scheduler creates and drills v1.2.4/v1.2.3 backup without activation")
PY
new verify
assert_release "$NEW" 1.2.4 "$OLD"

