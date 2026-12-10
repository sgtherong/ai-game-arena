#!/usr/bin/env bash
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true || { echo "Disposable CI runner only"; exit 2; }
cd "$(dirname "$0")/../../.."
if [ "$#" != 1 ]; then echo "Pass one locally available postgres image digest"; exit 1; fi
IMAGE="$1"
if ! [[ "$IMAGE" =~ ^(docker\.io/library/)?postgres@sha256:[a-f0-9]{64}$ ]]; then
    echo "STOP: digest-pinned official postgres image required"; exit 1
fi
unset DOCKER_HOST DOCKER_CONTEXT
dock(){ docker --context default "$@"; }
dock image inspect "$IMAGE" >/dev/null
test "$(docker context inspect default --format '{{.Endpoints.docker.Host}}')" = unix:///var/run/docker.sock
NAME="agn-rls-lab-$(python3 -c 'import uuid;print(uuid.uuid4().hex[:12])')"
cleanup(){ dock rm -f "$NAME" >/dev/null 2>&1 || true; }
trap cleanup EXIT
dock run --detach --name "$NAME" --label com.agn.scope=synthetic-rls-lab \
  --network none --memory 512m --cpus 0.75 --pids-limit 128 \
  --tmpfs /var/lib/postgresql/data:rw,nosuid,nodev,size=256m \
  --tmpfs /var/run/postgresql:rw,nosuid,nodev,size=16m \
  -e POSTGRES_HOST_AUTH_METHOD=trust -e POSTGRES_DB=agn_rls_lab \
  "$IMAGE" -c listen_addresses='' >/dev/null
for i in $(seq 1 60); do
  if dock logs "$NAME" 2>&1 | grep -F 'PostgreSQL init process complete' >/dev/null && dock exec "$NAME" pg_isready -q -U postgres -d agn_rls_lab; then break; fi
  sleep 1
done
dock exec "$NAME" pg_isready -U postgres -d agn_rls_lab
dock inspect "$NAME" | python3 -c 'import json,sys;x=json.load(sys.stdin)[0];h=x["HostConfig"];assert h["NetworkMode"]=="none" and not h["PortBindings"] and h["Memory"]==536870912 and h["NanoCpus"]==750000000 and not h["Privileged"];assert all(m["Type"]!="bind" for m in x["Mounts"]);print("PASS: network none, no published ports or host binds, bounded resources")'
echo "===== EXACT MIGRATION CHECKSUMS ====="
(cd security/staging/replay/migrations && md5sum -c ../migration-checksums.md5)
echo "===== BOOTSTRAP ====="
dock exec -i "$NAME" psql -X -v ON_ERROR_STOP=1 -U postgres -d agn_rls_lab < security/staging/replay/bootstrap.sql
COUNT=0
for f in security/staging/replay/migrations/*.sql; do
  echo "Replay: $(basename "$f")"
  dock exec -i "$NAME" psql -X -v ON_ERROR_STOP=1 -U postgres -d agn_rls_lab < "$f"
  COUNT=$((COUNT+1))
done
test "$COUNT" = 24
echo "PASS: 24 migrations replayed"
dock exec -i "$NAME" psql -X -v ON_ERROR_STOP=1 -U postgres -d agn_rls_lab < security/staging/replay/checks.sql
echo "===== SERVICE READINESS REVIEW AUTHORIZATION ====="
dock exec -i "$NAME" psql -X -v ON_ERROR_STOP=1 -U postgres -d agn_rls_lab < security/staging/readiness/checks.sql
if [ "${ARENA_VERSION_READ_CHECK:-}" = 1 ]; then
  echo "===== PUBLIC VERSION READ BOUNDARY ====="
  for f in supabase/schema/arena_version_read_api.sql supabase/schema/arena_version_read_cutover.sql security/staging/readiness/version-read-checks.sql; do
    dock exec -i "$NAME" psql -X -v ON_ERROR_STOP=1 -U postgres -d agn_rls_lab < "$f"
  done
else
  echo "===== SECURITY PUBLICATION CANDIDATE ====="
  dock exec -i "$NAME" psql -X -v ON_ERROR_STOP=1 -U postgres -d agn_rls_lab < security/staging/publication/candidate.sql
  dock exec -i "$NAME" psql -X -v ON_ERROR_STOP=1 -U postgres -d agn_rls_lab < security/staging/publication/checks.sql
  echo "===== ANTI-ABUSE OBSERVATION-ONLY CANDIDATE ====="
  dock exec -i "$NAME" psql -X -v ON_ERROR_STOP=1 -U postgres -d agn_rls_lab < security/staging/anti-abuse/candidate.sql
  dock exec -i "$NAME" psql -X -v ON_ERROR_STOP=1 -U postgres -d agn_rls_lab < security/staging/anti-abuse/checks.sql
fi
cleanup
trap - EXIT
test -z "$(dock ps -aq --filter "name=^/$NAME$")"
echo "PASS: disposable database removed"
