#!/bin/bash
# Operator-only transport verdict rollout on the Debian API host.
set +x
set -euo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin DOCKER_HOST=unix:///var/run/docker.sock
unset DOCKER_CONTEXT COMPOSE_FILE COMPOSE_PROJECT_NAME
die(){ echo "$*" >&2; exit 1; }
scratch=''
cleanup(){
    if [[ $scratch =~ ^[0-9a-f]{64}$ ]]; then
        docker rm -fv "$scratch" >/dev/null || echo 'Check isolated restore container cleanup' >&2
    fi
}
trap cleanup EXIT
# Restore only into the new, unnetworked container by its full ID.
verify_copy(){
    local sourceid=$1 image=$2 dump=$3 migration=$4
    [[ $sourceid =~ ^[0-9a-f]{64}$ && $image =~ ^sha256:[0-9a-f]{64}$ ]] || die 'Invalid Docker identifiers'
    scratch=$(docker run --rm -d --pull never --network none --log-driver none --memory 512m --pids-limit 96 \
        --label dawn.transport.restore=isolated -e POSTGRES_DB=dawnbringer_api -e POSTGRES_HOST_AUTH_METHOD=trust \
        "$image" -c listen_addresses=)
    if [[ ! $scratch =~ ^[0-9a-f]{64}$ || $scratch = "$sourceid" ]]; then scratch=''; die 'Isolation failed'; fi
    local ready=no
    for _ in {1..60}; do
        if docker exec "$scratch" sh -ec 'test "$(cat /proc/1/comm)" = postgres && pg_isready -U postgres' >/dev/null; then ready=yes; break; fi
        sleep 1
    done
    [[ $ready = yes ]] || die 'Restore database unavailable'
    local -a db=(docker exec -i "$scratch" psql -XAtq -v ON_ERROR_STOP=1 -U postgres -d dawnbringer_api)
    "${db[@]}" -c 'CREATE ROLE dawn_owner; CREATE ROLE dawn_public; CREATE ROLE dawn_broker; CREATE ROLE dawn_observer;'
    docker exec -i "$scratch" pg_restore --exit-on-error --single-transaction -U postgres -d dawnbringer_api < "$dump" 2>/dev/null || die 'Isolated restore failed'
    "${db[@]}" < "$migration" >/dev/null || die 'Migration rehearsal failed'
    [[ $(state "${db[@]}") = "$expected" ]] || die 'Unexpected rehearsed state'
    [[ $("${db[@]}" -c "SELECT NOT has_table_privilege('dawn_public','api.transport_observations','SELECT')") = t ]] || die 'Unexpected permissions'
    "${db[@]}" -c "SET ROLE dawn_public; SELECT api.map_lookup('restore.example','tls_rpt'); SELECT api.map_lookup('restore.example','mx');" >/dev/null
    if [[ -n $rollback ]]; then
        "${db[@]}" < "$folder/rollback.sql" >/dev/null || die 'Rollback rehearsal failed'
        [[ $(state "${db[@]}") = "$fallback" ]] || die 'Unexpected rehearsed rollback state'
        "${db[@]}" -c "SET ROLE dawn_public; SELECT api.map_lookup('restore.example','mta_sts');" >/dev/null
    fi
    echo 'Isolated restore and transport rehearsal passed'
}
[[ $EUID = 0 ]] || die 'Run with sudo on the Debian API host'
action=${1:-check}
case "$action" in check|rehearse|enable|disable|rehearse-upgrade|upgrade|revert) ;; *) die 'Use check, rehearse, enable, disable, rehearse-upgrade, upgrade or revert';; esac
window(){
    [[ $action = disable || $action = revert ]] && return 0
    [[ $(cat /opt/dawn-dev/until) = 1798250217 && $(date +%s) -lt 1798250217 ]] || die 'Development deadline changed or expired'
}
cd /opt/dawn-api/current
exec 8>/run/dawn-api-bootstrap.lock 9>/run/dawn-api-admin.lock
flock -w 15 8 && flock -w 15 9 || die 'API update busy'
[[ ! -e /opt/dawn-patch/api.pending ]] || die 'Review interrupted patch'
revision=97504bbe60a020722da585a369cb915c22dc331bb08e1ae43cba0ed96b9cc54a
export STATE=/var/lib/dawn-api
cid=$(docker compose --env-file /dev/null -p dawn-api-db -f debian/postgres.yaml ps -q db-api)
[[ $cid =~ ^[a-f0-9]{64}$ ]] || die 'Expected one API database'
image=$(docker inspect -f '{{.Image}}' "$cid")
sql(){
    docker exec -i "$cid" sh -ec 'export PGPASSWORD=$(cat /pg-admin); exec psql -XAtq -v ON_ERROR_STOP=1 -U postgres -d dawnbringer_api'
}
state(){
    "$@" <<'SQL'
SELECT CASE
 WHEN position('policy_observations' in pg_get_functiondef('api.exchange(text,jsonb)'::regprocedure))=0 THEN 'inspect'
 WHEN to_regclass('api.transport_observations') IS NULL AND to_regprocedure('api.map_lookup(text,text)') IS NULL THEN 'ready'
 WHEN to_regprocedure('api.map_lookup(text,text)') IS NULL THEN 'inspect'
 ELSE coalesce((SELECT CASE tgenabled WHEN 'O' THEN
   CASE WHEN EXISTS (SELECT FROM pg_constraint WHERE conrelid=to_regclass('api.transport_observations')
          AND conname='transport_v2_verdict' AND convalidated)
     THEN CASE WHEN position('null MX' in pg_get_triggerdef(t.oid))>0 THEN 'upgraded' ELSE 'reverted' END
     ELSE CASE WHEN position('null MX' in pg_get_triggerdef(t.oid))>0 THEN 'enabled' ELSE 'legacy' END END WHEN 'D' THEN 'disabled' ELSE 'inspect' END
   FROM pg_trigger t WHERE tgrelid='api.jobs'::regclass AND tgname='transport_complete'),'inspect') END;
SQL
}
expected_source(){
    case "$1" in
        97504bbe60a020722da585a369cb915c22dc331bb08e1ae43cba0ed96b9cc54a) echo 207db55d8c3797ad1df1 ;;
        67e111401dfc41c0c58bfb3e42f4716dace7e64daabefb06810057b960f5a6e6) echo f22685aae8bd6b37edb3 ;;
        c77abee78bccf6f290c37e019a1d084b64f5ab4b2cc52bb0bc18acb98a92ca84) echo 498fc34e8dd1b2f4b2c6 ;;
        ffa4ebd6a26b6e6b2a83f68ff0978d02b69c49f9db7855135bb8eaaf2c8ea21b) echo d779b745e61754142a61 ;;
        ca553e0fe0b44f273da9d26fc6b69834a50ccdedb9622d83946a1f9a9b8250f4) echo 628065fd896112d94ac6 ;;
        *) return 1 ;;
    esac
}
healthy(){
    local expected_id
    expected_id=$(expected_source "$(cat /opt/dawn-dev/api-active)") || return 1
    local broker="$STATE/sockets/broker/http.sock"
    [[ $(curl -qsS --max-time 8 --unix-socket "$broker" -o /dev/null -w "%{http_code}" -d "{}" http://localhost/exchange) = 403 ]] || return 1
    local socket="$STATE/sockets/public/http.sock"
    curl -qfsS --max-time 8 --unix-socket "$socket" http://localhost/v1/basic/amp/status |
      python3 -I -c 'import json,sys; v=json.load(sys.stdin); sys.exit(v.get("source_id")!=sys.argv[1] or not v["items"][0]["online"])' "$expected_id" || return 1
    curl -qfsS --max-time 8 --unix-socket "$socket" 'http://localhost/v1/basic/amp/reports/dawnbringer.net?routes=mx&policies=1&transport=1' |
      python3 -I -c 'import json,sys; v=json.load(sys.stdin)["items"][0]; sys.exit(set(v.get("transport",{}))!={"mta_sts","tls_rpt"})'
}
current=$(state sql)
echo "Transport storage $current"
[[ $action != check ]] || exit 0
window
rollback=''
case "$action:$current" in
    rehearse:ready|enable:ready)
        file=transport.sql
        hash=de48fede1f66c6ae4b459724cd5b64d8107604cb24e4a09c0574ebc9a5db1b01
        expected=enabled
        rollback=transport-disable.sql
        rollback_hash=f4aad12ad655ff7b3e3887780039bde01d37ccf74c4e8ed656244a81f3946ab5
        fallback=disabled ;;
    rehearse-upgrade:legacy|upgrade:legacy)
        file=transport-upgrade.sql
        hash=f4e9f782b6f0e63ace5afa4f01fac73d82684af109ecfbff5c297b9a74d79f29
        expected=upgraded
        rollback=transport-revert.sql
        rollback_hash=5ecd41bd2a00e15cdbebb5cc3a370c70857754c918a1159d1fe5a330e15591cf
        fallback=reverted ;;
    revert:upgraded)
        file=transport-revert.sql
        hash=5ecd41bd2a00e15cdbebb5cc3a370c70857754c918a1159d1fe5a330e15591cf
        expected=reverted ;;
    disable:enabled|disable:legacy|disable:upgraded|disable:reverted)
        file=transport-disable.sql
        hash=f4aad12ad655ff7b3e3887780039bde01d37ccf74c4e8ed656244a81f3946ab5
        expected=disabled ;;
    *) die 'Action incompatible with current storage. Stop and inspect.' ;;
esac
preflight(){
    [[ ! -e /opt/dawn-dev/api-failed ]] || die 'Review API release'
    healthy || die 'Review API source, saved map and worker health'
}
if [[ -n $rollback ]]; then preflight; fi
size=$(docker exec "$cid" sh -ec 'export PGPASSWORD=$(cat /pg-admin); exec psql -XAtq -U postgres -d dawnbringer_api -c "SELECT pg_database_size(current_database())"')
[[ $size =~ ^[0-9]+$ ]] || die 'Unknown database size'
for dir in /var/backups "$(docker info --format '{{.DockerRootDir}}')"; do
    read -r total free < <(df -B1 --output=size,avail "$dir" | tail -1)
    ((free-4*size>4294967296 && free-4*size>total/10)) || die 'Insufficient space for restore rehearsal'
done
folder=$(mktemp -d /var/backups/dawn-transport.XXXXXXXX)
echo "Private local backup directory $folder"
git show "$revision:migrations/$file" >"$folder/step.sql"
echo "$hash  $folder/step.sql" | sha256sum -c -
docker exec "$cid" sh -ec 'export PGPASSWORD=$(cat /pg-admin); exec pg_dump -Fc -U postgres -d dawnbringer_api' >"$folder/api.partial"
mv "$folder/api.partial" "$folder/api.dump"
sha256sum "$folder/api.dump" >"$folder/SHA256SUMS"
if [[ -n $rollback ]]; then
    git show "$revision:migrations/$rollback" >"$folder/rollback.sql"
    echo "$rollback_hash  $folder/rollback.sql" | sha256sum -c -
fi
verify_copy "$cid" "$image" "$folder/api.dump" "$folder/step.sql"
sha256sum -c "$folder/SHA256SUMS"
[[ $(docker compose --env-file /dev/null -p dawn-api-db -f debian/postgres.yaml ps -q db-api) = "$cid" ]] || die 'Database container changed'
[[ $action != rehearse && $action != rehearse-upgrade ]] || exit 0
[[ $(state sql) = "$current" ]] || die 'Schema changed during rehearsal'
if [[ -n $rollback ]]; then preflight; fi
window
sql <"$folder/step.sql"
if [[ -z $rollback ]]; then
    [[ $(state sql) = "$expected" ]] || die 'Review rollback immediately'
    echo "Transport storage $expected. Verify API and worker health."
    exit 0
fi
for _ in {1..3}; do
    if [[ $(state sql) = "$expected" ]] && healthy; then
        echo "Transport storage $expected and API healthy"
        exit 0
    fi
    sleep 3
done
echo 'Postflight failed. Reverting the projection.' >&2
sql <"$folder/rollback.sql"
[[ $(state sql) = "$fallback" ]] || die 'Review rollback immediately'
healthy || die 'Rollback applied. API or worker health still requires review.'
die "Transport storage $fallback. Review failed activation."
