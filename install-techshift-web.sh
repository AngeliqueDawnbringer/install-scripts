#!/bin/bash
# TechShift first installation. Only the private GHCR release is needed.
set +x
set -euo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
die() { echo "$*" >&2; exit 1; }
if (( EUID != 0 )); then exec sudo -- /bin/bash "$0" "$@"; fi
if [[ ${1-} == --upgrade ]]; then
    shift
    if [[ ${1-} == --preserve-hold ]]; then
        [[ $# -le 2 ]] || die 'Invalid held-source upgrade flags.'
        if [[ $# = 2 ]]; then case "$2" in --verbose|--debug) ;; *) die 'Invalid upgrade diagnostic flag.' ;; esac; fi
    else
        [[ $# -le 1 ]] || die 'Invalid upgrade diagnostic flags.'
    fi
    if [[ $# = 1 ]]; then case "$1" in --verbose|--debug|--preserve-hold) ;; *) die 'Invalid upgrade diagnostic flag.' ;; esac; fi
    exec /usr/bin/python3 -I - "$@" <<'PYUPGRADE'

"""Owner-invoked exact signed TechShift controller-only migration.
No container create/start/stop/tag; no NGINX/systemd mutation or new credentials.
"""
import base64,errno,fcntl,gzip,hashlib,io,json,os,pathlib,re,stat,subprocess,tempfile,time,types,sys
P=pathlib.Path
BASE=P('/opt/techshift-web-production'); D=P('/var/lib/techshift-web-production'); ETC=P('/etc/techshift-web-production')
UNIT=P('/etc/systemd/system')
REPO='AngeliqueDawnbringer/techshiftab'; CHANNEL='ghcr.io/angeliquedawnbringer/techshift-web-release:production'
CARRIER=CHANNEL.rsplit(':',1)[0]
OLD='bec0e8eb987f183a29cd8cfa3b489bfc25b1b74a6556c7abcaf279d66726467c'
NAMING='a2a36a34d1a811c9d7e62def536ee244b4b048d64d791b9ba35ac934c8b6844d'
NEW='b6b110d04807b7945848fcf0656747adbd0d6f4eb9e22ed296793812930ae6e4'
PINS={
'deploy/data.yaml':'84d4e0a6a731acfbd38217a9723a98b81e1dd4248f0e1d1edeac8b43d1e60407',
'deploy/install-updater.sh':'c7d6ef75f94f55930bb68a436e5b425e792d9a045a6ca88d11be05dc2b09a2f3',
'deploy/settings.json':'9da74e1d0c93c85184858dcaff1b3a68ac534d17e409c6472bcb7a93bf33ccaa',
'deploy/slot.yaml':'c74f8c82429e61afdf74854be56e61291ab095adc704e180b77bcb75d0e947a1',
'deploy/techshift-web-production.service':'3be66f18cfcc45d4bf8ad964580e026377e117bec555de716e40514f956d1417',
'deploy/techshift-web-production.timer':'b4029348b9bfa84624c03d0fc316980fce4e65a4f7f68959c077243da27d3f0a',
'stack/feed.sql':'ff8c5945d3bf1df4e1ba2a90496976629a12d99d0f62cf6c2eb0bed2d75d7531',
'stack/init.sh':'780378494aa4e493e0d8c289f70847555f7900ffa252453e22da5ad16ea994b0',
'stack/media.sql':'ecf715d9e3676718b55cb0c2192f265e5036d660d64331e512fa3854a856de0d',
'stack/schema.sql':'22e432c5d929c442f9f033c7567149fbd076af81213af950f20443ef76d928c9'}
# Independently verified protected signed sources 141.1 and 142.1.
# 142.1 is the target exact source; no runtime image pull.
PRIOR_SITE='686170b0faf7ac7eb70da82b67673eeb42b2f03a4282b6c4aae89f52632679f5'
TARGET_SITE='fa61fb09e7910bb2e8a60dfe475071ca23675a1793a04de96abdf5db035464f1'
TARGET_PINS=dict(PINS,**{'deploy/data.yaml':'81043595bc63f96a0042d0a43a98601f6b419d1d2ded5e87c34d2e55b3891a60','deploy/slot.yaml':'ce375feb7d0654d3e1910fac5e21e79a16830f77f267f78d70e4b66ef3222cb5'})
PROFILE_NAMES=('data.yaml','slot.yaml','site.py')
PROFILE_INTENT='controller-source-upgrade-intent.json'
ENV={'PATH':'/usr/bin:/bin:/usr/sbin:/sbin','HOME':'/root','LANG':'C.UTF-8','DOCKER_CONFIG':str(ETC),'DOCKER_HOST':'unix:///var/run/docker.sock'}
DIAGNOSTIC_LEVEL='normal'
CURRENT_STAGE='ENTRY'
STAGE_WHY={'ENTRY':'Validate the explicit source-only upgrade invocation.','LOCKS':'Verify existing local source custody and exclusive application lock.','PAUSED':'Verify the owner-controlled timer and service are paused.','RECOVERY':'Restore only an exact interrupted source-profile transaction.','INCUMBENT':'Authenticate current installed files, local state and credential custody.','SIGNED_TARGET':'Pull only the signed release carrier and authenticate its exact source profile.','COMPATIBILITY':'Verify exact active and retained signed roles and current direct/front health with both controller sources.','FINAL_PRECHECK':'Repeat current source, exact carrier, local state and runtime authority proofs.','SOURCE_PROFILE':'Install only the authenticated source and templates with a durable rollback intent.','FINAL_READBACK':'Reverify exact installed profile, runtime and source before committing.','COMPLETE':'Verify source migration completed without role, database or timer action.'}
def stage(name):
    global CURRENT_STAGE
    need(name in STAGE_WHY);CURRENT_STAGE=name
    try:
        print('TECHSHIFT_SOURCE_STAGE '+name+': '+STAGE_WHY[name],file=sys.stderr,flush=True)
        if DIAGNOSTIC_LEVEL!='normal':print('TECHSHIFT_SOURCE_DETAIL mode='+DIAGNOSTIC_LEVEL+' stage='+name,file=sys.stderr,flush=True)
    except OSError:pass # diagnostics must not change operation result
def diagnostic_flags(argv):
    need(argv in ([],['--verbose'],['--debug']))
    return argv[0][2:] if argv else 'normal'
def upgrade_options(argv):
    preserve=bool(argv and argv[0]=='--preserve-hold')
    return diagnostic_flags(argv[1:] if preserve else argv),preserve
class LockBusyTimeout(Exception):pass
class IncumbentHold(ValueError):
    def __init__(self,reason):
        self.reason=reason
        super().__init__('installed source or state proof unavailable')
def incumbent_need(ok,reason):
    if not ok:raise IncumbentHold(reason)
def incumbent_custody(name,action):
    # The name is selected only from the fixed installed member set below.
    try:return action()
    except FileNotFoundError:raise IncumbentHold(name+':MISSING') from None
    except PermissionError:raise IncumbentHold(name+':ACCESS') from None
    except ValueError:raise IncumbentHold(name+':CUSTODY_OR_MODE') from None
    except OSError:raise IncumbentHold(name+':IO') from None
def lock_wait(held,fence):
    started=time.monotonic()
    deadline=started+300
    last=started
    busy=False
    def clock():
        nonlocal last
        now=time.monotonic()
        need(now>=last)
        last=now
        return now
    def budget():
        if clock()>=deadline:
            if busy:raise LockBusyTimeout()
            raise ValueError('lock acquisition deadline without proved contention')
    while True:
        fence()
        budget()
        try:
            fcntl.flock(held,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno not in (errno.EAGAIN,errno.EWOULDBLOCK):raise
            fence()
            busy=True
            remaining=deadline-clock()
            if remaining<=0:raise LockBusyTimeout() from None
            wait=min(10,remaining)
            try:print('TECHSHIFT_SOURCE_WAIT LOCK_BUSY; retry_seconds='+str(int(wait))+'; no role or timer action',file=sys.stderr,flush=True)
            except OSError:pass
            time.sleep(wait)
            fence()
            budget()
        else:
            fence()
            budget()
            return
def failure_summary(exc):
    if type(exc) is LockBusyTimeout:
        return 'DEFER_TECHSHIFT_SOURCE; stage=LOCKS reason=LOCK_BUSY_TIMEOUT; no role or timer action'
    if type(exc) is IncumbentHold:
        return 'HOLD_TECHSHIFT_SOURCE; stage='+CURRENT_STAGE+' reason='+exc.reason+'; no role or timer action'
    kind=type(exc).__name__ if type(exc) in (ValueError,RuntimeError,FileNotFoundError,PermissionError,BlockingIOError,OSError,subprocess.TimeoutExpired) else 'Exception'
    return 'HOLD_TECHSHIFT_SOURCE; stage='+CURRENT_STAGE+(' class='+kind if DIAGNOSTIC_LEVEL=='debug' else '')+'; no role or timer action'
def need(ok):
    if not ok:raise ValueError('exact existing TechShift updater migration proof unavailable')
def sha(b):return hashlib.sha256(b).hexdigest()
def digest(s):return type(s) is str and bool(re.fullmatch(r'(?!0+$)[a-f0-9]{64}',s))
def image(s):return type(s) is str and s.startswith('sha256:') and digest(s[7:])
def unique(pairs):
    out={}
    for k,v in pairs:
        need(k not in out);out[k]=v
    return out
def parse(raw):
    return json.loads(raw,object_pairs_hook=unique,parse_constant=lambda _:(_ for _ in ()).throw(ValueError('nonfinite number')))
def oid(st):return (st.st_dev,st.st_ino,st.st_uid,st.st_gid,st.st_mode,st.st_nlink)
def credential_identity(st):return oid(st)+(st.st_size,st.st_mtime_ns,st.st_ctime_ns)
def ancestor(path):
    need(path.is_absolute() and path.resolve(strict=True)==path)
    for p in (path,*path.parents):
        st=p.lstat();need(stat.S_ISDIR(st.st_mode) and st.st_uid==0 and not st.st_mode&0o022)
def read(path,cap,mode=None):
    ancestor(path.parent);st=path.lstat()
    need(stat.S_ISREG(st.st_mode) and st.st_uid==0 and st.st_nlink==1 and not st.st_mode&0o022 and 0<st.st_size<=cap and (mode is None or stat.S_IMODE(st.st_mode)==mode))
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
    with os.fdopen(fd,'rb') as f:
        need(oid(os.fstat(f.fileno()))==oid(st));raw=f.read(cap+1)
        need(len(raw)==st.st_size and oid(os.fstat(f.fileno()))==oid(path.lstat()) and os.fstat(f.fileno()).st_mtime_ns==st.st_mtime_ns)
    return raw
def run(args,timeout=60,cap=1048576):
    p=subprocess.run(args,env=ENV,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout)
    need(p.returncode==0 and len(p.stdout)<=cap and len(p.stderr)<=cap)
    return p.stdout
def verify_signature(payload,sig,key):
    need(0<len(payload)<=32768 and len(sig)==64 and 0<len(key)<=1024)
    with tempfile.TemporaryDirectory(prefix='techshift-upgrade-',dir='/run') as td:
        root=P(td)
        for n,b in [('key',key),('payload',payload),('signature',sig)]:
            (root/n).write_bytes(b)
        der=run(['/usr/bin/openssl','pkey','-pubin','-in',str(root/'key'),'-outform','DER'])
        need(len(der)==44 and der[:12]==bytes.fromhex('302a300506032b6570032100'))
        run(['/usr/bin/openssl','pkeyutl','-verify','-rawin','-pubin','-inkey',str(root/'key'),'-in',str(root/'payload'),'-sigfile',str(root/'signature')])
def order(v):
    need(type(v) is list and len(v)==2 and all(type(x) is int and x>0 for x in v));return v
def signed_bundle(labels,key,previous,now,verify=verify_signature,*,target=False):
    pins=TARGET_PINS if target else PINS;site=TARGET_SITE if target else NEW
    need(type(labels) is dict and labels.get('org.opencontainers.image.source')=='https://github.com/'+REPO)
    def decode(name,cap):
        v=labels.get(name);need(type(v) is str and 0<len(v)<=4*((cap+2)//3));b=base64.b64decode(v,validate=True);need(0<len(b)<=cap);return b
    payload=decode('net.dawn.release',32768);sig=decode('net.dawn.signature',64);verify(payload,sig,key)
    v=parse(payload);need(type(v) is dict and [v.get(k) for k in ('repo','site','branch','environment','names')]==[REPO,'techshift.eu','staging','production',['techshift-web','techshift-web-publisher']])
    need(type(v.get('sha')) is str and bool(re.fullmatch(r'(?!0+$)[0-9a-f]{40}(?:[0-9a-f]{24})?',v['sha'])))
    current=order([v.get('run'),v.get('attempt')]);need(current>=order(previous) and type(v.get('time')) is int and -300<=now-v['time']<=604800)
    version=v.get('version');need(type(version) is str and bool(re.fullmatch(r'[0-9]{4}\.[0-9]{2}\.[0-9]{2}-[0-9]{3,}\.[1-9][0-9]*',version)) and int(version.rsplit('.',1)[1])==current[1])
    images=v.get('images');need(type(images) is list and len(images)==2 and all(image(x) for x in images+[v.get('cache')]) and len(set(images+[v['cache']]))==3)
    bundle=decode('eu.techshift.updater',32768);need(digest(v.get('updater')) and sha(bundle)==v['updater'])
    with gzip.GzipFile(fileobj=io.BytesIO(bundle)) as f:raw=f.read(262145)
    need(0<len(raw)<=262144);files=parse(raw);need(type(files) is dict and set(files)==set(pins)|{'deploy/site.py'})
    need(all(type(b) is str for b in files.values()))
    files={k:b.encode() for k,b in files.items()};need(all(sha(files[k])==h for k,h in pins.items()) and sha(files['deploy/site.py'])==site)
    return (v,{P(k).name:files[k] for k in ('deploy/data.yaml','deploy/slot.yaml','deploy/site.py')}) if target else (v,files['deploy/site.py'])
def installed():
    values={}
    for name,pin in PINS.items():
        name=P(name).name
        if name=='install-updater.sh':continue
        path=(UNIT if name.endswith(('.service','.timer')) else BASE)/name
        data=incumbent_custody(name,lambda:read(path,262144,0o755 if name=='init.sh' else 0o644))
        incumbent_need(sha(data) in (pin,TARGET_PINS.get('deploy/'+name,pin)),name+':HASH_MISMATCH');values[path]=data
    site=BASE/'site.py';values[site]=incumbent_custody('site.py',lambda:read(site,262144,0o644))
    incumbent_need(sha(values[site]) in (OLD,NAMING,NEW,PRIOR_SITE,TARGET_SITE),'site.py:HASH_MISMATCH')
    try:profile_class({name:sha(values[BASE/name]) for name in PROFILE_NAMES})
    except ValueError:raise IncumbentHold('CONTROLLER_PROFILE_UNSUPPORTED_OR_MIXED') from None
    for path,cap,mode in ((D/'state.json',262144,0o600),(ETC/'route.conf',32768,0o644),(ETC/'public.pem',1024,None)):
        values[path]=incumbent_custody(path.name,lambda:read(path,cap,mode))
    # Check existing credential metadata only; never read or export its value.
    def credential_metadata():
        path=ETC/'config.json';ancestor(path.parent);st=path.lstat()
        need(stat.S_ISREG(st.st_mode) and st.st_uid==0 and st.st_nlink==1 and stat.S_IMODE(st.st_mode)==0o600 and 0<st.st_size<=65536)
        return credential_identity(st)
    return values,incumbent_custody('config.json',credential_metadata)
def state_from(raw,*,preserve_hold=False,allow_inactive=False):
    need(type(preserve_hold) is bool and type(allow_inactive) is bool)
    try:s=parse(raw)
    except ValueError:raise IncumbentHold('STATE_ENCODING') from None
    incumbent_need(type(s) is dict,'STATE_SCHEMA')
    incumbent_need('pending' not in s,'STATE_PENDING')
    incumbent_need('route_handoff' not in s,'STATE_ROUTE_HANDOFF')
    incumbent_need(s.get('hold') is preserve_hold,'STATE_EXPECTED_HELD_BOOL' if preserve_hold else 'STATE_HOLD_ACTIVE_OR_UNKNOWN')
    active=s.get('active');previous=s.get('previous');incumbent_need(active in ('blue','green') and previous in (None,'blue','green') and previous!=active,'STATE_ACTIVE_PREVIOUS')
    slots=s.get('slots')
    inactive=allow_inactive and 'previous' in s and previous is None and type(slots) is dict and set(slots)=={'blue','green'}
    incumbent_need(type(slots) is dict and (inactive or set(slots)==({active} if previous is None else {active,previous})),'STATE_SLOT_SET')
    try:o=order(s.get('order'))
    except ValueError:raise IncumbentHold('STATE_ORDER') from None
    for v in slots.values():
        incumbent_need(type(v) is dict and type(v.get('sha')) is str and bool(re.fullmatch(r'(?!0+$)[0-9a-f]{40}(?:[0-9a-f]{24})?',v['sha'])),'STATE_SLOT_REVISION')
        try:slot_order=order([v.get('run'),v.get('attempt')])
        except ValueError:raise IncumbentHold('STATE_SLOT_ORDER') from None
        incumbent_need(slot_order<=o,'STATE_SLOT_ORDER')
        incumbent_need([v.get(k) for k in ('repo','site','branch','environment','names')]==[REPO,'techshift.eu','staging','production',['techshift-web','techshift-web-publisher']],'STATE_SLOT_SCOPE')
        imgs=v.get('images');incumbent_need(type(imgs) is list and len(imgs)==2 and all(image(x) for x in imgs+[v.get('cache')]) and len(set(imgs+[v['cache']]))==3,'STATE_SLOT_IMAGES')
    if inactive:
        other='green' if active=='blue' else 'blue'
        incumbent_need([slots[other]['run'],slots[other]['attempt']]==o and [slots[active]['run'],slots[active]['attempt']]<o,'STATE_INACTIVE_ORDER')
    return s
def carrier_read():
    obj=parse(run(['/usr/bin/docker','image','inspect',CHANNEL]));need(type(obj) is list and len(obj)==1)
    row=obj[0];need(image(row.get('Id')) and row.get('Os')=='linux' and row.get('Architecture')=='amd64' and type(row.get('RepoDigests')) is list)
    refs=[x for x in row['RepoDigests'] if type(x) is str and x.startswith(CARRIER+'@')]
    need(len(refs)==1 and image(refs[0].split('@')[1]))
    exact=parse(run(['/usr/bin/docker','image','inspect',refs[0]]));need(type(exact) is list and len(exact)==1 and exact[0]['Id']==row['Id'] and exact[0]['Config']['Labels']==row['Config']['Labels'])
    return refs[0],row['Id'],row['Config']['Labels']
def validate_runtime(s,code,lock_fd,fence):
    need(sha(code) in (NEW,PRIOR_SITE,TARGET_SITE))
    # Use only already authenticated exact source, never reread another executable.
    mod=types.ModuleType('reviewed_techshift_controller');mod.__file__=str(BASE/'site.py')
    exec(compile(code,mod.__file__,'exec'),mod.__dict__)
    # This is source adoption only. The exact controller's existing lock
    # context proves the caller's own app OFD, without executing an Edge
    # child or writing a route handoff. Runtime route transitions retain
    # their existing independent authenticated Edge checks.
    with mod.edge_app_lock(lock_fd,fence):
        def observe():
            proofs={slot:mod.route_slot_proof(slot,v,target=(slot==s['active'])) for slot,v in s['slots'].items()}
            # A settled legacy record may retain a failed/rolled-back inactive
            # candidate without granting it rollback authority. Prove all
            # three exact signed roles and an exclusive project membership.
            if 'previous' in s and s['previous'] is None and set(s['slots'])=={'blue','green'}:
                other='green' if s['active']=='blue' else 'blue'
                roles=proofs[other]['roles'];need(type(roles) is dict and set(roles)=={'website','publisher','cache'})
                expected={r['container_id'] for r in roles.values()};ids=mod.command(other,s['slots'][other],'ps','--all','--quiet').splitlines()
                need(len(expected)==len(ids)==3 and set(ids)==expected)
            return proofs
        proofs=observe()
        mod.wait(s['active'],s['slots'][s['active']],False)
        mod.wait(s['active'],s['slots'][s['active']],True)
        need(observe()==proofs)
        fence()
        return proofs
def sync_dir(path):
    fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:os.fsync(fd)
    finally:os.close(fd)
def profile_class(pins):
    need(type(pins) is dict and set(pins)==set(PROFILE_NAMES))
    old={name:PINS['deploy/'+name] for name in PROFILE_NAMES if name!='site.py'}
    new={name:TARGET_PINS['deploy/'+name] for name in PROFILE_NAMES if name!='site.py'}
    if pins['site.py']==NEW and all(pins[k]==v for k,v in old.items()):return 'legacy'
    if pins['site.py']==PRIOR_SITE and all(pins[k]==v for k,v in new.items()):return 'prior'
    if pins['site.py']==TARGET_SITE and all(pins[k]==v for k,v in new.items()):return 'current'
    need(False) # mixed/non-reviewed installed profile is never inferred safe
def write_exact(path,old,code,mode=0o644):
    temp=None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent,prefix='.site-upgrade-',delete=False) as f:
            temp=P(f.name);os.fchmod(f.fileno(),mode);f.write(code);f.flush();os.fsync(f.fileno())
        need(read(path,262144,mode)==old and read(temp,262144,mode)==code)
        os.replace(temp,path);temp=None;sync_dir(path.parent)
        need(read(path,262144,mode)==code)
    finally:
        if temp is not None:temp.unlink(missing_ok=True)
def write_new(path,raw):
    with os.fdopen(os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),'wb') as f:
        f.write(raw);f.flush();os.fsync(f.fileno())
    sync_dir(path.parent);need(read(path,262144,0o600)==raw)
def profile_bytes():
    return {name:read(BASE/name,262144,0o644) for name in PROFILE_NAMES}
def profile_hashes(values):
    return {name:sha(values[name]) for name in PROFILE_NAMES}
def profile_backup(name,digest):
    need(name in PROFILE_NAMES and isinstance(digest,str) and re.fullmatch('[a-f0-9]{64}',digest))
    return D/('source-profile-'+name+'-'+digest)
def finish_profile_intent(raw,expected,fence):
    # The unlink is not proof of durable completion. Any failure after it
    # restores the exact original sticky intent without overwriting foreign
    # state, so a later invocation cannot infer completion from absence.
    intent=D/PROFILE_INTENT
    fence();paused();need(profile_bytes()==expected and read(intent,4096,0o600)==raw)
    try:
        intent.unlink();sync_dir(D);fence();paused();need(profile_bytes()==expected and not intent.exists() and not intent.is_symlink())
    except BaseException:
        if not intent.exists() and not intent.is_symlink():write_new(intent,raw)
        else:need(read(intent,4096,0o600)==raw)
        raise


def recover_profile(fence):
    # A previous interrupted source-only migration is resolved back to the
    # exact old source profile under the same app lock and paused timer.
    intent=D/PROFILE_INTENT
    if not intent.exists() and not intent.is_symlink():return
    raw=read(intent,4096,0o600);v=parse(raw)
    need(type(v) is dict and set(v)=={'schema','old','new'} and v['schema']=='techshift-source-profile-v1')
    need(profile_class(v['old']) in ('legacy','prior') and profile_class(v['new'])=='current')
    before=profile_bytes();now=profile_hashes(before)
    need(all(now[n] in (v['old'][n],v['new'][n]) for n in PROFILE_NAMES))
    old={n:read(profile_backup(n,v['old'][n]),262144,0o600) for n in PROFILE_NAMES}
    need(profile_hashes(old)==v['old'])
    for n in reversed(PROFILE_NAMES):
        fence();paused()
        if before[n]!=old[n]:write_exact(BASE/n,before[n],old[n])
    fence();paused();need(profile_bytes()==old and read(intent,4096,0o600)==raw)
    finish_profile_intent(raw,old,fence)
def replace_profile(old,new,fence,verify_final=lambda:None):
    need(profile_class(profile_hashes(old)) in ('legacy','prior') and profile_class(profile_hashes(new))=='current')
    intent=D/PROFILE_INTENT
    need(not intent.exists() and not intent.is_symlink() and profile_bytes()==old)
    for n in PROFILE_NAMES:
        path=profile_backup(n,sha(old[n]))
        if path.exists() or path.is_symlink():need(read(path,262144,0o600)==old[n])
        else:write_new(path,old[n])
    raw=json.dumps({'schema':'techshift-source-profile-v1','old':profile_hashes(old),'new':profile_hashes(new)},sort_keys=True,separators=(',',':')).encode()
    write_new(intent,raw)
    try:
        for n in PROFILE_NAMES:
            fence();paused();need(read(intent,4096,0o600)==raw)
            if old[n]!=new[n]:write_exact(BASE/n,old[n],new[n])
        fence();paused();need(profile_bytes()==new and read(intent,4096,0o600)==raw)
        verify_final();fence();paused();need(profile_bytes()==new and read(intent,4096,0o600)==raw)
    except Exception:
        recover_profile(fence);raise
    finish_profile_intent(raw,new,fence)
def paused():
    # The owner controls activation timers. No enable/disable/start/stop is
    # performed here; require the separately authorized pause to be in place.
    for unit in ('techshift-web-production.timer','techshift-web-production.service'):
        value=run(['/usr/bin/systemctl','show','--property=ActiveState','--value',unit],timeout=15,cap=1024)
        need(value.strip()==b'inactive')

def upgrade(preserve_hold=False):
    need(type(preserve_hold) is bool)
    stage('LOCKS');need(os.geteuid()==0);os.umask(0o077)
    for p in (BASE,D,ETC,UNIT):ancestor(p)
    lock=D/'update.lock';st=lock.lstat()
    need(stat.S_ISREG(st.st_mode) and st.st_uid==0 and st.st_nlink==1 and stat.S_IMODE(st.st_mode)==0o600)
    with os.fdopen(os.open(lock,os.O_RDWR|os.O_NOFOLLOW),'rb') as held:
        def fence():need(oid(st)==oid(os.fstat(held.fileno()))==oid(lock.lstat()))
        lock_wait(held,fence);stage('PAUSED');paused()
        original_held_state=None
        if preserve_hold:
            stage('INCUMBENT');original_held_state=incumbent_custody('state.json',lambda:read(D/'state.json',262144,0o600));state_from(original_held_state,preserve_hold=True,allow_inactive=True);fence()
        stage('RECOVERY');recover_profile(fence);stage('INCUMBENT');before,credential=installed();s=state_from(before[D/'state.json'],preserve_hold=preserve_hold,allow_inactive=True)
        if preserve_hold:need(before[D/'state.json']==original_held_state)
        # Only the existing normal channel carrier is pulled, never role images.
        stage('SIGNED_TARGET');run(['/usr/bin/docker','pull',CHANNEL],timeout=300)
        carrier,config,labels=carrier_read()
        v,profile=signed_bundle(labels,before[ETC/'public.pem'],s['order'],int(time.time()),target=True)
        code=profile['site.py'];old={n:before[BASE/n] for n in PROFILE_NAMES}
        # Prove actual incumbent and target code compatibility against the
        # unchanged runtime before replacing any local source/profile file.
        stage('COMPATIBILITY');proofs=validate_runtime(s,old['site.py'],held.fileno(),fence)
        need(validate_runtime(s,code,held.fileno(),fence)==proofs)
        stage('FINAL_PRECHECK');fence();paused();need(installed()==(before,credential) and carrier_read()==(carrier,config,labels))
        need(signed_bundle(labels,before[ETC/'public.pem'],s['order'],int(time.time()),target=True)==(v,profile))
        need(validate_runtime(s,code,held.fileno(),fence)==proofs)
        fence();paused();need(installed()==(before,credential) and carrier_read()==(carrier,config,labels))
        expected=dict(before);expected.update({BASE/n:b for n,b in profile.items()})
        def final():
            stage('FINAL_READBACK');fence();paused();need(installed()==(expected,credential) and carrier_read()==(carrier,config,labels))
            need(validate_runtime(s,code,held.fileno(),fence)==proofs)
            fence();paused();need(installed()==(expected,credential))
        stage('SOURCE_PROFILE')
        if profile_class(profile_hashes(old)) in ('legacy','prior'):replace_profile(old,profile,fence,final)
        else:need(old==profile);final()
        sync_dir(BASE);need(read(BASE/'site.py',262144,0o644)==code)
    stage('COMPLETE');print(('Existing deployment HOLD preserved; ' if preserve_hold else '')+'TechShift signed controller verified and installed; running slots unchanged. Timer remains paused. No Edge controller invocation or route change; direct and front health verified read-only. The normal controller retains authenticated Edge checks before any route transition.')
if __name__=='__main__':
    try:
        DIAGNOSTIC_LEVEL,preserve_hold=upgrade_options(sys.argv[1:]);stage('ENTRY');upgrade(preserve_hold)
    except Exception as exc:raise SystemExit(failure_summary(exc)) from None
PYUPGRADE
fi
[[ $# -ge 2 && $# -le 3 && $1 == --der ]] || die 'Use bash ts.sh --der "$K" [--verbose|--debug] with the WSL public key.'
level=normal
if [[ $# = 3 ]]; then
    case "$3" in --verbose) level=verbose ;; --debug) level=debug ;; *) die 'Invalid diagnostic flag.' ;; esac
fi
stage() {
    printf 'TECHSHIFT_INSTALL_STAGE %s: %s\n' "$1" "$2" >&2 || :
    if [[ $level != normal ]]; then printf 'TECHSHIFT_INSTALL_DETAIL mode=%s stage=%s\n' "$level" "$1" >&2 || :; fi
}
stage CLEAN_PREFLIGHT 'Verify a new installation has no existing local deployment state.'
[[ $2 =~ ^MCowBQYDK2VwAyEA[A-Za-z0-9+/]{43}=$ ]] || die 'Expected a Base64 Ed25519 public key from WSL.'
etc=/etc/techshift-web-production
for path in "$etc" /opt/techshift-web-production /var/lib/techshift-web-production /etc/systemd/system/techshift-web-production.{service,timer}; do
    [[ ! -e $path && ! -L $path ]] || die "Existing installation at $path. Stop for review."
done
stage TOOLS 'Verify required local tools and supported Docker/Compose.'
for tool in docker curl nginx openssl python3 systemctl; do command -v "$tool" >/dev/null || die "Missing $tool"; done
[[ $(uname -m) == x86_64 ]] || die 'Requires amd64'
python3 -I -c 'import sys; sys.exit(sys.version_info < (3,10))' || die 'Requires Python 3.10+'
work=$(mktemp -d /run/techshift-install.XXXXXXXX)
trap 'rm -rf -- "$work"' EXIT
cd "$work"
unset DOCKER_CONTEXT DOCKER_TLS_VERIFY DOCKER_CERT_PATH DOCKER_AUTH_CONFIG
export DOCKER_CONFIG="$work" DOCKER_HOST=unix:///var/run/docker.sock
docker compose version
v=$(docker version -f '{{.Server.Version}}')
echo "Docker Engine $v"
[[ ${v%%.*} -ge 26 ]] || { echo 'Requires Docker Engine 26 or newer'; exit 1; }
if [[ ${v%%.*} -lt 28 ]]; then
    echo 'Docker <28: verify same-L2 isolation before prepare. Installation does not publish ports.'
fi
docker compose up --help | grep -F -- '--wait-timeout' >/dev/null || { echo 'Compose must support --wait-timeout'; exit 1; }
printf '%s' "$2" | base64 -d | openssl pkey -pubin -inform DER -out public.pem
openssl pkey -pubin -in public.pem -outform DER | openssl dgst -sha256
read -r -p 'Matches TechShift public fingerprint in WSL? [yes/no] ' answer </dev/tty
[[ $answer == yes ]] || die 'Cancelled.'
read -r -p 'GitHub username [AngeliqueDawnbringer]: ' username </dev/tty
username=${username:-AngeliqueDawnbringer}
[[ $username =~ ^[a-zA-Z0-9-]+$ ]] || die 'Invalid username'
read -r -s -p 'Classic PAT for GHCR (read:packages): ' pat </dev/tty
echo
[[ -n $pat && $pat != github_pat_* ]] || die 'Use a classic package pull token.'
printf '%s\n' "$pat" | docker login ghcr.io -u "$username" --password-stdin
unset pat
stage SIGNED_CHANNEL 'Fetch only the signed TechShift release carrier.'
channel=ghcr.io/angeliquedawnbringer/techshift-web-release:production
docker pull "$channel" || die 'Check package access and the signed Drone1 release. No updater installed.'
docker image inspect --format '{{json .Config.Labels}}' "$channel" >labels.json
stage SIGNED_PACKAGE 'Authenticate the release and exact bootstrap file set before installation.'
python3 -I - <<'PY'
import base64,gzip,hashlib,io,json,re,subprocess,time
from pathlib import Path

def check(ok, reason):
    if not ok:
        raise SystemExit(reason)

labels=json.loads(Path('labels.json').read_bytes())
def decode(label):
    check(label in labels, 'Missing '+label+'. Publish a current TechShift release on Drone1.')
    return base64.b64decode(labels[label],validate=True)

data=decode('net.dawn.release')
Path('message').write_bytes(data)
Path('signature').write_bytes(decode('net.dawn.signature'))
subprocess.run(['openssl','pkeyutl','-verify','-rawin','-pubin','-inkey','public.pem',
                '-in','message','-sigfile','signature'],check=True)
v=json.loads(data)
check([v.get(k) for k in ('repo','site','branch','environment','names')]==
      ['AngeliqueDawnbringer/techshiftab','techshift.eu','staging','production',
       ['techshift-web','techshift-web-publisher']], 'Wrong release scope')
check(-300<=time.time()-v['time']<=604800,'Stale release or incorrect clock')
check(re.fullmatch('[0-9a-f]{40}([0-9a-f]{24})?',v['sha']),'Invalid revision')
bundle=decode('eu.techshift.updater')
check(len(bundle)<=32768 and hashlib.sha256(bundle).hexdigest()==v.get('updater'),'Updater digest mismatch')
with gzip.GzipFile(fileobj=io.BytesIO(bundle)) as f:
    raw=f.read(262145)
check(len(raw)<=262144,'Oversized updater')
files=json.loads(raw)
paths=set("""
deploy/data.yaml
deploy/install-updater.sh
deploy/settings.json
deploy/site.py
deploy/slot.yaml
deploy/techshift-web-production.service
deploy/techshift-web-production.timer
stack/feed.sql
stack/init.sh
stack/media.sql
stack/schema.sql
""".split())
check(isinstance(files,dict) and set(files)==paths,'Unexpected updater files')
for name in paths:
    path=Path(name)
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(files[name].encode())
print('Verified TechShift updater from',v['sha'])
PY
# Select only a complete separately reviewed exact profile. Legacy and
# current file sets never mix; no historical installed state is consulted.
site_pin=$(sha256sum -- deploy/site.py)
case "$site_pin" in
    'bec0e8eb987f183a29cd8cfa3b489bfc25b1b74a6556c7abcaf279d66726467c  deploy/site.py'|'a2a36a34d1a811c9d7e62def536ee244b4b048d64d791b9ba35ac934c8b6844d  deploy/site.py')
        data_pin='84d4e0a6a731acfbd38217a9723a98b81e1dd4248f0e1d1edeac8b43d1e60407'
        slot_pin='c74f8c82429e61afdf74854be56e61291ab095adc704e180b77bcb75d0e947a1' ;;
    '686170b0faf7ac7eb70da82b67673eeb42b2f03a4282b6c4aae89f52632679f5  deploy/site.py'|'fa61fb09e7910bb2e8a60dfe475071ca23675a1793a04de96abdf5db035464f1  deploy/site.py')
        data_pin='81043595bc63f96a0042d0a43a98601f6b419d1d2ded5e87c34d2e55b3891a60'
        slot_pin='ce375feb7d0654d3e1910fac5e21e79a16830f77f267f78d70e4b66ef3222cb5' ;;
    *) die 'Unreviewed TechShift updater identity.' ;;
esac
stage PROFILE 'Verify the exact corresponding signed controller and template profile.'
{
cat <<'PINS'
c7d6ef75f94f55930bb68a436e5b425e792d9a045a6ca88d11be05dc2b09a2f3  deploy/install-updater.sh
9da74e1d0c93c85184858dcaff1b3a68ac534d17e409c6472bcb7a93bf33ccaa  deploy/settings.json
3be66f18cfcc45d4bf8ad964580e026377e117bec555de716e40514f956d1417  deploy/techshift-web-production.service
b4029348b9bfa84624c03d0fc316980fce4e65a4f7f68959c077243da27d3f0a  deploy/techshift-web-production.timer
ff8c5945d3bf1df4e1ba2a90496976629a12d99d0f62cf6c2eb0bed2d75d7531  stack/feed.sql
780378494aa4e493e0d8c289f70847555f7900ffa252453e22da5ad16ea994b0  stack/init.sh
ecf715d9e3676718b55cb0c2192f265e5036d660d64331e512fa3854a856de0d  stack/media.sql
22e432c5d929c442f9f033c7567149fbd076af81213af950f20443ef76d928c9  stack/schema.sql
PINS
printf '%s  deploy/data.yaml\n' "$data_pin"
printf '%s  deploy/slot.yaml\n' "$slot_pin"
printf '%s\n' "$site_pin"
} | sha256sum --strict -c -
python3 -I - <<'PYCONFIG'
import json
from pathlib import Path
if not json.loads(Path('config.json').read_bytes()).get('auths',{}).get('ghcr.io',{}).get('auth'):
    raise SystemExit('Missing dedicated GHCR credential. Check Docker credential helper configuration.')
PYCONFIG
stage INSTALL_SOURCE 'Install only the verified new controller files and dedicated local configuration.'
/bin/bash deploy/install-updater.sh "$work/public.pem"
install -m 600 config.json "$etc/config.json"
echo 'GHCR pull credentials installed for TechShift only. Next step is updater check.'
