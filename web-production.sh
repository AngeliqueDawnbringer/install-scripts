#!/bin/bash
set +x
set -euo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin DOCKER_HOST=unix:///var/run/docker.sock
unset DOCKER_CONTEXT DOCKER_TLS_VERIFY DOCKER_CERT_PATH
test "$(id -u)" = 0 || { echo "Run using sudo"; exit 1; }
test -t 0 || { echo 'Interactive web terminal required'; exit 1; }
conf=/etc/dawn-web-production
state=/var/lib/dawn-web-production
export DOCKER_CONFIG="$conf"

exec 9>/run/dawn-web-bootstrap.lock
flock -n 9
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$work"
for cmd in nginx systemctl docker python3 curl openssl; do command -v "$cmd" >/dev/null; done
[[ ${1:-} =~ ^MCowBQYDK2VwAyEA[A-Za-z0-9+/]{43}=$ ]] || { echo 'Missing trusted public key'; exit 1; }
printf '%s' "$1" | base64 -d | openssl pkey -pubin -inform DER -pubout -out public.pem
if test -f "$conf/public.pem"; then cmp "$conf/public.pem" public.pem || { echo "Key mismatch"; exit 1; }; fi
cat > update.py <<'PY'
#!/usr/bin/python3
import base64, fcntl, json, os, re, subprocess, sys, tempfile, time
from pathlib import Path
D = Path('/var/lib/dawn-web-production')
KEY = '/etc/dawn-web-production/public.pem'
HOST = 'new.dawnbringer.net'
ROOT = 'ghcr.io/angeliquedawnbringer/dawn-production-web'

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
    return PREFIX+slot+'-'+role

def probe(slot,front=False):
    if not front:
        for role in ['website','cache']:
            c=container(role) if slot=='original' else inspect(name(slot,role))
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

def layout():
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
    ref=ROOT+('-network@' if network else '-website@')+v['images'][2 if network else 0]
    docker('pull',ref,timeout=240)
    require(docker('image','inspect','-f','{{index .Config.Labels "org.opencontainers.image.revision"}}',ref)==v['sha'],'Wrong image revision')
    return ref

def check_ports():
    import socket
    rows=docker('ps','--format','{{.Names}} {{.Ports}}').splitlines()
    for slot in ('blue','green'):
        port=PORT[slot]
        owners=[line.split()[0] for line in rows if ':'+str(port)+'->' in line]
        if owners:
            require(owners==[name(slot,'cache')] and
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

def stage(slot,ref,settings):
    _,binds,data,image=settings
    web,cache,sock=[name(slot,r) for r in ['website','cache','socket']]
    for cid in [cache,web]:
        old=docker('ps','-aq','--filter','name=^/'+cid+'$','--no-trunc')
        if old:
            require(inspect(old)['Config']['Labels'].get(marker)==slot,'Unmanaged container '+cid)
            docker('rm','-f',old)
    if sock in docker('volume','ls','-q').splitlines():
        require(docker('volume','inspect','-f','{{index .Labels "net.dawn.production.slot"}}',sock)==slot,'Unmanaged volume')
        docker('volume','rm',sock)
    docker('volume','create','--label',marker+'='+slot,sock)
    cfg=D/(slot+'.conf')
    syncfile(cfg,data.replace(b'location / {',('location / {\n            add_header X-Dawn-Slot '+slot+' always;').encode()),0o644)
    common=['run','-d','--pull=never','--restart=unless-stopped','--read-only','--cap-drop=ALL','--security-opt=no-new-privileges','--label',marker+'='+slot]
    args=common+['--name',web,'--network','dawn-web_data','--tmpfs','/tmp:size=16m,mode=1777,noexec,nosuid,nodev',
        '-e','WEB_POSTGRES=1','-e','WEB_ORIGIN=https://'+HOST,'-v','dawn-web_epoch:/var/lib/dawn-cache:ro','-v',sock+':/run/dawn']
    for dst,src in binds.items():
        args+=['--mount','type=bind,src=/var/lib/dawn-web/'+src+',dst='+dst+',readonly']
    docker(*args,ref)
    docker('network','connect','dawn-web_edge',web)
    docker(*common,'--name',cache,'--network','dawn-web_edge','--tmpfs','/tmp:size=80m,mode=1777,noexec,nosuid',
           '--user','101:101','--group-add','33','-p','127.0.0.1:'+str(PORT[slot])+':8080',
           '-v',sock+':/run/dawn:ro','-v',str(cfg)+':/etc/nginx/nginx.conf:ro','--entrypoint','nginx',image,'-g','daemon off;')
    wait(slot,tries=22)

def initial():
    data=original()
    healthy('original')
    return {'base':data.decode(),'mode':stat.S_IMODE(SITE.stat().st_mode),'active':'original',
            'previous':None,'order':[0,0],'rejected':[],'versions':{'original':'existing'}}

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
        for i in range(6):
            time.sleep(10)
            healthy(slot)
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
    s=json.loads(STATE.read_text()) if STATE.exists() else initial()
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
        if not s.get('previous') and s['active']!='original' and 'existing' not in s['rejected']:
            s['previous']='original'
        if s.get('previous'):
            rollback(s)
            return
        raise
    if action=='monitor' or (D/'hold').exists(): return
    stamp=D/'last-poll'
    if stamp.exists() and 0<=time.time()-stamp.stat().st_mtime<110: return
    stamp.touch()
    v=release()
    order=[v['run'],v['attempt']]
    retry=port_repair(s,v)
    if not retry and (order<=s['order'] or v['sha'] in s['rejected']): return
    check_ports()
    settings=layout()
    ref=fetch(v,settings[0])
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
    s['versions'][slot]=v['sha']
    commit(s)
    try:
        stage(slot,ref,settings)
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

if __name__=='__main__':
    os.umask(0o077)
    os.environ.clear()
    os.environ.update(PATH='/usr/sbin:/usr/bin:/sbin:/bin',HOME='/root',LANG='C.UTF-8',DOCKER_CONFIG='/etc/dawn-web-production')
    action=sys.argv[1] if len(sys.argv)>1 else 'update'
    require(action in ['preflight','check','monitor','rollback','update'],'Unknown action')
    locks=[]
    for name_ in ['dawn-patch','dawn-new']:
        locks.append(open('/run/'+name_+'.lock','a'))
        fcntl.flock(locks[-1],fcntl.LOCK_EX|fcntl.LOCK_NB)
    tick(action)

PY
python3 -I update.py preflight
echo 'Live production site. The staging branch triggers production releases.'
echo 'This will enable automatic deployment and switch traffic after verification.'
echo 'The existing private publisher and PostgreSQL stay in place.'
echo 'Only continue if staging write access is trusted.'
read -rp 'Type DEPLOY to install, or press Enter to stop after preflight: ' answer
[[ $answer == DEPLOY ]] || { echo 'Stopped. No website change.'; exit 0; }
install -d -m700 "$conf" "$state"
install -m600 public.pem "$conf/public.pem"
if ! test -s "$conf/config.json" || [[ ${2:-} == login ]] || ! docker --config "$conf" pull ghcr.io/angeliquedawnbringer/dawn-production-web-release:production >/dev/null 2>&1; then
  read -rp "GitHub username for GHCR: " login
  read -rsp "GitHub classic PAT with read:packages only: " token; echo
  docker --config "$conf" login ghcr.io -u "$login" --password-stdin <<<"$token"
  unset token
fi
python3 -I update.py check
install -m700 update.py "$conf/update.next"
mv "$conf/update.next" "$conf/update.py"
cat >/etc/systemd/system/dawn-web-production.service <<'UNIT'
[Unit]
Description=Blue-green production website verification and recovery
After=docker.service nginx.service network-online.target
Requires=docker.service
[Service]
Type=oneshot
UMask=0077
TimeoutStartSec=12min
ExecStart=/usr/bin/python3 -I -u /etc/dawn-web-production/update.py
UNIT
cat >/etc/systemd/system/dawn-web-production.timer <<'UNIT'
[Unit]
Description=Monitor production website and poll signed releases
[Timer]
OnBootSec=60s
OnUnitInactiveSec=20s
AccuracySec=2s
[Install]
WantedBy=timers.target
UNIT
systemctl daemon-reload
if ! test -s "$state/state.json" || python3 -I -c 'import json,sys; s=json.load(open(sys.argv[1])); sys.exit(s.get("active")!="original" or "pending" in s)' "$state/state.json"; then
  rm -f "$state/last-poll"
fi
systemctl enable dawn-web-production.timer
systemctl start dawn-web-production.timer
systemctl start dawn-web-production.service || { journalctl -u dawn-web-production.service -n 30 --no-pager; exit 1; }
journalctl -u dawn-web-production.service -n 12 --no-pager
python3 -I - <<'PY'
import json
from pathlib import Path
s=json.loads(Path('/var/lib/dawn-web-production/state.json').read_text())
print('Active:',s['active'],s['versions'][s['active']],'Previous:',s['previous'],'Pending:',s.get('pending'))
if 'pending' in s or s['active']=='original': raise SystemExit('Production promotion not confirmed.')
PY
