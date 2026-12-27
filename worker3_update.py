#!/usr/bin/python3
"""Separate two-minute signed OCI updater for a fresh standalone Drone3."""
import fcntl,hashlib,json,os,re,signal,stat,subprocess,sys,time,types
from pathlib import Path
STATE=Path('/var/lib/dawn-worker-drone3')
LIVE=STATE/'secrets'
STAGE=Path('/root/worker3-update.py')
INSTALLED=STATE/'update.py'
VERIFIER=STATE/'release-verifier.py'
REVIEWED=Path('/root/worker-oci.py')
REVIEWED_SHA='e2916c0c9863515cc8254a48c8eb38efd5d38824e0c607213de9b7220e349662'
KEY=STATE/'api-release-public.pem';PIN=STATE/'api-release-public.sha256'
APPLIED=STATE/'applied.json';PENDING=STATE/'update-pending.json';FAILED=STATE/'update-failed.json'
LOCK=Path('/run/dawn-worker-drone3.lock')
NAME='dawn-worker-drone3';LABEL='net.dawn.worker.instance'
NETWORK='dawn-worker-drone3-net'
SERVICE='dawn-worker3-update.service';TIMER='dawn-worker3-update.timer'
UNIT=Path('/etc/systemd/system')
D='sha256:[a-f0-9]{64}';ID='[a-f0-9]{64}'
WORKER='ghcr.io/angeliquedawnbringer/dawn-worker'
FIELDS={'order','version','revision','envelope_digest','image_digest'}
SERVICE_RAW=b"""[Unit]
Description=Signed OCI update of standalone Dawn worker 3
After=docker.service
[Service]
Type=oneshot
ExecStart=/usr/bin/python3 -I /var/lib/dawn-worker-drone3/update.py --update
TimeoutStartSec=12min
"""
TIMER_RAW=b"""[Unit]
Description=Check standalone Dawn worker 3 for signed release
[Timer]
OnCalendar=*-*-* *:00/2:00 UTC
AccuracySec=1s
RandomizedDelaySec=0
Persistent=false
[Install]
WantedBy=timers.target
"""
class Hold(ValueError):pass
def require(ok,why):
    if not ok:raise Hold(why)
def call(*args,timeout=60):
    p=subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout)
    require(p.returncode==0,'fixed command failed: '+args[0])
    return p.stdout
def sha(x):return hashlib.sha256(x).hexdigest()
def protected(path,mode=None,gid=None):
    a=path.lstat()
    require(path.resolve()==path and stat.S_ISREG(a.st_mode) and a.st_uid==0 and a.st_nlink==1 and not a.st_mode&0o022 and a.st_size<=131072,'unsafe protected file')
    if mode is not None:require(stat.S_IMODE(a.st_mode)==mode,'unsafe file mode')
    if gid is not None:require(a.st_gid==gid,'unsafe file group')
    x=path.read_bytes();b=path.lstat();require(a==b and len(x)==a.st_size,'file changed');return x
CERT_MARGIN=900
def openssl(*args,body=None):
    p=subprocess.run(['openssl',*args],input=body,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=15)
    require(p.returncode==0,'worker certificate validation failed')
    return p.stdout
def verify_chain(ca,issuer,leaf,fp):
    actual=openssl('x509','-noout','-subject','-nameopt','RFC2253',body=leaf).decode().strip()
    pub=openssl('x509','-noout','-pubkey',body=leaf)
    require(actual=='subject=CN=dawn-'+fp[:16] and sha(openssl('pkey','-pubin','-outform','DER',body=pub))==fp,'issued identity mismatch')
    extensions=openssl('x509','-noout','-ext','basicConstraints,extendedKeyUsage',body=leaf).decode()
    require(re.search(r'X509v3 Basic Constraints:[^\n]*\n\s*CA:FALSE\s*(?:\n|$)',extensions) is not None
       and re.search(r'X509v3 Extended Key Usage:[^\n]*\n\s*TLS Web Client Authentication\s*(?:\n|$)',extensions) is not None,'leaf must be explicitly non-CA and clientAuth only')
    openssl('x509','-noout','-checkend',str(CERT_MARGIN),body=leaf)
    fds=[]
    try:
        for obj in (ca,issuer,leaf):
            fd=os.memfd_create('drone3-cert');fds.append(fd);os.write(fd,obj);os.lseek(fd,0,os.SEEK_SET)
        paths=[f'/proc/self/fd/{fd}' for fd in fds]
        for at in (int(time.time()),int(time.time())+CERT_MARGIN):
            p=subprocess.run(['openssl','verify','-purpose','sslclient','-attime',str(at),'-trusted',paths[0],'-untrusted',paths[1],paths[2]],pass_fds=tuple(fds),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=15)
            require(p.returncode==0,'certificate chain invalid or insufficient remaining validity')
    finally:
        for fd in fds:os.close(fd)
def certificate_window():
    ca=protected(STATE/'root.pem',0o600);issuer=protected(STATE/'issuer.pem',0o600);leaf=protected(STATE/'leaf.pem',0o600)
    require(sha(ca)==protected(STATE/'root.sha256',0o600).decode().strip(),'fleet CA pin drift')
    key=protected(STATE/'worker.key',0o600)
    require(protected(LIVE/'worker.key',0o440,65532)==key and protected(LIVE/'worker.crt',0o440,65532)==leaf+issuer,'issued worker identity drift')
    fp=sha(openssl('pkey','-pubout','-outform','DER',body=key))
    verify_chain(ca,issuer,leaf,fp)
def state():
    for path,mode,gid in ((STATE,0o700,0),(LIVE,0o750,65532)):
        a=path.lstat()
        require(path.resolve()==path and stat.S_ISDIR(a.st_mode) and a.st_uid==0 and a.st_gid==gid and stat.S_IMODE(a.st_mode)==mode,'unsafe directory')
    require(set(p.name for p in LIVE.iterdir())=={'worker.crt','worker.key'},'unexpected secret inventory')
    require(protected(LIVE/'worker.key',0o440,65532)==protected(STATE/'worker.key',0o600),'local worker key drift')
    ca=protected(STATE/'root.pem',0o600);require(sha(ca)==protected(STATE/'root.sha256',0o600).decode().strip(),'fleet CA pin drift')
    require(protected(LIVE/'worker.crt',0o440,65532)==protected(STATE/'leaf.pem',0o600)+protected(STATE/'issuer.pem',0o600),'issued worker chain drift')
    network()
    require(not PENDING.exists() and not PENDING.is_symlink(),'prior update pending; no automatic retry')
    require(not any(STATE.glob('*.tmp')),'prior operation uncertain')
def new(path,raw,mode=0o600):
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,mode)
    with os.fdopen(fd,'wb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
    d=os.open(path.parent,os.O_DIRECTORY);os.fsync(d);os.close(d)
def write(path,v,replace=False):
    raw=(json.dumps(v,sort_keys=True,separators=(',',':'))+'\n').encode()
    if not replace:new(path,raw);return
    tmp=STATE/(path.name+'.tmp');new(tmp,raw);os.replace(tmp,path)
    d=os.open(STATE,os.O_DIRECTORY);os.fsync(d);os.close(d)
def read(path):return json.loads(protected(path,0o600))
def read_optional(path):
    if not path.exists() and not path.is_symlink():return None
    return read(path)
def release_module(path):
    raw=protected(path)
    require(sha(raw)==REVIEWED_SHA,'reviewed release verifier differs')
    u=types.ModuleType('worker_release_verifier');u.__file__=str(path)
    exec(compile(raw,str(path),'exec'),u.__dict__)
    u.STATE=STATE;u.KEY=KEY;u.PIN=PIN
    return u
def valid(v):
    require(isinstance(v,dict) and set(v)>=FIELDS and isinstance(v['order'],list) and len(v['order'])==2 and all(type(n) is int and n>0 for n in v['order'])
       and re.fullmatch('[a-f0-9]{40}|[a-f0-9]{64}',v['revision']) and all(re.fullmatch(D,v[k]) for k in ('envelope_digest','image_digest')),'invalid signed receipt')
    return v
def check_receipt(v):
    valid(v)
    require(set(v)==FIELDS|{'image_id','container_id','verified_at'} and re.fullmatch(D,v['image_id']) and re.fullmatch(ID,v['container_id']) and type(v['verified_at']) is int and v['verified_at']>0,'invalid applied receipt')
    return v
def network():
    n=read(STATE/'network.json')
    require(set(n)=={'id','name'} and n['name']==NETWORK and re.fullmatch(ID,n['id']),'invalid dedicated network receipt')
    rows=json.loads(call('docker','network','inspect',n['id']))
    require(len(rows)==1 and rows[0]['Id']==n['id'] and rows[0]['Name']==NETWORK and rows[0]['Driver']=='bridge' and rows[0]['Labels'].get(LABEL)=='drone3','dedicated network differs')
    require(all(v.get('Name')==NAME for v in rows[0]['Containers'].values()),'unexpected network participant')
    return n['id']
def current(expected=None,restart='unless-stopped'):
    rows=json.loads(call('docker','container','inspect',NAME))
    require(isinstance(rows,list) and len(rows)==1,'missing worker')
    c=rows[0];cfg=c['Config'];hc=c['HostConfig'];m=c['Mounts']
    require(c['Name']=='/'+NAME and re.fullmatch(ID,c['Id']) and re.fullmatch(D,c['Image'])
       and c['State']['Running'] is True and cfg['Labels'].get(LABEL)=='drone3'
       and re.fullmatch(re.escape(WORKER)+r'@'+D,cfg['Image'])
       and cfg['User']=='65532:65532' and hc['ReadonlyRootfs'] is True and hc['Privileged'] is False
       and hc['CapDrop']==['ALL'] and not hc.get('CapAdd') and 'no-new-privileges:true' in hc['SecurityOpt']
       and hc['Memory']==192*1024**2 and hc['MemorySwap']==192*1024**2 and hc['NanoCpus']==500000000 and hc['PidsLimit']==96
       and hc['NetworkMode'] in (NETWORK,network()) and set(c['NetworkSettings']['Networks'])=={NETWORK} and c['NetworkSettings']['Networks'][NETWORK]['NetworkID']==network() and not hc.get('PortBindings') and not hc.get('Devices')
       and hc['RestartPolicy']['Name']==restart and len(m)==1 and m[0]['Type']=='bind'
       and m[0]['Source']==str(LIVE) and m[0]['Destination']=='/run/secrets' and m[0]['RW'] is False,'unexpected worker identity/configuration')
    if expected is not None:
        require(c['Id']==expected['container_id'] and c['Image']==expected['image_id'] and cfg['Image']==WORKER+'@'+expected['image_digest'],'running worker differs from applied receipt')
    return c
def health(cid):
    try:
        call('docker','exec',cid,'python','-B','-c','import pathlib,time; p=pathlib.Path("/tmp/heartbeat"); assert p.is_file() and 0<=time.time()-p.stat().st_mtime<60',timeout=10)
        return True
    except (ValueError,OSError,subprocess.SubprocessError):return False
def wait(cid):
    for _ in range(30):
        if health(cid):return
        time.sleep(2)
    raise ValueError('worker heartbeat not confirmed')
def command(ref):
    require(re.fullmatch(re.escape(WORKER)+r'@'+D,ref),'immutable worker image required')
    return ['docker','run','-d','--name',NAME,'--label',LABEL+'=drone3','--restart','no','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges:true','--user','65532:65532','--network',NETWORK,'--pids-limit','96','--memory','192m','--memory-swap','192m','--cpus','0.5','--tmpfs','/tmp:size=8m,noexec,nosuid','--log-driver','json-file','--log-opt','max-size=2m','--log-opt','max-file=2','--mount','type=bind,src='+str(LIVE)+',dst=/run/secrets,readonly','--pull','never',ref]
def decide(desired,applied,failed):
    valid(desired);check_receipt(applied)
    require(desired['order']>=applied['order'],'release rollback denied')
    if desired['order']==applied['order']:
        require(all(desired[k]==applied[k] for k in FIELDS),'same release order changed')
        return False
    if failed:
        valid(failed);require(desired['order']>=failed['order'],'older than failed release')
        if desired['order']==failed['order']:
            require(all(desired[k]==failed[k] for k in FIELDS),'same failed release order changed')
            return False
    return True
def known(cid,image_id,restart='unless-stopped'):
    c=current(restart=restart)
    require(c['Id']==cid and c['Image']==image_id,'worker identity changed')
    return c
def remove_known(cid,image_id,restart='unless-stopped'):
    known(cid,image_id,restart=restart)
    call('docker','stop','--time','10',cid,timeout=25)
    rows=json.loads(call('docker','container','inspect',cid))
    require(len(rows)==1 and rows[0]['Name']=='/'+NAME and rows[0]['Id']==cid and rows[0]['Image']==image_id
       and rows[0]['Config']['Labels'].get(LABEL)=='drone3' and rows[0]['State']['Running'] is False,'stopped identity mismatch')
    call('docker','rm',cid)
def create(ref,image_id):
    cid=call(*command(ref),timeout=120).decode().strip()
    require(re.fullmatch(ID,cid),'unexpected container creation output')
    known(cid,image_id,restart='no')
    return cid
def no_container():
    return not call('docker','ps','-a','-q','--filter','name=^/'+NAME+'$').decode().split()
def transition(u,desired,old,new_id):
    current(old);require(health(old['container_id']),'old worker heartbeat missing')
    old_ref=WORKER+'@'+old['image_digest'];ref=WORKER+'@'+desired['image_digest']
    require(u.image(old_ref)['Id']==old['image_id'],'rollback image not retained')
    certificate_window() # fifteen minutes remaining for replacement and rollback, before recording intent
    write(PENDING,dict(desired,old=old,image_id=new_id,started=int(time.time())))
    candidate=None
    certificate_window() # immediately before the first container mutation; failure retains intent, no recovery action
    try:
        remove_known(old['container_id'],old['image_id'])
        candidate=create(ref,new_id);wait(candidate)
        known(candidate,new_id,restart='no');call('docker','update','--restart','unless-stopped',candidate)
        receipt=dict(desired,container_id=candidate,image_id=new_id,verified_at=int(time.time()))
        current(receipt);write(APPLIED,receipt,replace=True)
    except BaseException:
        # Only a successfully identified exact candidate may be removed.
        # Unknown partial/stopped creation or any concurrent drift stays HOLD.
        if candidate is not None:
            # Restart policy may have been enabled just before a receipt write failed.
            card=json.loads(call('docker','container','inspect',candidate))
            require(len(card)==1 and card[0]['HostConfig']['RestartPolicy']['Name'] in ('no','unless-stopped'),'unexpected candidate state')
            remove_known(candidate,new_id,restart=card[0]['HostConfig']['RestartPolicy']['Name'])
        require(no_container(),'uncertain partial worker; manual exact recovery required')
        restored=create(old_ref,old['image_id']);wait(restored)
        known(restored,old['image_id'],restart='no');call('docker','update','--restart','unless-stopped',restored)
        prior=dict(old,container_id=restored,verified_at=int(time.time()))
        current(prior);write(APPLIED,prior,replace=True)
        write(FAILED,dict(desired,restored_image_id=old['image_id']),replace=True)
        PENDING.unlink();raise
    PENDING.unlink();print('Drone3 signed image applied and heartbeat verified',desired['version'],flush=True)
def unit_show(unit,field):return call('systemctl','show',unit,'-p',field,'--value').decode().strip()
def install():
    require(Path(__file__)==STAGE,'run exact root-controlled stage')
    source=protected(STAGE);state()
    old=check_receipt(read(APPLIED));current(old);require(health(old['container_id']),'worker heartbeat missing')
    intent=read(STATE/'start-intent.json')
    require(set(intent)==FIELDS|{'image_id','instance'} and intent['instance']==NAME and all(intent[k]==old[k] for k in FIELDS|{'image_id'}),'initial verified worker receipt differs from start intent')
    raw=protected(REVIEWED);require(sha(raw)==REVIEWED_SHA,'reviewed release verifier differs')
    require(not any(p.exists() or p.is_symlink() for p in (INSTALLED,VERIFIER,UNIT/SERVICE,UNIT/TIMER)),'updater already exists or partial state')
    require(all(unit_show(x,'LoadState')=='not-found' for x in (SERVICE,TIMER)),'existing unit collision')
    u=release_module(REVIEWED);u.trusted_state()
    require(input('Type ENABLE DRONE3 UPDATES ONLY: ').strip()=='ENABLE DRONE3 UPDATES ONLY','not approved')
    state();current(old);require(health(old['container_id']) and protected(STAGE)==source and protected(REVIEWED)==raw,'preflight drift')
    certificate_window()
    new(INSTALLED,source,0o700);new(VERIFIER,raw,0o600)
    new(UNIT/SERVICE,SERVICE_RAW,0o644);new(UNIT/TIMER,TIMER_RAW,0o644)
    call('systemctl','daemon-reload')
    require(all(unit_show(x,'FragmentPath')==str(UNIT/x) and not unit_show(x,'DropInPaths') for x in (SERVICE,TIMER)),'unexpected effective unit')
    try:
        call('systemctl','enable','--now',TIMER)
        require(unit_show(TIMER,'ActiveState')=='active','timer not active')
    except BaseException:
        # Only the newly created timer may be disabled; never alter another unit.
        try:call('systemctl','disable','--now',TIMER)
        except Exception:pass
        raise
    print('Drone3 signed update timer enabled; no other services changed')
def update():
    state();require(protected(UNIT/SERVICE)==SERVICE_RAW and protected(UNIT/TIMER)==TIMER_RAW and all(unit_show(x,'FragmentPath')==str(UNIT/x) and not unit_show(x,'DropInPaths') for x in (SERVICE,TIMER)),'unit drift')
    old=check_receipt(read(APPLIED));current(old);require(health(old['container_id']),'old worker unhealthy')
    u=release_module(VERIFIER);desired=u.production_release();u.enforce_floor(desired,u.FLOOR_RELEASE)
    if not decide(desired,old,read_optional(FAILED)):return
    image_id=u.pull_worker(desired)
    require(u.production_release()==desired,'signed production pointer changed during pull')
    state();current(old);transition(u,desired,old,image_id)
def main():
    require(os.geteuid()==0,'root required')
    def interrupted(*a):raise InterruptedError('update interrupted')
    signal.signal(signal.SIGTERM,interrupted);signal.signal(signal.SIGINT,interrupted)
    os.umask(0o077);os.environ.clear();os.environ.update(PATH='/usr/sbin:/usr/bin:/sbin:/bin',HOME='/root',DOCKER_CONFIG='/root/.docker',DOCKER_HOST='unix:///var/run/docker.sock')
    require(sys.argv[1:] in (['--install'],['--update']),'fixed action required')
    with LOCK.open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:print('Drone3 update busy; skip');return
        if sys.argv[1]=='--install':install()
        else:update()
if __name__=='__main__':
    try:main()
    except Exception as e:
        print('HOLD Drone3 updater:',str(e) if isinstance(e,Hold) else type(e).__name__,flush=True)
        if PENDING.exists():print('Pending receipt retained; exact manual inspection required, no automatic retry.',flush=True)
        sys.exit(1)
