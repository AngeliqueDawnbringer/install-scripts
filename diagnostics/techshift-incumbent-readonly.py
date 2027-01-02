#!/usr/bin/env python3
"""Read-only TechShift incumbent source/state proof. No install or runtime action."""
import errno,fcntl,hashlib,json,os,pathlib,re,stat,sys
P=pathlib.Path
BASE=P('/opt/techshift-web-production'); D=P('/var/lib/techshift-web-production'); ETC=P('/etc/techshift-web-production')
UNIT=P('/etc/systemd/system')
REPO='AngeliqueDawnbringer/techshiftab'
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
def data_identity(st):return oid(st)+(st.st_size,st.st_mtime_ns,st.st_ctime_ns)
def credential_identity(st):return data_identity(st)
def ancestor(path):
    need(path.is_absolute() and path.resolve(strict=True)==path)
    for p in (path,*path.parents):
        st=p.lstat();need(stat.S_ISDIR(st.st_mode) and st.st_uid==0 and not st.st_mode&0o022)
def read(path,cap,mode=None):
    ancestor(path.parent);st=path.lstat()
    need(stat.S_ISREG(st.st_mode) and st.st_uid==0 and st.st_nlink==1 and not st.st_mode&0o022 and 0<st.st_size<=cap and (mode is None or stat.S_IMODE(st.st_mode)==mode))
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,'rb') as f:
        expected=data_identity(st)
        need(data_identity(os.fstat(f.fileno()))==data_identity(path.lstat())==expected);raw=f.read(cap+1)
        need(len(raw)==st.st_size and data_identity(os.fstat(f.fileno()))==data_identity(path.lstat())==expected)
    return raw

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
def order(v):
    need(type(v) is list and len(v)==2 and all(type(x) is int and x>0 for x in v));return v
def state_from(raw):
    try:s=parse(raw)
    except ValueError:raise IncumbentHold('STATE_ENCODING') from None
    incumbent_need(type(s) is dict,'STATE_SCHEMA')
    incumbent_need('pending' not in s,'STATE_PENDING')
    incumbent_need('route_handoff' not in s,'STATE_ROUTE_HANDOFF')
    incumbent_need(s.get('hold') is False,'STATE_HOLD_ACTIVE_OR_UNKNOWN')
    active=s.get('active');previous=s.get('previous');incumbent_need(active in ('blue','green') and previous in (None,'blue','green') and previous!=active,'STATE_ACTIVE_PREVIOUS')
    slots=s.get('slots');incumbent_need(type(slots) is dict and set(slots)==({active} if previous is None else {active,previous}),'STATE_SLOT_SET')
    try:o=order(s.get('order'))
    except ValueError:raise IncumbentHold('STATE_ORDER') from None
    for v in slots.values():
        incumbent_need(type(v) is dict and type(v.get('sha')) is str and bool(re.fullmatch(r'(?!0+$)[0-9a-f]{40}(?:[0-9a-f]{24})?',v['sha'])),'STATE_SLOT_REVISION')
        try:slot_order=order([v.get('run'),v.get('attempt')])
        except ValueError:raise IncumbentHold('STATE_SLOT_ORDER') from None
        incumbent_need(slot_order<=o,'STATE_SLOT_ORDER')
        incumbent_need([v.get(k) for k in ('repo','site','branch','environment','names')]==[REPO,'techshift.eu','staging','production',['techshift-web','techshift-web-publisher']],'STATE_SLOT_SCOPE')
        imgs=v.get('images');incumbent_need(type(imgs) is list and len(imgs)==2 and all(image(x) for x in imgs+[v.get('cache')]) and len(set(imgs+[v['cache']]))==3,'STATE_SLOT_IMAGES')
    return s

def profile_class(pins):
    need(type(pins) is dict and set(pins)==set(PROFILE_NAMES))
    old={name:PINS['deploy/'+name] for name in PROFILE_NAMES if name!='site.py'}
    new={name:TARGET_PINS['deploy/'+name] for name in PROFILE_NAMES if name!='site.py'}
    if pins['site.py']==NEW and all(pins[k]==v for k,v in old.items()):return 'legacy'
    if pins['site.py']==PRIOR_SITE and all(pins[k]==v for k,v in new.items()):return 'prior'
    if pins['site.py']==TARGET_SITE and all(pins[k]==v for k,v in new.items()):return 'current'
    need(False) # mixed/non-reviewed installed profile is never inferred safe

def diagnostic():
    need(os.geteuid()==0 and len(sys.argv)==1)
    for p in (BASE,D,ETC,UNIT):ancestor(p)
    lock=D/'update.lock';st=lock.lstat()
    need(stat.S_ISREG(st.st_mode) and st.st_uid==0 and st.st_nlink==1 and stat.S_IMODE(st.st_mode)==0o600)
    with os.fdopen(os.open(lock,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as held:
        def fence():need(oid(st)==oid(os.fstat(held.fileno()))==oid(lock.lstat()))
        fence()
        try:fcntl.flock(held,fcntl.LOCK_SH|fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno not in (errno.EAGAIN,errno.EWOULDBLOCK):raise
            fence()
            return 'DEFER_TECHSHIFT_INCUMBENT; reason=LOCK_BUSY'
        fence()
        try:
            before=installed();state_from(before[0][D/'state.json']);fence()
            after=installed();state_from(after[0][D/'state.json']);fence()
            need(before==after)
        except IncumbentHold as exc:
            fence()
            return 'HOLD_TECHSHIFT_INCUMBENT; reason='+exc.reason
        return 'VERIFIED_TECHSHIFT_INCUMBENT; exact source/state/custody only; no runtime claim'
if __name__=='__main__':
    try:result=diagnostic();print(result,flush=True)
    except Exception:raise SystemExit('HOLD_TECHSHIFT_INCUMBENT; reason=DIAGNOSTIC_CUSTODY_OR_IO') from None
    raise SystemExit(0 if result.startswith('VERIFIED_') else 75 if result.startswith('DEFER_') else 1)
