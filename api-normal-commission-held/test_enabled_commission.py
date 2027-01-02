"""Actual enabled fixture bootstrap, missing-lock boundary and real disposable transactions.
Never invoke a public installer main or resolve production paths; no external process access except test shell.
"""
import base64,contextlib,fcntl,hashlib,io,json,os,pathlib,shlex,stat,subprocess,sys,tempfile,types,unittest
from unittest.mock import patch
from fixture_enabled import enable,unpack_fragment,sha,public_wrapper,public_block,restore_public,replace
P=pathlib.Path
HERE=P(__file__).resolve().parent
BASE=HERE.parent
WRAPPER_SHA='c8f7eb2f5fe73742975d03b092c199fff701ad64aa9a11addf711cff24fd1bd9'
FRAGMENT='13412f9134287e02d701bf72a442d1bf0910fae598c3d1243f10b542be78ea2a'
ENTRY='c6ed3e3374e25c7bbc786974e9d816bf0fd72fab6f327c3ec335860378ecd313'
def require(ok):
 if not ok:raise RuntimeError('FIXTURE_CUSTODY_HOLD')
class RootView:
 def __init__(self,x):
  for n in ('st_dev','st_ino','st_mode','st_nlink','st_size','st_mtime_ns','st_ctime_ns'):setattr(self,n,getattr(x,n))
  self.st_uid=self.st_gid=0
def read_file(root,p,cap=1048576):
 p=P(p);require(p.is_absolute() and p.resolve(strict=True)==p and p.is_relative_to(root))
 with os.fdopen(os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:
  a=os.fstat(f.fileno());require(stat.S_ISREG(a.st_mode) and a.st_uid==os.getuid() and a.st_nlink==1 and not a.st_mode&0o022 and 0<a.st_size<=cap);b=f.read(cap+1);z=os.fstat(f.fileno())
 ident=lambda x:(x.st_dev,x.st_ino,x.st_mode,x.st_uid,x.st_gid,x.st_nlink,x.st_size,x.st_mtime_ns,x.st_ctime_ns)
 require(len(b)==a.st_size and ident(a)==ident(z)==ident(p.lstat()));return b
def unpack(root,data,wrapper):
 fragment=unpack_fragment(data);require(sha(fragment)==FRAGMENT and sha(wrapper)==WRAPPER_SHA and wrapper.endswith(b'main "$@"\n'))
 script=root.parent/'fixture-unpack.sh';script.write_bytes(wrapper[:-len(b'main "$@"\n')]+fragment+b'unpack_api "$1"\nunpack_api_receive_held "$1"\nunpack_api_fresh_receive "$1"\nunpack_fixture_commission "$1"\n')
 subprocess.run(['/bin/bash',str(script),str(root)],check=True,capture_output=True,timeout=30,env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'})
 a=root/'normal-commission';require({str(x.relative_to(a)):x.read_bytes() for x in a.rglob('*') if x.is_file()}==data)
def missing_lock(root,variant="missing"):
 # Isolated process: actual entry, base/fresh, legacy package modules,
 # and normal modules all execute exact captured bytes. Project only
 # private-root ownership/location and fixed paths to disposable tree.
 entry_path=root/'normal-commission/normal-entry.py';b=entry_path.read_bytes();require(sha(b)==ENTRY)
 entry=types.ModuleType('fixture_enabled_entry');entry.__file__=str(entry_path);exec(compile(b,str(entry_path),'exec'),entry.__dict__)
 entry.SELF_RAW=b;entry.SELF_SHA=sha(b);entry.P=lambda v:root.parent if v=='/root' else P(v)
 real_lstat=P.lstat;loaded=[];real_load=entry.load;events=[];sleep_events=[];entered=[];body=[];held=[None];ticks=[0];stage_seen=[];holder_path=root/'locks'/'2';installed=root/'installed'
 receipt=json.loads((root/'normal-commission/normal-controller-v1/normal-target-receipt.json').read_bytes());receipt_raw=(root/'normal-commission/normal-controller-v1/normal-target-receipt.json').read_bytes()
 state_raw=b'{"active":"blue","order":[1,1],"previous":"green"}'
 state=installed/'state';current=installed/'roll.py'
 def before_stage(name):
  stage_seen.append(name)
  target={'initial_busy':'INITIAL_PREFETCH_READBACK','post_busy':'POST_PREFETCH_READBACK','post_replace':'POST_PREFETCH_READBACK','post_permission':'POST_PREFETCH_READBACK','final_busy':'SOURCE_COMMISSION_ACQUIRE','final_body_error':'SOURCE_COMMISSION_ACQUIRE'}.get(variant)
  if name==target and variant!='post_permission':
   require(held[0] is None);held[0]=os.open(holder_path,os.O_RDWR);fcntl.flock(held[0],fcntl.LOCK_EX|fcntl.LOCK_NB)
 def sleep(seconds):
  require(held[0] is not None and seconds==10)
  # Earlier subset MUST be released; exact same inode losing truncation is
  # a real kernel event. Check all other canonical lock OFDs obtainable.
  for f in (root/'locks').iterdir():
   if f==holder_path:continue
   with os.fdopen(os.open(f,os.O_RDWR),'rb') as fd:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
  old=holder_path.stat().st_ino
  q=subprocess.run([sys.executable,'-I','-B','-c',"import os,fcntl,sys;f=os.open(sys.argv[1],os.O_RDWR|os.O_TRUNC);\ntry:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)\nexcept BlockingIOError:sys.exit(75)\nelse:sys.exit(9)",str(holder_path)],capture_output=True,timeout=10)
  require(q.returncode==75 and holder_path.stat().st_ino==old)
  if variant=='post_replace':holder_path.rename(holder_path.with_name('retained'));holder_path.touch(mode=0o600)
  os.close(held[0]);held[0]=None;ticks[0]+=seconds;sleep_events.append(seconds)
 def verify(key,b,sig):
  require(key==sys.modules['api_route_authority_v3'].API_POLICY['key'])
  with tempfile.TemporaryDirectory(dir=root) as td:
   q=P(td);(q/'key').write_bytes(base64.b64decode(receipt['signer_public_der']));(q/'body').write_bytes(b);(q/'sig').write_bytes(sig)
   x=subprocess.run(['/usr/bin/openssl','pkeyutl','-verify','-rawin','-pubin','-keyform','DER','-inkey',str(q/'key'),'-in',str(q/'body'),'-sigfile',str(q/'sig')],capture_output=True,timeout=10)
   return x.returncode==0
 def runner(args,**kw):
  # Exact signed immutable metadata only, no real Docker invocation.
  require(variant!='missing' and args[0]=='/usr/bin/docker')
  role=receipt['roles'];carrier=receipt['carrier'];refs=[carrier['name']+'@'+carrier['digest'],*[x['name']+'@'+x['digest'] for x in role[:2]]]
  Pm=sys.modules['capacity_profile'];Tm=sys.modules['normal_target'];profile=dict(schema='api-runtime-profile-v1',revision=receipt['revision'],compose_blob=Tm.COMPOSE_BLOB,roles={k:dict(memory_bytes=Pm.MEMORY[k],command=list(Pm.COMMANDS[k])) for k in Pm.ROLES})
  labels={'org.opencontainers.image.revision':receipt['revision'],'net.dawn.broker-capability':'drone0-private-bootstrap-code-support-v1',Pm.LABEL:Pm.canon(profile).decode()}
  c=dict(Id=carrier['config_id'],RepoDigests=[refs[0]],Config=dict(Labels={'net.dawn.release':receipt['release_payload'],'net.dawn.signature':receipt['release_signature']}))
  im=dict(Id=role[0]['config_id'],RepoDigests=refs[1:],Config=dict(Labels=labels));images={refs[0]:c,refs[1]:im,refs[2]:im,role[0]['config_id']:im}
  if args[1:3]==['image','ls']:
   ref=next(x for x in refs if x.startswith(args[-1]+'@'));row=dict(Repository=args[-1],Digest=ref.rsplit('@',1)[1],ID=images[ref]['Id']);return types.SimpleNamespace(stdout=json.dumps(row).encode()+b'\n')
  require(args[1:3]==['image','inspect'] and args[3] in images)
  return types.SimpleNamespace(stdout=json.dumps([images[args[3]]]).encode())

 def fake_lstat(p):
  s=real_lstat(p);return RootView(s) if p==root or p.is_relative_to(root) else s
 def read(p,cap=1048576):
  # This is solely fixture root custody, using actual descriptor/metadata.
  with patch.object(P,'lstat',real_lstat):return read_file(root,p,cap)
 def forbid(*a,**kw):raise AssertionError('no external/host action allowed')
 def load(n,p,raw):
  m=real_load(n,p,raw);loaded.append(n)
  if n=='api_original_receive_checker':m.trusted_root_file=read
  elif n=='api_fresh_receive_adopter':
   orig=m.original
   def original(path):
    v=orig(path);v.Local.read=lambda _,p:read(p);v.Local.unit=forbid;return v
   m.original=original
   if variant!='missing':
    m.CURRENT=current;m.STATE=state;m.INTENT=installed/'old-intent';m.COMMITTED=installed/'old-committed';m.paused=lambda local:require(local.read(current)==(root/'candidate/canonical-roll.py').read_bytes())
   origroll=m.load_roll
   def load_roll(local,path):
    v,raw=origroll(local,path);v.trusted_read=read;op=v.load_package
    def load_package(path):
     out=op(path);adapter=out[1]
     adapter.LOCKS=tuple(root/'locks'/str(i) for i in range(4))
     adapter.dircheck=lambda p:require(p==root/'locks' and p.is_dir() and not p.is_symlink())
     def open_lock(p,*x):
      events.append(str(p.name))
      if variant=='post_permission' and stage_seen[-1]=='POST_PREFETCH_READBACK':raise PermissionError(13,'fixture denied')
      return os.open(p,*x)
     adapter.os=types.SimpleNamespace(open=open_lock,close=os.close,fstat=lambda fd:RootView(os.fstat(fd)),listxattr=os.listxattr,O_RDWR=os.O_RDWR,O_NOFOLLOW=os.O_NOFOLLOW,O_NONBLOCK=os.O_NONBLOCK)
     return out
    v.load_package=load_package;return v,raw
   m.load_roll=load_roll
  elif n=='normal_receive' and variant!='missing':
   m.time=types.SimpleNamespace(monotonic=lambda:ticks[0],sleep=sleep)
   def probe(*args,incumbent_only=False):
    fds,fence=args[14],args[15];fence(tuple(map(str,args[4].LOCKS)));entered.append(incumbent_only)
    args[12]();args[17]();fence(tuple(map(str,args[4].LOCKS)))
    result=dict(schema='api-normal-cache-preflight-v1' if incumbent_only else 'api-normal-stage-authority-v1',mode='NORMAL_UPGRADE',initial_state_sha256=m.F.sha(json.loads(state_raw)),mount_plan_sha256='b'*64,source={'manifest_sha256':'c'*64},activation_authorized=False,publication_authorized=False)
    if incumbent_only:result['incumbent_order']=[1,1]
    else:result.update(target={'receipt_sha256':m.NORMAL_RECEIPT_SHA},source_controller_applied=False)
    return result
   m.normal_check_locked=probe
  elif n=='normal_runtime' and variant!='missing':
   for k in ('SOURCE_INTENT','SOURCE_COMMITTED','SOURCE_WITNESS'):setattr(m,k,installed/k.lower())
  elif n=='api_normal_cache_prefetch' and variant!='missing':m.verify_key=verify
  elif n=='api_normal_adoption' and variant!='missing':
   def commission(*args,on_acquired):
    require(entered==[True,False])
    late=[]
    def on_failure(fds,fence):fence(tuple(map(str,args[4].LOCKS)));late.append(True)
    with m.source_app_locks(args[4],on_failure) as (fds,fence):
     on_acquired();fence(tuple(map(str,args[4].LOCKS)));body.append(True)
     if variant=='final_body_error':raise BlockingIOError(11,'fixture body failure')
    return {'fixture_source_body':True,'activation_authorized':False,'publication_authorized':False,'timer_started':False}
   m.commission=commission
  return m
 entry.load=load
 # Main only calls run_verified with captured command, no global argv drift.
 root.joinpath('locks').mkdir(mode=0o700)
 if variant!='missing':
  installed.mkdir(mode=0o700);current.write_bytes((root/'candidate/canonical-roll.py').read_bytes());state.write_bytes(state_raw)
  for i in range(4):(root/'locks'/str(i)).write_bytes(b'sentinel');(root/'locks'/str(i)).chmod(0o600)
  original_stage=entry.stage
  def stage(name):before_stage(name);original_stage(name)
  entry.stage=stage;entry.time=types.SimpleNamespace(time=lambda:receipt['observed_at'])
 class OSProxy:
  def __getattr__(self,n):
   if n=='fstat':return lambda fd:RootView(os.fstat(fd))
   if n=='geteuid':return lambda:0
   if n=='environ':return {}
   return getattr(os,n)
 entry.os=OSProxy();entry.subprocess=types.SimpleNamespace(run=forbid if variant=="missing" else runner,CalledProcessError=subprocess.CalledProcessError,TimeoutExpired=subprocess.TimeoutExpired)
 with patch.object(P,'lstat',fake_lstat),patch.object(sys,'argv',[str(entry_path),'--commission','--debug']),contextlib.redirect_stdout(io.StringIO()) as out:
  failure=None
  try:entry.entrypoint()
  except SystemExit as exc:failure=str(exc)
 if variant=='missing':
  if failure is None or 'APP_LOCK_MISSING' not in failure:raise RuntimeError(('fixture missing',failure,stage_seen,events,out.getvalue()))
  require(failure=='HOLD_API_NORMAL_PAUSED_SOURCE_OR_LOCKS; stage=PAUSED_SOURCE_AND_LOCKS; reason=APP_LOCK_MISSING; no apply, role, pointer or timer action; immutable cache may have been fetched')
  require(events==['0'] and not list((root/'locks').iterdir()) and 'api_normal_adoption' in loaded and 'normal_runtime' in loaded and 'normal_apply' in loaded and 'api_normal_cache_prefetch' in loaded)
  require('PASS_API_NORMAL_READ_ONLY_RECEIVE' not in out.getvalue())
  print(failure,file=sys.stderr);raise SystemExit(1)
 if variant!='missing' and failure is not None and not any(x in failure for x in ('APP_LOCK_ACQUISITION_CUSTODY','APP_LOCK_PERMISSION','SOURCE_COMMISSION_TRANSACTION')):raise RuntimeError(('fixture variant',variant,failure,entered,body,sleep_events,stage_seen,out.getvalue()))
 if variant in ('post_replace','post_permission'):
  reason='APP_LOCK_ACQUISITION_CUSTODY' if variant=='post_replace' else 'APP_LOCK_PERMISSION'
  require(failure=='HOLD_API_NORMAL_PAUSED_SOURCE_OR_LOCKS; stage=PAUSED_SOURCE_AND_LOCKS; reason='+reason+'; no apply, role, pointer or timer action; immutable cache may have been fetched')
  require(entered==[True] and not body and sleep_events==([10] if variant=='post_replace' else []))
 elif variant=='final_body_error':
  require(failure=='HOLD_API_NORMAL_SOURCE_COMMISSION_TRANSACTION; stage=SOURCE_COMMISSION_TRANSACTION; source transaction may have started; leave API timer paused; no role, pointer or timer action; immutable cache may have been fetched')
  require('DEBUG API_NORMAL_RECEIVE BlockingIOError' in out.getvalue() and entered==[True,False] and body==[True] and sleep_events==[10])
 else:
  require(failure is None and entered==[True,False] and body==[True] and sleep_events==[10] and 'fixture_source_body' in out.getvalue())
 require(held[0] is None and current.read_bytes()==(root/'candidate/canonical-roll.py').read_bytes())
 print('PASS_COMPOSED_'+variant)
class Cases(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=P(self.temp.name);self.work=self.root/'.dawn-route-app.fixture';self.work.mkdir(mode=0o700)
  self.src=BASE/'api-normal-commission-held';self.data=enable(self.src)
  self.prospective=(BASE/'install-app-route-operational.sh') if (BASE/'install-app-route-operational.sh').is_file() else BASE/'install-app-route.sh'
  self.operational=self.prospective.read_bytes();self.assertEqual(sha(self.operational),'be09d4018d4d24d6b7b2a15c231d1e8c4639a5410b15ae2d1662877b38ce7523')
  self.wrapper=restore_public(self.operational,self.data)
  self.old_wrapper=self.root/'exact-v19.sh';self.old_wrapper.write_bytes(self.wrapper)
  unpack(self.work,self.data,self.wrapper)
 def fixture_shell(self,enabled):
  # Execute actual prospective public shell main/selector/extraction after
  # replacing ONLY the test root and root-owned entry execution boundary.
  # Every other invocation refused before main; fixture never runs on host.
  self.assertIs(type(enabled),bool)
  dest=self.root/('.dawn-route-app.shell-'+str(enabled));script=self.root/('shell-'+str(enabled)+'.sh')
  self.assertFalse(dest.exists())
  q=lambda x:shlex.quote(str(x))
  block=public_block(self.data);self.assertEqual(public_wrapper(self.wrapper,self.data),self.operational)
  if not enabled:block=replace(block,b'    local ready=true\n',b'    local ready=false\n')
  root_guard=b'    [[ $EUID = 0 ]] || return 2\n    [[ -d /root && ! -L /root ]]\n    work=$(mktemp -d /root/.dawn-route-app.XXXXXXXX)\n    trap \'rm -rf -- "$work"\' EXIT\n'
  projected=('    work='+q(dest)+'\n    mkdir -m700 -- "$work"\n').encode()
  block=replace(block,root_guard,projected)
  line=next(x for x in block.splitlines() if b'SELF_RAW=b; SELF_SHA=expected' in x)
  # Exact raw enabled child still authenticated by fixture missing() loader.
  projected_exec=('    '+q(sys.executable)+' -B '+q(HERE/'test_enabled_commission.py')+' missing "$work"').encode()
  block=replace(block,line,projected_exec)
  for fn in ('unpack_api','unpack_api_receive_held','unpack_api_fresh_receive','unpack_api_normal_commission_held'):
   old=('    '+fn+' "$work"\n').encode();block=replace(block,old,old.rstrip(b'\n')+b' >/dev/null\n')
  raw=replace(self.operational,public_block(self.data),block)
  raw=replace(raw,b'\nmain() {\n',b'\nmain() {\n    [[ $# = 3 && $1 = api && $2 = --commission-normal && $3 = --debug ]] || return 2\n')
  script.write_bytes(raw)
  subprocess.run(['/bin/bash','-n',str(script)],check=True,timeout=10)
  p=subprocess.run(['/bin/bash',str(script),'api','--commission-normal','--debug'],capture_output=True,timeout=30)
  self.assertEqual(p.returncode,1,p.stderr.decode(errors='replace'));self.assertEqual(p.stdout,b'')
  if enabled:
   self.assertEqual(p.stderr,b'HOLD_API_NORMAL_PAUSED_SOURCE_OR_LOCKS; stage=PAUSED_SOURCE_AND_LOCKS; reason=APP_LOCK_MISSING; no apply, role, pointer or timer action; immutable cache may have been fetched\n')
   self.assertEqual({str(x.relative_to(dest/'normal-commission')):x.read_bytes() for x in (dest/'normal-commission').rglob('*') if x.is_file()},self.data)
   self.assertFalse(list((dest/'locks').iterdir()))
  else:
   self.assertEqual(p.stderr,b'HOLD_API_NORMAL_SOURCE_COMMISSION_NOT_AUTHORIZED; no source, role, vault or timer action\n');self.assertFalse(dest.exists())
  foreign=subprocess.run(['/bin/bash',str(script),'api','--apply-normal'],capture_output=True,timeout=10)
  self.assertEqual(foreign.returncode,2);self.assertEqual(foreign.stdout,b'')
 def test_enabled_dispatch_missing_lock(self):
  self.fixture_shell(True)
  self.fixture_shell(False)
 def test_actual_composed_pre_mutation_retry_and_failure_stages(self):
  for variant in ('initial_busy','post_busy','post_replace','post_permission','final_busy','final_body_error'):
   with self.subTest(variant=variant):
    dest=self.root/('.dawn-route-app.'+variant);dest.mkdir(mode=0o700);unpack(dest,self.data,self.wrapper)
    p=subprocess.run([sys.executable,'-B',str(HERE/'test_enabled_commission.py'),'scenario',str(dest),variant],capture_output=True,timeout=30)
    self.assertEqual(p.returncode,0,p.stderr.decode(errors='replace'));self.assertEqual(p.stdout,('PASS_COMPOSED_'+variant+'\n').encode())
 def test_actual_enabled_disposable_atomic_and_prefetch(self):
  # Reuse actual independently accepted source transaction fixtures, now
  # exact generated literal READY bytes and actual kernel boot ID.
  d=self.work/'normal-commission';orig=(self.src/'test_actual_late_hold.py').read_bytes()
  old=b"source_boot_id=lambda:'fixture-boot'"
  self.assertEqual(orig.count(old),1)
  orig=orig.replace(old,b"source_boot_id=lambda:Path('/proc/sys/kernel/random/boot_id').read_text('ascii').strip()")
  pin=b"obj,_=ops.committed();self.assertEqual(obj['source_identity'],list(L.identity(self.source.lstat())))"
  self.assertEqual(orig.count(pin),1)
  orig=orig.replace(pin,pin+b"\n      self.assertEqual(obj['boot_id'],Path('/proc/sys/kernel/random/boot_id').read_text('ascii').strip())\n      with patch.object(roll,'source_boot_id',return_value='00000000-0000-0000-0000-000000000000'),self.assertRaisesRegex(RuntimeError,'NORMAL_BOOT_LOCKS'):ops.committed()")
  pin=b"self.assertFalse(result['activation_authorized']);self.assertFalse(self.intent.exists())"
  self.assertEqual(orig.count(pin),1)
  orig=orig.replace(pin,pin+b";self.assertFalse(result['timer_started']);self.assertFalse(result['publication_authorized'])")
  (d/'test_actual_late_hold.py').write_bytes(orig)
  # Existing held tests still run unchanged against inactive source.
  # Enabled fixture reuses the actual physical races and checks new admission.
  stable=(self.src/'test_stable_six.py').read_bytes()
  x=b"N=types.SimpleNamespace(**load_func(ROOT/'normal-controller-v1/normal_receive.py',{'stable_app_lock_identity','stable_app_locks'},{'contextlib':contextlib}))"
  y=b"N=types.SimpleNamespace(**load_func(ROOT/'normal-controller-v1/normal_receive.py',{'stable_app_lock_identity','stable_app_locks','typed_boundary','app_lock_identity','normal_one_lock_attempt','normal_app_locks'},{'contextlib':contextlib,'errno':errno,'subprocess':subprocess,'time':time,'N':types.SimpleNamespace(need=lambda ok,reason:None if ok else (_ for _ in ()).throw(RuntimeError('API_NORMAL_PLAN_'+reason))),'AppFlockBusy':type('AppFlockBusy',(RuntimeError,),{})}))"
  self.assertEqual(stable.count(x),1);stable=stable.replace(x,y)
  stable=stable.replace(b'with self.assertRaises(BlockingIOError):',b"with self.assertRaisesRegex(RuntimeError,'APP_FLOCK_BUSY'):")
  stable=stable.replace(b"self.assertTrue(any(x.endswith('stable_app_locks') for x in calls));",b"self.assertTrue(any(x.endswith(('stable_app_locks','normal_app_locks')) for x in calls));")
  stable=stable.replace(b"True for k in x.keywords) for x in calls),1)",b"True for k in x.keywords) for x in calls),2)")
  stable=stable.replace(b"self.assertFalse(any(k.arg=='read_only_retry' for x in ast.walk(probe)",b"self.assertTrue(any(k.arg=='read_only_retry' for x in ast.walk(probe)")
  (d/'test_stable_six.py').write_bytes(stable)
  (d/'test_prefetch_integration.py').write_bytes((self.src/'test_prefetch_integration.py').read_bytes())
  env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8','PYTHONDONTWRITEBYTECODE':'1','PYTHONPATH':str(d/'normal-controller-v1')+':'+str(self.work/'candidate'),'DAWN_TEST_INSTALLER_PATH':str(self.old_wrapper)}
  # Entire actual late custody/atomic suite plus prefetch cases excluding
  # the one deliberately held-readiness case already covered by V9.
  args=['test_actual_late_hold','test_stable_six','test_prefetch_integration.Tests.test_automatic_missing_only_and_full_reproof','test_prefetch_integration.Tests.test_cached_no_pull_and_drift_hold','test_prefetch_integration.Tests.test_foreign_returned_config_no_pull','test_prefetch_integration.Tests.test_arbitrary_cli_error_never_pulls']
  for flags in ([],['-O']):
   p=subprocess.run([sys.executable,'-B',*flags,'-m','unittest',*args],cwd=d,env=env,capture_output=True,timeout=60)
   self.assertEqual(p.returncode,0,p.stderr.decode(errors='replace'));self.assertIn(b'Ran 26 tests',p.stderr)
 def test_preserved_public_read_only_and_holds(self):
  self.assertEqual(sha(self.wrapper),WRAPPER_SHA);self.assertNotIn(b'--commission-normal',self.wrapper)
  self.assertEqual(restore_public(self.operational,self.data),self.wrapper)
  self.assertEqual(public_wrapper(self.wrapper,self.data),self.operational)
  p=subprocess.run(['/bin/bash',str(self.prospective),'api','--apply-normal'],capture_output=True,timeout=10)
  self.assertEqual(p.returncode,1);self.assertIn(b'NORMAL_APPLY_NOT_COMMISSIONED',p.stderr)
  # Receipt, target, existing V19 check unchanged; never run it on fixture host.
  self.assertEqual(self.data['normal-controller-v1/normal-target-receipt.json'],(self.src/'normal-controller-v1/normal-target-receipt.json').read_bytes())
  self.assertIn(b'ADOPT_READY=False',(self.src/'normal-entry.py').read_bytes())
if __name__=='__main__':
 if len(sys.argv)==3 and sys.argv[1]=='missing':missing_lock(P(sys.argv[2]))
 elif len(sys.argv)==4 and sys.argv[1]=='scenario':missing_lock(P(sys.argv[2]),sys.argv[3])
 else:unittest.main()
