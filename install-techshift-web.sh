#!/usr/bin/env bash
# Run as the console operator. Only install the dormant TechShift updater.
# Reviewed against AngeliqueDawnbringer/techshiftab 715a75a723c259d9d866377ec41d81a2a309106b1766bf5345231d48443e4bd5
set +x
set -euo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
die() { echo "$*" >&2; exit 1; }
(( EUID != 0 )) || die "Run as your normal user. Installation requests sudo."
[[ $# -le 1 || ( $# == 2 && $1 == --der ) ]] || die 'Usage: bash install-techshift-web.sh [public.pem|--verify-only|--der BASE64]'
for tool in git openssl sha256sum; do command -v "$tool" >/dev/null || die "Missing $tool"; done
work=$(mktemp -d /tmp/techshift-web.XXXXXXXX)
trap 'rm -rf -- "$work"' EXIT
key=${1:-}
if [[ $key == --der ]]; then
    [[ ${2:-} =~ ^[A-Za-z0-9+/]{59}=$ ]] || die 'Invalid public key'
    key="$work/public.pem"
    printf '%s' "$2" | base64 -d | openssl pkey -pubin -inform DER -out "$key"
fi
if [[ $key != --verify-only ]]; then
    command -v sudo >/dev/null || die 'sudo required'
    [[ -n $key ]] || read -r -p 'Path to trusted TechShift Ed25519 PUBLIC key (PEM): ' key </dev/tty
    [[ -f $key && -r $key ]] || die 'A readable public key is required.'
    key=$(realpath -- "$key")
    openssl pkey -pubin -in "$key" -text -noout | grep -qi 'ED25519 Public-Key' || die 'Expected an Ed25519 public key.'
    openssl pkey -pubin -in "$key" -outform DER | openssl dgst -sha256
    read -r -p 'Matches the independently verified TechShift signing key fingerprint? [yes/no] ' answer </dev/tty
    [[ $answer == yes ]] || die 'Cancelled.'
fi
cd "$work"
mkdir deploy stack
cat >SHA256SUMS <<'PINS'
84d4e0a6a731acfbd38217a9723a98b81e1dd4248f0e1d1edeac8b43d1e60407  deploy/data.yaml
ff804cf1300d7a4c7eb581b480445dfcae0ab131164f4b7211a499ebb5bd20d8  deploy/install-updater.sh
9da74e1d0c93c85184858dcaff1b3a68ac534d17e409c6472bcb7a93bf33ccaa  deploy/settings.json
bec0e8eb987f183a29cd8cfa3b489bfc25b1b74a6556c7abcaf279d66726467c  deploy/site.py
c74f8c82429e61afdf74854be56e61291ab095adc704e180b77bcb75d0e947a1  deploy/slot.yaml
3be66f18cfcc45d4bf8ad964580e026377e117bec555de716e40514f956d1417  deploy/techshift-web-production.service
b4029348b9bfa84624c03d0fc316980fce4e65a4f7f68959c077243da27d3f0a  deploy/techshift-web-production.timer
ff8c5945d3bf1df4e1ba2a90496976629a12d99d0f62cf6c2eb0bed2d75d7531  stack/feed.sql
780378494aa4e493e0d8c289f70847555f7900ffa252453e22da5ad16ea994b0  stack/init.sh
ecf715d9e3676718b55cb0c2192f265e5036d660d64331e512fa3854a856de0d  stack/media.sql
22e432c5d929c442f9f033c7567149fbd076af81213af950f20443ef76d928c9  stack/schema.sql
PINS
clone=(git clone --quiet --filter=blob:none --depth 1 --no-checkout --single-branch --branch main)
url=https://github.com/AngeliqueDawnbringer/techshiftab.git
if [[ ${TS_GIT_SSH:-0} == 1 ]]; then
    export GIT_TERMINAL_PROMPT=0 GIT_SSH_COMMAND='ssh -o StrictHostKeyChecking=yes -o BatchMode=yes'
    url=git@github.com:AngeliqueDawnbringer/techshiftab.git
else
    echo 'GitHub HTTPS requires read access to techshiftab. If prompted use your GitHub username and a read-only token.'
    export GIT_CONFIG_COUNT=2 GIT_CONFIG_KEY_0=credential.helper GIT_CONFIG_VALUE_0=''
    export GIT_CONFIG_KEY_1=credential.helper GIT_CONFIG_VALUE_1="cache --socket=$work/auth.sock --timeout=180"
    trap '[[ ! -S "$work/auth.sock" ]] || git credential-cache --socket="$work/auth.sock" exit || true; rm -rf -- "$work"' EXIT
fi
"${clone[@]}" "$url" src
while read -r digest file; do
    git -C src show "HEAD:$file" > "$file" </dev/null
done < SHA256SUMS
sha256sum --strict -c SHA256SUMS
if [[ $key == --verify-only ]]; then echo 'Verified. Nothing installed.'; exit 0; fi
sudo -- /bin/bash deploy/install-updater.sh "$key"
