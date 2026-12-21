#!/usr/bin/env bash
# Standalone Ubuntu bootstrap and compatibility entrypoint.
set +x
set -Eeuo pipefail

log_notice() {
    printf '[%s] %s\n' "$(date -u +%FT%TZ)" "$*" | tee -a "$notice_log"
}

relay_record() {
    dig +time=3 +tries=1 +short TXT _notify.workers.dawnbringer.net. 2>/dev/null | python3 -c '
import sys,shlex
try:
    records=["".join(shlex.split(line)) for line in sys.stdin]
    matches=[s for s in records if s.startswith("notify-url=")]
    sys.exit(0 if matches==["notify-url=https://api.dawnbringer.net/v1/worker-registration"] else 1)
except ValueError:
    sys.exit(1)'
}

notify() {
    local event=$1 stamp raw code
    stamp=$(date +%s)
    raw=$(awk '{print $1, $2}' "$key.pub")
    printf '%s\n' "$event" "$worker" "$stamp" "$raw" |
        ssh-keygen -Y sign -q -f "$key" -n dawn-notify-v1 > "$work/sig" || return 1
    code=$(python3 -c '
import sys,json
event,worker,stamp,key=sys.argv[1:]
print(json.dumps(dict(event=event,worker=worker,timestamp=int(stamp),key=key,signature=sys.stdin.read())))
' "$event" "$worker" "$stamp" "$raw" < "$work/sig" |
        curl -q --proto '=https' --max-time 18 -sS -o /dev/null -w '%{http_code}' \
        -H 'Content-Type: application/json' --data-binary @- https://api.dawnbringer.net/v1/worker-registration) || return 1
    [[ $code == 202 ]]
}

wait_for_access() {
    local delay=10 next_notice=0 last_notice='' outcome
    until git ls-remote --exit-code "$remote" refs/heads/main >/dev/null 2>"$work/error"; do
        if grep -qiE 'host key verification failed|identification has changed' "$work/error"; then
            echo 'GitHub SSH host key verification failed. Check the official host key before retrying.' >&2
            return 1
        fi
        if ((delay==10)); then
            log_notice "GitHub read-only deploy key requested for $worker"
            log_notice "https://github.com/${repository}/settings/keys"
            log_notice "Verify fingerprint against the instance console: $fingerprint"
            log_notice "$public"
        fi
        if ((teams && !notified && SECONDS>=next_notice)); then
            if ! relay_record && [[ -z $last_notice ]]; then
                log_notice 'Notification TXT missing, invalid or unavailable. Using https://api.dawnbringer.net/v1/worker-registration'
            fi
            if notify request; then
                notified=1
                outcome='Registration request accepted by relay. Awaiting GitHub approval.'
            else
                outcome="Relay unavailable. Use the public key above or in $notice_log to approve manually. Retrying in approximately five minutes."
            fi
            if [[ $outcome != "$last_notice" ]]; then log_notice "$outcome"; fi
            last_notice=$outcome
            next_notice=$((SECONDS+300))
        fi
        echo "Waiting for GitHub main branch access. Retrying in $delay seconds. Ctrl+C cancels."
        sleep "$delay"
        delay=$((delay<40 ? delay*2 : 60))
    done
}

bootstrap() {
    ((EUID==0)) || { echo 'Run with sudo.'; exit 1; }
    umask 077
    export PATH=/usr/sbin:/usr/bin:/sbin:/bin DEBIAN_FRONTEND=noninteractive GIT_TERMINAL_PROMPT=0
    . /etc/os-release
    [[ $ID == ubuntu ]] || { echo 'Ubuntu required.'; exit 1; }
    repository=${WORKER_REPO:-}
    if [[ -z $repository ]]; then read -rp 'Private GitHub repository (owner/name): ' repository; fi
    [[ $repository =~ ^[a-zA-Z0-9-]+/[a-zA-Z0-9_][a-zA-Z0-9_.-]*$ ]] || { echo 'Invalid repository'; exit 2; }
    cd /
    worker=$(hostname -s)
    teams=1 notified=0
    case "${1:-}" in
        --teams) ;;
        --no-notify) teams=0 ;;
        '') ;;
        *) echo 'Usage: sudo bash install-worker.sh --bootstrap [--no-notify]'; exit 2 ;;
    esac
    exec 8>/run/dawn-bootstrap.lock
    flock -n 8 || { echo 'Bootstrap already running.'; exit 1; }
    notice_log=/var/log/dawn-worker-bootstrap.log
    touch "$notice_log"
    chown root:root "$notice_log"
    chmod 0600 "$notice_log"
    apt-get update
    apt-get install -y --no-install-recommends git openssh-client openssl ca-certificates python3 curl dnsutils
    install -d -m 0700 /opt/dawn-worker-bootstrap
    work=$(mktemp -d /opt/dawn-worker-bootstrap/run.XXXXXXXX)
    trap 'rm -rf -- "$work"' EXIT
    local dir=/etc/dawn-worker-enrollment
    install -d -m 0700 "$dir"
    local key=$dir/github-deploy-key
    if [[ ! -e $key ]]; then
        ssh-keygen -q -t ed25519 -N '' -C "dawn-$worker" -f "$key"
    fi
    chmod 600 "$key"
    public="$(ssh-keygen -y -P '' -f "$key" | awk '{print $1, $2}') dawn-$worker"
    printf '%s\n' "$public" > "$key.pub"
    fingerprint=$(ssh-keygen -lf "$key.pub" | awk '{print $2}')
    printf '%s\n' 'github.com ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl' > "$dir/github-known-hosts"
    remote=git@github.com:${repository}.git
    export GIT_SSH_COMMAND="ssh -F /dev/null -i $key -o BatchMode=yes -o ConnectTimeout=10 -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile=$dir/github-known-hosts -o GlobalKnownHostsFile=/dev/null"
    trap 'log_notice "Bootstrap failed for $worker. Check the console."; if ((notified)); then notify failed || true; fi; exit 1' ERR
    wait_for_access
    echo 'Repository access verified. Installing worker in standby mode.'
    git clone --single-branch -b main "$remote" "$work/repo"
    local checkout=/opt/dawn-worker-bootstrap/current
    if [[ -e $checkout ]]; then mv "$checkout" "$work/previous"; fi
    mv "$work/repo" "$checkout"
    DAWN_ALERTS="$teams" bash "$checkout/worker/install-ubuntu.sh" --standby
    log_notice "Standby installation completed for $worker. Online status requires a certificate and broker."
    if ((notified)); then notify installed || log_notice 'Completion notification unavailable.'; fi
    echo 'Use sudo systemctl start dawn-worker-update.service to check for updates.'
}
if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
    if [[ ${1:-} == --trust-release-key ]]; then
        (( EUID == 0 )) || { echo 'Run with sudo.' >&2; exit 1; }
        [[ $# == 2 && -d /var/lib/dawn-manager ]] || { echo 'Bootstrap first, then supply one trusted Ed25519 public key file.' >&2; exit 2; }
        /usr/bin/python3 -I - "$2" <<'PY'
from pathlib import Path
import os, re, subprocess, sys, tempfile
root=Path('/var/lib/dawn-manager')
fields=Path(sys.argv[1]).read_text().strip().split()
if len(fields)<2 or fields[0]!='ssh-ed25519' or not re.fullmatch('[a-zA-Z0-9+/]{68}',fields[1]):
    sys.exit('Expected an Ed25519 public key')
key='ssh-ed25519 '+fields[1]+'\n'
subprocess.run(['/usr/bin/ssh-keygen','-lf','-'],input=key,text=True,check=True)
with tempfile.NamedTemporaryFile(mode='w',dir=root,delete=False) as out:
    out.write('release '+key)
os.replace(out.name,root/'allowed_signers')
PY
        systemctl start dawn-worker-manager.service
        exit
    fi
    if [[ ${1:-} == --bootstrap ]]; then
        shift
        bootstrap "$@"
    else
        exec bash /opt/dawn-worker-bootstrap/current/worker/install-ubuntu.sh "$@"
    fi
fi
