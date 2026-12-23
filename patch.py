"""Rebuild only managed Dawn runtime images. No Git fetch or host package changes."""
import argparse
import contextlib
import datetime
import fcntl
import json
import hashlib
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess as sp
import sys
import tempfile
import time

ROOT=Path('/opt/dawn-patch')
UNITS=Path('/etc/systemd/system')
WEB=Path('/opt/dawn-web')
API=Path('/opt/dawn-api')
WORK=Path('/opt/dawn-worker')
GROUPS={'web':('website','publisher','cache'),'api':('public','broker','observer'),'worker':('mail',)}
PROJECT={'web':'dawn-web','api':'dawn-api','worker':'dawn-mail-worker'}
LOCKS={'web':['dawn-new'],'api':['dawn-api-bootstrap','dawn-api-admin'],'worker':['dawn-worker-install']}
BASE={'website':'php:8.4-apache-bookworm','publisher':'php:8.4-apache-bookworm',
      'cache':'nginx:1.28-alpine','api':'debian:trixie-slim','mail':'python:3.12-slim'}
PACKAGES={'website':'libpq-dev curl','publisher':'libpq-dev curl libpng-dev libwebp-dev libjpeg62-turbo-dev',
          'api':'ca-certificates python3-psycopg python3 python3-cryptography gunicorn bind9-dnsutils openssh-client openssl tzdata apache2-utils',
          'mail':'bind9-dnsutils ca-certificates'}
PATHS={'website':['/srv/web','/etc/dawn.conf'],'publisher':['/srv/web','/etc/dawn.conf','/seed'],
       'api':['/app'],'mail':['/app']}
BRANCH={'website':'8.4','publisher':'8.4','mail':'3.12','cache':'1.28'}
DIGEST=r'sha256:[a-f0-9]{64}'

def require(ok,msg):
    if not ok: raise RuntimeError(msg)

def cmd(*args,body=None,timeout=90):
    return sp.run(args,input=body,text=True,stdout=sp.PIPE,check=True,timeout=timeout).stdout.strip()

def docker(*args,**kw):
    return cmd('docker',*args,**kw)

def write(path,data,mode=0o600):
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        os.fchmod(f.fileno(),mode)
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name,path)
    fd=os.open(path.parent,os.O_DIRECTORY)
    try: os.fsync(fd)
    finally: os.close(fd)

def kind(service):
    return 'api' if service in GROUPS['api'] else service

def fpm_stack(k,compose):
    return k in ('website','publisher') and (compose.parent/'fpm.conf').is_file()

def runtime(k,fpm=False):
    src='FROM '+BASE[k]+'\nUSER root\n'
    if fpm:
        require(k in ('website','publisher'),'FPM is web-only')
        src='FROM php:8.4-fpm-bookworm\nUSER root\n'
    if k=='cache':
        return src+'RUN apk upgrade --no-cache\nUSER 101:101\n'
    src+=('RUN apt-get -o APT::Update::Error-Mode=any update && '
          'DEBIAN_FRONTEND=noninteractive apt-get -y --no-remove upgrade && '
          'DEBIAN_FRONTEND=noninteractive apt-get -y --no-install-recommends install '+PACKAGES[k]+((' libfcgi-bin nginx-light' if k=='publisher' else ' libfcgi-bin') if fpm else '')+
          ' && rm -rf /var/lib/apt/lists/*\n')
    if k in ('website','publisher'):
        src+='RUN docker-php-ext-install pdo_pgsql && cp "$PHP_INI_DIR/php.ini-production" "$PHP_INI_DIR/php.ini" && install -d -o www-data -g www-data /var/lib/dawn-cache\n'
        if k=='publisher':
            src+='RUN docker-php-ext-configure gd --with-jpeg --with-webp && docker-php-ext-install -j2 gd\n'
    if fpm:src+='RUN install -d -o www-data -g www-data -m 0750 /run/dawn\n'
    return src

def paths(k,fpm):
    if not fpm:return PATHS.get(k,[])
    return ['/srv/web','/usr/local/etc/dawn-fpm.conf']+(['/etc/dawn.conf','/seed','/srv/start.sh'] if k=='publisher' else [])

def overlay(k,fpm=False):
    require(k in PATHS,'Unknown application')
    src='FROM dawn-patch-'+k+':source AS deployed\nFROM dawn-patch-'+k+':runtime\n'
    for folder in paths(k,fpm): src+='COPY --from=deployed '+folder+' '+folder+'\n'
    if k=='api':
        return src+'ENV DAWN_QUEUE_DIR=/var/lib/dawn-queue PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp\nWORKDIR /app\nUSER 32001:32001\n'
    if k=='mail':
        return src+'WORKDIR /app\nUSER 65532:65532\nENTRYPOINT ["python","-B","-u","client.py"]\n'
    if fpm:
        src+='USER www-data\n'
        if k=='publisher':return src+'ENTRYPOINT ["/bin/bash","/srv/start.sh"]\n'
        return src+"HEALTHCHECK --interval=10s --timeout=4s --start-period=10s --retries=3 CMD SCRIPT_FILENAME=/srv/web/public/index.php REQUEST_METHOD=GET REQUEST_URI=/_epoch SCRIPT_NAME=/index.php cgi-fcgi -bind -connect /run/dawn/php.sock | grep -q \"^Status: 204\"\nENTRYPOINT [\"php-fpm\",\"-F\",\"-y\",\"/usr/local/etc/dawn-fpm.conf\"]\n"
    address='127.0.0.1' if k=='publisher' else '0.0.0.0'
    return src+'ENV LISTEN_ADDR='+address+':8080\nUSER www-data\nENTRYPOINT ["apache2","-f","/etc/dawn.conf","-DFOREGROUND"]\n'

def probe(image,script,*mounts):
    return docker('run','--rm','--network','none','--read-only','--cap-drop','ALL',
                  '--security-opt','no-new-privileges','--pids-limit','96','--memory','256m',
                  '--tmpfs','/tmp:rw,noexec,nosuid,size=32m',*mounts,'--entrypoint','/bin/sh',image,'-ec',script)

def fingerprint(image,k,fpm=False):
    app=' '.join(paths(k,fpm))
    script='. /etc/os-release; echo "$ID $VERSION_ID"; '
    if k=='cache':
        script+='nginx -v 2>&1; sha256sum /lib/apk/db/installed'
    else:
        script+=('php -r \'echo PHP_VERSION,PHP_EOL;\'; ' if k in ('website','publisher') else 'python3 -V; ')
        script+="dpkg-query -W | LC_ALL=C sort | sha256sum; find "+app+" -type f -exec sha256sum {} + | LC_ALL=C sort | sha256sum"
    return probe(image,script).splitlines()

def validate(k,old,new):
    require(len(old)==len(new)==(3 if k=='cache' else 4),'Unexpected runtime evidence')
    if k=='cache':
        # Alpine VERSION_ID includes its patch number, e.g. 3.23.3 -> 3.23.8.
        versions=[re.fullmatch(r'alpine (\d+)[.](\d+)[.](\d+)',r[0]) for r in (old,new)]
        require(all(versions),'Unexpected nginx distribution')
        a,b=[tuple(map(int,m.groups())) for m in versions]
        require(a[:2]==b[:2] and b>=a,'Alpine series change or downgrade')
    else:
        require(old[0]==new[0],'Distribution change held for manual review')
    if k!='cache':require(old[-1]==new[-1],'Application contents changed')
    def version(line):
        match=re.search(r'(\d+)\.(\d+)\.(\d+)',line)
        require(match,'Missing runtime version')
        return tuple(map(int,match.groups()))
    before,after=version(old[1]),version(new[1])
    require(before[:2]==after[:2] and before<=after,'Runtime series changed or downgraded')
    if k in BRANCH:require('.'.join(map(str,after[:2]))==BRANCH[k],'Wrong runtime')
    return old!=new

def smoke(image,k,compose):
    if k=='cache':
        probe(image,'nginx -t','-v',str(compose.parent/'cache.conf')+':/etc/nginx/nginx.conf:ro')
    elif k=='api':
        probe(image,"python3 -B -c 'import basic, broker, pgstore, observe; assert callable(basic.application) and callable(broker.worker_api)'")
    elif k=='mail':
        probe(image,"python -B -c 'import client, observe; assert callable(client.run)'")
    else:
        cond=' && extension_loaded("gd")' if k=='publisher' else ''
        verify='apache2 -f /etc/dawn.conf -t'
        if fpm_stack(k,compose):
            verify='php-fpm -t -y /usr/local/etc/dawn-fpm.conf && ! command -v apache2 && command -v cgi-fcgi'
            if k=='publisher':verify+=' && bash -n /srv/start.sh && nginx -t -c /etc/dawn.conf'
        probe(image,verify+" && php -r 'exit(extension_loaded(\"pdo_pgsql\")"+cond+" ? 0 : 1);' && php -l /srv/web/public/index.php")

def build(k,old,compose):
    fpm=fpm_stack(k,compose)
    prefix='dawn-patch-'+k
    docker('tag',old,prefix+':source')
    docker('build','--builder','default','--pull','--no-cache','-t',prefix+':runtime','-',body=runtime(k,fpm),timeout=1200)
    tag=prefix+':runtime'
    if k!='cache':
        tag=prefix+':tested'
        docker('build','--builder','default','--pull=false','--network=none','-t',tag,'-',body=overlay(k,fpm),timeout=180)
    new=docker('image','inspect','--format','{{.Id}}',tag)
    require(re.fullmatch(DIGEST,new),'Missing candidate')
    smoke(new,k,compose)
    before,after=fingerprint(old,k,fpm),fingerprint(new,k,fpm)
    changed=validate(k,before,after)
    print(k,before[:2],'->',after[:2],new,'changed' if changed else 'unchanged',flush=True)
    return new if changed else old

def config(group):
    if group=='web':
        rev=(WEB/'website-revision').read_text().strip()
        require(re.fullmatch('[a-f0-9]{40}',rev) and (WEB/'.managed').exists(),'Managed web checkout required')
        cfg=WEB/rev/'stack/compose.yaml'
        os.environ.update(WEB_STATE='/var/lib/dawn-web',WEB_PORT='18081',WEB_ORIGIN='https://new.dawnbringer.net')
    elif group=='api':
        src=(API/'current').resolve(strict=True)
        require(src.parent==API/'releases' and (API/'.managed').exists(),'Managed API required')
        gid=Path('/etc/dawn-api/web-gid').read_text().strip()
        require(gid.isdecimal() and int(gid)>0,'Invalid web group')
        os.environ.update(DAWN_REV='patch-current',STATE='/var/lib/dawn-api',WEB_GID=gid)
        cfg=src/'debian/compose.yaml'
    else:
        require(not Path('/var/lib/dawn-manager/pending').exists(),'Awaiting worker recovery')
        cfg=WORK/'worker/compose.yaml'
    require(cfg.is_file() and cfg.resolve()==cfg and cfg.stat().st_uid==0 and not cfg.stat().st_mode&0o022,'Unsafe Compose file')
    return cfg

def dc(group,cfg,*args):
    return docker('compose','--env-file','/dev/null','-p',PROJECT[group],'-f',cfg,*args,timeout=180)

def current(group,cfg):
    images={}
    for service in GROUPS[group]:
        cid=dc(group,cfg,'ps','-q',service)
        require(re.fullmatch('[0-9a-f]{12,64}',cid),'Expected one running '+service)
        actual,ref,running=docker('inspect','--format','{{.Image}} {{.Config.Image}} {{.State.Running}}',cid).split()
        require(re.fullmatch(DIGEST,actual) and running=='true','Container stopped')
        if group=='api':
            require(re.fullmatch('dawn-api-local:([a-f0-9]{40,64}|patch-current|dev-blue|dev-green)',ref),'Unmanaged API image')
        elif service=='cache':
            require(ref in (BASE['cache'],'dawn-patch-cache:active'),'Unexpected cache image')
            require(docker('port',cid,'8080/tcp')=='127.0.0.1:18081','Unexpected binding')
        else:
            name=PROJECT[group]+'-'+service
            require(ref in (name,name+':latest'),'Unexpected Compose image')
        images[service]=actual
    if group=='api':require(len(set(images.values()))==1,'Mixed API release')
    return images

def health(group,cfg):
    if group=='worker':
        dc(group,cfg,'exec','-T','mail','python','-B','-c',
           'import os,time; assert 0<=time.time()-os.stat("/tmp/heartbeat").st_mtime<30')
    elif group=='web':
        url='http://127.0.0.1:18081'
        def get(path):return cmd('curl','-qfsS','--noproxy','*','--max-time','8',url+path)
        require('DNS record inspector' in get('/'),'Homepage missing')
        require(json.loads(get('/api/articles/latest'))['items'][0]['cards'],'Empty article feed')
        require('Article archive' in get('/blog/?page=1'),'Origin unavailable')
        require(dc(group,cfg,'exec','-T','publisher','curl','-qsS','--max-time','5','-o','/dev/null','-w','%{http_code}',
                   'http://127.0.0.1:8080/v1/settings')=='401','Publisher authorization failed')
    else:
        path=Path('/var/lib/dawn-api/sockets')
        def request(service,url,*args):
            return cmd('curl','-qsS','--max-time','8','--unix-socket',path/service/'http.sock',*args,'http://localhost'+url)
        require(json.loads(request('public','/health','-f'))['status']=='ok','API unavailable')
        require('online' in json.loads(request('public','/v1/basic/amp/status','-f'))['items'][0],'Fleet unavailable')
        require(request('broker','/exchange','-d','{}','-o','/dev/null','-w','%{http_code}')=='403','Broker authorization failed')

def apply(group,cfg,images,changed):
    for service in changed:
        image=images[service]
        require(re.fullmatch(DIGEST,image),'Invalid image identifier')
        tag={'cache':'dawn-patch-cache:active','api':'dawn-api-local:patch-current'}.get(kind(service),PROJECT[group]+'-'+service)
        docker('tag',image,tag)
        extra=[]
        if service=='cache':
            override=ROOT/'cache.json'
            write(override,b'{"services":{"cache":{"image":"dawn-patch-cache:active"}}}')
            extra=['-f',override]
        dc(group,cfg,*extra,'up','-d','--wait','--wait-timeout','90','--pull','never','--no-build','--no-deps','--force-recreate',service)
    for attempt in range(15):
        try:
            require(current(group,cfg)==images,'Image mismatch')
            health(group,cfg)
            time.sleep(3)
            health(group,cfg)
            return
        except (RuntimeError,sp.SubprocessError,ValueError,KeyError,IndexError):
            if attempt==14:raise
            time.sleep(2)

def rollback_slot(plan):
    # Receipts from the single-slot installer always used :previous.
    require(isinstance(plan,dict),'Invalid patch receipt')
    slot=plan.get('rollback_slot','previous')
    require(slot in ('previous','previous-alt'),'Invalid rollback slot')
    return slot

def next_rollback_slot(group):
    receipt=ROOT/(group+'.last')
    require(not receipt.is_symlink(),'Unexpected rollback receipt')
    if not receipt.exists():return 'previous'
    require(receipt.is_file() and receipt.stat().st_size<=32768,'Invalid rollback receipt')
    prior=rollback_slot(json.loads(receipt.read_text()))
    return 'previous-alt' if prior=='previous' else 'previous'

def validate_plan(group,cfg,plan):
    rollback_slot(plan)
    # Both automatic recovery and operator rollback must match the same release.
    require(plan['config']==str(cfg) and plan.get('compose_sha256')==hashlib.sha256(cfg.read_bytes()).hexdigest(),
            'Compose changed or patch predates guarded recovery')
    before,after=plan['old'],plan['new']
    for images in (before,after):
        require(set(images)==set(GROUPS[group]) and all(re.fullmatch(DIGEST,x) for x in images.values()),
                'Invalid patch inventory')
        if group=='api':require(len(set(images.values()))==1,'Mixed API release')
    targets=plan['changed']
    require(targets and sorted(targets)==sorted(s for s in before if before[s]!=after[s]),'Invalid patch targets')
    return before,after,targets

def recover(group,cfg,journal):
    plan=json.loads(journal.read_text())
    before,after,targets=validate_plan(group,cfg,plan)
    # Never overwrite a newer development release after an interrupted switch.
    for service in GROUPS[group]:
        cid=dc(group,cfg,'ps','--all','-q',service)
        if cid:
            found=docker('inspect','--format','{{.Image}}',cid)
            require(found in (before[service],after[service]),'Recovery held after another deployment')
        else:
            require(service in targets,'Recovery held for missing unchanged service')
    # Resolve every rollback image before touching the first service.
    for image in set(before[s] for s in targets):
        require(docker('image','inspect','--format','{{.Id}}',image)==image,'Recovery image unavailable')
    print('Restoring previous images',group,flush=True)
    apply(group,cfg,before,targets)
    journal.unlink()

def capacity():
    disk=shutil.disk_usage(docker('info','--format','{{.DockerRootDir}}'))
    require(disk.free>=max(4*1024**3,disk.total//10),'Insufficient Docker disk space')

def rollback(group,cfg):
    """Undo just the most recent successful runtime patch in this group."""
    journal=ROOT/(group+'.pending')
    last=ROOT/(group+'.last')
    require(not journal.exists(),'Interrupted switch needs recovery')
    require(last.is_file(),'No previous patch recorded')
    plan=json.loads(last.read_text())
    before,after,targets=validate_plan(group,cfg,plan)
    capacity()
    for service in targets:
        previous='dawn-patch-'+kind(service)+':'+rollback_slot(plan)
        require(docker('image','inspect','--format','{{.Id}}',previous)==before[service],
                'Rollback image missing or superseded')
    require(current(group,cfg)==after,'Refusing rollback across a newer deployment')
    # An interrupted undo must recover to the images running before this command.
    undo=dict(plan,old=after,new=before,time=datetime.datetime.now(datetime.timezone.utc).isoformat())
    write(journal,json.dumps(undo).encode())
    try:
        apply(group,cfg,before,targets)
        os.replace(journal,ROOT/(group+'.undone'))
    except BaseException:
        recover(group,cfg,journal)
        raise
    last.unlink()
    print('Restored and verified',group,targets,flush=True)

def patch(group,cfg,activate):
    journal=ROOT/(group+'.pending')
    if journal.exists():
        require(activate,'Interrupted deployment needs recovery')
        recover(group,cfg,journal)
        return
    manifest=hashlib.sha256(cfg.read_bytes()).hexdigest()
    old=current(group,cfg)
    health(group,cfg)
    capacity()
    print(group,'running',old,flush=True)
    builds={}
    new={}
    for service,image in old.items():
        k=kind(service)
        if k not in builds:
            builds[k]=build(k,image,cfg)
            capacity()
        new[service]=builds[k]
    changed=[s for s in old if old[s]!=new[s]]
    if not changed or not activate:return
    require(current(group,cfg)==old,'Concurrent deployment')
    health(group,cfg)
    capacity()
    require(hashlib.sha256(cfg.read_bytes()).hexdigest()==manifest,'Compose changed during build')
    # Protect the completed receipt until the candidate passes BOTH health probes.
    # An aborted tag, failed switch or interrupted recovery leaves its slot alone.
    slot=next_rollback_slot(group)
    for service in changed:
        previous='dawn-patch-'+kind(service)+':'+slot
        docker('tag',old[service],previous)
        require(docker('image','inspect','--format','{{.Id}}',previous)==old[service],
                'Rollback tag verification failed')
    record=dict(config=str(cfg),compose_sha256=manifest,old=old,new=new,changed=changed,rollback_slot=slot,time=datetime.datetime.now(datetime.timezone.utc).isoformat())
    write(journal,json.dumps(record).encode())
    try:
        apply(group,cfg,new,changed)
        os.replace(journal,ROOT/(group+'.last'))
        print('Activated and verified',group,changed,flush=True)
    except BaseException:
        recover(group,cfg,journal)
        raise

def execute(group,activate,undo=False):
    with contextlib.ExitStack() as stack:
        for name in ['dawn-patch',*LOCKS[group]]:
            fd=stack.enter_context(open('/run/'+name+'.lock','a'))
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if undo:return rollback(group,config(group))
        patch(group,config(group),activate)

SERVICE="""[Unit]
Description=Refresh and verify Dawn %i container runtimes
After=docker.service network-online.target
[Service]
Type=oneshot
UMask=0077
TimeoutStartSec=2h
TimeoutStopSec=10min
ExecStart=/usr/bin/python3 -I /opt/dawn-patch/patch.py run %i
"""
TIMER="""[Unit]
Description=Daily Dawn %i container runtime check
[Timer]
OnCalendar=*-*-* 06:20:00 UTC
RandomizedDelaySec=15min
Persistent=yes
[Install]
WantedBy=timers.target
"""

def status(role):
    print('Engine',docker('version','--format','{{.Server.Version}}'),'Compose',docker('compose','version','--short'))
    units=['dawn-patch@'+role+'.timer','dawn-patch@'+role+'.service']
    if role=='server':
        units.extend('dawn-'+k+'-'+task+'.service' for k in ('web','api') for task in ('save','verify'))
    for unit in units:
        try:
            print(unit,cmd('systemctl','show',unit,'-p','LoadState,ActiveState,Result,ExecMainExitTimestamp,NextElapseUSecRealtime'))
        except sp.CalledProcessError:
            print(unit,'no evidence available')
    disk=shutil.disk_usage(docker('info','--format','{{.DockerRootDir}}'))
    print('Docker free GiB',round(disk.free/2**30,1))
    for group in (['web','api'] if role=='server' else ['worker']):
        for suffix in ('last','pending','undone'):
            path=ROOT/(group+'.'+suffix)
            if path.exists():
                data=json.loads(path.read_text())
                print(group,suffix,data['time'],data['changed'])
        print(group,current(group,config(group)))
        health(group,config(group))
        print(group,'health passed')

def main(action,role):
    require(os.geteuid()==0,'Run as root')
    os.umask(0o077)
    os.environ.clear()
    os.environ.update(PATH='/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin',HOME='/root',
                      LANG='C.UTF-8',DOCKER_HOST='unix:///var/run/docker.sock',COMPOSE_DISABLE_ENV_FILE='1')
    if action=='rollback':
        require(role in GROUPS,'Specify exactly one group: web, api or worker')
        return execute(role,False,undo=True)
    require(role in ('server','worker'),'Specify server or worker')
    if action=='status':return status(role)
    ROOT.mkdir(mode=0o700,exist_ok=True)
    require(ROOT.resolve()==ROOT and ROOT.stat().st_uid==0 and not ROOT.stat().st_mode&0o077,'Private patch directory required')
    timer='dawn-patch@'+role+'.timer'
    if action=='disable':
        cmd('systemctl','disable','--now',timer)
        return
    errors=[]
    for group in (['web','api'] if role=='server' else ['worker']):
        try:execute(group,action=='run')
        except Exception as error:
            print(group,'failed',type(error).__name__,str(error) if isinstance(error,RuntimeError) else '',file=sys.stderr)
            errors.append(group)
    require(not errors,'Unsuccessful groups: '+','.join(errors))
    if action=='install':
        write(ROOT/'patch.py',Path(__file__).read_bytes(),0o700)
        for suffix,unit in [('service',SERVICE),('timer',TIMER)]:
            write(UNITS/('dawn-patch@.'+suffix),unit.encode(),0o644)
        cmd('systemctl','daemon-reload')
        cmd('systemctl','enable','--now',timer)
        print(cmd('systemctl','is-active',timer),timer)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['check','install','run','disable','status','rollback'])
    parser.add_argument('role',choices=['server','worker','web','api'])
    args=parser.parse_args()
    def halt(*_):raise SystemExit(1)
    signal.signal(signal.SIGTERM,halt)
    main(args.action,args.role)
