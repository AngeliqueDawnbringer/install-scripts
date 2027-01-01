"""Held actual #116 integration seam. Not an enabled entrypoint."""
from copy import deepcopy
import hashlib,types,subprocess,base64,re,contextlib,errno,time
import controller as EDGE_C
import normal_plan as N
import normal_authority as A
import first_target as F
import receive_target as R
import normal_target as T
READY=True
NORMAL_RECEIPT_SHA='7615df949ace65934c73ebd04540d360097bbc02fc525ab60de8b4611557d760'
NORMAL_COMPOSE_BLOB='688ad30b5f10ac5c61e8ee32315b179fc65e5f781fd0bc2533f7a4308e2f77a9'
NORMAL_TARGET_MODE='normal-upgrade-v1'
CURRENT_STAGE='ENTRY'
STAGES=('ENTRY','PAUSED_SOURCE_AND_LOCKS','EDGE_SOURCE_AND_RETAINED_PAIR','SIGNED_INCUMBENT_AND_NORMAL_MOUNTS','PINNED_NORMAL_TARGET_CACHE','FINAL_READBACK','FINAL_OBSERVATION_CAPTURE','FIRST_OBSERVE_REPROOF','NORMAL_LAYOUT_VALIDATION','NORMAL_LAYOUT_REPROOF','FINAL_EDGE_PAIR','FINAL_TARGET_FRESHNESS','OBSERVE_SOURCE_CUSTODY','OBSERVE_STATE_READ','OBSERVE_ACTIVE_PROOF','OBSERVE_RETAINED_PROOF','OBSERVE_ACTIVE_HEALTH','OBSERVE_SIGNED_ACTIVE_JOBS','OBSERVE_SIGNED_RETAINED_JOBS','OBSERVE_SIGNED_JOB_STATE','OBSERVE_EDGE_VECTOR','OBSERVE_SNAPSHOT_PIN','OBSERVE_ENROLLMENT_NAMESPACE','OBSERVE_ACTIVE_MOUNTS','OBSERVE_RETAINED_MOUNTS','OBSERVE_FINAL_CUSTODY','INITIAL_LAYOUT_VALIDATION')
def stage(value):
    global CURRENT_STAGE
    N.need(value in STAGES,'DIAGNOSTIC_STAGE');CURRENT_STAGE=value
    print('API_NORMAL_RECEIVE_STAGE '+value,flush=True)


def sha(b):return hashlib.sha256(b).hexdigest()

def validate_bound_target(receipt,verified_target,incumbent_order):
    # Future exact normal producer and receipt must be independently pinned;
    # neither current 054.1 nor caller-selected profile can become authority.
    N.need(READY is True and type(NORMAL_RECEIPT_SHA) is str and type(NORMAL_COMPOSE_BLOB) is str,'SIGNED_NORMAL_CONTRACT_REQUIRED')
    N.need(type(receipt) is bytes and sha(receipt)==NORMAL_RECEIPT_SHA and type(verified_target) is dict,'TARGET_RECEIPT')
    N.need(verified_target.get('mode')==NORMAL_TARGET_MODE and verified_target.get('receipt_sha256')==NORMAL_RECEIPT_SHA and verified_target.get('compose_blob')==NORMAL_COMPOSE_BLOB and NORMAL_COMPOSE_BLOB!=R.COMPOSE_BLOB,'TARGET_MODE')
    N.need(verified_target.get('activation_authorized') is False and verified_target.get('publication_authorized') is False and R.order(verified_target['release']['order'])>R.order(incumbent_order),'TARGET_ORDER')
    return deepcopy(verified_target)

def normal_pair_identity(base,adapter,pair):
    # The actual child has independently verified complete signed and actual
    # pair including required socket health on this invocation. Across two
    # separate reads, optional inactive socket leaf membership can change,
    # but no route, role, bind, directory metadata or inode may change.
    N.need(type(pair) in (tuple,list) and len(pair)==3 and EDGE_C.compatible_pair(*pair),'EDGE_PAIR_INVALID')
    value=adapter.strict(base.pair_identity(pair,adapter.raw))
    for role in value[1:]:
        for row in role['mount_metadata'].values():
            N.need(type(row['members']) is list and row['members'] in ([],['http.sock']),'EDGE_SOCKET_MEMBERS')
            row.pop('members')
    return adapter.raw(value)

def normal_readonly_adapters(base,adapter,builder_module,root,run,expected,expected_pair):
    checked_runner=base.read_runner(run,adapter.ENV)
    class ReadOnly:
        def __init__(self,fds,fence,authority):self.fds=fds;self.lock=fence;self.authority=authority
        def fence(self,paths):self.lock(paths)
        def checked(self):self.fence(tuple(map(str,adapter.LOCKS)))
        def read(self):self.checked();return adapter.strict(adapter.read(adapter.STATE))
        def pair(self):
            try:pair=base.pair_read(adapter,root,self.fds,self.lock,run,expected)
            except (subprocess.CalledProcessError,FileNotFoundError):raise RuntimeError('API_NORMAL_PLAN_EDGE_CHILD_READ') from None
            N.need(normal_pair_identity(base,adapter,pair)==expected_pair[0],'EDGE_INVARIANT_DRIFT')
            return pair
        def broker_snapshot(self):self.checked();return self.authority.broker_snapshot()
    return ReadOnly,lambda ops,authority,legacy:builder_module.Builder(ops,authority,legacy,runner=checked_runner)

def same_final(initial,current):
    N.need(type(current) is dict and set(current)==set(initial),'FINAL_OBSERVATION_SHAPE')
    for key in ('state','active','retained','source','snapshot','active_mounts','retained_mounts','selected','active_jobs','retained_jobs','enrollment'):
        N.need(F.raw(initial[key])==F.raw(current[key]),'FINAL_'+key.upper())

def final_reproof(initial,layout,observe):
    # One fresh complete observation under the retained app OFDs. Validate
    # the exact full packet and deterministic layout from the same sample;
    # no extra live sample hides inside a pure layout comparison.
    stage('FINAL_OBSERVATION_CAPTURE');final_obs=observe()
    stage('FIRST_OBSERVE_REPROOF');same_final(initial,final_obs)
    stage('NORMAL_LAYOUT_VALIDATION');final_layout=N.normal_observation(final_obs)
    stage('NORMAL_LAYOUT_REPROOF');N.need(F.raw(layout)==F.raw(final_layout),'FINAL_LAYOUT')

def retained_diagnostic(builder,target,before,selected=None,*,active=False):
    # Preserve the legacy complete immutable carrier search and uniqueness.
    # Only normal read-only caller uses this; never replace the old optional
    # adopter's implementation. All role identity/health/signed checks remain.
    N.need(type(active) is bool,'PAIR')
    side='ACTIVE' if active else 'RETAINED'
    expected=(True,True) if active else (False,False)
    import broker_mounts as B
    from api_route_authority_v3 import API_POLICY
    ignored=(ValueError,TypeError,KeyError,IndexError,RuntimeError)
    operational=(OSError,subprocess.CalledProcessError,subprocess.TimeoutExpired)
    if active:N.need(selected==before.get('active')==target and target in ('blue','green'),'ROUTE')
    else:N.need(selected==before.get('active') and target==before.get('previous') and target!=selected,'INACTIVE_NOT_SELECTED')
    try:ids=builder._named(target)
    except ignored+operational:N.need(False,side+'_NAMED_READ')
    N.need(bool(ids),side+'_NAMES_EMPTY')
    try:
        rows=builder.docker('image','ls','--digests','--no-trunc','--format','{{json .}}',API_POLICY['carrier']).splitlines()
        N.need(0<len(rows)<=128,side+'_CARRIER_LIST');refs=set()
        for line in rows:
            x=builder_strict(line);N.need(x['Repository']==API_POLICY['carrier'],side+'_CARRIER_LIST');d=x['Digest']
            if d=='<none>':continue
            N.need(re.fullmatch('sha256:[a-f0-9]{64}',d),side+'_CARRIER_LIST');refs.add(API_POLICY['carrier']+'@'+d)
    except ignored+operational:N.need(False,side+'_CARRIER_LIST')
    matches=[];reasons=set();matching=0
    for ref in sorted(refs):
        # Legacy reads the actual carrier/label map outside the candidate
        # skip block; failure here is still terminal, not a skipped carrier.
        try:carrier=builder.a.inspect('image',ref);labels=carrier['Config']['Labels']
        except ignored+operational:N.need(False,side+'_CARRIER_INSPECT')
        try:
            body=base64.b64decode(labels['net.dawn.release'],validate=True);doc=builder_strict(body)
            if doc['version']!=before['versions'][target]:continue
        except ignored:continue
        matching+=1
        try:
            roles={r:{'manifest':doc['images'][int(r=='broker')],'config':before['ids'][target][int(r=='broker')],'container_id':ids[r]} for r in B.ROLES}
            proof={'slot':target,'revision':doc['sha'],'carrier_ref':ref,'carrier_config':carrier['Id'],'payload_sha256':sha(body),'roles':roles}
            jobs=(builder.a.signed(proof)[2] if active else builder.a.signed_inactive_observation(proof,before,selected)[2])
            N.need(jobs==expected,'RETAINED_SINGLETON_STATE');matches.append(proof)
        except operational:N.need(False,side+'_MATCHING_IO')
        except ignored as failure:reasons.add(A.retained_reason(failure))
    if len(matches)==1:return matches[0]
    N.need(len(matches)==0,side+'_AMBIGUOUS_MATCH')
    N.need(matching>0,side+'_NO_VERSION_MATCH')
    N.need(len(reasons)==1,side+'_MULTIPLE_REJECTION_REASONS')
    reason=next(iter(reasons))
    N.need(False,side+'_SINGLETON_STATE' if reason=='RETAINED_SINGLETON_STATE' else reason)


def builder_strict(raw):
    # Exact legacy strict JSON parser, not a permissive replacement.
    import runtime_adapter as L
    return L.strict(raw)

def typed_boundary(call,reason,known=()):
    rejected=(RuntimeError,ValueError,TypeError,KeyError,IndexError,OSError,subprocess.CalledProcessError,subprocess.TimeoutExpired)
    try:return call()
    except rejected as failure:
        if type(failure) is RuntimeError and str(failure) in ('API_NORMAL_PLAN_'+name for name in known):raise
        N.need(False,reason)

def app_lock_identity(st):
    # Existing shared lock files are coordination sentinels, not data. A
    # non-owning legacy contender can open w/O_TRUNC before its flock fails,
    # changing size/mtime/ctime on the SAME retained inode. Bind only the
    # exact canonical device/inode/type+mode/owner/group/link count, as the
    # inherited Edge app OFD verifier does; ACL checks remain unchanged.
    return (st.st_dev,st.st_ino,st.st_mode,st.st_uid,st.st_gid,st.st_nlink)

class AppFlockBusy(RuntimeError):pass

@contextlib.contextmanager
def normal_one_lock_attempt(adapter,known,canonical):
    # Existing authenticated ABI1 app lock acquisition, same fixed canonical
    # order, exact custody, no file creation or unlink. Only the flock call
    # may classify EAGAIN/EWOULDBLOCK as real contention.
    with contextlib.ExitStack() as stack:
        rows=[]
        def canonical_paths():
            adapter.need(tuple(map(str,adapter.LOCKS))==canonical)
            for path,expected in known.values():
                adapter.need(app_lock_identity(path.lstat())==expected)
        canonical_paths()
        for p in adapter.LOCKS:
            adapter.dircheck(p.parent);fd=adapter.os.open(p,adapter.os.O_RDWR|adapter.os.O_NOFOLLOW|adapter.os.O_NONBLOCK);stack.callback(adapter.os.close,fd);st=adapter.os.fstat(fd)
            def valid():
                current=adapter.os.fstat(fd)
                adapter.need(adapter.stat.S_ISREG(current.st_mode) and current.st_uid==current.st_gid==0 and adapter.stat.S_IMODE(current.st_mode)==0o600 and current.st_nlink==1 and app_lock_identity(st)==app_lock_identity(current)==app_lock_identity(p.lstat()) and not {'system.posix_acl_access','system.posix_acl_default','security.capability'}&set(adapter.os.listxattr(fd)))
            valid()
            key=str(p);expected=app_lock_identity(st)
            if key in known:adapter.need(known[key][1]==expected)
            else:known[key]=(p,expected)
            canonical_paths()
            try:adapter.fcntl.flock(fd,adapter.fcntl.LOCK_EX|adapter.fcntl.LOCK_NB)
            except BlockingIOError as exc:
                if exc.errno not in (errno.EAGAIN,errno.EWOULDBLOCK):raise
                valid();canonical_paths()
                for oldpath,oldfd,expected in rows:
                    adapter.need(app_lock_identity(adapter.os.fstat(oldfd))==app_lock_identity(oldpath.lstat())==expected and not {'system.posix_acl_access','system.posix_acl_default','security.capability'}&set(adapter.os.listxattr(oldfd)))
                raise AppFlockBusy('APP_FLOCK_BUSY') from None
            rows.append((p,fd,app_lock_identity(st)))
        def fence(paths):
            adapter.need(tuple(map(str,adapter.LOCKS))==tuple(paths))
            for p,fd,expected in rows:adapter.need(app_lock_identity(adapter.os.fstat(fd))==app_lock_identity(p.lstat())==expected and not {'system.posix_acl_access','system.posix_acl_default','security.capability'}&set(adapter.os.listxattr(fd)))
        fence(tuple(map(str,adapter.LOCKS)));yield tuple(fd for _,fd,_ in rows),fence;typed_boundary(lambda:fence(tuple(map(str,adapter.LOCKS))),'APP_LOCK_FENCE')

@contextlib.contextmanager
def normal_app_locks(adapter):
    # One bounded diagnostic invocation: ten-second linear waits, maximum
    # 300s elapsed waiting budget. Failed generator exits its ExitStack
    # before retry/sleep; successful body/exit is never retried.
    start=time.monotonic();delay=10;known={};canonical=tuple(map(str,adapter.LOCKS))
    with contextlib.ExitStack() as stack:
        while True:
            try:held=stack.enter_context(normal_one_lock_attempt(adapter,known,canonical))
            except AppFlockBusy:
                remaining=300-(time.monotonic()-start)
                N.need(remaining>0,'APP_FLOCK_BUSY_TIMEOUT')
                wait=min(delay,remaining)
                print('API_NORMAL_RECEIVE_APP_LOCK_BUSY retry_in_seconds='+str(int(wait))+' remaining_seconds='+str(int(remaining)),flush=True)
                time.sleep(wait)
                N.need(time.monotonic()-start<300,'APP_FLOCK_BUSY_TIMEOUT')
                delay=min(delay+10,300);continue
            except (RuntimeError,ValueError,TypeError,KeyError,IndexError,OSError):N.need(False,'APP_LOCK_ACQUISITION_CUSTODY')
            break
        yield held

def stable_app_lock_identity(st):
    # Coordination-only files: a losing legacy O_TRUNC before flock may
    # change size/mtime/ctime on the SAME retained inode. Data/source/marker
    # identities elsewhere remain the existing complete nine fields.
    return (st.st_dev,st.st_ino,st.st_mode,st.st_uid,st.st_gid,st.st_nlink)

@contextlib.contextmanager
def stable_app_locks(adapter,on_failure=None):
    canonical=tuple(map(str,adapter.LOCKS))
    adapter.need(len(canonical)==4 and len(set(canonical))==4)
    forbidden={'system.posix_acl_access','system.posix_acl_default','security.capability'}
    with contextlib.ExitStack() as stack:
        rows=[]
        def check(path,fd,expected):
            adapter.dircheck(path.parent)
            st=adapter.os.fstat(fd)
            adapter.need(adapter.stat.S_ISREG(st.st_mode) and st.st_uid==st.st_gid==0 and adapter.stat.S_IMODE(st.st_mode)==0o600 and st.st_nlink==1 and stable_app_lock_identity(st)==stable_app_lock_identity(path.lstat())==expected and not forbidden&set(adapter.os.listxattr(fd)))
            adapter.need(stable_app_lock_identity(path.lstat())==expected)
        def fence(paths):
            adapter.need(tuple(map(str,adapter.LOCKS))==canonical==tuple(paths))
            for path,fd,expected in rows:check(path,fd,expected)
        for path in adapter.LOCKS:
            fence(canonical);adapter.dircheck(path.parent)
            fd=adapter.os.open(path,adapter.os.O_RDWR|adapter.os.O_NOFOLLOW|adapter.os.O_NONBLOCK);stack.callback(adapter.os.close,fd)
            expected=stable_app_lock_identity(adapter.os.fstat(fd));check(path,fd,expected)
            adapter.fcntl.flock(fd,adapter.fcntl.LOCK_EX|adapter.fcntl.LOCK_NB)
            check(path,fd,expected);rows.append((path,fd,expected))
        fds=tuple(fd for _,fd,_ in rows);fence(canonical)
        try:
            yield fds,fence
            fence(canonical)
        except BaseException:
            if on_failure is not None:on_failure(fds,fence)
            raise

def normal_check(base,fresh,roll,legacy,adapter,authority_module,builder_module,root,local,adopter,run,clock,package_guard,receipt,*,read_only_retry=False):
    # Only the exact internally authenticated signed normal receipt can enter.
    # This current source is deliberately hard-off; no user-supplied resolver.
    N.need(READY is True and NORMAL_RECEIPT_SHA is not None and type(receipt) is bytes and sha(receipt)==NORMAL_RECEIPT_SHA,'SIGNED_NORMAL_CONTRACT_REQUIRED')
    N.need(adopter.READY is False and roll.READY is True and roll.PACKAGE==adopter.PACKAGE==fresh.PACKAGE,'PACKAGE')
    stage('PAUSED_SOURCE_AND_LOCKS')
    N.need(type(read_only_retry) is bool,'APP_LOCK_MODE')
    with (normal_app_locks(adapter) if read_only_retry else stable_app_locks(adapter)) as (fds,fence):
        return normal_check_locked(base,fresh,roll,legacy,adapter,authority_module,builder_module,root,local,adopter,run,clock,package_guard,receipt,fds,fence,adopter.OLD,lambda:None)

def normal_check_locked(base,fresh,roll,legacy,adapter,authority_module,builder_module,root,local,adopter,run,clock,package_guard,receipt,fds,fence,expected_source_sha,journal_guard,*,incumbent_only=False):
    N.need(READY is True and NORMAL_RECEIPT_SHA is not None and type(receipt) is bytes and sha(receipt)==NORMAL_RECEIPT_SHA,'SIGNED_NORMAL_CONTRACT_REQUIRED')
    N.need(adopter.READY is False and roll.READY is True and roll.PACKAGE==adopter.PACKAGE==fresh.PACKAGE,'PACKAGE')
    N.need(type(incumbent_only) is bool,'INCUMBENT_ONLY_MODE')
    N.need(type(fds) is tuple and len(fds)==4 and len(set(fds))==4,'LOCKS')
    def lock():fence(tuple(map(str,adapter.LOCKS)))
    def custody():lock();adopter.paused(local);package_guard();journal_guard();lock()
    custody();before=local.read(adopter.STATE);old=local.read(adopter.CURRENT)
    N.need(sha(old)==expected_source_sha,'SOURCE')
    local.safe_state(before)
    def source_stable():
        custody();N.need(local.read(adopter.STATE)==before and local.read(adopter.CURRENT)==old and not local.exists(adopter.INTENT) and not local.exists(adopter.COMMITTED),'SOURCE_DRIFT');lock()
    stage('EDGE_SOURCE_AND_RETAINED_PAIR');source_stable();edge=fresh.fresh_edge_identity(adapter);expected=base.source_proof(edge)
    expected_pair=[normal_pair_identity(base,adapter,base.pair_read(adapter,root,fds,fence,run,expected))]
    source_stable()
    safe,sb=normal_readonly_adapters(base,adapter,builder_module,root,run,expected,expected_pair)
    authority=A.build_authority(authority_module,fence,base.read_runner(run,adapter.ENV))
    ops=safe(fds,fence,authority);builder=sb(ops,authority,legacy)
    def observe():
        stage('OBSERVE_SOURCE_CUSTODY');source_stable();N.need(fresh.fresh_edge_identity(adapter)==edge,'EDGE_SOURCE')
        stage('OBSERVE_STATE_READ');s=ops.read();N.need(adapter.raw(s)==adapter.raw(adapter.strict(before)),'STATE')
        stage('OBSERVE_EDGE_VECTOR');vector=ops.pair()[0];N.need(vector['api']==s['active'],'ROUTE')
        stage('OBSERVE_ACTIVE_PROOF');active=retained_diagnostic(builder,s['active'],s,vector['api'],active=True);N.need(active is not None,'PAIR')
        stage('OBSERVE_RETAINED_PROOF');retained=retained_diagnostic(builder,s['previous'],s,vector['api']);N.need(retained is not None,'PAIR')
        stage('OBSERVE_ACTIVE_HEALTH');builder.verify_active(active)
        stage('OBSERVE_SIGNED_ACTIVE_JOBS');active_signed=authority.signed_observation(active);av,_,aj,_=active_signed
        stage('OBSERVE_SIGNED_RETAINED_JOBS');retained_signed=authority.signed_inactive_observation(retained,s,vector['api']);_,_,rj,_=retained_signed
        stage('OBSERVE_SIGNED_JOB_STATE');N.need(aj==(True,True) and rj==(False,False) and R.order([av['run'],av['attempt']])<=R.order(s['order']),'SIGNED_INCUMBENT')
        stage('OBSERVE_SNAPSHOT_PIN');snap=ops.broker_snapshot()
        stage('OBSERVE_ENROLLMENT_NAMESPACE');enrollment=authority.enrollment_observation(active,retained,active_signed,retained_signed)
        def mounts(signed):
            return {role:sorted(row['Mounts'],key=lambda m:m['Destination']) for role,row in signed[1].items()}
        stage('OBSERVE_ACTIVE_MOUNTS');active_mounts=mounts(active_signed)
        stage('OBSERVE_RETAINED_MOUNTS');retained_mounts=mounts(retained_signed)
        value={'state':s,'active':active,'retained':retained,'source':dict(manifest_sha256=expected['manifest_sha256'],marker_sha256=expected['marker_sha256'],water_sha256=expected['water_sha256'],pair_sha256=sha(expected_pair[0]),package_sha256=fresh.PACKAGE),'snapshot':snap,'active_mounts':active_mounts,'retained_mounts':retained_mounts,'selected':vector['api'],'active_jobs':[True,True],'retained_jobs':[False,False],'enrollment':enrollment}
        stage('OBSERVE_FINAL_CUSTODY');source_stable();N.need(fresh.fresh_edge_identity(adapter)==edge,'EDGE_SOURCE_DRIFT');lock();return value
    stage('SIGNED_INCUMBENT_AND_NORMAL_MOUNTS');initial=deepcopy(observe());stage('INITIAL_LAYOUT_VALIDATION');layout=N.normal_observation(initial)
    if incumbent_only:
        # Existing future cache prefetch uses only exact current incumbent
        # and inactive ownership, never target-cache authority or mutation.
        final_reproof(initial,layout,observe);source_stable()
        stage('FINAL_EDGE_PAIR');N.need(fresh.fresh_edge_identity(adapter)==edge and normal_pair_identity(base,adapter,ops.pair())==expected_pair[0],'PREFETCH_FINAL_PAIR');source_stable();lock()
        return {'schema':'api-normal-cache-preflight-v1','mode':N.NORMAL,'initial_state_sha256':F.sha(initial['state']),'incumbent_order':list(R.order(initial['state']['order'])),'mount_plan_sha256':F.sha(layout),'source':initial['source'],'activation_authorized':False,'publication_authorized':False}

    # Exact signer/cache verification is separate and never called for
    # current 054.1. The future pinned resolver must check all seven roles,
    # exact profile/config and normal mode; no pull or caller order.
    prior=[0]
    def checked_clock():
        now=clock();N.need(type(now) is int and 0<now<=2**53-1 and now>=prior[0],'TARGET_CLOCK_DRIFT');prior[0]=now;return now
    def verify_key(b,s):return authority_module.verify_key(authority_module.API_POLICY['key'],b,s)
    def resolve_target():
        source_stable();lock()
        value=validate_bound_target(receipt,T.resolve(receipt,initial['state']['order'],authority.inspect,verify_key,lock,checked_clock),initial['state']['order'])
        lock();source_stable();return value
    stage('PINNED_NORMAL_TARGET_CACHE');target=resolve_target()
    final_reproof(initial,layout,observe);source_stable()
    stage('FINAL_EDGE_PAIR');N.need(fresh.fresh_edge_identity(adapter)==edge and normal_pair_identity(base,adapter,ops.pair())==expected_pair[0],'FINAL_PAIR');source_stable();lock()
    # Exact target/cache may drift during final incumbent and Edge
    # callbacks. Re-resolve after those callbacks under the same OFDs,
    # exact old state and trusted monotonic clock; never credit stale
    # earlier target readback or a receipt that crossed expiry.
    stage('PINNED_NORMAL_TARGET_CACHE');F.same(resolve_target(),target)
    stage('FINAL_TARGET_FRESHNESS');source_stable();lock()
    T.evidence(receipt,verify_key,checked_clock());lock()
    # This source remains uncommissioned; no emitted authority.
    return {'schema':'api-normal-stage-authority-v1','mode':N.NORMAL,'target':target,'mount_plan_sha256':F.sha(layout),'initial_state_sha256':F.sha(initial['state']),'source':initial['source'],'activation_authorized':False,'publication_authorized':False,'source_controller_applied':False}
