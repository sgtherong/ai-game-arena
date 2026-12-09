#!/usr/bin/env bash
# CI-only: dedicated disposable Docker runner; never run against the platform host.
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
REPO="$PWD"
OLD=b0586d73b8052da2fe9ff296410770474bde0818
READER=00fff4f6b1d5cd8bee5ba5ccdf34eb2c0d4f1ac3
SCHED=6ec5f10d0abccd2f7467f542facf48c7e5870dfc
COLLECTOR=d381e8577188e74ef86167c1226af1db3c5265ff
NEW="$(git rev-parse HEAD)"
test "$OLD" != "$NEW"
git fetch --no-tags --depth=1 origin "$OLD" "$SCHED" "$COLLECTOR" "$READER"
test "$(git rev-parse "$OLD^{commit}")" = "$OLD"
test -z "$(docker --context default ps -aq --filter label=com.docker.compose.project=agn-infra-preview)"
umask 077
TMP="$(mktemp -d "$REPO/.cross-v126-XXXXXX")"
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
assert_release "$OLD" 1.2.5
new prepare --commit "$NEW" --image "$IMAGE"
assert_release "$OLD" 1.2.5
new deploy --commit "$NEW" --image "$IMAGE"
new verify
assert_release "$NEW" 1.2.6 "$OLD"
new rollback
new verify
old verify
assert_release "$OLD" 1.2.5 "$NEW"
new rollback
new verify
assert_release "$NEW" 1.2.6 "$OLD"
echo "PASS: exact v1.2.5 to v1.2.6 upgrade, rollback and reactivation"
# Exercise the exact installed v1.2.3 backup implementation on real prepared releases.
mkdir "$TMP/scheduler" "$TMP/backups" "$TMP/backup-control" "$TMP/resource-history"
for file in backup_schedule.py backup_recovery.py backup_summary.py deploy.py snapshot.py resource_history.py
do
  git show "$SCHED:infrastructure/$file" > "$TMP/scheduler/$file"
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
print("PASS: exact v1.2.3 scheduler creates and drills v1.2.6/v1.2.5 backup without activation")
PY
new verify
assert_release "$NEW" 1.2.6 "$OLD"

# Verify the exact installed collector and stable source compatibility with the new active release.
mkdir "$TMP/collector" "$TMP/stable" "$TMP/operations-collector" "$TMP/export"
for file in operations_collect.py gateway.py
do
  git show "$COLLECTOR:mcp_server/$file" > "$TMP/collector/$file"
  cmp "$TMP/collector/$file" "$REPO/mcp_server/$file"
done
for file in snapshot.py backup_summary.py backup_recovery.py backup_schedule.py deploy.py resource_history.py
do
  git show "$READER:infrastructure/$file" > "$TMP/stable/$file"
done
python3 -I -B - "$TMP" <<'PY'
import json,pathlib,sys
root=pathlib.Path(sys.argv[1])
sys.path[:0]=[str(root/"collector"),str(root/"stable")]
import operations_collect as c
import gateway as g
import snapshot
import backup_summary
def reader(kind):
    return g.project(kind,snapshot.collect() if kind=="infrastructure" else backup_summary.summary(root))
state=c.run(root/"operations-collector",reader=reader)
assert all(v["outcome"]=="observed" for v in c.status(state,c.now())["sources"].values())
for kind in c.KINDS:
    x=c.export(state,kind,c.now())
    (root/"export"/(kind+".json")).write_text(json.dumps(x))
i=state["sources"]["infrastructure"]["snapshot"]
assert i["release"]["application_baseline"]=="1.2.6"
assert next(v for v in i["services"] if v["service"]=="preview")["http"]==200
print("PASS: exact installed collector code and v1.2.4 source recognize v1.2.6 release")
PY
python3 -I -B mcp_server/operations_report.py --infra-snapshot "$TMP/export/infrastructure.json" --backup-snapshot "$TMP/export/backup.json" > "$TMP/report.json"
python3 - "$TMP/report.json" <<'PY'
import json,sys
x=json.load(open(sys.argv[1]))
assert x["infrastructure"]["application"]=="1.2.6"
assert x["backup"]["count"]==1
assert x["mcp"]["registered"]==6 and x["mcp"]["passed"]==6
assert x["production_access"] is False and x["live"] is False
print("PASS: integrated v1.2.6 report from installed collector-compatible exports")
PY
