"""Actual enabled fixture bootstrap, missing-lock boundary and real disposable transactions.
Never invoke a public installer main or resolve production paths; no external process access except test shell.
"""
import contextlib,fcntl,hashlib,io,os,pathlib,shlex,stat,subprocess,sys,tempfile,types,unittest
from unittest.mock import patch
from fixture_enabled import enable,unpack_fragment,sha,public_wrapper,public_block,restore_public,replace
P=pathlib.Path
HERE=P(__file__).resolve().parent
BASE=HERE.parent
WRAPPER_SHA='c8f7eb2f5fe73742975d03b092c199fff701ad64aa9a11addf711cff24fd1bd9'
FRAGMENT='dba8b26ef17a8c6cacbf5da000ce75088105fc22aded5e4bc10318e32ef71385'
ENTRY='22b6d90f47c9a0053cfa1a383eafd3b2ee6ad788cd56dc5604fe819e36aacd07'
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
def missing_lock(root):
 # Isolated process: actual entry, base/fresh, legacy package modules,
 # and normal modules all execute exact captured bytes. Project only
 # private-root ownership/location and fixed paths to disposable tree.
 entry_path=root/'normal-commission/normal-entry.py';b=entry_path.read_bytes();require(sha(b)==ENTRY)
 entry=types.ModuleType('fixture_enabled_entry');entry.__file__=str(entry_path);exec(compile(b,str(entry_path),'exec'),entry.__dict__)
 entry.SELF_RAW=b;entry.SELF_SHA=sha(b);entry.P=lambda v:root.parent if v=='/root' else P(v)
 real_lstat=P.lstat;loaded=[];real_load=entry.load;events=[]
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
   origroll=m.load_roll
   def load_roll(local,path):
    v,raw=origroll(local,path);v.trusted_read=read;op=v.load_package
    def load_package(path):
     out=op(path);adapter=out[1]
     adapter.LOCKS=tuple(root/'locks'/str(i) for i in range(4))
     adapter.dircheck=lambda p:require(p==root/'locks' and p.is_dir() and not p.is_symlink())
     adapter.os=types.SimpleNamespace(open=lambda p,*x:(events.append(str(p.name)),os.open(p,*x))[1],close=os.close,fstat=lambda fd:RootView(os.fstat(fd)),listxattr=os.listxattr,O_RDWR=os.O_RDWR,O_NOFOLLOW=os.O_NOFOLLOW,O_NONBLOCK=os.O_NONBLOCK)
     return out
    v.load_package=load_package;return v,raw
   m.load_roll=load_roll
  return m
 entry.load=load
 # Main only calls run_verified with captured command, no global argv drift.
 root.joinpath('locks').mkdir(mode=0o700)
 class OSProxy:
  def __getattr__(self,n):
   if n=='fstat':return lambda fd:RootView(os.fstat(fd))
   if n=='geteuid':return lambda:0
   if n=='environ':return {}
   return getattr(os,n)
 entry.os=OSProxy();entry.subprocess=types.SimpleNamespace(run=forbid,CalledProcessError=subprocess.CalledProcessError)
 with patch.object(P,'lstat',fake_lstat),patch.object(sys,'argv',[str(entry_path),'--commission','--debug']),contextlib.redirect_stdout(io.StringIO()) as out:
  try:entry.entrypoint()
  except SystemExit as exc:
   require(str(exc)=='HOLD_API_NORMAL_PAUSED_SOURCE_OR_LOCKS; stage=PAUSED_SOURCE_AND_LOCKS; reason=APP_LOCK_MISSING; no apply, role, pointer or timer action; immutable cache may have been fetched')
  else:raise RuntimeError('UNEXPECTED_COMMISSION')
 require(events==['0'] and not list((root/'locks').iterdir()) and 'api_normal_adoption' in loaded and 'normal_runtime' in loaded and 'normal_apply' in loaded and 'api_normal_cache_prefetch' in loaded)
 require('PASS_API_NORMAL_READ_ONLY_RECEIVE' not in out.getvalue())
 print('HOLD_API_NORMAL_PAUSED_SOURCE_OR_LOCKS; stage=PAUSED_SOURCE_AND_LOCKS; reason=APP_LOCK_MISSING; no apply, role, pointer or timer action; immutable cache may have been fetched',file=sys.stderr)
 raise SystemExit(1)
class Cases(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=P(self.temp.name);self.work=self.root/'.dawn-route-app.fixture';self.work.mkdir(mode=0o700)
  self.src=BASE/'api-normal-commission-held';self.data=enable(self.src)
  self.prospective=(BASE/'install-app-route-operational.sh') if (BASE/'install-app-route-operational.sh').is_file() else BASE/'install-app-route.sh'
  self.operational=self.prospective.read_bytes();self.assertEqual(sha(self.operational),'308c3e5579a31c602bd0f064e88258ff3c524c1f1924727cc47a5f509dfdcac3')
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
  (d/'test_stable_six.py').write_bytes((self.src/'test_stable_six.py').read_bytes())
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
 else:unittest.main()
