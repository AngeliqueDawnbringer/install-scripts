#!/bin/bash
# Existing Debian host with systemd, nginx and rootful Docker Compose.
set +x
set -Eeuo pipefail
umask 077
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
die() { echo "$*" >&2; exit 1; }
preflight() {
    ((EUID==0)) || die 'Run with sudo.'
    [[ -e /etc/debian_version && -d /run/systemd/system ]] || die 'Expected Debian with systemd.'
    for tool in nginx docker systemctl openssl curl python3 flock getent; do command -v "$tool" >/dev/null || die "Missing $tool"; done
    [[ -z ${DOCKER_HOST:-} && -z ${DOCKER_CONTEXT:-} ]] || die 'Use the local Docker daemon'
    [[ $(docker context show) == default ]] || die 'Use the local default Docker context.'
    docker compose version
    docker compose up --help | grep -F -- '--wait-timeout' >/dev/null || die 'Upgrade Compose to a version with --wait-timeout.'
    local security
    security=$(docker info --format '{{json .SecurityOptions}}')
    [[ $security != *rootless* && $security != *userns* ]] || die 'This installer expects standard UID mapping.'
    nginx -t
    nginx -T 2>/dev/null | awk '
        /^# configuration file / {file=$4}
        /^[[:space:]]*server_name[[:space:]]/ && /(^|[[:space:]])(api|workers)\.dawnbringer\.net[;[:space:]]/ {print file,$0}
        /^[[:space:]]*user[[:space:]]/ {print $0}'
    df -h /var/lib
}
case "${1:-}" in
    --check) preflight; exit ;;
    --prepare) preflight ;;
    *) die 'Usage: sudo bash install-api.sh --check or --prepare' ;;
esac
exec 8>/run/dawn-api-bootstrap.lock
flock -n 8 || die 'Installation in progress.'
base=/opt/dawn-api
if [[ -e /usr/local/sbin/dawn-api && $(readlink /usr/local/sbin/dawn-api || true) != "$base/current/debian/control" ]]; then die 'Existing dawn-api command. Inspect before installing.'; fi
if [[ -d $base && ! -f $base/.managed ]]; then die 'Existing unmanaged /opt/dawn-api'; fi
install -d -m700 "$base" "$base/releases"
touch "$base/.managed"
cd "$base"
if ! command -v git >/dev/null || ! command -v ssh-keygen >/dev/null || ! command -v ssh >/dev/null; then
    apt-get update
    apt-get install -y --no-install-recommends git openssh-client ca-certificates
fi
if [[ ! -s repository ]]; then
    read -rp 'Private GitHub repository (owner/name): ' repo </dev/tty
    [[ $repo =~ ^[A-Za-z0-9-]+/[A-Za-z0-9_][A-Za-z0-9_.-]*$ ]] || die 'Expected owner/name'
    printf '%s\n' "$repo" >repository
fi
repo=$(cat repository)
if [[ ! -s deploy ]]; then ssh-keygen -q -t ed25519 -N '' -C "api-$(hostname -s)" -f deploy; fi
ssh-keygen -y -P '' -f deploy > deploy.pub
printf '%s\n' 'github.com ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl' >known_hosts
export GIT_TERMINAL_PROMPT=0
export GIT_SSH_COMMAND="ssh -F /dev/null -i $base/deploy -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile=$base/known_hosts -o GlobalKnownHostsFile=/dev/null -o ConnectTimeout=10"
remote="git@github.com:$repo.git"
if ! git ls-remote --exit-code "$remote" refs/heads/main >/dev/null; then
    echo "Verify this API host key, then add as read-only at https://github.com/$repo/settings/keys"
    cat deploy.pub
    ssh-keygen -lf deploy.pub
    echo 'Retrying every 20 seconds. Ctrl+C cancels.'
    until git ls-remote --exit-code "$remote" refs/heads/main >/dev/null; do sleep 20; done
fi
tmp=$(mktemp -d "$base/stage.XXXXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
git clone --depth 1 --single-branch --branch main "$remote" "$tmp/src"
rev=$(git -C "$tmp/src" rev-parse HEAD)
target=$base/releases/$rev
if [[ ! -d $target ]]; then mv "$tmp/src" "$target"; fi
[[ -f $target/debian/control && ! -L $target/debian/control ]] || die 'Missing API deployment controller'
chmod 700 "$target/debian/control"
bash "$target/debian/control" prepare
ln -s "$target" "$tmp/current"
mv -Tf "$tmp/current" "$base/current"
ln -sfn "$base/current/debian/control" /usr/local/sbin/dawn-api
echo "Prepared $rev. Use sudo dawn-api status. No existing nginx virtual host was modified."
