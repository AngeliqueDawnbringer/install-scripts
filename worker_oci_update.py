#!/usr/bin/python3
"""Interim signed production OCI consumer for one existing legacy mail worker."""
import base64,fcntl,hashlib,json,os,platform,re,signal,stat,subprocess,sys,time
from pathlib import Path
APP=Path('/opt/dawn-worker')
STATE=Path('/var/lib/dawn-worker-oci')
LOCK=Path('/run/dawn-worker-install.lock')
KEY=STATE/'api-release-public.pem'
PIN=STATE/'api-release-public.sha256'
FLOOR=STATE/'release-floor.json'
BASELINE=STATE/'legacy-baseline.json'
FLOOR_RELEASE=dict(order=[52052932659,1],revision='e0bbb061f649c4ad6ecb54cd6359fe2ebbe7d075adeb2544d2ddd6bf721d9527',envelope_digest='sha256:29f7ed519bc12dfc6b896a3b2a553ba8bbdd510cddb399dcbbc14c1b0f1f2c32',image_digest='sha256:dc0c48274efe8513717d30b22e2cbf1f2dfa5a37aa59697db11b2bef4be0ac80')
LEGACY_REVISION='faad57c278f20ec43b6c4d97c82221dac96d14a28d14c90cc769ebd6e5f72431'
STAGED=Path('/root/worker-oci.py')
COMPOSE_FILE=APP/'worker/compose.yaml'
BROKER='broker.dawnbringer.net'
REGISTRY='ghcr.io/angeliquedawnbringer/'
ENVELOPE=REGISTRY+'dawn-api-release'
WORKER=REGISTRY+'dawn-worker'
PROJECT='dawn-mail-worker'
SERVICE='mail'
ALIAS='dawn-mail-worker-mail:latest'
CERT=Path('/etc/dawn-worker/worker.crt')
CERT_KEY=Path('/etc/dawn-worker/worker.key')
MANAGER=Path('/var/lib/dawn-manager')
NAMES=['dawn-api','dawn-broker','dawn-worker']
D='sha256:[0-9a-f]{64}'

def require(ok,msg):
    if not ok: raise ValueError(msg)

def digest(s):
    return isinstance(s,str) and re.fullmatch(D,s) is not None

def exact_json(raw):
    def pairs(xs):
        result={}
        for k,v in xs:
            require(k not in result,'duplicate json field')
            result[k]=v
        return result
    return json.loads(raw,object_pairs_hook=pairs)

def run(*a,timeout=60,**kwargs):
    # Never include raw docker inspection, credentials or command output in errors.
    p=subprocess.run(a,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,**kwargs)
    require(p.returncode==0,'fixed command failed: '+a[0])
    return p.stdout

def file_bytes(path,limit=131072):
    require(path.resolve(strict=True)==path,'redirected file')
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
    try:
        a=os.fstat(fd)
        require(stat.S_ISREG(a.st_mode) and a.st_uid==0 and not a.st_mode&0o022 and a.st_nlink==1 and a.st_size<=limit,'untrusted file')
        data=os.read(fd,limit+1);b=os.fstat(fd);c=path.lstat()
        fields=lambda x:(x.st_dev,x.st_ino,x.st_uid,x.st_gid,x.st_mode,x.st_nlink,x.st_size,x.st_mtime_ns,x.st_ctime_ns)
        require(len(data)==a.st_size and fields(a)==fields(b)==fields(c),'file changed')
        return data
    finally:os.close(fd)

def trusted_state():
    s=STATE.lstat()
    require(STATE.resolve()==STATE and stat.S_ISDIR(s.st_mode) and s.st_uid==0 and stat.S_IMODE(s.st_mode)==0o700,'untrusted state')
    pin=file_bytes(PIN,256).decode().strip()
    require(re.fullmatch('[0-9a-f]{64}',pin) and hashlib.sha256(file_bytes(KEY,16384)).hexdigest()==pin,'API release public key pin mismatch')
    return pin

def desired_object(body):
    fields={'schema','component','envelope_digest','source_revision','run','attempt'}
    require(isinstance(body,dict) and set(body)==fields
       and body['schema']=='dawn-owner-interim-worker-release-v1' and body['component']=='mail'
       and digest(body['envelope_digest']) and isinstance(body['source_revision'],str)
       and re.fullmatch('[a-f0-9]{40}|[a-f0-9]{64}',body['source_revision'])
       and all(type(body[k]) is int and body[k]>0 for k in ('run','attempt')),'invalid interim desired release')
    return body

def signature(raw,sig):
    # Existing signed API release key (public bytes only). No key generation.
    trusted_state()
    m=os.memfd_create('dawn-release-message');s=os.memfd_create('dawn-release-signature')
    try:
        os.write(m,raw);os.write(s,sig);os.lseek(m,0,os.SEEK_SET);os.lseek(s,0,os.SEEK_SET)
        run('openssl','pkeyutl','-verify','-rawin','-pubin','-inkey',str(KEY),
            '-in',f'/proc/self/fd/{m}','-sigfile',f'/proc/self/fd/{s}',pass_fds=(m,s))
    finally:os.close(m);os.close(s)

def verify_envelope(labels,desired,verify=signature,now=None):
    if now is None:now=time.time()
    desired_object(desired)
    require(isinstance(labels,dict),'missing release labels')
    for k in ('net.dawn.release','net.dawn.signature'):
        require(isinstance(labels.get(k),str) and len(labels[k])<=16384,'invalid release labels')
    raw=base64.b64decode(labels['net.dawn.release'],validate=True)
    sig=base64.b64decode(labels['net.dawn.signature'],validate=True)
    require(len(sig)==64 and len(raw)<=12288,'invalid signed release')
    verify(raw,sig)
    v=exact_json(raw)
    fields={'bases','environment','version','names','component','branch','repo','sha','run','attempt','time','images','runtimes'}
    require(isinstance(v,dict) and set(v)==fields
       and v['environment']=='production' and v['component']=='api' and v['branch']=='staging'
       and v['repo']=='AngeliqueDawnbringer/dawnbringer-api' and v['names']==NAMES
       and v['sha']==desired['source_revision'] and v['run']==desired['run'] and v['attempt']==desired['attempt']
       and all(type(v[k]) is int and v[k]>0 for k in ('run','attempt','time'))
       and v['time']<=now+300 and isinstance(v['version'],str)
       and re.fullmatch(r'20[0-9]{2}\.[0-9]{2}\.[0-9]{2}-[0-9]{3,}\.[0-9]+',v['version'])
       and isinstance(v['images'],list) and len(v['images'])==3 and all(digest(x) for x in v['images']),
       'release signature scope mismatch')
    return dict(order=[v['run'],v['attempt']],version=v['version'],revision=v['sha'],
                envelope_digest=desired['envelope_digest'],image_digest=v['images'][2])

def docker(*a,timeout=60):
    return run('docker',*a,timeout=timeout)

def image(ref):
    rows=exact_json(docker('image','inspect',ref))
    require(isinstance(rows,list) and len(rows)==1 and digest(rows[0].get('Id')),'unexpected image identity')
    return rows[0]

def production_release(verify=signature):
    # Owner-approved interim route. The sole mutable name is the signed
    # production pointer; all payload/image identity is verified by digest.
    pointer=ENVELOPE+':production'
    docker('pull',pointer,timeout=35)
    i=image(pointer)
    refs=[r for r in i.get('RepoDigests',[]) if isinstance(r,str) and r.startswith(ENVELOPE+'@')]
    require(len(refs)==1 and digest(refs[0].split('@',1)[1]),'exact envelope digest not returned')
    immutable=image(refs[0])
    require(immutable['Id']==i['Id'] and refs[0] in immutable.get('RepoDigests',[]),'envelope alias changed')
    labels=immutable['Config']['Labels']
    require(isinstance(labels.get('net.dawn.release'),str) and len(labels['net.dawn.release'])<=16384,'oversize release label')
    raw=base64.b64decode(labels['net.dawn.release'],validate=True)
    require(len(raw)<=12288,'oversize release')
    v=exact_json(raw)
    order=desired_object(dict(schema='dawn-owner-interim-worker-release-v1',component='mail',
        envelope_digest=refs[0].split('@',1)[1],source_revision=v['sha'],run=v['run'],attempt=v['attempt']))
    return verify_envelope(labels,order,verify=verify)


def enforce_floor(desired,floor):
    require(floor==FLOOR_RELEASE,'commissioned floor mismatch')
    require(desired['order']>=floor['order'],'release predates commissioned floor')
    if desired['order']==floor['order']:
        require(all(desired.get(k)==v for k,v in floor.items()),'commissioned release identity mismatch')

def check_baseline():
    b=read_record(BASELINE)
    require(isinstance(b,dict) and set(b)=={'legacy_revision','image_id'} and b['legacy_revision']==LEGACY_REVISION and digest(b['image_id']),'missing legacy baseline')
    applied=read_record(STATE/'applied.json')
    if not applied:
        require(current()==b['image_id'],'legacy running image differs from commissioned baseline')

def pull_worker(desired):
    ref=WORKER+'@'+desired['image_digest']
    docker('pull',ref,timeout=300);i=image(ref)
    require(ref in i.get('RepoDigests',[]) and i['Config']['Labels'].get('org.opencontainers.image.revision')==desired['revision'],'worker image identity mismatch')
    arch={'x86_64':'amd64','aarch64':'arm64'}.get(platform.machine())
    require(arch is not None and i.get('Os')=='linux' and i.get('Architecture')==arch,'worker architecture mismatch')
    return i['Id']

def compose(*a,timeout=60):
    return docker('compose','-p',PROJECT,'-f',str(COMPOSE_FILE),*a,timeout=timeout)

def current(*,alias=True):
    ids=compose('ps','-q',SERVICE).decode().split()
    require(len(ids)==1,'expected exactly one running mail container')
    rows=exact_json(docker('container','inspect',ids[0]))
    require(isinstance(rows,list) and len(rows)==1,'unexpected container result')
    c=rows[0];cfg=c['Config'];hc=c['HostConfig']
    labels=cfg['Labels'];mounts=c['Mounts']
    require(c['State']['Running'] and digest(c['Image']) and labels.get('com.docker.compose.project')==PROJECT
        and labels.get('com.docker.compose.service')==SERVICE and cfg['Image'] in (ALIAS,ALIAS.removesuffix(':latest'))
        and hc['ReadonlyRootfs'] is True and hc['Privileged'] is False
        and 'ALL' in hc.get('CapDrop',[]) and 'no-new-privileges:true' in hc.get('SecurityOpt',[])
        and not hc.get('PortBindings') and len(mounts)==1
        and mounts[0]['Source']=='/etc/dawn-worker' and mounts[0]['Destination']=='/run/secrets'
        and mounts[0]['RW'] is False,'unexpected worker configuration')
    if alias:require(image(ALIAS)['Id']==c['Image'],'worker alias differs from running image')
    return c['Image']

def healthy(expected=None):
    try:
        if expected is not None and current()!=expected:return False
        compose('exec','-T',SERVICE,'python','-B','-c',
            'import pathlib,time; p=pathlib.Path("/tmp/heartbeat"); assert p.is_file() and 0<=time.time()-p.stat().st_mtime<60')
        return True
    except (ValueError,KeyError,TypeError,OSError,subprocess.SubprocessError):return False

def wait_health(expected):
    for _ in range(30):
        if healthy(expected):return
        time.sleep(2)
    raise ValueError('worker did not confirm authenticated broker exchange')

def record(path,obj):
    tmp=STATE/(path.name+'.tmp')
    fd=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb') as f:
        f.write((json.dumps(obj,sort_keys=True,separators=(',',':'))+'\n').encode());f.flush();os.fsync(f.fileno())
    os.replace(tmp,path)
    d=os.open(STATE,os.O_DIRECTORY);os.fsync(d);os.close(d)

def read_record(path):
    if not path.exists():return None
    return exact_json(file_bytes(path))

def recreate(image_id):
    require(digest(image_id) and image(image_id)['Id']==image_id,'rollback image missing')
    docker('tag',image_id,ALIAS)
    compose('up','-d','--no-deps','--no-build','--pull','never','--force-recreate',SERVICE,timeout=120)
    wait_health(image_id)

def transition(desired,image_id):
    applied=STATE/'applied.json';pending=STATE/'pending.json';failed=STATE/'failed.json'
    previous=read_record(applied)
    candidate=desired['order']
    if previous:
        require(isinstance(previous.get('order'),list) and candidate>=previous['order'],'release rollback denied')
        require(previous.get('image_id')==current(),'prior applied receipt does not match running worker')
        if candidate==previous['order']:
            require(previous['envelope_digest']==desired['envelope_digest'] and previous['image_digest']==desired['image_digest']
                and previous['image_id']==current() and healthy(current()),'applied receipt drift')
            return 'already verified'
    earlier=read_record(failed)
    require(not earlier or candidate>earlier['order'],'wait for newer signed release after failure')
    old=current();require(healthy(old),'existing authenticated worker not healthy')
    if old==image_id:
        record(applied,dict(desired,image_id=image_id,previous_image_id=old,verified_at=int(time.time())))
        return 'already running exact signed image'
    rollback='dawn-mail-worker-oci-rollback:'+old.split(':')[1]
    docker('tag',old,rollback)
    require(image(rollback)['Id']==old,'rollback image retention failed')
    txn=dict(desired,old_image_id=old,image_id=image_id,started=int(time.time()))
    record(pending,txn)
    try:
        recreate(image_id)
        require(current()==image_id,'candidate image mismatch')
        record(applied,dict(desired,image_id=image_id,previous_image_id=old,verified_at=int(time.time())))
    except BaseException:
        recreate(old)
        record(failed,dict(desired,image_id=image_id,restored_image_id=old,verified_at=int(time.time())))
        pending.unlink()
        raise
    pending.unlink()
    return 'applied and verified'

def recover_pending():
    p=STATE/'pending.json'
    txn=read_record(p)
    if txn is None:return
    desired_fields={'order','version','revision','envelope_digest','image_digest'}
    require(isinstance(txn,dict) and set(txn)==desired_fields|{'old_image_id','image_id','started'}
        and isinstance(txn['order'],list) and len(txn['order'])==2 and all(type(x) is int and x>0 for x in txn['order'])
        and all(digest(txn[k]) for k in ('old_image_id','image_id','envelope_digest','image_digest'))
        and isinstance(txn['revision'],str) and re.fullmatch('[a-f0-9]{40}|[a-f0-9]{64}',txn['revision'])
        and type(txn['started']) is int and txn['started']>0,'uncertain pending receipt')
    old,new=txn['old_image_id'],txn['image_id']
    # A missing/stopped service after an interrupted recreate is deliberately
    # HOLD for inspection. No automatic recreation from an absent service.
    require(current(alias=False) in (old,new) and image(ALIAS)['Id'] in (old,new),'uncertain existing worker identity; manual recovery required')
    accepted=read_record(STATE/'applied.json')
    if accepted and accepted.get('order')==txn['order'] and accepted.get('image_id')==new:
        require(all(accepted.get(k)==txn[k] for k in desired_fields) and current()==new and healthy(new),'uncertain completed receipt')
        p.unlink();return
    recreate(old)
    record(STATE/'failed.json',dict({k:txn[k] for k in desired_fields},image_id=new,restored_image_id=old,verified_at=int(time.time())))
    p.unlink()

def guard(*,allow_pending=False):
    require(os.geteuid()==0,'root required')
    trusted_state()
    require(not (MANAGER/'pending').exists() and not (MANAGER/'allowed_signers').exists(),'legacy management updater may compete')
    # Exact baseline Compose file, no local override or unrelated service changes.
    require(hashlib.sha256(file_bytes(COMPOSE_FILE)).hexdigest()==COMPOSE_SHA,'Compose baseline mismatch')
    require(not any(STATE.glob('*.tmp')),'prior operation uncertain; inspect before retry')
    if allow_pending and (STATE/'pending.json').exists():return
    require(not (STATE/'pending.json').exists(),'prior operation uncertain')
    require(healthy(current()),'existing worker not healthy')
    check_baseline()

COMPOSE_SHA='6fac47530febe3af640a90bc597bf4c246be046f7c1ead4ea0feda450c43b419'
ORIGINAL_UPDATERS={'272d840a36c7f0e4b9b992e475e3a30688c6daf6744f2427f869983aa5f317ff',
                   '129f297af7c4a9a10076ab0e99c3af9f7b6e84140fe191941ce3e7d382cb1'}
UPDATER=APP/'update.sh'
BACKUP=APP/'update.sh.before-oci-interim'
INSTALLED=APP/'oci-update.py'
TIMER='dawn-worker-update.timer'
SERVICE_UNIT='dawn-worker-update.service'
UNIT_DIR=Path('/etc/systemd/system')
DROP_DIR=UNIT_DIR/(TIMER+'.d')
DROP=DROP_DIR/'90-oci-interim.conf'
UNIT_HASH='d1d5c17a2368b79a1febb70808a9b0523b8884cc6c9d975928e34e5b1001f856'
TIMER_HASH='d9d0a805c8048ab3dd7cc0d88b2f59ec9b61a65968fa2f0d57bbb7a42d3e7250'
WRAPPER=b'#!/bin/bash\nexec /usr/bin/python3 -I /opt/dawn-worker/oci-update.py --update\n'
TIMER_OVERRIDE=b'[Timer]\nOnCalendar=\nOnCalendar=*-*-* *:00/2:00 UTC\nRandomizedDelaySec=0\nAccuracySec=1s\nPersistent=false\n'

def sha(raw):return hashlib.sha256(raw).hexdigest()

def system(*args):return run('systemctl',*args).decode().strip()

def show(unit,prop):return system('show',unit,'-p',prop,'--value')

def install_preflight():
    require(os.geteuid()==0,'root required')
    parent=APP.lstat()
    require(stat.S_ISDIR(parent.st_mode) and parent.st_uid==0 and not parent.st_mode&0o022 and APP.resolve()==APP,'untrusted app')
    require(not (MANAGER/'pending').exists() and not (MANAGER/'allowed_signers').exists(),'legacy management updater may compete')
    require(sha(file_bytes(COMPOSE_FILE))==COMPOSE_SHA,'Compose baseline mismatch')
    require(sha(file_bytes(UPDATER)) in ORIGINAL_UPDATERS,'unexpected installed worker updater')
    require(not any(p.exists() or p.is_symlink() for p in (STATE,BACKUP,INSTALLED,DROP_DIR)),'existing interim state; inspect before retry')
    require(show(SERVICE_UNIT,'FragmentPath')==str(UNIT_DIR/SERVICE_UNIT)
        and show(TIMER,'FragmentPath')==str(UNIT_DIR/TIMER)
        and not show(SERVICE_UNIT,'DropInPaths') and not show(TIMER,'DropInPaths')
        and sha(file_bytes(UNIT_DIR/SERVICE_UNIT))==UNIT_HASH and sha(file_bytes(UNIT_DIR/TIMER))==TIMER_HASH,
        'unexpected service or timer')
    require(show(SERVICE_UNIT,'ActiveState') in ('inactive','failed')
        and show(TIMER,'ActiveState')=='active' and show(TIMER,'UnitFileState')=='enabled',
        'existing update service/timer not ready')
    require(file_bytes(APP/'revision',256).decode().strip()==LEGACY_REVISION,'legacy source revision differs from owner readback')
    old_id=current()
    require(digest(old_id) and healthy(old_id),'existing worker not healthy')
    return old_id

def create(path,raw,mode):
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,mode)
    with os.fdopen(fd,'wb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
    d=os.open(path.parent,os.O_DIRECTORY);os.fsync(d);os.close(d)

def replace_file(path,raw,mode):
    temp=path.with_name(path.name+'.oci-tmp')
    create(temp,raw,mode)
    os.replace(temp,path)
    d=os.open(path.parent,os.O_DIRECTORY);os.fsync(d);os.close(d)

def public_probe(public):
    """Authenticate candidate and registry before any timer/source/state mutation."""
    fd=os.memfd_create('dawn-api-public')
    try:
        os.write(fd,public);os.lseek(fd,0,os.SEEK_SET)
        path=f'/proc/self/fd/{fd}'
        info=run('openssl','pkey','-pubin','-in',path,'-text','-noout',pass_fds=(fd,))
        require(info.startswith(b'ED25519 Public-Key:'),'expected Ed25519 public key')
        def verify(raw,sig):
            m=os.memfd_create('dawn-release-message');z=os.memfd_create('dawn-release-signature')
            try:
                os.write(m,raw);os.write(z,sig);os.lseek(m,0,0);os.lseek(z,0,0);os.lseek(fd,0,0)
                run('openssl','pkeyutl','-verify','-rawin','-pubin','-inkey',path,'-in',f'/proc/self/fd/{m}',
                    '-sigfile',f'/proc/self/fd/{z}',pass_fds=(fd,m,z))
            finally:os.close(m);os.close(z)
        release=production_release(verify=verify)
        enforce_floor(release,FLOOR_RELEASE)
        pull_worker(release)
        return release
    finally:os.close(fd)

def install():
    require(Path(__file__)==STAGED,'run only from independently checksum-verified root stage')
    source=file_bytes(STAGED,65536)
    require(STAGED.parent.lstat().st_uid==0 and not STAGED.parent.lstat().st_mode&0o022,'untrusted installer stage')
    baseline=install_preflight()
    key_path=Path(input('Path to already verified API release PUBLIC PEM: ').strip()).resolve(strict=True)
    public=key_path.read_bytes()
    require(len(public)<=16384 and b'PRIVATE KEY' not in public and b'BEGIN PUBLIC KEY' in public,'expected a public PEM only')
    first=input('Independently confirmed public PEM SHA256 first 32 hex characters: ').strip()
    second=input('Independently confirmed public PEM SHA256 last 32 hex characters: ').strip()
    expected=first+second
    require(re.fullmatch('[0-9a-f]{32}',first) and re.fullmatch('[0-9a-f]{32}',second) and sha(public)==expected,'public key SHA256 mismatch')
    require(input('Type INSTALL DRONE2 WORKER ONLY: ').strip()=='INSTALL DRONE2 WORKER ONLY','not approved')
    # Recheck after the owner has reviewed the exact target and public key.
    require(install_preflight()==baseline,'legacy running worker changed during approval')
    old=file_bytes(UPDATER)
    require(len(source)<=65536 and sha(old) in ORIGINAL_UPDATERS,'unexpected installer source')
    release=public_probe(public)
    # Pull authorization and actual signature/native image were verified without changing the existing worker.
    require(install_preflight()==baseline and file_bytes(STAGED,65536)==source,'legacy worker or staged source changed during probe')
    stopped=False;replaced=False;drop_written=False
    try:
        # Only this existing timer is changed. No service is killed and no other unit is touched.
        system('stop',TIMER);stopped=True
        require(show(SERVICE_UNIT,'ActiveState') in ('inactive','failed'),'worker update became active')
        STATE.mkdir(mode=0o700)
        create(KEY,public,0o600);create(PIN,(expected+'\n').encode(),0o600)
        record(FLOOR,FLOOR_RELEASE)
        record(BASELINE,dict(legacy_revision=LEGACY_REVISION,image_id=baseline))
        trusted_state()
        # Exact already-probed public key is now in protected local custody.
        create(BACKUP,old,0o700)
        create(INSTALLED,source,0o700)
        replace_file(UPDATER,WRAPPER,0o755);replaced=True
        DROP_DIR.mkdir(mode=0o755)
        create(DROP,TIMER_OVERRIDE,0o644);drop_written=True
        system('daemon-reload')
        require(show(TIMER,'DropInPaths')==str(DROP)
            and show(SERVICE_UNIT,'FragmentPath')==str(UNIT_DIR/SERVICE_UNIT)
            and not show(SERVICE_UNIT,'DropInPaths'),'effective timer or service mismatch')
        system('start',TIMER)
        require(show(TIMER,'ActiveState')=='active','interim timer did not start')
        print('Interim signed worker updater installed; next two-minute check uses exact signed release',release['version'])
    except BaseException:
        if stopped:
            # Never reactivate legacy Git updater automatically on a failed commissioning.
            try:system('stop',TIMER)
            except Exception:pass
        if replaced or (UPDATER.exists() and file_bytes(UPDATER)==WRAPPER):
            replace_file(UPDATER,old,0o755)
        if drop_written:
            DROP.unlink()
            system('daemon-reload')
        print('HOLD installation; timer left paused where touched; retained partial evidence, inspect before retry.')
        raise

def needs_image(desired):
    earlier=read_record(STATE/'applied.json')
    if earlier:
        require(desired['order']>=earlier['order'],'older release refused')
        require(earlier.get('image_id')==current(),'prior applied receipt drift')
        if desired['order']==earlier['order']:
            require(all(desired.get(k)==earlier.get(k) for k in desired) and healthy(earlier['image_id']),'signed release changed or worker unhealthy')
            print('No newer signed worker release',desired['version'],flush=True)
            return False
    failed=read_record(STATE/'failed.json')
    if failed:
        require(desired['order']>=failed['order'],'older release refused')
        if desired['order']==failed['order']:
            require(all(desired.get(k)==failed.get(k) for k in desired),'failed release digest changed')
            print('Waiting for newer signed worker release after verified rollback',flush=True)
            return False
    return True

def main():
    def interrupted(*_):raise InterruptedError('worker update interrupted')
    signal.signal(signal.SIGTERM,interrupted)
    signal.signal(signal.SIGINT,interrupted)
    os.umask(0o077)
    os.environ.clear()
    os.environ.update(PATH='/usr/sbin:/usr/bin:/sbin:/bin',HOME='/root',DOCKER_CONFIG='/root/.docker',COMPOSE_DISABLE_ENV_FILE='1',DOCKER_HOST='unix:///var/run/docker.sock')
    action=sys.argv[1:]
    require(action in (['--update'],['--install'],['--preflight']),'only fixed actions')
    with LOCK.open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            if action==['--update']:
                print('Worker update already active; skipped.');return
            raise
        if action==['--preflight']:
            install_preflight();print('Existing one mail worker and exact legacy timer verified; no changes.');return
        if action==['--install']:
            install();return
        guard(allow_pending=True)
        recover_pending()
        guard()
        desired=production_release()
        enforce_floor(desired,read_record(FLOOR))
        if not needs_image(desired):return
        candidate=pull_worker(desired)
        # Confirm the current signed pointer did not move while pulling the image.
        require(production_release()==desired,'signed production pointer changed during pull')
        guard()
        print(transition(desired,candidate),desired['version'],desired['revision'],candidate,flush=True)
if __name__=='__main__':
    try:main()
    except Exception as e:
        print('HOLD worker OCI update:',type(e).__name__,flush=True)
        if (STATE/'pending.json').exists():print('Pending receipt retained; absent/stopped worker requires exact manual recovery. No blind retry.',flush=True)
        sys.exit(1)
