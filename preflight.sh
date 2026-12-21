#!/bin/bash
# Local inventory only. No configuration edits, service restarts or report uploads.
set -uo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C
if (( EUID != 0 )); then
  echo 'Run with sudo bash preflight.sh for nginx and Docker access.' >&2
  exit 2
fi
# Keep diagnostics (including nginx -v and Compose errors) in redirected reports.
exec 2>&1
warn=0
section(){ printf '\n=== %s ===\n' "$1"; }
check(){ "$@" || { printf 'Unavailable or failed: %s\n' "$1"; warn=1; }; }
section 'Operating system and capacity'
check cat /etc/os-release
check uname -m
check nproc
check free -h
check df -h / /var /opt
section 'LVM volume groups and logical volumes'
check vgs
check lvs
section 'Docker package candidates'
check apt-cache policy docker.io docker-ce docker-cli docker-compose docker-compose-plugin
section 'Docker Compose installation simulation only'
check apt-get -s install docker-compose
section 'Docker'
if command -v docker >/dev/null; then
  unset DOCKER_CONTEXT DOCKER_HOST
  check docker --version
  check docker compose version
  check docker context show
  if [[ -S /var/run/docker.sock ]]; then
    # Never follow a remote Docker context.
    local_docker(){ docker --host unix:///var/run/docker.sock "$@"; }
    check local_docker info --format 'Security options: {{json .SecurityOptions}}
Swarm: {{.Swarm.LocalNodeState}}
Storage: {{.DockerRootDir}}
Driver: {{.Driver}}'
    section 'Docker Swarm services'
    case "$(local_docker info --format '{{.Swarm.LocalNodeState}}/{{.Swarm.ControlAvailable}}')" in
      active/true) check local_docker service ls ;;
      active/false) echo 'Worker node. Service listing requires a Swarm manager.' ;;
      inactive/*) echo 'Swarm inactive. No Swarm services to list.' ;;
      *) echo 'Unable to confirm Swarm manager status.'; warn=1 ;;
    esac
    section 'Docker disk usage'
    check local_docker system df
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
