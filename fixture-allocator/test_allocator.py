import os,pathlib,tempfile,unittest,multiprocessing,socket,copy
from unittest.mock import patch
import allocator as A
def work(parent,state,pi,si,peer,tickets,request,q):
 try:q.put(('ok',A.Allocator(parent,state,pi,si,peer,tickets.__getitem__,lambda:1000,child_owner=(0,0)).request(peer,request)))
 except Exception as e:q.put(('hold',type(e).__name__))
class Tests(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);r=pathlib.Path(self.t.name)
  self.p=r/'scratch';self.p.mkdir(mode=0o710);self.s=r/'state';self.s.mkdir(mode=0o700)
  self.pi=A.identity(self.p.lstat());self.si=A.identity(self.s.lstat());self.peer=(os.getuid()+2000,os.getgid()+2000);self.store={};self.now=1000
 def core(self):return A.Allocator(self.p,self.s,self.pi,self.si,self.peer,self.store.__getitem__,lambda:self.now,child_owner=(0,0))
 def allocate(self):return self.core().request(self.peer,{'action':'allocate'})
 def grant(self,action,allocation=None,lease=None,attempt=1,previous=None,prev_e=None,expires=1100,run=55):
  t={'schema':'edge-fixture-trusted-ticket-v1','action':action,'repo':'AngeliqueDawnbringer/dawnbringer-edge','branch':'review/edge-api-runtime-successor-physical','head':'1'*64,'base':'2'*64,'tree':'3'*64,'fixture':'4'*64,'runner':'drone1-dawn-edge','run':run,'attempt':attempt,'issued':999,'expires':expires,'allocation':allocation,'lease':lease,'evidence':None if action=='reserve' else '5'*64,'previous_lease':previous,'previous_evidence':prev_e}
  raw=A.canonical(t);d=A.sha(raw);self.store[d]=raw;return {'action':action,'ticket':d}
 def reserve(self,a):return self.core().request(self.peer,self.grant('reserve',allocation=a['allocation']))
 def consume(self,r):return self.core().request(self.peer,self.grant('consume',lease=r['lease']))
 def test_offline_allocate_reserve_consume_restart_cleanup(self):
  a=self.allocate();self.assertFalse(a['execution_authorized']);r=self.reserve(a);self.assertEqual(r['status'],'reserved')
  consumed=self.consume(r);self.assertEqual(consumed['status'],'consumed');self.assertFalse(consumed['execution_authorized'])
  with self.assertRaises(A.Hold):self.consume(r)
  c=self.core().request(self.peer,self.grant('complete',lease=r['lease']));self.assertEqual(c['status'],'complete');self.assertFalse((self.p/r['child']).exists())
 def test_peer_must_not_own_service_state(self):
  for peer in ((self.si[2],self.peer[1]),(self.peer[0],self.si[3]),(self.si[2],self.si[3])):
   with self.assertRaisesRegex(A.Hold,'PEER_STATE_CUSTODY'):A.Allocator(self.p,self.s,self.pi,self.si,peer,self.store.__getitem__,lambda:self.now,child_owner=(0,0))
 def test_wall_clock_rollback_across_restart(self):
  self.allocate();self.now=1100;self.allocate();self.now=1001
  with self.assertRaisesRegex(A.Hold,'CLOCK_ROLLBACK'):self.allocate()
  self.assertEqual(A.parse((self.s/'clock.json').read_bytes())['last'],1100)
 def test_slow_consume_sticky_and_no_ready(self):
  a=self.allocate();r=self.reserve(a);original=A.replace
  def slow(fd,name,raw):
   original(fd,name,raw)
   if name=='run-55-1.json' and A.parse(raw)['status']=='consumed':self.now=1101
  with patch.object(A,'replace',slow):
   with self.assertRaisesRegex(A.Hold,'TICKET_EXPIRED_AFTER_WRITE'):self.consume(r)
  self.assertEqual(A.parse((self.s/'run-55-1.json').read_bytes())['status'],'consumed')
  self.now=1000
  with self.assertRaisesRegex(A.Hold,'CLOCK_ROLLBACK'):self.consume(r)
 def test_delivery_expiry_persisted_prevents_clock_revival(self):
  a=self.allocate();r=self.reserve(a);self.now=1101
  with self.assertRaisesRegex(A.Hold,'TICKET_EXPIRED_AFTER_WRITE'):self.core().delivery_fence(r)
  self.now=1000
  with self.assertRaisesRegex(A.Hold,'CLOCK_ROLLBACK'):self.consume(r)
 def test_slow_allocate_no_ready_after_expiry(self):
  original=A.replace
  def slow(fd,name,raw):
   original(fd,name,raw)
   if name.startswith('alloc-') and A.parse(raw)['status']=='allocated':self.now=1901
  with patch.object(A,'replace',slow):
   with self.assertRaisesRegex(A.Hold,'LEASE_EXPIRED_AFTER_WRITE'):self.allocate()
  self.assertEqual(len(os.listdir(self.p)),1)
 def test_wrong_peer_and_traversal_and_claim(self):
  for peer,request in [((self.peer[0]+1,self.peer[1]),{'action':'allocate'}),(self.peer,{'action':'allocate','path':'../etc'}),(self.peer,{'action':'reserve','ticket':'../root'}),(self.peer,{'action':'reserve','run':1})]:
   with self.assertRaises(A.Hold):self.core().request(peer,request)
  self.assertEqual(os.listdir(self.p),[])
 def test_quota_and_no_ticket(self):
  for _ in range(4):self.allocate()
  with self.assertRaises(A.Hold):self.allocate()
  with self.assertRaises(KeyError):self.core().request(self.peer,{'action':'reserve','ticket':'a'*64})
 def test_reuse_attempt_and_quarantine(self):
  a=self.allocate();r=self.reserve(a)
  with self.assertRaises(A.Hold):self.reserve(a)
  b=self.allocate();q=self.grant('reserve',allocation=b['allocation'],attempt=2,previous=r['lease'],prev_e='5'*64)
  with self.assertRaises(A.Hold):self.core().request(self.peer,q)
  self.core().request(self.peer,self.grant('quarantine',lease=r['lease']))
  n=self.core().request(self.peer,q);self.assertNotEqual(n['child'],r['child']);self.assertTrue((self.p/r['child']).exists())
 def test_failure_before_child_start_and_expiry(self):
  a=self.allocate();r=self.reserve(a);self.now=1101
  with self.assertRaises(A.Hold):self.consume(r)
  self.assertEqual(A.parse((self.s/'run-55-1.json').read_bytes())['status'],'reserved')
 def test_hostile_marker_and_child_rename_cannot_cleanup(self):
  a=self.allocate();r=self.reserve(a);self.consume(r);p=self.p/r['child'];marker=p/A.MARK;marker.write_bytes(b'hostile marker')
  with self.assertRaisesRegex(A.Hold,'CHILD_NOT_CLEAN'):self.core().request(self.peer,self.grant('complete',lease=r['lease']))
  self.assertEqual(marker.read_bytes(),b'hostile marker')
  # The root test process simulates malicious rename (builder cannot rename
  # root-parent child in actual protected policy). Exact identity still holds.
  marker.unlink();renamed=self.p/'other';p.rename(renamed);p.mkdir(mode=0o700)
  with self.assertRaisesRegex(A.Hold,'CHILD_IDENTITY'):self.core().request(self.peer,self.grant('complete',lease=r['lease']))
  self.assertTrue(p.exists());self.assertTrue(renamed.exists())
 def test_protected_root_ledger_and_child_policy(self):
  self.assertEqual((self.pi[2:],self.si[2:]),((0,0,0o710),(0,0,0o700)))
  a=self.allocate();p=self.p/a['child'];self.assertEqual(A.identity(p.lstat())[2:],(0,0,0o700));self.assertEqual(os.listdir(p),[])
  self.assertFalse(a['execution_authorized'])
  with self.assertRaisesRegex(A.Hold,'PROTECTED_POLICY'):A.production_policy(self.p,self.s,self.pi,self.si,(0,0),self.peer)
 def test_root_custody_path_and_mode_alias(self):
  alias=self.p.parent/'alias';alias.symlink_to(self.p,target_is_directory=True)
  with self.assertRaisesRegex(A.Hold,'DIRECTORY_IDENTITY'):A.safe_dir(alias,self.pi)
  self.s.chmod(0o770)
  with self.assertRaisesRegex(A.Hold,'DIRECTORY_IDENTITY'):self.allocate()
  self.s.chmod(0o700)
  self.assertFalse(self.allocate()['execution_authorized'])
 def test_unauthorized_marker_prevents_reserve_and_expiry(self):
  a=self.allocate();p=self.p/a['child'];m=p/A.MARK;m.write_bytes(b'foreign')
  with self.assertRaises(A.Hold):self.reserve(a)
  self.now=2000;self.allocate();self.assertEqual(m.read_bytes(),b'foreign')
 def test_expired_unassigned_retire_no_assigned_reap(self):
  a=self.allocate();b=self.allocate();r=self.reserve(b);self.now=2000
  self.allocate();self.assertFalse((self.p/a['child']).exists());self.assertTrue((self.p/r['child']).exists())
 def test_crash_after_claim_sticky_all_durable_transitions(self):
  for target,when in [('claim','after'),('alloc','before'),('alloc','after'),('run','before'),('run','after'),('reserved','before'),('reserved','after')]:
   with self.subTest(target=target,when=when):
    # Independent fresh actual temporary storage for each fault.
    t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);q=pathlib.Path(t.name);p=q/'scratch';p.mkdir(mode=0o710);d=q/'state';d.mkdir(mode=0o700);pi=A.identity(p.lstat());si=A.identity(d.lstat());core=A.Allocator(p,d,pi,si,self.peer,self.store.__getitem__,lambda:self.now,child_owner=(0,0))
    a=core.request(self.peer,{'action':'allocate'});req=self.grant('reserve',allocation=a['allocation'])
    oc,orr=A.create,A.replace
    def wrap(original,name,raw,fd):
     kind='claim' if name.startswith('claim-') else 'alloc' if name.startswith('alloc-') else 'marker' if name==A.MARK else 'reserved' if name.startswith('run-') and A.parse(raw)['status']=='reserved' else 'run' if name.startswith('run-') else ''
     if kind==target and when=='before':raise OSError('fixture crash')
     result=original(fd,name,raw)
     if kind==target and when=='after':raise OSError('fixture crash')
     return result
    with patch.object(A,'create',lambda fd,n,b:wrap(oc,n,b,fd)),patch.object(A,'replace',lambda fd,n,b:wrap(orr,n,b,fd)):
     with self.assertRaises(OSError):core.request(self.peer,req)
    # A new caller run cannot reuse; claim persists even if allocation
    # status is still allocated. Expiry cleanup cannot remove this child.
    other=self.grant('reserve',allocation=a['allocation'],run=56)
    with self.assertRaises(A.Hold):core.request(self.peer,other)
    # Reciprocal: the same trusted run/attempt cannot acquire a different
    # already allocated child even if its run record has not yet been written.
    b=core.request(self.peer,{'action':'allocate'})
    same_run=self.grant('reserve',allocation=b['allocation'],run=55)
    with self.assertRaisesRegex(A.Hold,'ALLOCATION_OR_RUN_CLAIMED'):core.request(self.peer,same_run)
    self.now=2000;core.request(self.peer,{'action':'allocate'});self.assertTrue((p/a['child']).exists());self.assertFalse((p/b['child']).exists());self.now=1000
 def test_malformed_partial_claim_blocks_reservation_and_expiry(self):
  a=self.allocate();b=self.allocate();claim=self.s/('claim-'+a['allocation']+'.json')
  claim.write_bytes(b'{');claim.chmod(0o600)
  with self.assertRaises((A.Hold,ValueError)):self.reserve(b)
  self.now=2000
  with self.assertRaises((A.Hold,ValueError)):self.allocate()
  self.assertTrue((self.p/a['child']).exists());self.assertTrue((self.p/b['child']).exists())
 def test_conflicting_claim_index_denied(self):
  a=self.allocate();b=self.allocate();r=self.reserve(a)
  path=self.s/('claim-'+b['allocation']+'.json');old=A.parse((self.s/('claim-'+a['allocation']+'.json')).read_bytes());old['allocation']=b['allocation'];old['child']=b['child'];path.write_bytes(A.canonical(old));path.chmod(0o600)
  with self.assertRaisesRegex(A.Hold,'CLAIM_INDEX_CONFLICT'):self.consume(r)
  self.now=2000
  with self.assertRaisesRegex(A.Hold,'CLAIM_INDEX_CONFLICT'):self.allocate()
  self.assertTrue((self.p/a['child']).exists());self.assertTrue((self.p/b['child']).exists())
 def test_unclaimed_nonempty_expiry_holds(self):
  a=self.allocate();p=self.p/a['child'];(p/'foreign').write_bytes(b'x');self.now=2000
  with self.assertRaisesRegex(A.Hold,'CHILD_NOT_CLEAN'):self.allocate()
  self.assertEqual((p/'foreign').read_bytes(),b'x')
 def test_concurrent_same_ticket(self):
  a=self.allocate();req=self.grant('reserve',allocation=a['allocation']);q=multiprocessing.Queue()
  ps=[multiprocessing.Process(target=work,args=(self.p,self.s,self.pi,self.si,self.peer,self.store,req,q)) for _ in range(2)]
  for p in ps:p.start()
  result=[q.get(timeout=5) for _ in ps]
  for p in ps:p.join(5)
  self.assertEqual(sorted(x[0] for x in result),['hold','ok'])
if __name__=='__main__':unittest.main(verbosity=2)
