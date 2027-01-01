import base64,re,subprocess
"""Held actual #116 integration seam. Not an enabled entrypoint."""
from copy import deepcopy
import hashlib
import normal_plan as N
import normal_authority as A
import first_target as F
import receive_target as R
import normal_target as T
READY=False
NORMAL_RECEIPT_SHA='7615df949ace65934c73ebd04540d360097bbc02fc525ab60de8b4611557d760'
NORMAL_COMPOSE_BLOB='688ad30b5f10ac5c61e8ee32315b179fc65e5f781fd0bc2533f7a4308e2f77a9'
NORMAL_TARGET_MODE='normal-upgrade-v1'
CURRENT_STAGE='ENTRY'
STAGES=('ENTRY','PAUSED_SOURCE_AND_LOCKS','EDGE_SOURCE_AND_RETAINED_PAIR','SIGNED_INCUMBENT_AND_NORMAL_MOUNTS','PINNED_NORMAL_TARGET_CACHE','FINAL_READBACK')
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

def retained_diagnostic(builder,target,before,selected=None):
    # Preserve the legacy complete immutable carrier search and uniqueness.
    # Only normal read-only caller uses this; never replace the old optional
    # adopter's implementation. All role identity/health/signed checks remain.
    import broker_mounts as B
    from api_route_authority_v3 import API_POLICY
    ignored=(ValueError,TypeError,KeyError,IndexError,RuntimeError)
    operational=(OSError,subprocess.CalledProcessError,subprocess.TimeoutExpired)
    N.need(selected==before.get('active') and target==before.get('previous') and target!=selected,'INACTIVE_NOT_SELECTED')
    try:ids=builder._named(target)
    except ignored+operational:N.need(False,'RETAINED_NAMED_READ')
    N.need(bool(ids),'RETAINED_NAMES_EMPTY')
    try:
        rows=builder.docker('image','ls','--digests','--no-trunc','--format','{{json .}}',API_POLICY['carrier']).splitlines()
        N.need(0<len(rows)<=128,'RETAINED_CARRIER_LIST');refs=set()
        for line in rows:
            x=builder_strict(line);N.need(x['Repository']==API_POLICY['carrier'],'RETAINED_CARRIER_LIST');d=x['Digest']
            if d=='<none>':continue
            N.need(re.fullmatch('sha256:[a-f0-9]{64}',d),'RETAINED_CARRIER_LIST');refs.add(API_POLICY['carrier']+'@'+d)
    except ignored+operational:N.need(False,'RETAINED_CARRIER_LIST')
    matches=[];reasons=set();matching=0
    for ref in sorted(refs):
        # Legacy reads the actual carrier/label map outside the candidate
        # skip block; failure here is still terminal, not a skipped carrier.
        try:carrier=builder.a.inspect('image',ref);labels=carrier['Config']['Labels']
        except ignored+operational:N.need(False,'RETAINED_CARRIER_INSPECT')
        try:
            body=base64.b64decode(labels['net.dawn.release'],validate=True);doc=builder_strict(body)
            if doc['version']!=before['versions'][target]:continue
        except ignored:continue
        matching+=1
        try:
            roles={r:{'manifest':doc['images'][int(r=='broker')],'config':before['ids'][target][int(r=='broker')],'container_id':ids[r]} for r in B.ROLES}
            proof={'slot':target,'revision':doc['sha'],'carrier_ref':ref,'carrier_config':carrier['Id'],'payload_sha256':sha(body),'roles':roles}
            _,_,jobs,_=builder.a.signed_inactive_observation(proof,before,selected);N.need(jobs==(False,False),'RETAINED_SINGLETON_STATE');matches.append(proof)
        except operational:N.need(False,'RETAINED_MATCHING_IO')
        except ignored as failure:reasons.add(A.retained_reason(failure))
    if len(matches)==1:return matches[0]
    N.need(len(matches)==0,'RETAINED_AMBIGUOUS_MATCH')
    N.need(matching>0,'RETAINED_NO_VERSION_MATCH')
    N.need(len(reasons)==1,'RETAINED_MULTIPLE_REJECTION_REASONS')
    N.need(False,next(iter(reasons)))


def builder_strict(raw):
    # Exact legacy strict JSON parser, not a permissive replacement.
    import runtime_adapter as L
    return L.strict(raw)

def normal_check(base,fresh,roll,legacy,adapter,authority_module,builder_module,root,local,adopter,run,clock,package_guard,receipt):
    # Only the exact internally authenticated signed normal receipt can enter.
    # This current source is deliberately hard-off; no user-supplied resolver.
    N.need(READY is True and NORMAL_RECEIPT_SHA is not None and type(receipt) is bytes and sha(receipt)==NORMAL_RECEIPT_SHA,'SIGNED_NORMAL_CONTRACT_REQUIRED')
    N.need(adopter.READY is False and roll.READY is True and roll.PACKAGE==adopter.PACKAGE==fresh.PACKAGE,'PACKAGE')
    stage('PAUSED_SOURCE_AND_LOCKS')
    with adapter.held_app_locks() as (fds,fence):
        return normal_check_locked(base,fresh,roll,legacy,adapter,authority_module,builder_module,root,local,adopter,run,clock,package_guard,receipt,fds,fence,adopter.OLD,lambda:None)

def normal_check_locked(base,fresh,roll,legacy,adapter,authority_module,builder_module,root,local,adopter,run,clock,package_guard,receipt,fds,fence,expected_source_sha,journal_guard):
    N.need(READY is True and NORMAL_RECEIPT_SHA is not None and type(receipt) is bytes and sha(receipt)==NORMAL_RECEIPT_SHA,'SIGNED_NORMAL_CONTRACT_REQUIRED')
    N.need(adopter.READY is False and roll.READY is True and roll.PACKAGE==adopter.PACKAGE==fresh.PACKAGE,'PACKAGE')
    N.need(type(fds) is tuple and len(fds)==4 and len(set(fds))==4,'LOCKS')
    def lock():fence(tuple(map(str,adapter.LOCKS)))
    def custody():lock();adopter.paused(local);package_guard();journal_guard();lock()
    custody();before=local.read(adopter.STATE);old=local.read(adopter.CURRENT)
    N.need(sha(old)==expected_source_sha,'SOURCE')
    local.safe_state(before)
    def source_stable():
        custody();N.need(local.read(adopter.STATE)==before and local.read(adopter.CURRENT)==old and not local.exists(adopter.INTENT) and not local.exists(adopter.COMMITTED),'SOURCE_DRIFT');lock()
    stage('EDGE_SOURCE_AND_RETAINED_PAIR');source_stable();edge=fresh.fresh_edge_identity(adapter);expected=base.source_proof(edge)
    expected_pair=[base.pair_identity(base.pair_read(adapter,root,fds,fence,run,expected),adapter.raw)]
    source_stable()
    safe,_,sb=base.readonly_adapters(adapter,authority_module,builder_module,root,run,expected,expected_pair)
    authority=A.build_authority(authority_module,fence,base.read_runner(run,adapter.ENV))
    ops=safe.LocalOps(fds,fence,authority);builder=sb.Builder(ops,authority,legacy)
    def observe():
        source_stable();N.need(fresh.fresh_edge_identity(adapter)==edge,'EDGE_SOURCE')
        s=ops.read();N.need(adapter.raw(s)==adapter.raw(adapter.strict(before)),'STATE')
        vector=ops.pair()[0];N.need(vector['api']==s['active'],'ROUTE')
        active=builder.retained(s['active'],s,active=True);retained=retained_diagnostic(builder,s['previous'],s,vector['api'])
        N.need(active is not None and retained is not None,'PAIR')
        builder.verify_active(active);act=authority.signed_observation(active);ina=authority.signed_inactive_observation(retained,s,vector['api']);av,_,aj,_=act;_,_,rj,_=ina
        N.need(aj==(True,True) and rj==(False,False) and R.order([av['run'],av['attempt']])<=R.order(s['order']),'SIGNED_INCUMBENT')
        snap=ops.broker_snapshot();enrollment=authority.enrollment_observation(active,retained,act,ina)
        def mounts(signed):
            return {role:sorted(row['Mounts'],key=lambda m:m['Destination']) for role,row in signed[1].items()}
        value={'state':s,'active':active,'retained':retained,'source':dict(manifest_sha256=expected['manifest_sha256'],marker_sha256=expected['marker_sha256'],water_sha256=expected['water_sha256'],pair_sha256=sha(expected_pair[0]),package_sha256=fresh.PACKAGE),'snapshot':snap,'active_mounts':mounts(act),'retained_mounts':mounts(ina),'selected':vector['api'],'active_jobs':[True,True],'retained_jobs':[False,False],'enrollment':enrollment}
        source_stable();N.need(fresh.fresh_edge_identity(adapter)==edge,'EDGE_SOURCE_DRIFT');lock();return value
    stage('SIGNED_INCUMBENT_AND_NORMAL_MOUNTS');initial=deepcopy(observe());layout=N.normal_observation(initial)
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
    stage('FINAL_READBACK');final=observe();F.same(initial,final);F.same(layout,N.normal_observation(final));source_stable()
    N.need(fresh.fresh_edge_identity(adapter)==edge and base.pair_identity(ops.pair(),adapter.raw)==expected_pair[0],'FINAL_PAIR');source_stable();lock()
    # Exact target/cache may drift during final incumbent and Edge
    # callbacks. Re-resolve after those callbacks under the same OFDs,
    # exact old state and trusted monotonic clock; never credit stale
    # earlier target readback or a receipt that crossed expiry.
    stage('PINNED_NORMAL_TARGET_CACHE');F.same(resolve_target(),target)
    stage('FINAL_READBACK');source_stable();lock()
    T.evidence(receipt,verify_key,checked_clock());lock()
    # This source remains uncommissioned; no emitted authority.
    return {'schema':'api-normal-stage-authority-v1','mode':N.NORMAL,'target':target,'mount_plan_sha256':F.sha(layout),'initial_state_sha256':F.sha(initial['state']),'source':initial['source'],'activation_authorized':False,'publication_authorized':False,'source_controller_applied':False}
