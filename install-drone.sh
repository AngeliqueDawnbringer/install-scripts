#!/bin/bash
# Dawnbringer dedicated Debian drone. No repository credentials required.
set -euo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C
unset PYTHONPATH PYTHONHOME DOCKER_HOST DOCKER_CONTEXT COMPOSE_FILE BASH_ENV
fail(){ echo "$*" >&2; exit 1; }
mode=initial; check=0; unattended=0; level=normal
for arg in "$@"; do
    case $arg in
        --resume) [[ $mode == initial ]] || fail 'Duplicate --resume.'; mode=resume ;;
        --check) [[ $check == 0 ]] || fail 'Duplicate --check.'; check=1 ;;
        --unattended) [[ $unattended == 0 ]] || fail 'Duplicate --unattended.'; unattended=1 ;;
        --verbose|--debug) [[ $level == normal ]] || fail 'Conflicting diagnostic flags.'; level=${arg#--} ;;
        *) fail 'Usage: bash install-drone.sh [--resume] [--check|--unattended] [--verbose|--debug]' ;;
    esac
done
[[ $unattended == 0 || ( $mode == initial && $check == 0 ) ]] || fail 'Resume requires explicit local approval.' 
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
dawn_request_memory(){
    local goal=$1
    (( dawn_hv && dawn_available < goal*1024 && dawn_available >= 112*1024 )) || return 0
    echo "Hyper-V demand sample for $goal MiB available. Online $((dawn_total/1024)) MiB, available $((dawn_available/1024)) MiB."
    timeout -k 2 32 /usr/bin/python3 -I - "$goal" <<'DEMAND' || echo 'Demand sample stopped. Checking guest RAM.' >&2
"""One bounded demand sample. Never lock pages or change kernel settings."""
import mmap,os,sys,time
from pathlib import Path
M=1024**2
def available():
    values={}
    for line in Path('/proc/meminfo').read_text().splitlines():
        if line.startswith(('MemAvailable:','MemTotal:')):
            values[line.split(':')[0]]=int(line.split()[1])*1024
    free=values['MemAvailable']
    # Preserve headroom in the service's own cgroup and each constrained parent.
    group=next((x[3:] for x in Path('/proc/self/cgroup').read_text().splitlines() if x.startswith('0::')),None)
    if group is not None:
        root=Path('/sys/fs/cgroup')
        cg=(root/group.lstrip('/')).resolve()
        if not cg.is_relative_to(root): return 0
        while cg!=root:
            for field in ('memory.max','memory.high'):
                limit=(cg/field).read_text().strip() if (cg/field).exists() else 'max'
                if limit!='max':
                    free=min(free,int(limit)-int((cg/'memory.current').read_text()))
            cg=cg.parent
    return max(0,free)
def chunk(n):
    page=mmap.mmap(-1,n,flags=mmap.MAP_PRIVATE|mmap.MAP_ANONYMOUS)
    for pos in range(0,n,mmap.PAGESIZE): page[pos]=1
    return page
def request(goal,read=available,make=chunk,sleep=time.sleep):
    held=[]
    try:
        for tick in range(24):
            free=read()
            if free<96*M or free+len(held)*4*M>=goal: break
            if len(held)<24 and free>=104*M:
                held.append(make(4*M))
            elif not held: break
            sleep(1)
        return len(held)*4
    finally:
        for item in held: item.close()
if __name__=='__main__':
    try:
        Path('/proc/self/oom_score_adj').write_text('1000')
        amount=request(int(sys.argv[1])*M)
        print(f'Hyper-V demand sample released {amount} MiB.',flush=True)
    except (MemoryError,OSError,ValueError,KeyError):
        print('Demand sample unavailable. Rechecking actual RAM.',file=sys.stderr)
DEMAND
    dawn_memory_probe || return 1
    echo "After release: $((dawn_total/1024)) MiB online, $((dawn_available/1024)) MiB available."
}
dawn_wait_memory(){
    local stage=$1 min=$2 i
    for ((i=0;i<120;i++)); do
        dawn_memory_probe || return 1
        if (( dawn_available >= min*1024 )); then return 0; fi
        if (( dawn_hv && (i==0 || i==6 || i==18) )); then
            dawn_request_memory "$min" || return 1
            if (( dawn_available >= min*1024 )); then return 0; fi
        fi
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
if [[ $mode == resume ]]; then
    for path in /etc/systemd/system/dawn-*.timer /usr/local/sbin/dawn-vault /etc/systemd/system/docker.service.d/dawn.conf /etc/systemd/system/containerd.service.d/dawn.conf; do
        [[ ! -e $path && ! -L $path ]] || fail 'HOLD RESUME_PARTIAL_PROVISIONING'
    done
fi
if command -v docker || command -v containerd; then fail 'Requires a clean VM without a container runtime.'; fi
echo "Local checks passed. Dedicated drone, ${size} GiB LUKS2 vault, broker required at boot. Broker availability is checked after approval."
[[ $check == 0 || $mode == resume ]] || exit 0
[[ $EUID == 0 ]] || fail 'Run as root.'
if [[ $check == 0 ]]; then
exec 9>/run/dawn-drone-bootstrap.lock
flock -n 9 || fail 'Another installation is active.'
if [[ $unattended == 0 ]]; then
    if [[ $mode == resume ]]; then
        [[ -t 0 ]] || fail 'HOLD RESUME_REQUIRES_LOCAL_TTY'
        read -rp 'Approve this revalidated storage plan and resume the existing certified identity? Type YES > ' ok
    else
        read -rp 'Approve this storage plan, enrol and provision after broker approval? Type YES > ' ok
    fi
    [[ $ok == YES ]] || exit 2
fi
export DEBIAN_FRONTEND=noninteractive
if [[ $mode == initial ]]; then
dawn_request_memory 160
if [[ ! -x /usr/bin/openssl || ! -s /etc/ssl/certs/ca-certificates.crt ]]; then
    apt-get -o APT::Update::Error-Mode=any update
    apt-get install -y --no-install-recommends ca-certificates openssl
fi
fi
fi
state=/var/lib/dawn-drone-pending
[[ ! -L $state ]] || fail 'Invalid staging path.'
if [[ $mode == initial ]]; then
    install -d -m700 -o root -g root "$state"
else
    [[ -d $state && -x /usr/bin/openssl ]] || fail 'HOLD RESUME_PENDING_ABSENT'
fi
cd "$state"
/usr/bin/python3 -I - "$size" "$plan" "$mode" "$check" "$level" <<'PY'
import base64,hashlib,http.client,json,os,ssl,subprocess,sys,tempfile,time,stat
from pathlib import Path
PIN='c7c294e110f343f89dd7573a3a2c6da8ba31bb232474fa366805a2fd6d3f0345'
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
def fetch(fp,*,resume=False,level="normal"):
    ctx=ssl.create_default_context()
    ctx.load_cert_chain('worker.crt','worker.key')
    for attempt in range(1440):
        try:
            status,raw=post('broker.dawnbringer.net','/exchange',dict(bundle_v=1,fp=fp),ctx)
        except ssl.SSLError:
            if not resume: raise
            raise SystemExit('HOLD BROKER_TLS_VERIFICATION') from None
        except (OSError,http.client.HTTPException):
            if not resume: raise
            status=503;raw=b'' 
        if status not in (400,404,429,502,503,504): break
        if attempt%30==0: print(f'Waiting for private broker extension (HTTP {status}).',flush=True)
        if resume and level=='debug': print(f'RESUME BROKER_WAIT attempt={attempt+1}/1440 HTTP={status}',flush=True)
        if resume and attempt==1439: break
        time.sleep(60)
    if status!=200:
        if resume: raise SystemExit(f'HOLD BROKER_BUNDLE_WAIT_HTTP_{status}; pending identity preserved')
        raise SystemExit(f'Broker returned HTTP {status}. Check drone extension and approval. Rerun this installer to resume with the same key.')
    data=base64.b64decode(json.loads(raw).get('bundle',''),validate=True)
    if hashlib.sha256(data).hexdigest()!=PIN:
        raise SystemExit('Worker bundle checksum mismatch. No worker code executed.')
    return json.loads(data)
def openssl(*args,data=b''):
    return subprocess.check_output(['/usr/bin/openssl',*args],input=data)
def enrol():
    keyfile=Path('worker.key')
    if not keyfile.exists():
        put(keyfile,openssl('genpkey','-algorithm','EC','-pkeyopt','ec_paramgen_curve:P-256'))
    pub=openssl('pkey','-in','worker.key','-pubout','-outform','DER')
    fp=hashlib.sha256(pub).hexdigest()
    subject='CN=dawn-'+fp[:16]
    put('worker.csr',openssl('req','-new','-key','worker.key','-subj','/'+subject,
                            '-addext','extendedKeyUsage=clientAuth','-sha256'))
    print('Local public key fingerprint:',fp,flush=True)
    announced=False
    for i in range(1440):
        stamp=int(time.time())
        proof=openssl('dgst','-sha256','-sign','worker.key',data=f'dawn-enroll-v1 {fp} {stamp}'.encode())
        request=dict(timestamp=stamp,proof=base64.b64encode(proof).decode(),csr=Path('worker.csr').read_text())
        status,raw=post('api.dawnbringer.net','/v1/worker-enrollment',request)
        if status==202 and not announced:
            print('Request received. Verify the full fingerprint before approval.',flush=True)
            print('https://api.dawnbringer.net/v1/worker-review/'+fp,flush=True)
            announced=True
        if status==200: break
        if status not in (202,429,502,503,504): raise SystemExit(f'Enrolment refused (HTTP {status}).')
        time.sleep(60)
    else: raise SystemExit('Still pending. Rerun with the same installer to resume.')
    data=json.loads(raw)
    ca,issuer,leaf=[openssl('x509','-outform','PEM',data=data[k].encode('ascii')) for k in ('root','issuer','certificate')]
    actual=openssl('x509','-noout','-subject','-nameopt','RFC2253',data=leaf).decode().strip()
    issued=openssl('x509','-noout','-pubkey',data=leaf)
    if actual!='subject='+subject or openssl('pkey','-pubin','-outform','DER',data=issued)!=pub:
        raise SystemExit('Issued identity mismatch.')
    if Path('root.pem').exists() and Path('root.pem').read_bytes()!=ca: raise SystemExit('CA changed.')
    for name,obj in [('ca',ca),('issuer',issuer),('leaf',leaf)]: put(name,obj)
    openssl('verify','-purpose','sslclient','-trusted','ca','-untrusted','issuer','leaf')
    put('root.pem',ca)
    put('worker.crt',leaf+issuer)
    print('Certificate received. Checking the private broker extension.',flush=True)
    return fp
def resume_identity():
    # Existing enrollment custody only. No CSR generation, enrollment POST,
    # storage write, certificate replacement or private key content output.
    root=Path('/var/lib/dawn-drone-pending')
    def need(ok):
        if not ok: raise SystemExit('HOLD RESUME_IDENTITY_CUSTODY_OR_VALIDITY')
    need(root.resolve(strict=True)==root and Path.cwd()==root)
    for q in (Path('/'),Path('/var'),Path('/var/lib'),root):
        st=q.lstat();need(stat.S_ISDIR(st.st_mode) and st.st_uid==0 and not st.st_mode&0o022 and not os.listxattr(q))
    need(stat.S_IMODE(root.lstat().st_mode)==0o700 and root.lstat().st_gid==0)
    names=('worker.key','worker.crt','root.pem','ca','issuer','leaf','worker.csr')
    before={}
    ident=lambda st:(st.st_dev,st.st_ino,st.st_uid,st.st_gid,st.st_mode,st.st_nlink,st.st_size,st.st_mtime_ns,st.st_ctime_ns)
    def snapshot(name):
        p=root/name;st=p.lstat();need(stat.S_ISREG(st.st_mode) and st.st_uid==0 and st.st_gid==0 and st.st_nlink==1 and stat.S_IMODE(st.st_mode)==0o600 and 0<st.st_size<=131072 and not os.listxattr(p))
        with os.fdopen(os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:
            a=os.fstat(f.fileno());need(not os.listxattr(f.fileno()));raw=f.read(131073);b=os.fstat(f.fileno())
        need(len(raw)==st.st_size and ident(st)==ident(a)==ident(b)==ident(p.lstat()))
        return ident(st),raw
    try:
        for name in names: before[name]=snapshot(name)
        need(before['root.pem'][1]==before['ca'][1] and before['worker.crt'][1]==before['leaf'][1]+before['issuer'][1])
        def checked(*args,data=b''):
            return subprocess.check_output(['/usr/bin/openssl',*args],input=data,stderr=subprocess.DEVNULL,timeout=15)
        pub=checked('pkey','-in','worker.key','-pubout','-outform','DER');fp=hashlib.sha256(pub).hexdigest()
        leafpub=checked('x509','-noout','-pubkey',data=before['leaf'][1]);need(checked('pkey','-pubin','-outform','DER',data=leafpub)==pub)
        checked('req','-in','worker.csr','-verify','-noout')
        csrpub=checked('req','-in','worker.csr','-noout','-pubkey');need(checked('pkey','-pubin','-outform','DER',data=csrpub)==pub)
        subject=checked('x509','-noout','-subject','-nameopt','RFC2253',data=before['leaf'][1]).decode().strip();need(subject=='subject=CN=dawn-'+fp[:16])
        checked('verify','-purpose','sslclient','-trusted','root.pem','-untrusted','issuer','leaf')
        need(all(snapshot(name)==before[name] for name in names))
        return fp
    except (OSError,ValueError,subprocess.SubprocessError):
        raise SystemExit('HOLD RESUME_IDENTITY_CUSTODY_OR_VALIDITY') from None

def main():
    mode,check,level=sys.argv[3:6]
    if mode=='resume':
        print('RESUME VERIFY_EXISTING_IDENTITY',flush=True)
        try: fp=resume_identity()
        except (OSError,ValueError,subprocess.SubprocessError): raise SystemExit('HOLD RESUME_IDENTITY_CUSTODY_OR_VALIDITY') from None
        print('RESUME EXISTING_IDENTITY_VALID',flush=True)
        if check=='1': return
        print('RESUME WAIT_BROKER_SIGNED_PINNED_BUNDLE',flush=True)
        try: files=fetch(fp,resume=True,level=level)
        except (OSError,ValueError,TypeError,KeyError,subprocess.SubprocessError): raise SystemExit('HOLD BROKER_BUNDLE_INVALID') from None
        if level in ('verbose','debug'): print('RESUME BUNDLE_PIN_VERIFIED; rechecking existing identity before provisioning',flush=True)
        try: again=resume_identity()
        except (OSError,ValueError,subprocess.SubprocessError): raise SystemExit('HOLD RESUME_IDENTITY_CUSTODY_OR_VALIDITY') from None
        if again!=fp: raise SystemExit('HOLD RESUME_IDENTITY_CHANGED')
        print('RESUME REVALIDATE_APPROVED_STORAGE_AND_PROVISION',flush=True)
    else:
        files=fetch(enrol())
    with tempfile.TemporaryDirectory(dir='/opt') as d:
        for name,value in files.items():
            dest=Path(d)/name
            if not dest.resolve().is_relative_to(d): raise SystemExit('Invalid payload path.')
            dest.parent.mkdir(parents=True,exist_ok=True)
            dest.write_text(value)
        subprocess.run(['/bin/bash','-ec','source ./memory.sh; dawn_wait_memory dependencies 160'],cwd=d,check=True)
        subprocess.run(['apt-get','-o','APT::Update::Error-Mode=any','update'],check=True)
        subprocess.run(['apt-get','install','-y','--no-install-recommends','ca-certificates','openssl','python3','python3-cryptography'],check=True)
        subprocess.run(['/bin/bash','install.sh','approved',sys.argv[1],sys.argv[2]],cwd=d,check=True)
if __name__=='__main__': main()
PY
