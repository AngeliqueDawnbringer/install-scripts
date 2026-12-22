#!/bin/bash
# Run only on the API host with a pending, approved MX request.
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
    [[ $("${db[@]}" -c "SET ROLE dawn_public; SELECT (api.lookup('restore.example','mx',false) IS NULL OR api.lookup('restore.example','mx',false) IS NOT NULL);") = t ]] || die 'Public lookup failed'
    [[ $("${db[@]}" -c "SELECT to_regclass('api.mx_observations') IS NOT NULL AND NOT has_table_privilege('dawn_public','api.mx_observations','SELECT');") = t ]] || die 'Unexpected permissions'
    echo 'Isolated restore and MX rehearsal passed'
}
[[ $EUID = 0 ]] || die 'Run with sudo on the Debian API host'
dev=/opt/dawn-dev
cd /opt/dawn-api/current
exec 7>"$dev/mx.lock"
flock -n 7 || die 'MX poll busy'
approved(){
    [[ -s $dev/mx.request && -s $dev/until && $(cat "$dev/mx.request") = "$(cat "$dev/until")" && $(cat "$dev/until") -gt $(date +%s) && ! -e /opt/dawn-patch/api.pending ]] || die 'No active request or API recovery pending'
}
approved
echo "7283517e537e40b8147914714661d1d92cd8ca8a9f159021d8ba05bedb96ce5f  $dev/mx.sh" | sha256sum -c -
report=$(bash "$dev/mx.sh" check)
echo "$report"
if grep -qx 'MX storage enabled' <<<"$report"; then
    mv "$dev/mx.request" "$dev/mx.completed"; exit 0
fi
grep -qx 'MX storage baseline' <<<"$report" || die 'Unexpected database state'
export STATE=/var/lib/dawn-api
cid=$(docker compose --env-file /dev/null -p dawn-api-db -f debian/postgres.yaml ps -q db-api)
[[ $cid =~ ^[a-f0-9]{64}$ ]] || die 'Expected one API database'
image=$(docker inspect -f '{{.Image}}' "$cid")
size=$(docker exec "$cid" sh -ec 'export PGPASSWORD=$(cat /pg-admin); exec psql -XAtq -U postgres -d dawnbringer_api -c "SELECT pg_database_size(current_database())"')
[[ $size =~ ^[0-9]+$ ]] || die 'Unknown database size'
for dir in /var/backups "$(docker info --format '{{.DockerRootDir}}')"; do
    read -r total free < <(df -B1 --output=size,avail "$dir" | tail -1)
    ((free-4*size>4294967296 && free-4*size>total/10)) || die 'Insufficient space for restore rehearsal'
done
folder=$(mktemp -d /var/backups/dawn-mx.XXXXXXXX)
echo "Private local backup directory $folder"
git show 0e93151340a87bb5d3842b05abc5b0c8138d98abb145c77a78e5bab1f79c255d:migrations/mx.sql >"$folder/mx.sql"
echo "64b936f73a3a7f4dafa6525f64bd7984bd6ae0e40d496a4aa645e5314a5bb5ca  $folder/mx.sql" | sha256sum -c -
docker exec "$cid" sh -ec 'export PGPASSWORD=$(cat /pg-admin); exec pg_dump -Fc -U postgres -d dawnbringer_api' >"$folder/api.partial"
mv "$folder/api.partial" "$folder/api.dump"
sha256sum "$folder/api.dump" >"$folder/SHA256SUMS"
verify_copy "$cid" "$image" "$folder/api.dump" "$folder/mx.sql"
sha256sum -c "$folder/SHA256SUMS"
approved
[[ $(docker compose --env-file /dev/null -p dawn-api-db -f debian/postgres.yaml ps -q db-api) = "$cid" ]] || die 'Database container changed'
bash "$dev/mx.sh" enable
mv "$dev/mx.request" "$dev/mx.completed"
rm -f "$dev/mx.retry"
echo 'MX verified and request completed'
