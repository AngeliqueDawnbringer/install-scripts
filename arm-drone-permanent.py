#!/usr/bin/env python3
"""One controlled transition from the verified standby to a self-maintaining drone."""
import base64,fcntl,hashlib,http.client,json,os,re,ssl,stat,subprocess,sys,tempfile,time
from pathlib import Path
FLEET=Path('/opt/dawn-fleet/worker/fleet')
STATE=Path('/etc/dawn-fleet/state/updates')
POLICY=Path('/etc/dawn-fleet/policy')
IDENTITY=Path('/etc/dawn-worker')
SYSTEMD=Path('/etc/systemd/system')
LOCK=Path('/run/dawn-drone-bootstrap.lock')
PIN='19d58f7ba8beae7d874519a68499c867a5afd95705bcbdc84da0f536bc22d84e'
HASHES={'supervise.sh': '6aed12525c7dde10c9f155c214e2a9712c8769a8a9ac68b8b3aaa0e603513d94', 'launch.sh': '12bd087ef2446e191179db751cea70af1fbed7af52c47e0c9d300332cd638002', 'prebuild_policy.py': 'cba8ef9a75a3ac188a3848253182a5225223dab95529273dc99a3bb36e920370', 'prepare_receipt.py': '992158a4dbb654d4fd19a657869d591434bd8dc4a9b7ff4be817bd249ed2ebcb', 'attention.py': 'a1b1e29410584fc2f61f557f9c779e3e2558318b7e2f6933bf5ae0e2614641bc', 'release_policy.py': '1115e945af6f58b40cbb04b7f98021ea08dde125fbd1e1c88f2114d296d72985', 'fleet_update.py': '19eaf6f67b27699eb018043422e44981fd15fa971160522dad461eb72f8b654d', 'fleet_recover.py': 'e2ee3d384e88fb3f94c4863045ea7d415926c3d9f07ec622bfe654d8726f149e', 'github_jit.py': '0837d15baff6f92ff3fb6cc1aa57a688f829eddf322350b89df47f72daf90801', 'dawn-fleet-recover.service': 'b13c36e810a41fb3bc7f57508ab484b1153c5753bb3eb5db23b1138a332fc70c', 'dawn-fleet-update.timer': '0c31d528f19380131e7b94108995148ddea1c29d5e9bdd3b42d7f9866efd8166', '10-recover.conf': 'a9070070d242077beaf14f52f73808e81cfb54926fe1435863cd7878ca3bfef5', 'dawn-fleet-update.service': '63d3f9c7d49ab73a5b67cdedcb368dedefbcf21786bc4b4d8f158755d6547567'}
PREDECESSORS=[{'supervise.sh': '580f3e898893e08777b564fd54cee6cec76fa5682cd83d5104eba3aee5cc3a34', 'launch.sh': '650b7893cc66d15e52b907be2e8f0e823132730e935168658f1792b5ed54e2a1', 'prebuild_policy.py': None, 'prepare_receipt.py': None, 'attention.py': None, 'release_policy.py': None, 'fleet_update.py': None, 'fleet_recover.py': None, 'github_jit.py': None}, {'supervise.sh': '58c4ee822b26eebe629074aa54441bf933ed5407dd3f4ad868d17458c1678cf6', 'launch.sh': '650b7893cc66d15e52b907be2e8f0e823132730e935168658f1792b5ed54e2a1', 'prebuild_policy.py': 'cba8ef9a75a3ac188a3848253182a5225223dab95529273dc99a3bb36e920370', 'prepare_receipt.py': '992158a4dbb654d4fd19a657869d591434bd8dc4a9b7ff4be817bd249ed2ebcb', 'attention.py': None, 'release_policy.py': None, 'fleet_update.py': None, 'fleet_recover.py': None, 'github_jit.py': None}]
CODE=set(PREDECESSORS[0])
UNITS={n:SYSTEMD/n for n in ('dawn-fleet-recover.service','dawn-fleet-update.service','dawn-fleet-update.timer')}
DROPINS=[SYSTEMD/n/'10-recover.conf' for n in ('dawn-fleet.service.d','dawn-orders.service.d')]
ARM=STATE/'arm-attempt.json'
DONE=STATE/'arm-receipt.json'

def need(ok,message):
    if not ok:raise RuntimeError(message)
def sha(b):return hashlib.sha256(b).hexdigest()
def pairs(values):
    out={}
    for k,v in values:
        need(k not in out,'Duplicate package key')
        out[k]=v
    return out
def safe(path,limit=262144):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,'rb') as f:
        info=os.fstat(f.fileno())
        need(stat.S_ISREG(info.st_mode) and info.st_uid==0 and not info.st_mode&0o022 and 0<info.st_size<=limit,'Unsafe local file')
        data=f.read(limit+1);end=os.fstat(f.fileno())
        attrs=lambda st:(st.st_dev,st.st_ino,st.st_size,st.st_ctime_ns,st.st_mtime_ns,st.st_mode,st.st_uid)
        need(len(data)==info.st_size and attrs(info)==attrs(end)==attrs(os.stat(path,follow_symlinks=False)),'File changed while read')
    return data
def run(*cmd,timeout=60):
    return subprocess.check_output(cmd,text=True,timeout=timeout).strip()
def sync(p):
    fd=os.open(p,os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)
def atomic(path,data,mode):
    fd,tmp=tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as out:
            os.fchmod(out.fileno(),mode);out.write(data);out.flush();os.fsync(out.fileno())
        os.replace(tmp,path);sync(path.parent)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
def validate(raw):
    need(type(raw) is bytes and 0<len(raw)<=262144 and sha(raw)==PIN,'Permanent agent checksum mismatch')
    b=json.loads(raw,object_pairs_hook=pairs)
    need(type(b) is dict and set(b)=={'version','predecessors','files','sha256'}
         and type(b['version']) is int and b['version']==1 and b['predecessors']==PREDECESSORS
         and b['sha256']==HASHES and set(b['files'])==set(HASHES),'Unexpected permanent agent package')
    data={n:v.encode() for n,v in b['files'].items()}
    need(all(sha(data[n])==HASHES[n] for n in data),'Package source checksum mismatch')
    return data
def fetch():
    fp=safe(IDENTITY/'fingerprint',100).decode().strip()
    need(re.fullmatch('[a-f0-9]{64}',fp),'Identity fingerprint missing')
    ctx=ssl.create_default_context()
    ctx.load_cert_chain(str(IDENTITY/'worker.crt'),str(IDENTITY/'worker.key'))
    conn=http.client.HTTPSConnection('broker.dawnbringer.net',timeout=15,context=ctx)
    try:
        conn.request('POST','/exchange',json.dumps(dict(fp=fp,permanent_bundle_v=1)),{'Content-Type':'application/json'})
        r=conn.getresponse();raw=r.read(400001)
        need(r.status==200 and len(raw)<=400000,'Permanent bundle delivery not enabled')
        obj=json.loads(raw,object_pairs_hook=pairs);need(set(obj)=={'bundle'},'Unexpected response')
        return validate(base64.b64decode(obj['bundle'],validate=True))
    finally:conn.close()

def docker_services():
    return sorted(run('docker','ps','--filter','label=com.docker.compose.project=dawn-ci',
        '--format','{{.Label "com.docker.compose.service"}}').splitlines())
def health():
    try:
        return (run('systemctl','is-active','dawn-vault.service','docker.service','dawn-fleet.service','dawn-orders.service').splitlines()==['active']*4
            and docker_services()==['gateway','node','site'])
    except (OSError,subprocess.SubprocessError):return False
def wait_health():
    for _ in range(30):
        if health():
            try:
                run('docker','compose','-p','dawn-ci','-f',str(FLEET/'compose.yaml'),'--profile','site','exec','-T','site','python3','-B','-c','from pathlib import Path; import time; assert 0<=time.time()-Path("/tmp/heartbeat").stat().st_mtime<60',timeout=12)
                return
            except subprocess.SubprocessError:pass
        time.sleep(2)
    raise RuntimeError('Expected fleet services did not recover')
def mounts():
    for p in (Path('/srv/dawn-vault'),Path('/etc/dawn-fleet'),Path('/var/lib/docker')):
        run('mountpoint','-q',str(p))
        need(run('findmnt','-n','-o','MAJ:MIN','-T',str(p))==run('findmnt','-n','-o','MAJ:MIN','-T','/srv/dawn-vault'),'Encrypted mounts required')
def idle():
    need(not os.path.lexists('/run/dawn-fleet/preparing-github'),'Runner build is in progress')
    sample=json.loads(safe(Path('/run/dawn-fleet/node.json'),4096))
    need(sample['active']=='' and 0<=time.time()-sample['stamp']<=25 and health(),'Existing idle standby required')

def main():
    os.umask(0o077)
    need(os.geteuid()==0 and sys.argv[1:]==['--arm'],'Run with sudo python3 -I arm_permanent.py --arm')
    lock=LOCK.open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    need(FLEET.resolve()==FLEET and STATE.parent.resolve()==STATE.parent,'Expected existing dedicated drone')
    mounts()
    if os.path.lexists(DONE):
        receipt=json.loads(safe(DONE,4096));need(receipt['bundle']==PIN,'Different permanent release already armed')
        # Routine signed updates may have changed the initial files. Do not
        # overwrite them; ensure the current state and timer exist.
        need((STATE/'current.json').is_file(),'Permanent arm receipt needs review')
        run('systemctl','enable','--now','dawn-fleet-update.timer')
        print('Permanent fleet update receiver already armed');return
    need(not os.path.lexists(STATE),'Previous arm/update state exists; recovery required')
    need(all(not os.path.lexists(p) for p in (*UNITS.values(),*DROPINS,POLICY/'updates.json')),'Existing permanent service/policy configuration')
    idle()
    current={n:sha(safe(FLEET/n,65536)) if os.path.lexists(FLEET/n) else None for n in CODE}
    need(current in PREDECESSORS,'Installed source is not an exact reviewed predecessor')
    data=fetch()
    with tempfile.TemporaryDirectory(dir='/opt') as tmp:
        d=Path(tmp)
        for n,b in data.items(): 
            (d/n).write_bytes(b)
            if n.endswith('.py'):compile(b,n,'exec')
            elif n.endswith('.sh'):run('bash','-n',str(d/n))
    need({n:sha(safe(FLEET/n,65536)) if os.path.lexists(FLEET/n) else None for n in CODE}==current,'Source drift before arming')
    idle()
    STATE.mkdir(mode=0o700)
    original=json.dumps(dict(generation=1,manifest='reviewed-pre-permanent'),sort_keys=True).encode()+b'\n'
    atomic(STATE/'current.json',original,0o600)
    atomic(ARM,json.dumps(dict(bundle=PIN,started=int(time.time())),sort_keys=True).encode()+b'\n',0o600)
    backup=STATE/'backup-2';backup.mkdir(mode=0o700)
    atomic(backup/'current.json',original,0o600)
    for n,h in current.items():
        if h is not None:atomic(backup/n,safe(FLEET/n,65536),0o600)
    # The independent recovery executable is installed before changing the old
    # supervisor; boot recovery runs before the fleet if power is interrupted.
    need(current['fleet_recover.py'] is None,'Existing immutable recovery component')
    atomic(FLEET/'fleet_recover.py',data['fleet_recover.py'],0o644)
    for n,p in UNITS.items():atomic(p,data[n],0o644)
    for p in DROPINS:
        p.parent.mkdir(mode=0o755,exist_ok=True);atomic(p,data['10-recover.conf'],0o644)
    atomic(POLICY/'updates.json',b'{"allow_initial_trust":true,"enabled":true}\n',0o600)
    run('systemctl','daemon-reload')
    run('systemctl','enable','--now','dawn-fleet-recover.service')
    # No update timer starts until the arm transaction is committed.
    files={n:HASHES[n] for n in CODE if n!='fleet_recover.py'}
    predecessor={n:current[n] for n in files}
    pending=STATE/'pending.json'
    atomic(pending,json.dumps(dict(generation=2,previous_generation=1,manifest=PIN,old_state_sha=sha(original),
        predecessor=predecessor,files=files),sort_keys=True).encode()+b'\n',0o600)
    try:
        run('systemctl','stop','dawn-orders.service','dawn-fleet.service')
        for n in files:atomic(FLEET/n,data[n],0o644)
        run('systemctl','start','dawn-fleet.service','dawn-orders.service')
        wait_health()
        atomic(STATE/'current.json',json.dumps(dict(generation=2,manifest=PIN),sort_keys=True).encode()+b'\n',0o600)
        pending.unlink();sync(STATE)
        atomic(DONE,json.dumps(dict(bundle=PIN,generation=2,verified=int(time.time())),sort_keys=True).encode()+b'\n',0o600)
        run('systemctl','enable','--now','dawn-fleet-update.timer')
    except Exception:
        if pending.exists():
            run('systemctl','stop','dawn-orders.service','dawn-fleet.service')
            run('/usr/bin/python3','-I',str(FLEET/'fleet_recover.py'),'--recover')
            run('systemctl','start','dawn-fleet.service','dawn-orders.service')
            wait_health()
        print('Permanent arming held; previous release or committed generation preserved. Review the encrypted arm receipt.')
        raise
    print('Permanent drone agent armed. Signed releases and private attention reports will poll the broker automatically.')

if __name__=='__main__':
    try:main()
    except (OSError,RuntimeError,ValueError,TypeError,KeyError,subprocess.SubprocessError,http.client.HTTPException):
        print('Permanent drone arming stopped; do not retry an uncertain transition without checking receipts.',file=sys.stderr)
        sys.exit(1)
