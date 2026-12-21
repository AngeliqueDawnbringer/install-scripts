#!/usr/bin/env bash
set +x
set -euo pipefail
umask 077
(( EUID != 0 )) || { echo 'Run as your SSH-enabled user. System installers will request sudo.' >&2; exit 2; }
repository=${1:-}
role=${2:-}
[[ $repository =~ ^[a-zA-Z0-9-]+/[a-zA-Z0-9_][a-zA-Z0-9_.-]*$ ]] || { echo 'Expected GitHub owner/name and role.' >&2; exit 2; }
runner=(sudo -- bash)
case "$role" in
    website|api|broker|observer|notify) script=install-$role.sh ;;
    verify) script=verify-installation.sh ;;
    create-worker-ca|sign-worker|revoke-worker|refresh-crl) runner=(bash); script=$role.sh ;;
    *) echo 'Unknown installer role.' >&2; exit 2 ;;
esac
shift 2
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
export GIT_TERMINAL_PROMPT=0 GIT_SSH_COMMAND='ssh -o StrictHostKeyChecking=yes -o BatchMode=yes'
git clone -q --depth 1 --single-branch --branch main "git@github.com:$repository.git" "$work/src"
target=$work/src/$script
[[ -f $target && ! -L $target ]] || { echo 'Installer missing or symlinked.' >&2; exit 1; }
"${runner[@]}" "$target" "$@"
