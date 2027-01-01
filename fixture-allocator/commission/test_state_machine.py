import pathlib,sys,unittest,types,os,pty,threading,select,io
from contextlib import redirect_stderr
from unittest.mock import patch
from contextlib import ExitStack
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent/'payload'))
import commission as C
class Tx:
 def __init__(self):self.rolled=False;self.closed=False;self.files=[]
 def rollback(self):self.rolled=True
 def close(self):self.closed=True
class Test(unittest.TestCase):
 def setUp(self):
  C.FIRST_FAILURE=None;C.FAILURE_STAGE=None;C.FAILURE_REASON=None
  self.p={'daemon_socket':(1,2,1002,1002,432),'old':{'cid':'a'*64,'image':'sha256:'+'1'*64,'busy':False}}
  self.calls=[];self.tx=Tx();self.x={'backup':'known'}
 def patch_run(self,stack,**change):
  funcs={'approve':lambda p:True,'native_activation':lambda:None,'recheck':lambda p:None,'install':lambda t:None,'system':lambda *a,**k:types.SimpleNamespace(returncode=0,stdout=b'enabled' if a and a[0]=='is-enabled' else b'active' if a and a[0]=='is-active' else b'inactive'),'compose_exchange':lambda p:self.x,'recreate':lambda:None,'container':lambda *a,**k:{'cid':('b'*64 if a and a[0] else self.p['old']['cid']),'image':self.p['old']['image'],'busy':False,'running':True},'basic_lease':lambda n:None,'restore_compose':lambda p,x:None}
  funcs.update(change)
  for n,f in funcs.items():
   def wrap(*a,_n=n,_f=f,**k):self.calls.append(_n);return _f(*a,**k)
   stack.enter_context(patch.object(C,n,wrap))
  stack.enter_context(patch.object(C.N,'probe',lambda pin:self.calls.append('custody')))
  stack.enter_context(patch.object(C.S,'Transaction',lambda:self.tx))
 def test_success_real_sequence(self):
  with ExitStack() as st:self.patch_run(st);C.apply(self.p)
  self.assertEqual(self.calls,['approve','custody','native_activation','recheck','install','system','system','compose_exchange','container','recreate','container','basic_lease','system','system','system']);self.assertFalse(self.tx.rolled);self.assertTrue(self.tx.closed)
 def test_native_failure_before_permanent_install(self):
  def fail():raise C.Hold('test fail')
  with ExitStack() as st:
   self.patch_run(st,native_activation=fail)
   with self.assertRaises(C.Hold):C.apply(self.p)
  self.assertNotIn('install',self.calls)
 def test_lease_failure_safe_rollback(self):
  def fail(n):raise C.Hold('test fail')
  with ExitStack() as st:
   self.patch_run(st,basic_lease=fail)
   with self.assertRaises(C.Hold):C.apply(self.p)
  self.assertIn('restore_compose',self.calls);self.assertTrue(self.tx.rolled);self.assertTrue(self.tx.closed)
 def test_uncertain_compose_keeps_socket(self):
  def fail(p):raise C.UncertainCompose('unknown')
  with ExitStack() as st:
   self.patch_run(st,compose_exchange=fail)
   with self.assertRaises(C.UncertainCompose):C.apply(self.p)
  self.assertFalse(self.tx.rolled);self.assertEqual(self.calls.count('system'),2)
 def test_busy_rejects_before_prompt(self):
  p={'old':{'busy':True}}
  with self.assertRaisesRegex(C.Hold,'RUNNER_ACTIVE'):C.approve(p)
 def test_real_nonseekable_pty(self):
  master,slave=pty.openpty()
  try:
   path=os.ttyname(slave);out=[]
   t=threading.Thread(target=lambda:out.append(C.tty_yes(path)),daemon=True);t.start()
   self.assertTrue(select.select([master],[],[],3)[0]);self.assertIn(b'Type YES',os.read(master,4096));os.write(master,b'YES\n');t.join(3);self.assertEqual(out,[True])
  finally:os.close(master);os.close(slave)
 def test_disable_failure_preserves_service(self):
  for failure in ('disable','readback'):
   with self.subTest(failure=failure),ExitStack() as st:
    self.setUp()
    def system(*a,**kw):
     if a[0]=='enable':raise C.Hold('partial enable')
     if a[0]=='disable':return types.SimpleNamespace(returncode=1 if failure=='disable' else 0,stdout=b'')
     if a[0]=='is-enabled':return types.SimpleNamespace(returncode=0,stdout=b'enabled')
     return types.SimpleNamespace(returncode=0,stdout=b'active')
    self.patch_run(st,system=system)
    with self.assertRaisesRegex(C.Hold,'ROLLBACK_DISABLE.*KEEP_SOCKET'):C.apply(self.p)
    self.assertFalse(self.tx.rolled);self.assertTrue(self.tx.closed)
 def test_full_namespace_ranges(self):
  valid=[[0,1002,1],[1,100000,65536]]
  self.assertTrue(C.N.valid_mapping(valid))
  for rows in ([valid[0],[1,0,1]],[valid[0],[0,100000,1]],[valid[0],[1,1002,1]],[valid[0],[1,100000,0]],[valid[0],[1,4294967294,2]],[valid[0],[1,100000,1],[2,100000,1]],[[0,1002,1],[1,100000,True]]):
   self.assertFalse(C.N.valid_mapping(rows))
  self.assertIn(C.N.MAP_SOURCE,C.N.BODY)
 def test_diagnostic_levels_and_no_raw(self):
  self.assertFalse(C.parse_args([]).verbose);self.assertTrue(C.parse_args(['--verbose']).verbose);self.assertTrue(C.parse_args(['--debug']).debug)
  with redirect_stderr(io.StringIO()),self.assertRaises(SystemExit):C.parse_args(['--verbose','--debug'])
  for level in (0,1,2):
   stream=io.StringIO()
   with patch.object(C,'LEVEL',level),patch.object(C,'FAILURE_STAGE',None),patch.object(C,'FIRST_FAILURE',None),patch.object(C,'FAILURE_REASON',None),redirect_stderr(stream):
    C.progress('TEST','Fixed why','Fixed detail')
    try:raise RuntimeError('private-test-marker')
    except RuntimeError as e:C.diagnosis(e)
    C.progress('ROLLBACK','Fixed restore')
    self.assertEqual(C.FAILURE_STAGE,'TEST')
   result=stream.getvalue();self.assertIn('FIXTURE_PROGRESS TEST Fixed why',result);self.assertIn('FIXTURE_FAILURE TEST RuntimeError',result);self.assertEqual('FIXTURE_VERBOSE' in result,level>=1);self.assertNotIn('private-test-marker',result)
   # exception from a recognized source produces debug location only
   stream=io.StringIO()
   with patch.object(C,'LEVEL',level),redirect_stderr(stream):
    try:C.need(False,'FIXED_REASON')
    except C.Hold as e:C.diagnosis(e)
   self.assertEqual('FIXTURE_DEBUG' in stream.getvalue(),level==2)
 def test_nonempty_or_unknown_rollback_remains_honest(self):
  stream=io.StringIO();retained={'lease':'nonempty'}
  def fail(n):raise C.Hold('LEASE_READBACK_FAILED')
  original=self.tx.rollback
  def rollback():
   original()
   # stage rollback may conservatively leave unknown/nonempty state.
   self.assertEqual(retained,{'lease':'nonempty'})
  self.tx.rollback=rollback
  with ExitStack() as st,redirect_stderr(stream):
   self.patch_run(st,basic_lease=fail)
   with self.assertRaises(C.Hold) as e:C.apply(self.p)
   C.diagnosis(e.exception)
  out=stream.getvalue();self.assertIn('FIXTURE_PROGRESS ROLLBACK_ATTEMPT_FINISHED',out);self.assertNotIn('ROLLBACK_COMPLETE',out);self.assertEqual(out.count('FIXTURE_FAILURE OFFLINE_LEASE LEASE_READBACK_FAILED'),1);self.assertEqual(C.FAILURE_STAGE,'OFFLINE_LEASE');self.assertEqual(C.FAILURE_REASON,'LEASE_READBACK_FAILED')
 def test_fixed_native_command_failure(self):
  stream=io.StringIO()
  with patch.object(C,'run',return_value=types.SimpleNamespace(returncode=1,stdout=b'private stdout',stderr=b'private stderr')),redirect_stderr(stream):
   with self.assertRaisesRegex(C.Hold,'ACTIVATION_CLIENT_COMMAND_HOLD'):C.native_command('ACTIVATION_CLIENT','/fake','private arg')
  self.assertIn('ACTIVATION_CLIENT',stream.getvalue());self.assertNotIn('private',stream.getvalue())
if __name__=='__main__':unittest.main(verbosity=2)
