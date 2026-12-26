"""Read-only local Dawn deployment and capacity summary. No credentials or logs."""
import datetime as dt
from pathlib import Path
import re
import os
import json
import ssl
import shutil
import subprocess as sp
import sys
import time

def command(*args):
    try:
        p=sp.run(args,capture_output=True,text=True,timeout=10)
        return p.stdout.strip() if p.returncode==0 else ''
    except (OSError,sp.TimeoutExpired):
        return ''

def read(path):
    try: return Path(path).read_text().strip()
    except (OSError,UnicodeError): return ''

def revision(path):
    value=read(path)
    return value[:12] if re.fullmatch('[a-f0-9]{40}(?:[a-f0-9]{24})?',value) else 'unconfirmed'

def freshness(stamp,limit,now=None):
    if not stamp:return 'UNKNOWN'
    delta=(time.time() if now is None else now)-stamp
    if delta<0:return 'UNKNOWN clock mismatch'
    return ('STALE' if delta>limit*3600 else 'recent')+' %.1f h ago'%(delta/3600)

def snapshot(role,base=Path('/etc/dawn-backup')):
    # Only the standard local repository. Never execute a shell environment file.
    repository='/var/backups/dawn-'+role
    key=str(base/(role+'.key'))
    config=read(base/(role+'.env')).splitlines()
    if config!=['RESTIC_REPOSITORY='+repository,'RESTIC_PASSWORD_FILE='+key]:return
    try:
        data=json.loads(command('restic','--no-cache','--no-lock','-r',repository,'--password-file',key,
                                'snapshots','--tag','dawn-'+role,'--latest','1','--json'))
        if not isinstance(data,list):return
        times=[dt.datetime.fromisoformat(item['time'].replace('Z','+00:00')) for item in data
               if isinstance(item['tags'],list) and 'dawn-'+role in item['tags']]
        if times and all(t.tzinfo for t in times):return max(times).timestamp()
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError,OSError):pass

def restore_evidence(role):
    expected='dawn-'+role+' restore verification passed'
    result=command('journalctl','--no-pager','-o','json','-n','1','--grep','^'+expected+'$',
                   '_SYSTEMD_UNIT=dawn-'+role+'-verify.service')
    try:
        entry=json.loads(result)
        if entry['MESSAGE']==expected:return int(entry['__REALTIME_TIMESTAMP'])/1000000
    except (ValueError,TypeError,KeyError,OverflowError):pass

def unit_status(unit):
    result=command('systemctl','show',unit,'-p','LoadState,ActiveState,Result,ExecMainExitTimestamp,NextElapseUSecRealtime')
    print(unit,result.replace('\n',' ') or 'UNKNOWN')

def certificate(label,cert):
    line=command('openssl','x509','-noout','-enddate','-in',cert) if cert.is_file() else ''
    try:
        end=ssl.cert_time_to_seconds(line.split('=',1)[1])
        remaining=(end-time.time())/86400
        state='EXPIRED' if remaining<=0 else 'DUE' if remaining<14 else 'expires'
        print(label,state,line.split('=',1)[1],'(%.1f days)'%remaining)
    except (ValueError,IndexError,OverflowError):print(label,'expiry UNKNOWN')

def retention():
    listing=command('docker','image','ls','--no-trunc','--format','{{.Repository}}:{{.Tag}} {{.ID}}')
    if not listing:
        print('Dawn image inventory UNKNOWN')
        return
    releases=set()
    slots=set()
    rollback=set()
    for line in listing.splitlines():
        if re.fullmatch(r'dawn-api-local:dev-(blue|green) sha256:[0-9a-f]{64}',line):
            slots.add(line.split()[0].split(':')[1]+' '+line.split('sha256:')[1][:12])
        if re.fullmatch(r'dawn-api-local:[0-9a-f]{40}(?:[0-9a-f]{24})? sha256:[0-9a-f]{64}',line):
            releases.add(line.split()[0])
        if re.fullmatch(r'dawn-(?:(?:patch-[a-z]+|web-website):previous|mail-worker-previous:latest) sha256:[0-9a-f]{64}',line):
            rollback.add(line.split()[0])
    print('API revision tags',len(releases),'REVIEW retention' if len(releases)>5 else '')
    print('API development tags',', '.join(sorted(slots)) or 'none seen')
    print('Previous tags',', '.join(sorted(rollback)) or 'none seen')
    print('Inventory only. Untagged layers and build cache are outside this count.')

PATCH_SCOPES={'web':('dawn-web',('website','publisher','cache')),
              'api':('dawn-api',('public','broker','observer')),
              'worker':('dawn-mail-worker',('mail',))}

def compose_evidence(group,plan,base=Path('/opt'),pending=Path('/var/lib/dawn-manager/pending'),owner=0):
    """Derive the same managed location as patch.config. Never open a journal-supplied path."""
    import hashlib
    try:
        if group=='web':
            root=base/'dawn-web'
            rev=read(root/'website-revision')
            if not (root/'.managed').exists() or not re.fullmatch('[a-f0-9]{40}',rev):
                return 'UNKNOWN managed website'
            path=root/rev/'stack/compose.yaml'
        elif group=='api':
            root=base/'dawn-api'
            src=(root/'current').resolve(strict=True)
            if not (root/'.managed').exists() or src.parent!=root/'releases':
                return 'UNKNOWN managed API'
            path=src/'debian/compose.yaml'
        elif group=='worker':
            if pending.exists():return 'HELD pending worker recovery'
            path=base/'dawn-worker/worker/compose.yaml'
        else:return 'UNKNOWN patch scope'
        if not plan.get('config'):return 'UNKNOWN recorded Compose location'
        if plan['config']!=str(path):return 'SUPERSEDED Compose location'
        if not path.is_file() or path.resolve(strict=True)!=path:return 'UNKNOWN Compose file'
        stat=path.stat()
        if stat.st_uid!=owner or stat.st_mode&0o022 or stat.st_size>1048576:
            return 'UNKNOWN Compose ownership, permissions or size'
        if hashlib.sha256(path.read_bytes()).hexdigest()!=plan['compose_sha256']:
            return 'SUPERSEDED Compose contents'
        return ''
    except (OSError,ValueError,RuntimeError,KeyError,TypeError):
        return 'UNKNOWN managed Compose evidence'

def rollback_images(group,root=Path('/opt/dawn-patch')):
    """Only compare the images. Compose and health gates still belong to patch.py."""
    project,services=PATCH_SCOPES[group]
    if (root/(group+'.pending')).exists():return 'HELD interrupted switch'
    record=root/(group+'.last')
    if not record.is_file():return 'No readable completed patch record'
    try:
        if record.is_symlink() or record.stat().st_size>32768:return 'UNKNOWN patch record'
        plan=json.loads(record.read_text())
        old,new=plan['old'],plan['new']
        for images in (old,new):
            if not isinstance(images,dict) or set(images)!=set(services) or not all(
                    re.fullmatch('sha256:[a-f0-9]{64}',v) for v in images.values()):
                return 'UNKNOWN patch inventory'
            if group=='api' and len(set(images.values()))!=1:return 'HELD mixed API images'
        changed=sorted(s for s in services if new[s]!=old[s])
        if not changed or sorted(plan['changed'])!=changed or not re.fullmatch('[a-f0-9]{64}',plan['compose_sha256']):
            return 'UNKNOWN patch metadata'
    except (OSError,ValueError,TypeError,KeyError,RecursionError):
        return 'UNKNOWN patch record'
    issue=compose_evidence(group,plan)
    if issue:return issue
    for service in services:
        cid=command('docker','ps','--no-trunc','-q','--filter','label=com.docker.compose.project='+project,
                    '--filter','label=com.docker.compose.service='+service)
        if not re.fullmatch('[a-f0-9]{64}',cid):return 'UNKNOWN running container for '+service
        image=command('docker','inspect','--format','{{.Image}}',cid)
        if not image:return 'UNKNOWN running image for '+service
        if image!=new[service]:return 'SUPERSEDED or changed deployment for '+service
    for service in changed:
        kind='api' if group=='api' else service
        tag='dawn-patch-'+kind+':previous'
        prior=command('docker','image','inspect','--format','{{.Id}}',tag)
        if prior!=old[service]:return 'REVIEW previous image missing, changed or unreadable for '+service
    return 'Current and previous IDs match journal. Compose digest matches. Health checks still required.'

def policy_status(base=Path('/opt/dawn-dev')):
    approval=read(base/'agent.json')
    if not approval:return 'No readable approval'
    try:
        expiry=json.loads(approval)['until']
        if not isinstance(expiry,str) or not re.fullmatch('[0-9]{10}',expiry):raise ValueError()
    except (ValueError,KeyError,TypeError,RecursionError):
        return 'UNKNOWN approval'
    if (base/'policy-v1.attempt').exists():return 'In progress or HELD. Inspect API journal.'
    if (base/'policy-v1.done').exists():
        return 'Activation recorded' if read(base/'policy-v1.done')==approval else 'Different approval recorded'
    if expiry!=read(base/'until') or time.time()>=int(expiry):return 'HELD expired or different window'
    return 'Awaiting activation'

def timer_state(name,expected):
    raw=command('systemctl','show',name,'-p','LoadState,ActiveState,UnitFileState')
    fields=dict(line.split('=',1) for line in raw.splitlines() if '=' in line)
    if fields.get('LoadState')!='loaded':return 'UNKNOWN timer unavailable'
    active=fields.get('ActiveState')
    enabled=fields.get('UnitFileState')
    if not active or not enabled:return 'UNKNOWN timer state'
    if (active,enabled)==(('active','enabled') if expected else ('inactive','disabled')):
        return 'active and enabled' if expected else 'stopped and disabled'
    return 'REVIEW '+active+' / '+enabled


# Upper bound for this sprint only. Earlier host deadlines still take precedence.
SPRINT_END=1798250217
PATCH_SHA='38953085ac68c152b9f0879b58f9d4051a1280effdf35c6d20aeb87a7c59b774'
DEV_SHA='1b2ba14be0af25494e8825a5b5641fe2524b232601b777a6b05951714b89705e'

WORKER_SHA='129f297af7c4a9a10076ab0e99c3af9f7b6e84140fe191941ce3e7de1d382cb1'
ORIGINAL_WORKER_SHA='272d840a36c7f0e4b9b992e475e3a30688c6daf6744f2427f869983aa5f317ff'

def updater_digest(path,mode,owner=0):
    """Fingerprint a fixed, trusted installer path without running any installer."""
    import hashlib,stat
    try:
        if path.resolve(strict=True)!=path:return None
        parent=path.parent.stat()
        if parent.st_uid!=owner or parent.st_mode&0o022:return None
        info=path.lstat()
        limit=262144 if path.name=='dev.py' else 131072
        if (not stat.S_ISREG(info.st_mode) or info.st_uid!=owner or info.st_nlink!=1
                or stat.S_IMODE(info.st_mode)!=mode or not 0<info.st_size<=limit):return None
        with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:
            if os.fstat(f.fileno())!=info:return None
            raw=f.read(limit+1)
            end=os.fstat(f.fileno())
        if len(raw)!=info.st_size or (end.st_mtime_ns,end.st_ctime_ns)!=(info.st_mtime_ns,info.st_ctime_ns):
            return None
        if not os.path.samestat(path.lstat(),info):return None
        return hashlib.sha256(raw).hexdigest()
    except (OSError,RuntimeError):return None

def updater_report(role,base=Path('/opt'),owner=0):
    """A compact file identity report. It never asserts deployment or service health."""
    if role not in ('server','worker'):raise ValueError('Choose server or worker')
    checks=[('patch.py',base/'dawn-patch/patch.py',0o700,PATCH_SHA)]
    if role=='server':
        checks.append(('dev.py',base/'dawn-dev/dev.py',0o700,DEV_SHA))
    else:
        checks.extend([('update.sh',base/'dawn-worker/update.sh',0o755,WORKER_SHA),
                       ('original backup',base/'dawn-worker/update.sh.before-source-refresh',0o600,ORIGINAL_WORKER_SHA)])
    print(role,'| installed file SHA-256 |',dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds'))
    matched=True
    for name,path,mode,expected in checks:
        value=updater_digest(path,mode,owner)
        state='MATCH' if value==expected else ('DIFFERENT' if value else 'UNKNOWN')
        if name=='update.sh' and value==ORIGINAL_WORKER_SHA:state='ORIGINAL'
        print(name,state)
        if value:print(value)
        if state!='MATCH':matched=False
    print('File evidence only. Check timers, rollback and running images separately.')
    return matched


def patch_version(path=Path('/opt/dawn-patch/patch.py')):
    import hashlib
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size>131072:
            return 'UNKNOWN installer'
        digest=hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return 'UNKNOWN installer'
    return digest[:12]+(' matches reviewed patch.py' if digest==PATCH_SHA else ' REVIEW different patch.py')

def dev_version(path=Path('/opt/dawn-dev/dev.py')):
    """Report a fingerprint, never the updater's contents."""
    import hashlib
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size>262144:
            return 'UNKNOWN installer'
        digest=hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return 'UNKNOWN installer'
    return digest+(' matches reviewed server source poller' if digest==DEV_SHA else ' REVIEW different updater')

def source_depth(images):
    """Read immutable image metadata, without starting or entering a container."""
    if len(images)!=1:return 'UNKNOWN expected one running source image'
    image=next(iter(images))
    if not re.fullmatch('sha256:[a-f0-9]{64}',image):return 'UNKNOWN image ID'
    raw=command('docker','image','inspect','--format','{{json .RootFS.Layers}}',image)
    if len(raw)>65536:return 'UNKNOWN layer inventory'
    try:
        layers=json.loads(raw)
        if (not isinstance(layers,list) or not 1<=len(layers)<=256 or
                not all(isinstance(layer,str) and re.fullmatch('sha256:[a-f0-9]{64}',layer) for layer in layers)):
            raise ValueError()
    except (ValueError,TypeError,RecursionError):return 'UNKNOWN layer inventory'
    n=len(layers)
    level=('HOLD source build budget reached' if n>=90 else
           'REVIEW nearing source build budget' if n>=80 else 'within source build budget')
    return f'{n}/90 layers | {level} | image {image[7:19]}'

def poll_execution(role,deadline,now=None,uptime=None):
    """Report the temporary poll separately from release and runtime evidence."""
    name='dawn-dev@'+role+'.service'
    raw=command('systemctl','show',name,'-p',
                'LoadState,ActiveState,Result,ExecMainStatus,ExecMainExitTimestampMonotonic')
    state=dict(line.split('=',1) for line in raw.splitlines() if '=' in line)
    if state.get('LoadState')!='loaded':return 'UNKNOWN unit unavailable'
    now=time.time() if now is None else now
    live=bool(re.fullmatch('[0-9]{1,11}',deadline)) and now<min(int(deadline),SPRINT_END)
    active=state.get('ActiveState')
    if active in ('active','activating','deactivating','reloading'):
        return 'running, awaiting result' if live else 'REVIEW still running outside confirmed window'
    if (active=='failed' or state.get('Result') not in ('success',None,'')
            or state.get('ExecMainStatus') not in ('0',None,'')):
        return 'FAILED inspect '+name
    if active!='inactive':return 'UNKNOWN service state'
    if not live:return 'inactive outside confirmed window'
    stamp=state.get('ExecMainExitTimestampMonotonic','')
    if (state.get('Result')!='success' or state.get('ExecMainStatus')!='0'
            or not re.fullmatch('[0-9]{1,20}',stamp) or int(stamp)==0):
        return 'UNKNOWN no confirmed poll this boot'
    uptime=time.monotonic() if uptime is None else uptime
    elapsed=uptime-int(stamp)/1000000
    if elapsed<0:return 'UNKNOWN clock mismatch'
    return ('STALE' if elapsed>300 else 'recent')+f' poll completed {int(elapsed)} s ago'

def patch_execution(role,now=None):
    """Use completed systemd executions from this boot, including no-change runs."""
    name='dawn-patch@'+role+'.service'
    raw=command('systemctl','show',name,'-p',
                'LoadState,ActiveState,Result,ExecMainStatus,ExecMainExitTimestampMonotonic')
    state=dict(line.split('=',1) for line in raw.splitlines() if '=' in line)
    if state.get('LoadState')!='loaded':return 'UNKNOWN unit unavailable'
    active=state.get('ActiveState')
    if active=='activating':return 'running, awaiting result'
    if active=='failed' or state.get('Result') not in ('success',None,'') or state.get('ExecMainStatus') not in ('0',None,''):
        return 'FAILED inspect '+name
    stamp=state.get('ExecMainExitTimestampMonotonic','')
    if (active!='inactive' or state.get('Result')!='success' or state.get('ExecMainStatus')!='0'
            or not re.fullmatch('[0-9]{1,20}',stamp) or int(stamp)==0):
        return 'UNKNOWN no confirmed completion this boot'
    now=time.monotonic() if now is None else now
    completed=int(stamp)/1000000
    if completed>now:return 'UNKNOWN clock mismatch'
    return 'successful check · '+freshness(completed,30,now)

def handover(roles,deadline,now=None):
    now=time.time() if now is None else now
    # The poller removes its deadline on shutdown. Check systemd independently.
    valid=deadline.isascii() and deadline.isdecimal() and len(deadline)<12
    active=valid and min(int(deadline),SPRINT_END)>now
    if valid and int(deadline)>SPRINT_END:
        print('REVIEW recorded deadline exceeds 26 December 2026 02:56:57 Stockholm time')
    if not valid:print('Development deadline absent or invalid. Confirm shutdown independently.')
    for role in sorted(roles):
        timer='dawn-dev@'+role+'.timer'
        print(timer,'expected', 'running | observed' if active else 'stopped | observed',timer_state(timer,active))
    for role,found in [('server',roles & {'site','api'}),('worker','worker' in roles)]:
        if found:
            timer='dawn-patch@'+role+'.timer'
            print(timer,'expected running | observed',timer_state(timer,True))
    if 'worker' in roles:
        paths=command('systemctl','show','dawn-worker-update.service','-p','DropInPaths,LoadState')
        if 'LoadState=loaded' not in paths.splitlines() or 'DropInPaths=' not in paths:
            print('Worker development override UNKNOWN')
        else:
            loaded='/96-dawn-dev.conf' in paths
            print('Worker development override', 'loaded' if loaded else 'absent',
                  'REVIEW' if loaded!=active else 'as expected')


def runtime_check(kind,images,now=None):
    """Report a tested candidate separately from evidence of activation."""
    if kind not in ('website','publisher','cache','api','mail'):return 'UNKNOWN'
    role='worker' if kind=='mail' else 'server'
    raw=command('journalctl','--no-pager','-o','json','-n','1','--grep','^'+kind+' .* -> .* sha256:',
                '_SYSTEMD_UNIT=dawn-patch@'+role+'.service')
    try:
        entry=json.loads(raw)
        stamp=int(entry['__REALTIME_TIMESTAMP'])/1000000
        # Accept only known version formats. Never print an unparsed message.
        os_version=r"(?:debian [0-9]{1,3}|alpine [0-9]+[.][0-9]+[.][0-9]+)"
        prefix={'api':'Python ','mail':'Python ','cache':'nginx version: nginx/'}.get(kind,'')
        version=prefix+r'[0-9]+[.][0-9]+[.][0-9]+'
        pair=r"\['("+os_version+r")', '("+version+r")'\]"
        hit=re.fullmatch(kind+' '+pair+' -> '+pair+' (sha256:[a-f0-9]{64}) (changed|unchanged)',entry['MESSAGE'])
        if not hit:return 'UNKNOWN'
        old_os,old,new_os,new,image,change=hit.groups()
    except (ValueError,TypeError,KeyError,OverflowError,RecursionError):return 'UNKNOWN'
    match='matches running image' if images=={image} else 'running match unconfirmed'
    return f'{old_os} {old} -> {new_os} {new} {change} {image[7:19]} {match} · '+freshness(stamp,30,now)

def backup_evidence(role,now=None):
    """Report each timestamp separately. A log alone cannot prove a particular snapshot works."""
    reasons=[]
    for action,stamp,limit in [('save',snapshot(role),8),('verify',restore_evidence(role),192)]:
        age=freshness(stamp,limit,now)
        name='dawn-'+role+'-'+action
        state=command('systemctl','show',name+'.service','-p','LoadState,ActiveState,Result,ExecMainStatus')
        data=dict(line.split('=',1) for line in state.splitlines() if '=' in line)
        timer=timer_state(name+'.timer',True)
        if data.get('LoadState')!='loaded':result='UNKNOWN'
        elif data.get('ActiveState')=='failed' or data.get('Result') not in ('success',None,''):
            result='FAILED'
        elif data.get('ActiveState')=='activating':result='in progress'
        elif data.get('ActiveState')=='inactive' and data.get('Result')=='success' and data.get('ExecMainStatus')=='0':
            result='no reported failure'
        else:result='UNKNOWN'
        print(role,action,'snapshot' if action=='save' else 'restore verification log',age,'| service',result,'| timer',timer)
        if not age.startswith('recent ') or result!='no reported failure' or timer!='active and enabled':
            reasons.append(action)
    return ('REVIEW '+', '.join(reasons)) if reasons else 'Recent local evidence only. Confirm off-host recovery separately.'

def capacity(path):
    try:
        total,_,free=shutil.disk_usage(path)
        fs=os.statvfs(path)
        if total<=0:raise ValueError()
    except (OSError,ValueError):
        print('Capacity UNKNOWN',path)
        return
    print(path,'%.1f GiB free (%.0f%%)'%(free/2**30,100*free/total))
    if free<max(4*2**30,total//10):print('LOW free space',path)
    if fs.f_files>0 and fs.f_favail>=0:
        pct=100*fs.f_favail/fs.f_files
        print(path,'%.1f%% inodes available'%pct)
        if pct<5:print('LOW free inodes',path)
    else:print('Inode capacity UNKNOWN',path)

def readiness(server,worker):
    print('Docker Engine',command('docker','version','--format','{{.Server.Version}}') or 'UNKNOWN',
          'Compose',command('docker','compose','version','--short') or 'UNKNOWN')
    retention()
    if server or worker:print("Application patcher",patch_version())
    if server:print("Temporary server source poller",dev_version())
    for role,found in [('server',server),('worker',worker)]:
        if not found:continue
        print(role,'daily image check',patch_execution(role))
        for suffix in ('timer','service'):unit_status('dawn-patch@'+role+'.'+suffix)
    for group in PATCH_SCOPES:
        if (worker if group=='worker' else server):print(group,'patch rollback inventory',rollback_images(group))
    if server:
        capacity('/var/cache/dawn-backup')
        for role in ('web','api'):
            print(role,'backup review',backup_evidence(role))
            for action in ('save','verify'):unit_status('dawn-'+role+'-'+action+'.service')
        for name in ('issuer','ca'):certificate(name,Path('/var/lib/dawn-api/public',name+'.pem'))
        for domain in ('new','api','broker'):
            certificate(domain,Path('/etc/letsencrypt/live',domain+'.dawnbringer.net','fullchain.pem'))
    if worker:
        for unit in ('dawn-worker-update.service','dawn-worker-enroll.service','dawn-worker-maintenance@weekly.service'):
            unit_status(unit)
        certificate('Worker',Path('/etc/dawn-worker/worker.crt'))
    if not (server or worker):print('Dawn installation not detected. Verify local Docker access.')

def mx_status(base=Path('/opt/dawn-dev'),now=None):
    now=time.time() if now is None else now
    request=read(base/'mx.request')
    done=read(base/'mx.completed')
    until=read(base/'until')
    valid=lambda value:bool(re.fullmatch('[0-9]{9,11}',value))
    if request:
        if not valid(request) or request!=until or int(request)<=now:return 'HELD expired or different window'
        retry=read(base/'mx.retry')
        if not retry:return 'queued'
        if not valid(retry):return 'HELD invalid retry marker'
        if int(retry)>=int(request):return 'HELD retry outside development window'
        if int(retry)<=now:return 'retry due on successful API poll'
        stamp=dt.datetime.fromtimestamp(int(retry),dt.timezone.utc)
        return 'HELD retry after '+stamp.isoformat(timespec='seconds')
    if valid(done):return 'completion recorded' if done==until else 'previous completion recorded'
    return 'no readable request or completion marker'

MAP_FIELDS=('Web addresses','Nameservers','TLSA','Registrar','Expiry','DNSSEC')
MAP_REPORT='/v1/basic/amp/reports/dawnbringer.net'

def map_activation(base=Path('/opt/dawn-dev'),now=None):
    """The receipt is historical evidence, not proof of the current deployment."""
    now=time.time() if now is None else now
    marker=base/'service-map-active'
    try:
        if marker.is_symlink() or marker.stat().st_size>4096:return 'UNKNOWN activation receipt'
        value=json.loads(marker.read_text())
        if (set(value)!={'api','source','image','checked'} or
            not re.fullmatch('[a-f0-9]{64}',value['api']) or
            not re.fullmatch('[a-f0-9]{20}',value['source']) or
            not re.fullmatch('sha256:[a-f0-9]{64}',value['image']) or
            type(value['checked']) is not int or not 0<value['checked']<=now):
            return 'UNKNOWN activation receipt'
        when=dt.datetime.fromtimestamp(value['checked'],dt.timezone.utc).isoformat(timespec='seconds')
    except FileNotFoundError:return 'No activation receipt recorded'
    except (OSError,ValueError,TypeError,KeyError,OverflowError,RecursionError):return 'UNKNOWN activation receipt'
    current=read(base/'api-active')
    release=('recorded API revision matches' if current==value['api'] else 'earlier or unconfirmed API revision')
    return 'Recorded '+when+' | '+release+' | image '+value['image'][7:19]

def map_coverage(raw,now=None):
    """Bound the report, distinguish missing/unknown, and print no DNS values."""
    now=time.time() if now is None else now
    if not raw or len(raw)>131072:return 'UNKNOWN report unavailable'
    try:
        items=json.loads(raw)['items']
        if not isinstance(items,list) or len(items)!=1 or not isinstance(items[0],dict):raise ValueError()
        item=items[0]
        if item.get('empty') is True:return 'No published report'
        if item.get('domain')!='dawnbringer.net' or not isinstance(item['fields'],list):raise ValueError()
        stamp=dt.datetime.fromisoformat(item['latest'].replace('Z','+00:00'))
        if stamp.tzinfo is None or stamp.timestamp()>now:raise ValueError()
        seen={}
        for field in item['fields']:
            name=field['label']
            if name not in MAP_FIELDS:continue
            if name in seen or not isinstance(field['latest'],str) or not field['latest'].strip():raise ValueError()
            seen[name]=field['latest'].strip().lower()=='unknown'
        missing=[name for name in MAP_FIELDS if name not in seen]
        unknown=[name for name in MAP_FIELDS if seen.get(name)]
        age=(now-stamp.timestamp())/3600
        result=f'{len(seen)}/{len(MAP_FIELDS)} published | age {age:.1f} h | '+stamp.astimezone(dt.timezone.utc).isoformat(timespec='seconds')
        if age>=30*24:result+=' | REVIEW exceeds 30-day report retention'
        if missing:result+=' | missing: '+', '.join(missing)
        if unknown:result+=' | inconclusive: '+', '.join(unknown)
        return result
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError,RecursionError):return 'UNKNOWN report format'

def map_evidence():
    # Read the saved, fixed-scope report; no broker jobs, owner writes or new probes.
    # Use the normal cached public URL so we measure the same view as visitors.
    args=('curl','-qfsS','--max-time','5','--max-filesize','131072')
    local=command(*args,'--unix-socket','/var/lib/dawn-api/sockets/public/http.sock','http://localhost'+MAP_REPORT)
    public=command(*args,'https://api.dawnbringer.net'+MAP_REPORT)
    print('Service Map activation',map_activation())
    print('Service Map local',map_coverage(local))
    print('Service Map public (cached)',map_coverage(public))

# Files copied by the website stage. Exclude private publisher files and data.
WEB_FILES=('public/index.php','app/content.php','app/article.php','app/media.php',
           'views/header.php','views/footer.php','views/home.php','views/about.php',
           'views/published.php','views/observation-map.php','views/saved-record.php',
           'views/published-report.php','views/blog.php','views/article.php',
           'views/styles/blog.php','views/styles/tools.php','views/styles/shared.php',
           'views/styles/inside.php','views/styles/about.php','views/styles/article.php',
           'views/styles/home.php','views/image-meta.php','views/report-scope.php')

def worker_source(now=None,root=Path('/opt/dawn-worker')):
    """Check the worker's existing local bare repository and validated-exchange heartbeat."""
    import hashlib
    query=('docker','ps','--no-trunc','-q','--filter','label=com.docker.compose.project=dawn-mail-worker',
           '--filter','label=com.docker.compose.service=mail')
    cid=command(*query)
    if not re.fullmatch('[a-f0-9]{64}',cid):return 'UNKNOWN expected one running mail worker'
    stamp=command('docker','exec',cid,'stat','-c','%Y','/tmp/heartbeat')
    heartbeat='UNKNOWN broker heartbeat'
    if re.fullmatch('[0-9]{1,11}',stamp):
        age=(time.time() if now is None else now)-int(stamp)
        if age>=0:heartbeat=('recent' if age<60 else 'STALE')+f' broker heartbeat {int(age)} s ago'
    marker=root/'revision'
    rev=read(marker)
    evidence='UNKNOWN recorded worker source'
    if re.fullmatch('[a-f0-9]{40}(?:[a-f0-9]{24})?',rev):
        gitdir=root/('upstream-sha1.git' if len(rev)==40 else 'upstream-sha256.git')
        paths=['observe.py','worker/client.py']
        names=['/app/observe.py','/app/client.py']
        lines=command('docker','exec',cid,'sha256sum',*names).splitlines()
        if len(lines)==2:
            changed=[]
            for path,name,line in zip(paths,names,lines):
                if not re.fullmatch('[a-f0-9]{64}  '+re.escape(name),line):break
                try:
                    blob=sp.check_output(['git','--no-replace-objects','--git-dir='+str(gitdir),
                                          'cat-file','blob',rev+':'+path],stderr=sp.DEVNULL,timeout=5)
                except (OSError,sp.SubprocessError):break
                if hashlib.sha256(blob).hexdigest()!=line[:64]:changed.append(path)
            else:
                evidence=('MISMATCH '+', '.join(changed)+' at ' if changed else 'both files match ')+rev[:12]
    if read(marker)!=rev or command(*query)!=cid:return 'UNKNOWN worker changed during inspection'
    return evidence+' | '+heartbeat+' | container '+cid[:12]


def website_source():
    import hashlib
    base=read('/opt/dawn-web/website-revision')
    if not re.fullmatch('[a-f0-9]{40}',base):return 'UNKNOWN website baseline'
    checkout='/opt/dawn-web/'+base
    marker='/opt/dawn-web/staging-active'
    rev=read(marker)
    if not re.fullmatch('[a-f0-9]{40}',rev):return 'UNKNOWN staging revision'
    query=('docker','ps','--no-trunc','-q','--filter','label=com.docker.compose.project=dawn-web',
           '--filter','label=com.docker.compose.service=website')
    cid=command(*query)
    if not re.fullmatch('[a-f0-9]{64}',cid):return 'UNKNOWN expected one running website'
    names=['/srv/web/'+p for p in WEB_FILES]
    rows=command('docker','exec',cid,'/usr/bin/sha256sum',*names).splitlines()
    if len(rows)!=len(names):return 'UNKNOWN website files'
    changed=[]
    for path,name,row in zip(WEB_FILES,names,rows):
        if not re.fullmatch('[a-f0-9]{64}  '+re.escape(name),row):return 'UNKNOWN website checksum'
        try:
            blob=sp.check_output(['git','-C',checkout,'--no-replace-objects','cat-file','blob',rev+':'+path],
                                 stderr=sp.DEVNULL,timeout=5)
        except (OSError,sp.SubprocessError):return 'UNKNOWN recorded website files'
        if hashlib.sha256(blob).hexdigest()!=row[:64]:changed.append(path)
    if read(marker)!=rev or command(*query)!=cid:return 'UNKNOWN website changed during inspection'
    if changed:return 'MISMATCH '+rev[:12]+' '+', '.join(changed)
    return str(len(names))+' selected files match '+rev[:12]+' in website '+cid[:12]


API_FILES=('basic.py','broker.py','observe.py','pgstore.py')

def container_build(filters,paths):
    import hashlib
    query=['docker','ps','--no-trunc','-q']
    for value in filters:query.extend(['--filter',value])
    cid=command(*query)
    if not re.fullmatch('[a-f0-9]{64}',cid):return None
    inspect=['docker','inspect','--format','{{.Image}} {{.State.Running}} {{.State.StartedAt}}',cid]
    before=command(*inspect)
    if not re.fullmatch('sha256:[a-f0-9]{64} true [0-9T:Z.+-]+',before):return None
    rows=command('docker','exec',cid,'sha256sum',*paths).splitlines()
    if len(rows)!=len(paths) or command(*query)!=cid or command(*inspect)!=before:return None
    hashes=[]
    for path,row in zip(paths,rows):
        if not re.fullmatch('[a-f0-9]{64}  '+re.escape(path),row):return None
        hashes.append(row[:64])
    image,_,started=before.split()
    return dict(image=image,started=started,source_id=hashlib.sha256(bytes.fromhex(''.join(hashes))).hexdigest()[:20],
                files=dict(zip(paths,hashes)))

# The December recovery is a specific receipt recognizer, not retry authority.
# Keep this implementation identical in site.py and monitor.py: the installed
# development agent is standalone and cannot import the diagnostic module.
DRONE_RECOVERY_ORIGINAL_INC_SHA='77dfff636032e87ecf2d42eb0b8e26f3c5f54bb9814ad151f05dbb59a9e16d2a'
CORE_SOURCE_SUCCESSOR='3faa880421cb2d4cd550b40fe57b1d5e9278741ad580f4b4e04d1a2dee3ffef1'
CORE_BROKER_SHA='a11bed220fcbf3dbc0aaa217a9c5afb8cd6c46bf0324df919e67423d0c30fa08'
TRANSITION='api-source-transition-v1'
PROXY_MOUNT_FORMAT='{{range .Mounts}}{{if eq .Destination "/proxy-token"}}{{.Type}}|{{.Source}}|{{.RW}}{{end}}{{end}}'
PROXY_ENV_FORMAT='{{range .Config.Env}}{{if eq (index (split . "=") 0) "DAWN_PROXY_TOKEN_FILE"}}{{println .}}{{end}}{{end}}'
PROXY_CHECK="from pathlib import Path; import os; assert os.environ.get('DAWN_PROXY_TOKEN_FILE')=='/proxy-token'; f=Path('/proxy-token').open('rb'); b=f.read(4097); assert 0<len(b)<=4096 and b.strip() and b.strip().isascii(); print('ok')"
def proxy_mount_verified(read_cmd,cid):
    return (re.fullmatch('[a-f0-9]{64}',cid) is not None and
        read_cmd('docker','inspect','--format',PROXY_MOUNT_FORMAT,cid)=='bind|/var/lib/dawn-api/proxy/broker|false' and
        read_cmd('docker','inspect','--format',PROXY_ENV_FORMAT,cid)=='DAWN_PROXY_TOKEN_FILE=/proxy-token' and
        read_cmd('docker','exec',cid,'python3','-I','-c',PROXY_CHECK)=='ok')

def transition_valid(start,done,old_rev,old_image,receipt_sha,permanent_sha,deadline,earliest,now):
    if type(start) is not dict or type(done) is not dict:return False
    expected=dict(schema='dawn-api-exact-source-transition-v1',predecessor=old_rev,successor=CORE_SOURCE_SUCCESSOR,
                  old_image=old_image,new_image=start.get('new_image'),recovery_done_sha256=receipt_sha,
                  permanent_done_sha256=permanent_sha,deadline=int(deadline),started=start.get('started'))
    return (start==expected and type(start.get('new_image')) is str and re.fullmatch('sha256:[a-f0-9]{64}',start['new_image']) is not None
            and start['new_image']!=old_image and type(start.get('started')) is int
            and type(done.get('verified')) is int and done==dict(start,verified=done['verified'])
            and earliest<=start['started']<=done['verified']<=now and done['verified']<int(deadline))

def core_transition_canon(v):
    return json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()+b'\n'
def core_transition_hash(v):
    return __import__('hashlib').sha256(core_transition_canon(v)).hexdigest()
def core_transition_journal_valid(a,j):
    if type(j) is not dict or set(j)!={'schema','attempt_sha256','old_tag','new_tag','history','old_role_ids'}:return False
    if type(j['old_tag']) is not str or re.fullmatch('dawn-api-local:(?:[a-f0-9]{40}|[a-f0-9]{64}|patch-current|dev-blue|dev-green)',j['old_tag']) is None:return False
    expected_tag='dawn-api-local:dev-green' if j['old_tag']=='dawn-api-local:dev-blue' else 'dawn-api-local:dev-blue'
    h=j['history'];ids=j['old_role_ids']
    hx=lambda v:type(v) is str and re.fullmatch('[a-f0-9]{64}',v) is not None
    return (j['schema']=='dawn-api-core-source-journal-v1' and j['attempt_sha256']==core_transition_hash(a)
        and j['new_tag']==expected_tag and type(h) is dict and set(h)=={'standby','recovery_done_sha256','permanent_done_sha256','workers_config_sha256','authority_sha256'}
        and all(hx(x) for x in h.values()) and h['recovery_done_sha256']==a.get('recovery_done_sha256') and h['permanent_done_sha256']==a.get('permanent_done_sha256')
        and type(ids) is dict and set(ids)=={'public','broker','observer'} and all(hx(x) for x in ids.values()) and len(set(ids.values()))==3)
def core_transition_rollback_valid(a,j,r,rev,img,recovery_sha,permanent_sha,deadline,earliest,now):
    if type(a) is not dict or type(r) is not dict or type(r.get('verified')) is not int:return False
    # The attempt itself has the identical typed predecessor/current anchors;
    # synthesize only a validation-time bound for this shape check, not a receipt.
    if not transition_valid(a,dict(a,verified=a.get('started')),rev,img,recovery_sha,permanent_sha,deadline,earliest,now):return False
    return (core_transition_journal_valid(a,j) and r==dict(schema='dawn-api-core-source-rollback-v1',
        attempt_sha256=core_transition_hash(a),journal_sha256=core_transition_hash(j),verified=r['verified'])
        and a['started']<=r['verified']<=now)

def drone_recovery_status(dev, state, conf, read_cmd, now=None, pilot_backup_root=Path('/var/backups')):
    """Match the exact reviewed recovery and current standby runtime, read-only."""
    import hashlib
    import stat
    old_helper='c19b63bb2fcac6e712f788d6ef256f159261a2af0938e8baf866857cd721ad96'
    new_helper='fa6c07f8d0920cd934b1a3dc902bd30f9c14be832466570a4ced29649e88a6a8'
    rev='faad57c278f20ec43b6c4d97c82221dac96d14a28d14c90cc769ebd6e5f72431'
    review='8355fa44918ec9406370febecb491e46e18dcae23ef523cdfee1cc0dd507f774'
    cutoff='1798250217'
    name='drone-standby-v1'
    def fixed(path,limit=4096,private=False,owners=(0,)):
        fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,'rb') as f:
            before=os.fstat(f.fileno())
            if not (stat.S_ISREG(before.st_mode) and before.st_uid in owners
                    and not before.st_mode&0o022 and (not private or stat.S_IMODE(before.st_mode)==0o600)
                    and 0<before.st_size<=limit):
                raise ValueError('unsafe evidence')
            data=f.read(limit+1)
            after=os.fstat(f.fileno())
            attrs=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns,s.st_uid,s.st_mode)
            if attrs(before)!=attrs(after) or attrs(after)!=attrs(os.stat(path,follow_symlinks=False)) or len(data)!=after.st_size:
                raise ValueError('changed evidence')
            return data
    def snapshot():
        return tuple(fixed(dev/(name+suffix),private=True) for suffix in
                     ('.attempt','.recovery.attempt','.recovery.done'))
    def absent(path):
        return not os.path.lexists(path)
    try:
        # Receipt alone cannot suppress a hold or grant any workload.
        permanent=dev/'drone-permanent-v3.done'
        permanent_attempt=dev/'drone-permanent-v3.attempt'
        successor=os.path.lexists(permanent)
        if os.path.lexists(permanent_attempt) and not successor:return 'permanent_held'
        pilot_attempt=dev/'github-pilot-v1.attempt';pilot_done=dev/'github-pilot-v1.done';pilot=os.path.lexists(pilot_done)
        if os.path.lexists(pilot_attempt) and not pilot:return 'pilot_held'
        if pilot and not successor:return 'pilot_unconfirmed'
        if not (dev/(name+'.recovery.done')).exists():
            return 'recovery_held' if os.path.lexists(dev/(name+'.recovery.attempt')) else 'unconfirmed'
        for directory in (dev,state/'drone-standby'):
            info=os.stat(directory,follow_symlinks=False)
            if not (stat.S_ISDIR(info.st_mode) and info.st_uid==0 and not info.st_mode&0o022):
                return 'recovery_unconfirmed'
        before=snapshot()
        original,start,done=map(json.loads,before)
        oldhash=hashlib.sha256(before[0]).hexdigest()
        archive=dev/(name+'.failed-'+oldhash+'.json')
        if fixed(archive,private=True)!=before[0]:return 'recovery_unconfirmed'
        when=int(time.time() if now is None else now)
        if not (set(original)=={'release','revision','sha256','until','started'} and
                original['release']==name and original['revision']==rev and
                original['sha256']==old_helper and original['until']==cutoff and
                type(original['started']) is int):
            return 'recovery_unconfirmed'
        expected=dict(release=name+'-recovery',revision=rev,review=review,sha256=new_helper,
                      old_attempt_sha256=oldhash,until=cutoff,started=start.get('started'))
        if start!=expected or type(start['started']) is not int:return 'recovery_unconfirmed'
        verified=done.get('verified')
        if not (done==dict(start,verified=verified) and type(verified) is int and
                0<original['started']<=start['started']<=verified<=when and verified<int(cutoff)):
            return 'recovery_unconfirmed'
        if successor:
            next_before=(fixed(permanent_attempt,private=True),fixed(permanent,private=True))
            start2,done2=map(json.loads,next_before)
            expected2=dict(release='drone-permanent-v3',previous=hashlib.sha256(before[2]).hexdigest(),
                           deadline=int(cutoff),started=start2.get('started'))
            if (start2!=expected2 or type(start2.get('started')) is not int
                or done2!=dict(start2,verified=done2.get('verified')) or type(done2.get('verified')) is not int
                or not verified<=start2['started']<=done2['verified']<=when or done2['verified']>=int(cutoff)):
                return 'permanent_unconfirmed'
        if pilot:
            pilot_before=(fixed(pilot_attempt,private=True),fixed(pilot_done,private=True))
            pstart,pdone=map(json.loads,pilot_before)
            backup_path=pstart.get('backup')
            if not (type(backup_path) is str and Path(backup_path).parent==pilot_backup_root and re.fullmatch(r'dawn-github-pilot\.[a-zA-Z0-9]{8}',Path(backup_path).name)
                    and pstart==dict(release='github-pilot-v1',started=pstart.get('started'),deadline=int(cutoff),backup=backup_path,
                      standby_sha256='a1f5e78311cf3f343f8f780ae8f35904701a736805040e3f8e780e1e977e5ca4',client_sha256='4eb254998748b2909d8b783f3c5f7f71dcc508894d58e485e52dd5c4d853ad9a')
                    and type(pstart.get('started')) is int and pdone==dict(pstart,verified=pdone.get('verified'))
                    and type(pdone.get('verified')) is int and done2['verified']<=pstart['started']<=pdone['verified']<=when
                    and pdone['verified']<int(cutoff)):
                return 'pilot_unconfirmed'
            if hashlib.sha256(fixed(Path(backup_path)/'standby.py',65536)).hexdigest()!='501fbdd75f28ae6cd3c0e150639fb5fc8d34969d982f06ef232e16537fc58c71':return 'pilot_unconfirmed'
        # Match the original host and deadline, never extend the window.
        active_revision=fixed(dev/'api-active').decode().strip()
        split=active_revision==CORE_SOURCE_SUCCESSOR
        transition_paths=tuple(dev/(TRANSITION+suffix) for suffix in ('.attempt','.journal','.done','.rolled-back'))
        load_transition=lambda:tuple(fixed(p,16384,private=True) if not absent(p) else None for p in transition_paths)
        split_before=load_transition()
        rolled=active_revision==rev and all(split_before[i] is not None for i in (0,1,3)) and split_before[2] is None
        if split:
            # Preserve exact historical evidence. This review does not authorize
            # any new GitHub scheduler/admin/pilot or migration operation.
            if not successor or pilot or not all(split_before[i] is not None for i in (0,1,2)) or split_before[3] is not None:return 'recovery_unconfirmed'
        elif active_revision!=rev or (any(v is not None for v in split_before) and not rolled):
            return 'recovery_unconfirmed'
        if rolled and (not successor or pilot):return 'recovery_unconfirmed'
        if (fixed(dev/'until').decode().strip()!=cutoff or
                fixed(dev/'release-window').decode().strip()!=cutoff):
            return 'recovery_unconfirmed'
        approval=json.loads(fixed(dev/'migration-approval.json',65536,private=True))
        expected_catalog={
            name:[rev,'migrations/drone-standby-v1.sh',old_helper],
            'history-v1':['876dfefe7dc19aea32c7e56e45e2a8a7551155d9bfc066612e08cb166d93283a',
                          'migrations/history.sh','685851089e658c1ca93bef3525bae164ed6f9a003b95d6138930242d013afb53']}
        if approval!=dict(until=cutoff,catalog=expected_catalog):
            return 'recovery_unconfirmed'
        if not absent(dev.parent/'dawn-patch/api.pending'):return 'recovery_unconfirmed'
        if not absent(dev/(name+'.done')):return 'recovery_unconfirmed'
        if any(not absent(p) for p in (dev/'history-v1.attempt',dev/'policy-v1.attempt',
                                      dev/'api-failed',dev/'mx.request',dev/'worker')):
            return 'recovery_unconfirmed'
        base=state/'drone-standby'
        fp=fixed(base/'active').decode().strip()
        if not re.fullmatch('[a-f0-9]{64}',fp) or fixed(state/'decisions'/fp,owners=(0,32003)).decode().strip()!='approve':
            return 'recovery_unconfirmed'
        original_config=fixed(base/'original.inc',65536)
        if hashlib.sha256(original_config).hexdigest()!=DRONE_RECOVERY_ORIGINAL_INC_SHA:
            return 'recovery_unconfirmed'
        # Reconstruct the one reviewed route transformation from the original include,
        # without storing a device identifier or private configuration in this source.
        src=original_config.decode()
        first=src.index('location = /exchange {')
        last=src.index('\n}',first)+2
        block=src[first:last]
        match='    if ($ssl_client_verify != SUCCESS) { return 403; }'
        dest='http://unix:/var/lib/dawn-api/sockets/broker/http.sock:/exchange'
        if block.count(match)!=1 or block.count(dest)!=1:return 'recovery_unconfirmed'
        extra=block.replace('location = /exchange','location @dawn_drone').replace(dest,'http://unix:/var/lib/dawn-api/sockets/drone-standby/http.sock')
        extra=extra.replace('    proxy_cache off;', '    proxy_cache off;\n    proxy_buffering off;\n    proxy_max_temp_file_size 0;')
        route=match+'\n    error_page 418 = @dawn_drone;\n    if ($ssl_client_s_dn = "CN=dawn-'+fp[:16]+'") { return 418; }'
        reviewed_config=(src[:first]+block.replace(match,route)+src[last:]+'\n'+extra+'\n').encode()
        config=fixed(base/'activated.inc',65536)
        if config!=reviewed_config or config!=fixed(conf/'workers.inc',65536):return 'recovery_unconfirmed'
        image=fixed(base/'image').decode().strip()
        if not re.fullmatch('sha256:[a-f0-9]{64}',image):return 'recovery_unconfirmed'
        core_image=image
        if split or rolled:
            split_start,split_journal=map(json.loads,split_before[:2])
            if not core_transition_journal_valid(split_start,split_journal):return 'recovery_unconfirmed'
            chain_args=(rev,image,hashlib.sha256(before[2]).hexdigest(),hashlib.sha256(next_before[1]).hexdigest(),cutoff,done2['verified'],when)
            if split:
                if not transition_valid(split_start,json.loads(split_before[2]),*chain_args):return 'recovery_unconfirmed'
                core_image=split_start['new_image']
            elif not core_transition_rollback_valid(split_start,split_journal,json.loads(split_before[3]),*chain_args):return 'recovery_unconfirmed'
        core_cmd=('docker','ps','--no-trunc','-q','--filter','label=com.docker.compose.project=dawn-api',
                  '--filter','label=com.docker.compose.service=broker')
        ext_cmd=('docker','ps','--no-trunc','-q','--filter','name=^/dawn-drone-standby$')
        core,extra=read_cmd(*core_cmd),read_cmd(*ext_cmd)
        if not (all(re.fullmatch('[a-f0-9]{64}',v) for v in (core,extra)) and core!=extra):
            return 'recovery_unconfirmed'
        core_inspect=('docker','inspect','--format','{{.Image}} {{.State.Running}} {{.State.Health.Status}} {{.State.StartedAt}}',core)
        ext_inspect=('docker','inspect','--format','{{.Image}} {{.State.Running}} {{.State.StartedAt}}',extra)
        core_before,ext_before=read_cmd(*core_inspect),read_cmd(*ext_inspect)
        if not (re.fullmatch(re.escape(core_image)+' true healthy [0-9T:Z.+-]+',core_before) and
                re.fullmatch(re.escape(image)+' true [0-9T:Z.+-]+',ext_before)):
            return 'recovery_unconfirmed'
        identity_cmd=('docker','inspect','--format','{{range .Config.Env}}{{if eq (index (split . "=") 0) "DRONE_FP"}}{{println .}}{{end}}{{end}}',extra)
        if read_cmd(*identity_cmd)!='DRONE_FP='+fp:return 'recovery_unconfirmed'
        expected_core=dict(zip(('/app/basic.py','/app/broker.py','/app/observe.py','/app/pgstore.py'),
            ('38ee4303065ea43f385773c3b694892ef6a5e2f8a6c85733586d65ab57fa5d87',
             'a612028b018fc057ae91e973f82b62891830524e9f9aa58518fa4745bb0005ff',
             'd3b966ed8d4e323657cd320521d64711c6268b0858b3f40880327f9184bb48dc',
             '38c3f495dfb158fb0da85da0f7ff3d2899f311b141796b2f72ad8297c3d4221e')))
        split_siblings=[]
        if split:
            expected_core['/app/broker.py']=CORE_BROKER_SHA
            if not proxy_mount_verified(read_cmd,core):return 'recovery_unconfirmed'
            for role in ('public','observer'):
                cmd=('docker','ps','--no-trunc','-q','--filter','label=com.docker.compose.project=dawn-api',
                     '--filter','label=com.docker.compose.service='+role)
                cid=read_cmd(*cmd)
                if not re.fullmatch('[a-f0-9]{64}',cid) or cid in (core,extra) or any(row[1]==cid for row in split_siblings):return 'recovery_unconfirmed'
                inspect=('docker','inspect','--format','{{.Image}} {{.State.Running}} {{.State.Health.Status}} {{.State.StartedAt}}',cid)
                status=read_cmd(*inspect)
                if not re.fullmatch(re.escape(core_image)+' true healthy [0-9T:Z.+-]+',status):return 'recovery_unconfirmed'
                if read_cmd('docker','exec',cid,'sha256sum',*expected_core).splitlines()!=[h+'  '+p for p,h in expected_core.items()]:return 'recovery_unconfirmed'
                split_siblings.append((cmd,cid,inspect,status))
        expected_ext={'/dawn-extension/standby.py':'1295d4eed7243f6e630cf4af317d61b4733aaca33e1e6af5d153c9a458c1b4ee',
                      '/dawn-extension/dawn_orders.py':'e2c0fe500601a67d2acf109980195f20184f850b4c14499a9eb7aac5bcba5cfc',
                      '/dawn-extension/release.json':'c7c294e110f343f89dd7573a3a2c6da8ba31bb232474fa366805a2fd6d3f0345'}
        if successor:expected_ext.update({'/dawn-extension/prepare_order.py': 'bfe85a0719228c2e38775de9b9d96bd7433845a84250eaab3fcf9067fed3699c', '/dawn-extension/github-prep.json': 'e65d68d010675ce1285b68f42a900312488d141375df3045d610e700663ffb14', '/dawn-extension/trigger_prepare.py': 'd75f6a3ce33cf7438753c755e26ed75dbe9915d52c085266f7826e55e784cb9f', '/dawn-extension/fleet_control.py': '29b56fc7b57c681c179f29a757ba9983b8089280bc3425006d8440dd8b4ae646', '/dawn-extension/fleet_admin.py': '24224b3cd4aa67a473aeb1c815ae0dd70eb6e50888ea0e6413910bd4d1ff42fd', '/dawn-extension/permanent-prep.json': '19d58f7ba8beae7d874519a68499c867a5afd95705bcbdc84da0f536bc22d84e', '/dawn-extension/fleet-release-v2.json': 'c65956f7fee9f194077177a9b77874a75fcadea3b10d242062b808ae44c118c6', '/dawn-extension/standby.py': '501fbdd75f28ae6cd3c0e150639fb5fc8d34969d982f06ef232e16537fc58c71'})
        if pilot:
            expected_ext.update({'/dawn-extension/standby.py':'a1f5e78311cf3f343f8f780ae8f35904701a736805040e3f8e780e1e977e5ca4',
                                 '/dawn-extension/github_control_client.py':'4eb254998748b2909d8b783f3c5f7f71dcc508894d58e485e52dd5c4d853ad9a'})
            ctl=read_cmd('docker','ps','--no-trunc','-q','--filter','name=^/dawn-github-fleet-control$')
            if not re.fullmatch('[a-f0-9]{64}',ctl) or ctl in (core,extra):return 'pilot_unconfirmed'
            ctl_inspect=('docker','inspect','--format','{{.Image}} {{.State.Running}} {{.State.StartedAt}}',ctl)
            ctl_before=read_cmd(*ctl_inspect)
            if not re.fullmatch(re.escape(image)+' true [0-9T:Z.+-]+',ctl_before):return 'pilot_unconfirmed'
            ctl_hashes={'/issuer/github_controller.py':'364accad4bc10f3e1a0d2baa6d85a27d5c7176089134a5718d1696c51f3edd0f',
                        '/issuer/github_app_issuer.py':'503f0f80937e911d71994c91db72d225ba74110734bf341536ee2258e0463739',
                        '/issuer/github_app_issuer_v2.py':'8b206167144b89fbbc16500a2feaaa6b845007b98b2c438e70b5c90159431083',
                        '/issuer/github_reconcile.py':'99c1bd5c3162126eb22adb3b774a94500cc62323d7a46af5f6bc7181280dc21a',
                        '/issuer/github_onboarding.py':'b698227b3aaa1ad3401d78d873446c5ce037feed773d3c2dea7301d4949f7130',
                        '/issuer/serve_github_control.py':'f178b5ed723aa8d6d6979259e8c590076409659d3a6f17215993298da3aa4ce5'}
            if read_cmd('docker','exec',ctl,'sha256sum',*ctl_hashes).splitlines()!=[h+'  '+p for p,h in ctl_hashes.items()]:return 'pilot_unconfirmed'
        for cid,expected_hashes in ((core,expected_core),(extra,expected_ext)):
            rows=read_cmd('docker','exec',cid,'sha256sum',*expected_hashes).splitlines()
            if rows!=[h+'  '+p for p,h in expected_hashes.items()]:return 'recovery_unconfirmed'
        socket=state/'sockets/drone-standby/http.sock'
        if not socket.is_socket():return 'recovery_unconfirmed'
        # This fixed invalid request exercises only the deny path; no credentials.
        if read_cmd('curl','-qsS','--max-time','5','--unix-socket',str(socket),'-d','{}',
                    '-o','/dev/null','-w','%{http_code}','http://localhost/exchange')!='403':
            return 'recovery_unconfirmed'
        if (snapshot()!=before or fixed(archive,private=True)!=before[0] or
            fixed(dev/'api-active').decode().strip()!=active_revision or fixed(dev/'until').decode().strip()!=cutoff or
            fixed(conf/'workers.inc',65536)!=config or
            json.loads(fixed(dev/'migration-approval.json',65536,private=True))!=approval or
            fixed(dev/'release-window').decode().strip()!=cutoff or
            not absent(dev.parent/'dawn-patch/api.pending') or not absent(dev/(name+'.done')) or
            fixed(base/'active').decode().strip()!=fp or fixed(base/'original.inc',65536)!=original_config or fixed(base/'activated.inc',65536)!=config or
            read_cmd(*identity_cmd)!='DRONE_FP='+fp or
            fixed(state/'decisions'/fp,owners=(0,32003)).decode().strip()!='approve' or
            (read_cmd(*core_cmd),read_cmd(*ext_cmd))!=(core,extra) or
            (read_cmd(*core_inspect),read_cmd(*ext_inspect))!=(core_before,ext_before)):
            return 'recovery_unconfirmed'
        if successor:
            if (fixed(permanent_attempt,private=True),fixed(permanent,private=True))!=next_before:return 'permanent_unconfirmed'
            if pilot and ((fixed(pilot_attempt,private=True),fixed(pilot_done,private=True))!=pilot_before or read_cmd(*ctl_inspect)!=ctl_before):return 'pilot_unconfirmed'
            if split or rolled:
                if load_transition()!=split_before or not proxy_mount_verified(read_cmd,core):return 'recovery_unconfirmed'
            if split:
                for cmd,cid,inspect,status in split_siblings:
                    if read_cmd(*cmd)!=cid or read_cmd(*inspect)!=status:return 'recovery_unconfirmed'
                # This distinct result is observational only; legacy protected
                # grant callers continue to require exact permanent_verified.
                return 'permanent_source_verified'
            return 'permanent_verified'
        return 'recovery_verified'
    except (OSError,ValueError,TypeError,KeyError,AttributeError,sp.SubprocessError):
        return 'recovery_unconfirmed'



def broker_status(dev=Path('/opt/dawn-dev')):
    rev=read(dev/'api-active')
    valid=bool(re.fullmatch('[a-f0-9]{40}(?:[a-f0-9]{24})?',rev))
    core=container_build(['label=com.docker.compose.project=dawn-api','label=com.docker.compose.service=broker'],
                         ['/app/'+p for p in API_FILES])
    extra=container_build(['name=^/dawn-drone-standby$'],
                          ['/dawn-extension/'+p for p in ('standby.py','dawn_orders.py','release.json')])
    receipt='unconfirmed'
    if os.path.lexists(dev/'drone-standby-v1.recovery.done') or os.path.lexists(dev/'drone-standby-v1.recovery.attempt'):
        receipt=drone_recovery_status(dev,Path('/var/lib/dawn-api'),Path('/etc/dawn-api'),command)
    elif (dev/'drone-standby-v1.attempt').exists():receipt='running_or_held'
    elif (dev/'drone-standby-v1.done').is_file():receipt='recorded'
    if read(dev/'api-active')!=rev:
        valid=False
        if receipt in ('recovery_verified','permanent_verified','permanent_source_verified'):receipt='recovery_unconfirmed'
    return dict(observed_utc=dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds'),
                recorded_revision=rev if valid else None,broker=core,standby=extra,standby_receipt=receipt)

def broker_watch(watch):
    try:
        while True:
            data=broker_status()
            print(json.dumps(data,sort_keys=True),flush=True)
            if not watch:return 0 if data['broker'] else 2
            time.sleep(15)
    except KeyboardInterrupt:return 0

def api_runtime(expected):
    """Match the updater's four files in all three managed services."""
    if len(expected)!=len(API_FILES):return 'UNKNOWN reference files'
    roles=('public','broker','observer')
    def containers():
        return tuple(command('docker','ps','--no-trunc','-q','--filter','label=com.docker.compose.project=dawn-api',
                             '--filter','label=com.docker.compose.service='+role) for role in roles)
    before=containers()
    if not all(re.fullmatch('[a-f0-9]{64}',cid) for cid in before) or len(set(before))!=len(roles):
        return 'UNKNOWN expected one running public API, broker and observer'
    paths=['/app/'+name for name in API_FILES]
    changed=[]
    for role,cid in zip(roles,before):
        rows=command('docker','exec',cid,'sha256sum',*paths).splitlines()
        if len(rows)!=len(paths):return 'UNKNOWN '+role+' files'
        for path,row,checksum in zip(paths,rows,expected):
            if not re.fullmatch('[0-9a-f]{64}  '+re.escape(path),row):return 'UNKNOWN '+role+' checksums'
            if row[:64]!=checksum:changed.append(role+' '+path)
    if containers()!=before:return 'UNKNOWN API containers changed during inspection'
    return ('MISMATCH '+', '.join(changed)) if changed else 'public, broker and observer files match'

def api_source():
    import hashlib
    try:
        status=json.loads(command('curl','-qfsS','--max-time','5','--unix-socket',
            '/var/lib/dawn-api/sockets/public/http.sock','http://localhost/v1/basic/amp/status'))
        source=status['source_id']
        if not isinstance(source,str) or not re.fullmatch('[0-9a-f]{20}',source):return 'UNKNOWN'
    except (ValueError,TypeError,KeyError):return 'UNKNOWN'
    rev=read('/opt/dawn-dev/api-active')
    missing=source+' comparison unavailable'
    if not re.fullmatch('[0-9a-f]{40}(?:[0-9a-f]{24})?',rev):return missing
    digest=hashlib.sha256()
    expected=[]
    for path in API_FILES:
        try:
            blob=sp.check_output(['git','-C','/opt/dawn-api/current','--no-replace-objects','cat-file','blob',rev+':'+path],
                                 stderr=sp.DEVNULL,timeout=5)
        except (OSError,sp.SubprocessError):return missing
        checksum=hashlib.sha256(blob)
        digest.update(checksum.digest())
        expected.append(checksum.hexdigest())
    files=api_runtime(expected)
    if read('/opt/dawn-dev/api-active')!=rev:return 'UNKNOWN API revision changed during inspection'
    public=' matches recorded API code' if digest.hexdigest()[:20]==source else ' MISMATCH with recorded API code'
    return source+public+' '+rev[:12]+' | '+files

# Docker prints fixed markers only. Never return environment or mount values.
PUBLISHER_FLAGS=(
    '{{if .HostConfig.PortBindings}}published {{end}}'
    '{{if and (eq (len .NetworkSettings.Networks) 1) (index .NetworkSettings.Networks "dawn-web_data")}}data {{end}}'
    '{{range .Config.Env}}{{if eq . "LISTEN_ADDR=127.0.0.1:8080"}}loopback {{end}}'
    '{{if eq . "WEB_ORIGIN=https://new.dawnbringer.net"}}staging {{end}}{{end}}'
    '{{range .Mounts}}{{if not .RW}}'
    '{{if eq .Destination "/run/secrets/publish_token"}}token {{end}}'
    '{{if eq .Destination "/run/secrets/web_writer"}}writer {{end}}{{end}}{{end}}')
PUBLIC_FLAGS=(
    'public {{range .Mounts}}{{if or (eq .Destination "/run/secrets/publish_token") '
    '(eq .Destination "/run/secrets/web_writer") (eq .Source "/var/lib/dawn-web/publish_token") '
    '(eq .Source "/var/lib/dawn-web/web_writer") (eq .Source "/var/lib/dawn-web")}}unexpected {{end}}{{end}}')

def publisher_check():
    """Inspect known Compose services, then make one anonymous GET inside the publisher."""
    def containers():
        return [command('docker','ps','--no-trunc','-q','--filter','label=com.docker.compose.project=dawn-web',
                        '--filter','label=com.docker.compose.service='+name)
                for name in ('publisher','website','cache')]
    before=containers()
    if not all(re.fullmatch('[a-f0-9]{64}',cid) for cid in before) or len(set(before))!=3:
        return 'UNKNOWN expected one publisher, website and cache'
    publisher,*readers=before
    flags=command('docker','inspect','--format',PUBLISHER_FLAGS,publisher)
    if not flags:return 'UNKNOWN publisher isolation'
    if sorted(flags.split())!=['data','loopback','staging','token','writer']:
        return 'REVIEW publisher bindings, network, environment or mounts'
    internal=command('docker','network','inspect','--format','{{.Internal}}','dawn-web_data')
    if internal!='true':return 'REVIEW publisher network isolation' if internal else 'UNKNOWN data network'
    for cid in readers:
        result=command('docker','inspect','--format',PUBLIC_FLAGS,cid)
        if not result:return 'UNKNOWN public mounts'
        if result!='public':return 'REVIEW possible publishing mount on public service'
    status=command('docker','exec',publisher,'curl','-qsS','--noproxy','*','--max-time','5',
                   '-o','/dev/null','-w','%{http_code}','http://127.0.0.1:8080/v1/settings')
    if before!=containers():return 'UNKNOWN containers changed during inspection'
    if not re.fullmatch('[1-5][0-9]{2}',status):return 'UNKNOWN anonymous publisher response'
    if status!='401':return 'REVIEW anonymous publisher returned HTTP '+status
    return 'staging loopback configuration, internal network and selected mounts match | anonymous HTTP 401'

MARKERS={'site':'/opt/dawn-web/staging-active','api':'/opt/dawn-dev/api-active',
         'worker':'/opt/dawn-worker/revision'}

REVISION_FORMAT={'site':r'[a-f0-9]{40}','api':r'[a-f0-9]{64}','worker':r'[a-f0-9]{40}(?:[a-f0-9]{24})?'}

# A receipt proves a past event. Check the live runtime and schema independently.
HISTORY_PIN='876dfefe7dc19aea32c7e56e45e2a8a7551155d9bfc066612e08cb166d93283a'
HISTORY_HELPER='685851089e658c1ca93bef3525bae164ed6f9a003b95d6138930242d013afb53'
HISTORY_SOURCE='8e6aeef16643da2b738e'
HISTORY_SQL="""BEGIN READ ONLY;
SET LOCAL statement_timeout='3s';
SET LOCAL lock_timeout='1s';
SET LOCAL search_path=pg_catalog;
SELECT current_setting('server_version_num')::int/10000,
 to_regclass('api.observation_runs') IS NOT NULL,
 to_regprocedure('api.publish_tracked(text,jsonb,jsonb)') IS NOT NULL,
 (SELECT count(*) FROM pg_trigger WHERE NOT tgisinternal AND tgenabled='O'
 AND ((tgrelid=to_regclass('api.jobs') AND tgname='history_job')
      OR (tgrelid=to_regclass('api.reports') AND tgname='history_report'
          AND tgfoid=to_regprocedure('api.track_report()'))))=2,
 NOT EXISTS (SELECT FROM pg_trigger WHERE tgrelid=to_regclass('api.reports')
             AND tgname='confirmation_sets'),
 to_regclass('api.confirmation_days') IS NOT NULL,
 to_regprocedure('api.published_days(text)') IS NOT NULL,
 EXISTS(SELECT FROM pg_trigger WHERE tgrelid=to_regclass('api.observation_runs')
        AND tgname='confirmation_day' AND tgenabled='O'),
 EXISTS (SELECT FROM pg_proc WHERE oid=to_regprocedure('api.track_report()')
         AND encode(sha256(convert_to(prosrc,'UTF8')),'hex')='e0afe04dfd6394c3a4583661de9f413737a2ac34c5501ee68b8ae4e4e0b82f87'),
 to_regprocedure('api.queue_observations(text)') IS NOT NULL;
COMMIT;"""

def history_schema():
    def container():
        return command('docker','ps','--no-trunc','-q','--filter','label=com.docker.compose.project=dawn-api-db',
                       '--filter','label=com.docker.compose.service=db-api')
    cid=container()
    if not re.fullmatch('[a-f0-9]{64}',cid):return 'UNKNOWN database container'
    result=command('docker','exec',cid,'sh','-ec',
        'export PGPASSWORD=$(cat /pg-admin); exec psql -XAtqw -v ON_ERROR_STOP=1 -U postgres -d dawnbringer_api -c "$1"',
        'history-check',HISTORY_SQL)
    if container()!=cid:return 'UNKNOWN database changed'
    if not re.fullmatch(r'17(?:\|[tf]){9}',result):return 'UNKNOWN PostgreSQL 17 schema'
    _,runs,publish,triggers,clean,days,projection,stamp,sets,queue=result.split('|')
    if clean!='t':return 'HOLD legacy DNS capture trigger'
    if queue=='t':return 'REVIEW queue already installed'
    if (runs,publish,triggers)!=('t','t','t'):return 'HOLD history missing, incomplete or stopped'
    if days==projection==stamp==sets=='f':return 'HOLD history active, daily migration missing'
    if days==projection==stamp==sets=='t':return 'MATCH history and daily capture structure'
    return 'HOLD inconsistent daily migration'

def history_receipt(base,rev,now):
    path=base/'history-v1.done'
    try:
        if updater_digest(path,0o600) is None:return 'UNKNOWN missing or unsafe receipt'
        data=json.loads(path.read_text())
        if not isinstance(data,dict):return 'UNKNOWN receipt format'
        if data.get('release')!='history-v1' or data.get('sha256')!=HISTORY_HELPER:
            return 'REVIEW different history release or helper'
        approved=data['revision']
        deadline=data['until']
        if not (isinstance(approved,str) and re.fullmatch('[a-f0-9]{64}',approved)
                and isinstance(deadline,str) and re.fullmatch('[0-9]{10}',deadline)
                and deadline==read(base/'until') and int(deadline)<=SPRINT_END
                and type(data['started']) is int and type(data['verified']) is int
                and 0<data['started']<=data['verified']<=now and data['started']<int(deadline)):
            return 'REVIEW receipt timing or revision'
        for first,last in ((HISTORY_PIN,approved),(approved,rev)):
            sp.run(['git','--no-replace-objects','-C','/opt/dawn-api/current','merge-base',
                    '--is-ancestor',first,last],check=True,capture_output=True,timeout=5)
        return 'MATCH verified activation'
    except (OSError,ValueError,TypeError,KeyError,RecursionError,sp.SubprocessError):
        return 'UNKNOWN receipt or ancestry'

def history_report(root=Path('/opt')):
    base=root/'dawn-dev'
    def snapshot():
        return (read(base/'api-active'),updater_digest(base/'dev.py',0o700),
                read(base/'until'),updater_digest(base/'history-v1.done',0o600))
    def holds():
        return any(os.path.lexists(root/name) for name in
                   ('dawn-dev/history-v1.attempt','dawn-dev/api-failed','dawn-patch/api.pending',
                    'dawn-dev/mx.request','dawn-dev/policy-v1.attempt'))
    before=snapshot()
    rev,digest,end,_=before
    held=holds()
    valid=bool(re.fullmatch('[0-9a-f]{64}',rev))
    now=int(time.time())
    source=api_source() if valid else ''
    expected=HISTORY_SOURCE+' matches recorded API code '+rev[:12]+' | public, broker and observer files match'
    facts={
        'Server agent':'MATCH' if digest==DEV_SHA else 'UNKNOWN or different agent',
        'API runtime':'MATCH' if source==expected else 'UNKNOWN or different runtime',
        'History receipt':history_receipt(base,rev,now) if valid else 'UNKNOWN active revision',
        'Database':history_schema(),
        'Deployment holds':'HOLD present' if held or holds() else 'MATCH none detected',
        'Stable snapshot':'MATCH' if before==snapshot() else 'UNKNOWN changed during check',
    }
    for key,value in facts.items():print(key,'|',value)
    print('Temporary window |','active' if re.fullmatch('[0-9]{10}',end) and now<int(end)<=SPRINT_END else 'closed or unknown')
    print('Read-only evidence. Verify fresh backups, worker readiness and scheduler coordination separately.')
    return all(v.startswith('MATCH') for v in facts.values())


# Narrow local support receipt for a stalled website source rollout. No full monitor/network work.
SITE_JOURNAL_REASONS={
    'Infrastructure or database changes require a manual upgrade':'infrastructure_hold',
    'Release held after failure':'release_held',
    'Pending website patch recovery':'patch_recovery',
    'Verify staging baseline':'baseline_unverified',
    'Source layer budget reached; reviewed runtime refresh required':'source_layer_budget',
    'Development window closed during website build':'window_closed',
    'Website changed during build':'concurrent_change',
}
SITE_CACHE='/srv/web/views/observations.json'


def site_marker(path,pattern,owner=0):
    """Fixed root-owned marker; reject symlinks, non-regular and changing files."""
    import stat
    try:
        if path.parent.resolve(strict=True)!=path.parent:return 'UNKNOWN'
        parent=path.parent.stat()
        if parent.st_uid!=owner or parent.st_mode&0o022:return 'UNKNOWN'
        info=path.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_uid!=owner or info.st_nlink!=1
                or info.st_mode&0o022 or not 0<info.st_size<=128):return 'UNKNOWN'
        with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:
            if os.fstat(f.fileno())!=info:return 'UNKNOWN'
            data=f.read(129)
            end=os.fstat(f.fileno())
        if (len(data)!=info.st_size or not os.path.samestat(end,info) or
                (end.st_mtime_ns,end.st_ctime_ns,end.st_size)!=(info.st_mtime_ns,info.st_ctime_ns,info.st_size)
                or not os.path.samestat(path.lstat(),info)):return 'UNKNOWN'
        text=data.decode('ascii').removesuffix('\n')
        return text if re.fullmatch(pattern,text) else 'UNKNOWN'
    except FileNotFoundError:return 'ABSENT'
    except (OSError,ValueError,RuntimeError):return 'UNKNOWN'


def site_unit(suffix):
    unit='dawn-dev@site.'+suffix
    properties={'LoadState':('loaded','not-found','masked','error'),
                'ActiveState':('active','inactive','activating','deactivating','failed','reloading')}
    if suffix=='timer':
        properties['UnitFileState']=('enabled','enabled-runtime','disabled','static','masked','masked-runtime','indirect')
    else:
        properties['Result']=('success','exit-code','signal','timeout','resources','protocol','watchdog','start-limit-hit','core-dump','oom-kill')
    raw=command('systemctl','show',unit,'-p',','.join(properties))
    fields={}
    for line in raw.splitlines():
        key,sep,value=line.partition('=')
        if not sep or key in fields or key not in properties:return 'UNKNOWN'
        fields[key]=value if value in properties[key] else 'UNKNOWN'
    return {key:fields.get(key,'UNKNOWN') for key in properties}


def site_cache_digest():
    query=('docker','ps','--no-trunc','-q','--filter','label=com.docker.compose.project=dawn-web',
           '--filter','label=com.docker.compose.service=website')
    cid=command(*query)
    if not re.fullmatch('[a-f0-9]{64}',cid):return 'UNKNOWN'
    inspect=('docker','inspect','--format','{{.Image}} {{.State.Running}} {{.State.StartedAt}} '
             '{{index .Config.Labels "com.docker.compose.project"}} {{index .Config.Labels "com.docker.compose.service"}}',cid)
    identity=command(*inspect)
    if not re.fullmatch(r'sha256:[a-f0-9]{64} true [0-9TZ:.+\-]{20,40} dawn-web website',identity):return 'UNKNOWN'
    prefix=('docker','exec','--user','33:33',cid)
    stat_args=(*prefix,'/usr/bin/stat','-c','%f %s %i %Y %Z','--',SITE_CACHE)
    before=command(*stat_args)
    fields=before.split()
    if (len(fields)!=5 or not re.fullmatch('[a-f0-9]{1,8}',fields[0]) or int(fields[0],16)&0xf000!=0x8000
            or any(not re.fullmatch('[0-9]{1,20}',v) for v in fields[1:]) or not 0<int(fields[1])<=800000):
        return 'UNKNOWN'
    value=command(*prefix,'/usr/bin/sha256sum','--',SITE_CACHE)
    if not re.fullmatch('[a-f0-9]{64}  '+re.escape(SITE_CACHE),value):return 'UNKNOWN'
    if command(*stat_args)!=before or command(*query)!=cid or command(*inspect)!=identity:return 'UNKNOWN'
    return value[:64]


def site_journal():
    """Only count exact known refusal lines from the last 24h, max 40 matches."""
    # The regexp is static, not supplied by a user, log or deployment.
    pattern='^(?:RuntimeError: )?(?:'+'|'.join(re.escape(msg) for msg in SITE_JOURNAL_REASONS)+')$'
    try:
        result=sp.run(('journalctl','--no-pager','--unit=dawn-dev@site.service','--since=24 hours ago',
                       '--lines=40','--output=cat','--grep='+pattern),capture_output=True,text=True,timeout=10)
        if result.returncode!=0 or len(result.stdout)>8192:return 'UNKNOWN'
        counts=dict.fromkeys(SITE_JOURNAL_REASONS.values(),0)
        lines=result.stdout.splitlines()
        if len(lines)>40:return 'UNKNOWN'
        for line in lines:
            reason=SITE_JOURNAL_REASONS.get(line.removeprefix('RuntimeError: '))
            if reason is None:return 'UNKNOWN'
            counts[reason]+=1
        return counts
    except (OSError,sp.SubprocessError,UnicodeError):return 'UNKNOWN'


def site_status(root=Path('/opt'),owner=0,now=None):
    """Deliberately narrow read-only evidence. Do not run full monitor or poller."""
    when=int(time.time() if now is None else now)
    dev=root/'dawn-dev'
    web=root/'dawn-web'
    def snapshot():
        return dict(updater_sha256=updater_digest(dev/'dev.py',0o700,owner) or 'UNKNOWN',
                    baseline=site_marker(web/'website-revision','[a-f0-9]{40}',owner),
                    staging_active=site_marker(web/'staging-active','[a-f0-9]{40}',owner),
                    staging_failed=site_marker(web/'staging-failed','[a-f0-9]{40}',owner),
                    deadline=site_marker(dev/'until','[0-9]{10}',owner),
                    release_window=site_marker(dev/'release-window','[0-9]{10}',owner))
    facts=snapshot()
    cache=site_cache_digest()
    timer=site_unit('timer')
    service=site_unit('service')
    journal=site_journal()
    stable=facts==snapshot()
    if not stable:
        facts=dict.fromkeys(facts,'UNKNOWN')
        cache='UNKNOWN'
    end=facts['deadline']
    release=facts['release_window']
    if (end.isdecimal() and int(end)>SPRINT_END) or (release.isdecimal() and int(release)>SPRINT_END):
        window='REVIEW exceeds original cutoff'
    elif end.isdecimal() and end==release:
        window='active' if when<int(end) else 'closed'
    else:window='UNKNOWN or different window'
    receipt=dict(checked_utc=dt.datetime.fromtimestamp(when,dt.timezone.utc).isoformat(timespec='seconds'),
                 **facts,updater_match='MATCH' if facts['updater_sha256']==DEV_SHA else
                 ('UNKNOWN' if facts['updater_sha256']=='UNKNOWN' else 'DIFFERENT'),
                 original_cutoff_utc=dt.datetime.fromtimestamp(SPRINT_END,dt.timezone.utc).isoformat(timespec='seconds'),
                 window=window,timer=timer,service=service,cache_sha256=cache,
                 journal_reason_counts_last_24h_max_40=journal,stable_markers=stable)
    print(json.dumps(receipt,sort_keys=True,separators=(',',':')))
    print('Local evidence only; not a successful release or public deployment check.')
    # An exit code merely reports whether the local evidence could be read.
    return (stable and cache!='UNKNOWN' and facts['updater_sha256']!='UNKNOWN'
            and all(facts[k] not in ('UNKNOWN','ABSENT') for k in ('baseline','staging_active','deadline','release_window'))
            and facts['staging_failed']!='UNKNOWN' and journal!='UNKNOWN'
            and all(isinstance(v,dict) and 'UNKNOWN' not in v.values() for v in (timer,service)))


def options(args):
    watch=False
    expected={}
    while args:
        flag,*args=args
        if flag=='--watch' and not watch:
            watch=True
            continue
        role=flag.removeprefix('--expect-')
        if (role not in MARKERS or flag!='--expect-'+role or role in expected or not args or
                not re.fullmatch(REVISION_FORMAT[role],args[0])):
            raise SystemExit('Use --site-status or --updaters server|worker or [--watch] [--expect-site FULL_SHA] [--expect-api FULL_SHA] [--expect-worker FULL_SHA]')
        expected[role]=args.pop(0)
    return watch,expected

def compare_markers(expected):
    """Compare local markers only. Keep partial and unreadable values out of the report."""
    matched=True
    for role,desired in expected.items():
        current=read(MARKERS[role])
        valid=bool(re.fullmatch(REVISION_FORMAT[role],current))
        state='MATCH' if current==desired else ('MISMATCH' if valid else 'UNKNOWN')
        print(role,'recorded revision',state,'expected',desired,'observed',current if valid else 'unconfirmed')
        if state!='MATCH':matched=False
    return matched

def report(full=True):
    print(dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds'))
    end=read('/opt/dawn-dev/until')
    if end.isdecimal() and len(end)<12:
        left=min(int(end),SPRINT_END)-time.time()
        print('Development window', 'expired' if left<=0 else '%.1f hours remaining'%(left/3600))
    else: print('No readable development deadline')
    detected=set()
    for role,project,marker,failed in [
        ('site','dawn-web',MARKERS['site'],'/opt/dawn-web/staging-failed'),
        ('api','dawn-api',MARKERS['api'],'/opt/dawn-dev/api-failed'),
        ('worker','dawn-mail-worker',MARKERS['worker'],None)]:
        containers=command('docker','ps','-aq','--filter','label=com.docker.compose.project='+project).splitlines()
        if not containers and not Path('/opt/dawn-dev',role).exists(): continue
        detected.add(role)
        unit='dawn-dev@'+role
        print('\n'+role,'last recorded revision',revision(marker))
        if failed and Path(failed).exists(): print('HELD',revision(failed))
        print(unit+'.timer',command('systemctl','show',unit+'.timer','-p','ActiveState,Result,NextElapseUSecRealtime') or 'status unavailable')
        print(unit+'.service',poll_execution(role,end))
        if not containers: print('No containers visible')
        group={'site':'web','api':'api','worker':'worker'}[role]
        running={service:set() for service in PATCH_SCOPES[group][1]}
        for cid in containers:
            detail=command('docker','inspect','--format','{{.Name}} {{.Image}} {{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{else}}no-healthcheck{{end}} {{.State.StartedAt}} restarts={{.RestartCount}}',cid)
            if full:
                status=command('docker','inspect','--format','{{index .Config.Labels "com.docker.compose.service"}} {{.Image}} {{.State.Running}}',cid).split()
                if len(status)==3 and status[0] in running and status[2]=='true':
                    running[status[0]].add(status[1])
            print(re.sub('sha256:([a-f0-9]{12})[a-f0-9]{52}',r'\1',detail) or 'Container unavailable')
        if full:
            if role=='api':
                # Public, broker and observer share the same tested API image.
                images=set().union(*running.values()) if all(running.values()) else set()
                print('api last tested candidate',runtime_check('api',images))
                print('api source layers',source_depth(images))
            else:
                for kind,images in running.items():
                    print(kind,'last tested candidate',runtime_check(kind,images))
                    if kind=='website':print('website source layers',source_depth(images))
    if full and 'worker' in detected:print('Worker source',worker_source())
    if full and 'site' in detected:
        print('Website source',website_source())
        print('Private publisher',publisher_check())
    if 'api' in detected:
        print('MX migration',mx_status())
        print('SPF and DMARC migration',policy_status())
        print('Observation history', 'running or held' if Path('/opt/dawn-dev/history-v1.attempt').exists()
              else 'activation verified' if Path('/opt/dawn-dev/history-v1.done').exists() else 'no receipt')
        if full:
            print('Broker build',json.dumps(broker_status(),sort_keys=True))
            print('Public API source',api_source())
            map_evidence()
            if not shutil.which('restic'):print('Restic unavailable to monitor. Recurring local backups unverified.')
    if full:
        handover(detected,end)
        readiness(bool(detected & {"api","site"}),"worker" in detected)
    root=command('docker','info','--format','{{.DockerRootDir}}')
    print()
    if not root:print('Docker data capacity UNKNOWN')
    for path in dict.fromkeys(['/opt','/var/lib','/var/backups',root]):
        if path:capacity(path)
    print('Recorded revisions and running image IDs are separate evidence. A service start alone does not prove a successful release.')

if __name__=='__main__':
    os.environ.clear()
    os.environ.update(PATH='/usr/sbin:/usr/bin:/sbin:/bin',HOME='/root' if os.geteuid()==0 else '/nonexistent',
                      LANG='C.UTF-8',DOCKER_HOST='unix:///var/run/docker.sock')
    if sys.argv[1:] in (['--broker-status'],['--broker-status','--watch']):
        sys.exit(broker_watch(len(sys.argv)==3))
    if sys.argv[1:]==['--history-status']:
        sys.exit(0 if history_report() else 2)
    if sys.argv[1:]==['--site-status']:
        sys.exit(0 if site_status() else 2)
    if len(sys.argv)==3 and sys.argv[1]=='--updaters' and sys.argv[2] in ('server','worker'):
        sys.exit(0 if updater_report(sys.argv[2]) else 2)
    watch,expected=options(sys.argv[1:])
    try:
        next_check=0
        while True:
            full=time.monotonic()>=next_check
            report(full)
            if full:next_check=time.monotonic()+900
            matched=compare_markers(expected)
            if not watch:
                if not matched:raise SystemExit(2)
                break
            time.sleep(15)
    except KeyboardInterrupt:pass
