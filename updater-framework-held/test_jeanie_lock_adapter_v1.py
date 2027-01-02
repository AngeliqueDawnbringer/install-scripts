import ast,base64,fcntl,hashlib,os,re,tempfile,unittest
from pathlib import Path
import jeanie_lock_adapter_v1 as J
ROOT=Path(__file__).parent
WRAPPER_SHA="0f305f94ec4bcd1c58b44bef2c3c802d3b606a12bd1f02e103f7bb447862f094"
def actual_old():
 p=Path(os.environ["DAWN_TEST_FAMILY_WRAPPER"]);b=p.read_bytes()
 if J.sha(b"blob "+str(len(b)).encode()+b"\0"+b)!=WRAPPER_SHA:raise RuntimeError("fixture wrapper not exact")
 rows={n.decode():base64.b64decode(v) for n,m,v in re.findall(rb"base64 -d > \"\$package/([^\"\n]+)\" <<\x27([^\x27\n]+)\x27\n(.*?)\n\2\n",b,re.S)}
 r=rows["roll.py"]
 if J.sha(r)!=J.REVIEWED_OLD_ROLL_SHA:raise RuntimeError("fixture role source not exact")
 return r
class Bridge(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.r=Path(self.t.name)
  self.source=self.r/"roll.py";self.source.write_bytes(actual_old());self.source.chmod(0o700)
  self.abi=self.r/"controller_v1.py";self.abi.write_bytes((ROOT/"controller_v1.py").read_bytes());self.abi.chmod(0o600)
  self.paths=tuple(self.r/f"lock{i}" for i in range(2))
  for p in self.paths:p.touch(mode=0o600)
 def acquire(self,**kw):return J.verified_lock_scope(self.paths,self.source,self.abi,J.REVIEWED_OLD_ROLL_SHA,lineage=lambda p:self.assertEqual(p,self.r),uid=os.getuid(),gid=os.getgid(),**kw)
 def busy(self):
  fd=os.open(self.paths[1],os.O_RDWR);self.addCleanup(os.close,fd);fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB);return fd
 def free(self):
  fd=os.open(self.paths[0],os.O_RDWR)
  try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
  finally:os.close(fd)
 def test_actual_old_role_seams_and_pin(self):
  r=actual_old();a=ast.parse(r);names={n.name:n for n in a.body if isinstance(n,ast.FunctionDef)}
  self.assertTrue({"route_acquire_retry","route_fence","route_release_locks","route_lock_snapshot","lock_defer_source_guard"}<=set(names))
  span=ast.get_source_segment(r.decode(),names["route_acquire_retry"])
  self.assertIn("delay=min(10*attempt,remaining)",span);self.assertEqual(J.ROLE,"jeanie");self.assertEqual(J.LOCKS,(Path("/run/dawn-patch.lock"),Path("/run/dawn-new.lock")))
  self.assertEqual(J.sha((ROOT/"controller_v1.py").read_bytes()),J.FRAMEWORK_SHA)
 def test_fixed_three_retries_preserve_route_ofds(self):
  fd=self.busy();now=[0];sleeps=[]
  def sleep(n):
   self.free();sleeps.append(n);now[0]+=n
   if len(sleeps)==3:fcntl.flock(fd,fcntl.LOCK_UN)
  with self.acquire(clock=lambda:now[0],sleep=sleep) as (rows,fence):
   self.assertEqual(tuple(p for p,_,_ in rows),self.paths);self.assertEqual(len({i[:2] for _,_,i in rows}),2);fence()
  self.assertEqual(sleeps,[10]*3);self.free()
 def test_true_busy_timeout_and_no_body(self):
  self.busy();now=[0];sleeps=[]
  def sleep(n):self.free();sleeps.append(n);now[0]+=n
  with self.assertRaises(RuntimeError) as e:
   with self.acquire(clock=lambda:now[0],sleep=sleep):self.fail()
  self.assertEqual(getattr(e.exception,"exit_code",None),75);self.assertEqual(sleeps,[10]*30);self.free()
 def test_foreign_same_byte_source_wait_denied(self):
  self.busy();now=[0]
  def sleep(n):
   self.free();now[0]+=n;q=self.r/"foreign";q.write_bytes(self.source.read_bytes());q.chmod(0o700);os.replace(q,self.source)
  with self.assertRaises(J.Hold):
   with self.acquire(clock=lambda:now[0],sleep=sleep):self.fail()
  self.free()
 def test_framework_drift_and_held_public_scope(self):
  self.abi.write_bytes(b"foreign")
  with self.assertRaises(J.Hold):
   with self.acquire():self.fail()
  self.assertIs(J.READY,False)
  with self.assertRaises(J.Hold):
   with J.family_runtime_locks(lineage=lambda _:None,source_pin=J.REVIEWED_OLD_ROLL_SHA):self.fail()
if __name__=="__main__":unittest.main()
