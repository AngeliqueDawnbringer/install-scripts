#!/bin/bash
# TechShift first installation. Only the private GHCR release is needed.
set +x
set -euo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
die() { echo "$*" >&2; exit 1; }
if (( EUID != 0 )); then exec sudo -- /bin/bash "$0" "$@"; fi
if [[ $# == 1 && $1 == --upgrade ]]; then
    exec /usr/bin/python3 -I - <<'PYUPGRADE'

"""Owner-invoked exact signed TechShift controller-only migration.
No container create/start/stop/tag; no NGINX/systemd mutation or new credentials.
"""
import base64,fcntl,gzip,hashlib,io,json,os,pathlib,re,stat,subprocess,tempfile,time,types
P=pathlib.Path
BASE=P('/opt/techshift-web-production'); D=P('/var/lib/techshift-web-production'); ETC=P('/etc/techshift-web-production')
UNIT=P('/etc/systemd/system')
EDGE_SOURCE_BASE=P('/opt/dawn-edge-production')
EDGE_CARRIER='sha256:4ae4ebd633b6eba146673062d48fd8cb763d891684f1d7884c90c47a2c33a58c'
EDGE_ARCHIVE='519aadf6944b0e5494393e9b865cad824caeed758df05aef034310d7a314c854'
EDGE_MANIFEST='a6750d4c4fcf2da385105e28101520bca948a3718e7df0e96640b4f5d4384632'
EDGE_UPDATER='2e7f99e54d6019fa24e0656a2bb47384d2c9ac538950b8666e3ed8656e819505'
EDGE_SOURCE_FILES=frozenset(['dawn-edge-production.service', 'dawn-edge-production.timer', 'edge/controller.py', 'edge/decisions.json', 'edge/ownership.json', 'edge/release.py', 'edge/retired.json', 'edge/runtime.py', 'edge/sites.py', 'edge/transaction.py', 'install-edge.py', 'install_integration.py', 'route-nginx.conf', 'route_authority.py', 'route_handoff.py', 'route_local.py', 'route_runtime.py', 'route_store.py', 'update.py', 'update_contract.py'])
REPO='AngeliqueDawnbringer/techshiftab'; CHANNEL='ghcr.io/angeliquedawnbringer/techshift-web-release:production'
CARRIER=CHANNEL.rsplit(':',1)[0]
OLD='bec0e8eb987f183a29cd8cfa3b489bfc25b1b74a6556c7abcaf279d66726467c'
NAMING='a2a36a34d1a811c9d7e62def536ee244b4b048d64d791b9ba35ac934c8b6844d'
NEW='b6b110d04807b7945848fcf0656747adbd0d6f4eb9e22ed296793812930ae6e4'
PINS={
'deploy/data.yaml':'84d4e0a6a731acfbd38217a9723a98b81e1dd4248f0e1d1edeac8b43d1e60407',
'deploy/install-updater.sh':'c7d6ef75f94f55930bb68a436e5b425e792d9a045a6ca88d11be05dc2b09a2f3',
'deploy/settings.json':'9da74e1d0c93c85184858dcaff1b3a68ac534d17e409c6472bcb7a93bf33ccaa',
'deploy/slot.yaml':'c74f8c82429e61afdf74854be56e61291ab095adc704e180b77bcb75d0e947a1',
'deploy/techshift-web-production.service':'3be66f18cfcc45d4bf8ad964580e026377e117bec555de716e40514f956d1417',
'deploy/techshift-web-production.timer':'b4029348b9bfa84624c03d0fc316980fce4e65a4f7f68959c077243da27d3f0a',
'stack/feed.sql':'ff8c5945d3bf1df4e1ba2a90496976629a12d99d0f62cf6c2eb0bed2d75d7531',
'stack/init.sh':'780378494aa4e493e0d8c289f70847555f7900ffa252453e22da5ad16ea994b0',
'stack/media.sql':'ecf715d9e3676718b55cb0c2192f265e5036d660d64331e512fa3854a856de0d',
'stack/schema.sql':'22e432c5d929c442f9f033c7567149fbd076af81213af950f20443ef76d928c9'}
ENV={'PATH':'/usr/bin:/bin:/usr/sbin:/sbin','HOME':'/root','LANG':'C.UTF-8','DOCKER_CONFIG':str(ETC),'DOCKER_HOST':'unix:///var/run/docker.sock'}
def need(ok):
    if not ok:raise ValueError('exact existing TechShift updater migration proof unavailable')
def sha(b):return hashlib.sha256(b).hexdigest()
def digest(s):return type(s) is str and bool(re.fullmatch(r'(?!0+$)[a-f0-9]{64}',s))
def image(s):return type(s) is str and s.startswith('sha256:') and digest(s[7:])
def unique(pairs):
    out={}
    for k,v in pairs:
        need(k not in out);out[k]=v
    return out
def parse(raw):
    return json.loads(raw,object_pairs_hook=unique,parse_constant=lambda _:(_ for _ in ()).throw(ValueError('nonfinite number')))
def oid(st):return (st.st_dev,st.st_ino,st.st_uid,st.st_gid,st.st_mode,st.st_nlink)
def credential_identity(st):return oid(st)+(st.st_size,st.st_mtime_ns,st.st_ctime_ns)
def ancestor(path):
    need(path.is_absolute() and path.resolve(strict=True)==path)
    for p in (path,*path.parents):
        st=p.lstat();need(stat.S_ISDIR(st.st_mode) and st.st_uid==0 and not st.st_mode&0o022)
def read(path,cap,mode=None):
    ancestor(path.parent);st=path.lstat()
    need(stat.S_ISREG(st.st_mode) and st.st_uid==0 and st.st_nlink==1 and not st.st_mode&0o022 and 0<st.st_size<=cap and (mode is None or stat.S_IMODE(st.st_mode)==mode))
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
    with os.fdopen(fd,'rb') as f:
        need(oid(os.fstat(f.fileno()))==oid(st));raw=f.read(cap+1)
        need(len(raw)==st.st_size and oid(os.fstat(f.fileno()))==oid(path.lstat()) and os.fstat(f.fileno()).st_mtime_ns==st.st_mtime_ns)
    return raw
def run(args,timeout=60,cap=1048576):
    p=subprocess.run(args,env=ENV,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout)
    need(p.returncode==0 and len(p.stdout)<=cap and len(p.stderr)<=cap)
    return p.stdout
def verify_signature(payload,sig,key):
    need(0<len(payload)<=32768 and len(sig)==64 and 0<len(key)<=1024)
    with tempfile.TemporaryDirectory(prefix='techshift-upgrade-',dir='/run') as td:
        root=P(td)
        for n,b in [('key',key),('payload',payload),('signature',sig)]:
            (root/n).write_bytes(b)
        der=run(['/usr/bin/openssl','pkey','-pubin','-in',str(root/'key'),'-outform','DER'])
        need(len(der)==44 and der[:12]==bytes.fromhex('302a300506032b6570032100'))
        run(['/usr/bin/openssl','pkeyutl','-verify','-rawin','-pubin','-inkey',str(root/'key'),'-in',str(root/'payload'),'-sigfile',str(root/'signature')])
def order(v):
    need(type(v) is list and len(v)==2 and all(type(x) is int and x>0 for x in v));return v
def signed_bundle(labels,key,previous,now,verify=verify_signature):
    need(type(labels) is dict and labels.get('org.opencontainers.image.source')=='https://github.com/'+REPO)
    def decode(name,cap):
        v=labels.get(name);need(type(v) is str and 0<len(v)<=4*((cap+2)//3));b=base64.b64decode(v,validate=True);need(0<len(b)<=cap);return b
    payload=decode('net.dawn.release',32768);sig=decode('net.dawn.signature',64);verify(payload,sig,key)
    v=parse(payload);need(type(v) is dict and [v.get(k) for k in ('repo','site','branch','environment','names')]==[REPO,'techshift.eu','staging','production',['techshift-web','techshift-web-publisher']])
    need(type(v.get('sha')) is str and bool(re.fullmatch(r'(?!0+$)[0-9a-f]{40}(?:[0-9a-f]{24})?',v['sha'])))
    current=order([v.get('run'),v.get('attempt')]);need(current>=order(previous) and type(v.get('time')) is int and -300<=now-v['time']<=604800)
    version=v.get('version');need(type(version) is str and bool(re.fullmatch(r'[0-9]{4}\.[0-9]{2}\.[0-9]{2}-[0-9]{3,}\.[1-9][0-9]*',version)) and int(version.rsplit('.',1)[1])==current[1])
    images=v.get('images');need(type(images) is list and len(images)==2 and all(image(x) for x in images+[v.get('cache')]) and len(set(images+[v['cache']]))==3)
    bundle=decode('eu.techshift.updater',32768);need(digest(v.get('updater')) and sha(bundle)==v['updater'])
    with gzip.GzipFile(fileobj=io.BytesIO(bundle)) as f:raw=f.read(262145)
    need(0<len(raw)<=262144);files=parse(raw);need(type(files) is dict and set(files)==set(PINS)|{'deploy/site.py'})
    need(all(type(b) is str for b in files.values()))
    files={k:b.encode() for k,b in files.items()};need(all(sha(files[k])==h for k,h in PINS.items()) and sha(files['deploy/site.py'])==NEW)
    return v,files['deploy/site.py']
def installed():
    values={}
    for name,pin in PINS.items():
        name=P(name).name
        if name=='install-updater.sh':continue
        path=(UNIT if name.endswith(('.service','.timer')) else BASE)/name
        data=read(path,262144,0o755 if name=='init.sh' else 0o644)
        need(sha(data)==pin);values[path]=data
    site=BASE/'site.py';values[site]=read(site,262144,0o644);need(sha(values[site]) in (OLD,NAMING,NEW))
    for path,cap,mode in ((D/'state.json',262144,0o600),(ETC/'route.conf',32768,0o644),(ETC/'public.pem',1024,None)):
        values[path]=read(path,cap,mode)
    # Check existing credential metadata only; never read or export its value.
    path=ETC/'config.json';ancestor(path.parent);st=path.lstat()
    need(stat.S_ISREG(st.st_mode) and st.st_uid==0 and st.st_nlink==1 and stat.S_IMODE(st.st_mode)==0o600 and 0<st.st_size<=65536)
    return values,credential_identity(st)
def edge_source():
    # This one-time owner migration is pinned to the exact independently
    # verified source-only Edge #22 installation, not merely an old gateway.
    # The permanent app controller remains compatible with later signed Edge
    # source releases; the actual stable typed route proof remains mandatory.
    raw=read(EDGE_SOURCE_BASE/'source-manifest.json',262144,0o600)
    need(sha(raw)==EDGE_MANIFEST)
    m=parse(raw)
    need(type(m) is dict and set(m)=={'schema','archive_sha256','source_carrier','files'} and m['schema']=='edge-installed-updater-v1' and m['archive_sha256']==EDGE_ARCHIVE and m['source_carrier']==EDGE_CARRIER)
    files=m['files'];need(type(files) is dict and set(files)==EDGE_SOURCE_FILES and files['update.py']==EDGE_UPDATER and all(digest(x) for x in files.values()))
    need(all(sha(read(EDGE_SOURCE_BASE/name,1048576))==files[name] for name in sorted(EDGE_SOURCE_FILES)))
    need(read(EDGE_SOURCE_BASE/'source-manifest.json',262144,0o600)==raw)
    return raw
def state_from(raw):
    s=parse(raw);need(type(s) is dict and 'pending' not in s and 'route_handoff' not in s and s.get('hold') is False)
    active=s.get('active');previous=s.get('previous');need(active in ('blue','green') and previous in (None,'blue','green') and previous!=active)
    slots=s.get('slots');need(type(slots) is dict and set(slots)==({active} if previous is None else {active,previous}))
    o=order(s.get('order'))
    for v in slots.values():
        need(type(v) is dict and type(v.get('sha')) is str and bool(re.fullmatch(r'(?!0+$)[0-9a-f]{40}(?:[0-9a-f]{24})?',v['sha'])) and order([v.get('run'),v.get('attempt')])<=o and [v.get(k) for k in ('repo','site','branch','environment','names')]==[REPO,'techshift.eu','staging','production',['techshift-web','techshift-web-publisher']])
        imgs=v.get('images');need(type(imgs) is list and len(imgs)==2 and all(image(x) for x in imgs+[v.get('cache')]) and len(set(imgs+[v['cache']]))==3)
    return s
def carrier_read():
    obj=parse(run(['/usr/bin/docker','image','inspect',CHANNEL]));need(type(obj) is list and len(obj)==1)
    row=obj[0];need(image(row.get('Id')) and row.get('Os')=='linux' and row.get('Architecture')=='amd64' and type(row.get('RepoDigests')) is list)
    refs=[x for x in row['RepoDigests'] if type(x) is str and x.startswith(CARRIER+'@')]
    need(len(refs)==1 and image(refs[0].split('@')[1]))
    exact=parse(run(['/usr/bin/docker','image','inspect',refs[0]]));need(type(exact) is list and len(exact)==1 and exact[0]['Id']==row['Id'] and exact[0]['Config']['Labels']==row['Config']['Labels'])
    return refs[0],row['Id'],row['Config']['Labels']
def validate_runtime(s,code,lock_fd,fence):
    need(sha(code)==NEW)
    # Use only already authenticated exact source, never reread another executable.
    mod=types.ModuleType('reviewed_techshift_controller');mod.__file__=str(BASE/'site.py')
    exec(compile(code,mod.__file__,'exec'),mod.__dict__)
    # Use the caller's exact existing held OFD; never claim a path-only lock.
    with mod.edge_app_lock(lock_fd,fence):
        mod.unchanged(s['active'])
        proofs={slot:mod.route_slot_proof(slot,v,target=(slot==s['active'])) for slot,v in s['slots'].items()}
        mod.wait(s['active'],s['slots'][s['active']],False)
        mod.wait(s['active'],s['slots'][s['active']],True)
        return proofs
def sync_dir(path):
    fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:os.fsync(fd)
    finally:os.close(fd)
def replace_code(old,code):
    need(sha(old) in (OLD,NAMING) and sha(code)==NEW)
    site=BASE/'site.py';backup=D/('site.py.pre-edge-route-'+sha(old)[:16])
    if backup.exists():need(read(backup,262144,0o600)==old)
    else:
        with os.fdopen(os.open(backup,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),'wb') as f:
            f.write(old);f.flush();os.fsync(f.fileno())
        sync_dir(D)
    temp=None
    try:
        with tempfile.NamedTemporaryFile(dir=BASE,prefix='.site-upgrade-',delete=False) as f:
            temp=P(f.name);os.fchmod(f.fileno(),0o644);f.write(code);f.flush();os.fsync(f.fileno())
        need(read(site,262144,0o644)==old and read(temp,262144,0o644)==code)
        os.replace(temp,site);temp=None
        sync_dir(BASE)
        need(read(site,262144,0o644)==code)
    finally:
        if temp is not None:temp.unlink(missing_ok=True)
def paused():
    # The owner controls activation timers. No enable/disable/start/stop is
    # performed here; require the separately authorized pause to be in place.
    for unit in ('techshift-web-production.timer','techshift-web-production.service'):
        value=run(['/usr/bin/systemctl','show','--property=ActiveState','--value',unit],timeout=15,cap=1024)
        need(value.strip()==b'inactive')

def upgrade():
    need(os.geteuid()==0);os.umask(0o077)
    for p in (BASE,D,ETC,UNIT):ancestor(p)
    lock=D/'update.lock';st=lock.lstat()
    need(stat.S_ISREG(st.st_mode) and st.st_uid==0 and st.st_nlink==1 and stat.S_IMODE(st.st_mode)==0o600)
    with os.fdopen(os.open(lock,os.O_RDWR|os.O_NOFOLLOW),'rb') as held:
        fcntl.flock(held,fcntl.LOCK_EX|fcntl.LOCK_NB)
        def fence():need(oid(st)==oid(os.fstat(held.fileno()))==oid(lock.lstat()))
        fence();paused();before,credential=installed();s=state_from(before[D/'state.json']);edge_before=edge_source()
        # Only the existing normal channel carrier is pulled, never role images.
        run(['/usr/bin/docker','pull',CHANNEL],timeout=300)
        carrier,config,labels=carrier_read()
        v,code=signed_bundle(labels,before[ETC/'public.pem'],s['order'],int(time.time()))
        proofs=validate_runtime(s,code,held.fileno(),fence)
        fence();paused();need(installed()==(before,credential) and carrier_read()==(carrier,config,labels) and edge_source()==edge_before)
        signed_bundle(labels,before[ETC/'public.pem'],s['order'],int(time.time()))
        need(validate_runtime(s,code,held.fileno(),fence)==proofs)
        fence();paused();need(installed()==(before,credential) and carrier_read()==(carrier,config,labels) and edge_source()==edge_before)
        old=before[BASE/'site.py']
        if sha(old) in (OLD,NAMING):replace_code(old,code)
        else:need(old==code)
        expected=dict(before);expected[BASE/'site.py']=code
        fence();paused();need(installed()==(expected,credential) and edge_source()==edge_before)
        sync_dir(BASE);need(read(BASE/'site.py',262144,0o644)==code)
    print('TechShift signed controller verified and installed; running slots unchanged. Timer remains paused. Resume only after the owner-approved shared Edge routing handoff is verified.')
if __name__=='__main__':
    try:upgrade()
    except Exception:raise SystemExit('TechShift controller upgrade held. No slot action requested; recheck current controller digest before retry.') from None
PYUPGRADE
fi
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
