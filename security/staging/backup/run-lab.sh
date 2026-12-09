#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../../.."
umask 077
if [ "$#" != 1 ]; then echo "Pass reviewed locally available postgres digest"; exit 1; fi
IMAGE="$1"
test "$IMAGE" = 'postgres@sha256:1eff563f6c868b9b433566e9f3cf6e5c79fbd3b95bf70ec7277d376cdbfc50d7'
unset DOCKER_HOST DOCKER_CONTEXT
dock(){ docker --context default "$@"; }
test "$(dock context inspect default --format '{{.Endpoints.docker.Host}}')" = unix:///var/run/docker.sock
dock image inspect "$IMAGE" >/dev/null
WORK=$(mktemp -d)
ACTIVE=""
cleanup(){
 if [ -n "$ACTIVE" ]; then dock rm -f "$ACTIVE" >/dev/null 2>&1 || true; fi
 rm -rf -- "$WORK"
}
trap cleanup EXIT
start(){
 local name="agn-backup-lab-$(python3 -c 'import uuid;print(uuid.uuid4().hex[:12])')"
 ACTIVE=$(dock run --detach --pull never --name "$name" --label com.agn.scope=synthetic-backup-lab \
 --network none --memory 512m --cpus 0.75 --pids-limit 128 \
 --tmpfs /var/lib/postgresql/data:rw,nosuid,nodev,size=256m \
 --tmpfs /var/run/postgresql:rw,nosuid,nodev,size=16m \
 -e POSTGRES_HOST_AUTH_METHOD=trust -e POSTGRES_DB=agn_rls_lab \
 "$IMAGE" -c listen_addresses='')
 for i in $(seq 1 60); do
  if dock logs "$ACTIVE" 2>&1 | grep -F 'PostgreSQL init process complete' >/dev/null && dock exec "$ACTIVE" pg_isready -q -U postgres -d agn_rls_lab; then break; fi
  sleep 1
 done
 dock exec "$ACTIVE" pg_isready -U postgres -d agn_rls_lab
 dock inspect "$ACTIVE" | python3 -c 'import json,sys;x=json.load(sys.stdin)[0];h=x["HostConfig"];assert h["NetworkMode"]=="none" and not h["PortBindings"] and h["Memory"]==536870912 and h["NanoCpus"]==750000000 and not h["Privileged"];assert all(m["Type"]!="bind" for m in x["Mounts"]);print("PASS: isolated disposable database")'
}
sql(){ dock exec -i "$ACTIVE" psql -X -v ON_ERROR_STOP=1 -U postgres -d agn_rls_lab "$@"; }
remove_db(){
 local id="$ACTIVE"
 dock rm -f "$id" >/dev/null
 ACTIVE=""
 test -z "$(dock ps -aq --no-trunc --filter "id=$id")"
}
echo "===== SOURCE SYNTHETIC DATABASE ====="
start
SOURCE="$ACTIVE"
(cd security/staging/replay/migrations && md5sum -c ../migration-checksums.md5)
sql < security/staging/replay/bootstrap.sql
COUNT=0
for f in security/staging/replay/migrations/*.sql; do
 sql < "$f"
 COUNT=$((COUNT+1))
done
test "$COUNT" = 24
sql < security/staging/replay/checks.sql
sql < security/staging/backup/seed.sql
sql -qAt < security/staging/backup/fingerprints.sql > "$WORK/source.rows"
test "$(wc -l < "$WORK/source.rows")" = 36
echo "===== LOGICAL BACKUP ====="
# Only this known synthetic source; no user DSN or external backup input.
(ulimit -f 65536; dock exec "$ACTIVE" pg_dump -U postgres -d agn_rls_lab --format=custom --no-owner > "$WORK/fixture.dump")
test -s "$WORK/fixture.dump"
test "$(stat -c %s "$WORK/fixture.dump")" -le 67108864
(cd "$WORK" && sha256sum fixture.dump > fixture.sha256 && sha256sum -c fixture.sha256)
dock exec -i "$ACTIVE" pg_restore --list < "$WORK/fixture.dump" > "$WORK/toc.txt"
test -s "$WORK/toc.txt"
echo "PASS: synthetic logical archive and checksum"
remove_db
echo "PASS: original synthetic database destroyed before restore"
echo "===== INDEPENDENT RESTORE ====="
start
test "$ACTIVE" != "$SOURCE"
sql <<'SQL'
create role anon nologin;
create role authenticated nologin;
create role service_role nologin bypassrls;
SQL
(cd "$WORK" && sha256sum -c fixture.sha256)
dock exec -i "$ACTIVE" pg_restore -U postgres -d agn_rls_lab --no-owner --exit-on-error --single-transaction < "$WORK/fixture.dump"
sql -qAt < security/staging/backup/fingerprints.sql > "$WORK/restored.rows"
cmp "$WORK/source.rows" "$WORK/restored.rows"
echo "PASS: all 36 synthetic table row counts and fingerprints match"
sql < security/staging/backup/checks.sql
remove_db
rm -rf -- "$WORK"
trap - EXIT
test ! -e "$WORK"
echo "PASS: both disposable databases and temporary archive removed"
