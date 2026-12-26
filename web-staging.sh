#!/bin/bash
# Run directly on the staging website host.
set -euo pipefail
umask 077
ulimit -c 0
test "$(id -u)" = 0 || { echo 'Run with sudo'; exit 1; }
test -t 0 || { echo 'Use an interactive terminal'; exit 1; }
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$work"
conf=/etc/dawn-web-release
install -d -m700 "$conf" /var/lib/dawn-web-release
exec 9>/run/dawn-web-bootstrap.lock
flock -n 9
docker compose version
export PATH=/usr/sbin:/usr/bin:/sbin:/bin DOCKER_HOST=unix:///var/run/docker.sock DOCKER_CONFIG="$conf"
unset DOCKER_CONTEXT COMPOSE_FILE COMPOSE_PROJECT_NAME
[[ ${1:-} =~ ^MCowBQYDK2VwAyEA[A-Za-z0-9+/]{42}[A-Za-z0-9+/]=$ ]] || { echo 'Expected Ed25519 public key from WSL'; exit 1; }
printf '%s' "$1" | base64 -d | openssl pkey -pubin -inform DER -pubout -out public.pem
cat >update.py <<'PY'
#!/usr/bin/python3
import base64, fcntl, json, os, re, subprocess, sys, tempfile, time
from pathlib import Path
D = Path('/var/lib/dawn-web-release')
KEY = '/etc/dawn-web-release/public.pem'
HOST = 'new.dawnbringer.net'
ROOT = 'ghcr.io/angeliquedawnbringer/dawn-staging-web'
APP = ['website','publisher']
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
    require(v['repo']=='AngeliqueDawnbringer/dawnbringer.net' and v['site']==HOST and v['branch']=='staging','Wrong release scope')
    require(re.fullmatch('[a-f0-9]{40}',v['sha']) and all(type(v[k]) is int and v[k]>0 for k in ['run','attempt','time']),'Invalid revision')
    require(len(v['images'])==3 and all(re.fullmatch('sha256:[a-f0-9]{64}',x) for x in v['images']),'Invalid digest')
    return v

def container(service):
    cid=run('docker','ps','-q','--filter','label=com.docker.compose.project=dawn-web','--filter','label=com.docker.compose.service='+service)
    require(re.fullmatch('[0-9a-f]{12,64}',cid),'Expected one running '+service)
    return json.loads(run('docker','inspect',cid))[0]

def baseline():
    web=container('website')
    files=web['Config']['Labels']['com.docker.compose.project.config_files'].split(',')
    base=files[0]
    require(re.fullmatch('/opt/dawn-web/[0-9a-f]{40,64}/stack/compose.yaml',base),'Unknown staging Compose path '+base)
    network=any(m['Destination']=='/run/secrets/network_ini' for m in web['Mounts'])
    expected=[base]+([str(Path(base).with_name('network.yaml'))] if network else [])
    for p in files[1:]:
        require(p in expected or p in ['/opt/dawn-patch/cache.json','/opt/dawn-web/cache-v1-image.json',str(D/'images.json')],'Unexpected override '+p)
    for p in expected:
        path=Path(p)
        require(path.resolve()==path and path.stat().st_uid==0 and not path.stat().st_mode & 0o022,'Unsafe Compose file')
    require(run('docker','port',container('cache')['Id'],'8080/tcp')=='127.0.0.1:18081','Wrong staging port')
    require('WEB_ORIGIN=https://'+HOST in web['Config']['Env'],'Wrong site')
    require(any(m['Source']=='/var/lib/dawn-web/web_writer' for m in container('publisher')['Mounts']),'Unexpected secret path')
    return expected

def health():
    for s in APP+['cache','db-web']:
        require(container(s)['State']['Health']['Status']=='healthy',s+' unhealthy')
    run('docker','exec',container('cache')['Id'],'wget','-T','5','-qO-','http://127.0.0.1:8080/_ready')
    for page in ['/','/cookies/']:
        html=run('curl','-qfsS','--noproxy','*','--max-time','12','--resolve',HOST+':443:127.0.0.1','https://'+HOST+page,'-w','%{http_code}')
        require(html.endswith('200') and '<html' in html.lower(),'Failed HTTPS '+page)

def apply(files,refs):
    override=D/'images.json'
    save(override,{'services':{k:{'image':v} for k,v in refs.items()}})
    args=['docker','compose','--env-file','/dev/null','-p','dawn-web']
    for p in files+[str(override)]:
        args+=['-f',p]
    run(*args,'up','-d','--no-deps','--no-build','--pull','never','--force-recreate','--wait','--wait-timeout','100',*APP,timeout=155)
    for s in APP:
        require(container(s)['Image']==run('docker','image','inspect','-f','{{.Id}}',refs[s]),'Wrong running image')
    run('docker','exec',container('publisher')['Id'],'php','-r',
        'if(file_put_contents("/var/lib/dawn-cache/version",bin2hex(random_bytes(16)),LOCK_EX)!==32)exit(1);')
    for _ in range(3):
        time.sleep(8)
        health()

def restore(state):
    print('Restoring previous website and publisher',flush=True)
    apply(state['files'],state['old'])
    state.update(pending=False,rejected=state['sha'])
    save(STATE,state)
    print('Rollback verified',flush=True)

def rollout(state):
    state['pending']=True
    save(STATE,state)
    try:
        apply(state['files'],state['new'])
    except Exception:
        restore(state)
        raise
    state['pending']=False
    save(STATE,state)
    print('Verified '+state['sha'])

def update(check=False):
    state=json.loads(STATE.read_text()) if STATE.exists() else {}
    if state.get('pending'):
        require(not check,'Recovery pending')
        return restore(state)
    files=baseline()
    health()
    if check:
        print('Staging preflight passed')
        return
    channel=ROOT+'-release:staging'
    run('docker','pull',channel)
    v=verify(json.loads(run('docker','image','inspect','-f','{{json .Config.Labels}}',channel)))
    order=[v['run'],v['attempt']]
    if order<=state.get('order',[0,0]) or v['sha']==state.get('rejected'):
        return
    require(-300<=time.time()-v['time']<=7*86400,'Expired or future release')
    new={}
    old={}
    for s,i in [('website',2 if len(files)>1 else 0),('publisher',1)]:
        target=['website','publisher','network'][i]
        ref=ROOT+'-'+target+'@'+v['images'][i]
        run('docker','pull',ref)
        require(run('docker','image','inspect','-f','{{index .Config.Labels "org.opencontainers.image.revision"}}',ref)==v['sha'],'Revision mismatch')
        new[s]=ref
        old[s]='dawn-rollback-'+s+':'+str(v['run'])+'-'+str(v['attempt'])
        run('docker','tag',container(s)['Image'],old[s])
    rollout(dict(order=order,sha=v['sha'],old=old,new=new,files=files))

if __name__=='__main__':
    os.umask(0o077)
    os.environ.update(WEB_STATE='/var/lib/dawn-web',WEB_PORT='18081',WEB_ORIGIN='https://'+HOST,DOCKER_CONFIG='/etc/dawn-web-release')
    locks=[]
    for name in ['dawn-patch','dawn-new']:
        locks.append(open('/run/'+name+'.lock','a'))
        fcntl.flock(locks[-1],fcntl.LOCK_EX|fcntl.LOCK_NB)
    if '--preflight' in sys.argv:
        update(True)
        sys.exit(0)
    for unit in ['dawn-dev@site.timer','dawn-dev@site.service']:
        require(run('systemctl','show','-p','ActiveState','--value',unit) in ('inactive','failed'),'Legacy updater active')
    update('--check' in sys.argv)

PY
if test -f "$conf/public.pem"; then
  cmp "$conf/public.pem" public.pem || { echo 'Staging key mismatch. Stopped.'; exit 1; }
fi
docker compose version
openssl pkey -pubin -in public.pem -noout
python3 update.py --preflight
if ! test -s "$conf/config.json"; then
  read -rp "GitHub username for GHCR pulls: " login
  read -rsp "GitHub classic PAT with read:packages only: " token; echo
  docker --config "$conf" login ghcr.io -u "$login" --password-stdin <<<"$token"
  unset token
fi
python3 - <<'CHECK'
import update as u, json
u.KEY='public.pem'
channel=u.ROOT+'-release:staging'
u.run('docker','pull',channel)
v=u.verify(json.loads(u.run('docker','image','inspect','-f','{{json .Config.Labels}}',channel)))
u.require(-300<=u.time.time()-v['time']<=7*86400,'Expired or future release')
print('Signed release verified',v['sha'])
CHECK
install -m600 public.pem "$conf/public.pem"
install -m700 update.py "$conf/update.py"
cat >/etc/systemd/system/dawn-web-release.service <<'UNIT'
[Unit]
Description=Verify and update Dawnbringer staging website
After=docker.service network-online.target
Requires=docker.service
[Service]
Type=oneshot
UMask=0077
TimeoutStartSec=20min
ExecStart=/usr/bin/python3 -u /etc/dawn-web-release/update.py
UNIT
cat >/etc/systemd/system/dawn-web-release.timer <<'UNIT'
[Unit]
Description=Check signed website releases
[Timer]
OnActiveSec=30s
OnUnitInactiveSec=2min
AccuracySec=5s
[Install]
WantedBy=timers.target
UNIT
systemctl daemon-reload
if systemctl is-active --quiet dawn-dev@site.timer || systemctl is-enabled --quiet dawn-dev@site.timer; then
  systemctl disable --now dawn-dev@site.timer
fi
python3 "$conf/update.py" --check
systemctl enable --now dawn-web-release.timer
systemctl is-active dawn-web-release.timer

systemctl start dawn-web-release.service
journalctl -u dawn-web-release.service -n 12 --no-pager
