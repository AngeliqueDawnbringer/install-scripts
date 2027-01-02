"""Fixed source-adoption wait, exact published historical members preserved."""
import base64,contextlib,errno,hashlib,io,re,unittest
from pathlib import Path
from types import SimpleNamespace
ROOT=Path(__file__).resolve().parent
OLD='af41356782ac0c2d27ca24a873683b9013eeb518547f756ec837a2b1de557b7a'
NEW='6aa3babdd664f250547e81531ea7acd7d8aa117e6d1f5985e0f149efac6465f2'
def digest(b):return hashlib.sha256(b).hexdigest()
def members(raw):
 return {m.group(1).decode():base64.b64decode(m.group(3).replace(b'\n',b''),validate=True) for m in re.finditer(rb'base64 -d > "\$package/([^"]+)" <<\'(SOURCE_MEMBER_\d+)\'\n([\s\S]*?)\n\2\n',raw)}
class FixedRetry(unittest.TestCase):
 def setUp(self):
  old=(ROOT/'install-app-source-independent.sh').read_bytes();new=(ROOT/'install-app-source-fixed-retry.sh').read_bytes()
  self.assertEqual((digest(old),digest(new)),(OLD,NEW))
  a,b=members(old),members(new);self.assertEqual(set(a),set(b))
  self.assertEqual({k for k in a if a[k]!=b[k]},{'source-successor.py'})
  self.n={'__name__':'fixture'};exec(compile(b['source-successor.py'],'source-successor.py','exec'),self.n)
  self.now=0;self.sleeps=[];self.calls=0;self.releases=0;self.held=False;self.source=b'old';self.ids=(1,2);self.out=io.StringIO()
  self.n['time']=SimpleNamespace(monotonic=lambda:self.now,sleep=self.sleep)
  class Busy(BlockingIOError):pass
  self.Busy=Busy;self.m={'route_lock_snapshot':lambda:self.ids,'route_fence':self.fence,'route_acquire':self.acquire,'route_release_locks':self.release,'AppWriterBusy':Busy,'EDGE_LOCKS':()}
  self.events=[]
 def sleep(self,s):
  self.assertFalse(self.held);self.assertEqual(self.m['EDGE_LOCKS'],());self.sleeps.append(s);self.now+=s
 def fence(self):self.assertTrue(self.held)
 def release(self):self.held=False;self.m['EDGE_LOCKS']=();self.releases+=1
 def acquire(self):
  self.calls+=1
  if self.events:
   e=self.events.pop(0)
   if callable(e):e()
   elif isinstance(e,BaseException):raise e
   elif e=='busy':raise self.Busy(errno.EAGAIN,'busy')
  self.held=True;self.m['EDGE_LOCKS']=(1,2)
 def run_wait(self):
  with contextlib.redirect_stdout(self.out):self.n['acquire_source_locks'](self.m,lambda:self.source,(digest(b'old'),))
 def test_fixed_retry_then_acquire(self):
  self.events=['busy']*5
  self.run_wait();self.assertEqual(self.sleeps,[10]*5);self.assertEqual(self.calls,6);self.assertTrue(self.held)
  self.assertEqual(self.out.getvalue().count('retry_seconds=10'),5)
 def test_exact_deadline(self):
  self.events=['busy']*31
  with self.assertRaises(self.n['SourceBusy']):self.run_wait()
  self.assertEqual(self.sleeps,[10]*30);self.assertEqual(self.calls,30);self.assertEqual(self.now,300);self.assertFalse(self.held)
 def test_clipped_wait_and_late_acquire(self):
  def at299():
   self.now=299.5;raise self.Busy(errno.EWOULDBLOCK,'busy')
  self.events=[at299]
  with self.assertRaises(self.n['SourceBusy']):self.run_wait()
  self.assertEqual(self.sleeps,[.5]);self.assertEqual(self.calls,1)
  self.now=0;self.sleeps=[];self.calls=0
  self.events=['busy',lambda:setattr(self,'now',300)]
  with self.assertRaises(self.n['SourceBusy']):self.run_wait()
  self.assertEqual(self.sleeps,[10]);self.assertFalse(self.held);self.assertEqual(self.releases,1)
 def test_noncontention_and_custody(self):
  self.events=[PermissionError(errno.EACCES,'denied')]
  with self.assertRaises(PermissionError):self.run_wait()
  self.assertEqual(self.sleeps,[])
  def changed():
   self.ids=(1,3);raise self.Busy(errno.EAGAIN,'busy')
  self.events=[changed]
  with self.assertRaises(RuntimeError) as r:self.run_wait()
  self.assertNotIsInstance(r.exception,self.n['SourceBusy']);self.assertEqual(self.sleeps,[])
 def test_source_change_and_clock_rollback(self):
  def changed():
   self.source=b'foreign';raise self.Busy(errno.EAGAIN,'busy')
  self.events=[changed]
  with self.assertRaises(RuntimeError) as r:self.run_wait()
  self.assertNotIsInstance(r.exception,self.n['SourceBusy']);self.assertEqual(self.sleeps,[])
  self.source=b'old'
  def rollback():
   self.now=-1;raise self.Busy(errno.EAGAIN,'busy')
  self.events=[rollback]
  with self.assertRaises(RuntimeError) as r:self.run_wait()
  self.assertNotIsInstance(r.exception,self.n['SourceBusy']);self.assertEqual(self.sleeps,[])
if __name__=='__main__':unittest.main()
