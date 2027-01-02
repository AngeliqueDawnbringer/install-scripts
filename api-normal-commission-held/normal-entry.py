"""Held normal-only authenticated read-only installer entry. No apply execution."""
import hashlib,json,os,pathlib,re,stat,subprocess,sys,time,types
P=pathlib.Path
READY=True
NORMAL_RECEIPT_SHA='7615df949ace65934c73ebd04540d360097bbc02fc525ab60de8b4611557d760'
BASE_CHECK_SHA='5a58d4303b743dde88211e21c6e36a9688498d26de210f804eb85f7730edfa46'
FRESH_CHECK_SHA='b9aa7022112a75fdc48c77ea1458a3bab5858cf0ae517df604bbe19d7409d329'
MEMBERS={'capacity_profile.py':'8f79734136e428611dea7e92f0b5998d43135281b45fe0699a0f5356fbc8c983','receive_target.py':'0c32d9279d9ffa021cf8ba975cb1056fd9c32d13aebbfb31458183432e8be6bb','first_target.py':'3f913c447f37a8391adf4220a73eea62f2211ae488f3b406c1c8af9c8ac36069','receipt.json':'7a47d52e704716c397eb03098c9ec407e2442dec8fd0fa1dfd72eb7e88c16e1c'}
def need(ok):
 if not ok:raise RuntimeError('HOLD_API_FRESH_RECEIVE')
def sha(b):return hashlib.sha256(b).hexdigest()
def load(name,path,b):
 need(name not in sys.modules);m=types.ModuleType(name);m.__file__=str(path);sys.modules[name]=m;exec(compile(b,str(path),'exec'),m.__dict__);return m
NORMAL_MEMBERS={'capacity_profile.py': '8f79734136e428611dea7e92f0b5998d43135281b45fe0699a0f5356fbc8c983', 'first_target.py': '3f913c447f37a8391adf4220a73eea62f2211ae488f3b406c1c8af9c8ac36069', 'legacy-loader.py': '53aef2b6e13b4156fbe57e9062bf0b8c64eb6bf39dd08c36337d4da31944b088', 'legacy-receive-base.py': '5a58d4303b743dde88211e21c6e36a9688498d26de210f804eb85f7730edfa46', 'legacy-receive-fresh.py': 'b9aa7022112a75fdc48c77ea1458a3bab5858cf0ae517df604bbe19d7409d329', 'normal-target-receipt.json': '7615df949ace65934c73ebd04540d360097bbc02fc525ab60de8b4611557d760', 'normal_apply.py': 'c2ff2e30cfe9359a41f433c94d46802fc5e3c44f65c65af0bf4ada6e202f7e1f', 'normal_authority.py': 'ab71c9c26dfbb7976d296781b9391d4fc2428c9713f5235b797ac478912a224d', 'normal_builder.py': 'f67fd064329334b65fa89cc66a42740ecc78117f92daf177d3790d914cfd0206', 'normal_plan.py': '2d90ba3dd19aa379fb4888032fa7bf343487927f97f8056b8b241ee0d6fa9f98', 'normal_receive.py': 'b4cabf8906c039e52d0967656645512817cd9a2586bb4fb831ccf1bfbc7bdd2e', 'normal_runtime.py': 'c263424a0e634a83d944ff1e7a1f3085e7acc3802a3c3f3cd528291e78fc58ac', 'normal_target.py': '9817d416aa992b5e1d2391e05eb3af139b0fc88c41e7d448468bceba63bb1bce', 'receive_target.py': '0c32d9279d9ffa021cf8ba975cb1056fd9c32d13aebbfb31458183432e8be6bb'}
NORMAL_PACKAGE_SHA='a02cd7d0bc72b281dc8502286fe49776622e91dd3d3ed6d163b00400e5772735'
NORMAL_SOURCE_SHA='03115e106e1990b07eee1c67721ff74d3a8899c90565f45479f616a6b3e0c52e'
NORMAL_ADOPT_SHA='d5c7bc65ae041f555fb6c00fdddfc6423f77e8f5f47b5dcb7ffdddcf3bf79230'
ADOPT_READY=False
NORMAL_PREFETCH_SHA='1db4fd919db499c84c45de34f1d3ff6db54572df2f2e704d5a9afcb45a5ae7ff'
CURRENT_STAGE='ENTRY'
STAGE_CATEGORIES={'ENTRY': 'ENTRY_AUTH', 'FIXED_PACKAGE_CUSTODY': 'PACKAGE_CUSTODY', 'VERIFIED_LOCAL_SOURCE_AND_TARGET': 'PACKAGE_TARGET_BINDING', 'PAUSED_SOURCE_AND_LOCKS': 'PAUSED_SOURCE_OR_LOCKS', 'EDGE_SOURCE_AND_RETAINED_PAIR': 'EDGE_SOURCE_OR_RETAINED_PAIR', 'SIGNED_INCUMBENT_AND_NORMAL_MOUNTS': 'SIGNED_INCUMBENT_OR_MOUNTS', 'PINNED_NORMAL_TARGET_CACHE': 'TARGET_CACHE_OR_AUTH', 'FINAL_READBACK': 'FINAL_READBACK_DRIFT', 'FINAL_OBSERVATION_CAPTURE': 'FINAL_OBSERVATION_CAPTURE', 'FIRST_OBSERVE_REPROOF': 'FIRST_OBSERVE_REPROOF', 'NORMAL_LAYOUT_VALIDATION': 'NORMAL_LAYOUT_VALIDATION', 'NORMAL_LAYOUT_REPROOF': 'NORMAL_LAYOUT_REPROOF', 'FINAL_EDGE_PAIR': 'FINAL_EDGE_PAIR', 'FINAL_TARGET_FRESHNESS': 'FINAL_TARGET_FRESHNESS', 'OBSERVE_SOURCE_CUSTODY': 'OBSERVE_SOURCE_CUSTODY', 'OBSERVE_STATE_READ': 'OBSERVE_STATE_READ', 'OBSERVE_ACTIVE_PROOF': 'OBSERVE_ACTIVE_PROOF', 'OBSERVE_RETAINED_PROOF': 'OBSERVE_RETAINED_PROOF', 'OBSERVE_ACTIVE_HEALTH': 'OBSERVE_ACTIVE_HEALTH', 'OBSERVE_SIGNED_ACTIVE_JOBS': 'OBSERVE_SIGNED_ACTIVE_JOBS', 'OBSERVE_SIGNED_RETAINED_JOBS': 'OBSERVE_SIGNED_RETAINED_JOBS', 'OBSERVE_SIGNED_JOB_STATE': 'OBSERVE_SIGNED_JOB_STATE', 'OBSERVE_EDGE_VECTOR': 'OBSERVE_EDGE_VECTOR', 'OBSERVE_SNAPSHOT_PIN': 'OBSERVE_SNAPSHOT_PIN', 'OBSERVE_ENROLLMENT_NAMESPACE': 'OBSERVE_ENROLLMENT_NAMESPACE', 'OBSERVE_ACTIVE_MOUNTS': 'OBSERVE_ACTIVE_MOUNTS', 'OBSERVE_RETAINED_MOUNTS': 'OBSERVE_RETAINED_MOUNTS', 'OBSERVE_FINAL_CUSTODY': 'OBSERVE_FINAL_CUSTODY', 'INITIAL_LAYOUT_VALIDATION': 'INITIAL_LAYOUT_VALIDATION', 'IMMUTABLE_CACHE_PREFETCH': 'IMMUTABLE_CACHE_PREFETCH', 'POST_PREFETCH_READBACK': 'POST_PREFETCH_READBACK'}
def stage(value):
 global CURRENT_STAGE
 need(value in STAGE_CATEGORIES);CURRENT_STAGE=value;print('API_NORMAL_RECEIVE_STAGE '+value,flush=True)
def capture_fresh(base,folder):
 raw=base.trusted_root_file(folder/'check.py');need(sha(raw)==FRESH_CHECK_SHA);return raw
def recheck_fresh(base,folder,raw):
 need(base.trusted_root_file(folder/'check.py')==raw)
def verify_commission_bytes(base,normal):
 # Caller has established root-private directory custody; all exact
 # package bytes and outer control pins are checked before any import.
 package=normal/'normal-controller-v1';expected=set(NORMAL_MEMBERS)|{'SHA256SUMS'}
 need({p.name for p in package.iterdir()}==expected)
 nfiles={n:base.trusted_root_file(package/n) for n in expected}
 need(sha(nfiles['SHA256SUMS'])==NORMAL_PACKAGE_SHA and all(sha(nfiles[n])==v for n,v in NORMAL_MEMBERS.items()))
 need(nfiles['SHA256SUMS']==''.join(v+'  '+n+'\n' for n,v in sorted(NORMAL_MEMBERS.items())).encode('ascii'))
 receipt=nfiles['normal-target-receipt.json'];need(sha(receipt)==NORMAL_RECEIPT_SHA)
 source=base.trusted_root_file(normal/'normal-roll.py');adopt=base.trusted_root_file(normal/'normal-adopt.py');prefetch=base.trusted_root_file(normal/'normal-prefetch.py')
 need(sha(source)==NORMAL_SOURCE_SHA and sha(adopt)==NORMAL_ADOPT_SHA and sha(prefetch)==NORMAL_PREFETCH_SHA)
 return nfiles,receipt,source,adopt,prefetch

def run_verified(root,runner,command):
 need(command in ('--check','--commission'))
 if command=='--commission' and ADOPT_READY is not True:raise SystemExit('HOLD_API_NORMAL_SOURCE_COMMISSION_NOT_AUTHORIZED')
 stage('FIXED_PACKAGE_CUSTODY')
 # Exact existing temporary package root (validated by existing checker).
 folder=root/'fresh-receive';need(root.parent==P('/root') and root.name.startswith('.dawn-route-app.') and root.resolve(strict=True)==root and stat.S_IMODE(root.lstat().st_mode)==0o700 and root.lstat().st_uid==0)
 # Bootstrap fixed exact base checker bytes from existing unpacker verified
 # hash; use no importlib or ambient pyc. Its trusted read verifies custody.
 path=root/'api-receive-check.py';before=path.lstat();need(stat.S_ISREG(before.st_mode) and before.st_uid==before.st_gid==0 and before.st_nlink==1 and not before.st_mode&0o022 and 0<before.st_size<=65536)
 with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:
  b=f.read(65537);now=os.fstat(f.fileno())
  ident=lambda x:(x.st_dev,x.st_ino,x.st_size,x.st_mode,x.st_uid,x.st_gid,x.st_mtime_ns,x.st_ctime_ns,x.st_nlink)
  need(len(b)==before.st_size and ident(before)==ident(now)==ident(path.lstat()) and sha(b)==BASE_CHECK_SHA)
 base=load('api_original_receive_checker',path,b);need(base.trusted_root_file(path)==b and base.RECEIVE_READY is True)
 fresh_raw=capture_fresh(base,folder)
 need(folder.resolve(strict=True)==folder and stat.S_IMODE(folder.lstat().st_mode)==0o700 and folder.lstat().st_uid==0 and {x.name for x in folder.iterdir()}==set(MEMBERS)|{'check.py'})
 files={name:base.trusted_root_file(folder/name) for name in MEMBERS};need(all(sha(files[name])==MEMBERS[name] for name in MEMBERS))
 a_path=root/'api-source-adopt.py';a_data=base.trusted_root_file(a_path);need(sha(a_data)==base.ADOPTER_PIN);adopter=load('api_fresh_receive_adopter',a_path,a_data);need(adopter.READY is False)
 original=adopter.original(root/'adopt-controller.py');local=original.Local();local.safe_state=original.safe_state
 package=root/'candidate';original_package=adopter.package(local,package);roll,roll_raw=adopter.load_roll(local,root/'candidate-roll.py');legacy,adapter,authority_module,builder_module,_=roll.load_package(package)
 # Exact original modules loaded via V9 manifest, then new pure modules from
 # separately fixed root-private overlay; historical A and B untouched.
 for name in ('capacity_profile','receive_target','first_target'):load(name,folder/(name+'.py'),files[name+'.py'])
 def guard():
  recheck_fresh(base,folder,fresh_raw)
  need(base.trusted_root_file(path)==b and base.trusted_root_file(a_path)==a_data and base.trusted_root_file(root/'candidate-roll.py')==roll_raw and adopter.package(local,root/'candidate')==original_package)
  need({x.name for x in folder.iterdir()}==set(MEMBERS)|{'check.py'} and all(base.trusted_root_file(folder/k)==v for k,v in files.items()))
 normal=root/'normal-commission';package=normal/'normal-controller-v1'
 need(normal.resolve(strict=True)==normal and stat.S_IMODE(normal.lstat().st_mode)==0o700 and normal.lstat().st_uid==0)
 expected=set(NORMAL_MEMBERS)|{'SHA256SUMS'}
 need(package.resolve(strict=True)==package and stat.S_IMODE(package.lstat().st_mode)==0o700 and package.lstat().st_uid==0 and {p.name for p in package.iterdir()}==expected)
 nfiles,receipt,normal_source,adopt_raw,prefetch_raw=verify_commission_bytes(base,normal)
 def normal_guard():
  guard();need({p.name for p in normal.iterdir()}=={'normal-controller-v1','normal-entry.py','normal-roll.py','normal-adopt.py','normal-prefetch.py'} and base.trusted_root_file(normal/'normal-entry.py')==SELF_RAW and sha(SELF_RAW)==SELF_SHA)
  need({p.name for p in package.iterdir()}==expected and all(base.trusted_root_file(package/n)==v for n,v in nfiles.items()) and base.trusted_root_file(normal/'normal-roll.py')==normal_source and base.trusted_root_file(normal/'normal-adopt.py')==adopt_raw and base.trusted_root_file(normal/'normal-prefetch.py')==prefetch_raw)
 normal_guard()
 fresh=load('api_normal_fresh_bootstrap',folder/'check.py',fresh_raw)
 for name in ('normal_plan','normal_authority','normal_target','normal_builder','normal_receive'):
  load(name,package/(name+'.py'),nfiles[name+'.py'])
 T=sys.modules['normal_target'];C=sys.modules['normal_receive']
 need(T.READY is True and C.READY is True and T.RECEIPT_SHA==C.NORMAL_RECEIPT_SHA==NORMAL_RECEIPT_SHA and T.COMPOSE_BLOB==C.NORMAL_COMPOSE_BLOB)
 # Explicit future source transaction only. Current source check never
 # imports runtime or adopt module; never change a source/timer.
 if command=='--commission':
  need(ADOPT_READY is True)
  for name in ('normal_apply','normal_runtime'):
   load(name,package/(name+'.py'),nfiles[name+'.py'])
  adoption=load('api_normal_adoption',normal/'normal-adopt.py',adopt_raw)
  need(adoption.READY is True)
  prefetch=load('api_normal_cache_prefetch',normal/'normal-prefetch.py',prefetch_raw);need(prefetch.READY is True)
  def initial_probe():
   with C.stable_app_locks(adapter) as (fds,fence):
    return C.normal_check_locked(base,fresh,roll,legacy,adapter,authority_module,builder_module,root/'candidate',local,adopter,runner,lambda:int(time.time()),normal_guard,receipt,fds,fence,adopter.OLD,lambda:None,incumbent_only=True)
  def cache_guard(first):
   # Do not keep app OFDs during a bounded immutable image pull. The
   # package, paused old source/state and absence of any adoption journal
   # are read again; a concurrent change aborts acquisition/reproof.
   normal_guard();adopter.paused(local)
   need(sha(local.read(adopter.CURRENT))==adopter.OLD and C.F.sha(adapter.strict(local.read(adopter.STATE)))==first['initial_state_sha256'])
   need(not local.exists(adopter.INTENT) and not local.exists(adopter.COMMITTED) and not local.exists(sys.modules['normal_runtime'].SOURCE_INTENT) and not local.exists(sys.modules['normal_runtime'].SOURCE_COMMITTED) and not local.exists(sys.modules['normal_runtime'].SOURCE_WITNESS))
  def full_probe():
   stage('POST_PREFETCH_READBACK')
   return C.normal_check(base,fresh,roll,legacy,adapter,authority_module,builder_module,root/'candidate',local,adopter,runner,lambda:int(time.time()),normal_guard,receipt)
  stage('IMMUTABLE_CACHE_PREFETCH')
  stage_packet,cache_receipt=prefetch.prepare(receipt,initial_probe,cache_guard,full_probe,runner,lambda:int(time.time()))
  return adoption.commission(base,fresh,roll,legacy,adapter,authority_module,builder_module,root/'candidate',local,adopter,runner,lambda:int(time.time()),normal_guard,receipt,normal_source,nfiles,stage_packet)
 stage('VERIFIED_LOCAL_SOURCE_AND_TARGET')
 result=C.normal_check(base,fresh,roll,legacy,adapter,authority_module,builder_module,root/'candidate',local,adopter,runner,lambda:int(time.time()),normal_guard,receipt,read_only_retry=True)
 normal_guard()
 return result
def summary(result):
 t=result['target'];v=t['release']
 need(result['activation_authorized'] is False and result['publication_authorized'] is False and result['source_controller_applied'] is False and t['both_slots_adopted'] is False and t['activation_authorized'] is False and t['publication_authorized'] is False)
 return {'schema':'api-normal-receive-summary-v1','status':'PASS_API_NORMAL_READ_ONLY_RECEIVE','mode':result['mode'],'target_version':v['version'],'target_revision':v['revision'],'target_order':v['order'],'target_carrier_ref':v['carrier_ref'],'target_receipt_sha256':t['receipt_sha256'],'mount_plan_sha256':result['mount_plan_sha256'],'initial_state_sha256':result['initial_state_sha256'],'normal_package_sha256':NORMAL_PACKAGE_SHA,'normal_source_sha256':NORMAL_SOURCE_SHA,'activation_authorized':False,'publication_authorized':False,'source_controller_applied':False,'both_slots_adopted':False,'timer_started':False,'drone0_activation_authorized':False}
def diagnostic(failure,command):
 m=sys.modules.get('normal_receive');phase=getattr(m,'CURRENT_STAGE',CURRENT_STAGE) if m is not None and CURRENT_STAGE=='VERIFIED_LOCAL_SOURCE_AND_TARGET' else CURRENT_STAGE
 if phase not in STAGE_CATEGORIES:phase='ENTRY'
 category=STAGE_CATEGORIES[phase]
 if phase=='PINNED_NORMAL_TARGET_CACHE' and type(failure) in (FileNotFoundError,subprocess.CalledProcessError):category='TARGET_CACHE_MISSING_OR_UNREADABLE'
 kind=type(failure).__name__ if type(failure) in (RuntimeError,ValueError,TypeError,KeyError,FileNotFoundError,OSError,subprocess.CalledProcessError) else 'Exception'
 reasons={'EDGE_CHILD_READ','EDGE_INVARIANT_DRIFT','EDGE_PAIR_INVALID','EDGE_SOCKET_MEMBERS','SOURCE_DRIFT','EDGE_SOURCE','EDGE_SOURCE_DRIFT','STATE','PAIR','SIGNED_INCUMBENT','ROUTE','FINAL_OBSERVATION_SHAPE','FINAL_STATE','FINAL_ACTIVE','FINAL_RETAINED','FINAL_SOURCE','FINAL_SNAPSHOT','FINAL_ACTIVE_MOUNTS','FINAL_RETAINED_MOUNTS','FINAL_SELECTED','FINAL_ACTIVE_JOBS','FINAL_RETAINED_JOBS','FINAL_ENROLLMENT','FINAL_PAIR','FINAL_LAYOUT','TARGET_CLOCK_DRIFT','SNAPSHOT_SHA','SNAPSHOT_DRIFT','BROKER_PROCESS','BROKER_ROOT_DRIFT','BROKER_PROCESS_DRIFT','READINESS_NAMESPACE_UNSAFE','READINESS_NAMESPACE_PRESENT','READINESS_NAMESPACE_DRIFT','ENROLLMENT_READBACK_DRIFT','ROLE_SET','SNAPSHOT','RESERVED_DESTINATION','RESERVED_VAULT_SOURCE','RESERVED_BROKER_SOURCE','BROKER_UID','STICKY_HOLD','PENDING_SINGLETON_CHECKPOINT','OBSERVATION','ENROLLMENT_UNKNOWN_OR_ACTIVE','JOBS','PAIR_ID','MOUNT_DESTINATION','SIGNED_BROKER_LABEL','BROKER_ID','BROKER_PID','RETAINED_NAMED_READ','RETAINED_NAMES_EMPTY','RETAINED_CARRIER_LIST','RETAINED_CARRIER_INSPECT','RETAINED_MATCHING_IO','RETAINED_SINGLETON_STATE','RETAINED_AMBIGUOUS_MATCH','RETAINED_NO_VERSION_MATCH','RETAINED_MULTIPLE_REJECTION_REASONS','RETAINED_MATCHING_REJECTED','SIGNED_CLOCK','SIGNED_PROOF_SCOPE','SIGNED_CARRIER_ID','SIGNED_DIGEST_ASSOCIATION','SIGNED_LABEL_BOUND','SIGNED_PAYLOAD','SIGNED_SIGNATURE','SIGNED_JSON','SIGNED_AUDIENCE','SIGNED_IMAGE_DIGESTS','SIGNED_ROLE_CLOSURE','SIGNED_IMAGE_IDENTITY','SIGNED_IMAGE_SOURCE','SIGNED_PROCESS_IDENTITY','SIGNED_ROLE_COMMAND','SIGNED_JOB_SHAPE','SIGNED_DUPLICATE_CONTAINER','SIGNED_OWNED_ROLE','SIGNED_HTTP_HEALTH','SIGNED_SINGLETON_STATE','SIGNED_JOBS_SHAPE','SIGNED_SOCKET_MOUNT','SIGNED_OTHER_REJECTED','SIGNED_CARRIER_INSPECT'}
 reasons|={'INACTIVE_NOT_SELECTED','INACTIVE_PREVIOUS','INACTIVE_STAGE_INTENT','INACTIVE_SIGNED_ORDER','INACTIVE_VERIFY_MODE','PREFETCH_FINAL_PAIR','INCUMBENT_ONLY_MODE'}
 reasons|={'ACTIVE_'+name for name in ('NAMED_READ','NAMES_EMPTY','CARRIER_LIST','CARRIER_INSPECT','MATCHING_IO','SINGLETON_STATE','AMBIGUOUS_MATCH','NO_VERSION_MATCH','MULTIPLE_REJECTION_REASONS')}
 reasons|={'ENROLLMENT_'+side+'_'+reason for side in ('ACTIVE','RETAINED') for reason in ('BROKER_ID','BROKER_PROCESS','BROKER_RESTART','BROKER_MOUNTS','NAMESPACE_CLASS','PROCESS_IDENTITY')}
 reasons|={prefix+role for prefix in ('SIGNED_CONTAINER_INSPECT_','SIGNED_IMAGE_INSPECT_','SIGNED_HTTP_HEALTH_','SIGNED_SOCKET_MOUNT_') for role in ('PUBLIC','BROKER','INTAKE','REVIEW','NOTIFY','OBSERVER','ISSUER')}
 raw_reason=str(failure) if type(failure) is RuntimeError else ''
 name=raw_reason.removeprefix('API_NORMAL_PLAN_')
 detail='; reason='+name if raw_reason.startswith('API_NORMAL_PLAN_') and name in reasons else ''
 mount_reasons={'SLOT','ROWS','ROW','ROW_SCOPE','BASELINE_SOCKET','ACTUAL_ROWS','ACTUAL_DUPLICATE','ACTUAL_PRIVATE','ACTUAL_MOUNT_MISMATCH'}
 if raw_reason.startswith('BROKER_MOUNT_') and raw_reason.removeprefix('BROKER_MOUNT_') in mount_reasons:detail='; reason='+raw_reason
 if type(failure) is ValueError and str(failure)=='API_FIRST_TARGET_SCOPE_HOLD':detail='; reason=FIRST_TARGET_SCOPE_HOLD'
 return 'HOLD_API_NORMAL_'+category+'; stage='+phase+detail+'; no apply, role, pointer or timer action' + ('; immutable cache may have been fetched' if command=='--commission' else '; no pull'),kind
def main(args):
 if READY is not True or NORMAL_RECEIPT_SHA is None:raise SystemExit('HOLD_API_NORMAL_SIGNED_CONTRACT_REQUIRED')
 need('SELF_RAW' in globals() and 'SELF_SHA' in globals() and sha(SELF_RAW)==SELF_SHA and os.geteuid()==0 and type(args) is tuple and args in (('--check',),('--check','--verbose'),('--check','--debug'),('--commission',),('--commission','--verbose'),('--commission','--debug')))
 command=args[0]
 if command=='--commission' and ADOPT_READY is not True:raise SystemExit('HOLD_API_NORMAL_SOURCE_COMMISSION_NOT_AUTHORIZED')
 os.umask(0o077);os.environ.clear();os.environ.update(PATH='/usr/sbin:/usr/bin:/sbin:/bin',HOME='/root',LANG='C.UTF-8')
 result=run_verified(P(__file__).absolute().parent.parent,subprocess.run,command)
 print(json.dumps(summary(result) if command=='--check' else result,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False),flush=True)
def entrypoint():
 # Preserve original validated invocation before authenticated loader code
 # can replace global sys.argv. This never changes operational readiness.
 args=tuple(sys.argv[1:]);command=args[0] if args else None
 debug=args in (('--check','--debug'),('--commission','--debug'))
 try:main(args)
 except Exception as failure:
  message,kind=diagnostic(failure,command)
  if debug:print('DEBUG API_NORMAL_RECEIVE '+kind,flush=True)
  raise SystemExit(message) from None
if __name__=='__main__':entrypoint()
