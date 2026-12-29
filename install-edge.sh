#!/bin/bash
# First Edge installation, signed private release, owner-managed handover.
set +x
set -euo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C.UTF-8
die() { echo "HOLD: $*" >&2; exit 1; }
if (( EUID != 0 )); then exec sudo -- /bin/bash "$0" "$@"; fi
[[ $# == 2 && $1 == --der ]] || die 'Use sudo bash install-edge.sh --der "$K" with the reviewed Edge public key.'
[[ $2 =~ ^MCowBQYDK2VwAyEA[A-Za-z0-9+/]{43}=$ ]] || die 'Expected a Base64 Ed25519 public key.'
for tool in docker curl openssl python3 flock; do command -v "$tool" >/dev/null || die "Missing $tool"; done
[[ $(uname -m) == x86_64 && -e /etc/debian_version ]] || die 'Requires amd64 Debian.'
unset DOCKER_CONTEXT DOCKER_TLS_VERIFY DOCKER_CERT_PATH DOCKER_AUTH_CONFIG
unset HTTP_PROXY HTTPS_PROXY ALL_PROXY NO_PROXY http_proxy https_proxy all_proxy no_proxy SSLKEYLOGFILE CURL_CA_BUNDLE SSL_CERT_FILE SSL_CERT_DIR OPENSSL_CONF OPENSSL_MODULES
work=$(mktemp -d /run/dawn-edge-bootstrap.XXXXXXXX)
trap 'rm -rf -- "$work"' EXIT
cd "$work"
export DOCKER_CONFIG="$work" DOCKER_HOST=unix:///var/run/docker.sock
docker compose version
v=$(docker version -f '{{.Server.Version}}')
[[ $v =~ ^[0-9]+\. && ${v%%.*} -ge 26 ]] || die 'Requires Docker Engine 26+.'
printf '%s' "$2" | base64 -d | openssl pkey -pubin -inform DER -out public.pem
openssl pkey -pubin -in public.pem -outform DER | openssl dgst -sha256
read -r -p 'Matches independently approved Edge public fingerprint? [yes/no] ' answer </dev/tty
[[ $answer == yes ]] || die 'Cancelled.'
read -r -p 'GitHub username [AngeliqueDawnbringer]: ' username </dev/tty
username=${username:-AngeliqueDawnbringer}
[[ $username =~ ^[a-zA-Z0-9-]+$ ]] || die 'Invalid username.'
read -r -s -p 'Classic PAT for GHCR (read:packages): ' pat </dev/tty
echo
[[ -n $pat && $pat != github_pat_* ]] || die 'Use a classic package pull token.'
printf '%s\n' "$pat" | docker login ghcr.io -u "$username" --password-stdin
unset pat
# Prefer the normal channel. An explicitly reviewed immutable release digest
# can be supplied interactively while the channel pointer is not commissioned.
read -r -p 'Reviewed carrier digest [production]: ' digest </dev/tty
prefix=ghcr.io/angeliquedawnbringer/dawn-edge-release
if [[ -z $digest ]]; then carrier="$prefix:production"
else [[ $digest =~ ^sha256:[a-f0-9]{64}$ ]] || die 'Invalid immutable digest.'; carrier="$prefix@$digest"; fi
docker pull "$carrier" || die 'No signed Edge carrier available; nothing installed.'
docker image inspect "$carrier" > carrier.json
# Existing exact public internal helper; never execute downloaded bytes first.
curl -qfsS --proto '=https' --tlsv1.2 --max-redirs 0 --connect-timeout 10 --max-time 30 --max-filesize 16384 \
    -o install-edge.py https://raw.githubusercontent.com/AngeliqueDawnbringer/install-scripts/fb5ea8e04391f2dcaf5ddb98c31f2d3b86f27e132571a484169e13631d21ba7f/install-edge.py
echo 'b4c9bbe407943b5c2b144378811eb28394b6699d0584bbd72150ac0e748afba0  install-edge.py' | sha256sum --strict -c -
# The embedded verifier is public-safe: no route data, keys or private package.
cat > bootstrap.py <<'PY'
import base64,datetime,hashlib,json,os,re,stat,subprocess,sys,time
from pathlib import Path
PREFIX='ghcr.io/angeliquedawnbringer/dawn-edge-release'
REPO='AngeliqueDawnbringer/dawnbringer-edge'
BASE='docker.io/library/debian:trixie-slim@sha256:faa19aad47c2bab02ff384beff2e98af8a452d6a089015a639b502e123d48979'
NAMES=['dawn-edge','dawn-edge-acme']
HOLDS=['production-cutover','certificate-handoff','admin-retirement','openvas-retirement','blocking-mode']
FIELDS={'evidence','bases','environment','version','names','site','branch','repo','sha','run','attempt','time','images','image_ids','scope','action_holds'}
SCOPE='signed-detection-only-artifact'
ETC=Path('/etc/dawn-edge')
# Independent reviewed private byte identity. Update only by ordinary reviewed
# public source change; a signed but unreviewed archive is not executable.
ARCHIVE_PIN='235fe8325cca1756eaca48409602dff49ca92e417bbdca484a42c4df0990e394'
HELPER_PIN='b4c9bbe407943b5c2b144378811eb28394b6699d0584bbd72150ac0e748afba0'
ENV={'PATH':'/usr/bin:/bin:/usr/sbin:/sbin','HOME':'/root','LANG':'C.UTF-8'}
class Hold(ValueError): pass
def need(ok):
    if not ok: raise Hold('Exact signed release, package or local approval prerequisite failed')
def sha(b):return hashlib.sha256(b).hexdigest()
def hexid(v,n=64):return type(v) is str and bool(re.fullmatch('[a-f0-9]{%s}'%n,v)) and bool(v.strip('0'))
def digest(v):return type(v) is str and v.startswith('sha256:') and hexid(v[7:])
def strict(raw):
    def pairs(items):
        need(len(dict(items))==len(items));return dict(items)
    def invalid(_):raise Hold('Invalid JSON number')
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=invalid)
def canonical(v):return json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode()
def decode(labels,name,maximum):
    value=labels.get(name);need(type(value) is str and 0<len(value)<=4*((maximum+2)//3))
    raw=base64.b64decode(value,validate=True)
    need(0<len(raw)<=maximum and base64.b64encode(raw).decode()==value);return raw
def validate_carrier(raw,now):
    v=strict(raw)
    need(type(v) is dict and set(v)==FIELDS and canonical(v)==raw and
         (v['repo'],v['site'],v['branch'],v['environment'],v['scope'],v['action_holds'],v['names'],v['bases'])==
         (REPO,'dawnbringer-edge','staging','production',SCOPE,HOLDS,NAMES,[BASE,BASE]))
    need(hexid(v['sha'],40) or hexid(v['sha']))
    need(hexid(v['evidence']) and all(type(v[k]) is int and v[k]>0 for k in ('run','attempt','time')) and -300<=now-v['time']<=604800)
    need(type(v['version']) is str and re.fullmatch(r'[0-9]{4}\.[0-9]{2}\.[0-9]{2}-[0-9]{3,}\.[1-9][0-9]*',v['version']))
    day,serial=v['version'].split('-');number,attempt=serial.split('.')
    need(int(number)>0 and int(attempt)==v['attempt'] and day==datetime.datetime.fromtimestamp(v['time'],datetime.timezone.utc).strftime('%Y.%m.%d'))
    for k in ('images','image_ids'):
        need(type(v[k]) is list and len(v[k])==2 and all(digest(x) for x in v[k]) and len(set(v[k]))==2)
    return v
def verify_carrier(obj,requested,key,now,verify,bundle_check):
    need(type(obj) is list and len(obj)==1 and type(obj[0]) is dict)
    row=obj[0];refs=row.get('RepoDigests')
    need(type(refs) is list and all(type(x) is str for x in refs) and len(set(refs))==len(refs))
    own=[x for x in refs if x.startswith(PREFIX+'@')]
    need(len(own)==1 and digest(own[0].split('@',1)[1]) and (requested==PREFIX+':production' or requested==own[0]))
    labels=row['Config']['Labels'];need(type(labels) is dict)
    raw=decode(labels,'net.dawn.release',65536);sig=decode(labels,'net.dawn.signature',64);need(len(sig)==64)
    need(verify(raw,sig,key) is True) # before any archive decode or extraction
    v=validate_carrier(raw,now)
    richraw=decode(labels,'net.dawn.evidence',262144)
    need(sha(richraw)==v['evidence'])
    rich=strict(richraw);need(type(rich) is dict and canonical(rich)==richraw)
    need(all(rich.get(k)==v[k] for k in ('repo','branch','environment','version','sha','run','attempt','time','scope')) and rich.get('holds')==HOLDS)
    roles=rich.get('roles');need(type(roles) is dict and set(roles)=={'gateway','acme'})
    for i,role in enumerate(('gateway','acme')):
        r=roles[role];need(type(r) is dict and r.get('package')==NAMES[i] and r.get('manifest_digest')==v['images'][i] and r.get('config_id')==v['image_ids'][i])
    evidence=rich.get('evidence');need(type(evidence) is dict and evidence.get('installer_archive_sha256')==ARCHIVE_PIN)
    # Exact current signed risk scope: never infer a fresh seven-day window
    # from carrier creation. This reviewed cutoff cannot be extended by a
    # later signed carrier without another reviewed source decision.
    expires=evidence.get('risk_expires_at')
    need(type(expires) is int and v['time']<expires<=1799110882 and now<expires)
    archive=decode(labels,'net.dawn.installer',4*1024*1024)
    need(sha(archive)==ARCHIVE_PIN);bundle_check(archive,ARCHIVE_PIN)
    return own[0],v,archive
def approved_path(path,dir=False):
    st=path.lstat();need(path.is_absolute() and path.resolve(strict=True)==path and st.st_uid==0 and not st.st_mode&0o077 and (stat.S_ISDIR(st.st_mode) if dir else stat.S_ISREG(st.st_mode) and st.st_nlink==1))
    for p in (path,*path.parents):
        s=p.lstat();need(s.st_uid==0 and not s.st_mode&0o022 and not p.is_symlink() and (p==path or stat.S_ISDIR(s.st_mode)) and not any(x in ('system.posix_acl_access','system.posix_acl_default','security.capability') for x in os.listxattr(p,follow_symlinks=False)))
    return st
def private_read(path,limit):
    st=approved_path(path);need(0<st.st_size<=limit)
    with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW),'rb') as f:
        opened=os.fstat(f.fileno());raw=f.read(limit+1);closed=os.fstat(f.fileno())
    identity=lambda s:(s.st_ino,s.st_dev,s.st_mode,s.st_uid,s.st_gid,s.st_size,s.st_mtime_ns,s.st_ctime_ns,s.st_nlink)
    need(identity(st)==identity(opened)==identity(closed)==identity(path.lstat()) and len(raw)==st.st_size);return raw
def put_same(path,raw):
    if path.exists() or path.is_symlink():need(private_read(path,len(raw))==raw);return
    with os.fdopen(os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),'wb') as f:
        f.write(raw);f.flush();os.fsync(f.fileno())
    need(private_read(path,len(raw))==raw)
def auth(raw):
    cfg=strict(raw);need(type(cfg) is dict and set(cfg)=={'auths'} and type(cfg['auths']) is dict and set(cfg['auths'])=={'ghcr.io'})
    a=cfg['auths']['ghcr.io'];need(type(a) is dict and set(a)=={'auth'} and type(a['auth']) is str and bool(a['auth']))
def seed(carrier,v,key,approved):
    return {'schema':'edge-commission-seed-v1','carrier':carrier,'public_key':str(ETC/'public.pem'),'public_key_sha256':sha(key),'bases':v['bases'],'revision':v['sha'],'evidence_sha256':v['evidence'],'private_inputs':str(ETC/'private-inputs-approved.json') if approved else None,'private_inputs_sha256':approved or None,'allow_start':bool(approved)}
def main(requested,approved):
    helper=Path('install-edge.py').read_bytes();need(sha(helper)==HELPER_PIN)
    namespace={'__name__':'edge_public_bundle_verifier'};exec(compile(helper,'install-edge.py','exec'),namespace)
    key=Path('public.pem').read_bytes();need(0<len(key)<=4096)
    def verify(raw,sig,key):
        Path('message').write_bytes(raw);Path('signature').write_bytes(sig)
        return subprocess.run(['/usr/bin/openssl','pkeyutl','-verify','-rawin','-pubin','-inkey','public.pem','-in','message','-sigfile','signature'],env=ENV,timeout=10,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode==0
    data=Path('carrier.json').read_bytes();need(0<len(data)<=8*1024*1024)
    ref,v,archive=verify_carrier(strict(data),requested,key,int(time.time()),verify,namespace['verified_bundle'])
    config=Path('config.json').read_bytes();need(0<len(config)<=65536);auth(config)
    if approved:
        need(hexid(approved) and sha(private_read(ETC/'private-inputs-approved.json',2097152))==approved)
    # No persistent files before full signed and private-package byte verification.
    if not ETC.exists(): ETC.mkdir(mode=0o700)
    approved_path(ETC,True)
    for name in ('cli-plugins','config.json.bak'):
        need(not (ETC/name).exists() and not (ETC/name).is_symlink())
    put_same(ETC/'public.pem',key);put_same(ETC/'config.json',config)
    content=canonical(seed(ref,v,key,approved))+b'\n'
    seedpath=ETC/('seed-'+sha(content)+'.json');put_same(seedpath,content)
    Path('private.tar.gz').write_bytes(archive);Path('seed-path').write_text(str(seedpath))
    print('Verified signed Edge release '+v['version'])
if __name__=='__main__':
    try: main(*sys.argv[1:])
    except Exception:raise SystemExit('HOLD: exact signed release, private archive or commissioning prerequisite failed') from None
PY
read -r -p 'Independently approved private-input SHA256 [blank to prepare review only]: ' approved </dev/tty
[[ -z $approved || $approved =~ ^[a-f0-9]{64}$ ]] || die 'Invalid approved manifest digest.'
/usr/bin/python3 -I -B bootstrap.py "$carrier" "$approved"
seed=$(cat seed-path)
pin=$(sha256sum private.tar.gz);pin=${pin%% *}
# Check first; the private adapter deliberately holds for independent private
# input approval when absent. Never infer approval from a measured SHA.
if ! /usr/bin/python3 -I -B install-edge.py check "$work/private.tar.gz" "$pin" "$seed"; then
    die 'Preflight held. Do not stop or change the incumbent service.'
fi
[[ -n $approved ]] || die 'Private input approval still required.'
echo 'Preflight passed. If you choose to proceed, manually stop the incumbent now in another terminal. This installer never stops it.'
read -r -p 'Existing owner-approved fresh Edge start, ports free? Type START: ' answer </dev/tty
[[ $answer == START ]] || die 'Cancelled; no Edge start.'
# Recheck the exact same signed release against the current clock immediately
# before entering the private installer. Never start under expired admission.
# Any hold after the owner's manual stop requires their manual rollback.
/usr/bin/python3 -I -B bootstrap.py "$carrier" "$approved"
[[ $(cat seed-path) == "$seed" ]] || die 'Exact checked seed changed.'
/usr/bin/python3 -I -B install-edge.py install "$work/private.tar.gz" "$pin" "$seed"
