#!/bin/bash
# Run only on the API host with active MX storage.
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
        --label dawn.mx.restore=isolated -e POSTGRES_DB=dawnbringer_api -e POSTGRES_HOST_AUTH_METHOD=trust \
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
    [[ $("${db[@]}" -c "SET ROLE dawn_public; SELECT (api.lookup('restore.example','spf',false) IS NULL OR api.lookup('restore.example','spf',false) IS NOT NULL);") = t ]] || die 'Public lookup failed'
    [[ $("${db[@]}" -c "SELECT to_regclass('api.policy_observations') IS NOT NULL AND NOT has_table_privilege('dawn_public','api.policy_observations','SELECT');") = t ]] || die 'Unexpected permissions'
    echo 'Isolated restore and policy rehearsal passed'
}
[[ $EUID = 0 ]] || die 'Run with sudo on the Debian API host'
action=${1:-check}
guarded=no
window(){
    [[ $guarded = yes ]] || return 0
    [[ $deadline =~ ^[0-9]{10}$ && $(cat /opt/dawn-dev/until) = "$deadline" && $(date +%s) -lt $deadline ]] || die 'Agent window expired or changed'
}
if [[ $action = guarded ]]; then
    guarded=yes
    deadline=${2:-}
    window
    action=enable
fi
case "$action" in check|enable|disable) ;; *) die 'Use check, enable or disable';; esac
cd /opt/dawn-api/current
exec 8>/run/dawn-api-bootstrap.lock 9>/run/dawn-api-admin.lock
flock -w 15 8 && flock -w 15 9 || die 'API update busy'
[[ ! -e /opt/dawn-patch/api.pending ]] || die 'Review interrupted patch'
revision=ec83875e6cd38cef9dc6f4f533c07de48d96b5246dea6d3c1853b7be58ad5346
export STATE=/var/lib/dawn-api
cid=$(docker compose --env-file /dev/null -p dawn-api-db -f debian/postgres.yaml ps -q db-api)
[[ $cid =~ ^[a-f0-9]{64}$ ]] || die 'Expected one API database'
image=$(docker inspect -f '{{.Image}}' "$cid")
sql(){
    docker exec -i "$cid" sh -ec 'export PGPASSWORD=$(cat /pg-admin); exec psql -XAtq -v ON_ERROR_STOP=1 -U postgres -d dawnbringer_api'
}
state(){
    sql <<'SQL'
SELECT CASE
 WHEN to_regprocedure('api.lookup_policy_disabled(text,text,boolean)') IS NOT NULL THEN 'disabled'
 WHEN position('policy_observations' in pg_get_functiondef('api.lookup(text,text,boolean)'::regprocedure))>0
 AND position('policy_observations' in pg_get_functiondef('api.exchange(text,jsonb)'::regprocedure))>0 THEN 'enabled'
 WHEN to_regclass('api.policy_observations') IS NULL AND position('mx_answers' in pg_get_functiondef('api.exchange(text,jsonb)'::regprocedure))>0 THEN 'ready'
 ELSE 'inspect' END;
SQL
}
healthy(){
    curl -qfsS --max-time 8 --unix-socket "$STATE/sockets/public/http.sock" http://localhost/v1/basic/amp/status |
      python3 -I -c 'import json,sys; v=json.load(sys.stdin); sys.exit(v.get("source_id")!="948df4d62596b6d4bc26" or not v["items"][0]["online"])'
}
current=$(state)
echo "Policy storage $current"
[[ $action != check ]] || exit 0
if [[ $action = enable ]]; then
    if [[ $current = enabled ]]; then healthy || die "Review existing policy deployment"; exit 0; fi
    [[ $current = ready ]] || die 'Active MX storage required'
    git merge-base --is-ancestor "$revision" "$(cat /opt/dawn-dev/api-active)" || die 'Wait for staging'
    healthy || die 'Review API source or worker status'
    file=policies.sql
    hash=8b9e95f6ecb19e5d0c23272bae456fcfd2af0130f2c8aa8c03be299064d48461
    expected=enabled
else
    [[ $current = enabled ]] || die 'Policy storage must be active'
    file=policies-disable.sql
    hash=8d69dacfdef642e75b08d9a73307aeb96bb314ce8c2913201d8c84aac65c24a7
    expected=disabled
fi
size=$(docker exec "$cid" sh -ec 'export PGPASSWORD=$(cat /pg-admin); exec psql -XAtq -U postgres -d dawnbringer_api -c "SELECT pg_database_size(current_database())"')
[[ $size =~ ^[0-9]+$ ]] || die 'Unknown database size'
for dir in /var/backups "$(docker info --format '{{.DockerRootDir}}')"; do
    read -r total free < <(df -B1 --output=size,avail "$dir" | tail -1)
    ((free-4*size>4294967296 && free-4*size>total/10)) || die 'Insufficient space for restore rehearsal'
done
folder=$(mktemp -d /var/backups/dawn-policies.XXXXXXXX)
echo "Private local backup directory $folder"
git show "$revision:migrations/$file" >"$folder/step.sql"
echo "$hash  $folder/step.sql" | sha256sum -c -
docker exec "$cid" sh -ec 'export PGPASSWORD=$(cat /pg-admin); exec pg_dump -Fc -U postgres -d dawnbringer_api' >"$folder/api.partial"
mv "$folder/api.partial" "$folder/api.dump"
sha256sum "$folder/api.dump" >"$folder/SHA256SUMS"
verify_copy "$cid" "$image" "$folder/api.dump" "$folder/step.sql"
sha256sum -c "$folder/SHA256SUMS"
[[ $(docker compose --env-file /dev/null -p dawn-api-db -f debian/postgres.yaml ps -q db-api) = "$cid" ]] || die 'Database container changed'
if [[ $guarded = yes ]]; then
    git show "$revision:migrations/policies-disable.sql" >"$folder/rollback.sql"
    echo "8d69dacfdef642e75b08d9a73307aeb96bb314ce8c2913201d8c84aac65c24a7  $folder/rollback.sql" | sha256sum -c -
    docker exec -i "$scratch" psql -XAtq -v ON_ERROR_STOP=1 -U postgres -d dawnbringer_api <"$folder/rollback.sql" >/dev/null
    healthy || die 'Preflight changed during rehearsal'
fi
window
sql <"$folder/step.sql"
if [[ $guarded = yes ]]; then
    for _ in {1..3}; do
        if [[ $(state) = enabled ]] && healthy; then
            echo "Policy storage enabled and API healthy"
            exit 0
        fi
        sleep 3
    done
    echo 'Health check failed. Switching back to prior lookup and exchange.' >&2
    sql <"$folder/rollback.sql"
    [[ $(state) = disabled ]] || die 'Check rollback immediately'
    die 'Policy functions disabled, observations retained. Review required.'
fi
[[ $(state) = "$expected" ]] || die 'Review policy functions'
echo "Policy storage $expected"
