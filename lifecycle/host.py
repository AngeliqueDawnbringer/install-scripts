#!/usr/bin/python3
import sys,os,subprocess as sp,fcntl,json,hashlib,stat,time,tempfile,shutil,runpy,re
from pathlib import Path
os.umask(0o077)
os.environ.clear()
os.environ.update(PATH='/usr/sbin:/usr/bin:/sbin:/bin',HOME='/root',LANG='C.UTF-8',DOCKER_CONFIG='/etc/dawn-web-production')
base=Path('/var/lib/dawn-rollout')
here=Path(__file__).parent.resolve()
production=Path('/etc/dawn-web-production/update.py')
webdir=Path('/var/lib/dawn-web-production')
roles=('jeanie','tino','api')
legacy=['dawn-patch@server','dawn-family-update@jeanie','dawn-family-update@tino','dawn-dev@site','dawn-web-release']
def need(ok,msg):
    if not ok: raise RuntimeError(msg)
def cmd(*args,timeout=60):
    return sp.check_output(args,timeout=timeout,text=True).strip()
def system(*args):
    return cmd('systemctl',*args)
def docker(*args,timeout=60):
    return cmd('docker',*args,timeout=timeout)
def digest(b):return hashlib.sha256(b).hexdigest()
def read(p):
    t=p.lstat()
    need(stat.S_ISREG(t.st_mode) and not t.st_uid and not t.st_mode&0o022 and p.resolve()==p,'Unsafe '+str(p))
    return p.read_bytes()
def write(p,b,mode=0o600):
    with tempfile.NamedTemporaryFile(dir=p.parent,delete=False) as t:
        t.write(b)
        os.fchmod(t.fileno(),mode)
        t.flush()
        os.fsync(t.fileno())
    os.replace(t.name,p)
    fd=os.open(p.parent,os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)
def record(p,data):
    write(p,json.dumps(data,sort_keys=True).encode())
def snap(p):
    data=read(p)
    dst=p.parent/(p.name+'.before-'+digest(data))
    if not dst.exists():write(dst,data)
    need(read(dst)==data,'Snapshot mismatch')
    return digest(data)
def module(p,r):
    sys.argv=[str(p),r]
    return runpy.run_path(str(p))['tick'].__globals__
def lock():
    handles=[]
    for key in ['dawn-patch','dawn-new','dawn-api-bootstrap','dawn-api-admin']:
        handles.append(open('/run/'+key+'.lock','a'))
        fcntl.flock(handles[-1],fcntl.LOCK_EX)
    return handles
def on(unit):
    return system('show',unit,'-p','ActiveState','--value') in ('active','activating','reloading','deactivating')
def check_owned():
    for unit in ['dawn-web-production']+['dawn-production@'+r for r in roles]:
        need(system('show',unit+'.timer','-p','ActiveState','--value')=='active','Missing timer '+unit)
        if system('show',unit+'.service','-p','Result','--value')!='success':
            print('Hold cleanup after job failure',unit)
            need(sys.argv[-1]=='install','Check recent failure '+unit)
    for x in ('api','web'):
        need(not Path('/opt/dawn-patch/'+x+'.pending').exists(),'Pending legacy transaction')
def install():
    handles=lock()
    need(not on('dawn-lifecycle-retirement.service') and not on('dawn-lifecycle-publisher.service'),'Lifecycle job running. Retry shortly')
    check_owned()
    paths={production:('web.py','e07bfd6b5073c1c1ddd294472af73728b9517e64f7a081f38567c7f306c08c45')}
    for r in roles:
        paths[base/r/'roll.py']=('roll.py','d2bcc8a841f57d4f33df6f9652e23cf69a646f2b0eb0ad9a3f3139f3ac45ec38')
    for p,(name,old) in paths.items():
        need(snap(p) in (old,digest(read(here/name))),'Unexpected controller '+str(p))
        compile(read(here/name),name,'exec')
        snap((webdir if p==production else p.parent)/'state.json')
    web=module(here/'web.py','web')
    web['tick']('preflight')
    for role in roles:
        m=module(here/'roll.py',role)
        m['tick']('migrate')
    units=[]
    for name in legacy:
        if system('show',name+'.timer','-p','LoadState','--value')=='loaded':
            need(not on(name+'.service'),'Wait for '+name+' to finish')
            units.append(name)
    if not (base/'former-timers.json').exists():
        record(base/'former-timers.json',{u:system('show',u+'.timer','-p','UnitFileState','--value') for u in units})
    for u in units:
        system('disable','--now',u+'.timer')
        need(not on(u+'.timer') and not on(u+'.service'),'Legacy job still in progress '+u)
        print('Disabled',u+'.timer',flush=True)
    for p,(name,_) in paths.items():
        write(p,read(here/name),0o700)
    print('Independent production controllers installed',flush=True)
def retire():
    handles=lock()
    check_owned()
    for u in legacy:
        need(not on(u+'.timer') and not on(u+'.service'),'Legacy job active '+u)
    failures=[]
    for r in ('web',*roles):
        try:
            p=production if r=='web' else base/r/'roll.py'
            need(read(p)==read(here/('web.py' if r=='web' else 'roll.py')),'Controller changed')
            s=json.loads(read((webdir if r=='web' else p.parent)/'state.json'))
            if s.get('retired'):continue
            if {s.get('previous'),s.get('active')}!={'blue','green'} or 'pending' in s:
                print(r,'retained until next healthy managed release')
                continue
            module(p,r)['tick']('retire')
        except Exception as e:
            print('HELD',r,str(e) if isinstance(e,RuntimeError) else type(e).__name__)
            failures.append(r)
    need(not failures,'Review retirement checks '+','.join(failures))
def package_list(n):
    import tarfile
    for kind,path in [('deb','/var/lib/dpkg/status'),('apk','/lib/apk/db/installed')]:
        with tempfile.TemporaryFile() as tmp:
            p=sp.run(['docker','cp',n+':'+path,'-'],timeout=20,stdout=tmp,stderr=sp.DEVNULL)
            if p.returncode or tmp.tell()>24*1024**2: continue
            tmp.seek(0)
            with tarfile.open(fileobj=tmp,mode='r:') as tar:
                f=tar.next()
                if not f or not f.isfile() or f.size>20*1024**2:continue
                raw=tar.extractfile(f).read().decode('utf-8','replace')
        result=[]
        for section in raw.split('\n\n'):
            fields={line.split(':',1)[0]:line.split(':',1)[1].strip() for line in section.splitlines() if ':' in line and not line.startswith(' ')}
            if kind=='deb' and not fields.get('Status','').endswith(' ok installed'):continue
            name,version=(fields.get(k) for k in (('Package','Version') if kind=='deb' else ('P','V')))
            if name and version:
                result.append(dict(type='library',name=name,version=version))
        if result:return result
    return []

def inventory():
    rows=[]
    seen={}
    bom=base/"sbom"
    bom.mkdir(mode=0o700,exist_ok=True)
    for n in docker('ps','-a','--format','{{.Names}}').splitlines():
        if not n.startswith('dawn'): continue
        c=json.loads(docker('inspect',n))[0]
        image=json.loads(docker('image','inspect',c['Image']))[0]
        labels=image['Config'].get('Labels') or {}
        rows.append(dict(name=n,ref=c['Config']['Image'],id=c['Image'],state=c['State']['Status'],digests=image.get('RepoDigests'),revision=labels.get('org.opencontainers.image.revision'),source=labels.get('org.opencontainers.image.source')))
        ident=c['Image']
        need(re.fullmatch('sha256:[0-9a-f]{64}',ident),'Unknown image')
        if ident not in seen:
            try: parts=package_list(c['Id'])
            except Exception:parts=[]
            seen[ident]=len(parts)
            if parts:
                record(bom/(ident[7:]+'.cdx.json'),dict(bomFormat='CycloneDX',specVersion='1.5',version=1,metadata=dict(component=dict(type='container',name=c['Config']['Image'],version=ident)),components=parts))
        rows[-1]['os_packages']=seen[ident]
        if n in ('dawn-github-admin','dawn-drone-standby'):
            print(n,'source metadata',bool(labels.get('org.opencontainers.image.source')),'revision',bool(labels.get('org.opencontainers.image.revision')))
    record(base/'images.json',dict(at=int(time.time()),images=rows))
    print(sum(bool(k) for k in seen.values()),"of",len(seen),"images with OS package inventory")
    print(len(rows),'Dawn containers inventoried privately')
def publisher():
    handles=lock()
    w=module(production,'web')
    w['guard']()
    s=json.loads(read(webdir/'state.json'))
    need('pending' not in s and not (webdir/'hold').exists(),'Website not stable')
    w['verify_live_build'](s)
    v=w['release']()
    need(v['sha']==s['versions'][s['active']] and [v['run'],v['attempt']]==s['order'] and v.get('names')==['dawn-web','dawn-web-publisher','dawn-web-network'],'No matching live signed publisher')
    ref=w['ROOT']+'-publisher@'+v['images'][1]
    docker('pull',ref,timeout=240)
    candidate=json.loads(docker('image','inspect',ref))[0]
    need(ref in candidate['RepoDigests'] and candidate['Config']['Labels']['org.opencontainers.image.revision']==v['sha'],'Publisher revision')
    c=w['container']('publisher')
    receipt=base/'publisher.json'
    if receipt.exists():
        last=json.loads(read(receipt))
        need(not last.get('pending'),'Incomplete publisher transaction. Inspect previous image before retry')
        need(last.get('failed')!=candidate['Id'],'Rejected publisher build')
    if c['Image']==candidate['Id']:
        print('Publisher up to date')
        return
    need(c['Name']=='/dawn-web-publisher-1' and c['State']['Health']['Status']=='healthy','Publisher health')
    need(set(c['NetworkSettings']['Networks'])=={'dawn-web_data'} and not c['HostConfig']['PortBindings'],'Publisher isolation')
    need(c['HostConfig']['ReadonlyRootfs'] and 'ALL' in c['HostConfig']['CapDrop'],'Publisher contract')
    docker('run','--rm','--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--entrypoint','php',candidate['Id'],'-l','/srv/web/public/index.php')
    print('Publisher image verified. Checking Compose contract')
    labs=c['Config']['Labels']
    cfg=Path(labs['com.docker.compose.project.config_files'])
    need(cfg.is_relative_to('/opt/dawn-web') and cfg.name=='compose.yaml','Unknown Compose configuration')
    read(cfg)
    os.environ.update(WEB_STATE='/var/lib/dawn-web',WEB_ORIGIN='https://new.dawnbringer.net')
    compose=['compose','--env-file','/dev/null','-p','dawn-web','-f',str(cfg)]
    spec=json.loads(docker(*compose,'config','--format','json'))['services']['publisher']
    need(spec.get('read_only') and set(spec['networks'])=={'data'} and not spec.get('ports') and not spec.get('privileged') and 'ALL' in spec.get('cap_drop',[]) and not spec.get('entrypoint') and not spec.get('command'),'Unrecognized publisher specification')
    need({x['source'] for x in spec['secrets']}=={'web_writer','publish_token'} and {x['target'] for x in spec['volumes']}=={'/import/static','/import/images','/var/lib/dawn-cache'},'Publisher mount drift')
    old='dawn-web-publisher:rollback-'+c['Image'][7:19]
    new='dawn-web-publisher:'+v['version']
    docker('tag',c['Image'],old)
    docker('tag',candidate['Id'],new)
    def replace(tag,expected):
        need(docker('image','inspect','-f','{{.Id}}',tag)==expected,'Publisher tag drift')
        override=base/'publisher-override.json'
        record(override,dict(services=dict(publisher=dict(image=tag))))
        docker(*compose,'-f',str(override),'up','-d','--wait','--wait-timeout','90','--pull','never','--no-build','--no-deps','publisher',timeout=135)
        live=w['container']('publisher')
        need(live['Image']==expected and live['State']['Health']['Status']=='healthy','Publisher failed')
        need(docker('exec',live['Id'],'curl','-qsS','-o','/dev/null','-w','%{http_code}','http://127.0.0.1:8080/v1/settings')=='401','Publisher auth')
    record(receipt,dict(previous=c['Image'],pending=candidate['Id']))
    try:
        replace(new,candidate['Id'])
        w['verify_live_build'](s)
    except Exception:
        replace(old,c['Image'])
        record(receipt,dict(active=c['Image'],failed=candidate['Id']))
        raise
    record(receipt,dict(active=candidate['Id'],previous=c['Image']))
    print('Publisher promoted',v['version'])
if __name__=='__main__':
    {'install':install,'retire':retire,'inventory':inventory,'publisher':publisher}[sys.argv[1]]()
