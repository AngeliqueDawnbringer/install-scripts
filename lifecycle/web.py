#!/usr/bin/python3
import base64, fcntl, json, os, re, subprocess, sys, tempfile, time
from pathlib import Path
D = Path('/var/lib/dawn-web-production')
KEY = '/etc/dawn-web-production/public.pem'
HOST = 'new.dawnbringer.net'
ROOT = 'ghcr.io/angeliquedawnbringer/dawn-web'

STATE = D/'state.json'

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

# Optional signed selector; all paths/settings below are local receiver constants.
HARDENING_FIELDS = dict(NoNewPrivileges='yes', PrivateTmp='yes',
    ProtectKernelTunables='yes', ProtectKernelModules='yes',
    ProtectControlGroups='yes', RestrictRealtime='yes',
    LockPersonality='yes', RestrictSUIDSGID='yes')
HARDENING_BODY = ('[Service]\n' + ''.join(k+'='+v+'\n' for k,v in HARDENING_FIELDS.items())).encode()

def hardening_profile(v):
    if 'hardening' not in v:
        return False
    h=v['hardening']
    require(type(h) is dict and set(h)=={'schema','profile'} and type(h['schema']) is int
            and h['schema']==1 and h['profile']=='updater-systemd-v1',
            'Unknown signed hardening profile')
    return True

def ensure_hardening(v, unit):
    # Caller passes a verified, currently active release, never staging or rollback.
    if not hardening_profile(v):
        return
    require(unit in ('dawn-web-production.service','dawn-production@api.service',
        'dawn-production@jeanie.service','dawn-production@tino.service',
        'dawn-production@sbom.service'),'Invalid hardening unit')
    d=Path('/etc/systemd/system')/(unit+'.d')
    target=d/'70-dawn-updater-hardening.conf'
    require(d.resolve()==d and not d.is_symlink(),'Unsafe hardening directory')
    d.mkdir(mode=0o755,exist_ok=True)
    st=d.lstat()
    require(stat.S_ISDIR(st.st_mode) and st.st_uid==0 and not st.st_mode&0o022,
            'Unsafe hardening directory')
    created=False
    try:
        if target.exists() or target.is_symlink():
            require(trusted(target)==HARDENING_BODY,'Existing profile differs')
        else:
            with tempfile.NamedTemporaryFile(dir=d,prefix='.dawn-',delete=False) as f:
                tmp=Path(f.name)
                f.write(HARDENING_BODY)
                os.fchmod(f.fileno(),0o644)
                f.flush()
                os.fsync(f.fileno())
            try:
                os.link(tmp,target)
                created=True
            finally:
                tmp.unlink()
            run('systemctl','daemon-reload')
        def effective():
            values=dict(line.split('=',1) for line in run('systemctl','show',unit,
                        *('--property='+k for k in HARDENING_FIELDS)).splitlines() if '=' in line)
            return all(values.get(k)==val for k,val in HARDENING_FIELDS.items())
        ok=effective()
        if not ok and not created:
            # Resume safely if interrupted after exclusive installation.
            run('systemctl','daemon-reload')
            ok=effective()
        require(ok,'Effective updater hardening mismatch')
    except Exception:
        if created and target.is_file() and trusted(target)==HARDENING_BODY:
            target.unlink()
            run('systemctl','daemon-reload')
        raise
    print('Verified updater hardening configuration; next service invocation will use it',unit,flush=True)


def verify(labels):
    data,sig = [base64.b64decode(labels['net.dawn.'+k],validate=True) for k in ('release','signature')]
    with tempfile.TemporaryDirectory() as td:
        msg,signature = Path(td)/'m',Path(td)/'s'
        msg.write_bytes(data)
        signature.write_bytes(sig)
        run('openssl','pkeyutl','-verify','-rawin','-pubin','-inkey',KEY,'-in',msg,'-sigfile',signature)
    v=json.loads(data)
    require(v.get('environment')=='production' and v['repo']=='AngeliqueDawnbringer/dawnbringer.net' and v['site']==HOST and v['branch']=='staging','Wrong release scope')
    require(re.fullmatch('[a-f0-9]{40}',v['sha']) and all(type(v[k]) is int and v[k]>0 for k in ['run','attempt','time']),'Invalid revision')
    require(len(v['images'])==3 and all(re.fullmatch('sha256:[a-f0-9]{64}',x) for x in v['images']),'Invalid digest')
    hardening_profile(v)
    return v

def container(service):
    cid=run('docker','ps','-q','--filter','label=com.docker.compose.project=dawn-web','--filter','label=com.docker.compose.service='+service)
    require(re.fullmatch('[0-9a-f]{12,64}',cid),'Expected one running '+service)
    return json.loads(run('docker','inspect',cid))[0]


import stat
SITE=Path('/etc/nginx/sites-enabled/zz-dawn-new.conf')
PORT={'original':18081,'blue':18281,'green':18282}
PREFIX='dawn-web-production-'
marker='net.dawn.production.slot'
channel=ROOT+'-release:production'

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

def route(slot):
    return ('proxy_pass http://127.0.0.1:%s;'%PORT[slot]).encode()

def original():
    data=trusted(SITE)
    require(data.startswith(b'# Managed by Dawn public staging v1\n') and data.count(route('original'))==1
            and data.count(b'proxy_pass ')==1 and b'server_name new.dawnbringer.net;' in data
            and b'listen 443 ssl;' in data,'Review custom nginx virtual host before deployment')
    run('nginx','-t')
    return data

def config(s,slot):
    return s['base'].encode().replace(route('original'),route(slot))

def switch(s,slot):
    data=trusted(SITE)
    require(data in [config(s,x) for x in {s['active'],s.get('pending',s['active']),slot}],'Virtual host changed outside the updater')
    syncfile(SITE,config(s,slot),s['mode'])
    run('nginx','-t',timeout=10)
    run('systemctl','reload','nginx',timeout=20)

def name(slot,role):
    require(slot in ('blue','green'),'Not a managed slot')
    return {'website':'dawn-web-','cache':'dawn-web-cache-','socket':'dawn-web-socket-'}[role]+slot

def oldname(slot,role):
    return PREFIX+slot+'-'+role

def owned(slot,role):
    possible=[name(slot,role),oldname(slot,role)]
    matches=docker('ps','-a','--format','{{.Names}}').splitlines()
    present=[n for n in possible if n in matches]
    require(len(present)<=1,'Ambiguous '+slot+' '+role)
    if not present: return None
    c=inspect(present[0])
    require(c['Config']['Labels'].get(marker)==slot,'Unmanaged '+present[0])
    return c

def adopt(s):
    require('pending' not in s and trusted(SITE)==config(s,s['active']),'Unstable route')
    guard()
    healthy(s['active'])
    check_ports()
    changed=[]
    try:
        for slot in ('blue','green'):
            for role in ('website','cache'):
                c=owned(slot,role)
                if not c or c['Name']!='/'+oldname(slot,role): continue
                require(c['State']['Running'],'Review stopped slot '+slot)
                docker('rename',c['Id'],name(slot,role))
                changed.append((c['Id'],oldname(slot,role)))
        check_ports()
        healthy(s['active'])
        print('Names migrated. Active',s['active'],'revision',s['versions'][s['active']])
    except Exception:
        for cid,prev in reversed(changed):
            docker('rename',cid,prev)
        raise

def start_pinned(args,tag,source,command=()):
    # Pin before starting. Never execute an image selected only by its display tag.
    expected=docker('image','inspect','-f','{{.Id}}',source)
    docker('tag',expected,tag)
    cid=docker('create',*args,tag,*command)
    require(inspect(cid)['Image']==expected,'Image changed before start')
    docker('start',cid)

def probe(slot,front=False):
    if not front:
        for role in ['website','cache']:
            c=container(role) if slot=='original' else owned(slot,role)
            require(c is not None,'Missing '+role)
            require(c['State']['Running'] and c['State'].get('Health',{}).get('Status','healthy')=='healthy','Unhealthy '+slot+' '+role)
        require(docker('port',c['Id'],'8080/tcp')=='127.0.0.1:'+str(PORT[slot]),'Unexpected port')
        docker('exec',c['Id'],'wget','-T','4','-qO-','http://127.0.0.1:8080/_ready',timeout=7)
    for path in ['/cookies/','/']:
        args=['curl','-qfsS','--noproxy','*','--max-time','6','-H','Host: '+HOST,'-D','-','-w','\n%{http_code}']
        if front:
            args+=['--resolve',HOST+':443:127.0.0.1','https://'+HOST+path]
        else:
            args+=['http://127.0.0.1:'+str(PORT[slot])+path]
        result=run(*args,timeout=9)
        headers,_,body=result.partition('\n\n')
        require(body.endswith('\n200') and '<html' in body.lower() and '</html>' in body.lower(),'Invalid website response '+path)
        if path=='/cookies/':
            found=re.findall(r'(?im)^x-dawn-slot:\s*(\w+)\s*$',headers)
            require(found==([] if slot=='original' else [slot]),'Traffic has not switched to '+slot)

def healthy(slot):
    probe(slot)
    probe(slot,True)

def wait(slot,front=False,tries=15):
    for i in range(tries):
        try:
            if front: healthy(slot)
            else: probe(slot)
            return
        except Exception:
            if i+1==tries: raise
            time.sleep(2)

def snapshot():
    dst=D/'runtime.json'
    if dst.exists():
        layout()
        return
    network,binds,data,image=legacy_layout()
    ids={}
    for role in ['cache','website']:
        c=container(role)
        require(c['Name']=='/dawn-web-'+role+'-1','Unexpected legacy name')
        ids[role]=c['Id']
    require(owned('blue','cache')['Image']==image,'Blue and original cache images differ')
    slot_config(data,'green','a'*40)
    require(docker('image','inspect','-f','{{.Id}}',image)==image,'Missing local cache image')
    docker('tag',image,'dawn-web-cache:'+image.split(':')[1][:12])
    save(dst,dict(network=network,config=data.decode(),image=image,original=ids))
    layout()

def runtime():
    return json.loads(trusted(D/'runtime.json'))

def layout():
    base=runtime()
    network=base['network']
    require(type(network) is bool and re.fullmatch('sha256:[a-f0-9]{64}',base['image']),'Invalid runtime snapshot')
    binds={'/run/secrets/web_reader':'web_reader'}
    if network: binds.update({'/run/secrets/network_ini':'network.ini','/run/redis':'limits'})
    for source in binds.values():
        path=Path('/var/lib/dawn-web')/source
        require(path.resolve()==path and path.exists(),'Missing or redirected mount '+source)
    require(docker('image','inspect','-f','{{.Id}}',base['image'])==base['image'],'Pinned nginx image unavailable')
    docker('volume','inspect','dawn-web_epoch')
    docker('network','inspect','dawn-web_edge','dawn-web_data')
    data=base['config'].encode()
    slot_config(data,'green','a'*40)
    return network,binds,data,base['image']

def verify_live_build(s):
    slot=s['active']
    revision=s['versions'][slot]
    for path in ['/','/cookies/']:
        h=run('curl','-qfsS','--noproxy','*','--max-time','7','--resolve',HOST+':443:127.0.0.1',
              '-D','-','-o','/dev/null','https://'+HOST+path)
        for key,value in [('slot',slot),('build',revision)]:
            found=re.findall(r'(?im)^x-dawn-'+key+r':[ \t]*([^\s]+)',h)
            require(found==[value],'Mismatched HTTPS '+key+' on '+path)

def cleanup_checks(s):
    require((s['active'],s.get('previous')) in [('green','blue'),('blue','green')] and 'pending' not in s and not (D/'hold').exists(),
            'Need two managed slots and no hold')
    require(trusted(SITE)==config(s,s['active']),'Unexpected nginx route')
    require(run('systemctl','is-active','dawn-web-production.timer')=='active','Monitoring inactive')
    require('127.0.0.1:18081' not in run('nginx','-T'),'nginx still references the original port')
    guard()
    layout()
    for slot in ('blue','green'):
        for role in ('website','cache'):
            c=owned(slot,role)
            require(c and c['Name']=='/'+name(slot,role),'Unmigrated slot')
            if role=='website':
                require(c['Config']['Labels']['org.opencontainers.image.revision']==s['versions'][slot],'Image revision mismatch')
            else:
                require(c['Image']==s.get('cache_ids',{}).get(slot,runtime()['image']),'Unexpected slot cache')
    for role in ('db-web',):
        require(container(role)['State']['Health']['Status']=='healthy','Shared service unhealthy')
    wait(s['previous'],tries=2)
    healthy(s['active'])
    verify_live_build(s)

def retire(s):
    if s.get('retired'):
        print('Original pair already retired')
        return
    cleanup_checks(s)
    ids=runtime()['original']
    selected=[]
    for role in ('cache','website'):
        cid=ids[role]
        require(re.fullmatch('[a-f0-9]{64}',cid),'Unexpected container ID')
        if s.get('retiring') and cid not in docker('ps','-aq','--no-trunc').splitlines(): continue
        c=inspect(cid)
        labels=c['Config']['Labels']
        require(c['Name']=='/dawn-web-'+role+'-1' and labels.get('com.docker.compose.project')=='dawn-web'
                and labels.get('com.docker.compose.service')==role and marker not in labels,'Legacy identity mismatch')
        selected.append(cid)
    s['retiring']=True
    commit(s)
    try:
        for cid in selected: docker('stop','-t','15',cid)
        cleanup_checks(s)
    except Exception:
        for cid in reversed(selected): docker('start',cid)
        raise
    for cid in selected: docker('rm',cid)
    s.pop('retiring')
    s['retired']=True
    commit(s)
    print('Retired only the original website and cache. Both managed slots retained.')

def legacy_layout():
    w=container('website')
    c=container('cache')
    mounts={x['Destination']:x for x in w['Mounts']}
    require('WEB_ORIGIN=https://'+HOST in w['Config']['Env'] and 'WEB_POSTGRES=1' in w['Config']['Env'],'Unexpected website settings')
    require(set(w['NetworkSettings']['Networks'])=={'dawn-web_edge','dawn-web_data'},'Unexpected Docker networks')
    require(mounts['/var/lib/dawn-cache']['Name']=='dawn-web_epoch','Unexpected cache epoch')
    network='/run/secrets/network_ini' in mounts
    binds={'/run/secrets/web_reader':'web_reader'}
    if network: binds.update({'/run/secrets/network_ini':'network.ini','/run/redis':'limits'})
    require(set(mounts)==set(binds)|{'/run/dawn','/var/lib/dawn-cache','/tmp'} or
            set(mounts)==set(binds)|{'/run/dawn','/var/lib/dawn-cache'},'Unexpected website mounts')
    for dst,src in binds.items():
        require(mounts[dst]['Source']=='/var/lib/dawn-web/'+src and not mounts[dst]['RW'],'Unexpected mount '+dst)
    conf=Path(next(m['Source'] for m in c['Mounts'] if m['Destination']=='/etc/nginx/nginx.conf'))
    require(conf.is_relative_to('/opt/dawn-web') or conf.is_relative_to('/opt/dawn-patch'),'Unexpected cache configuration')
    data=trusted(conf)
    require(data.count(b'location / {')==1 and b'/_ready' in data and b'X-Dawn-Slot' not in data,'Unknown cache format')
    return network,binds,data,c['Image']

def release():
    docker('pull',channel,timeout=90)
    v=verify(json.loads(docker('image','inspect','-f','{{json .Config.Labels}}',channel)))
    return v

def fetch(v,network):
    require(-300<=time.time()-v['time']<=7*86400,'Expired or future manifest')
    require('names' in v,'Missing signed image names')
    require(v['names']==['dawn-web','dawn-web-publisher','dawn-web-network'] and
            re.fullmatch(r'[0-9]{4}\.[0-9]{2}\.[0-9]{2}-[0-9]{3,}\.[0-9]+',v.get('version','')),'Unexpected package metadata')
    ref='ghcr.io/angeliquedawnbringer/'+v['names'][2 if network else 0]+'@'+v['images'][2 if network else 0]
    docker('pull',ref,timeout=240)
    require(docker('image','inspect','-f','{{index .Config.Labels "org.opencontainers.image.revision"}}',ref)==v['sha'],'Wrong image revision')
    return ref

def signed_cache(v,settings):
    digest=v.get('cache')
    require(isinstance(digest,str) and re.fullmatch('sha256:[a-f0-9]{64}',digest),'Missing signed Debian cache digest')
    ref=ROOT+'-cache@'+digest
    docker('pull',ref,timeout=240)
    image=json.loads(docker('image','inspect',ref))[0]
    require(ref in image['RepoDigests'] and image['Config']['Labels']['org.opencontainers.image.revision']==v['sha'],'Cache provenance mismatch')
    docker('tag',image['Id'],'dawn-web-cache:'+v['version'])
    return (*settings[:3],image['Id'])

def check_ports():
    import socket
    rows=docker('ps','--format','{{.Names}} {{.Ports}}').splitlines()
    for slot in ('blue','green'):
        port=PORT[slot]
        owners=[line.split()[0] for line in rows if ':'+str(port)+'->' in line]
        if owners:
            require(len(owners)==1 and owners[0] in (name(slot,'cache'),oldname(slot,'cache')) and
                    inspect(owners[0])['Config']['Labels'].get(marker)==slot and
                    docker('port',owners[0],'8080/tcp')=='127.0.0.1:'+str(port),
                    'Port '+str(port)+' already belongs to '+str(owners))
        else:
            with socket.socket() as test:
                test.bind(('127.0.0.1',port))

def port_repair(s,v):
    # One verified retry for the first cutover blocked by the old binding.
    if (v['sha']!='71a2cf4542e9cd027a6f0054383fd0b21314ade3' or s['active']!='original' or s.get('previous') or 'pending' in s or s.get('port_retry')
        or s['versions'].get('blue')!=v['sha'] or v['sha'] not in s['rejected']
        or s['order']!=[v['run'],v['attempt']]):
        return False
    return any(':18182->' in row for row in docker('ps','--format','{{.Ports}}').splitlines())

def slot_config(data,slot,sha):
    require(slot in ('blue','green') and re.fullmatch('[a-f0-9]{40}',sha),'Invalid slot or revision')
    require(b'X-Dawn-Build' not in data and b'X-Dawn-Slot' not in data,'Unexpected origin header')
    lines=data.splitlines(keepends=True)
    count=0
    out=[]
    for line in lines:
        if line.strip()==b'location / {' or line.strip().startswith(b'location ~ ^/(blog/'):
            count+=1
            out.append(line)
            for key,val in [('Slot',slot),('Build',sha)]:
                out.append(f'            fastcgi_hide_header X-Dawn-{key};\n            add_header X-Dawn-{key} {val} always;\n'.encode())
        else:
            out.append(line)
    require(count==2,'Unknown public nginx locations')
    return b''.join(out)

def stage(slot,ref,settings,sha,version):
    _,binds,data,image=settings
    web,cache,sock=[name(slot,r) for r in ['website','cache','socket']]
    for role in ['cache','website']:
        old=owned(slot,role)
        if old: docker('rm','-f',old['Id'])
    for volume in [sock,oldname(slot,'socket')]:
        if volume in docker('volume','ls','-q').splitlines():
            require(docker('volume','inspect','-f','{{index .Labels "net.dawn.production.slot"}}',volume)==slot,'Unmanaged volume')
            docker('volume','rm',volume)
    docker('volume','create','--label',marker+'='+slot,sock)
    cfg=D/(slot+'.conf')
    syncfile(cfg,slot_config(data,slot,sha),0o644)
    common=['--pull=never','--restart=unless-stopped','--read-only','--cap-drop=ALL','--security-opt=no-new-privileges','--label',marker+'='+slot]
    args=common+['--name',web,'--network','dawn-web_data','--tmpfs','/tmp:size=16m,mode=1777,noexec,nosuid,nodev',
        '-e','WEB_POSTGRES=1','-e','WEB_ORIGIN=https://'+HOST,'-v','dawn-web_epoch:/var/lib/dawn-cache:ro','-v',sock+':/run/dawn']
    for dst,src in binds.items():
        args+=['--mount','type=bind,src=/var/lib/dawn-web/'+src+',dst='+dst+',readonly']
    start_pinned(args,('dawn-web-network:' if settings[0] else 'dawn-web:')+version,ref)
    docker('network','connect','dawn-web_edge',web)
    cache_args=common+['--health-cmd','wget -q -O /dev/null http://127.0.0.1:8080/_ready',
           '--health-interval','10s','--health-timeout','4s','--health-retries','3','--name',cache,'--network','dawn-web_edge','--tmpfs','/tmp:size=80m,mode=1777,noexec,nosuid',
           '--user','101:101','--group-add','33','-p','127.0.0.1:'+str(PORT[slot])+':8080',
           '-v',sock+':/run/dawn:ro','-v',str(cfg)+':/etc/nginx/nginx.conf:ro','--entrypoint','nginx']
    start_pinned(cache_args,'dawn-web-cache:'+version,image,['-g','daemon off;'])
    wait(slot,tries=22)
    for path in ['/','/cookies/']:
        h=run('curl','-qfsS','--noproxy','*','--max-time','6','-D','-','-o','/dev/null','-H','Host: '+HOST,'http://127.0.0.1:'+str(PORT[slot])+path)
        require(re.findall(r'(?im)^x-dawn-build:[ \t]*([^\s]+)',h)==[sha],'Wrong build header')

def commit(s):
    save(STATE,s)

def recover(s):
    old=s['active']
    print('Recovering',old,flush=True)
    switch(s,old)
    wait(old,True,6)
    bad=s.pop('pending')
    s['rejected'].append(s['versions'][bad])
    s['previous']=None
    commit(s)
    print('Verified recovery to',old,flush=True)

def rollback(s):
    old=s.get('previous')
    require(old and old!=s['active'],'No earlier healthy slot available')
    wait(old,False,2)
    s['pending']=s['active']
    s['active']=old
    commit(s)
    recover(s)

def promote(s,slot):
    s['pending']=slot
    commit(s)
    try:
        switch(s,slot)
        wait(slot,True,5)
        verify_live_build(dict(s,active=slot))
        for i in range(6):
            time.sleep(10)
            healthy(slot)
            verify_live_build(dict(s,active=slot))
    except Exception:
        recover(s)
        raise
    s['previous']=s['active']
    s['active']=s.pop('pending')
    commit(s)
    print('Promoted',slot,s['versions'][slot],flush=True)

def guard():
    for unit in ['dawn-dev@site.timer','dawn-dev@site.service','dawn-web-release.timer','dawn-web-release.service']:
        require(run('systemctl','show','-p','ActiveState','--value',unit) in ('inactive','failed'),'Competing service active '+unit)
    require(not Path('/opt/dawn-patch/web.pending').exists(),'Web patch recovery pending')

def tick(action):
    require(STATE.is_file(),'Existing production deployment journal required')
    s=json.loads(trusted(STATE))
    if action=='adopt':
        require('pending' not in s and s['active'] in ('blue','green'),'Unstable deployment')
        snapshot()
        return adopt(s)
    if action=='retire': return retire(s)
    if action=='prepare':
        require('pending' not in s and s['active'] in ('blue','green'),'Unstable deployment')
        guard()
        require(trusted(SITE)==config(s,s['active']),'Unexpected nginx configuration')
        healthy(s['active'])
        check_ports()
        snapshot()
        v=release()
        fetch(v,layout()[0])
        print('Validated signed channel',v['sha'])
        return
    if action=='status':
        cleanup_checks(s)
        print('Active',s['active'],s['versions'][s['active']],'fallback',s['previous'])
        return
    if 'pending' in s:
        require(action not in ('check','preflight'),'Recovery pending')
        return recover(s)
    require(trusted(SITE)==config(s,s['active']),'Virtual host drift, refusing overwrite')
    if action=='rollback':
        return rollback(s)
    if action!='preflight': guard()
    if action in ('preflight','check'):
        healthy(s['active'])
        check_ports()
        settings=layout()
        if action=='check':
            v=release()
            fetch(v,settings[0])
            print('Signed production release verified',v['sha'])
        print('Preflight passed for',s['active'])
        return
    try:
        wait(s['active'],True,3)
    except Exception:
        if not s.get('retired') and not s.get('retiring') and not s.get('previous') and s['active']!='original' and 'existing' not in s['rejected']:
            s['previous']='original'
        if s.get('previous'):
            rollback(s)
            return
        raise
    if action=='monitor' or (D/'hold').exists() or s.get('retiring'): return
    stamp=D/'last-poll'
    if stamp.exists() and 0<=time.time()-stamp.stat().st_mtime<110: return
    stamp.touch()
    v=release()
    order=[v['run'],v['attempt']]
    retry=port_repair(s,v)
    if not retry and (order<=s['order'] or v['sha'] in s['rejected']):
        if order==s['order'] and v['sha'] not in s['rejected'] and s['versions'].get(s['active'])==v['sha']:
            ensure_hardening(v,'dawn-web-production.service')
        return
    check_ports()
    settings=layout()
    ref=fetch(v,settings[0])
    settings=signed_cache(v,settings)
    slot='green' if s['active']=='blue' else 'blue'
    require(slot!=s['active'],'Refuse active replacement')
    healthy(s['active'])
    require(trusted(SITE)==config(s,s['active']),'Routing changed before staging')
    if s['previous']==slot:
        s['previous']=None
    if retry:
        s['port_retry']=v['sha']
        s['rejected'].remove(v['sha'])
        print('Retrying original blue port collision once on',PORT[slot],flush=True)
    s.setdefault('cache_ids',{})[slot]=settings[3]
    s['versions'][slot]=v['sha']
    commit(s)
    try:
        stage(slot,ref,settings,v["sha"],v.get("version",v["sha"][:12]))
    except Exception:
        s['order']=order
        s['rejected'].append(v['sha'])
        commit(s)
        print('Candidate failed before switch. Current site unchanged.',flush=True)
        raise
    healthy(s['active'])
    require(trusted(SITE)==config(s,s['active']),'Routing changed during staging')
    s['order']=order
    promote(s,slot)
    ensure_hardening(v,'dawn-web-production.service')

if __name__=='__main__':
    os.umask(0o077)
    os.environ.clear()
    os.environ.update(PATH='/usr/sbin:/usr/bin:/sbin:/bin',HOME='/root',LANG='C.UTF-8',DOCKER_CONFIG='/etc/dawn-web-production')
    action=sys.argv[1] if len(sys.argv)>1 else 'update'
    require(action in ['preflight','check','monitor','rollback','update','adopt','prepare','status','retire'],'Unknown action')
    locks=[]
    for name_ in ['dawn-patch','dawn-new']:
        locks.append(open('/run/'+name_+'.lock','a'))
        fcntl.flock(locks[-1],fcntl.LOCK_EX)
    tick(action)
