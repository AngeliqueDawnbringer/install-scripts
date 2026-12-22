#!/bin/bash
# Upgrade only the Debian host controller and broker templates. No CA or SQL setup.
set -euo pipefail
umask 077
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
die() { echo "$*" >&2; exit 1; }
(( EUID == 0 )) || die 'Run with sudo bash broker.sh'
base=/opt/dawn-api
conf=/etc/dawn-api
api=/usr/local/sbin/dawn-api
old=d8a9da7f88b72ace6f9ea2b543e285b32262fa557913390a3a06ed5951a21c16
rev=e6e50d69cc716bc4ba87e0f761b73522fc6dd690a02c4eb09f6899badcf86601
cd "$base"
[[ -f .managed && -L current && -x $api && -s deploy && -s known_hosts ]] || die 'Missing managed installation'
[[ $(cat repository) == AngeliqueDawnbringer/dawnbringer-api ]] || die 'Unexpected repository'
[[ $(readlink "$api") == "$base/current/debian/control" ]] || die 'Unexpected controller link'
exec 8>/run/dawn-api-bootstrap.lock
flock -n 8 || die 'Installation already in progress'
previous=$(readlink -f current)
target=$base/releases/$rev
if [[ $previous == "$target" ]]; then
    echo 'Broker update already installed'
    "$api" broker check
    exit
fi
[[ $previous == "$base/releases/$old" && $(git -C "$previous" rev-parse HEAD) == "$old" ]] || die 'This update requires the original Debian release d8a9da7'
[[ -z ${DOCKER_HOST:-} && -z ${DOCKER_CONTEXT:-} && $(docker context show) == default ]] || die 'Expected local Docker'
"$api" status
tmp=$(mktemp -d "$base/stage.XXXXXXXX")
restore=0
cleanup() {
    if ((restore)); then
        echo 'Restoring previous controller and broker templates' >&2
        ln -s "$previous" "$tmp/rollback"
        mv -Tf "$tmp/rollback" "$base/current"
        install -m644 "$backup"/workers.{inc,conf.example} "$conf/"
    fi
    rm -rf -- "$tmp"
}
trap cleanup EXIT
export GIT_TERMINAL_PROMPT=0
export GIT_SSH_COMMAND="ssh -F /dev/null -i $base/deploy -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile=$base/known_hosts -o GlobalKnownHostsFile=/dev/null -o ConnectTimeout=10"
if [[ ! -e $target ]]; then
    git clone --no-checkout --no-tags --single-branch --branch main git@github.com:AngeliqueDawnbringer/dawnbringer-api.git "$tmp/src"
    git -C "$tmp/src" checkout --detach "$rev"
    mv "$tmp/src" "$target"
fi
[[ ! -L $target && $(git -C "$target" rev-parse HEAD) == "$rev" ]] || die 'Unexpected staged release'
[[ -z $(git -C "$target" status --porcelain --untracked-files=all) ]] || die 'Staged release has local changes'
chmod 700 "$target/debian/control"
bash -n "$target/debian/control"
cmp "$previous/debian/compose.yaml" "$target/debian/compose.yaml"
# Prepare the matching image for future controller operations. Leave live services in place.
docker build -t "dawn-api-local:$rev" -f "$target/debian/Dockerfile" "$target"
"$target/debian/control" broker check
exec 7>/run/dawn-api-admin.lock
flock -w 30 7 || die 'Admin operation in progress'
[[ $(readlink -f current) == "$previous" ]] || die 'Release changed during update'
backup=$(mktemp -d "$base/pre-broker.XXXXXXXX")
for f in workers.inc workers.conf.example; do
    cmp "$previous/debian/$f" "$conf/$f" || die "Local changes to $f. Inspect before updating."
    cp "$conf/$f" "$backup/"
done
echo "Previous controller: $previous. Templates: $backup"
ln -s "$target" "$tmp/current"
restore=1
install -m644 "$target"/debian/workers.{inc,conf.example} "$conf/"
nginx -t
mv -Tf "$tmp/current" "$base/current"
restore=0
flock -u 7
echo 'Controller updated. Existing services unchanged. Broker activation is separate.'
"$api" broker check
