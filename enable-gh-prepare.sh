#!/bin/bash
# Download-only launcher; it cannot grant a workload or use a provider token.
set -Eeuo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C
unset BASH_ENV
[[ $EUID = 0 && $# = 1 && $1 = --approve ]] || { echo 'Usage: sudo bash enable-gh-prepare.sh --approve'; exit 2; }
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
export GIT_SSH_COMMAND='ssh -F /dev/null -i /opt/dawn-api/deploy -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile=/opt/dawn-api/known_hosts -o GlobalKnownHostsFile=/dev/null -o BatchMode=yes -o ConnectTimeout=10'
git clone --depth 1 --no-tags --no-checkout --single-branch --branch review/github-prepare-trigger-dec24 git@github.com:AngeliqueDawnbringer/dawnbringer-api.git "$tmp/api"
rev=2149102b160879fc48dfa33dd076c184e7b2b444d8f2f4eba453970e14aa2bf3
[[ $(git -C "$tmp/api" rev-parse HEAD) = "$rev" ]] || { echo 'Reviewed branch changed; stop for review.'; exit 1; }
mkdir "$tmp/broker"
for f in standby.py prepare_order.py github-prep.json trigger_prepare.py activate-prepare.sh; do
    git --no-replace-objects -C "$tmp/api" cat-file blob "$rev:migrations/drone-github-prepare-v2/broker/$f" > "$tmp/broker/$f"
done
echo "7e006e9380d5ab4c31098ec2c936fd76adcb2959b9a270112c71621980b7f041  $tmp/broker/activate-prepare.sh" | sha256sum -c -
install -m600 /usr/local/src/installers/monitor-recovery.py "$tmp/monitor.py"
bash "$tmp/broker/activate-prepare.sh" --approve-prepare-only "$tmp/monitor.py"
