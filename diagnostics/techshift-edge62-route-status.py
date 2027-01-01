#!/usr/bin/python3
"""Read-only exact TechShift stable route check for installed Edge ABI1 #62."""
import errno,fcntl,hashlib,json,os,re,selectors,signal,stat,subprocess,sys,time
from pathlib import Path
APP=Path('/var/lib/techshift-web-production')
EDGE=Path('/opt/dawn-edge-production')
CHILD=EDGE/'update.py'; MANIFEST=EDGE/'source-manifest.json'
CHILD_SHA='fe5db013eb5f3cf4e899449a38ad44b0ae67ebc18f2b9804e8517be59b2b4ee5'
MANIFEST_SHA='dd1091f5aa37da2d75746cba9d79e5fe659d8793dea293e5932f9bf2fdc164b3'
CAP=65536
UID=GID=0
ENV={'PATH':'/usr/bin:/bin:/usr/sbin:/sbin','HOME':'/root','LANG':'C.UTF-8'}
STAGES=frozenset('UNKNOWN START LOCKS VERIFY_SOURCE ADMISSION PREPARE PRE_CUTOVER CUTOVER VERIFY_CUTOVER CHECKED_HEALTH CURRENT_RUNTIME DYNAMIC_FRONT ACTUAL_BOUND COMMIT PERSIST_FINAL ROLLBACK_STARTED ROLLBACK_RECOVERED_HOLD ROLLBACK_FAILED HELD NO_CHANGE WAITING_SIGNED_POINTER WAITING_OWNED_GATEWAY_HEALTH UPDATED SOURCE_POINTER_HELD SOURCE_CHECK SOURCE_COMMITTED'.split())
DETAILS=frozenset('UNKNOWN CHECKED_READBACK CANDIDATE_STOPPED CURRENT_RUNTIME ROLLBACK_READY DYNAMIC_RUNTIME DYNAMIC_FRONT CURRENT_PROOFS NEW_ACTIVE REMEMBER_BOUND ACTUAL_BOUND BIND_READBACK SCOPE_SELECT SCOPE_FINISH ROUTE_MOUNT API_FRONT API_DIRECT API_HTTP PEER_FRONT PEER_DIRECT PEER_PROBE'.split())
CLASSES=frozenset('HOLD VALUE_ERROR RUNTIME_ERROR TYPE_ERROR KEY_ERROR OS_ERROR FILE_NOT_FOUND PERMISSION_ERROR SUBPROCESS TIMEOUT NOT_COMMITTED AMBIGUOUS_COMMIT OTHER'.split())
ROLES=frozenset(('UNKNOWN','api','web','techshift','jeanie','tino'))
FILES=frozenset(('UNKNOWN','update.py','update_contract.py','install-edge.py','install_integration.py','route_local.py','route_local_v3.py','route_scope_migration.py','route_mount_contract_v3.py','route_generation_v3.py','route_store.py','route_handoff.py','route_core_v3.py','route_authority.py','api_route_authority_v3.py','api_route_contract.py','edge/runtime.py','edge/release.py','edge/controller.py','edge/sites.py'))
UNSAFE={'system.posix_acl_access','system.posix_acl_default','security.capability'}
class Hold(Exception):
    def __init__(self,reason):self.reason=reason
def need(ok,r='LOCAL_CUSTODY'): 
    if not ok:raise Hold(r)
def digest(b):return hashlib.sha256(b).hexdigest()
def hx(v):return type(v) is str and re.fullmatch(r'(?!0+$)[0-9a-f]{64}',v) is not None
def unique(pairs):
    out={}
    for k,v in pairs:
        need(k not in out,'MALFORMED_LOCAL_JSON');out[k]=v
    return out
def parse(b):
    try:return json.loads(b.decode('utf-8','strict'),object_pairs_hook=unique,parse_constant=lambda _:(_ for _ in ()).throw(Hold('MALFORMED_LOCAL_JSON')))
    except (ValueError,TypeError,UnicodeError):raise Hold('MALFORMED_LOCAL_JSON') from None
def canonical(v):return json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode()
def ident(a):return a.st_dev,a.st_ino,a.st_mode,a.st_uid,a.st_gid,a.st_nlink,a.st_size,a.st_mtime_ns,a.st_ctime_ns
def parents(p):
    need(p.is_absolute() and p.resolve(strict=True)==p)
    for x in p.parents:
        a=x.lstat();need(stat.S_ISDIR(a.st_mode) and a.st_uid==UID and a.st_gid==GID and not a.st_mode&0o022 and not UNSAFE&set(os.listxattr(x,follow_symlinks=False)))
def check_fd(p,fd,mode=None):
    parents(p);a=os.fstat(fd);z=p.lstat()
    need(stat.S_ISREG(a.st_mode) and a.st_uid==UID and a.st_gid==GID and a.st_nlink==1 and not a.st_mode&0o022 and (mode is None or stat.S_IMODE(a.st_mode)==mode) and ident(a)==ident(z) and not UNSAFE&set(os.listxattr(fd)) and not UNSAFE&set(os.listxattr(p,follow_symlinks=False)))
    return ident(a)
def read(p,cap,mode=None):
    fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    try:
        a=check_fd(p,fd,mode);need(0<a[6]<=cap)
        with os.fdopen(os.dup(fd),'rb') as f:b=f.read(cap+1)
        need(len(b)==a[6] and check_fd(p,fd,mode)==a);return b,a
    finally:os.close(fd)
def snapshot():
    source=read(CHILD,1048576);manifest=read(MANIFEST,262144)
    need(digest(source[0])==CHILD_SHA and digest(manifest[0])==MANIFEST_SHA,'EDGE_SOURCE_MISMATCH')
    state=read(APP/'state.json',262144,0o600);request=read(APP/'route-handoff.json',CAP,0o600)
    try:s=parse(state[0])
    except Hold:raise Hold('STATE_JSON_INVALID') from None
    try:q=parse(request[0])
    except Hold:raise Hold('REQUEST_JSON_INVALID') from None
    stable_request(s,q,request[0])
    return source,manifest,state,request,q
def image(v):return type(v) is str and v.startswith('sha256:') and hx(v[7:])
def revision(v):return type(v) is str and re.fullmatch(r'(?!0+$)(?:[0-9a-f]{40}|[0-9a-f]{64})',v) is not None
def stable_request(s,q,raw):
    need(type(s) is dict,'STATE_OBJECT_REQUIRED')
    need(s.get('active') in ('blue','green'),'STATE_ACTIVE_SLOT_INVALID')
    need('pending' not in s,'STATE_PENDING_PRESENT')
    need('route_handoff' not in s,'STATE_HANDOFF_PRESENT')
    need(type(s.get('slots')) is dict,'STATE_SLOTS_INVALID')
    active=s['slots'].get(s['active']);need(type(active) is dict,'STATE_ACTIVE_SLOT_MISSING')
    need(revision(active.get('sha')),'STATE_REVISION_INVALID')
    need(type(q) is dict,'REQUEST_OBJECT_REQUIRED')
    need(set(q)=={'schema','app','nonce','old','new','rollback'},'REQUEST_FIELDS_INVALID')
    need(q['schema']=='dawn-edge-route-request-v1','REQUEST_SCHEMA_INVALID')
    need(q['app']=='techshift','REQUEST_APP_INVALID')
    need(hx(q['nonce']),'REQUEST_NONCE_INVALID')
    need(type(q['rollback']) is bool,'REQUEST_ROLLBACK_TYPE_INVALID')
    need(q['rollback'] is False,'REQUEST_ROLLBACK_PRESENT')
    need(type(q['old']) is dict,'REQUEST_OLD_PROOF_INVALID')
    need(type(q['new']) is dict,'REQUEST_NEW_PROOF_INVALID')
    old,new=q['old'],q['new']
    for proof in (old,new):
        need(set(proof)=={'slot','revision','carrier_ref','carrier_config','payload_sha256','roles'},'REQUEST_PROOF_FIELDS_INVALID')
        need(proof['slot'] in ('blue','green'),'REQUEST_PROOF_SLOT_INVALID')
        need(revision(proof['revision']),'REQUEST_PROOF_REVISION_INVALID')
        ref=proof['carrier_ref'];prefix='ghcr.io/angeliquedawnbringer/techshift-web-release@'
        need(type(ref) is str and ref.startswith(prefix) and image(ref[len(prefix):]),'REQUEST_CARRIER_REF_INVALID')
        need(image(proof['carrier_config']),'REQUEST_CARRIER_CONFIG_INVALID')
        need(hx(proof['payload_sha256']),'REQUEST_PAYLOAD_HASH_INVALID')
        roles=proof['roles'];need(type(roles) is dict and set(roles)=={'website','publisher','cache'},'REQUEST_ROLE_SET_INVALID')
        for r in roles.values():
            need(type(r) is dict and set(r)=={'manifest','config','container_id'},'REQUEST_ROLE_FIELDS_INVALID')
            need(image(r['manifest']),'REQUEST_ROLE_MANIFEST_INVALID')
            need(image(r['config']),'REQUEST_ROLE_CONFIG_INVALID')
            need(hx(r['container_id']),'REQUEST_ROLE_CONTAINER_INVALID')
        need(len({r['config'] for r in roles.values()})==3 and len({r['container_id'] for r in roles.values()})==3,'REQUEST_ROLE_ALIAS_INVALID')
    need(old['slot']==new['slot'],'REQUEST_NOT_STABLE_SLOT')
    need(old['revision']==new['revision'],'REQUEST_NOT_STABLE_REVISION')
    need(old['roles']==new['roles'],'REQUEST_NOT_STABLE_ROLES')
    need(old==new,'REQUEST_NOT_STABLE_CARRIER')
    need(old['slot']==s['active'],'REQUEST_SELECTED_SLOT_MISMATCH')
    need(old['revision']==active['sha'],'REQUEST_SELECTED_REVISION_MISMATCH')
    images=active.get('images');need(type(images) is list and len(images)==2 and all(image(x) for x in images) and image(active.get('cache')) and len(set(images+[active['cache']]))==3,'STATE_ROLE_MANIFESTS_INVALID')
    need(all(old['roles'][r]['manifest']==d for r,d in zip(('website','publisher','cache'),images+[active['cache']])),'REQUEST_SELECTED_ROLE_MANIFEST_MISMATCH')
    need(raw==canonical(q),'REQUEST_CANONICAL_BYTES_MISMATCH')
def bounded(argv,env,fd,timeout=420):
    p=subprocess.Popen(argv,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=env,pass_fds=(fd,),start_new_session=True)
    buf=[bytearray(),bytearray()];end=time.monotonic()+timeout;completed=False
    try:
        with selectors.DefaultSelector() as sel:
            for i,f in enumerate((p.stdout,p.stderr)):sel.register(f,selectors.EVENT_READ,i)
            while sel.get_map():
                remaining=end-time.monotonic();need(remaining>0,'CHILD_TIMEOUT')
                events=sel.select(remaining);need(bool(events),'CHILD_TIMEOUT')
                for k,_ in events:
                    b=os.read(k.fileobj.fileno(),min(8192,CAP+1-len(buf[k.data])))
                    if not b:sel.unregister(k.fileobj);continue
                    buf[k.data].extend(b);need(len(buf[k.data])<=CAP,'CHILD_OUTPUT_LIMIT')
        remaining=end-time.monotonic();need(remaining>0,'CHILD_TIMEOUT')
        try:rc=p.wait(timeout=remaining)
        except subprocess.TimeoutExpired:raise Hold('CHILD_TIMEOUT') from None
        completed=True
        return rc,bytes(buf[0]),bytes(buf[1])
    finally:
        try:
            # Descendants may retain our captured pipe after their original
            # parent exited. On *every* exceptional path kill only the
            # process group created by our start_new_session=True.
            if not completed:
                try:os.killpg(p.pid,signal.SIGKILL)
                except ProcessLookupError:pass
                except OSError:raise Hold('CHILD_CLEANUP_UNPROVEN') from None
                try:p.wait(timeout=2)
                except subprocess.TimeoutExpired:raise Hold('CHILD_CLEANUP_UNPROVEN') from None
        finally:p.stdout.close();p.stderr.close()
def result(rc,out,err,q):
    if rc==0:
        r=parse(out);keys={'schema','app','nonce','phase','slot','revision','request_sha256','generation_sha256'}
        need(type(r) is dict and set(r)==keys and r['schema']=='dawn-edge-route-receipt-v1' and r['app']=='techshift' and r['phase']=='stable' and r['nonce']==q['nonce'] and r['slot']==q['old']['slot'] and r['revision']==q['old']['revision'] and r['request_sha256']==digest(canonical(q)) and hx(r['generation_sha256']),'INVALID_STABLE_RECEIPT')
        return {'result':'PASS','reason':'STABLE_ROUTE_VERIFIED','child_exit':0}
    row={'result':'HOLD','reason':'EDGE_CHILD_REJECTED','child_exit':rc}
    lines=[x[len(b'EDGE_CUTOVER_FAILURE '):] for x in err.splitlines() if x.startswith(b'EDGE_CUTOVER_FAILURE ')]
    if len(lines)!=1:return row
    try:
        v=parse(lines[0])
        if type(v) is not dict or v.get('schema')!='edge-cutover-failure-v1':return row
        for key,allowed in (('stage',STAGES),('detail',DETAILS),('class',CLASSES),('role',ROLES)):
            if type(v.get(key)) is not str or v[key] not in allowed:return row
        row.update({k:v[k] for k in ('stage','detail','class','role')})
        for key in ('source','predicate_source'):
            if type(v.get(key)) is str and v[key] in FILES:row[key]=v[key]
        for key in ('line','predicate_line'):
            if type(v.get(key)) is int and 0<=v[key]<=100000:row[key]=v[key]
    except (Hold,ValueError,TypeError):pass
    return row
def run():
    need(os.geteuid()==0 and len(sys.argv)==1,'ROOT_ONLY_NO_ARGUMENTS')
    p=APP/'update.lock';fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    try:
        a=check_fd(p,fd,0o600)
        try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise Hold('APP_LOCK_BUSY') from None
        need(check_fd(p,fd,0o600)==a)
        before=snapshot()
        rc,out,err=bounded(['/usr/bin/python3','-I',str(CHILD),'route-status','--request',str(APP/'route-handoff.json')],dict(ENV,DAWN_EDGE_APP_LOCK_FDS=str(fd)),fd)
        need(check_fd(p,fd,0o600)==a and snapshot()==before,'LOCAL_EVIDENCE_CHANGED')
        return result(rc,out,err,before[-1])
    finally:os.close(fd)
def main():
    try:row=run()
    except Hold as exc:row={'result':'DEFER' if exc.reason=='APP_LOCK_BUSY' else 'HOLD','reason':exc.reason}
    except (OSError,ValueError,KeyError,TypeError):row={'result':'HOLD','reason':'LOCAL_EVIDENCE_UNAVAILABLE'}
    except Exception:row={'result':'HOLD','reason':'UNCLASSIFIED_LOCAL_FAILURE'}
    print('TECHSHIFT_ROUTE_DIAGNOSTIC_V1 '+json.dumps(row,sort_keys=True,separators=(',',':')),flush=True)
    return 0 if row['result']=='PASS' else 75 if row['result']=='DEFER' else 1
if __name__=='__main__':sys.exit(main())
