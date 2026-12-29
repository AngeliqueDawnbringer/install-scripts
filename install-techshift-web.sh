#!/bin/bash
# TechShift first installation. Only the private GHCR release is needed.
set +x
set -euo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
die() { echo "$*" >&2; exit 1; }
if (( EUID != 0 )); then exec sudo -- /bin/bash "$0" "$@"; fi
[[ $# == 2 && $1 == --der ]] || die 'Use bash ts.sh --der "$K" with the WSL public key.'
[[ $2 =~ ^MCowBQYDK2VwAyEA[A-Za-z0-9+/]{43}=$ ]] || die 'Expected a Base64 Ed25519 public key from WSL.'
etc=/etc/techshift-web-production
for path in "$etc" /opt/techshift-web-production /var/lib/techshift-web-production /etc/systemd/system/techshift-web-production.{service,timer}; do
    [[ ! -e $path && ! -L $path ]] || die "Existing installation at $path. Stop for review."
done
for tool in docker curl nginx openssl python3 systemctl; do command -v "$tool" >/dev/null || die "Missing $tool"; done
[[ $(uname -m) == x86_64 ]] || die 'Requires amd64'
python3 -I -c 'import sys; sys.exit(sys.version_info < (3,10))' || die 'Requires Python 3.10+'
work=$(mktemp -d /run/techshift-install.XXXXXXXX)
trap 'rm -rf -- "$work"' EXIT
cd "$work"
unset DOCKER_CONTEXT DOCKER_TLS_VERIFY DOCKER_CERT_PATH DOCKER_AUTH_CONFIG
export DOCKER_CONFIG="$work" DOCKER_HOST=unix:///var/run/docker.sock
docker compose version
v=$(docker version -f '{{.Server.Version}}')
echo "Docker Engine $v"
[[ ${v%%.*} -ge 26 ]] || { echo 'Requires Docker Engine 26 or newer'; exit 1; }
if [[ ${v%%.*} -lt 28 ]]; then
    echo 'Docker <28: verify same-L2 isolation before prepare. Installation does not publish ports.'
fi
docker compose up --help | grep -F -- '--wait-timeout' >/dev/null || { echo 'Compose must support --wait-timeout'; exit 1; }
printf '%s' "$2" | base64 -d | openssl pkey -pubin -inform DER -out public.pem
openssl pkey -pubin -in public.pem -outform DER | openssl dgst -sha256
read -r -p 'Matches TechShift public fingerprint in WSL? [yes/no] ' answer </dev/tty
[[ $answer == yes ]] || die 'Cancelled.'
read -r -p 'GitHub username [AngeliqueDawnbringer]: ' username </dev/tty
username=${username:-AngeliqueDawnbringer}
[[ $username =~ ^[a-zA-Z0-9-]+$ ]] || die 'Invalid username'
read -r -s -p 'Classic PAT for GHCR (read:packages): ' pat </dev/tty
echo
[[ -n $pat && $pat != github_pat_* ]] || die 'Use a classic package pull token.'
printf '%s\n' "$pat" | docker login ghcr.io -u "$username" --password-stdin
unset pat
channel=ghcr.io/angeliquedawnbringer/techshift-web-release:production
docker pull "$channel" || die 'Check package access and the signed Drone1 release. No updater installed.'
docker image inspect --format '{{json .Config.Labels}}' "$channel" >labels.json
python3 -I - <<'PY'
import base64,gzip,hashlib,io,json,re,subprocess,time
from pathlib import Path

def check(ok, reason):
    if not ok:
        raise SystemExit(reason)

labels=json.loads(Path('labels.json').read_bytes())
def decode(label):
    check(label in labels, 'Missing '+label+'. Publish a current TechShift release on Drone1.')
    return base64.b64decode(labels[label],validate=True)

data=decode('net.dawn.release')
Path('message').write_bytes(data)
Path('signature').write_bytes(decode('net.dawn.signature'))
subprocess.run(['openssl','pkeyutl','-verify','-rawin','-pubin','-inkey','public.pem',
                '-in','message','-sigfile','signature'],check=True)
v=json.loads(data)
check([v.get(k) for k in ('repo','site','branch','environment','names')]==
      ['AngeliqueDawnbringer/techshiftab','techshift.eu','staging','production',
       ['techshift-web','techshift-web-publisher']], 'Wrong release scope')
check(-300<=time.time()-v['time']<=604800,'Stale release or incorrect clock')
check(re.fullmatch('[0-9a-f]{40}([0-9a-f]{24})?',v['sha']),'Invalid revision')
bundle=decode('eu.techshift.updater')
check(len(bundle)<=32768 and hashlib.sha256(bundle).hexdigest()==v.get('updater'),'Updater digest mismatch')
with gzip.GzipFile(fileobj=io.BytesIO(bundle)) as f:
    raw=f.read(262145)
check(len(raw)<=262144,'Oversized updater')
files=json.loads(raw)
paths=set("""
deploy/data.yaml
deploy/install-updater.sh
deploy/settings.json
deploy/site.py
deploy/slot.yaml
deploy/techshift-web-production.service
deploy/techshift-web-production.timer
stack/feed.sql
stack/init.sh
stack/media.sql
stack/schema.sql
""".split())
check(isinstance(files,dict) and set(files)==paths,'Unexpected updater files')
for name in paths:
    path=Path(name)
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(files[name].encode())
print('Verified TechShift updater from',v['sha'])
PY
# Select one of two separately reviewed exact updater byte identities.
# The other ten payload pins are unchanged. This is first-install only.
site_pin=$(sha256sum -- deploy/site.py)
case "$site_pin" in
    'bec0e8eb987f183a29cd8cfa3b489bfc25b1b74a6556c7abcaf279d66726467c  deploy/site.py'|'a2a36a34d1a811c9d7e62def536ee244b4b048d64d791b9ba35ac934c8b6844d  deploy/site.py') ;;
    *) die 'Unreviewed TechShift updater identity.' ;;
esac
{
cat <<'PINS'
84d4e0a6a731acfbd38217a9723a98b81e1dd4248f0e1d1edeac8b43d1e60407  deploy/data.yaml
c7d6ef75f94f55930bb68a436e5b425e792d9a045a6ca88d11be05dc2b09a2f3  deploy/install-updater.sh
9da74e1d0c93c85184858dcaff1b3a68ac534d17e409c6472bcb7a93bf33ccaa  deploy/settings.json
c74f8c82429e61afdf74854be56e61291ab095adc704e180b77bcb75d0e947a1  deploy/slot.yaml
3be66f18cfcc45d4bf8ad964580e026377e117bec555de716e40514f956d1417  deploy/techshift-web-production.service
b4029348b9bfa84624c03d0fc316980fce4e65a4f7f68959c077243da27d3f0a  deploy/techshift-web-production.timer
ff8c5945d3bf1df4e1ba2a90496976629a12d99d0f62cf6c2eb0bed2d75d7531  stack/feed.sql
780378494aa4e493e0d8c289f70847555f7900ffa252453e22da5ad16ea994b0  stack/init.sh
ecf715d9e3676718b55cb0c2192f265e5036d660d64331e512fa3854a856de0d  stack/media.sql
22e432c5d929c442f9f033c7567149fbd076af81213af950f20443ef76d928c9  stack/schema.sql
PINS
printf '%s\n' "$site_pin"
} | sha256sum --strict -c -
python3 -I - <<'PYCONFIG'
import json
from pathlib import Path
if not json.loads(Path('config.json').read_bytes()).get('auths',{}).get('ghcr.io',{}).get('auth'):
    raise SystemExit('Missing dedicated GHCR credential. Check Docker credential helper configuration.')
PYCONFIG
/bin/bash deploy/install-updater.sh "$work/public.pem"
install -m 600 config.json "$etc/config.json"
echo 'GHCR pull credentials installed for TechShift only. Next step is updater check.'
