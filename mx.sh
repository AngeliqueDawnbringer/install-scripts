#!/bin/bash
# Manual staging activation on the managed API host only. Check is read only.
set +x
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin DOCKER_HOST=unix:///var/run/docker.sock
unset DOCKER_CONTEXT COMPOSE_FILE COMPOSE_PROJECT_NAME
umask 077
die(){ echo "$*" >&2; exit 1; }
[[ $EUID = 0 ]] || die 'Run with sudo on the API host'
action=${1:-check}
case "$action" in check|guarded|enable|disable) ;; *) die 'Usage: mx.sh check|guarded|enable|disable';; esac
root=/opt/dawn-api/current
rev=0e93151340a87bb5d3842b05abc5b0c8138d98abb145c77a78e5bab1f79c255d
export STATE=/var/lib/dawn-api
exec 8>/run/dawn-api-bootstrap.lock 9>/run/dawn-api-admin.lock
flock -n 8 && flock -n 9 || die 'API update active. Retry later.'
cd "$root"
sql(){
    docker compose --env-file /dev/null -p dawn-api-db -f "$root/debian/postgres.yaml" exec -T db-api \
      sh -ec 'export PGPASSWORD=$(cat /pg-admin); exec psql -XAtq -v ON_ERROR_STOP=1 -U postgres -d dawnbringer_api'
}
state(){
    sql <<'SQL'
SELECT CASE
 WHEN to_regclass('api.mx_observations') IS NULL THEN 'baseline'
 WHEN to_regprocedure('api.lookup_mx_disabled(text,text,boolean)') IS NOT NULL THEN 'disabled'
 WHEN position('mx_observations' in pg_get_functiondef('api.lookup(text,text,boolean)'::regprocedure))>0
 AND position('mx_answers' in pg_get_functiondef('api.exchange(text,jsonb)'::regprocedure))>0
 AND position('mx_observations' in pg_get_functiondef('api.admin(text,text,jsonb)'::regprocedure))>0 THEN 'enabled'
 ELSE 'inspect' END;
SQL
}
current=$(state)
echo "MX storage $current"
if [[ $action != disable ]]; then
    git merge-base --is-ancestor "$rev" "$(cat /opt/dawn-dev/api-active)" || die 'Wait for the API staging updater'
    curl -qfsS --max-time 8 --unix-socket "$STATE/sockets/public/http.sock" http://localhost/v1/basic/amp/status |
      python3 -I -c 'import json,sys; v=json.load(sys.stdin); print("API",v["source_id"],"online",v["items"][0]["online"]); sys.exit(v["source_id"]!="7083fb71c346224094e0" or not v["items"][0]["online"])'
    [[ $current != inspect ]] || die 'Review database functions'
fi
[[ $action != check ]] || exit 0
if [[ $action = guarded ]]; then
    [[ $current != enabled ]] || exit 0
    [[ $current = baseline ]] || die 'Review database state before continuing'
    [[ ! -e /opt/dawn-patch/api.pending ]] || die 'Pending API recovery'
    # No shell sourcing, package installation, restore or remote repository access.
    python3 -I - <<'PYTHON'
import datetime,json,subprocess,time
def read(*args):
    return json.loads(subprocess.check_output(args,timeout=30))
now=time.time()
snapshots=read('restic','--no-cache','--no-lock','-r','/var/backups/dawn-api',
               '--password-file','/etc/dawn-backup/api.key','snapshots','--tag','dawn-api','--latest','1','--json')
def recent(item):
    stamp=datetime.datetime.fromisoformat(item['time'].replace('Z','+00:00'))
    return stamp.tzinfo and 'dawn-api' in item['tags'] and 0<=now-stamp.timestamp()<=8*3600
if not any(map(recent,snapshots)):raise SystemExit('Recent API snapshot required')
msg='dawn-api restore verification passed'
entry=read('journalctl','--no-pager','-o','json','-n','1','--grep','^'+msg+'$','_SYSTEMD_UNIT=dawn-api-verify.service')
if entry['MESSAGE']!=msg or not 0<=now-int(entry['__REALTIME_TIMESTAMP'])/1e6<=192*3600:
    raise SystemExit('Recent API restore verification required')
print('API snapshot and restore log within thresholds')
PYTHON
    action=enable
fi
if [[ $action = enable ]]; then
    [[ $current = baseline ]] || die 'Requires the original schema. Do not apply twice.'
    echo '5b62db94773dba8d5951925a0ca9d524560db7d88bf554f7a64d1d9e30b664b6  debian/api.sql' | sha256sum -c -
    file=mx.sql
    hash=64b936f73a3a7f4dafa6525f64bd7984bd6ae0e40d496a4aa645e5314a5bb5ca
    expected=enabled
else
    [[ $current = enabled ]] || die 'Requires enabled storage'
    file=mx-disable.sql
    hash=e4fa27ad2e7d3e5105eb062cd3ea3a69800f9cf53dea8284a0c887ddb3339222
    expected=disabled
fi
tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
git show "$rev:migrations/$file" > "$tmp"
echo "$hash  $tmp" | sha256sum -c -
sql < "$tmp"
[[ $(state) = "$expected" ]] || die 'Unexpected database state. Inspect before continuing.'
echo "MX storage $expected"
