"""Held explicit successor entry; not old commission and no role activation."""
import hashlib,json,os,pathlib,re,stat,subprocess,sys,types
P=pathlib.Path
READY=False
SUCCESSOR_SHA='a41b364df80b698f398dd03b1ae758e4a4d2c9815fd7d60994fa79f1ca2c23c5'
OLD_SOURCE_SHA='f7f1495f1e62f7edfd6903509fbd15f45908d5371d27ce5fc3fe5b5e265f1096'
OLD_PACKAGE_SHA='2aa064a40df1182853944b17489fa785969b6cd768c1ac34b33560b52a5dec01'
LEGACY_ADOPTER_SHA='6de945055c7ac3cb9b4a4b1b26b9afdd84e31a787a3fbcc1589b5912a8466671'
LEGACY_ORIGINAL_SHA='8eed80f325aa2820ca51ce5cbb945c1b2aefc44ef6859e5676ff95e38323aeab'
NEW_SOURCE_SHA='6dae4500c44019eac16b6a5b9c23790f2d4f0e3a4ae6ef4864a97672ac9956c2'
NEW_PACKAGE_SHA='1aaa4910feef4c1fd35e6ee23dc8b8eac7c537fe6310411b6699b27fdcc27f2a'
RECOVERY_SHA='9d5ec0b37603902043fb3871335926b944118fb3a404c288fcc5efe6527afe8a'
SOURCE=P('/var/lib/dawn-rollout/api/roll.py')
STAGE='ENTRY'
CURRENT_SUCCESSOR=None
STAGES=('ENTRY_CUSTODY','BUNDLE_CLOSURE','LEGACY_ADOPTER','INSTALLED_SOURCE','INSTALLED_PACKAGE','SUCCESSOR_LOAD','SOURCE_TRANSACTION','COMPLETE')
REASONS=frozenset(['BOOT_LOCK_DRIFT', 'BOUND_LAYOUT', 'BROKER_PID', 'BROKER_UID', 'CREATED_ID', 'CREATED_NAMES', 'CREATED_PROFILE', 'CREATED_ROW', 'CREATED_SCOPE', 'CREATE_TARGET', 'ENROLLMENT_UNKNOWN_OR_ACTIVE', 'EXACT_LEGACY_MOUNTS', 'EXACT_NORMAL_SOURCE_PACKAGE', 'FILE_CUSTODY', 'FILE_DRIFT', 'FINAL_NORMAL_PROOF', 'FINAL_NORMAL_RECEIVE_DRIFT', 'FLOCK_BUSY_TIMEOUT', 'FOREIGN_COMPLETION', 'FOREIGN_INTENT', 'FOREIGN_NORMAL_COMPLETION', 'FOREIGN_NORMAL_INTENT', 'INACTIVE_NOT_SELECTED', 'INACTIVE_PREVIOUS', 'INACTIVE_PROCESS_STATE', 'INACTIVE_SELECTION_DRIFT', 'INACTIVE_STAGE_INTENT', 'INCUMBENT_FEATURE_CODE', 'INCUMBENT_NORMAL_COMPOSE', 'INCUMBENT_PROFILE', 'INCUMBENT_SIGNED_DRIFT', 'INITIAL_STATE', 'INTENT_CLEAR_CUSTODY', 'INTENT_PARENT_DRIFT', 'JOBS', 'JOURNAL_PRESENT', 'LATE_HANDLER', 'LATE_OPTIONS', 'LATE_SOURCE_DRIFT', 'LEGACY_LAYOUT', 'LEGACY_OPTION_DRIFT', 'LEGACY_SOURCE', 'LEGACY_STAGE_COLLISION', 'LEGACY_STAGE_EXISTING_DRIFT', 'LEGACY_STAGE_PACKAGE', 'LEGACY_STAGE_READBACK', 'LEGACY_STAGE_SCOPE', 'LEGACY_STAGE_WRITE', 'LOCKS', 'LOCK_ACQUISITION_CUSTODY', 'LOCK_SCOPE', 'MANIFEST', 'MODE', 'NEW_NAMES', 'NEW_PACKAGE', 'NEW_PACKAGE_DRIFT', 'NEW_PROFILE', 'NEW_SINGLETON', 'NEW_SOURCE', 'NORMAL_ADOPT_NOT_COMMISSIONED', 'NORMAL_BUILDER_HELD', 'NORMAL_COMMIT_DRIFT', 'NORMAL_COMPLETION_CUSTODY', 'NORMAL_COMPLETION_DRIFT', 'NORMAL_INTENT_DRIFT', 'NORMAL_LATE_HOLD', 'NORMAL_LATE_SOURCE', 'NORMAL_LATE_SOURCE_DRIFT', 'NORMAL_MARKER_SCOPE', 'NORMAL_PROFILE', 'NORMAL_RECEIVE_DRIFT', 'NORMAL_REVOKED_READBACK', 'NORMAL_REVOKED_TEMP', 'NORMAL_REVOKE_PARENT', 'NORMAL_SOURCE_STATE_DRIFT', 'NORMAL_STORED_PACKAGE_DRIFT', 'NORMAL_TARGET_BINDING', 'NOT_COMMISSIONED', 'OBSERVATION', 'OLD_BINDING', 'OLD_LOADER_BINDING', 'OLD_PACKAGE', 'OLD_SINGLETON', 'OLD_SOURCE', 'OLD_STATE_PACKAGE_DRIFT', 'OPTIONS_CALLBACK', 'OPTIONS_SCOPE', 'OPTIONS_TYPE', 'OPTION_DRIFT', 'OPTION_PAIRS', 'OPTION_SCOPE', 'PACKAGE_BYTES', 'PACKAGE_CLOSURE', 'PACKAGE_COLLISION', 'PACKAGE_CUSTODY', 'PACKAGE_DRIFT', 'PACKAGE_FILE_SET', 'PACKAGE_MEMBER', 'PACKAGE_PIN', 'PACKAGE_READBACK', 'PACKAGE_SHAPE', 'PACKAGE_WRITE', 'PAIR', 'PAIR_ID', 'PENDING_SINGLETON_CHECKPOINT', 'PHASE_AUTHORITY_DRIFT', 'PREEXISTING_NORMAL_PACKAGE', 'PREFETCH_REPROOF_DRIFT', 'PREINTENT_PACKAGE_BYTES', 'PROBE_BINDING', 'PROBE_FLAGS', 'PROBE_PARTIAL', 'PROBE_SCHEMA', 'READ_ID_SCOPE', 'RECOVERY_ACTIVE', 'RECOVERY_ACTIVE_DRIFT', 'RECOVERY_ACTIVE_JOBS', 'RECOVERY_ALREADY_JOURNALED', 'RECOVERY_CREATED_CLOSURE', 'RECOVERY_CREATED_ID', 'RECOVERY_DRIFT', 'RECOVERY_DUPLICATE_ID', 'RECOVERY_EARLY_START', 'RECOVERY_FOREIGN_ABSENT', 'RECOVERY_FOREIGN_NEW', 'RECOVERY_FOREIGN_OLD', 'RECOVERY_HANDOFF_DRIFT', 'RECOVERY_HANDOFF_JOBS', 'RECOVERY_HANDOFF_MARKER', 'RECOVERY_HANDOFF_ORDER', 'RECOVERY_HANDOFF_READY', 'RECOVERY_HANDOFF_REQUEST', 'RECOVERY_HANDOFF_ROLE', 'RECOVERY_HANDOFF_SCOPE', 'RECOVERY_HANDOFF_SELECTED', 'RECOVERY_HANDOFF_SIGNED_ORDER', 'RECOVERY_HANDOFF_STATE', 'RECOVERY_HANDOFF_TARGET', 'RECOVERY_HANDOFF_TERMINAL', 'RECOVERY_ID_REUSE', 'RECOVERY_INITIAL_STATE', 'RECOVERY_INTENT', 'RECOVERY_INTERFACE', 'RECOVERY_INVENTORY_DRIFT', 'RECOVERY_JOURNAL', 'RECOVERY_JOURNAL_ID', 'RECOVERY_JOURNAL_ROLE', 'RECOVERY_LAYOUT_DRIFT', 'RECOVERY_MODULE_PIN', 'RECOVERY_MOUNTS', 'RECOVERY_MOUNT_MISMATCH', 'RECOVERY_MOUNT_SCOPE', 'RECOVERY_MOUNT_SHAPE', 'RECOVERY_NAMED_DRIFT', 'RECOVERY_NAMED_SCOPE', 'RECOVERY_NEW_DRIFT', 'RECOVERY_NEW_PROCESS_POLICY', 'RECOVERY_NEW_PROFILE', 'RECOVERY_NOT_COMMISSIONED', 'RECOVERY_OLD_AUDIENCE', 'RECOVERY_OLD_CARRIER', 'RECOVERY_OLD_COMMAND', 'RECOVERY_OLD_DRIFT', 'RECOVERY_OLD_ID_PRESENT', 'RECOVERY_OLD_IMAGE', 'RECOVERY_OLD_IMAGES', 'RECOVERY_OLD_ORDER', 'RECOVERY_OLD_SIGNATURE', 'RECOVERY_OLD_SIGNED_JSON', 'RECOVERY_OPTION_DRIFT', 'RECOVERY_PROCESS', 'RECOVERY_REMOVE_UNPROVEN', 'RECOVERY_RETAINED', 'RECOVERY_ROUTE', 'RECOVERY_SINGLETON', 'RECOVERY_SOCKET_BASE', 'RECOVERY_SOURCE_BINDING', 'RECOVERY_SOURCE_PACKET', 'RECOVERY_START_UNPROVEN', 'RECOVERY_STOP_UNPROVEN', 'RECOVERY_TARGET', 'REPLACE_CAS', 'REPLACE_OLD', 'REPLACE_READBACK', 'REPLACE_SCOPE', 'RESERVED_BROKER_SOURCE', 'RESERVED_DESTINATION', 'RESERVED_VAULT', 'RESERVED_VAULT_SOURCE', 'RETAINED_CONFIG', 'RETAINED_ID', 'RETAINED_JOB', 'RETAINED_REQUIRED', 'RETAINED_STOP', 'ROLE_SET', 'ROOT_DRIFT', 'SNAPSHOT', 'SOCKET_SCOPE', 'STAGED_DIRECTORY_DRIFT', 'STAGED_DIRECTORY_IDENTITY', 'STAGED_FILE_IDENTITY', 'STAGED_PACKAGE_ID', 'STAGE_BOUND', 'STAGE_DRIFT', 'STAGE_INTENT', 'STAGE_PROOF', 'STAGE_READBACK_DRIFT', 'STATE', 'STATE_CANONICAL', 'STICKY_HOLD', 'STICKY_RESTORE', 'SUCCESSOR_FINAL', 'SUCCESSOR_FINAL_READBACK', 'SUCCESSOR_INTENT', 'SUCCESSOR_STARTED', 'TARGET', 'TARGET_SLOT', 'TMPFS_SCOPE'])
REASONS=REASONS|frozenset(['ACTIVE_ANCHOR_DRIFT', 'ACTIVE_FENCE', 'APPLY_NOT_COMMISSIONED', 'APP_FLOCK_BUSY', 'APP_FLOCK_BUSY_TIMEOUT', 'APP_LOCK_ACQUISITION_CUSTODY', 'APP_LOCK_FENCE', 'APP_LOCK_MISSING', 'APP_LOCK_MODE', 'APP_LOCK_PERMISSION', 'BOUND_LAYOUT', 'BROKER_ID', 'BROKER_PID', 'BROKER_PROCESS', 'BROKER_PROCESS_DRIFT', 'BROKER_ROOT_DRIFT', 'BROKER_UID', 'CAPACITY', 'COMMITTED_NORMAL_PINS', 'CREATED_ID', 'CREATED_ID_REUSE', 'CREATED_NAMES', 'CREATED_PROFILE', 'CREATED_ROLES', 'CREATED_ROW', 'CREATED_SCOPE', 'CREATE_TARGET', 'CURRENT_NORMAL_SOURCE', 'DIAGNOSTIC_STAGE', 'EDGE_INVARIANT_DRIFT', 'EDGE_PAIR_INVALID', 'EDGE_SOCKET_MEMBERS', 'EDGE_SOURCE', 'EDGE_SOURCE_DRIFT', 'ENROLLMENT_READBACK_DRIFT', 'ENROLLMENT_UNKNOWN_OR_ACTIVE', 'EXACT_LEGACY_MOUNTS', 'FINALIZED', 'FINAL_LAYOUT', 'FINAL_OBSERVATION_SHAPE', 'FINAL_PAIR', 'FINAL_READBACK', 'FINAL_STAGE_FENCE', 'INACTIVE_NOT_SELECTED', 'INACTIVE_PREVIOUS', 'INACTIVE_PROCESS_STATE', 'INACTIVE_SELECTION_DRIFT', 'INACTIVE_SIGNED_ORDER', 'INACTIVE_STAGE_INTENT', 'INACTIVE_VERIFY_MODE', 'INCUMBENT_FEATURE_CODE', 'INCUMBENT_NORMAL_COMPOSE', 'INCUMBENT_ONLY_MODE', 'INCUMBENT_PROFILE', 'INCUMBENT_SIGNED_DRIFT', 'INITIAL_PLAN', 'JOBS', 'LATE_OPTIONS', 'LEGACY_LAYOUT', 'LEGACY_OPTION_DRIFT', 'LOCKS', 'MODE', 'MODE_BOUND_PACKET', 'MOUNT_DESTINATION', 'NEW_NAMES', 'NEW_PROFILE', 'NEW_SINGLETON', 'NEW_SINGLETONS', 'NORMAL_BOOT_LOCKS', 'NORMAL_BUILDER_HELD', 'NORMAL_COMMITTED_BYTES', 'NORMAL_COMMITTED_MARKER_CUSTODY', 'NORMAL_COMMITTED_PINS', 'NORMAL_COMMITTED_SCHEMA', 'NORMAL_COMMITTED_SOURCE_IDENTITY', 'NORMAL_COMPLETION_WITNESS', 'NORMAL_COMPLETION_WITNESS_CUSTODY', 'NORMAL_EDGE_SOURCE', 'NORMAL_FINAL_DRIFT', 'NORMAL_FRONT', 'NORMAL_INITIAL_BINDING', 'NORMAL_JOB_ORDER', 'NORMAL_MARKER_MODE', 'NORMAL_OPTIONS', 'NORMAL_PACKAGE_BYTES', 'NORMAL_PACKAGE_CLOSURE', 'NORMAL_PACKAGE_DRIFT', 'NORMAL_PACKAGE_FILE_SET', 'NORMAL_PACKAGE_MEMBER', 'NORMAL_PACKAGE_SHA', 'NORMAL_PACKET', 'NORMAL_PAIR', 'NORMAL_PROFILE', 'NORMAL_RECEIPT', 'NORMAL_SCOPE', 'NORMAL_SOURCE_DRIFT', 'NORMAL_SOURCE_IDENTITY_DRIFT', 'NORMAL_SOURCE_NOT_COMMISSIONED', 'NORMAL_STAGE_HEALTH_HOLD', 'NORMAL_TARGET_BINDING', 'OBSERVATION', 'OLD_SINGLETON', 'OLD_SINGLETONS', 'OPTIONS_CALLBACK', 'OPTIONS_SCOPE', 'OPTIONS_TYPE', 'OPTION_DRIFT', 'OPTION_PAIRS', 'OPTION_SCOPE', 'PACKAGE', 'PAIR', 'PAIR_ID', 'PENDING_SINGLETON_CHECKPOINT', 'POST_CAS_FINAL_FENCE', 'POST_CAS_NEW_SINGLETONS', 'POST_CAS_OLD_SINGLETONS', 'PREEXISTING_HOLD', 'PREFETCH_FINAL_PAIR', 'PREVIOUS_IDS', 'PRE_CAS_FENCE', 'READINESS_NAMESPACE_DRIFT', 'READINESS_NAMESPACE_PRESENT', 'READINESS_NAMESPACE_UNSAFE', 'RECOVERY_ACTIVE', 'RECOVERY_ACTIVE_DRIFT', 'RECOVERY_ACTIVE_JOBS', 'RECOVERY_ALREADY_JOURNALED', 'RECOVERY_CREATED_CLOSURE', 'RECOVERY_CREATED_ID', 'RECOVERY_DRIFT', 'RECOVERY_DUPLICATE_ID', 'RECOVERY_EARLY_START', 'RECOVERY_FOREIGN_ABSENT', 'RECOVERY_FOREIGN_NEW', 'RECOVERY_FOREIGN_OLD', 'RECOVERY_HANDOFF_DRIFT', 'RECOVERY_HANDOFF_JOBS', 'RECOVERY_HANDOFF_MARKER', 'RECOVERY_HANDOFF_ORDER', 'RECOVERY_HANDOFF_READY', 'RECOVERY_HANDOFF_REQUEST', 'RECOVERY_HANDOFF_ROLE', 'RECOVERY_HANDOFF_SCOPE', 'RECOVERY_HANDOFF_SELECTED', 'RECOVERY_HANDOFF_SIGNED_ORDER', 'RECOVERY_HANDOFF_STATE', 'RECOVERY_HANDOFF_TARGET', 'RECOVERY_HANDOFF_TERMINAL', 'RECOVERY_ID_REUSE', 'RECOVERY_INITIAL_STATE', 'RECOVERY_INTENT', 'RECOVERY_INVENTORY_DRIFT', 'RECOVERY_JOURNAL', 'RECOVERY_JOURNAL_ID', 'RECOVERY_JOURNAL_ROLE', 'RECOVERY_LAYOUT_DRIFT', 'RECOVERY_MOUNTS', 'RECOVERY_MOUNT_MISMATCH', 'RECOVERY_MOUNT_SCOPE', 'RECOVERY_MOUNT_SHAPE', 'RECOVERY_NAMED_DRIFT', 'RECOVERY_NAMED_SCOPE', 'RECOVERY_NEW_DRIFT', 'RECOVERY_NEW_PROCESS_POLICY', 'RECOVERY_NEW_PROFILE', 'RECOVERY_NOT_COMMISSIONED', 'RECOVERY_OLD_AUDIENCE', 'RECOVERY_OLD_CARRIER', 'RECOVERY_OLD_COMMAND', 'RECOVERY_OLD_DRIFT', 'RECOVERY_OLD_ID_PRESENT', 'RECOVERY_OLD_IMAGE', 'RECOVERY_OLD_IMAGES', 'RECOVERY_OLD_ORDER', 'RECOVERY_OLD_SIGNATURE', 'RECOVERY_OLD_SIGNED_JSON', 'RECOVERY_OPTION_DRIFT', 'RECOVERY_PROCESS', 'RECOVERY_REMOVE_UNPROVEN', 'RECOVERY_RETAINED', 'RECOVERY_ROUTE', 'RECOVERY_SINGLETON', 'RECOVERY_SOCKET_BASE', 'RECOVERY_SOURCE_BINDING', 'RECOVERY_SOURCE_PACKET', 'RECOVERY_START_UNPROVEN', 'RECOVERY_STOP_UNPROVEN', 'RECOVERY_TARGET', 'REQUEST', 'REQUEST_JOURNAL_PRESENT', 'REQUEST_PARENT', 'REQUEST_PARENT_DRIFT', 'REQUEST_PATH', 'RESERVED_BROKER_SOURCE', 'RESERVED_DESTINATION', 'RESERVED_VAULT', 'RESERVED_VAULT_SOURCE', 'RETAINED_CONFIG', 'RETAINED_ID', 'RETAINED_ID_NOT_ABSENT', 'RETAINED_JOB', 'RETAINED_REQUIRED', 'RETAINED_SINGLETON_STATE', 'RETAINED_STOP', 'ROLE_ID_CONFIG', 'ROLE_ROWS', 'ROLE_SET', 'ROUTE', 'SIGNED_BROKER_LABEL', 'SIGNED_CARRIER_INSPECT', 'SIGNED_CONTAINER_INSPECT_BROKER', 'SIGNED_INCUMBENT', 'SIGNED_JOBS_SHAPE', 'SIGNED_NORMAL_CONTRACT_REQUIRED', 'SIGNED_ROLE_CLOSURE', 'SIGNED_STAGE', 'SIGNED_TARGET', 'SINGLETONS', 'SNAPSHOT', 'SNAPSHOT_DRIFT', 'SNAPSHOT_SHA', 'SOCKET_SCOPE', 'SOURCE', 'SOURCE_COMMIT', 'SOURCE_DRIFT', 'SOURCE_JOURNAL_PRESENT', 'STAGED_READBACK', 'STAGE_BOUND', 'STAGE_DRIFT', 'STAGE_RECOVERY_ACTIVE', 'STAGE_RECOVERY_DRIFT', 'STAGE_RECOVERY_FINAL_DRIFT', 'STAGE_RECOVERY_INTENT', 'STAGE_RECOVERY_JOBS', 'STAGE_RECOVERY_MOUNTS', 'STAGE_RECOVERY_PARTIAL_OR_FOREIGN', 'STAGE_RECOVERY_PRIOR', 'STAGE_RECOVERY_READBACK', 'STAGE_RECOVERY_REPROOF', 'STAGE_RECOVERY_RETAINED', 'STAGE_RECOVERY_ROUTE', 'STAGE_RECOVERY_STATE', 'STAGE_RECOVERY_TARGET', 'STATE', 'STICKY_HOLD', 'TARGET_CLOCK_DRIFT', 'TARGET_MODE', 'TARGET_ORDER', 'TARGET_RECEIPT', 'TARGET_SLOT', 'TMPFS_SCOPE'])|{'OWN_LOCAL_PAIR','OWN_SIGNED_PAIR','OWN_JOB_ORDER','OWN_OPTIONAL_ABSENCE','OWN_MOUNTS','OWN_STATE_DRIFT','DIAGNOSTIC_STAGE','SETTLED_STATE_REQUIRED','SETTLED_TARGET_ORDER','SETTLED_PACKET','SETTLED_TARGET_REVISION','SETTLED_OLD_PROOF','SETTLED_STATE_DRIFT','SETTLED_INITIAL_DRIFT'}
def stage(value):
 global STAGE
 if value not in STAGES:raise RuntimeError('API_NORMAL_SUCCESSOR_ENTRY_HOLD')
 STAGE=value;print('API_NORMAL_SUCCESSOR_STAGE '+value,flush=True)
SAFE_MODULES=frozenset(('normal-successor-entry.py','normal-successor.py','normal-roll.py','legacy-loader.py','canonical-roll.py','normal_runtime.py','normal_stage_recovery.py','normal_receive.py','normal_target.py','normal_builder.py','normal_authority.py','normal_apply.py','normal_plan.py','runtime_adapter.py','stage_builder.py','signed_authority.py','api-source-adopt.py','adopt-controller.py','legacy-receive-base.py','legacy-receive-fresh.py','first_target.py','capacity_profile.py','broker_mounts.py','controller.py','api_route_contract.py'))
def location(exc):
 # No exception args, frame locals, file paths or source text are emitted.
 # Only exact known module identities and bounded line numbers.
 found=None;tb=exc.__traceback__
 while tb is not None:
  name=P(tb.tb_frame.f_code.co_filename).name;line=tb.tb_lineno
  if name in SAFE_MODULES and type(line) is int and 0<line<=99999:found=name+':'+str(line)
  tb=tb.tb_next
 return '' if found is None else ' where='+found
def failure(exc):
 current=STAGE
 if CURRENT_SUCCESSOR is not None and CURRENT_SUCCESSOR.STAGE in CURRENT_SUCCESSOR.STAGES:current=CURRENT_SUCCESSOR.STAGE
 known={'API_NORMAL_SUCCESSOR_ENTRY_HOLD','API_NORMAL_RUNTIME_HOLD','API_TYPED_RUNTIME_HOLD','API_TYPED_HOLD','API_NORMAL_TARGET_HOLD','API_NORMAL_ADOPTION_HOLD'}
 detail=str(exc)
 if isinstance(exc,RuntimeError) and (detail in known or any(detail==prefix+kind for prefix in ('API_NORMAL_SUCCESSOR_','API_NORMAL_PLAN_','API_NORMAL_ADOPT_') for kind in REASONS)):
  reason=detail
 else:
  reason={FileNotFoundError:'FILE_MISSING',PermissionError:'PERMISSION',OSError:'OS_ERROR',TimeoutError:'TIMEOUT',subprocess.TimeoutExpired:'COMMAND_TIMEOUT',subprocess.CalledProcessError:'COMMAND_FAILED',ValueError:'VALUE_ERROR',TypeError:'TYPE_ERROR',KeyError:'KEY_ERROR',AttributeError:'ATTRIBUTE_ERROR',RuntimeError:'PROOF_HOLD'}.get(type(exc),'UNKNOWN')
 return 'HOLD_API_NORMAL_SUCCESSOR; stage='+current+' reason='+reason+location(exc)+'; local source/proof custody required; no role or timer action'
def need(ok):
 if not ok:raise RuntimeError('API_NORMAL_SUCCESSOR_ENTRY_HOLD')
def sha(b):return hashlib.sha256(b).hexdigest()
def hx(v):return type(v) is str and re.fullmatch(r'(?!0+$)[a-f0-9]{64}',v) is not None
def ident(s):return (s.st_dev,s.st_ino,s.st_mode,s.st_uid,s.st_gid,s.st_nlink,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
def trusted_read(path,cap=262144):
 path=P(path);need(path.is_absolute() and path.resolve(strict=True)==path)
 for q in path.parents:
  st=q.lstat();need(stat.S_ISDIR(st.st_mode) and st.st_uid==0 and not st.st_mode&0o022 and not {'system.posix_acl_access','system.posix_acl_default'}&set(os.listxattr(q,follow_symlinks=False)))
 with os.fdopen(os.open(path,os.O_NOFOLLOW|os.O_NONBLOCK|os.O_RDONLY),'rb') as f:
  a=os.fstat(f.fileno());need(stat.S_ISREG(a.st_mode) and a.st_uid==a.st_gid==0 and a.st_nlink==1 and not a.st_mode&0o022 and not {'system.posix_acl_access','system.posix_acl_default','security.capability'}&set(os.listxattr(f.fileno())) and 0<a.st_size<=cap)
  b=f.read(cap+1);z=os.fstat(f.fileno())
 need(len(b)==a.st_size and ident(a)==ident(z)==ident(path.lstat()));return b
def load(name,path,b):
 need(name not in sys.modules);m=types.ModuleType(name);m.__file__=str(path);sys.modules[name]=m;exec(compile(b,str(path),'exec'),m.__dict__);return m
def pinned(path,pin):
 b=trusted_read(path);need(sha(b)==pin);return b
def installed_package(wrapper):
 # Exact canonical renderer reads sys.argv[1] at import, not main().
 # The successor's own options must never become its application role.
 saved=sys.argv
 try:
  sys.argv=[str(SOURCE),'api']
  loaded=wrapper.load_all()
 finally:sys.argv=saved
 need(type(loaded) is tuple and len(loaded)==8 and loaded[1].role=='api')
 return loaded
def run():
 global CURRENT_SUCCESSOR
 stage('ENTRY_CUSTODY');need(READY is True and all(hx(x) for x in (SUCCESSOR_SHA,NEW_SOURCE_SHA,NEW_PACKAGE_SHA,RECOVERY_SHA)))
 need('SELF_RAW' in globals() and 'SELF_SHA' in globals() and sha(SELF_RAW)==SELF_SHA and os.geteuid()==0)
 folder=P(__file__).absolute().parent;root=folder.parent
 need(folder.name=='normal-dynamic-successor' and root.parent==P('/root') and root.name.startswith('.dawn-route-app.') and root.resolve(strict=True)==root and stat.S_IMODE(root.lstat().st_mode)==0o700 and root.lstat().st_uid==0)
 expected={'normal-successor-entry.py','normal-successor.py','normal-roll.py','normal-controller-v5'}
 need(folder.resolve(strict=True)==folder and stat.S_IMODE(folder.lstat().st_mode)==0o700 and folder.lstat().st_uid==0 and {p.name for p in folder.iterdir()}==expected)
 stage('BUNDLE_CLOSURE');sraw=pinned(folder/'normal-successor.py',SUCCESSOR_SHA);new_source=pinned(folder/'normal-roll.py',NEW_SOURCE_SHA)
 package_path=folder/'normal-controller-v5'
 manifest=pinned(package_path/'SHA256SUMS',NEW_PACKAGE_SHA);pins={}
 for line in manifest.decode('ascii').splitlines():
  digest,name=line.split('  ',1);need(hx(digest) and re.fullmatch(r'[A-Za-z0-9_-]+\.(?:py|json)',name) and name not in pins);pins[name]=digest
 need(package_path.resolve(strict=True)==package_path and stat.S_IMODE(package_path.lstat().st_mode)==0o700 and package_path.lstat().st_uid==0 and {p.name for p in package_path.iterdir()}==set(pins)|{'SHA256SUMS'})
 new_data={name:pinned(package_path/name,digest) for name,digest in pins.items()};new_data['SHA256SUMS']=manifest
 need(sha(new_data['normal_stage_recovery.py'])==RECOVERY_SHA)
 # Signed original legacy adopter provides exact root-owned Local, pause
 # predicate and exclusive package rename only; never call old commission.
 stage('LEGACY_ADOPTER');legacy_path=root/'api-source-adopt.py';legacy_raw=pinned(legacy_path,LEGACY_ADOPTER_SHA)
 original_path=root/'adopt-controller.py';original_raw=pinned(original_path,LEGACY_ORIGINAL_SHA)
 adopter=load('api_successor_legacy_adopter',legacy_path,legacy_raw);need(adopter.READY is False)
 original=adopter.original(original_path);local=original.Local();local.safe_state=original.safe_state
 # Load exact installed previously commissioned normal source/library,
 # NOT new runtime entry or any legacy mutable fetch path.
 stage('INSTALLED_SOURCE');old_raw=pinned(SOURCE,OLD_SOURCE_SHA);wrapper=load('api_successor_old_installed',SOURCE,old_raw)
 need(wrapper.READY is True and wrapper.NORMAL_PACKAGE_SHA==OLD_PACKAGE_SHA and wrapper.PACKAGE==SOURCE.parent/'normal-controller-v4')
 stage('INSTALLED_PACKAGE');old,legacy,L,authority_module,base,fresh,files,old_guard=installed_package(wrapper)
 import normal_authority as A,normal_builder as B,normal_runtime as U,first_target as F,normal_target as T
 stage('SUCCESSOR_LOAD');successor=load('api_normal_successor_fixed',folder/'normal-successor.py',sraw)
 CURRENT_SUCCESSOR=successor
 need(successor.READY is True and (successor.NEW_SOURCE_SHA,successor.NEW_PACKAGE_SHA,successor.RECOVERY_SHA)==(NEW_SOURCE_SHA,NEW_PACKAGE_SHA,RECOVERY_SHA))
 def fixed_bundle():
  need({p.name for p in folder.iterdir()}==expected and trusted_read(folder/'normal-successor-entry.py')==SELF_RAW and pinned(folder/'normal-successor.py',SUCCESSOR_SHA)==sraw and pinned(folder/'normal-roll.py',NEW_SOURCE_SHA)==new_source and pinned(package_path/'SHA256SUMS',NEW_PACKAGE_SHA)==manifest)
  need({p.name for p in package_path.iterdir()}==set(new_data) and all(trusted_read(package_path/name)==b for name,b in new_data.items()) and pinned(legacy_path,LEGACY_ADOPTER_SHA)==legacy_raw and pinned(original_path,LEGACY_ORIGINAL_SHA)==original_raw)
 fixed_bundle()
 # Repeated package fence is separate from semantic admission. Successor
 # late recovery intentionally uses original lock/source custody instead.
 def ops_factory(fds,fence):
  fence(tuple(map(str,L.LOCKS)));fixed_bundle();old_guard()
  checked=base.read_runner(subprocess.run,L.ENV)
  auth=A.build_authority(authority_module,fence,checked)
  ops=U.NormalOps(fds,fence,auth,old,base,fresh,legacy,checked)
  builder=B.NormalBuilder(ops,auth,legacy,files['normal-target-receipt.json'],checked);ops.builder=builder
  return ops
 # Source transaction owns the exact four OFDs under bounded genuine-busy acquisition.
 # No timer, role, request, route, state, registry or fetch is performed.
 stage('SOURCE_TRANSACTION');result=successor.commission(local,adopter,old,L,ops_factory,new_source,new_data,F,T,fixed_bundle)
 need(type(result) is dict and result.get('source_applied') is True and all(result.get(k) is False for k in ('activation_authorized','publication_authorized','timer_started','edge_pair_verified','route_selection_asserted')))
 stage('COMPLETE');return result
def main():
 if READY is not True:raise SystemExit('HOLD_API_NORMAL_SUCCESSOR_NOT_COMMISSIONED')
 need(sys.argv[1:] in ([],['--debug'],['--verbose']))
 os.umask(0o077);os.environ.clear();os.environ.update(PATH='/usr/sbin:/usr/bin:/sbin:/bin',HOME='/root',LANG='C.UTF-8')
 print(json.dumps(run(),sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False),flush=True)
if __name__=='__main__':
 try:main()
 except Exception as exc:raise SystemExit(failure(exc)) from None
