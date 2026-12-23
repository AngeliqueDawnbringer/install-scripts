#!/bin/bash
# Dawnbringer dedicated Debian drone. No repository credentials required.
set -euo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C
unset PYTHONPATH PYTHONHOME DOCKER_HOST DOCKER_CONTEXT COMPOSE_FILE BASH_ENV
fail(){ echo "$*" >&2; exit 1; }
case ${1:-} in --check|--unattended|'') ;; *) fail 'Usage: bash install-drone.sh [--check|--unattended]' ;; esac
source /etc/os-release
[[ $ID == debian && $VERSION_ID == 13 && $(dpkg --print-architecture) == amd64 ]] || fail 'Requires Debian 13 amd64.'
[[ -d /run/systemd/system ]] || fail 'Requires a booted systemd host.'
[[ $(wc -l </proc/swaps) == 1 ]] || fail 'Active swap detected. Provision this dedicated VM without swap before installing.'
[[ $EUID == 0 ]] || fail 'Use sudo for complete LVM detection.'
command -v python3 >/dev/null || fail 'Install python3 before preflight.'
plan=$(/usr/bin/python3 -I - <<'PLAN'
"""Plan one local ext4 vault. Never create partitions or change PVs."""
import json,os,shutil,subprocess,sys
from pathlib import Path
G=1024**3
PATHS={'srv':'/srv/dawn-storage','var':'/var/lib/dawn-vault','root':'/dawn-storage'}
RESERVE=3*G
def command(*args):
    return subprocess.check_output(args,text=True,timeout=30).strip()
def mounted(path):
    row=json.loads(command('findmnt','-J','-T',path,'-o','SOURCE,FSTYPE,TARGET,OPTIONS,UUID,MAJ:MIN,FSROOT'))['filesystems'][0]
    return row
def volume_info():
    if not shutil.which('lvs'): return {}
    cols='lv_kernel_major,lv_kernel_minor,lv_path,lv_uuid,lv_attr,segtype,vg_uuid,vg_attr,vg_free_count,vg_extent_size,lv_size'
    rows=json.loads(command('lvs','--reportformat','json','--units','b','--nosuffix','-o',cols))['report'][0]
    result={}
    for items in rows.values():
        for v in items:
            key=v['lv_kernel_major']+':'+v['lv_kernel_minor']
            if key in result:
                if v['segtype']!='linear' or result[key]['lv_uuid']!=v['lv_uuid']: result[key]['segtype']='multiple'
            else: result[key]=v
    return result
def scan():
    vols=volume_info()
    seen=set()
    out=[]
    for name,base in PATHS.items():
        parent=Path(base).parent
        if not parent.is_dir() or parent.resolve()!=parent: continue
        row=mounted(str(parent))
        if name=='srv' and row['target']!='/srv': continue
        dev=row['maj:min']
        if dev in seen: continue
        if row['fstype']!='ext4' or row['fsroot']!='/' or not row['uuid'] or 'rw' not in row['options'].split(','): continue
        seen.add(dev)
        st=os.statvfs(parent)
        v=vols.get(dev,{})
        info=dict(name=name,base=base,uuid=row['uuid'],mount=row['target'],source=row['source'],
                  free=st.f_bavail*st.f_frsize,lv=v.get('lv_path',''),vg=v.get('vg_uuid',''),
                  lvid=v.get('lv_uuid',''),extent=int(v.get('vg_extent_size','0')),
                  count=int(v.get('vg_free_count','0')),lvsize=int(v.get('lv_size','0')))
        info['grow']=bool(v and v['segtype']=='linear' and v['lv_attr'].startswith('-w') and
            v['vg_attr'].startswith('wz--n-') and info['lv'].startswith('/dev/') and
            os.stat(info['lv']).st_rdev==parent.stat().st_dev and info['extent']>0)
        out.append(info)
    return out
def choose(rows,want=0,mode='needed'):
    if mode not in ('needed','never','all') or want and not 8<=want<=999:
        raise SystemExit('Use DAWN_GIB=8..999 and DAWN_EXTEND=needed, never or all.')
    choices=[]
    for r in rows:
        unit=r['extent']
        count=r['count'] if r['grow'] and mode!='never' else 0
        # Keep at least 10% of free VG extents unless explicitly opting into all.
        limit=count if mode=='all' else count*9//10
        potential=r['free']+limit*unit*9//10
        capacity=(potential-RESERVE-G//2)//G
        size=want or min(100,capacity,max(8,potential*3//(4*G)))
        if size<8 or size>capacity: continue
        shortage=max(0,size*G+RESERVE+G//2-r['free'])
        add=count if mode=='all' else ((shortage*10+unit*9-1)//(unit*9) if shortage else 0)
        if add>limit: continue
        # Prefer dedicated service data, then the best available capacity.
        rank=(r['name']=='srv',size,add==0,r['free'])
        choices.append((rank,dict(r,size=size,add=add,mode=mode)))
    if not choices: raise SystemExit('No supported ext4 target has room for the vault plus 3 GiB headroom.')
    return max(choices,key=lambda item:item[0])[1]
def plan():
    rows=scan()
    for r in rows:
        msg=f"{r['mount']}  {r['source']}  ext4  {r['free']/G:.2f} GiB available"
        if r['lv']:
            msg+=f"  LVM  {r['count']*r['extent']/G:.2f} GiB unallocated in VG"
            if not r['grow']: msg+=' (growth disabled)'
        print(msg,file=sys.stderr)
    p=choose(rows,int(os.getenv('DAWN_GIB','0')),os.getenv('DAWN_EXTEND','needed'))
    print(f"Vault {p['base']}/data  {p['size']} GiB",file=sys.stderr)
    if p['add']: print(f"Extend {p['lv']} and ext4 by {p['add']} extents ({p['add']*p['extent']/G:.2f} GiB)",file=sys.stderr)
    else: print('No volume or partition changes.',file=sys.stderr)
    return p
print(json.dumps(plan(),separators=(',',':')))
PLAN
)
size=$(/usr/bin/python3 -I -c 'import json,sys; print(json.loads(sys.argv[1])["size"])' "$plan")
# The guest sees online RAM and a bound VMBus driver, not the host ceiling.
dawn_memory_probe(){
    local root=${1:-/sys/bus/vmbus/devices} info=${2:-/proc/meminfo} driver path
    dawn_hv=0
    for driver in "$root"/*/driver; do
        [[ -L $driver ]] || continue
        path=$(readlink -f "$driver") || continue
        if [[ ${path##*/} == hv_balloon && -d $path ]]; then dawn_hv=1; break; fi
    done
    read -r dawn_total dawn_available < <(awk '/^MemTotal:/{t=$2} /^MemAvailable:/{a=$2} END{printf "%d %d\n",t,a}' "$info")
    (( dawn_total > 0 && dawn_available >= 0 && dawn_available <= dawn_total )) || return 1
}
dawn_memory_check(){
    dawn_memory_probe "$@" || { echo 'Cannot read guest RAM.' >&2; return 1; }
    printf 'Guest RAM %d MiB online, %d MiB available. ' "$((dawn_total/1024))" "$((dawn_available/1024))"
    if (( dawn_hv )); then
        echo 'Hyper-V Dynamic Memory driver bound. Host maximum unknown.'
        (( dawn_total >= 393216 )) || { echo 'Need 384 MiB online for staged provisioning.' >&2; return 1; }
    else
        echo 'No bound Hyper-V Dynamic Memory driver detected.'
        (( dawn_total >= 750000 )) || { echo 'Need 750000 KiB online without Hyper-V Dynamic Memory support.' >&2; return 1; }
    fi
}
dawn_wait_memory(){
    local stage=$1 min=$2 i
    for ((i=0;i<120;i++)); do
        dawn_memory_probe || return 1
        if (( dawn_available >= min*1024 )); then return 0; fi
        if (( i%6==0 )); then
            echo "Waiting for $min MiB available before $stage. Currently $((dawn_available/1024)) MiB." >&2
        fi
        sleep 10
    done
    echo "Timed out before $stage. Check Hyper-V assigned RAM and host capacity." >&2
    return 1
}
dawn_memory_check
for path in /etc/dawn-{worker,worker-enrollment,fleet} /opt/dawn-{api,broker,fleet,bootstrap} /var/lib/{docker,containerd,dawn-vault} /srv/dawn-vault /srv/dawn-storage /dawn-storage /etc/docker /etc/containerd /etc/systemd/system/dawn-*.service /dev/mapper/dawn-data; do
    [[ ! -e $path && ! -L $path ]] || fail "Refusing existing state at $path."
done
if command -v docker || command -v containerd; then fail 'Requires a clean VM without a container runtime.'; fi
echo "Local checks passed. Dedicated drone, ${size} GiB LUKS2 vault, broker required at boot. Broker availability is checked after approval."
[[ ${1:-} != --check ]] || exit 0
[[ $EUID == 0 ]] || fail 'Run as root.'
exec 9>/run/dawn-drone-bootstrap.lock
flock -n 9 || fail 'Another installation is active.'
if [[ ${1:-} != --unattended ]]; then
    read -rp 'Approve this storage plan, enrol and provision after broker approval? Type YES > ' ok
    [[ $ok == YES ]] || exit 2
fi
dawn_wait_memory dependencies 160
export DEBIAN_FRONTEND=noninteractive
apt-get -o APT::Update::Error-Mode=any update
apt-get install -y --no-install-recommends ca-certificates openssl python3 python3-cryptography
state=/var/lib/dawn-drone-pending
[[ ! -L $state ]] || fail 'Invalid staging path.'
install -d -m700 -o root -g root "$state"
cd "$state"
/usr/bin/python3 -I - "$size" "$plan" <<'PY'
import base64,hashlib,http.client,json,os,ssl,subprocess,sys,tempfile,time
from pathlib import Path
from cryptography import x509
from cryptography.hazmat.primitives import hashes,serialization as ser
from cryptography.hazmat.primitives.asymmetric import ec
PIN='e3c30ff99b95ad8778824eb621b411da9d59f9348b4b058b550a4231a6e22227'
def post(host,path,body,ctx=None):
    con=http.client.HTTPSConnection(host,timeout=20,context=ctx)
    try:
        con.request('POST',path,json.dumps(body),{'Content-Type':'application/json'})
        r=con.getresponse()
        return r.status,r.read(524288)
    finally:
        con.close()
def put(name,data):
    with tempfile.NamedTemporaryFile(dir='.',delete=False) as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name,name)
def fetch(fp):
    ctx=ssl.create_default_context()
    ctx.load_cert_chain('worker.crt','worker.key')
    for attempt in range(1440):
        status,raw=post('broker.dawnbringer.net','/exchange',dict(bundle_v=1,fp=fp),ctx)
        if status not in (400,404,429,502,503,504): break
        if attempt%30==0: print(f'Waiting for private broker extension (HTTP {status}).',flush=True)
        time.sleep(60)
    if status!=200:
        raise SystemExit(f'Broker returned HTTP {status}. Check drone extension and approval. Rerun this installer to resume with the same key.')
    data=base64.b64decode(json.loads(raw).get('bundle',''),validate=True)
    if hashlib.sha256(data).hexdigest()!=PIN:
        raise SystemExit('Worker bundle checksum mismatch. No worker code executed.')
    return json.loads(data)
def enrol():
    keyfile=Path('worker.key')
    if not keyfile.exists():
        key=ec.generate_private_key(ec.SECP256R1())
        put(keyfile,key.private_bytes(ser.Encoding.PEM,ser.PrivateFormat.PKCS8,ser.NoEncryption()))
    key=ser.load_pem_private_key(keyfile.read_bytes(),None)
    pub=key.public_key().public_bytes(ser.Encoding.DER,ser.PublicFormat.SubjectPublicKeyInfo)
    fp=hashlib.sha256(pub).hexdigest()
    subject=x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME,'dawn-'+fp[:16])])
    csr=x509.CertificateSigningRequestBuilder().subject_name(subject).add_extension(x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.CLIENT_AUTH]),False).sign(key,hashes.SHA256())
    put('worker.csr',csr.public_bytes(ser.Encoding.PEM))
    print('Verify the full fingerprint before approval:',fp,flush=True)
    print('https://api.dawnbringer.net/v1/worker-review/'+fp,flush=True)
    for i in range(1440):
        stamp=int(time.time())
        proof=key.sign(f'dawn-enroll-v1 {fp} {stamp}'.encode(),ec.ECDSA(hashes.SHA256()))
        request=dict(timestamp=stamp,proof=base64.b64encode(proof).decode(),csr=Path('worker.csr').read_text())
        status,raw=post('api.dawnbringer.net','/v1/worker-enrollment',request)
        if status==200: break
        if status not in (202,429,502,503,504): raise SystemExit(f'Enrolment refused (HTTP {status}).')
        time.sleep(60)
    else: raise SystemExit('Still pending. Rerun with the same installer to resume.')
    data=json.loads(raw)
    root,issuer,leaf=[x509.load_pem_x509_certificate(data[k].encode()) for k in ('root','issuer','certificate')]
    if leaf.subject!=subject or leaf.public_key().public_bytes(ser.Encoding.DER,ser.PublicFormat.SubjectPublicKeyInfo)!=pub:
        raise SystemExit('Issued identity mismatch.')
    ca=root.public_bytes(ser.Encoding.PEM)
    if Path('root.pem').exists() and Path('root.pem').read_bytes()!=ca: raise SystemExit('CA changed.')
    for name,obj in [('ca',root),('issuer',issuer),('leaf',leaf)]: put(name,obj.public_bytes(ser.Encoding.PEM))
    subprocess.run(['openssl','verify','-purpose','sslclient','-trusted','ca','-untrusted','issuer','leaf'],check=True)
    put('root.pem',ca)
    put('worker.crt',leaf.public_bytes(ser.Encoding.PEM)+issuer.public_bytes(ser.Encoding.PEM))
    return fp
def main():
    files=fetch(enrol())
    with tempfile.TemporaryDirectory(dir='/opt') as d:
        for name,value in files.items():
            dest=Path(d)/name
            if not dest.resolve().is_relative_to(d): raise SystemExit('Invalid payload path.')
            dest.parent.mkdir(parents=True,exist_ok=True)
            dest.write_text(value)
        subprocess.run(['/bin/bash','install.sh','approved',sys.argv[1],sys.argv[2]],cwd=d,check=True)
if __name__=='__main__': main()
PY
