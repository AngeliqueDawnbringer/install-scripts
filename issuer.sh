#!/bin/bash
# Debian API host only. Does not change DNS or provision a worker virtual host.
set +x
set -euo pipefail
umask 077
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
die() { echo "$*" >&2; exit 1; }
(( EUID == 0 )) || die 'Run with sudo bash issuer.sh'
base=/opt/dawn-api
state=/var/lib/dawn-api
api=/usr/local/sbin/dawn-api
cd "$base"
[[ -f .managed && -x $api && -s deploy && -s known_hosts ]] || die 'Missing API installation or deploy credentials'
[[ $(cat repository) == AngeliqueDawnbringer/dawnbringer-api ]] || die 'Unexpected API repository'
exec 8>/run/dawn-fleet-bootstrap.lock
flock -n 8 || die 'Another issuer setup is running'
tmp=$(mktemp -d "$base/.fleet.XXXXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
export GIT_TERMINAL_PROMPT=0
export GIT_SSH_COMMAND="ssh -F /dev/null -i $base/deploy -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile=$base/known_hosts -o GlobalKnownHostsFile=/dev/null -o ConnectTimeout=10"
# Let clone negotiate the remote object format before creating the local repository.
git clone --quiet --depth=1 --no-tags --no-checkout --single-branch \
    --branch deploy/fleet-ca-20261222 \
    git@github.com:AngeliqueDawnbringer/dawnbringer-api.git "$tmp/git"
rev=c742239302a7685ce9abab7a0f3f8eca1b9593ac8d60ab131453e61535aa4e42
[[ $(git -C "$tmp/git" rev-parse HEAD) == "$rev" ]] || die 'Unexpected fleet CA revision'
mkdir "$tmp/public"
cd "$tmp/public"
files=(root.pem issuer.pem root.crl)
for f in "${files[@]}"; do git -C "$tmp/git" show "$rev:fleet-public/$f" > "$f"; done
sha256sum --strict -c - <<'HASH'
bcec35ef077ff426e5dc4cee962b31cfc1f2dcf8bc7ca45104158162172b4652  root.pem
ac300a63d1408ea258738d52ac0b28a7e1d9d881c5ae20f80d3715eaa9380d2a  issuer.pem
6250d9c04e92d5821671112ca5f789ac97e3d3abd0057ab1d6fd478583bd1e38  root.crl
HASH
openssl verify -check_ss_sig -CAfile root.pem -crl_check -CRLfile root.crl issuer.pem
openssl x509 -in issuer.pem -pubkey -noout > "$tmp/pub"
openssl pkey -in "$state/issuer/issuer.key" -pubout -passin pass: | cmp - "$tmp/pub" || die 'Local issuer key mismatch'
for f in "${files[@]}"; do
    if [[ -e $state/public/$f ]]; then
        cmp -s "$f" "$state/public/$f" || die "Different $f already installed. Refusing to replace it."
    fi
done
if [[ -s $state/public/ca.crl && -s $state/issuer/issuer.pem ]] && systemctl is-active --quiet dawn-api-crl.timer; then
    echo 'Issuer already configured. Running checks only.'
else
    "$api" enable-issuer "$tmp/public"
fi
systemctl is-active dawn-api-crl.timer
"$api" status
"$api" workers check
