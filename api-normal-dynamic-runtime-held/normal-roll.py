"""Held distinct installed ordinary API controller entry, fixed first target.

No optional authority/feature, no mutable production pointer pull. This
launcher is not commissioned or installed by the current proposal.
"""
import hashlib,json,os,pathlib,re,stat,subprocess,sys,threading,time,types
P=pathlib.Path
ROOT=P('/var/lib/dawn-rollout/api');SOURCE=ROOT/'roll.py';PACKAGE=ROOT/'normal-controller-v5';LEGACY=ROOT/'typed-controller-v1'
READY=False
NORMAL_PACKAGE_SHA='1aaa4910feef4c1fd35e6ee23dc8b8eac7c537fe6310411b6699b27fdcc27f2a'
NORMAL_RECEIPT_SHA='7615df949ace65934c73ebd04540d360097bbc02fc525ab60de8b4611557d760'
NORMAL_SELF_SHA=None
LEGACY_LOADER_SHA='53aef2b6e13b4156fbe57e9062bf0b8c64eb6bf39dd08c36337d4da31944b088'
def need(ok):
    if not ok:raise RuntimeError('API_NORMAL_RUNTIME_HOLD')
def sha(b):return hashlib.sha256(b).hexdigest()
def hx(v):return type(v) is str and re.fullmatch(r'(?!0+$)[a-f0-9]{64}',v) is not None
def trusted_read(path,cap=1048576):
    # Existing verified root-file trust rules, copied in the distinct loader
    # because normal source bytes must be read before any module imports.
    path=P(path);need(path.is_absolute() and path.resolve(strict=True)==path)
    for p in path.parents:
        q=p.lstat();need(stat.S_ISDIR(q.st_mode) and q.st_uid==0 and not q.st_mode&0o022 and not {'system.posix_acl_access','system.posix_acl_default'}&set(os.listxattr(p,follow_symlinks=False)))
    with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:
        a=os.fstat(f.fileno());need(stat.S_ISREG(a.st_mode) and a.st_uid==a.st_gid==0 and a.st_nlink==1 and not a.st_mode&0o022 and 0<a.st_size<=cap and not {'system.posix_acl_access','system.posix_acl_default','security.capability'}&set(os.listxattr(f.fileno())));b=f.read(cap+1);z=os.fstat(f.fileno())
    i=lambda x:(x.st_dev,x.st_ino,x.st_mode,x.st_uid,x.st_gid,x.st_size,x.st_mtime_ns,x.st_ctime_ns,x.st_nlink)
    need(len(b)==a.st_size and i(a)==i(z)==i(path.lstat()));return b
def load(name,path,b):
    need(name not in sys.modules);m=types.ModuleType(name);m.__file__=str(path);sys.modules[name]=m;exec(compile(b,str(path),'exec'),m.__dict__);return m
def load_all():
    need(READY is True and hx(NORMAL_PACKAGE_SHA) and hx(NORMAL_RECEIPT_SHA) and P(__file__).absolute()==SOURCE)
    source=trusted_read(SOURCE);manifest=trusted_read(PACKAGE/'SHA256SUMS');need(sha(manifest)==NORMAL_PACKAGE_SHA)
    pins={}
    for line in manifest.decode('ascii').splitlines():
        digest,name=line.split('  ',1);need(hx(digest) and re.fullmatch(r'[A-Za-z0-9_-]+\.(?:py|json)',name) and name not in pins);pins[name]=digest
    expected={'normal_plan.py','normal_authority.py','normal_receive.py','normal_target.py','normal_builder.py','normal_apply.py','normal_runtime.py','normal-target-receipt.json','normal_stage_recovery.py','normal_edge_current.py','normal_candidate_v5.py','normal_candidate_context.py','normal_candidate_ingress.py','legacy-loader.py','legacy-receive-base.py','legacy-receive-fresh.py','capacity_profile.py','receive_target.py','first_target.py'}
    need(set(pins)==expected and {p.name for p in PACKAGE.iterdir()}==expected|{'SHA256SUMS'})
    files={n:trusted_read(PACKAGE/n) for n in pins};need(all(sha(files[n])==v for n,v in pins.items()) and sha(files['normal-target-receipt.json'])==NORMAL_RECEIPT_SHA and sha(files['legacy-loader.py'])==LEGACY_LOADER_SHA)
    old=load('api_normal_original_loader',PACKAGE/'legacy-loader.py',files['legacy-loader.py'])
    legacy,L,authority,builder,_=old.load_package(LEGACY)
    base=load('api_normal_original_base',PACKAGE/'legacy-receive-base.py',files['legacy-receive-base.py'])
    fresh=load('api_normal_original_fresh',PACKAGE/'legacy-receive-fresh.py',files['legacy-receive-fresh.py'])
    for n in ('capacity_profile','receive_target','first_target','normal_edge_current','normal_plan','normal_authority','normal_target','normal_builder','normal_receive','normal_apply','normal_runtime','normal_stage_recovery','normal_candidate_v5','normal_candidate_context','normal_candidate_ingress'):
        load(n,PACKAGE/(n+'.py'),files[n+'.py'])
    def guard():
        need(trusted_read(SOURCE)==source and trusted_read(PACKAGE/'SHA256SUMS')==manifest and {p.name for p in PACKAGE.iterdir()}==expected|{'SHA256SUMS'} and all(trusted_read(PACKAGE/n)==v for n,v in files.items()))
    guard()
    # Existing root-owned marker independently binds launcher SHA. This is
    # not a self-referential package pin: loader is outside PACKAGE.
    old.NORMAL_PACKAGE_SHA=NORMAL_PACKAGE_SHA;old.NORMAL_RECEIPT_SHA=NORMAL_RECEIPT_SHA;old.NORMAL_SELF_SHA=sha(source)
    return old,legacy,L,authority,base,fresh,files,guard
# Only fixed stages and fixed reasons are emitted. Never include command
# arguments, paths, IDs, exception strings or child output in the journal.
STAGES={
 'BOOTSTRAP':'authenticate installed source and package',
 'APP_LOCKS':'acquire four canonical app locks before any mutation',
 'SOURCE_PROOF':'verify committed source, boot, witness and current Edge',
 'CURRENT_STATE':'read current API state',
 'CURRENT_EDGE_PAIR':'verify current signed Edge pair and selected route',
 'CURRENT_ACTIVE_RETAINED':'verify active and retained role identities and health',
 'CURRENT_MOUNTS':'verify exact normal mounts and no optional enrollment',
 'SIGNED_TARGET':'authenticate fixed signed target and cached role images',
 'STAGE_ADMISSION':'re-prove selection, current rollback anchor and normal profile',
 'PERSIST_STAGE_INTENT':'persist exact inactive-slot intent before replacement',
 'REPLACE_INACTIVE_ROLES':'replace only owned inactive roles; current slot remains active',
 'REMOVE_OWNED_INACTIVE_ROLE':'verify and retire owned inactive role',
 'CREATE_INACTIVE_ROLE':'create exact signed inactive role',
 'VERIFY_INACTIVE_CAPACITY':'verify created roles, mounts and capacity',
 'START_INACTIVE_HTTP':'start inactive HTTP roles only',
 'VERIFY_INACTIVE_HEALTH':'verify signed candidate health and retained rollback',
 'WAIT_SIGNED_HEALTH':'candidate signed health proof not yet verified',
 'PREPARE_HANDOFF':'bind exact current and candidate route request',
 'PERSIST_STAGED_HOLD':'persist staged hold before typed route handoff',
 'ROUTE_HANDOFF':'invoke exact typed Edge route transaction',
 'EDGE_STATUS':'read authoritative pending Edge route status',
 'EDGE_PREPARE':'request typed Edge route preparation',
 'EDGE_COMMIT':'request typed Edge route commit',
 'EDGE_FINALIZE':'request typed Edge route finalization',
 'EDGE_ROLLBACK':'request typed rollback under current recovery evidence',
 'SINGLETON_STOP':'checkpointed singleton stop',
 'SINGLETON_START':'checkpointed singleton start',
 'VERIFY_SELECTED_HEALTH':'verify exact selected role health',
 'FINALIZE_ROLLBACK_ANCHOR':'verify selected target and retained rollback anchor',
 'FINAL_PROOF':'verify durable final state and absent request',
 'RECOVERY':'existing pending request; authenticate and reconcile without replay',
 'STAGE_RECOVERY_PROOF':'verify exact unchanged inactive set before any recovery CAS',
 'STAGE_RECOVERY_CAS':'persist exact recovery ownership journal before inactive effects',
 'STAGE_RECOVERY_DONE':'inactive stage recovery completed',
 'RECOVERED':'typed route recovery finished with verified state',
 'NO_CHANGE':'exact signed target already selected; no mutation',
 'COMPLETE':'normal staged update finalized and verified'}
REASONS=['DYNAMIC_TARGET_RECEIPT','DYNAMIC_TARGET_BIND','DYNAMIC_ADMISSION_CLOCK','DYNAMIC_STATE_CAP','STAGED_STATE_CAP','DYNAMIC_RECOVERY_SOURCE_ONLY','DYNAMIC_RECOVERY_RECEIPT','DYNAMIC_HANDOFF_RECEIPT','DYNAMIC_PACKET','DYNAMIC_EDGE_SOURCE_DRIFT','DYNAMIC_STAGE_SCOPE','DYNAMIC_RECONSTRUCTED_STATE','DYNAMIC_INITIAL_STATE','API_NORMAL_CANDIDATE_TRANSPORT_HOLD','HOLD_API_NORMAL_CANDIDATE_INGRESS_NOT_COMMISSIONED','DYNAMIC_JOURNAL_AMBIGUOUS','DYNAMIC_JOURNAL_MISSING','DYNAMIC_ADMISSION_DRIFT','ACTIVE_ANCHOR_DRIFT', 'ACTIVE_FENCE', 'APPLY_NOT_COMMISSIONED', 'APP_FLOCK_BUSY', 'APP_FLOCK_BUSY_TIMEOUT', 'APP_LOCK_ACQUISITION_CUSTODY', 'APP_LOCK_FENCE', 'APP_LOCK_MISSING', 'APP_LOCK_MODE', 'APP_LOCK_PERMISSION', 'BOUND_LAYOUT', 'BROKER_ID', 'BROKER_PID', 'BROKER_PROCESS', 'BROKER_PROCESS_DRIFT', 'BROKER_ROOT_DRIFT', 'BROKER_UID', 'CAPACITY', 'COMMITTED_NORMAL_PINS', 'CREATED_ID', 'CREATED_ID_REUSE', 'CREATED_NAMES', 'CREATED_PROFILE', 'CREATED_ROLES', 'CREATED_ROW', 'CREATED_SCOPE', 'CREATE_TARGET', 'CURRENT_NORMAL_SOURCE', 'DIAGNOSTIC_STAGE', 'EDGE_INVARIANT_DRIFT', 'EDGE_PAIR_INVALID', 'EDGE_SOCKET_MEMBERS', 'EDGE_SOURCE', 'EDGE_SOURCE_DRIFT', 'ENROLLMENT_READBACK_DRIFT', 'ENROLLMENT_UNKNOWN_OR_ACTIVE', 'EXACT_LEGACY_MOUNTS', 'FINALIZED', 'FINAL_LAYOUT', 'FINAL_OBSERVATION_SHAPE', 'FINAL_PAIR', 'FINAL_READBACK', 'FINAL_STAGE_FENCE', 'INACTIVE_NOT_SELECTED', 'INACTIVE_PREVIOUS', 'INACTIVE_PROCESS_STATE', 'INACTIVE_SELECTION_DRIFT', 'INACTIVE_SIGNED_ORDER', 'INACTIVE_STAGE_INTENT', 'INACTIVE_VERIFY_MODE', 'INCUMBENT_FEATURE_CODE', 'INCUMBENT_NORMAL_COMPOSE', 'INCUMBENT_ONLY_MODE', 'INCUMBENT_PROFILE', 'INCUMBENT_SIGNED_DRIFT', 'INITIAL_PLAN', 'JOBS', 'LATE_OPTIONS', 'LEGACY_LAYOUT', 'LEGACY_OPTION_DRIFT', 'LOCKS', 'MODE', 'MODE_BOUND_PACKET', 'MOUNT_DESTINATION', 'NEW_NAMES', 'NEW_PROFILE', 'NEW_SINGLETON', 'NEW_SINGLETONS', 'NORMAL_BOOT_LOCKS', 'NORMAL_BUILDER_HELD', 'NORMAL_COMMITTED_BYTES', 'NORMAL_COMMITTED_MARKER_CUSTODY', 'NORMAL_COMMITTED_PINS', 'NORMAL_COMMITTED_SCHEMA', 'NORMAL_COMMITTED_SOURCE_IDENTITY', 'NORMAL_COMPLETION_WITNESS', 'NORMAL_COMPLETION_WITNESS_CUSTODY', 'NORMAL_EDGE_SOURCE', 'NORMAL_FINAL_DRIFT', 'NORMAL_FRONT', 'NORMAL_INITIAL_BINDING', 'NORMAL_JOB_ORDER', 'NORMAL_MARKER_MODE', 'NORMAL_OPTIONS', 'NORMAL_PACKAGE_BYTES', 'NORMAL_PACKAGE_CLOSURE', 'NORMAL_PACKAGE_DRIFT', 'NORMAL_PACKAGE_FILE_SET', 'NORMAL_PACKAGE_MEMBER', 'NORMAL_PACKAGE_SHA', 'NORMAL_PACKET', 'NORMAL_PAIR', 'NORMAL_PROFILE', 'NORMAL_RECEIPT', 'NORMAL_SCOPE', 'NORMAL_SOURCE_DRIFT', 'NORMAL_SOURCE_IDENTITY_DRIFT', 'NORMAL_SOURCE_NOT_COMMISSIONED', 'NORMAL_STAGE_HEALTH_HOLD', 'NORMAL_TARGET_BINDING', 'OBSERVATION', 'OLD_SINGLETON', 'OLD_SINGLETONS', 'OPTIONS_CALLBACK', 'OPTIONS_SCOPE', 'OPTIONS_TYPE', 'OPTION_DRIFT', 'OPTION_PAIRS', 'OPTION_SCOPE', 'PACKAGE', 'PAIR', 'PAIR_ID', 'PENDING_SINGLETON_CHECKPOINT', 'POST_CAS_FINAL_FENCE', 'POST_CAS_NEW_SINGLETONS', 'POST_CAS_OLD_SINGLETONS', 'PREEXISTING_HOLD', 'PREFETCH_FINAL_PAIR', 'PREVIOUS_IDS', 'PRE_CAS_FENCE', 'READINESS_NAMESPACE_DRIFT', 'READINESS_NAMESPACE_PRESENT', 'READINESS_NAMESPACE_UNSAFE', 'RECOVERY_ACTIVE', 'RECOVERY_ACTIVE_DRIFT', 'RECOVERY_ACTIVE_JOBS', 'RECOVERY_ALREADY_JOURNALED', 'RECOVERY_CREATED_CLOSURE', 'RECOVERY_CREATED_ID', 'RECOVERY_DRIFT', 'RECOVERY_DUPLICATE_ID', 'RECOVERY_EARLY_START', 'RECOVERY_FOREIGN_ABSENT', 'RECOVERY_FOREIGN_NEW', 'RECOVERY_FOREIGN_OLD', 'RECOVERY_HANDOFF_DRIFT', 'RECOVERY_HANDOFF_JOBS', 'RECOVERY_HANDOFF_MARKER', 'RECOVERY_HANDOFF_ORDER', 'RECOVERY_HANDOFF_READY', 'RECOVERY_HANDOFF_REQUEST', 'RECOVERY_HANDOFF_ROLE', 'RECOVERY_HANDOFF_SCOPE', 'RECOVERY_HANDOFF_SELECTED', 'RECOVERY_HANDOFF_SIGNED_ORDER', 'RECOVERY_HANDOFF_STATE', 'RECOVERY_HANDOFF_TARGET', 'RECOVERY_HANDOFF_TERMINAL', 'RECOVERY_ID_REUSE', 'RECOVERY_INITIAL_STATE', 'RECOVERY_INTENT', 'RECOVERY_INVENTORY_DRIFT', 'RECOVERY_JOURNAL', 'RECOVERY_JOURNAL_ID', 'RECOVERY_JOURNAL_ROLE', 'RECOVERY_LAYOUT_DRIFT', 'RECOVERY_MOUNTS', 'RECOVERY_MOUNT_MISMATCH', 'RECOVERY_MOUNT_SCOPE', 'RECOVERY_MOUNT_SHAPE', 'RECOVERY_NAMED_DRIFT', 'RECOVERY_NAMED_SCOPE', 'RECOVERY_NEW_DRIFT', 'RECOVERY_NEW_PROCESS_POLICY', 'RECOVERY_NEW_PROFILE', 'RECOVERY_NOT_COMMISSIONED', 'RECOVERY_OLD_AUDIENCE', 'RECOVERY_OLD_CARRIER', 'RECOVERY_OLD_COMMAND', 'RECOVERY_OLD_DRIFT', 'RECOVERY_OLD_ID_PRESENT', 'RECOVERY_OLD_IMAGE', 'RECOVERY_OLD_IMAGES', 'RECOVERY_OLD_ORDER', 'RECOVERY_OLD_SIGNATURE', 'RECOVERY_OLD_SIGNED_JSON', 'RECOVERY_OPTION_DRIFT', 'RECOVERY_PROCESS', 'RECOVERY_REMOVE_UNPROVEN', 'RECOVERY_RETAINED', 'RECOVERY_ROUTE', 'RECOVERY_SINGLETON', 'RECOVERY_SOCKET_BASE', 'RECOVERY_SOURCE_BINDING', 'RECOVERY_SOURCE_PACKET', 'RECOVERY_START_UNPROVEN', 'RECOVERY_STOP_UNPROVEN', 'RECOVERY_TARGET', 'REQUEST', 'REQUEST_JOURNAL_PRESENT', 'REQUEST_PARENT', 'REQUEST_PARENT_DRIFT', 'REQUEST_PATH', 'RESERVED_BROKER_SOURCE', 'RESERVED_DESTINATION', 'RESERVED_VAULT', 'RESERVED_VAULT_SOURCE', 'RETAINED_CONFIG', 'RETAINED_ID', 'RETAINED_ID_NOT_ABSENT', 'RETAINED_JOB', 'RETAINED_REQUIRED', 'RETAINED_SINGLETON_STATE', 'RETAINED_STOP', 'ROLE_ID_CONFIG', 'ROLE_ROWS', 'ROLE_SET', 'ROUTE', 'SIGNED_BROKER_LABEL', 'SIGNED_CARRIER_INSPECT', 'SIGNED_CONTAINER_INSPECT_BROKER', 'SIGNED_INCUMBENT', 'SIGNED_JOBS_SHAPE', 'SIGNED_NORMAL_CONTRACT_REQUIRED', 'SIGNED_ROLE_CLOSURE', 'SIGNED_STAGE', 'SIGNED_TARGET', 'SINGLETONS', 'SNAPSHOT', 'SNAPSHOT_DRIFT', 'SNAPSHOT_SHA', 'SOCKET_SCOPE', 'SOURCE', 'SOURCE_COMMIT', 'SOURCE_DRIFT', 'SOURCE_JOURNAL_PRESENT', 'STAGED_READBACK', 'STAGE_BOUND', 'STAGE_DRIFT', 'STAGE_RECOVERY_ACTIVE', 'STAGE_RECOVERY_DRIFT', 'STAGE_RECOVERY_FINAL_DRIFT', 'STAGE_RECOVERY_INTENT', 'STAGE_RECOVERY_JOBS', 'STAGE_RECOVERY_MOUNTS', 'STAGE_RECOVERY_PARTIAL_OR_FOREIGN', 'STAGE_RECOVERY_PRIOR', 'STAGE_RECOVERY_READBACK', 'STAGE_RECOVERY_REPROOF', 'STAGE_RECOVERY_RETAINED', 'STAGE_RECOVERY_ROUTE', 'STAGE_RECOVERY_STATE', 'STAGE_RECOVERY_TARGET', 'STATE', 'STICKY_HOLD', 'TARGET_CLOCK_DRIFT', 'TARGET_MODE', 'TARGET_ORDER', 'TARGET_RECEIPT', 'TARGET_SLOT', 'TMPFS_SCOPE']
DETAIL_ROLES={'public','broker','intake','review','notify','observer','issuer'}
class Progress:
    def __init__(self,mode='normal',clock=time.monotonic,writer=None,heartbeat_seconds=20):
        self.mode=mode;self.clock=clock;self.writer=writer or (lambda s:print(s,file=sys.stderr,flush=True));self.started=clock();self.phase='BOOTSTRAP';self.heartbeat_seconds=heartbeat_seconds;self.mutation_possible=False
    def emit(self,text):
        try:self.writer(text)
        except (OSError,ValueError):pass # journal sink failure never grants or replays work
    def note(self,phase,detail=None):
        if phase not in STAGES:return
        self.phase=phase
        if phase in ('PERSIST_STAGE_INTENT','RECOVERY','STAGE_RECOVERY_CAS','REMOVE_OWNED_INACTIVE_ROLE','CREATE_INACTIVE_ROLE','START_INACTIVE_HTTP','PERSIST_STAGED_HOLD','ROUTE_HANDOFF','EDGE_PREPARE','EDGE_COMMIT','EDGE_ROLLBACK','EDGE_FINALIZE','SINGLETON_STOP','SINGLETON_START'):self.mutation_possible=True
        suffix=''
        if type(detail) is str and detail in DETAIL_ROLES:suffix=' role='+detail
        elif phase=='WAIT_SIGNED_HEALTH' and type(detail) is int and 1<=detail<=12:suffix=' attempt='+str(detail)+'/12'
        self.emit('API_NORMAL_RUNTIME_STAGE '+phase+'; '+STAGES[phase]+suffix)
        if self.mode in ('verbose','debug'):self.emit('API_NORMAL_RUNTIME_PROGRESS elapsed_seconds='+str(max(0,int(self.clock()-self.started))))
    def busy(self,delay,remaining):
        if type(delay) is int and type(remaining) is int and 0<=delay<=remaining<=300:self.emit('API_NORMAL_RUNTIME_WAIT APP_FLOCK_BUSY retry_in_seconds='+str(delay)+' remaining_seconds='+str(remaining)+'; no acquired subset retained')
    def runner(self,*args,**kw):
        # Existing command/timeout/check arguments forwarded byte-for-byte.
        # Only a bounded journal heartbeat is added; no child retry or kill.
        finish=threading.Event();start=self.clock();phase=self.phase
        def heartbeat():
            while not finish.wait(self.heartbeat_seconds):
                self.emit('API_NORMAL_RUNTIME_WAIT '+phase+'; command still running; elapsed_seconds='+str(max(0,int(self.clock()-start))))
        thread=threading.Thread(target=heartbeat,daemon=True)
        try:
            try:thread.start()
            except (RuntimeError,OSError):thread=None
            if self.mode=='debug':
                limit=kw.get('timeout');self.emit('DEBUG API_NORMAL_RUNTIME command_started; timeout_seconds='+str(limit) if type(limit) is int and 0<limit<=3600 else 'DEBUG API_NORMAL_RUNTIME command_started; timeout_unknown')
            return subprocess.run(*args,**kw)
        finally:
            finish.set()
            if thread is not None:thread.join(timeout=1)
            if self.mode=='debug':self.emit('DEBUG API_NORMAL_RUNTIME command_finished; elapsed_seconds='+str(max(0,int(self.clock()-start))))
    def failure(self,failure):
        kinds=(BlockingIOError,PermissionError,FileNotFoundError,subprocess.TimeoutExpired,subprocess.CalledProcessError,RuntimeError,ValueError,TypeError,KeyError,IndexError,AttributeError,OSError)
        kind=next((x.__name__ for x in kinds if isinstance(failure,x)),'UnexpectedError')
        reason={'TimeoutExpired':'SUBPROCESS_TIMEOUT','CalledProcessError':'SUBPROCESS_FAILED','PermissionError':'PERMISSION_DENIED','FileNotFoundError':'REQUIRED_LOCAL_OBJECT_MISSING','BlockingIOError':'CONTENTION_OR_IO_HOLD'}.get(kind,'PROOF_OR_OPERATION_HELD')
        if type(failure) is RuntimeError:
            msg=str(failure);name=msg.removeprefix('API_NORMAL_PLAN_')
            if name in REASONS:reason=name
        if type(failure) is getattr(sys.modules.get('normal_receive'),'AppFlockBudgetExpired',None):reason='APP_FLOCK_BUSY_TIMEOUT'
        if type(failure) is getattr(sys.modules.get('controller'),'Busy',None):reason='EDGE_ROUTE_BUSY'
        if self.mode=='debug':self.emit('DEBUG API_NORMAL_RUNTIME '+kind+'; elapsed_seconds='+str(max(0,int(self.clock()-self.started))))
        disposition='; existing intent or typed recovery may be required; no retry or inferred rollback' if self.mutation_possible else '; no new runtime mutation attempted in this invocation; existing state not asserted'
        return 'HOLD_API_NORMAL_RUNTIME; stage='+self.phase+'; reason='+reason+disposition

def execute(progress=None):
    progress=progress or Progress();progress.note('BOOTSTRAP')
    old,legacy,L,authority_module,base,fresh,files,guard=load_all()
    import normal_authority as A,normal_builder as B,normal_runtime as U,normal_target as T,normal_apply as Q,normal_plan as N,first_target as F,controller as C,capacity_profile as P
    need(U.READY is True and Q.READY is True and B.READY is True and T.READY is True)
    receipt=files['normal-target-receipt.json']
    import normal_receive as W
    progress.note('APP_LOCKS')
    with W.normal_app_locks(L,report_busy=progress.busy,defer_busy_timeout=True) as (fds,fence):
        auth=A.build_authority(authority_module,fence,progress.runner)
        ops=U.NormalOps(fds,fence,auth,old,base,fresh,legacy,progress.runner,progress=progress.note)
        builder=B.NormalBuilder(ops,auth,legacy,receipt,progress.runner);ops.builder=builder
        progress.note('SOURCE_PROOF');guard();ops.verify_normal_committed_source()
        state=ops.read()
        import normal_stage_recovery as J, normal_candidate_ingress as I
        from capacity_profile import canon
        # The exact admitted immutable record is part of the existing
        # state CAS. Never read a moved discovery alias during recovery.
        stage=state.get('stage_intent',{})
        handoff=state.get(J.HANDOFF,{})
        if stage.get('schema')=='api-normal-inactive-stage-v2' or handoff.get('schema')=='api-normal-stage-recovery-handoff-v2':
            need(I.READY is True and not (stage and handoff))
            retained_record=(stage if stage else handoff)['admission']
            receipt=canon(retained_record['candidate']);builder.receipt=receipt
        if J.HANDOFF in state:
            progress.note('RECOVERY');need(J.READY is True);result=J.resume_handoff(ops,receipt);guard()
            return dict(outcome='RECOVERED_TYPED_STAGE_HANDOFF',active=result['active'],hold=result.get('hold') is True)
        if 'stage_intent' in state:
            progress.note('STAGE_RECOVERY_PROOF');result=J.converge(ops,receipt,progress=progress.note);guard()
            return dict(outcome='RECOVERED_AND_UPDATED_PARTIAL_STAGE',active=result['active'])
        # Pending existing typed route recovery: only exact source-bound
        # retained request, signed roles and existing checkpoint implementation.
        if 'route_handoff' in state:
            progress.note('RECOVERY');q=state['route_handoff'];a=auth.signed(q['old'])[0];b=auth.signed(q['new'])[0]
            from route_core_v3 import request as validate_request
            from api_route_authority_v3 import POLICY
            validate_request(q,'prepare',POLICY)
            # Recovery authenticates the exact previously admitted immutable
            # target without treating its historical receipt as fresh
            # authorization for a new stage. Current signed jobs/Edge state
            # and typed checkpoint still govern recovery.
            rv,d,v=T.evidence(receipt,lambda b,s:authority_module.verify_key(authority_module.API_POLICY['key'],b,s),T.strict(receipt)['observed_at'])
            new=q['new']
            need(q['app']=='api' and q['rollback'] is False and all(new[k]==v[k] for k in ('carrier_ref','carrier_config','payload_sha256','revision')) and [b['run'],b['attempt']]==v['order'])
            for role,row in new['roles'].items():
                prefix='broker' if role=='broker' else 'api'
                need(row['manifest']==v[prefix+'_manifest'] and row['config']==v[prefix+'_config'])
            need(L.raw(L.strict(L.read(L.REQUEST)))==L.raw(q))
            guard();result=C.recover(ops,((a['run'],a['attempt']),(b['run'],b['attempt'])));ops.finish_request(q);guard()
            return dict(outcome='RECOVERED_TYPED_ROUTE',active=result['active'])
        initial=ops.observe_normal_pair();layout=N.normal_observation(initial)
        verify=lambda b,s:authority_module.verify_key(authority_module.API_POLICY['key'],b,s)
        order=T.order(initial['state']['order']);target_order=T.order(T.CONTROL_ORDER)
        progress.note('SIGNED_TARGET')
        if I.READY is True:
            # Existing own state, signed active and retained rollback have
            # already passed. No source peer revision is a candidate selector.
            active=initial['active'];doc=auth.signed(active)[0]
            need(T.order((doc['run'],doc['attempt']))==order)
            incumbent={k:active[k] for k in ('carrier_ref','carrier_config','payload_sha256','revision')};incumbent['order']=list(order)
            candidate=I.capture_current(ops,auth,verify,incumbent)
            guard();F.same(initial,ops.observe_normal_pair())
            if candidate['no_change'] is True:
                return dict(outcome='NO_CHANGE_EXACT_SIGNED_CURRENT',active=initial['state']['active'])
            receipt=canon(candidate);builder.receipt=receipt
            target=T.resolve(receipt,order,auth.inspect,verify,ops.checked,lambda:time.time())
            packet={'schema':'api-normal-stage-authority-v1','mode':N.NORMAL,'target':target,'mount_plan_sha256':F.sha(layout),'initial_state_sha256':F.sha(initial['state']),'source':initial['source'],'activation_authorized':False,'publication_authorized':False,'source_controller_applied':False}
            guard();ops.verify_normal_committed_source(packet)
            result=Q.stage_and_promote(packet,ops,builder,C,P.verify_created,receipt=receipt,progress=progress.note);guard()
            return dict(outcome='NORMAL_UPDATE_COMPLETE',active=result['active'])
        if order==target_order:
            _,_,v=T.evidence(receipt,verify,T.strict(receipt)['observed_at'])
            need(initial['active']['carrier_ref']==v['carrier_ref'] and initial['active']['carrier_config']==v['carrier_config'] and initial['active']['revision']==v['revision'])
            need(initial['enrollment']=={'state':'not-commissioned','active_marker':False,'retained_marker':False});guard()
            return dict(outcome='NO_CHANGE_EXACT_PINNED_TARGET',active=initial['state']['active'])
        need(order<target_order)
        target=T.resolve(receipt,order,auth.inspect,verify,ops.checked,lambda:int(time.time()))
        packet={'schema':'api-normal-stage-authority-v1','mode':N.NORMAL,'target':target,'mount_plan_sha256':F.sha(layout),'initial_state_sha256':F.sha(initial['state']),'source':initial['source'],'activation_authorized':False,'publication_authorized':False,'source_controller_applied':False}
        guard();ops.verify_normal_committed_source(packet)
        result=Q.stage_and_promote(packet,ops,builder,C,P.verify_created,receipt=receipt,progress=progress.note);guard()
        return dict(outcome='NORMAL_UPDATE_COMPLETE',active=result['active'])
def ordinary_busy_defer(args,progress,failure):
    # This class can only be emitted by the genuine pre-mutation acquisition
    # retry budget. No substring, generic IO, Edge child, or body exception.
    cls=getattr(sys.modules.get('normal_receive'),'AppFlockBudgetExpired',None)
    return args==('api',) and progress.phase=='APP_LOCKS' and progress.mutation_possible is False and cls is not None and type(failure) is cls

def main():
    if READY is not True:raise SystemExit('HOLD_API_NORMAL_RUNTIME_NOT_COMMISSIONED')
    args=tuple(sys.argv[1:])
    if args not in (('api',),('api','--verbose'),('api','--debug')):raise SystemExit('HOLD_API_NORMAL_RUNTIME; stage=ENTRY; reason=INVALID_FLAGS')
    if os.geteuid()!=0:raise SystemExit('HOLD_API_NORMAL_RUNTIME; stage=ENTRY; reason=ROOT_REQUIRED')
    progress=Progress('debug' if args[-1]=='--debug' else 'verbose' if args[-1]=='--verbose' else 'normal')
    os.umask(0o077);os.environ.clear();os.environ.update(PATH='/usr/sbin:/usr/bin:/sbin:/bin',HOME='/root',LANG='C.UTF-8')
    try:result=execute(progress)
    except Exception as failure:
        if ordinary_busy_defer(args,progress,failure):
            progress.emit('DEFER_API_APP_WRITER_BUSY; wait budget expired; next ordinary timer may retry; no new runtime mutation attempted')
            return
        raise SystemExit(progress.failure(failure)) from None
    # Terminal progress only after execute returned from final lock fence.
    terminal={'NO_CHANGE_EXACT_PINNED_TARGET':'NO_CHANGE','NORMAL_UPDATE_COMPLETE':'COMPLETE','RECOVERED_AND_UPDATED_PARTIAL_STAGE':'COMPLETE','RECOVERED_TYPED_ROUTE':'RECOVERED','RECOVERED_TYPED_STAGE_HANDOFF':'RECOVERED'}
    phase=terminal.get(result['outcome'])
    if phase is not None:progress.note(phase)
    print(json.dumps(result,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False),flush=True)
if __name__=='__main__':main()
