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
    handles=lock()
    rows=[]
    seen={}
    bom=base/"sbom"
    bom.mkdir(mode=0o700,exist_ok=True)
    for cid in docker('ps','-aq','--no-trunc','--filter','name=^/dawn').splitlines():
        try: c=json.loads(docker('container','inspect',cid))[0]
        except sp.CalledProcessError:
            if cid in docker('ps','-aq','--no-trunc').splitlines(): raise
            continue
        n=c['Name'].lstrip('/')
        if not n.startswith('dawn'): continue
        try: image=json.loads(docker('image','inspect',c['Image']))[0]
        except sp.CalledProcessError:
            print(n,'image metadata unavailable, retaining runtime evidence')
            image={'Config':{}}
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
            rows[-1]['evidence']=evidence(c)
            print(n,rows[-1]['evidence']['status'],'source metadata',bool(labels.get('org.opencontainers.image.source')),'revision',bool(labels.get('org.opencontainers.image.revision')))
    need(rows,'Empty inventory')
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
    need(re.fullmatch(r'[0-9]{4}\.[0-9]{2}\.[0-9]{2}-[0-9]{3,}\.[0-9]+',v.get('version','')),'Unexpected publisher version')
    need(v['sha']==s['versions'][s['active']] and [v['run'],v['attempt']]==s['order'] and v.get('names')==['dawn-web','dawn-web-publisher','dawn-web-network'],'No matching live signed publisher')
    ref=w['ROOT']+'-publisher@'+v['images'][1]
    docker('pull',ref,timeout=240)
    candidate=json.loads(docker('image','inspect',ref))[0]
    need(ref in candidate['RepoDigests'] and candidate['Config']['Labels']['org.opencontainers.image.revision']==v['sha'],'Publisher revision')
    c=w['container']('publisher')
    receipt=base/'publisher.json'
    if receipt.exists():
        last=json.loads(read(receipt))
        if last.get('pending'):
            need(c['Image'] in (last['pending'],last['previous']),'Unknown interrupted publisher')
            auth(c)
            record(receipt,dict(active=c['Image'],previous=last['previous']))

        need(last.get('failed')!=candidate['Id'],'Rejected publisher build')
    need(c['Name']=='/dawn-web-publisher-1' and c['State']['Health']['Status']=='healthy','Publisher health')
    need(set(c['NetworkSettings']['Networks'])=={'dawn-web_data'} and not c['HostConfig']['PortBindings'],'Publisher isolation')
    need(c['HostConfig']['ReadonlyRootfs'] and 'ALL' in c['HostConfig']['CapDrop'],'Publisher contract')
    if c['Image']==candidate['Id']:
        auth(c)
        print('Publisher current, healthy and requires authentication')
        return
    docker('run','--rm','--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--entrypoint','php',candidate['Id'],'-l','/srv/web/public/index.php')
    print('Publisher image verified. Checking Compose contract')
    labs=c['Config']['Labels']
    cfg=project(labs)
    need(cfg.is_relative_to('/opt/dawn-web') and cfg.name=='compose.yaml','Unknown Compose configuration')
    read(cfg)
    os.environ.update(WEB_STATE='/var/lib/dawn-web',WEB_ORIGIN='https://new.dawnbringer.net')
    compose=['compose','--env-file','/dev/null','-p','dawn-web','-f',str(cfg)]
    model=json.loads(docker(*compose,'config','--format','json'))
    spec=model['services']['publisher']
    paths={m['Destination']:m['Source'] for m in c['Mounts']}
    need(any(m.get('Name')=='dawn-web_epoch' and m['Destination']=='/var/lib/dawn-cache' for m in c['Mounts']),'Unexpected epoch volume')
    for x in spec['secrets']:
        k=x['source']
        need(paths.get('/run/secrets/'+k)==model['secrets'][k]['file'],'Publisher secret path drift')
    for x in spec['volumes']:
        if x['type']=='bind': need(x['read_only'] and paths.get(x['target'])==x['source'],'Publisher import drift')
        else: need(x['target']=='/var/lib/dawn-cache' and model['volumes'][x['source']]['name']=='dawn-web_epoch','Publisher cache drift')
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
        auth(live)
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
def auth(c):
    need(c['State']['Health']['Status']=='healthy' and docker('exec',c['Id'],'curl','-qsS','--max-time','5','-o','/dev/null','-w','%{http_code}','http://127.0.0.1:8080/v1/settings')=='401','Publisher auth or health')
    probe="""printf 'Authorization: Bearer %s\\n' "$(cat /run/secrets/publish_token)" | curl -qfsS --noproxy '*' --max-time 8 -H @- -o /dev/null -w '%{http_code}' http://127.0.0.1:8080/v1/settings"""
    need(docker('exec',c['Id'],'sh','-ec',probe)=='200','Publisher authenticated database read')
def project(labs):
    first,*other=labs['com.docker.compose.project.config_files'].split(',')
    cfg=Path(first)
    need(cfg.is_relative_to('/opt/dawn-web') and cfg.name=='compose.yaml' and cfg.resolve()==cfg,'Unexpected Compose file')
    for item in other:
        p=Path(item)
        need(p in (base/'publisher-override.json',Path('/opt/dawn-patch/cache.json'),Path('/opt/dawn-web/cache-v1-image.json')),'Unknown Compose override')
        service='publisher' if p.parent==base else 'cache'
        data=json.loads(read(p))
        tag=data['services'][service]['image']
        need(data=={'services':{service:{'image':tag}}} and isinstance(tag,str),'Unexpected override contents')
    return cfg
def evidence(c):
    # Compare immutable application files, never infer image provenance from a tag.
    files='basic.py pgstore.py broker.py observe.py relay.py worker/enroll.py enrollment/authority.py enrollment/server.py debian/tasks.py'.split()
    out={'status':'unverified','image':c['Image'],'container':c['Id']}
    try:
        paths=['/app/'+Path(x).name for x in files]
        need(not any(m['Destination'].startswith('/app') for m in c['Mounts']),'shadowed app')
        raw=docker('exec',c['Id'],'sha256sum',*paths)
        hashes=[x.split()[0] for x in raw.splitlines()]
        need(len(hashes)==len(files) and all(re.fullmatch('[a-f0-9]{64}',x) for x in hashes),'Invalid file hash')
        out['runtime_files']=dict(zip(files,hashes))
        matches=[]
        for d in Path('/opt/dawn-api/releases').glob('*'):
            if not re.fullmatch('[a-f0-9]{40}|[a-f0-9]{64}',d.name) or d.resolve()!=d:continue
            try:
                if [digest(read(d/f)) for f in files]!=hashes:continue
                if cmd('git','--no-replace-objects','-C',str(d),'rev-parse','HEAD')!=d.name:continue
                if all(digest(sp.check_output(['git','--no-replace-objects','-C',str(d),'cat-file','blob',d.name+':'+f],timeout=10))==h for f,h in zip(files,hashes)):matches.append(d.name)
            except Exception:continue
        if matches:out.update(status='application files matched',matches=matches)
    except Exception:pass
    return out
if __name__=='__main__':
    {'inventory':inventory,'publisher':publisher}[sys.argv[1]]()
