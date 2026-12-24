#!/usr/bin/env python3
"""One-time owner opt-in to a fixed, broker-authenticated GitHub preparation upgrade."""
import base64, fcntl, hashlib, http.client, json, os, re, secrets, ssl, stat, subprocess, sys, tempfile, time
from pathlib import Path

PIN='e65d68d010675ce1285b68f42a900312488d141375df3045d610e700663ffb14'
OLD='580f3e898893e08777b564fd54cee6cec76fa5682cd83d5104eba3aee5cc3a34'
FILES={'supervise.sh': '58c4ee822b26eebe629074aa54441bf933ed5407dd3f4ad868d17458c1678cf6', 'prebuild_policy.py': 'cba8ef9a75a3ac188a3848253182a5225223dab95529273dc99a3bb36e920370', 'prepare_receipt.py': '992158a4dbb654d4fd19a657869d591434bd8dc4a9b7ff4be817bd249ed2ebcb'}
FLEET=Path('/opt/dawn-fleet/worker/fleet')
STATE=Path('/etc/dawn-fleet/state')
RECEIPT=STATE/'github-prep-v1'
IDENTITY=Path('/etc/dawn-worker')

def need(ok,message):
    if not ok: raise RuntimeError(message)
def sha(b):return hashlib.sha256(b).hexdigest()
def run(*cmd):
    return subprocess.check_output(cmd,text=True,timeout=60).strip()
def safe(path):
    info=path.lstat()
    need(stat.S_ISREG(info.st_mode) and info.st_uid==0 and not info.st_mode&0o022,'Unsafe local file')
    return path.read_bytes()
def atomic(path,data,mode):
    fd,tmp=tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as out:
            os.fchmod(out.fileno(),mode);out.write(data);out.flush();os.fsync(out.fileno())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
def validate(raw):
    need(sha(raw)==PIN,'Broker preparation bundle checksum mismatch')
    b=json.loads(raw)
    need(type(b) is dict and set(b)=={'version','predecessor','files','sha256'}
         and type(b['version']) is int and b['version']==1 and b['predecessor']==OLD
         and b['sha256']==FILES and set(b['files'])==set(FILES),'Unreviewed preparation bundle')
    data={name:s.encode() for name,s in b['files'].items()}
    need(all(sha(data[name])==FILES[name] for name in FILES),'Preparation source checksum mismatch')
    return data
def fetch():
    fp=safe(IDENTITY/'fingerprint').decode().strip()
    need(re.fullmatch('[a-f0-9]{64}',fp),'Identity fingerprint missing')
    ctx=ssl.create_default_context()
    ctx.load_cert_chain(str(IDENTITY/'worker.crt'),str(IDENTITY/'worker.key'))
    conn=http.client.HTTPSConnection('broker.dawnbringer.net',timeout=15,context=ctx)
    try:
        conn.request('POST','/exchange',json.dumps(dict(fp=fp,prepare_bundle_v=1)),{'Content-Type':'application/json'})
        r=conn.getresponse();data=r.read(131073)
        need(r.status==200 and len(data)<=131072,'Broker preparation delivery not enabled')
        obj=json.loads(data)
        need(type(obj) is dict and set(obj)=={'bundle'},'Unexpected response')
        return validate(base64.b64decode(obj['bundle'],validate=True))
    finally:conn.close()

def services():
    rows=run('docker','ps','--filter','label=com.docker.compose.project=dawn-ci',
             '--format','{{.Label "com.docker.compose.service"}}').splitlines()
    return sorted(rows)

def active():
    return run('systemctl','is-active','dawn-vault.service','docker.service','dawn-fleet.service','dawn-orders.service').splitlines()==['active']*4

def main():
    need(os.geteuid()==0 and sys.argv[1:]==['--arm'],'Run with sudo python3 -I arm_prepare.py --arm')
    lock=Path('/run/dawn-drone-bootstrap.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    need(FLEET.resolve()==FLEET and STATE.resolve()==STATE and active(),'Existing verified fleet expected')
    for p in (Path('/srv/dawn-vault'),Path('/etc/dawn-fleet'),Path('/var/lib/docker')):
        run('mountpoint','-q',str(p))
        need(run('findmnt','-n','-o','MAJ:MIN','-T',str(p))==run('findmnt','-n','-o','MAJ:MIN','-T','/srv/dawn-vault'),'Encrypted mounts required')
    if os.path.lexists(RECEIPT):
        previous=json.loads(safe(RECEIPT))
        need(previous['bundle']==PIN and previous['source']==FILES and all(sha(safe(FLEET/n))==h for n,h in FILES.items()),'Existing arming differs')
        print('GitHub preparation already armed');return
    old=safe(FLEET/'supervise.sh')
    need(sha(old)==OLD and all(not os.path.lexists(FLEET/n) for n in FILES if n!='supervise.sh'),'Unexpected installed source')
    need(services()==['gateway','node','site'],'Additional or missing containers; drain first')
    sample=json.loads(safe(Path('/run/dawn-fleet/node.json')))
    need(sample['active']=='' and 0<=time.time()-sample['stamp']<=25,'Active or stale worker sample')
    data=fetch()
    with tempfile.TemporaryDirectory(dir='/opt') as tmp:
        t=Path(tmp)
        for n,b in data.items():(t/n).write_bytes(b)
        run('bash','-n',str(t/'supervise.sh'))
        compile(data['prebuild_policy.py'],'prebuild_policy.py','exec')
    backup=Path(tempfile.mkdtemp(prefix='dawn-github-prep-backup.',dir='/opt'))
    atomic(backup/'supervise.sh',old,0o600)
    started=False
    try:
        started=True
        run('systemctl','stop','dawn-orders.service','dawn-fleet.service')
        for n,b in data.items():atomic(FLEET/n,b,0o644)
        run('systemctl','start','dawn-fleet.service','dawn-orders.service')
        for _ in range(30):
            try:
                if active() and services()==['gateway','node','site']:break
            except subprocess.SubprocessError:pass
            time.sleep(2)
        else:raise RuntimeError('Fleet did not return to standby')
        atomic(RECEIPT,json.dumps(dict(bundle=PIN,source=FILES,verified=int(time.time())),sort_keys=True).encode()+b'\n',0o600)
    except Exception:
        if started:
            subprocess.run(['systemctl','stop','dawn-orders.service','dawn-fleet.service'],check=False,timeout=60)
            atomic(FLEET/'supervise.sh',old,0o644)
            for n in FILES:
                if n!='supervise.sh':(FLEET/n).unlink(missing_ok=True)
            subprocess.run(['systemctl','start','dawn-fleet.service','dawn-orders.service'],check=True,timeout=60)
            print('Original fleet restored; backup retained.')
        raise
    print('GitHub preparation armed. Broker role approval can trigger the fixed runner image build; no job grant supplied.')

if __name__=='__main__':
    try:main()
    except (OSError,ValueError,TypeError,RuntimeError,subprocess.SubprocessError,http.client.HTTPException) as e:
        print('GitHub preparation arming stopped:',str(e),file=sys.stderr)
        sys.exit(1)
