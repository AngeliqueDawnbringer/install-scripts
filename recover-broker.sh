#!/bin/bash
# Download-only launcher for one separately reviewed private recovery.
# This branch is not a deployment release. No worker certificate, key, or secret is embedded here.
set -Eeuo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C
[[ $EUID = 0 && $# = 1 && $1 = --approve ]] || { echo 'Usage: sudo bash recover-broker.sh --approve'; exit 2; }
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
export GIT_SSH_COMMAND='ssh -F /dev/null -i /opt/dawn-api/deploy -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile=/opt/dawn-api/known_hosts -o GlobalKnownHostsFile=/dev/null -o BatchMode=yes -o ConnectTimeout=10'
git clone --depth 10 --no-tags --no-checkout --single-branch --branch fix/standby-issuer-chain-dec24 git@github.com:AngeliqueDawnbringer/dawnbringer-api.git "$tmp/api"
rev=2079fcd210e5c490b432f1180cc54568008ef4546550e65164ca9cf689666586
[[ $(git -C "$tmp/api" rev-parse HEAD) = "$rev" ]] || { echo 'Reviewed branch changed; stop for review.'; exit 1; }
git --no-replace-objects -C "$tmp/api" cat-file blob "$rev:migrations/recovery/drone-standby-chain-recovery.sh" > "$tmp/recovery.sh"
echo "fee3c5d541ef66c8e1b7f9ca173ebc682f01699203122e187b8086142ad7beb3  $tmp/recovery.sh" | sha256sum -c -
oldsha=$(sha256sum /opt/dawn-dev/drone-standby-v1.attempt | cut -d' ' -f1)
bash "$tmp/recovery.sh" approve-reviewed-chain-recovery "$tmp/api" "$oldsha"
