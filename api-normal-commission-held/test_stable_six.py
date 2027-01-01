import ast,contextlib,errno,fcntl,os,stat,subprocess,sys,tempfile,time,types,unittest
from pathlib import Path
ROOT=Path(__file__).parent
def load_func(path,names,ns):
 tree=ast.parse(path.read_bytes());nodes=[x for x in tree.body if isinstance(x,ast.FunctionDef) and x.name in names];exec(compile(ast.Module(body=nodes,type_ignores=[]),str(path),'exec'),ns);return ns
N=types.SimpleNamespace(**load_func(ROOT/'normal-controller-v1/normal_receive.py',{'stable_app_lock_identity','stable_app_locks'},{'contextlib':contextlib}))
A=types.SimpleNamespace(**load_func(ROOT/'normal-adopt.py',{'source_app_locks'},{'contextlib':contextlib,'R':N}))
class View:
 def __init__(self,s):
  for k in ('st_dev','st_ino','st_mode','st_nlink','st_size','st_mtime_ns','st_ctime_ns'):setattr(self,k,getattr(s,k))
  self.st_uid=self.st_gid=0
class P:
 def __init__(self,p):self.p=p
 def __str__(self):return str(self.p)
 def __fspath__(self):return str(self.p)
 @property
 def parent(self):return self.p.parent
 def lstat(self):return View(self.p.lstat())
def need(v):
 if not v:raise RuntimeError('fixture custody hold')
class Race(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.root=Path(self.t.name);self.paths=[P(self.root/str(i)) for i in range(4)]
  for p in self.paths:p.p.write_bytes(b'old lock sentinel');p.p.chmod(0o600)
  self.acl=False;self.opened=[];self.closed=[]
  def op(p,*a):fd=os.open(p,*a);self.opened.append(fd);return fd
  def close(fd):self.closed.append(fd);os.close(fd)
  self.adapter=types.SimpleNamespace(LOCKS=tuple(self.paths),need=need,stat=stat,fcntl=fcntl,dircheck=lambda p:need(p==self.root and p.resolve()==p),os=types.SimpleNamespace(open=op,close=close,fstat=lambda fd:View(os.fstat(fd)),listxattr=lambda fd:['system.posix_acl_access'] if self.acl else os.listxattr(fd),O_RDWR=os.O_RDWR,O_NOFOLLOW=os.O_NOFOLLOW,O_NONBLOCK=os.O_NONBLOCK))
 def truncate_loser(self,p):
  code="import os,fcntl,sys;f=os.open(sys.argv[1],os.O_RDWR|os.O_TRUNC);\ntry:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)\nexcept BlockingIOError:sys.exit(75)\nelse:sys.exit(9)"
  r=subprocess.run([sys.executable,'-I','-B','-c',code,str(p)],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=10);self.assertEqual(r.returncode,75)
 def test_ordinary_upgrade_and_recovery_same_inode_losing_truncation(self):
  # Both ordinary upgrade and recovery share this exact retained context.
  for operation in ('ordinary','recovery'):
   p=self.paths[0];p.p.write_bytes(b'nonempty');before=p.p.stat()
   with N.stable_app_locks(self.adapter) as (fds,fence):
    self.truncate_loser(p);after=p.p.stat()
    self.assertEqual(before.st_ino,after.st_ino);self.assertNotEqual(before.st_size,after.st_size);self.assertEqual(N.stable_app_lock_identity(before),N.stable_app_lock_identity(after));fence(tuple(map(str,self.paths)));self.assertEqual(len(fds),4)
   self.assertEqual(len(self.opened),len(self.closed))
  # Exact V19 read-only retry, with one real busy fd and a test-only
  # monotonic clock/sleep releasing it. Commission uses the one-attempt
  # helper and must not sleep/retry under the same kernel contention.
  own=os.open(self.paths[2],os.O_RDWR);fcntl.flock(own,fcntl.LOCK_EX|fcntl.LOCK_NB);ticks=[0];sleeps=[]
  try:
   with self.assertRaises(BlockingIOError):
    with N.stable_app_locks(self.adapter):self.fail('commission unexpectedly acquired busy lock')
   def sleep(seconds):sleeps.append(seconds);ticks[0]+=seconds;fcntl.flock(own,fcntl.LOCK_UN)
   scope=load_func(ROOT/'normal-controller-v1/normal_receive.py',{'typed_boundary','app_lock_identity','normal_one_lock_attempt','normal_app_locks'},{'contextlib':contextlib,'errno':errno,'subprocess':subprocess,'time':types.SimpleNamespace(monotonic=lambda:ticks[0],sleep=sleep),'N':types.SimpleNamespace(need=lambda ok,*a:need(ok)),'AppFlockBusy':type('AppFlockBusy',(RuntimeError,),{})})
   with scope['normal_app_locks'](self.adapter) as (fds,fence):fence(tuple(map(str,self.paths)));self.assertEqual(len(fds),4)
   self.assertEqual(sleeps,[10])
  finally:os.close(own)
 def test_source_successor_late_hold_under_original_ofds(self):
  calls=[]
  def on_failure(fds,fence):fence(tuple(map(str,self.paths)));calls.append(tuple(os.fstat(fd).st_ino for fd in fds));self.assertEqual(len(self.closed),0)
  with self.assertRaisesRegex(RuntimeError,'synthetic late'):
   with A.source_app_locks(self.adapter,on_failure) as (fds,fence):
    self.truncate_loser(self.paths[2]);fence(tuple(map(str,self.paths)));raise RuntimeError('synthetic late')
  self.assertEqual(len(calls),1);self.assertEqual(len(self.closed),4)
 def test_replaced_inode_never_permits_late_write(self):
  calls=[]
  def on_failure(fds,fence):fence(tuple(map(str,self.paths)));calls.append('write')
  with self.assertRaises(RuntimeError):
   with A.source_app_locks(self.adapter,on_failure):
    p=self.paths[0].p;p.rename(p.with_suffix('.old'));p.touch(mode=0o600)
  self.assertFalse(calls);self.assertEqual(len(self.closed),4)
 def test_acl_mode_hardlink_fail(self):
  for mode in ('acl','mode','hardlink'):
   with self.assertRaises(RuntimeError):
    with N.stable_app_locks(self.adapter) as (fds,fence):
     p=self.paths[0].p
     if mode=='acl':self.acl=True
     elif mode=='mode':p.chmod(0o644)
     else:os.link(p,p.with_suffix('.link'))
     fence(tuple(map(str,self.paths)))
   self.acl=False;p.chmod(0o600)
   if p.with_suffix('.link').exists():p.with_suffix('.link').unlink()
 def test_all_exact_entrypoints_use_same_helper(self):
  for rel,fn in [('normal-controller-v1/normal_receive.py','normal_check'),('normal-entry.py','initial_probe'),('normal-roll.py','execute'),('normal-adopt.py','source_app_locks')]:
   astree=ast.parse((ROOT/rel).read_bytes());node=next(x for x in ast.walk(astree) if isinstance(x,ast.FunctionDef) and x.name==fn)
   calls=[ast.unparse(x.func) for x in ast.walk(node) if isinstance(x,ast.Call)]
   self.assertTrue(any(x.endswith('stable_app_locks') for x in calls));self.assertFalse(any(x.endswith('held_app_locks') for x in calls))
  entry=ast.parse((ROOT/'normal-entry.py').read_bytes());calls=[x for x in ast.walk(entry) if isinstance(x,ast.Call) and ast.unparse(x.func)=='C.normal_check']
  self.assertEqual(len(calls),2);self.assertEqual(sum(any(k.arg=='read_only_retry' and isinstance(k.value,ast.Constant) and k.value.value is True for k in x.keywords) for x in calls),1)
  probe=next(x for x in ast.walk(entry) if isinstance(x,ast.FunctionDef) and x.name=='full_probe');self.assertFalse(any(k.arg=='read_only_retry' for x in ast.walk(probe) if isinstance(x,ast.Call) for k in x.keywords))

if __name__=='__main__':unittest.main()
