import contextlib,fcntl,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import controller_v1 as C
def h(n):return f"{n:064x}"
class Framework(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
  self.paths=tuple(self.root/f"role-{i}" for i in range(3))
  for p in self.paths:p.touch(mode=0o600)
 def acquire(self,**kw):
  return C.app_locks(self.paths,lineage=lambda p:self.assertEqual(p,self.root),uid=os.getuid(),gid=os.getgid(),**kw)
 def busy(self,index=1):
  fd=os.open(self.paths[index],os.O_RDWR);self.addCleanup(os.close,fd);fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB);return fd
 def prove_free(self,index):
  fd=os.open(self.paths[index],os.O_RDWR)
  try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
  finally:os.close(fd)
 def test_no_busy_exact_locks(self):
  with self.acquire() as (fds,fence):self.assertEqual(len(fds),3);fence()
  for i in range(3):self.prove_free(i)
 def test_busy_fixed10_then_success(self):
  fd=self.busy();now=[0];waits=[];reports=[]
  def sleep(n):
   self.prove_free(0);waits.append(n);now[0]+=n
   if len(waits)==3:fcntl.flock(fd,fcntl.LOCK_UN)
  with self.acquire(clock=lambda:now[0],sleep=sleep,report=lambda *a:reports.append(a)) as (_,fence):fence()
  self.assertEqual(waits,[10]*3);self.assertEqual(reports,[(10,300),(10,290),(10,280)])
 def test_genuine_busy_budget(self):
  self.busy();now=[0];waits=[]
  def sleep(n):self.prove_free(0);waits.append(n);now[0]+=n
  with self.assertRaises(C.Deferred) as e:
   with self.acquire(clock=lambda:now[0],sleep=sleep):self.fail()
  self.assertEqual((e.exception.reason,e.exception.exit_code),(C.Reason.LOCK_BUSY_TIMEOUT,75));self.assertEqual(waits,[10]*30);self.prove_free(0)
 def test_deadline_without_busy_is_not_deferred(self):
  for times in ([0,300],[0,0,300]):
   with self.assertRaises(C.Hold) as e,patch.object(C.time,"sleep",side_effect=AssertionError()):
    with self.acquire(clock=iter(times).__next__):self.fail()
   self.assertNotIsInstance(e.exception,C.Deferred);self.assertEqual(e.exception.reason,C.Reason.LOCK_CUSTODY)
   for i in range(3):self.prove_free(i)
 def test_last_busy_path_replaced_hold(self):
  self.busy();now=[0];p=self.paths[0];backup=p.with_suffix(".old")
  def sleep(n):
   self.prove_free(0);now[0]=300;p.rename(backup);p.touch(mode=0o600)
  with self.assertRaises(C.Hold) as e:
   with self.acquire(clock=lambda:now[0],sleep=sleep):self.fail()
  self.assertNotIsInstance(e.exception,C.Deferred);self.assertEqual(e.exception.reason,C.Reason.LOCK_CUSTODY);self.assertTrue(backup.exists());self.assertNotEqual(p.stat().st_ino,backup.stat().st_ino)
 def test_last_busy_acl_hold(self):
  self.busy();now=[0];seen=[False];real=os.listxattr
  def sleep(n):now[0]=300;seen[0]=True
  def attrs(p,*a,**kw):return ["system.posix_acl_access"] if seen[0] and p==self.paths[0] else real(p,*a,**kw)
  with patch.object(C.os,"listxattr",side_effect=attrs),self.assertRaises(C.Hold) as e:
   with self.acquire(clock=lambda:now[0],sleep=sleep):self.fail()
  self.assertNotIsInstance(e.exception,C.Deferred);self.assertEqual(e.exception.reason,C.Reason.LOCK_CUSTODY)
 def test_clock_rollback_and_nonfinite(self):
  self.busy()
  for bad in (289,float("nan"),float("inf")):
   with self.assertRaises(C.Hold) as e:
    with self.acquire(clock=iter([0,0,290,bad]).__next__,sleep=lambda _:None):self.fail()
   self.assertEqual(e.exception.reason,C.Reason.CLOCK_CUSTODY);self.assertNotIsInstance(e.exception,C.Deferred)
 def test_permission_no_retry(self):
  with patch.object(C.fcntl,"flock",side_effect=PermissionError(13,"denied")),self.assertRaises(C.Hold) as e:
   with self.acquire(sleep=lambda _:self.fail()):self.fail()
  self.assertEqual(e.exception.reason,C.Reason.LOCK_CUSTODY);self.assertNotIsInstance(e.exception,C.Deferred)
 def test_no_mutating_open_or_symlink(self):
  p=self.paths[0];foreign=self.root/"foreign";foreign.write_bytes(b"untouched");p.unlink();p.symlink_to(foreign)
  with self.assertRaises(C.Hold):
   with self.acquire(sleep=lambda _:self.fail()):self.fail()
  self.assertEqual(foreign.read_bytes(),b"untouched")
 def test_body_failure_never_retried(self):
  with self.assertRaisesRegex(RuntimeError,"body"):
   with self.acquire(sleep=lambda _:self.fail()):raise RuntimeError("body")
  for i in range(3):self.prove_free(i)
 def test_backoff_cap_and_reboot(self):
  prev=None;seen=[]
  for i in range(20):
   d=C.next_retry(prev,h(1),C.Reason.LOCK_BUSY_TIMEOUT,fresh_target=True);prev=d.record;seen.append(d.delay_seconds);self.assertEqual(d.action,"retry-eligible-after-fresh-admission")
  self.assertEqual(seen[:12],list(C.BACKOFF));self.assertEqual(seen[-1],172800)
  d=C.next_retry(prev,h(2),C.Reason.LOCK_BUSY_TIMEOUT,fresh_target=True);self.assertEqual((d.delay_seconds,d.record.total),(120,21))
 def test_no_blind_health_or_integrity_retry(self):
  for reason in (C.Reason.MANUAL_HOLD,C.Reason.INTEGRITY_HOLD,C.Reason.UNKNOWN_STATE,C.Reason.LOCK_CUSTODY,C.Reason.CLOCK_CUSTODY,C.Reason.SOURCE_CUSTODY):
   d=C.next_retry(None,h(1),reason,fresh_target=True,exact_rollback=True);self.assertEqual(d.action,"read-only-reevaluate")
   d=C.next_retry(d.record,h(2),C.Reason.LOCK_BUSY_TIMEOUT,fresh_target=True);self.assertEqual(d.action,"read-only-reevaluate");self.assertIn(reason,d.record.unresolved);self.assertIs(d.record.reason,C.Reason.LOCK_BUSY_TIMEOUT)
  for fresh,rollback in ((False,False),(False,True),(True,False),(True,True)):
   d=C.next_retry(None,h(1),C.Reason.HEALTH_ROLLED_BACK,fresh_target=fresh,exact_rollback=rollback);self.assertEqual(d.action=="retry-eligible-after-fresh-admission",fresh and rollback)
 def test_combined_hard_holds_resolve_independently_both_orders(self):
  manual=C.Reason.MANUAL_HOLD;integrity=C.Reason.INTEGRITY_HOLD;busy=C.Reason.LOCK_BUSY_TIMEOUT
  for first,second in ((manual,integrity),(integrity,manual)):
   a=C.next_retry(None,h(1),first).record;b=C.next_retry(a,h(1),second).record
   self.assertEqual(b.unresolved,{manual,integrity});self.assertEqual(b.observed,{manual,integrity})
   c=C.next_retry(b,h(2),busy,fresh_target=True);self.assertEqual(c.delay_seconds,120);self.assertEqual(c.action,"read-only-reevaluate");self.assertEqual(c.record.unresolved,{manual,integrity});self.assertEqual(c.record.observed,{manual,integrity,busy})
   for reason in (manual,integrity):
    p=c.record;r=C.Resolution(reason,C.retry_digest(p),h(10),h(11) if reason is manual else None);q=C.resolve_hard(p,r)
    other=integrity if reason is manual else manual;self.assertEqual(q.unresolved,{other});self.assertEqual(q.observed,p.observed)
    d=C.next_retry(q,h(2),busy,fresh_target=True);self.assertEqual(d.action,"read-only-reevaluate");self.assertEqual(d.record.unresolved,{other})
    t=C.Resolution(other,C.retry_digest(d.record),h(12),h(13) if other is manual else None);e=C.resolve_hard(d.record,t);self.assertEqual(e.unresolved,frozenset());self.assertEqual({x.reason for x in e.resolutions},{manual,integrity})
    self.assertEqual(C.next_retry(e,h(2),busy,fresh_target=True).action,"retry-eligible-after-fresh-admission")
    f=C.next_retry(e,h(2),reason,fresh_target=True);self.assertEqual(f.record.unresolved,{reason});self.assertEqual(f.action,"read-only-reevaluate")
 def test_resolution_exact_binding_and_manual_approval(self):
  manual=C.Reason.MANUAL_HOLD;integrity=C.Reason.INTEGRITY_HOLD;p=C.next_retry(None,h(1),manual).record;q=C.next_retry(p,h(1),integrity).record
  for r in (C.Resolution(manual,C.retry_digest(q),h(2)),C.Resolution(manual,C.retry_digest(p),h(2),h(3)),C.Resolution(integrity,C.retry_digest(q),h(2),h(3)),C.Resolution(C.Reason.LOCK_BUSY_TIMEOUT,C.retry_digest(q),h(2)),C.Resolution(manual,C.retry_digest(q),"bad",h(3))):
   with self.assertRaises(C.Hold):C.resolve_hard(q,r)
  r=C.Resolution(manual,C.retry_digest(q),h(2),h(3));z=C.resolve_hard(q,r)
  with self.assertRaises(C.Hold):C.resolve_hard(z,r)
  self.assertEqual(z.unresolved,{integrity})
  malformed=C.RetryRecord(q.boot,q.step,q.total,q.reason,q.observed,frozenset({"MANUAL_HOLD",integrity}),q.resolutions)
  with self.assertRaises(C.Hold):C.next_retry(malformed,h(1),C.Reason.LOCK_BUSY_TIMEOUT)
 def test_exact_source_only(self):
  x=C.SourceIdentity(*map(h,range(1,6)));self.assertEqual(C.source_outcome(x,x,x),"SOURCE_ALREADY_CURRENT")
  with self.assertRaises(C.Hold):C.source_outcome(x,C.SourceIdentity(*map(h,range(2,7))),x)
 def test_role_reconciliation_no_mutation(self):
  x=C.RoleIdentity(h(1),h(2),True);y=C.RoleIdentity(h(3),h(4),False);expected={"public":x,"broker":y}
  for value,out in ((C.Presence.ABSENT,C.Reconcile.MISSING),(C.Presence.UNKNOWN,C.Reconcile.UNKNOWN),(C.RoleIdentity(h(3),h(9),False),C.Reconcile.FOREIGN),(y,C.Reconcile.EXACT)):
   self.assertEqual(C.reconcile_roles(expected,{"public":x,"broker":value}),{"public":C.Reconcile.EXACT,"broker":out})
  with self.assertRaises(C.Hold):C.reconcile_roles(expected,{"foreign":x})
 def test_no_operational_entry(self):self.assertIs(C.READY,False);self.assertEqual(C.ABI,1)
if __name__=="__main__":unittest.main()
