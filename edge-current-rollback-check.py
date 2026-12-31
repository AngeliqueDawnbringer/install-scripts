#!/usr/bin/python3
"""Held new normal V3 successor anchor: full active rollback; historical stopped custody only."""
import contextlib,hashlib,io,json,os,pathlib,stat,sys,time,types,secrets
P=pathlib.Path;ROOT=P('/opt/dawn-edge-production');PIN='47c4b2b92141d8109463f41931ed38e83813d864765f025173bd949a35c29b0f'
ACTIVE='sha256:03e2c955595c037ed574391c80622fa8665c2835b41562d51df158c99b54cb0c';PREVIOUS='sha256:4ae4ebd633b6eba146673062d48fd8cb763d891684f1d7884c90c47a2c33a58c'
STAGES=("START","ARGUMENTS","OWNER_IDENTITY","INSTALLED_SOURCE","LOAD_EXACT_UPDATER","BOOTSTRAP_AUTH","LOCK_PATCH","LOCK_NEW","LOCK_API_BOOTSTRAP","LOCK_API_ADMIN","LOCK_TECHSHIFT","LOCK_EDGE","SOURCE_ROUTE_ADMISSION","JOURNAL_READ","JOURNAL_EXPECTED","MODE","ACTIVE_ANCHOR","SCOPE_PAIR","RETAINED_HISTORICAL_STOPPED","RETAINED_SIGNED_CARRIER","SCOPE_HISTORICAL","REPEATED_ACTIVE_ANCHOR","REPEATED_FENCE","FINAL_CLOCK","LOCK_RELEASE","FINAL_SOURCE")
STAGE="START"
LEVEL="normal"
REPORT=None
class LockBusy(RuntimeError):
 """Only a nonblocking shared lock acquisition contention, never a proof failure."""
def contention_retry(run,*,clock=time.monotonic,sleep=time.sleep,jitter=secrets.SystemRandom().uniform,seconds=30):
 deadline=clock()+seconds
 while True:
  try:return run()
  except LockBusy:
   # ExitStack has already closed every acquired lock before this handler.
   left=deadline-clock()
   if left<.25:raise
   delay=jitter(.25,min(1.25,left));need(.25<=delay<=min(1.25,left))
   if delay>=left:
    raise
   if LEVEL!="normal" and REPORT is not None:print("EDGE_RETAINED_RETRY LOCK_BUSY "+STAGE,file=REPORT,flush=True)
   sleep(delay)
   if clock()>=deadline:raise
def stage(name):
 global STAGE
 need(name in STAGES);STAGE=name
 if REPORT is not None and (LEVEL!="normal" or name in ("ACTIVE_ANCHOR","RETAINED_HISTORICAL_STOPPED","REPEATED_ACTIVE_ANCHOR","FINAL_CLOCK")):print("EDGE_CURRENT_ROLLBACK_STAGE "+name,file=REPORT,flush=True)
CRITICAL_REASONS=frozenset(('JOURNAL_PHASE','JOURNAL_HELD','JOURNAL_PENDING','RETAINED_MISSING','ACTIVE_CARRIER','RETAINED_CARRIER','ACTIVE_ORDER','RISK_OR_RELEASE_EXPIRED','ACTIVE_SCOPE','RETAINED_SCOPE','CONTAINER_ID_REUSED','ACTIVE_NOT_HEALTHY','RETAINED_NOT_STOPPED','RETAINED_SIGNED_CARRIER','RETAINED_ORDER','RETAINED_CONFIG','ACTIVE_ANCHOR_DRIFT','HISTORICAL_SCOPE_DRIFT','ACTIVE_ROLLBACK_UNPROVED','RETAINED_STATE_DRIFT'))
class DiagnosticHold(ValueError):
 def __init__(self,code):self.code=code;super().__init__('EXACT_RETAINED_READBACK_HOLD')
def need(ok,code=None):
 if not ok:
  if code in CRITICAL_REASONS:raise DiagnosticHold(code)
  raise ValueError('EXACT_RETAINED_READBACK_HOLD')
def raw_source():
 p=ROOT/'update.py';need(p.resolve(strict=True)==p)
 for q in (P('/'),P('/opt'),ROOT):
  st=q.lstat();need(stat.S_ISDIR(st.st_mode) and st.st_uid==0 and not st.st_mode&0o022 and not os.listxattr(q))
 st=p.lstat();need(stat.S_ISREG(st.st_mode) and st.st_uid==0 and st.st_nlink==1 and not st.st_mode&0o022 and 0<st.st_size<=1048576 and not os.listxattr(p))
 ident=lambda x:(x.st_dev,x.st_ino,x.st_mode,x.st_uid,x.st_gid,x.st_nlink,x.st_size,x.st_mtime_ns,x.st_ctime_ns)
 with os.fdopen(os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:
  a=os.fstat(f.fileno());raw=f.read(1048577);b=os.fstat(f.fileno());need(not os.listxattr(f.fileno()))
 need(ident(st)==ident(a)==ident(b)==ident(p.lstat()) and len(raw)==st.st_size and hashlib.sha256(raw).hexdigest()==PIN)
 return p,raw
def canonical(v):return json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode()
def sha(raw):return hashlib.sha256(raw).hexdigest()
def without_clock(v):return {k:x for k,x in v.items() if k!='checked_at'}
def scope_snapshot(u,legacy):
 # Existing authenticated route module set, exact immutable V2 history and
 # current committed V3 journal. No writes or projected rollback invocation.
 scope=sys.modules['route_scope_migration'];core=sys.modules['route_core_v3'];generation=sys.modules['route_generation_v3'];store=sys.modules['route_store']
 root=u.DATA/'route-journal'
 old=legacy.read(root/'route-state.json',65536,private=True)
 new=legacy.read(root/'route-state-v3.json',65536,private=True)
 mig=legacy.read(root/'route-scope-v3.json',65536,private=True)
 m=scope.record(store.strict(mig));v=core.validate_state(store.strict(new))
 need(m['phase']=='committed' and old==canonical(m['old_state']) and v['pending'] is None and v['prior_v2_sha256']==m['old_sha256'],'HISTORICAL_SCOPE_DRIFT')
 # Compare current peer vector only. Old V2 projectability/API slot
 # compatibility is not a prerequisite for current V3 ordinary rollback.
 projected={k:v['vector'][k] for k in m['old_vector']}
 try:legacy.read(root/scope.ROLLBACK,65536,private=True)
 except FileNotFoundError:pass
 else:need(False,'HISTORICAL_SCOPE_DRIFT')
 return {'old_sha256':sha(old),'current_sha256':sha(new),'migration_sha256':sha(mig),'historical_v2_vector':m['old_vector'],'current_v3_vector':v['vector'],'current_generation_sha256':generation.name(v['vector'])[4:],'historical_v2_projection_matches_current':canonical(m['old_vector'])==canonical(projected)}
def proof(u):
 stage("BOOTSTRAP_AUTH")
 legacy,module,manifest=u.load_legacy();legacy.safe(u.DATA,True,private=True);legacy.safe(u.ETC,True,private=True);legacy.auth_config(module);u.local_daemon(legacy)
 with contextlib.ExitStack() as locks:
  for name,p in zip(("LOCK_PATCH","LOCK_NEW","LOCK_API_BOOTSTRAP","LOCK_API_ADMIN","LOCK_TECHSHIFT","LOCK_EDGE"),(P('/run/dawn-patch.lock'),P('/run/dawn-new.lock'),P('/run/dawn-api-bootstrap.lock'),P('/run/dawn-api-admin.lock'),P('/var/lib/techshift-web-production/update.lock'),u.ETC/'install.lock')):
   stage(name)
   try:locks.enter_context(u.status_lock(legacy,p))
   except BlockingIOError:raise LockBusy() from None
  stage("SOURCE_ROUTE_ADMISSION")
  u.verify_installed_source(legacy,module,manifest);route=u.route_sources(legacy,manifest);route.update_admission(legacy)
  stage("JOURNAL_READ")
  journal=u.Journal(u.DATA/'state.json',legacy.read);s=journal.load();a=s['active'];p=s['previous'];now=int(time.time())
  stage("JOURNAL_EXPECTED")
  need(s['phase']=='stable','JOURNAL_PHASE');need(s['hold'] is False,'JOURNAL_HELD');need(s['pending'] is None,'JOURNAL_PENDING');need(p is not None,'RETAINED_MISSING')
  need(a['carrier']==ACTIVE,'ACTIVE_CARRIER');need(p['carrier']==PREVIOUS,'RETAINED_CARRIER');need(s['order']==[52838389105,1] and u.order(a)==(52838389105,1),'ACTIVE_ORDER');need(now<min(a['expires_at'],a['risk_expires_at'],p['expires_at'],p['risk_expires_at']),'RISK_OR_RELEASE_EXPIRED')
  stage("MODE")
  ops=u.LocalOps(legacy,module);ops.strict_mode=legacy.integration_module().mode_read(legacy)=='strict'
  # Full #33 active rollback contract, unchanged existing verifier.
  stage("SCOPE_HISTORICAL")
  scope=scope_snapshot(u,legacy)
  stage("ACTIVE_ANCHOR")
  anchor=u.runtime_anchor(legacy,module,journal,ops);need(anchor['carrier']==ACTIVE,'ACTIVE_CARRIER');need(anchor['healthy'] is True,'ACTIVE_NOT_HEALTHY')
  need(ops.rollback_ready(a) is True,'ACTIVE_ROLLBACK_UNPROVED')
  stage("SCOPE_PAIR")
  need(ops.record_scope(a)==3,'ACTIVE_SCOPE');need(ops.record_scope(p)==2,'RETAINED_SCOPE');need(a['container']!=p['container'],'CONTAINER_ID_REUSED')
  def stopped():
   obj=ops.checked(p,(u.rollback_name(p),));s=obj['State']
   need(s['Running'] is False and s['Pid']==0 and s['Status']=='exited','RETAINED_NOT_STOPPED')
   return (obj['Id'],obj['Image'],obj['Name'],s['Running'],s['Pid'],s['Status'],s['StartedAt'],s['FinishedAt'])
  stage("RETAINED_HISTORICAL_STOPPED")
  prior_state=stopped()
  stage("RETAINED_SIGNED_CARRIER")
  def signed_previous():
   old=u.read_carrier(legacy,module,p['carrier'],now,adoption=True,historical=True,pull=False)
   need(old['carrier']==PREVIOUS,'RETAINED_SIGNED_CARRIER');need(old['order']==u.order(p)==(52628419226,1),'RETAINED_ORDER');need(old['carrier_config']=='sha256:bbc821498b35ee4c403cc89af9e0cc70d2824209aa648661c27a95a78bd1654c','RETAINED_CONFIG')
   return {k:old[k] for k in ('carrier','carrier_config','carrier_sha256','rich','order')}
  old=signed_previous()
  stage("REPEATED_ACTIVE_ANCHOR")
  u.unchanged_journal(journal,s);need(scope_snapshot(u,legacy)==scope,'HISTORICAL_SCOPE_DRIFT')
  latest=u.runtime_anchor(legacy,module,journal,ops);need(canonical(without_clock(latest))==canonical(without_clock(anchor)),'ACTIVE_ANCHOR_DRIFT')
  need(ops.rollback_ready(a) is True,'ACTIVE_ROLLBACK_UNPROVED')
  stage("REPEATED_FENCE")
  need(stopped()==prior_state and canonical(signed_previous())==canonical(old),'RETAINED_STATE_DRIFT');u.unchanged_journal(journal,s);need(scope_snapshot(u,legacy)==scope,'HISTORICAL_SCOPE_DRIFT')
  stage("FINAL_CLOCK")
  checked=int(time.time());need(now<=anchor['checked_at']<=latest['checked_at']<=checked<=now+600 and checked<min(a['expires_at'],p['expires_at'],a['risk_expires_at'],p['risk_expires_at']))
  stage('LOCK_RELEASE')
  return {'schema':'edge-owner-direct-successor-runtime-v2','active':latest,'active_first_checked_at':anchor['checked_at'],'active_first_sha256':sha(canonical(anchor)),'active_container':a['container'],'active_scope':3,'active_rollback_ready':True,'previous_carrier':p['carrier'],'previous_carrier_config':old['carrier_config'],'previous_order':list(u.order(p)),'previous_container':p['container'],'previous_scope':2,'previous_stopped':True,'previous_retained_custody_verified':True,'previous_rollback_ready':False,'previous_rollback_status':'NOT_CURRENT_SELECTED_V2_SCOPE','historical_scope':scope,'pending':False,'hold':False,'checked_at':checked,'signing_authorized':False,'publication_authorized':False,'activation_authorized':False,'adoption_authorized':False,'execution_authorized':False}

def once():
 # Reauthenticate installed source and load a fresh exact updater per attempt.
 stage("INSTALLED_SOURCE")
 p,raw=raw_source();u=types.ModuleType('edge_retained_readonly');u.__file__=str(p);sys.modules[u.__name__]=u
 # Exact installed updater must set its own fixed runtime environment.
 stage("LOAD_EXACT_UPDATER")
 exec(compile(raw,str(p),'exec'),u.__dict__);os.environ.clear();os.environ.update(u.ENV)
 with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):out=proof(u)
 stage("FINAL_SOURCE")
 need(raw_source()==(p,raw));return out
def main():
 global LEVEL,REPORT
 stage("ARGUMENTS");need(sys.argv[1:] in ([],["--verbose"],["--debug"]))
 LEVEL=sys.argv[1][2:] if len(sys.argv)==2 else "normal";REPORT=sys.stderr
 stage("OWNER_IDENTITY");need(os.geteuid()==0)
 out=contention_retry(once);print(json.dumps(out,sort_keys=True,separators=(',',':')))
def reason(exc):
 # Fixed type vocabulary only, no exception values.
 if type(exc) is DiagnosticHold and exc.code in CRITICAL_REASONS:return exc.code
 known={LockBusy:'LOCK_BUSY',ValueError:'CHECK_FAILED',RuntimeError:'RUNTIME_HOLD',FileNotFoundError:'MISSING',PermissionError:'ACCESS_DENIED',BlockingIOError:'BUSY',OSError:'OS_ERROR',KeyError:'SCHEMA_FIELD',TypeError:'SCHEMA_TYPE',TimeoutError:'TIMEOUT',AttributeError:'SCHEMA_ATTRIBUTE'}
 if type(exc) in known:return known[type(exc)]
 name=type(exc).__name__
 return {'Hold':'EVIDENCE_HOLD','TimeoutExpired':'TIMEOUT','CalledProcessError':'COMMAND_FAILED'}.get(name,'OTHER')
def failure(exc):
 print('HOLD_EXACT_RETAINED_READBACK')
 print('EDGE_RETAINED_FAILURE_STAGE '+STAGE,file=sys.stderr)
 print('EDGE_RETAINED_FAILURE_REASON '+reason(exc),file=sys.stderr)
 if LEVEL=='debug':
  # Direct frame metadata only: no traceback source lines, paths, locals,
  # exception strings, command arguments, or raw diagnostic output.
  allow={'retained-check.py':'helper','edge-retained-check.py':'helper','edge-current-rollback-check.py':'helper','update.py':'updater','update_contract.py':'contract','install-edge.py':'adapter','route_local.py':'route-v2','route_local_v3.py':'route-v3','install_integration.py':'integration'}
  frames=[];tb=exc.__traceback__
  while tb is not None:
   frames.append([allow.get(P(tb.tb_frame.f_code.co_filename).name,'other'),tb.tb_lineno]);frames=frames[-12:];tb=tb.tb_next
  print('EDGE_RETAINED_FAILURE_FRAMES '+json.dumps(frames,separators=(',',':')),file=sys.stderr)
READY=True
def entrypoint():
 try:
  need(READY is True);main();return 0
 except Exception as exc:failure(exc);return 1
if __name__=='__main__':sys.exit(entrypoint())
