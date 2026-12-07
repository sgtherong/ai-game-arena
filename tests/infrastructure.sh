#!/usr/bin/env bash
set -euo pipefail
ROOT="$(mktemp -d)/infra-preview"
REPO="$PWD"
SHA="$(git rev-parse HEAD)"
IMAGE="$(docker image inspect nginx:1.28-alpine --format '{{index .RepoDigests 0}}')"
deploy() { python3 "$REPO/infrastructure/deploy.py" --root "$ROOT" --repo "$REPO" "$@"; }
cleanup() {
  deploy status || true
  deploy stop || true
}
trap cleanup EXIT
deploy prepare --commit "$SHA" --image "$IMAGE"
test -z "$(docker ps -aq --filter label=com.docker.compose.project=agn-infra-preview)"
deploy deploy --commit "$SHA" --image "$IMAGE"
deploy verify
curl -fsSI http://127.0.0.1:18082/ | grep -i "connect-src 'none'"
CID="$(docker ps -q --filter label=com.docker.compose.project=agn-infra-preview)"
docker inspect "$CID" | python3 -c 'import json,sys; x=json.load(sys.stdin)[0]; h=x["HostConfig"]; assert x["Config"]["User"]=="101:101"; assert h["ReadonlyRootfs"]; assert "ALL" in h["CapDrop"]; assert any("no-new-privileges" in o for o in h["SecurityOpt"]); assert h["Memory"]==134217728; assert h["NanoCpus"]==500000000; assert h["PidsLimit"]==64; assert h["RestartPolicy"]["Name"]=="unless-stopped"; assert h["LogConfig"]["Config"]=={"max-file":"3","max-size":"10m"}; assert h["PortBindings"]["8080/tcp"][0]["HostIp"]=="127.0.0.1"'
FIRST="$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["current"])' "$ROOT/state.json")"
printf 'tamper\n' >> "$FIRST/web/index.html"
if deploy verify; then echo 'Tampered file accepted'; exit 1; fi
git show "$SHA:index.html" > "$FIRST/web/index.html"
deploy verify
git config user.email qa@example.invalid
git config user.name "Infrastructure CI"
printf '\n<!-- CI-only second release -->\n' >> index.html
git add index.html
git commit -m 'CI-only second release'
SECOND="$(git rev-parse HEAD)"
deploy deploy --commit "$SECOND" --image "$IMAGE"
deploy verify
# Inject an nginx syntax failure after prepare; auto-rollback must recover second release.
printf '\ninvalid_nginx_directive;\n' >> infrastructure/nginx.conf
git add infrastructure/nginx.conf
git commit -m 'CI-only failed release'
BAD="$(git rev-parse HEAD)"
if deploy deploy --commit "$BAD" --image "$IMAGE"; then echo 'Invalid release accepted'; exit 1; fi
deploy verify
python3 -c 'import json,sys; x=json.load(open(sys.argv[1])); assert sys.argv[2] in x["current"]' "$ROOT/state.json" "$SECOND"
grep -q auto_rollback_verified "$ROOT/history.jsonl"
deploy rollback
deploy verify
python3 -c 'import json,sys; x=json.load(open(sys.argv[1])); assert x["current"]==sys.argv[2]' "$ROOT/state.json" "$FIRST"
echo "PASS: offline deployment, limits, tamper rejection, automatic and manual rollback"
