"""Held source-only settled API successor; independent of Edge source currency.
Authenticate only already-installed own source and signed local role state.
No route selection assertion, Edge child, timer, role or runtime mutation.
Future exact signed wrapper binds the reviewed dynamic runtime package.
"""
import hashlib,json,os,re,secrets,stat,types,subprocess,contextlib,errno,time
from pathlib import Path
from copy import deepcopy
READY=False
ROOT=Path('/var/lib/dawn-rollout/api')
SOURCE=ROOT/'roll.py'
OLD_PACKAGE=ROOT/'normal-controller-v4'
NEW_PACKAGE=ROOT/'normal-controller-v5'
STATE=ROOT/'state.json'
INTENT=ROOT/'api-normal-controller-source-intent.json'
COMMIT=ROOT/'api-normal-controller-source-committed.json'
WITNESS=ROOT/'api-normal-controller-source-completion-witness.json'
REQUEST=ROOT/'route-handoff.json'
OPTIONAL=(ROOT/'api-controller-source-intent.json',ROOT/'api-controller-source-committed.json')
OLD_SOURCE_SHA='f7f1495f1e62f7edfd6903509fbd15f45908d5371d27ce5fc3fe5b5e265f1096'
OLD_PACKAGE_SHA='2aa064a40df1182853944b17489fa785969b6cd768c1ac34b33560b52a5dec01'
RECEIPT_SHA='7615df949ace65934c73ebd04540d360097bbc02fc525ab60de8b4611557d760'
NEW_SOURCE_SHA='6dae4500c44019eac16b6a5b9c23790f2d4f0e3a4ae6ef4864a97672ac9956c2'
NEW_PACKAGE_SHA='1aaa4910feef4c1fd35e6ee23dc8b8eac7c537fe6310411b6699b27fdcc27f2a'
RECOVERY_SHA='9d5ec0b37603902043fb3871335926b944118fb3a404c288fcc5efe6527afe8a'
OLD_MEMBERS={'capacity_profile.py','first_target.py','legacy-loader.py','legacy-receive-base.py','legacy-receive-fresh.py','normal-target-receipt.json','normal_apply.py','normal_authority.py','normal_builder.py','normal_plan.py','normal_receive.py','normal_runtime.py','normal_target.py','receive_target.py'}
OLD_MEMBERS=OLD_MEMBERS|{'normal_stage_recovery.py','normal_edge_current.py'}
NEW_MEMBERS=OLD_MEMBERS|{'normal_candidate_v5.py','normal_candidate_context.py','normal_candidate_ingress.py'}
STAGE='ENTRY'
STAGES=('LOCKS','OLD_SOURCE','OLD_PACKAGE','STAGE_READBACK','STAGED_PACKAGE','BACKUP','SOURCE_INTENT','SOURCE_REPLACE','COMPLETION_REPLACE','FINAL_PROOF','FINAL_READBACK')
def progress(value):
 global STAGE
 if value not in STAGES:raise RuntimeError('API_NORMAL_SUCCESSOR_DIAGNOSTIC_STAGE')
 STAGE=value;print('API_NORMAL_SUCCESSOR_STAGE '+value,flush=True)
def need(ok,reason):
 if not ok:raise RuntimeError('API_NORMAL_SUCCESSOR_'+reason)
def sha(b):return hashlib.sha256(b).hexdigest()
def hx(v):return type(v) is str and re.fullmatch(r'(?!0+$)[a-f0-9]{64}',v) is not None
def raw(v):return json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode()
def identity(s):return (s.st_dev,s.st_ino,s.st_mode,s.st_uid,s.st_gid,s.st_nlink,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
def absent(p):
 try:p.lstat()
 except FileNotFoundError:return
 need(False,'JOURNAL_PRESENT')
def snapshot(local,path,mode=None):
 a=path.lstat();need(stat.S_ISREG(a.st_mode) and a.st_uid==a.st_gid==0 and a.st_nlink==1 and not a.st_mode&0o022 and (mode is None or stat.S_IMODE(a.st_mode)==mode),'FILE_CUSTODY')
 b=local.read(path);i=identity(a)
 need(identity(path.lstat())==i,'FILE_DRIFT');return b,i
def package(data,digest,members):
 need(type(data) is dict and set(data)==members|{'SHA256SUMS'} and all(type(b) is bytes and 0<len(b)<=131072 for b in data.values()),'PACKAGE_SHAPE')
 manifest=data['SHA256SUMS'];need(sha(manifest)==digest,'PACKAGE_PIN')
 pins={}
 for line in manifest.decode('ascii').splitlines():
  h,n=line.split('  ',1);need(hx(h) and n in members and n not in pins,'MANIFEST')
  pins[n]=h
 need(set(pins)==members and all(sha(data[n])==h for n,h in pins.items()) and sha(data['normal-target-receipt.json'])==RECEIPT_SHA,'PACKAGE_BYTES')
 return data
def read_package(local,folder,digest,members):
 local.lineage(folder);i=identity(folder.lstat())[:6];need(stat.S_IMODE(folder.lstat().st_mode)==0o700 and {x.name for x in folder.iterdir()}==members|{'SHA256SUMS'},'PACKAGE_CUSTODY')
 seen={n:snapshot(local,folder/n,0o600) for n in members|{'SHA256SUMS'}}
 need(identity(folder.lstat())[:6]==i and {x.name for x in folder.iterdir()}==set(seen) and all(snapshot(local,folder/n,0o600)==v for n,v in seen.items()),'PACKAGE_DRIFT')
 return package({n:v[0] for n,v in seen.items()},digest,members), (i,seen)
def settled_state(state,N,T):
 need(type(state) is dict and not any(k in state for k in ('stage_intent','stage_recovery','stage_recovery_handoff','route_handoff','pending','retiring','singleton_checkpoint')),'SETTLED_STATE_REQUIRED')
 N.normal_stable(state);T.order(state['order'])
 return state
def settled_probe(ops,source_guard,N,T):
 # Local controller slot labels are not external route selection evidence.
 # Preserve the exact old authenticated signed-role/health/mount/optional
 # checks, but never call old Edge source, pair reader, or verify_normal_
 # committed_source (historical #62 source may legitimately have changed).
 import broker_mounts as B
 import first_target as F
 import normal_receive as R
 source_guard();ops.checked();state=settled_state(ops.read(),N,T)
 active_slot=state['active'];retained_slot=state.get('previous')
 need(retained_slot in ('blue','green') and retained_slot!=active_slot,'OWN_LOCAL_PAIR')
 active=ops.builder.retained(active_slot,state,active=True)
 retained=R.retained_diagnostic(ops.builder,retained_slot,state,active_slot)
 need(active is not None and retained is not None and active['slot']==active_slot and retained['slot']==retained_slot,'OWN_LOCAL_PAIR')
 F.proof(active,state);F.proof(retained,state)
 need(active['carrier_ref']!=retained['carrier_ref'] and active['carrier_config']!=retained['carrier_config'] and not ({v['container_id'] for v in active['roles'].values()} & {v['container_id'] for v in retained['roles'].values()}),'OWN_SIGNED_PAIR')
 ops.builder.verify_active(active)
 act=ops.authority.signed_observation(active)
 ina=ops.authority.signed_inactive_observation(retained,state,active_slot)
 doc,_,aj,_=act;retained_doc,_,rj,_=ina
 need(raw(aj)==raw((True,True)) and raw(rj)==raw((False,False)) and T.order([doc['run'],doc['attempt']])==T.order(state['order']) and T.order([retained_doc['run'],retained_doc['attempt']])<T.order(state['order']) and doc['sha']==active['revision'] and retained_doc['sha']==retained['revision'] and doc['version']==state['versions'][active_slot] and retained_doc['version']==state['versions'][retained_slot],'OWN_JOB_ORDER')
 snapshot=N.normal_mounts(ops.authority.broker_snapshot())
 enrollment=ops.authority.enrollment_observation(active,retained,act,ina)
 need(raw(enrollment)==raw({'state':'not-commissioned','active_marker':False,'retained_marker':False}),'OWN_OPTIONAL_ABSENCE')
 def mounts(signed):return {role:sorted(row['Mounts'],key=lambda x:x['Destination']) for role,row in signed[1].items()}
 am,rm=mounts(act),mounts(ina)
 need(B.verify_mount_rows(snapshot,active_slot,am) is True and B.verify_mount_rows(snapshot,retained_slot,rm) is True,'OWN_MOUNTS')
 source_guard();ops.checked();need(ops.read()==state,'OWN_STATE_DRIFT')
 return deepcopy({'schema':'api-normal-own-settled-source-proof-v1','state':state,'active':active,'retained':retained,'snapshot':snapshot,'active_mounts':am,'retained_mounts':rm,'active_jobs':list(aj),'retained_jobs':list(rj),'enrollment':enrollment,'local_active_slot':active_slot,'edge_pair_verified':False,'route_selection_asserted':False})
def replace(local,path,previous,new,mode,guard):
 # Exact root directory and own temp leaf, no cleanup on failure. All
 # callers retain canonical OFDs; unknown substitutions are never deleted.
 need(path in (SOURCE,COMMIT,WITNESS),'REPLACE_SCOPE')
 local.lineage(ROOT);parent=os.open(ROOT,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
 try:
  root_id=identity(os.fstat(parent))[:6]
  def check():
   guard();need(identity(ROOT.lstat())[:6]==identity(os.fstat(parent))[:6]==root_id,'ROOT_DRIFT')
  check();need(snapshot(local,path,mode)==previous,'REPLACE_OLD')
  temp=ROOT/('.api-normal-successor-'+secrets.token_hex(16))
  with os.fdopen(os.open(temp.name,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,mode,dir_fd=parent),'wb') as f:
   f.write(new);f.flush();os.fsync(f.fileno());temp_id=identity(os.fstat(f.fileno()))
  check();need(snapshot(local,temp,mode)==(new,temp_id) and snapshot(local,path,mode)==previous,'REPLACE_CAS')
  os.replace(temp.name,path.name,src_dir_fd=parent,dst_dir_fd=parent);os.fsync(parent)
  result=snapshot(local,path,mode);need(result[0]==new and result[1][:-1]==temp_id[:-1],'REPLACE_READBACK');check();return result
 finally:os.close(parent)
def stage_package(local,adopter,data,guard):
 need(package(data,NEW_PACKAGE_SHA,NEW_MEMBERS)==data,'NEW_PACKAGE')
 absent(NEW_PACKAGE);local.lineage(ROOT);temp=ROOT/('.normal-controller-successor-'+secrets.token_hex(16));temp.mkdir(mode=0o700)
 i=identity(temp.lstat())[:6];pins={}
 for n,b in data.items():
  guard()
  with os.fdopen(os.open(temp/n,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),'wb') as f:
   f.write(b);f.flush();os.fsync(f.fileno());pins[n]=identity(os.fstat(f.fileno()))
 def proof(folder):
  content,custody=read_package(local,folder,NEW_PACKAGE_SHA,NEW_MEMBERS);need(content==data and custody[0]==i and all(custody[1][n][1]==pins[n] for n in pins),'STAGED_PACKAGE_ID')
 guard();proof(temp);local.syncdir(temp/'SHA256SUMS');guard();absent(NEW_PACKAGE);adopter.rename_new(temp,NEW_PACKAGE);local.syncdir(NEW_PACKAGE);proof(NEW_PACKAGE);guard()
 # Failed root-private temp remains quarantined, never removed by bytes.
def commission_locked(local,adopter,old_ops,old_roll,adapter,fds,fence,new_source,new_data,F,T,package_guard,register_late):
 # Called only by fixed verified wrapper under its retained actual OFDs.
 # Settled proof uses exact authenticated old NormalOps, never a caller packet.
 need(READY is True and hx(NEW_SOURCE_SHA) and hx(NEW_PACKAGE_SHA) and hx(RECOVERY_SHA),'NOT_COMMISSIONED')
 need(type(new_source) is bytes and sha(new_source)==NEW_SOURCE_SHA and NEW_SOURCE_SHA!=OLD_SOURCE_SHA,'NEW_SOURCE')
 package(new_data,NEW_PACKAGE_SHA,NEW_MEMBERS)
 need(type(fds) is tuple and len(fds)==4 and len(set(fds))==4,'LOCKS')
 def locks():
  fence(tuple(map(str,adapter.LOCKS)));local.lineage(ROOT)
 def paused():
  locks();adopter.paused(local);locks()
 def no_other():
  for p in (REQUEST,*OPTIONAL):absent(p)
 progress('OLD_SOURCE');paused();package_guard();no_other();absent(INTENT)
 need(old_ops.roll is old_roll,'OLD_LOADER_BINDING')
 old_marker,old_data=old_ops.committed()
 need(type(old_marker) is dict and type(old_data) is dict,'OLD_BINDING')
 old_source=snapshot(local,SOURCE,0o700);old_commit=snapshot(local,COMMIT,0o600);old_witness=snapshot(local,WITNESS,0o600)
 need(sha(old_source[0])==OLD_SOURCE_SHA and old_marker['source_sha256']==OLD_SOURCE_SHA and old_marker['package_sha256']==OLD_PACKAGE_SHA and old_marker['receipt_sha256']==RECEIPT_SHA and list(old_source[1])==old_marker['source_identity'] and raw(old_marker)==old_commit[0],'OLD_SOURCE')
 progress('OLD_PACKAGE')
 old_files,old_pins=read_package(local,OLD_PACKAGE,OLD_PACKAGE_SHA,OLD_MEMBERS)
 # Actual commissioned #132 NormalOps.committed() returns only manifest
 # member bytes; its manifest is independently pinned and checked above.
 need(type(old_data) is dict and set(old_data)==OLD_MEMBERS and {n:old_files[n] for n in OLD_MEMBERS}==old_data,'OLD_PACKAGE')
 state_raw,state_id=snapshot(local,STATE);state=adapter.strict(state_raw)
 need(raw(state)==state_raw,'STATE_CANONICAL')
 import normal_plan as N
 settled_state(state,N,T)
 # Authenticate actual settled active and retained pair before source mutation.
 # The original marker's initial packet/state hash remains unchanged history.
 initial_old=None # captured after exact phase-bound source custody is established
 phase={SOURCE:old_source,COMMIT:old_commit,WITNESS:old_witness}
 sticky=[None];new_package_pin=None
 def base_custody():
  paused();package_guard();no_other();need(snapshot(local,STATE)==(state_raw,state_id) and read_package(local,OLD_PACKAGE,OLD_PACKAGE_SHA,OLD_MEMBERS)==(old_files,old_pins),'OLD_STATE_PACKAGE_DRIFT')
  if sticky[0] is None:absent(INTENT)
  else:need(snapshot(local,INTENT,0o600)==sticky[0],'SUCCESSOR_INTENT')
  if new_package_pin is not None:need(read_package(local,NEW_PACKAGE,NEW_PACKAGE_SHA,NEW_MEMBERS)==new_package_pin,'NEW_PACKAGE_DRIFT')
  locks()
 def custody():
  base_custody();need(all(snapshot(local,p,0o700 if p==SOURCE else 0o600)==v for p,v in phase.items()),'PHASE_AUTHORITY_DRIFT');locks()
 def capture():
  custody()
  print('API_NORMAL_SUCCESSOR_PROBE start phase='+STAGE,flush=True)
  value=settled_probe(old_ops,custody,N,T)
  custody();need(value['state']==state,'SETTLED_STATE_DRIFT');print('API_NORMAL_SUCCESSOR_PROBE complete phase='+STAGE,flush=True);return value
 progress('STAGE_READBACK');initial=capture();need(raw(capture())==raw(initial),'SETTLED_INITIAL_DRIFT')
 def shared():
  need(raw(capture())==raw(initial),'STAGE_READBACK_DRIFT')
 def before():
  need(sticky[0] is None,'SUCCESSOR_STARTED');shared()
 # An exact staged package can survive a crash before the durable source
 # intent exists. It has no authority itself: original signed source,
 # completion/witness, stage state, paused units and OFDs remain mandatory.
 # Adopt only exact immutable authenticated closure under the canonical
 # root; never repair, delete or replace a partial/foreign directory.
 progress('STAGED_PACKAGE');custody()
 try:NEW_PACKAGE.lstat()
 except FileNotFoundError:
  stage_package(local,adopter,new_data,custody)
 new_package_pin=read_package(local,NEW_PACKAGE,NEW_PACKAGE_SHA,NEW_MEMBERS)
 need(new_package_pin[0]==new_data,'PREINTENT_PACKAGE_BYTES')
 custody();local.syncdir(NEW_PACKAGE/'SHA256SUMS');local.syncdir(NEW_PACKAGE);custody();shared()
 # Backups only fixed original bytes in root-private existing storage;
 # no automatic destructive rollback or old source reenabling.
 progress('BACKUP')
 for p,v in ((SOURCE,old_source),(COMMIT,old_commit),(WITNESS,old_witness)):
  custody();local.backup(p.with_name(p.name+'.before-'+sha(v[0])),v[0])
 progress('SOURCE_INTENT');before()
 intent=raw({'schema':'api-normal-source-successor-intent-v1','old_source_sha256':OLD_SOURCE_SHA,'new_source_sha256':NEW_SOURCE_SHA,'old_package_sha256':OLD_PACKAGE_SHA,'new_package_sha256':NEW_PACKAGE_SHA,'state_sha256':sha(state_raw),'old_completion_sha256':sha(old_commit[0])})
 local.backup(INTENT,intent);intent_pin=snapshot(local,INTENT,0o600);need(intent_pin[0]==intent,'SUCCESSOR_INTENT');sticky[0]=intent_pin
 def pending():
  custody();need(snapshot(local,INTENT,0o600)==intent_pin and intent_pin[0]==intent and read_package(local,NEW_PACKAGE,NEW_PACKAGE_SHA,NEW_MEMBERS)==new_package_pin,'SUCCESSOR_INTENT')
 progress('SOURCE_REPLACE');pending()
 new_source_pin=replace(local,SOURCE,old_source,new_source,0o700,base_custody);phase[SOURCE]=new_source_pin;pending()
 marker=dict(old_marker,schema='api-normal-controller-source-committed-v5',source_sha256=NEW_SOURCE_SHA,source_identity=list(new_source_pin[1]),package_sha256=NEW_PACKAGE_SHA)
 # Retain exact original historical initial_state/packet, target receipt,
 # boot/lock and Edge source binding; do not generate a new stage packet.
 progress('COMPLETION_REPLACE');new_commit=raw(marker)
 commit_pin=replace(local,COMMIT,old_commit,new_commit,0o600,base_custody);phase[COMMIT]=commit_pin;pending()
 new_witness=raw({'schema':'api-normal-controller-source-completion-witness-v1','completion_sha256':sha(new_commit),'completion_identity':list(commit_pin[1])})
 witness_pin=replace(local,WITNESS,old_witness,new_witness,0o600,base_custody);phase[WITNESS]=witness_pin;pending()
 def final():
  pending();shared();need(snapshot(local,SOURCE,0o700)==new_source_pin and snapshot(local,COMMIT,0o600)==commit_pin and snapshot(local,WITNESS,0o600)==witness_pin,'SUCCESSOR_FINAL')
  need(old_roll.source_boot_id()==marker['boot_id'] and old_roll.source_lock_identities(fds)==marker['lock_identities'],'BOOT_LOCK_DRIFT');locks()
 def recovery_custody():
  # Recovery does not repeat the failed semantic stage/temporary guard.
  locks();need(snapshot(local,SOURCE,0o700)==new_source_pin,'LATE_SOURCE_DRIFT');locks()
 def restore():
  recovery_custody()
  if local.exists(INTENT):
   need(snapshot(local,INTENT,0o600)[0]==intent,'FOREIGN_INTENT');return
  # Foreign substituted completion stays unmodified. Its stale witness
  # denies admission; exact same bytes permit independent sticky intent.
  need(snapshot(local,COMMIT,0o600)[0]==new_commit,'FOREIGN_COMPLETION')
  try:
   local.backup(INTENT,intent)
   need(snapshot(local,INTENT,0o600)[0]==intent,'STICKY_RESTORE');recovery_custody()
  except BaseException:
   recovery_custody()
   if not local.exists(INTENT):
    # Only the exact own marker may be invalidated; never touch a foreign
    # marker inode. Existing witness binds original SHA/identity.
    need(snapshot(local,COMMIT,0o600)==commit_pin,'FOREIGN_COMPLETION')
    revoked=raw({'schema':'api-normal-controller-source-revoked-v1','completion_sha256':sha(new_commit),'source_sha256':NEW_SOURCE_SHA})
    replace(local,COMMIT,commit_pin,revoked,0o600,recovery_custody)
   raise
 # The outer trusted lock owner must register restore before allowing the
 # context to exit. No returned callback is external user authority.
 progress('FINAL_PROOF');register_late(restore);final()
 parent=os.open(ROOT,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
 try:
  parent_id=identity(os.fstat(parent))[:6]
  final();need(parent_id==identity(ROOT.lstat())[:6] and snapshot(local,INTENT,0o600)==intent_pin,'INTENT_CLEAR_CUSTODY')
  os.unlink(INTENT.name,dir_fd=parent);os.fsync(parent);sticky[0]=None
  need(identity(ROOT.lstat())[:6]==identity(os.fstat(parent))[:6]==parent_id,'INTENT_PARENT_DRIFT')
  progress('FINAL_READBACK');absent(INTENT);shared()
  need(read_package(local,NEW_PACKAGE,NEW_PACKAGE_SHA,NEW_MEMBERS)==new_package_pin and snapshot(local,SOURCE,0o700)==new_source_pin and snapshot(local,COMMIT,0o600)==commit_pin and snapshot(local,WITNESS,0o600)==witness_pin,'SUCCESSOR_FINAL_READBACK')
  need(old_roll.source_boot_id()==marker['boot_id'] and old_roll.source_lock_identities(fds)==marker['lock_identities'],'BOOT_LOCK_DRIFT');locks()
 finally:os.close(parent)
 return {'schema':'api-normal-source-successor-readback-v1','source_applied':True,'activation_authorized':False,'publication_authorized':False,'timer_started':False,'stage_state_sha256':sha(state_raw),'edge_pair_verified':False,'route_selection_asserted':False}
def lock_identity(st):return identity(st)[:6]
class FlockBusy(RuntimeError):pass
@contextlib.contextmanager
def one_lock_attempt(adapter,known,canonical,on_failure):
 # Same stable canonical identity and ACL/no-follow rules as reviewed
 # V19 read-only control; add late callback before OFD closure.
 with contextlib.ExitStack() as stack:
  rows=[]
  def canonical_paths():
   adapter.need(tuple(map(str,adapter.LOCKS))==canonical)
   for p,i in known.values():adapter.need(lock_identity(p.lstat())==i)
  canonical_paths()
  for p in adapter.LOCKS:
   adapter.dircheck(p.parent);fd=adapter.os.open(p,adapter.os.O_RDWR|adapter.os.O_NOFOLLOW|adapter.os.O_NONBLOCK);stack.callback(adapter.os.close,fd);st=adapter.os.fstat(fd)
   def valid():
    current=adapter.os.fstat(fd)
    adapter.need(adapter.stat.S_ISREG(current.st_mode) and current.st_uid==current.st_gid==0 and adapter.stat.S_IMODE(current.st_mode)==0o600 and current.st_nlink==1 and lock_identity(st)==lock_identity(current)==lock_identity(p.lstat()) and not {'system.posix_acl_access','system.posix_acl_default','security.capability'}&set(adapter.os.listxattr(fd)))
   valid();key=str(p);expected=lock_identity(st)
   if key in known:adapter.need(known[key][1]==expected)
   else:known[key]=(p,expected)
   canonical_paths()
   try:adapter.fcntl.flock(fd,adapter.fcntl.LOCK_EX|adapter.fcntl.LOCK_NB)
   except BlockingIOError as exc:
    if exc.errno not in (errno.EAGAIN,errno.EWOULDBLOCK):raise
    valid();canonical_paths()
    for path,priorfd,i in rows:adapter.need(lock_identity(adapter.os.fstat(priorfd))==lock_identity(path.lstat())==i and not {'system.posix_acl_access','system.posix_acl_default','security.capability'}&set(adapter.os.listxattr(priorfd)))
    raise FlockBusy('SOURCE_SUCCESSOR_FLOCK_BUSY') from None
   rows.append((p,fd,expected))
  def fence(paths):
   adapter.need(tuple(map(str,adapter.LOCKS))==tuple(paths)==canonical)
   for p,fd,i in rows:adapter.need(lock_identity(adapter.os.fstat(fd))==lock_identity(p.lstat())==i and not {'system.posix_acl_access','system.posix_acl_default','security.capability'}&set(adapter.os.listxattr(fd)))
  fds=tuple(fd for _,fd,_ in rows);fence(canonical)
  try:
   yield fds,fence
   fence(canonical)
  except BaseException:
   on_failure(fds,fence)
   raise
@contextlib.contextmanager
def source_app_locks(adapter,on_failure):
 # Genuine nonblocking flock contention only, before any mutation.
 # Failed attempts closed before 10s linear bounded wait; preserve known
 # immutable path identities across every retry. Never retry body/exit.
 start=time.monotonic();delay=10;known={};canonical=tuple(map(str,adapter.LOCKS))
 need(len(canonical)==4 and len(set(canonical))==4,'LOCK_SCOPE')
 with contextlib.ExitStack() as stack:
  while True:
   try:held=stack.enter_context(one_lock_attempt(adapter,known,canonical,on_failure))
   except FlockBusy:
    remain=300-(time.monotonic()-start);need(remain>0,'FLOCK_BUSY_TIMEOUT');wait=min(delay,remain)
    print('API_NORMAL_SUCCESSOR_APP_LOCK_BUSY retry_in_seconds='+str(int(wait))+' remaining_seconds='+str(int(remain)),flush=True)
    time.sleep(wait);need(time.monotonic()-start<300,'FLOCK_BUSY_TIMEOUT');delay=min(delay+10,300);continue
   except (RuntimeError,ValueError,TypeError,KeyError,IndexError,OSError):need(False,'LOCK_ACQUISITION_CUSTODY')
   break
  yield held
def commission(local,adopter,old_roll,adapter,old_ops_factory,new_source,new_data,F,T,package_guard):
 # The fixed signed wrapper must supply these actual authenticated modules;
 # never expose callbacks as generic CLI or request fields.
 need(READY is True and hx(NEW_SOURCE_SHA) and hx(NEW_PACKAGE_SHA) and hx(RECOVERY_SHA),'NOT_COMMISSIONED')
 late=[]
 def on_failure(fds,fence):
  if late:
   fence(tuple(map(str,adapter.LOCKS)));late[0]()
 def register(fn):
  need(not late and callable(fn),'LATE_HANDLER');late.append(fn)
 progress('LOCKS')
 with source_app_locks(adapter,on_failure) as (fds,fence):
  old_ops=old_ops_factory(fds,fence)
  return commission_locked(local,adopter,old_ops,old_roll,adapter,fds,fence,new_source,new_data,F,T,package_guard,register)

