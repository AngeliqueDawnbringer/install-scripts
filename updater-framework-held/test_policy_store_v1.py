import fcntl,os,tempfile,unittest,stat,json
from pathlib import Path
from unittest.mock import patch
import controller_v1 as C,policy_store_v1 as S
def h(n):return f"{n:064x}"
class FixtureAnchor:
 # Separate disposable fixture witness, not production authority.
 def __init__(self,root):self.root=root
 def path(self,role):return self.root/(role+".anchor")
 def encode(self,x):
  from dataclasses import asdict
  return S.raw(dict(kind="head" if type(x) is S.AnchorHead else "pending",value=asdict(x)))
 def read(self,role):
  p=self.path(role)
  if not p.exists():return None
  v=json.loads(p.read_bytes());a=v["value"]
  def head(h):return S.AnchorHead(**dict(h,identity=None if h["identity"] is None else tuple(h["identity"])))
  if v["kind"]=="head":return head(a)
  return S.AnchorPending(**dict(a,before=head(a["before"]),staged_identity=tuple(a["staged_identity"])))
 def write(self,role,x):
  p=self.path(role);tmp=p.with_suffix(".tmp")
  with tmp.open("xb") as f:f.write(self.encode(x));f.flush();os.fsync(f.fileno())
  os.replace(tmp,p);fd=os.open(self.root,os.O_RDONLY|os.O_DIRECTORY)
  try:os.fsync(fd)
  finally:os.close(fd)
  return x
 def genesis(self,role,receipt):
  marker=self.root/(role+".genesis")
  if self.read(role) is not None or marker.exists() or receipt!=h(100):raise S.StoreHold("fixture genesis denied")
  with marker.open("xb") as f:f.write(receipt.encode());f.flush();os.fsync(f.fileno())
  return self.write(role,S.AnchorHead(role,receipt,0,None,None,None))
 def begin(self,head,pending):
  if self.read(head.role)!=head or pending.before!=head or not pending.valid():raise S.Conflict("fixture anchor CAS")
  return self.write(head.role,pending)
 def commit(self,pending,head):
  if self.read(head.role)!=pending or not head.valid() or (head.generation,head.file_sha256,head.history_sha256,head.identity[:8])!=(pending.generation,pending.file_sha256,pending.history_sha256,pending.staged_identity):raise S.Conflict("fixture anchor CAS")
  return self.write(head.role,head)
 def reconcile(self,pending,head,proof):
  if not proof.valid() or proof.pending_sha256!=S.anchor_digest(pending) or proof.evidence_sha256!=h(101) or self.read(head.role)!=pending:raise S.StoreHold("fixture recovery denied")
  if proof.disposition=="commit-observed-new":return self.commit(pending,head)
  if head!=pending.before:raise S.StoreHold("fixture abort denied")
  return self.write(head.role,head)
class State(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.root=Path(self.t.name)
  for role in ("api","web"): (self.root/(role+".lock")).touch(mode=0o600)
  self.a=tempfile.TemporaryDirectory();self.addCleanup(self.a.cleanup);self.anchor_root=Path(self.a.name);self.anchor=FixtureAnchor(self.anchor_root)
  for role in ("api","web"):self.anchor.genesis(role,h(100))
  self.p=self.root/"api.json";self.store=self.make("api")
 def make(self,role,**kw):return S.Store(self.root,role,anchor=self.anchor,genesis_sha256=h(100),lineage=lambda x:self.assertEqual(x,self.root),uid=os.getuid(),gid=os.getgid(),**kw)
 def initial(self):return self.store.read()
 def observed(self,reason=C.Reason.LOCK_BUSY_TIMEOUT,boot=1):return self.store.observe(self.store.read(),h(boot),reason,fresh_target=True)
 def test_exact_history_and_mode(self):
  empty=self.initial();self.assertEqual(empty,S.Snapshot(0,None,None));a=self.store.observe(empty,h(1),C.Reason.LOCK_BUSY_TIMEOUT,fresh_target=True);self.assertEqual(a.snapshot,self.store.read());self.assertEqual(a.decision.delay_seconds,120)
  b=self.observed();self.assertEqual(b.decision.delay_seconds,300);self.assertEqual(b.snapshot.generation,2);self.assertEqual(stat.S_IMODE(self.p.stat().st_mode),0o600);events,record=S.replay("api",self.p.read_bytes());self.assertEqual(len(events),2);self.assertEqual(record,b.snapshot.record);self.assertEqual(S.sha(self.p.read_bytes()),b.snapshot.file_sha256)
 def test_hard_reboot_and_resolution(self):
  self.observed(C.Reason.MANUAL_HOLD);self.observed(C.Reason.INTEGRITY_HOLD);b=self.observed(boot=2);self.assertEqual(b.decision.delay_seconds,120);self.assertEqual(b.snapshot.record.unresolved,{C.Reason.MANUAL_HOLD,C.Reason.INTEGRITY_HOLD});self.assertEqual(b.snapshot.record.total,3)
  self.assertEqual(b.decision.action,"read-only-reevaluate")
  r=C.Resolution(C.Reason.MANUAL_HOLD,C.retry_digest(b.snapshot.record),h(3),h(4));a=self.store.resolve(b.snapshot,r);self.assertIsNone(a.decision);self.assertEqual(a.snapshot.record.unresolved,{C.Reason.INTEGRITY_HOLD})
  self.assertEqual(self.observed().decision.action,"read-only-reevaluate");q=self.store.read();r=C.Resolution(C.Reason.INTEGRITY_HOLD,C.retry_digest(q.record),h(5));self.store.resolve(q,r);self.assertEqual(self.observed().decision.action,"retry-eligible-after-fresh-admission");self.assertEqual(len(S.replay("api",self.p.read_bytes())[0]),7)
 def test_stale_compare_and_swap(self):
  first=self.initial();self.observed();before=self.p.read_bytes()
  with self.assertRaises(S.Conflict):self.store.observe(first,h(1),C.Reason.INTEGRITY_HOLD)
  self.assertEqual(self.p.read_bytes(),before)
 def test_corruption_noncanonical_duplicate_foreign(self):
  self.observed();good=self.p.read_bytes();data=json.loads(good)
  for b in (good+b"\n",b'{"role":"api","role":"api"}',b'{"bad":NaN}',S.raw(dict(data,role="web")),S.raw(dict(data,record_sha256=h(9))),S.raw(dict(data,generation=True))):
   self.p.write_bytes(b)
   with self.assertRaises(S.StoreHold):self.store.read()
   self.assertEqual(self.p.read_bytes(),b)
 def test_history_arguments_and_decision_chain_bound(self):
  self.store.observe(self.initial(),h(1),C.Reason.LOCK_BUSY_TIMEOUT,fresh_target=False,exact_rollback=False);self.observed();good=self.p.read_bytes();v=json.loads(good)
  for field in ("fresh_target","exact_rollback"):
   x=json.loads(good);x["history"][0]["event"][field]=True
   # Historical arguments can leave terminal reduced RetryRecord unchanged.
   prior=None
   for row in x["history"]:prior,_=S.apply_event(prior,row["event"])
   self.assertEqual(C.retry_digest(prior),v["record_sha256"]);self.p.write_bytes(S.raw(x))
   with self.assertRaises(S.StoreHold):self.store.read()
   x= json.loads(good);row=x["history"][0];row["decision"]["action"]="retry-eligible-after-fresh-admission";self.p.write_bytes(S.raw(x))
   with self.assertRaises(S.StoreHold):self.store.read()
  x=json.loads(good);x["history"][1]["previous_event_sha256"]=h(99);self.p.write_bytes(S.raw(x))
  with self.assertRaises(S.StoreHold):self.store.read()
  self.p.write_bytes(good);self.assertEqual(len(S.replay("api",good)[0]),2)
  with self.assertRaises(S.StoreHold):self.store.read()
 def test_no_follow_fifo_hardlink_and_acl(self):
  foreign=self.root/"foreign";foreign.write_bytes(b"private");foreign.chmod(0o600)
  self.p.symlink_to(foreign)
  with self.assertRaises(S.StoreHold):self.store.read()
  self.p.unlink();os.mkfifo(self.p,0o600)
  with self.assertRaises(S.StoreHold):self.store.read()
  self.p.unlink();os.link(foreign,self.p)
  with self.assertRaises(S.StoreHold):self.store.read()
  self.p.unlink();self.observed();real=os.listxattr
  def attrs(fd,*a,**kw):
   return ["system.posix_acl_access"] if isinstance(fd,int) and os.fstat(fd).st_ino==self.p.stat().st_ino else real(fd,*a,**kw)
  with patch.object(S.os,"listxattr",side_effect=attrs),self.assertRaises(S.StoreHold):self.store.read()
  self.assertEqual(foreign.read_bytes(),b"private")
 def test_pre_replace_crash_preserves_old_and_quarantines(self):
  self.observed();old=self.p.read_bytes();inode=self.p.stat().st_ino;expected=self.store.read();real=os.fsync
  def fail(fd):
   if stat.S_ISREG(os.fstat(fd).st_mode):raise OSError("fixture")
   return real(fd)
  with patch.object(S.os,"fsync",side_effect=fail),self.assertRaises(S.StoreHold):self.store.observe(expected,h(1),C.Reason.MANUAL_HOLD)
  self.assertEqual((self.p.read_bytes(),self.p.stat().st_ino),(old,inode));self.assertEqual(len(list(self.root.glob(".api.policy-*"))),1)
  with self.assertRaises(S.StoreHold):self.store.read()
 def test_post_replace_fsync_hold_no_undo(self):
  self.observed();expected=self.store.read();old=self.p.read_bytes();real=os.fsync
  def fail(fd):
   if stat.S_ISDIR(os.fstat(fd).st_mode) and os.fstat(fd).st_ino==self.root.stat().st_ino:raise OSError("fixture")
   return real(fd)
  with patch.object(S.os,"fsync",side_effect=fail),self.assertRaises(S.AmbiguousCommit):self.store.observe(expected,h(1),C.Reason.MANUAL_HOLD)
  self.assertNotEqual(self.p.read_bytes(),old);pending=self.anchor.read("api");self.assertIsInstance(pending,S.AnchorPending)
  with self.assertRaises(S.PendingAnchor):self.store.read()
  with self.assertRaises(S.StoreHold):self.store.reconcile(S.RecoveryProof(S.anchor_digest(pending),h(999),"commit-observed-new"))
  snapshot=self.store.reconcile(S.RecoveryProof(S.anchor_digest(pending),h(101),"commit-observed-new"));self.assertEqual(snapshot.record.unresolved,{C.Reason.MANUAL_HOLD});self.assertEqual(self.make("api").read().generation,2)
 def test_last_before_replace_foreign_name_is_not_overwritten(self):
  self.observed();e=self.store.read();real=os.listxattr;foreign=b"foreign";replaced=[False]
  def attrs(fd,*a,**kw):
   if isinstance(fd,int) and not replaced[0] and any(x for x in self.root.glob(".api.policy-*")) and os.fstat(fd).st_ino==self.p.stat().st_ino:
    replaced[0]=True;q=self.root/"substitute";q.write_bytes(foreign);q.chmod(0o600);os.replace(q,self.p)
   return real(fd,*a,**kw)
  with patch.object(S.os,"listxattr",side_effect=attrs),self.assertRaises(S.StoreHold):self.store.observe(e,h(1),C.Reason.MANUAL_HOLD)
  self.assertTrue(replaced[0]);self.assertEqual(self.p.read_bytes(),foreign)
 def test_post_replace_foreign_same_bytes_hold(self):
  self.observed();e=self.store.read();old_inode=self.p.stat().st_ino;real=os.fsync;changed=[False]
  def sync(fd):
   if stat.S_ISDIR(os.fstat(fd).st_mode) and self.p.stat().st_ino!=old_inode and not changed[0]:
    changed[0]=True;q=self.root/"foreign";q.write_bytes(self.p.read_bytes());q.chmod(0o600);os.replace(q,self.p)
   return real(fd)
  with patch.object(S.os,"fsync",side_effect=sync),self.assertRaises(S.AmbiguousCommit):self.store.observe(e,h(1),C.Reason.MANUAL_HOLD)
  self.assertTrue(changed[0]);self.assertEqual(S.replay("api",self.p.read_bytes())[1].unresolved,{C.Reason.MANUAL_HOLD})
 def test_late_shared_final_fence_foreign_same_bytes_hold(self):
  self.observed();expected=self.store.read();real=os.listxattr;rename=os.replace;post=[False];count=[0];foreign_inode=[];lock_inode=(self.root/"api.lock").stat().st_ino
  def dest(*a,**kw):
   r=rename(*a,**kw)
   if a[1]=='api.json':post[0]=True
   return r
  def attrs(fd,*a,**kw):
   if post[0] and isinstance(fd,int) and os.fstat(fd).st_ino==lock_inode:
    count[0]+=1
    if count[0]==9:
     q=self.root/"late-foreign";q.write_bytes(self.p.read_bytes());q.chmod(0o600);foreign_inode.append(q.stat().st_ino);rename(q,self.p)
   return real(fd,*a,**kw)
  with patch.object(S.os,"replace",side_effect=dest),patch.object(S.os,"listxattr",side_effect=attrs),self.assertRaises(S.AmbiguousCommit):self.store.observe(expected,h(1),C.Reason.MANUAL_HOLD)
  self.assertEqual(len(foreign_inode),1);self.assertEqual(self.p.stat().st_ino,foreign_inode[0]);self.assertEqual(S.replay("api",self.p.read_bytes())[1].unresolved,{C.Reason.MANUAL_HOLD})
 def test_actual_child_conflicting_update(self):
  expected=self.initial();pid=os.fork()
  if pid==0:
   try:self.make("api").observe(expected,h(1),C.Reason.INTEGRITY_HOLD);os._exit(0)
   except BaseException:os._exit(1)
  _,status=os.waitpid(pid,0);self.assertEqual(os.waitstatus_to_exitcode(status),0);before=self.p.read_bytes()
  with self.assertRaises(S.Conflict):self.store.observe(expected,h(1),C.Reason.MANUAL_HOLD)
  self.assertEqual(self.p.read_bytes(),before);self.assertEqual(self.store.read().record.unresolved,{C.Reason.INTEGRITY_HOLD})
 def test_separate_role_contention(self):
  lock=os.open(self.root/"api.lock",os.O_RDWR);self.addCleanup(os.close,lock);fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);now=[0];sleeps=[]
  def sleep(n):sleeps.append(n);now[0]+=n
  blocked=self.make("api",clock=lambda:now[0],sleep=sleep);w=self.make("web");e=w.read();r=w.observe(e,h(1),C.Reason.LOCK_BUSY_TIMEOUT);self.assertEqual(r.snapshot.generation,1)
  with self.assertRaises(C.Deferred):blocked.read()
  self.assertEqual(sleeps,[10]*30);self.assertFalse(self.p.exists());self.assertEqual(w.read().generation,1)
 def test_history_capacity_no_drop(self):
  self.observed();before=self.p.read_bytes();e=self.store.read()
  with patch.object(S,"MAX_HISTORY",1),self.assertRaises(S.StoreHold):self.store.observe(e,h(1),C.Reason.MANUAL_HOLD)
  self.assertEqual(self.p.read_bytes(),before)
 def test_missing_and_coherent_prefix_cannot_reset_hard_veto(self):
  self.observed();old=self.p.read_bytes();self.observed(C.Reason.INTEGRITY_HOLD);head=self.anchor.read("api");self.assertEqual(head.generation,2)
  self.p.write_bytes(old)
  with self.assertRaises(S.StoreHold):self.make("api").read()
  self.p.unlink()
  with self.assertRaises(S.StoreHold):self.make("api").read()
  self.assertEqual(self.anchor.read("api"),head)
 def test_no_implicit_genesis_or_anchor_reset(self):
  self.anchor.path("api").unlink()
  with self.assertRaises(S.StoreHold):self.store.read()
  self.assertFalse(self.p.exists())
  with self.assertRaises(S.StoreHold):self.anchor.genesis("api",h(99))
  with self.assertRaises(S.StoreHold):self.anchor.genesis("api",h(100))
  self.assertFalse(self.p.exists())
 def test_after_genesis_dual_local_loss_does_not_recommission(self):
  self.observed(C.Reason.INTEGRITY_HOLD);self.p.unlink();self.anchor.path("api").unlink()
  with self.assertRaises(S.StoreHold):self.store.read()
  with self.assertRaises(S.StoreHold):self.anchor.genesis("api",h(100))
  self.assertTrue((self.anchor_root/"api.genesis").exists())
 def test_wrong_genesis_pin_denied(self):
  foreign=S.Store(self.root,"api",anchor=self.anchor,genesis_sha256=h(999),lineage=lambda x:self.assertEqual(x,self.root),uid=os.getuid(),gid=os.getgid())
  with self.assertRaises(S.StoreHold):foreign.read()
 def test_pending_old_reconcile_requires_exact_authority(self):
  self.observed(C.Reason.INTEGRITY_HOLD);old=self.store.read();head=self.anchor.read("api");pending=S.AnchorPending(head,head.generation+1,h(201),h(202),head.identity[:8]);self.anchor.begin(head,pending)
  with self.assertRaises(S.PendingAnchor):self.store.read()
  with self.assertRaises(S.StoreHold):self.store.reconcile(S.RecoveryProof(S.anchor_digest(pending),h(99),"abort-observed-old"))
  with self.assertRaises(S.StoreHold):self.store.reconcile(S.RecoveryProof(S.anchor_digest(pending),h(101),"commit-observed-new"))
  self.assertEqual(self.store.reconcile(S.RecoveryProof(S.anchor_digest(pending),h(101),"abort-observed-old")),old);self.assertEqual(self.store.read().record.unresolved,{C.Reason.INTEGRITY_HOLD})
 def test_anchor_drift_after_pending_before_rename_denies_local_replace(self):
  self.observed(C.Reason.INTEGRITY_HOLD);expected=self.store.read();old=self.p.read_bytes();inode=self.p.stat().st_ino;prior=self.anchor.read("api");real_guard=self.store.dir_proof;real_replace=os.replace;drift=[False];local=[]
  def guard(*a,**kw):
   v=real_guard(*a,**kw)
   if not drift[0] and isinstance(self.anchor.read("api"),S.AnchorPending):
    drift[0]=True;self.anchor.write("api",prior)
   return v
  def replace(*a,**kw):
   if a[1]=="api.json":local.append(a)
   return real_replace(*a,**kw)
  with patch.object(self.store,"dir_proof",side_effect=guard),patch.object(S.os,"replace",side_effect=replace),self.assertRaises(S.AmbiguousCommit):self.store.observe(expected,h(1),C.Reason.MANUAL_HOLD)
  self.assertTrue(drift[0]);self.assertEqual(local,[]);self.assertEqual((self.p.read_bytes(),self.p.stat().st_ino),(old,inode));self.assertEqual(self.anchor.read("api"),prior);self.assertEqual(len(list(self.root.glob(".api.policy-*"))),1)
 def test_no_authority(self):self.assertIs(S.READY,False)
if __name__=="__main__":unittest.main()
