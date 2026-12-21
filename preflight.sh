#!/bin/bash
# Local inventory only. No configuration edits, service restarts or report uploads.
set -uo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C
if (( EUID != 0 )); then
  echo 'Run with sudo bash preflight.sh for nginx and Docker access.' >&2
  exit 2
fi
warn=0
section(){ printf '\n=== %s ===\n' "$1"; }
check(){ "$@" || { printf 'Unavailable or failed: %s\n' "$1"; warn=1; }; }
section 'Operating system and capacity'
check cat /etc/os-release
check uname -m
check nproc
check free -h
check df -h / /var /opt
section 'Docker'
if command -v docker >/dev/null; then
  check docker --version
  check docker compose version
  check docker context show
  if [[ -S /var/run/docker.sock ]]; then
    # Never follow a remote Docker context.
    local_docker(){ docker --host unix:///var/run/docker.sock "$@"; }
    check local_docker info --format 'Security options: {{json .SecurityOptions}}'
    section 'Existing containers'
    check local_docker ps -a --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}'
    section 'Docker projects'
    check local_docker compose ls
    section 'Docker networks'
    check local_docker network ls
    section 'Docker volumes'
    check local_docker volume ls
  else
    echo 'Local Docker socket unavailable'; warn=1
  fi
else
  echo 'Docker not found'; warn=1
fi
section 'nginx'
if command -v nginx >/dev/null; then
  check nginx -v
  check nginx -t
  section 'Virtual host names only'
  if ! nginx -T 2>/dev/null | awk '/^[[:space:]]*server_name[[:space:]]/{sub(/;.*/, ";");print}'; then
    echo 'Could not list virtual hosts'; warn=1
  fi
  check ls -la /etc/nginx/sites-enabled/
else
  echo 'nginx not found'; warn=1
fi
section 'Listening TCP ports'
check ss -lntp
section 'Existing Dawnbringer paths'
shopt -s nullglob
paths=(/opt/dawn* /var/lib/dawn* /etc/dawn* /usr/local/sbin/dawn*)
if (( ${#paths[@]} )); then check ls -ld -- "${paths[@]}"; else echo 'None found'; fi
section 'Tool availability'
for tool in git curl openssl certbot python3 ssh ssh-keygen flock getent; do
  command -v "$tool" || echo "$tool not found"
done
check git --version
section 'Reserved service IDs'
for id in {32001..32006}; do
  for db in passwd group; do
    if getent "$db" "$id" >/dev/null; then
      echo "Conflict: $db ID $id already assigned"; warn=1
    else
      rc=$?
      if ((rc==2)); then echo "$db ID $id free"; else echo "$db ID $id unknown"; warn=1; fi
    fi
  done
done
printf '\nReview locally. Redact unrelated hostnames, addresses, paths and container names before sharing.\n'
if ((warn)); then echo 'Some checks need attention.'; fi
exit "$warn"
