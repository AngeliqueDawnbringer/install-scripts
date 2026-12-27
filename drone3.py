#!/usr/bin/python3
"""Fresh standalone Drone3 worker on an existing PQC cohost."""
import base64,fcntl,hashlib,http.client,json,os,platform,re,shutil,stat,subprocess,sys,time,types
from pathlib import Path
STATE=Path('/var/lib/dawn-worker-drone3')
LIVE=STATE/'secrets'
LOCAL_KEY=STATE/'worker.key'
CSR=STATE/'worker.csr'
ROOT=STATE/'root.pem'
ROOT_PIN=STATE/'root.sha256'
ISSUER=STATE/'issuer.pem'
LEAF=STATE/'leaf.pem'
RELEASE_KEY=STATE/'api-release-public.pem'
RELEASE_PIN=STATE/'api-release-public.sha256'
NETWORK='dawn-worker-drone3-net'
NETWORK_LABEL='net.dawn.worker.instance=drone3'
CONTAINER='dawn-worker-drone3'
APP=Path('/root/worker-oci.py')
APP_SHA='e2916c0c9863515cc8254a48c8eb38efd5d38824e0c607213de9b7220e349662'
LABEL='net.dawn.worker.instance=drone3'
BROKER='api.dawnbringer.net'
GID=65532
class Hold(ValueError):pass
def require(ok,why):
    if not ok:raise Hold(why)
def call(*args,body=None,timeout=30):
    p=subprocess.run(args,input=body,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout)
    require(p.returncode==0,'fixed command failed: '+args[0])
    return p.stdout
def sha(data):return hashlib.sha256(data).hexdigest()
def protected(path,mode=None,gid=None):
    a=path.lstat()
    require(path.resolve()==path and stat.S_ISREG(a.st_mode) and a.st_uid==0 and a.st_nlink==1 and not a.st_mode&0o022 and a.st_size<=131072,'unsafe protected file')
    if mode is not None:require(stat.S_IMODE(a.st_mode)==mode,'unsafe file mode')
    if gid is not None:require(a.st_gid==gid,'unsafe file group')
    raw=path.read_bytes();b=path.lstat()
    require(a==b and len(raw)==a.st_size,'protected file changed')
    return raw
def safe_dir(path,mode,gid=0):
    a=path.lstat()
    require(path.resolve()==path and stat.S_ISDIR(a.st_mode) and a.st_uid==0 and a.st_gid==gid and stat.S_IMODE(a.st_mode)==mode,'unsafe state directory')
def new(path,raw,mode=0o600,gid=0):
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,mode)
    with os.fdopen(fd,'wb') as f:
        os.fchown(f.fileno(),0,gid);os.fchmod(f.fileno(),mode);f.write(raw);f.flush();os.fsync(f.fileno())
    d=os.open(path.parent,os.O_DIRECTORY);os.fsync(d);os.close(d)
def release_module():
    raw=protected(APP)
    require(sha(raw)==APP_SHA,'reviewed signed release verifier differs')
    u=types.ModuleType('worker_release_verifier');u.__file__=str(APP)
    exec(compile(raw,str(APP),'exec'),u.__dict__)
    return u
def resources(meminfo,free):
    found=re.search(r'^MemAvailable:\s+(\d+) kB$',meminfo,re.M)
    require(found is not None and int(found[1])>=512*1024,'need at least 512MiB currently available')
    require(free>=2*1024**3,'need 2GiB available Docker storage')
def preflight():
    require(os.geteuid()==0,'root required')
    require(platform.machine() in ('x86_64','aarch64'),'unsupported architecture')
    for exe in ('docker','openssl'):require(shutil.which(exe),'existing tool missing: '+exe)
    info=json.loads(call('docker','info','--format','{{json .}}'))
    require(info['OSType']=='linux' and not info.get('Swarm',{}).get('LocalNodeState')=='active','unsupported Docker engine')
    root=Path(info['DockerRootDir']);require(root.is_absolute() and root.is_dir(),'unknown Docker storage')
    resources(Path('/proc/meminfo').read_text(),shutil.disk_usage(root).free)
    ids=call('docker','ps','-a','-q','--filter','name=^/'+CONTAINER+'$').decode().split()
    require(not ids,'Drone3 container already exists; inspect, do not overwrite')
    require(not (STATE/'start-intent.json').exists(),'previous start attempt exists; inspect, do not retry')
    networks=call('docker','network','ls','-q','--filter','name=^'+NETWORK+'$').decode().split()
    require(not networks,'Drone3 network already exists; inspect, do not overwrite')
    release_module()
    print('PASS: existing Docker/Linux and capacity, no Drone3 container/network')
def openssl(*args,body=None):return call('openssl',*args,body=body)
def identity():
    pub=openssl('pkey','-in',str(LOCAL_KEY),'-pubout','-outform','DER')
    return sha(pub)
def prepare():
    preflight()
    if not STATE.exists():
        STATE.mkdir(mode=0o700)
        key=openssl('genpkey','-algorithm','EC','-pkeyopt','ec_paramgen_curve:P-256')
        new(LOCAL_KEY,key)
        fp=identity()
        csr=openssl('req','-new','-key',str(LOCAL_KEY),'-subj','/CN=dawn-'+fp[:16],'-addext','extendedKeyUsage=clientAuth','-sha256')
        new(CSR,csr)
    safe_dir(STATE,0o700);protected(LOCAL_KEY,0o600);protected(CSR,0o600)
    fp=identity();print('Drone3 public key SHA256:',fp)
    return fp
def verify_chain(ca,issuer,leaf,fp):
    actual=openssl('x509','-noout','-subject','-nameopt','RFC2253',body=leaf).decode().strip()
    pub=openssl('x509','-noout','-pubkey',body=leaf)
    require(actual=='subject=CN=dawn-'+fp[:16] and sha(openssl('pkey','-pubin','-outform','DER',body=pub))==fp,'issued identity mismatch')
    extensions=openssl('x509','-noout','-ext','basicConstraints,extendedKeyUsage',body=leaf).decode()
    require(re.search(r'X509v3 Basic Constraints:[^\n]*\n\s*CA:FALSE\s*(?:\n|$)',extensions) is not None
       and re.search(r'X509v3 Extended Key Usage:[^\n]*\n\s*TLS Web Client Authentication\s*(?:\n|$)',extensions) is not None,'leaf must be explicitly non-CA and clientAuth only')
    openssl('x509','-noout','-checkend','0',body=leaf)
    fds=[]
    try:
        for obj in (ca,issuer,leaf):
            fd=os.memfd_create('drone3-cert');fds.append(fd);os.write(fd,obj);os.lseek(fd,0,os.SEEK_SET)
        paths=[f'/proc/self/fd/{fd}' for fd in fds]
        p=subprocess.run(['openssl','verify','-purpose','sslclient','-trusted',paths[0],'-untrusted',paths[1],paths[2]],pass_fds=tuple(fds),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=15)
        require(p.returncode==0,'certificate chain invalid')
    finally:
        for fd in fds:os.close(fd)
def enrollment():
    fp=prepare()
    require(not ROOT.exists() and not LIVE.exists(),'existing enrollment/partial certificate state; inspect')
    if input('Type REQUEST DRONE3 ENROLLMENT: ').strip()!='REQUEST DRONE3 ENROLLMENT':return
    stamp=int(time.time())
    proof=openssl('dgst','-sha256','-sign',str(LOCAL_KEY),body=f'dawn-enroll-v1 {fp} {stamp}'.encode())
    data=dict(timestamp=stamp,proof=base64.b64encode(proof).decode(),csr=protected(CSR,0o600).decode())
    conn=http.client.HTTPSConnection(BROKER,timeout=15)
    try:
        conn.request('POST','/v1/worker-enrollment',json.dumps(data),{'Content-Type':'application/json'})
        r=conn.getresponse();raw=r.read(16385);status=r.status
    finally:conn.close()
    if status==202:
        print('Awaiting owner approval of this exact fingerprint: https://api.dawnbringer.net/v1/worker-review/'+fp);return
    require(status==200 and len(raw)<=16384,'enrollment not issued')
    result=json.loads(raw)
    require(set(result)>= {'root','issuer','certificate'},'missing certificate chain')
    ca,issuer,leaf=[openssl('x509','-outform','PEM',body=result[k].encode('ascii')) for k in ('root','issuer','certificate')]
    verify_chain(ca,issuer,leaf,fp)
    # Independently confirm the existing public CA fingerprint; no CA import.
    a=input('Existing trusted fleet CA PEM SHA256 first 32 hex: ').strip()
    b=input('Existing trusted fleet CA PEM SHA256 last 32 hex: ').strip()
    require(re.fullmatch('[a-f0-9]{32}',a) and re.fullmatch('[a-f0-9]{32}',b) and sha(ca)==a+b,'fleet CA public pin mismatch')
    new(ROOT,ca);new(ROOT_PIN,(a+b+'\n').encode());new(ISSUER,issuer);new(LEAF,leaf)
    LIVE.mkdir(mode=0o700);os.chown(LIVE,0,GID);os.chmod(LIVE,0o750)
    new(LIVE/'worker.key',protected(LOCAL_KEY,0o600),0o440,GID)
    new(LIVE/'worker.crt',leaf+issuer,0o440,GID)
    print('Approved new certificate staged; no container started.')
def command(ref):
    require(re.fullmatch(r'ghcr\.io/angeliquedawnbringer/dawn-worker@sha256:[a-f0-9]{64}',ref),'immutable worker image required')
    return ['docker','run','-d','--name',CONTAINER,'--label',LABEL,'--restart','no','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges:true','--user','65532:65532','--network',NETWORK,'--pids-limit','96','--memory','192m','--memory-swap','192m','--cpus','0.5','--tmpfs','/tmp:size=8m,noexec,nosuid','--log-driver','json-file','--log-opt','max-size=2m','--log-opt','max-file=2','--mount','type=bind,src='+str(LIVE)+',dst=/run/secrets,readonly','--pull','never',ref]
def start():
    preflight();safe_dir(STATE,0o700);safe_dir(LIVE,0o750,GID)
    ca=protected(ROOT,0o600);issuer=protected(ISSUER,0o600);leaf=protected(LEAF,0o600)
    require(protected(ROOT_PIN,0o600).decode().strip()==sha(ca),'fleet CA pin mismatch')
    verify_chain(ca,issuer,leaf,identity())
    require(protected(LIVE/'worker.crt',0o440,GID)==leaf+issuer,'issued certificate chain drift')
    require(protected(LIVE/'worker.key',0o440,GID)==protected(LOCAL_KEY,0o600),'local key mismatch')
    require(set(x.name for x in LIVE.iterdir())=={'worker.crt','worker.key'},'unexpected secret mount inventory')
    u=release_module()
    path=Path(input('Existing independently verified API PUBLIC PEM path: ').strip())
    public=path.read_bytes()
    a=input('Public PEM SHA256 first 32 hex: ').strip();b=input('Public PEM SHA256 last 32 hex: ').strip()
    require(len(public)<=16384 and b'PRIVATE KEY' not in public and re.fullmatch('[a-f0-9]{32}',a) and re.fullmatch('[a-f0-9]{32}',b) and sha(public)==a+b,'API release public pin mismatch')
    if input('Type START DRONE3 WORKER ONLY: ').strip()!='START DRONE3 WORKER ONLY':return
    # Reviewed common verifier only: no legacy install, baseline, timer or state method.
    desired=u.public_probe(public)
    ref=u.WORKER+'@'+desired['image_digest']
    card=u.image(ref)
    preflight()
    require(card['Id']==u.image(ref)['Id'],'worker image changed')
    new(RELEASE_KEY,public);new(RELEASE_PIN,(a+b+'\n').encode())
    new(STATE/'start-intent.json',(json.dumps(dict(desired,image_id=card['Id'],instance=CONTAINER),sort_keys=True)+'\n').encode())
    network=call('docker','network','create','--driver','bridge','--label',NETWORK_LABEL,NETWORK).decode().strip()
    require(re.fullmatch('[a-f0-9]{64}',network),'unexpected dedicated network identity')
    rows=json.loads(call('docker','network','inspect',network))
    require(len(rows)==1 and rows[0]['Id']==network and rows[0]['Name']==NETWORK and rows[0]['Driver']=='bridge' and rows[0]['Labels'].get('net.dawn.worker.instance')=='drone3' and not rows[0]['Containers'],'dedicated network verification failed')
    new(STATE/'network.json',(json.dumps(dict(id=network,name=NETWORK))+'\n').encode())
    out=call(*command(ref),timeout=120).decode().strip()
    require(re.fullmatch('[a-f0-9]{64}',out),'unexpected container creation output')
    def exact_container(restart=None):
        rows=json.loads(call('docker','container','inspect',out))
        require(len(rows)==1 and rows[0]['Id']==out and rows[0]['Image']==card['Id'] and rows[0]['Name']=='/'+CONTAINER and rows[0]['Config']['Labels'].get('net.dawn.worker.instance')=='drone3' and rows[0]['NetworkSettings']['Networks'][NETWORK]['NetworkID']==network,'new worker identity mismatch')
        if restart is not None:require(rows[0]['HostConfig']['RestartPolicy']['Name']==restart,'restart policy mismatch')
        return rows[0]
    try:
        for _ in range(30):
            try:
                call('docker','exec',out,'python','-B','-c','import pathlib,time; p=pathlib.Path("/tmp/heartbeat"); assert p.is_file() and 0<=time.time()-p.stat().st_mtime<60')
                break
            except ValueError:time.sleep(2)
        else:raise ValueError('new worker heartbeat unverified')
        exact_container('no')
        call('docker','update','--restart','unless-stopped',out)
        exact_container('unless-stopped')
        new(STATE/'applied.json',(json.dumps(dict(desired,image_id=card['Id'],container_id=out,verified_at=int(time.time())),sort_keys=True)+'\n').encode())
        print('Drone3: authenticated broker exchange confirmed; image',desired['image_digest'])
    except BaseException:
        exact_container()
        call('docker','update','--restart','no',out)
        call('docker','stop','--time','10',out,timeout=25)
        raise
def main():
    os.umask(0o077);os.environ.clear();os.environ.update(PATH='/usr/sbin:/usr/bin:/sbin:/bin',HOME='/root',DOCKER_CONFIG='/root/.docker',DOCKER_HOST='unix:///var/run/docker.sock')
    require(sys.argv[1:] in (['--check'],['--enroll'],['--start']),'fixed action required')
    # Read-only check does not create local lock file.
    if sys.argv[1]=='--check':preflight();return
    with open('/run/dawn-worker-drone3.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        {'--enroll':enrollment,'--start':start}[sys.argv[1]]()
if __name__=='__main__':
    try:main()
    except Hold as e:print('HOLD Drone3:',str(e));sys.exit(1)
    except Exception as e:print('HOLD Drone3:',type(e).__name__);sys.exit(1)
