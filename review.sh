#!/bin/bash
# Update only the worker review service on the Debian broker release.
set -euo pipefail
umask 077
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
die() { echo "$*" >&2; exit 1; }
(( EUID == 0 )) || die 'Run with sudo bash review.sh'
base=/opt/dawn-api
conf=/etc/dawn-api
api=/usr/local/sbin/dawn-api
old=e6e50d69cc716bc4ba87e0f761b73522fc6dd690a02c4eb09f6899badcf86601
rev=3bb8a9226beb55c52ff53357c90213e8235a287385319982b678ad6af6a5b761
cd "$base"
[[ -f .managed && -L current && -x $api && -s deploy && -s known_hosts ]] || die 'Missing managed installation'
[[ $(cat repository) == AngeliqueDawnbringer/dawnbringer-api ]] || die 'Unexpected repository'
[[ $(readlink "$api") == "$base/current/debian/control" ]] || die 'Unexpected controller link'
exec 8>/run/dawn-api-bootstrap.lock
flock -n 8 || die 'Installation already in progress'
previous=$(readlink -f current)
target=$base/releases/$rev
if [[ $previous == "$target" ]]; then
    echo 'Review update already installed'
    "$api" status
    exit
fi
[[ $previous == "$base/releases/$old" && $(git -C "$previous" rev-parse HEAD) == "$old" ]] || die 'This update requires the Debian broker release e6e50d6'
[[ -z ${DOCKER_HOST:-} && -z ${DOCKER_CONTEXT:-} && $(docker context show) == default ]] || die 'Expected local Docker'
"$api" status
tmp=$(mktemp -d "$base/stage.XXXXXXXX")
restore=0
cleanup() {
    if ((restore)); then
        echo 'Restoring prior review service and controller' >&2
        ln -s "$previous" "$tmp/rollback"
        mv -Tf "$tmp/rollback" "$base/current"
        start_review "$previous" "$old"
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
export STATE=/var/lib/dawn-api
WEB_GID=$(cat "$conf/web-gid")
export WEB_GID
start_review() {
    DAWN_REV="$2" docker compose --env-file /dev/null -p dawn-api -f "$1/debian/compose.yaml" --profile signed up -d --no-deps --wait --wait-timeout 120 review
}
docker image inspect "dawn-api-local:$old" >/dev/null
docker build -t "dawn-api-local:$rev" -f "$target/debian/Dockerfile" "$target"
exec 7>/run/dawn-api-admin.lock
flock -w 30 7 || die 'Admin operation in progress'
[[ $(readlink -f current) == "$previous" ]] || die 'Release changed during update'
ln -s "$target" "$tmp/current"
restore=1
start_review "$target" "$rev"
mv -Tf "$tmp/current" "$base/current"
restore=0
flock -u 7
"$api" status
echo 'Review service updated. Open the approval link in a fresh tab.'
