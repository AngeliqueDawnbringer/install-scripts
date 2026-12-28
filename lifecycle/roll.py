#!/usr/bin/python3
import base64, fcntl, json, os, re, subprocess, sys, tempfile, time
from pathlib import Path, PurePosixPath
import stat
role=sys.argv[1]
require_role={'api':'dawnbringer-api','sbom':'dawnbringer-sbom','jeanie':'jeanie.dawnbringer.net','tino':'tino.dawnbringer.net'}
repo=require_role[role]
family=role in ('jeanie','tino')
D=Path('/var/lib/dawn-rollout')/role
api=role=='api'
web=role!='sbom'
names=['dawn-'+role]+(['dawn-broker','dawn-worker'] if api else [])
http=['public','broker','intake','review','notify'] if api else ['web']
jobs=['observer','issuer'] if api else []
root=Path('/var/lib/dawn-api')
legacy='dawn-family-update@'+role
ports={'original':18181,'blue':18381,'green':18481}
if role=='tino': ports={k:v+1 for k,v in ports.items()}
KEY = str(D/'public.pem')
HOST = repo if family else 'api.dawnbringer.net'
ROOT = 'ghcr.io/angeliquedawnbringer/dawn-'+role

STATE = D/'state.json'
IDENTITY_LABEL='net.dawn.build-identity'
RELEASE_LABELS=('net.dawn.release','net.dawn.signature')
BUILD_ENV=('DAWN_BUILD_REVISION','DAWN_BUILD_SLOT')
FAMILY_IDENTITY_TARGET='/etc/nginx/dawn-build/identity.conf'

def require(ok, message):
    if not ok:
        raise RuntimeError(message)

def run(*a, timeout=180):
    return subprocess.check_output(a, text=True, timeout=timeout).strip()

def save(path, obj):
    tmp = path.with_suffix('.tmp')
    with tmp.open('w') as f:
        json.dump(obj, f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp,path)
    fd = os.open(path.parent,os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)

def verify(labels):
    data,sig = [base64.b64decode(labels['net.dawn.'+k],validate=True) for k in ('release','signature')]
    with tempfile.TemporaryDirectory() as td:
        msg,signature = Path(td)/'m',Path(td)/'s'
        msg.write_bytes(data)
        signature.write_bytes(sig)
        run('openssl','pkeyutl','-verify','-rawin','-pubin','-inkey',KEY,'-in',msg,'-sigfile',signature)
    v=json.loads(data)
    require(v['environment']=='production' and v['branch']=='staging' and v['repo']=='AngeliqueDawnbringer/'+repo and v['component']==role and v['names']==names,'Incorrect scope')
    require(re.fullmatch('[a-f0-9]{40}|[a-f0-9]{64}',v['sha']) and re.fullmatch(r'20[0-9]{2}\.[0-9]{2}\.[0-9]{2}-[0-9]{3,}\.[0-9]+',v['version']),'Bad version')
    require(all(type(v[k]) is int and v[k]>0 for k in ('time','run','attempt')) and v['time']<time.time()+300,'Bad generation')
    require(len(v['images'])==len(names) and all(re.fullmatch('sha256:[0-9a-f]{64}',d) for d in v['images']),'Bad digest')
    return v

def docker(*args,timeout=60):
    return run('docker',*args,timeout=timeout)

def inspect(cid):
    return json.loads(docker('container','inspect',cid))[0]

def syncfile(path,data,mode):
    with tempfile.NamedTemporaryFile(dir=path.parent,prefix='.dawn-',delete=False) as f:
        f.write(data)
        os.fchmod(f.fileno(),mode)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name,path)
    fd=os.open(path.parent,os.O_DIRECTORY)
    try: os.fsync(fd)
    finally: os.close(fd)

def trusted(path):
    st=path.lstat()
    require(stat.S_ISREG(st.st_mode) and not st.st_uid and not st.st_mode & 0o022 and path.resolve()==path,'Untrusted file '+str(path))
    return path.read_bytes()

def cname(slot,item):
    if slot=='original':
        return 'dawnbringer-'+role+'-web-1' if family else 'dawn-api-'+item+'-1'
    return ('dawn-'+role if family else 'dawn-broker' if item=='broker' else 'dawn-api-'+item)+'-'+slot

def files():
    if family:
        f=(Path('/etc/nginx/sites-enabled')/HOST).resolve(strict=True)
        require(f.is_relative_to('/etc/nginx'),'Unexpected vhost')
        return [f]
    return [Path('/etc/dawn-api')/f for f in ('api.inc','workers.inc')] if api else []

def mapping(path,slot):
    if family:
        return ['proxy_pass http://127.0.0.1:%s;'%ports[slot]]
    return ['proxy_pass http://unix:'+str(root/('sockets' if slot=='original' else slot)/x/'http.sock')+(':/exchange;' if x=='broker' else ';') for x in http if (x=='broker')==(path.name=='workers.inc')]

def render(path,data,src,dst):
    for old,new in zip(mapping(path,src),mapping(path,dst)):
        require(old.encode() in data,'Unknown listener '+str(path))
        data=data.replace(old.encode(),new.encode())
    return data

def plan(src,dst):
    out=[]
    for p in files():
        before=trusted(p)
        after=render(p,before,src,dst)
        require(render(p,after,dst,src)==before,'Ambiguous routes')
        out.append([str(p),before.decode(),after.decode()])
    return out

def apply(changes,reverse=False):
    require([str(f) for f in files()]==[x[0] for x in changes],'Changed config paths')
    for path,a,b in changes:
        p=Path(path)
        require(trusted(p) in (a.encode(),b.encode()),'Concurrent nginx change')
    for path,a,b in changes:
        p=Path(path)
        syncfile(p,(a if reverse else b).encode(),stat.S_IMODE(p.stat().st_mode))
    if web:
        run('nginx','-t')
        run('systemctl','reload','nginx',timeout=30)

def curl(*a):
    return run('curl','-q','-fsS','--noproxy','*','--max-time','6',*a,timeout=9)

def tls(host=HOST):
    return ['--resolve',host+':443:127.0.0.1','https://'+host]

def valid_revision(value):
    return type(value) is str and re.fullmatch('[a-f0-9]{40}|[a-f0-9]{64}',value) is not None and value!=('0'*len(value))

def slot_identity(slot):
    """Only controller-retained signed publication and exact local image.
    Predecessor slots lacking an authentic receipt intentionally have no proof.
    No channel lookup/reconstruction of old signed releases.
    """
    if not web or slot=='original':return None
    require(slot in ('blue','green'),'Unknown build slot')
    records=state.get('signed_identity',{})
    require(type(records) is dict and set(records)<= {'blue','green'},'Invalid signed slot registry')
    if slot not in records:return None
    labels=records[slot]
    require(type(labels) is dict and set(labels)==set(RELEASE_LABELS) and all(type(labels[k]) is str and 0<len(labels[k])<=65536 for k in RELEASE_LABELS),'Invalid signed slot receipt')
    v=verify(labels)
    require(v['version']==state['versions'][slot],'Slot release version drift')
    require(valid_revision(v['sha']),'Invalid build revision')
    ids=state['ids'][slot]
    require(type(ids) is list and len(ids)>0 and re.fullmatch('sha256:[a-f0-9]{64}',ids[0]),'Invalid signed image identity')
    image=json.loads(docker('image','inspect',ids[0]))
    require(type(image) is list and len(image)==1 and image[0]['Id']==ids[0],'Slot image drift')
    ref='ghcr.io/angeliquedawnbringer/'+names[0]+'@'+v['images'][0]
    meta=image[0]['Config']['Labels']
    require(ref in image[0]['RepoDigests'] and meta.get('org.opencontainers.image.revision')==v['sha'],'Slot signed image mismatch')
    capability=meta.get(IDENTITY_LABEL)
    require(capability in (None,'1'),'Unknown build identity contract')
    if capability is None:return None
    return v['sha'],slot

def identity_file(slot):
    require(family and slot in ('blue','green'),'Unexpected identity file')
    return D/('build-'+slot+'.conf')

def identity_parent_chain(path):
    require(path.parent==D and path.resolve()==path,'Unsafe identity path')
    for parent in (D,*D.parents):
        st=parent.lstat()
        require(stat.S_ISDIR(st.st_mode) and not st.st_uid and not st.st_mode&0o022,'Unsafe identity parent')
def identity_conf(expected):
    revision,slot=expected
    require(valid_revision(revision) and slot in ('blue','green'),'Invalid build header')
    # Included at existing server level, preserving inherited security headers.
    return ('add_header X-Dawn-Build "'+revision+'" always;\nadd_header X-Dawn-Slot "'+slot+'" always;\n').encode('ascii')

def identity_options(item,slot,expected):
    if expected is None:return []
    if api and item=='public':
        return ['-e',BUILD_ENV[0]+'='+expected[0],'-e',BUILD_ENV[1]+'='+expected[1]]
    if family and item=='web':
        p=identity_file(slot)
        identity_parent_chain(p)
        if p.exists() or p.is_symlink():
            trusted(p);require(p.lstat().st_nlink==1,'Linked identity file')
        syncfile(p,identity_conf(expected),0o444)
        return ['--mount','type=bind,src='+str(p)+',dst='+FAMILY_IDENTITY_TARGET+',readonly']
    return []

def identity_container(c,slot,expected):
    if slot=='original':return
    require(slot in ('blue','green') and c['Config']['Labels'].get('net.dawn.slot')==role+'-'+slot,'Wrong public slot identity')
    if api:
        env=c['Config']['Env']
        found=[x for x in env if isinstance(x,str) and x.split('=',1)[0] in BUILD_ENV]
        require(sorted(found)==([] if expected is None else sorted([BUILD_ENV[0]+'='+expected[0],BUILD_ENV[1]+'='+expected[1]])),'Unexpected public build environment')
    elif family:
        target=PurePosixPath(FAMILY_IDENTITY_TARGET);m=[]
        for entry in c['Mounts']:
            dest=entry.get('Destination')
            require(type(dest) is str and dest.startswith('/') and not dest.startswith('//') and '..' not in PurePosixPath(dest).parts and str(PurePosixPath(dest))==dest,'Invalid mount destination')
            d=PurePosixPath(dest)
            if d==target:m.append(entry)
            else:require(d not in target.parents and target not in d.parents,'Overlapping family build mount')
        require(len(m)==int(expected is not None),'Unexpected family build mount')
        if expected is not None:
            p=identity_file(slot);identity_parent_chain(p);st=p.lstat()
            require(m[0].get('Type')=='bind' and m[0].get('Source')==str(p) and m[0].get('RW') is False
                    and stat.S_IMODE(st.st_mode)==0o444 and st.st_nlink==1 and trusted(p)==identity_conf(expected),'Family build identity drift')

def identity_headers(raw,expected):
    """Exactly one successful HTTP block; reserved headers exact or absent."""
    require(type(raw) is str and len(raw)<=32768,'Invalid build header response')
    lines=raw.replace('\r\n','\n').split('\n')
    require(lines and re.fullmatch(r'HTTP/(?:1\.[01]|2|3) 2[0-9]{2}(?: [^\r\n]*)?',lines[0]),'Build header response not successful')
    values={'x-dawn-build':[],'x-dawn-slot':[]}
    terminated=False
    for line in lines[1:]:
        if not line:
            terminated=True;continue
        require(not terminated,'Unexpected fields after header terminator')
        require(not line[0].isspace() and ':' in line and not line.startswith('HTTP/'),'Invalid duplicate response block')
        k,v=line.split(':',1)
        require(re.fullmatch(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+",k) and '\r' not in v,'Invalid response field')
        if k.lower() in values:values[k.lower()].append(v.strip(' \t'))
    require(values=={'x-dawn-build':[] if expected is None else [expected[0]],'x-dawn-slot':[] if expected is None else [expected[1]]},'Missing, duplicate or wrong build identity')
def proof_headers(base,expected):
    # Ordinary and forged requests must independently return the same
    # exact identity (or neither header). Never certify only spoofed traffic.
    identity_headers(curl('-D','-','-o','/dev/null',*base),expected)
    raw=curl('-D','-','-o','/dev/null','-H','X-Dawn-Build: untrusted-request','-H','X-Dawn-Slot: untrusted-request',*base)
    identity_headers(raw,expected)

def check(slot,live=True):
    if not web:
        require(docker('image','inspect','-f','{{.Id}}','dawn-sbom:current')==state['ids'][slot][0],'SBOM alias drift')
        return
    expected=slot_identity(slot)
    for x in http+(jobs if live else []):
        c=inspect(cname(slot,x))
        require(c['State']['Running'] and not c['State']['Restarting'] and c['State'].get('Health',{}).get('Status')!='unhealthy',x+' down')
        if slot!='original':
            require(c['Image']==state['ids'][slot][int(x=='broker')] and (x not in jobs or c['RestartCount']==0),'Unexpected image or restart '+x)
        if x==('web' if family else 'public'):identity_container(c,slot,expected)
    args=tls()
    if family:
        body=docker('exec',cname(slot,'web'),'cat','/srv/index.html')
        require(body and curl('http://127.0.0.1:%s/'%ports[slot])==body,'Candidate content failed')
        proof_headers(['http://127.0.0.1:%s/'%ports[slot]],expected)
        if live:
            require(curl(*args)==body,'Live page mismatch')
            proof_headers(args,expected)
    else:
        def sock(x):
            return ['--unix-socket',str(root/('sockets' if slot=='original' else slot)/x/'http.sock')]
        for base in [[*sock('public'),'http://localhost']]+([args] if live else []):
            require(json.loads(curl(*base[:-1],base[-1]+'/health'))['status']=='ok','API unhealthy')
            require('items' in json.loads(curl(*base[:-1],base[-1]+'/v1/basic/amp/status')),'Missing status')
            proof_headers([*base[:-1],base[-1]+'/health'],expected)
            proof_headers([*base[:-1],base[-1]+'/v1/basic/amp/status'],expected)
        def deny(*a):
            return run('curl','-q','-sS','--max-time','6','--noproxy','*','-o','/dev/null','-w','%{http_code}',*a)
        require(deny(*sock('broker'),'-d','{}','http://localhost/exchange')=='403','Broker authorization')
        require(deny(*sock('review'),'http://localhost/v1/worker-review/'+'0'*64)=='403','Review authorization')
        if live:
            b=tls('broker.dawnbringer.net')
            require(deny(*b[:-1],'-d','{}',b[-1]+'/exchange') in ('400','403'),'Broker mTLS')

def wait(slot,live=True):
    for i in range(6):
        try:
            check(slot,live)
            return
        except Exception:
            if i==5: raise
            time.sleep(2)


def capture(src):
    baseline={}
    for x in http+jobs:
        c=inspect(cname(src,x))
        require(c['Config']['Labels'].get('net.dawn.slot')==role+'-'+src and c['Image']==state['ids'][src][int(x=='broker')],'Wrong source '+x)
        cfg={k:c['Config'][k] for k in ('User','Entrypoint','Cmd')}
        cfg['Env']=[e for e in c['Config']['Env'] if e.split('=')[0] in ('DAWN_PG_ROLE','DAWN_PROXY_TOKEN_FILE','CREDENTIALS_DIRECTORY')]
        mounts=[]
        for m in c['Mounts']:
            if m['Type']=='tmpfs' and m['Destination']=='/tmp': continue
            b={k:m[k] for k in ('Type','Source','Destination','RW')}
            if b['Destination']=='/socket':
                require(b['Source']==str(root/src/x),'Unexpected socket source')
                b['Source']=str(root/'sockets'/x)
            mounts.append(b)
        require(mounts and (x in jobs or any(m['Destination']=='/socket' for m in mounts)),'Missing binds')
        mounts.sort(key=lambda m:m["Destination"])
        baseline[x]=dict(Config=cfg,Mounts=mounts)
    return baseline

def originals():
    return dict(line.split() for line in docker('ps','-a','--no-trunc','--format','{{.Names}} {{.ID}}').splitlines())

def eligible():
    src,prev=state['active'],state['previous']
    require({src,prev}=={'blue','green'} and 'pending' not in state and not state.get('retry'),'Need two stable slots')
    require(state['versions'][src]!=state['versions'][prev],'Need independent signed versions')
    require(active('dawn-production@'+role+'.timer') and not active('dawn-patch@server.timer') and not active('dawn-patch@server.service'),'Check timers')
    if family:require(not active(legacy+'.timer') and not active(legacy+'.service'),'Competing timer')
    plan(src,src)
    ng=run('nginx','-T')
    for p in files():
        for route in mapping(p,src): require(route in ng,'Missing managed route')
    if family:
        require('127.0.0.1:'+str(ports['original']) not in ng,'Old port referenced')
    else:
        require(all('/var/lib/dawn-api/sockets/'+x+'/' not in ng for x in http),'Old socket referenced')
        require(snapshot()==capture(src),'Runtime changed')
        for x in jobs:
            c=inspect(cname(prev,x))
            require(not c['State']['Running'] and c['Image']==state['ids'][prev][0] and c['Config']['Labels'].get('net.dawn.slot')==role+'-'+prev,'Invalid standby job')
    for slot in [src,prev]:
        for x in http+jobs:
            c=inspect(cname(slot,x))
            require(c['Config']['Labels'].get('net.dawn.slot')==role+'-'+slot,'Wrong slot owner')
            if x in http: require(c['State'].get('Health',{}).get('Status')=='healthy','Wait for Docker health')
    wait(prev,False)
    wait(src)

def snapshot():
    import hashlib
    raw=trusted(D/'runtime.json')
    require(hashlib.sha256(raw).hexdigest()==trusted(D/'runtime.sha256').decode(),'Configuration checksum mismatch')
    return json.loads(raw)

def migrate():
    src=state['active']
    require(src in ('blue','green') and 'pending' not in state,'Incomplete handover')
    wait(src)
    plan(src,src)
    if api:
        if not (D/'runtime.sha256').exists():
            import hashlib
            save(D/'runtime.json',capture(src))
            syncfile(D/'runtime.sha256',hashlib.sha256(trusted(D/'runtime.json')).hexdigest().encode(),0o600)
        require(snapshot()==capture(src),'Active runtime differs from snapshot')
        for x in http+jobs:options(x,src,validate=True)
    print(role,'independent runtime verified',flush=True)

def retire():
    if state.get('retired'):return
    eligible()
    existing=originals()
    selected=[]
    for x in http+jobs:
        n=cname('original',x)
        if n not in existing:
            require(state.get('retiring'),'Original missing '+n)
            continue
        c=inspect(existing[n])
        labels=c['Config']['Labels']
        require(c['Name']=='/'+n and labels.get('com.docker.compose.project')==('dawnbringer-'+role if family else 'dawn-api') and labels.get('com.docker.compose.service')==x and 'net.dawn.slot' not in labels,'Identity mismatch '+n)
        require(x not in jobs or not c['State']['Running'],'Duplicate singleton')
        selected.append((c['Id'],c['State']['Running']))
    state['retiring']=True
    save(STATE,state)
    try:
        for cid,running in selected:
            if running:docker('stop','-t','20',cid)
        eligible()
    except Exception:
        for cid,running in selected:
            if running:docker('start',cid)
        raise
    for cid,_ in selected:docker('rm',cid)
    state.pop('retiring')
    state['retired']=True
    save(STATE,state)
    print(role,'retired',len(selected),'original containers',flush=True)

def options(item,slot,validate=False):
    if family:
        return ['--tmpfs','/tmp:rw,noexec,nosuid,nodev,size=8m,mode=1777','--pids-limit','32','--memory','64m','--publish','127.0.0.1:%s:8080'%ports[slot],'--health-cmd','wget -q -O /dev/null http://127.0.0.1:8080/','--health-timeout','4s'],[]
    c=snapshot()[item]
    cfg=c['Config']
    uid=dict(public=32001,broker=32001,observer=32001,intake=32002,review=32003,issuer=32004,notify=32005)[item]
    gid=int(trusted(Path('/etc/dawn-api/web-gid'))) if item in http else uid
    require(cfg['User']==f'{uid}:{gid}' and gid>0 and not cfg['Entrypoint'],'Unexpected process')
    cmd=cfg['Cmd']
    require((item in http and cmd[0]=='gunicorn' and 'unix:/socket/http.sock' in cmd) or (item in jobs and cmd==['python3','tasks.py',{'observer':'observe','issuer':'issue'}[item]]),'Unexpected command')
    opts=['--network','bridge' if item in ('observer','intake','notify') else 'none','--user',cfg['User'],'--pids-limit','96','--memory','192m','--tmpfs','/tmp:size=16m,mode=1777,noexec,nosuid,nodev','--log-driver','local','--log-opt','max-size=4m','--log-opt','max-file=3']
    if item in ('intake','notify'): opts+=['--group-add','32006']
    for e in cfg['Env']:
        if e.split('=')[0] in ('DAWN_PG_ROLE','DAWN_PROXY_TOKEN_FILE','CREDENTIALS_DIRECTORY'):
            opts+=['-e',e]
    for m in c['Mounts']:
        if m['Type']=='tmpfs' and m['Destination']=='/tmp': continue
        p=Path(m['Source'])
        require(m['Type']=='bind' and root in p.parents and ',' not in str(p)+m['Destination'],'Unexpected mount '+item)
        if m['Destination']=='/socket':
            require(p==root/'sockets'/item and item in http,'Socket mismatch')
            p=root/slot/item
            if not validate:
                p.parent.mkdir(exist_ok=True)
                require(p.parent.resolve()==p.parent and not p.parent.stat().st_uid,'Unsafe slot')
                p.parent.chmod(0o711)
                p.mkdir(exist_ok=True)
                require(p.resolve()==p and p.is_dir(),'Socket path')
                os.chown(p,uid,gid)
                p.chmod(0o750)
            opts+=['--health-cmd',"python3 -c 'import socket; socket.socket(socket.AF_UNIX).connect(\"/socket/http.sock\")'"]
        require(p.resolve(strict=True)==p,'Missing or redirected mount')
        opts+=['--mount','type=bind,src='+str(p)+',dst='+m['Destination']+('' if m['RW'] else ',readonly')]
    return opts,cmd

def fetch():
    channel=ROOT+'-release:production'
    docker('pull',channel,timeout=120)
    labels=json.loads(docker('image','inspect','-f','{{json .Config.Labels}}',channel))
    v=verify(labels)
    return v,{k:labels[k] for k in RELEASE_LABELS}

def pull(v):
    ids=[]
    for n,d in zip(names[:2],v['images']):
        ref='ghcr.io/angeliquedawnbringer/'+n+'@'+d
        docker('pull',ref,timeout=300)
        c=json.loads(docker('image','inspect',ref))[0]
        require(ref in c['RepoDigests'] and c['Config']['Labels']['org.opencontainers.image.revision']==v['sha'],'Revision mismatch')
        docker('tag',c['Id'],n+':'+v['version'])
        ids.append(c['Id'])
    return ids

def stage(slot,v):
    if not web:
        docker('run','--rm','--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges',state['ids'][slot][0],'--help')
        return
    expected=slot_identity(slot)
    for x in http+jobs:
        opts,cmd=options(x,slot)
        opts+=identity_options(x,slot,expected)
        n=cname(slot,x)
        if docker('ps','-aq','--filter','name=^/'+n+'$'):
            old=inspect(n)
            require(old['Config']['Labels'].get('net.dawn.slot')==role+'-'+slot and (x not in jobs or not old['State']['Running']),'Unmanaged collision')
            docker('rm','-f',old['Id'])
        image=names[int(x=='broker')]+':'+v['version']
        cid=docker('create','--pull=never','--restart','no' if x in jobs else 'unless-stopped','--name',n,'--label','net.dawn.slot='+role+'-'+slot,'--read-only','--cap-drop','ALL','--security-opt','no-new-privileges',*opts,image,*cmd)
        require(inspect(cid)['Image']==state['ids'][slot][int(x=='broker')],'Image changed')
        if x in http: docker('start',cid)
    wait(slot,False)
    time.sleep(2)
    check(slot,False)

def change(src,dst,changes,reverse=False):
    if not web:
        if dst=='original':
            docker('image','rm','dawn-sbom:current') if docker('image','ls','-q','dawn-sbom:current') else None
        else: docker('tag',state['ids'][dst][0],'dawn-sbom:current')
        return
    for x in jobs:
        n=cname(src,x)
        if inspect(n)['State']['Running']: docker('stop','-t','30',n)
        require(not inspect(n)['State']['Running'],'Singleton still active')
    for x in jobs:
        docker('start',cname(dst,x))
        if dst!='original': docker('update','--restart','unless-stopped',cname(dst,x))
    apply(changes,reverse)
    wait(dst)

def recover():
    p=state['pending']
    change(p['dst'],p['src'],p['changes'],True)
    state.pop('pending')
    save(STATE,state)
    print('Restored',p['src'],flush=True)

def promote(dst,changes,rollback=False):
    src=state['active']
    state['pending']=dict(src=src,dst=dst,changes=changes)
    save(STATE,state)
    try:
        change(src,dst,changes)
        for i in range(3):
            time.sleep(4)
            check(dst)
    except Exception:
        recover()
        raise
    state.update(active=dst,previous=None if rollback else src)
    state.pop('pending')
    save(STATE,state)
    print('Active',role,dst,state['versions'].get(dst,'original'),flush=True)

def tick(action):
    global state
    state=json.loads(trusted(STATE)) if STATE.exists() else dict(active='original',previous=None,ids={},versions={},order=[0,0])
    if action=='migrate': return migrate()
    if action=='retire': return retire()
    if action=='status' and 'pending' in state:
        raise RuntimeError('Recovery pending')
    if 'pending' in state:
        require(action=='update','Pending operation, run installed updater first')
        recover()
        return
    src=state['active']
    prev=state['previous']
    if action=='status':
        print(role,src,state['versions'].get(src),prev)
        return
    if web: plan(src,src)
    if api and src!='original':
        running=set(docker('ps','--format','{{.Names}}').splitlines())
        for item in jobs:
            require(cname('original',item) not in running and not (state.get('previous') in ('blue','green') and cname(state['previous'],item) in running),'Duplicate singleton '+item)
    if action=='preflight':
        if web or src!='original': wait(src)
    elif action!='rollback':
        try:
            if web or src!='original': wait(src)
        except Exception:
            if not prev or (not web and prev=='original'): raise
            action='rollback'
    if action=='rollback':
        require(prev and (web or prev!='original'),'No prior service available')
        if web: wait(prev,False)
        promote(prev,plan(src,prev),True)
        return
    if state.get('retiring'):return retire()
    if family and action=='update':
        require(not enabled(legacy+'.timer') and not active(legacy+'.timer') and not active(legacy+'.service'),'Legacy timer conflict')
    if not web and src=='original':
        require(not docker('image','ls','-q','dawn-sbom:current'),'Unmanaged alias exists')
    v,release_labels=fetch()
    order=[v['run'],v['attempt']]
    require(order>=state['order'],'Refusing older release')
    if order==state['order']:
        require(src!='original','Release failed previously. Waiting for a newer signed build')
        print('No newer release',role,src)
        return
    retry=state.get('retry',{})
    if retry.get('order')==order and time.time()<retry['after'] and action=='update':
        raise RuntimeError('Candidate failed staging. Backoff in effect')
    dst='green' if src=='blue' else 'blue'
    ids=pull(v)
    if action=='preflight':
        if web:
            run('nginx','-t')
            for x in http+jobs: options(x,dst)
        print('Preflight passed',role,v['version'])
        return
    if web and state['previous']==dst:
        wait(src)
    if state['previous']==dst: state['previous']=None
    state['ids'][dst]=ids
    state['versions'][dst]=v['version']
    if web: state.setdefault('signed_identity',{})[dst]=release_labels
    save(STATE,state)
    try:
        stage(dst,v)
    except Exception:
        failures=(retry.get('failures',0) if retry.get('order')==order else 0)+1
        state['retry']=dict(order=order,failures=failures,after=time.time()+min(3600,120*2**min(failures-1,5)))
        save(STATE,state)
        raise
    if web: wait(src)
    changes=plan(src,dst)
    state.pop('retry',None)
    state['order']=order
    promote(dst,changes)

def active(unit):
    return subprocess.call(['systemctl','is-active','--quiet',unit])==0

def enabled(unit):
    return subprocess.call(['systemctl','is-enabled','--quiet',unit])==0

if __name__=='__main__':
    os.umask(0o077)
    os.environ.clear()
    os.environ.update(PATH='/usr/sbin:/usr/bin:/sbin:/bin',HOME='/root',LANG='C.UTF-8',DOCKER_CONFIG='/etc/dawn-web-production')
    locks=[]
    for name in ['dawn-patch','dawn-new']+(['dawn-api-bootstrap','dawn-api-admin'] if api else []):
        locks.append(open('/run/'+name+'.lock','a'))
        fcntl.flock(locks[-1],fcntl.LOCK_EX)
    action=sys.argv[2] if len(sys.argv)>2 else 'update'
    require(action in ('preflight','status','update','rollback','migrate','retire'),'Invalid action')
    tick(action)
