"""Actual old #135 settled observation through the phase-bound source facade."""
import copy,types,unittest
from pathlib import Path
from unittest.mock import patch
import normal_runtime as U,normal_plan as N,normal_target as T,first_target as F
from test_normal_plan import fixture
M=types.ModuleType('fixture_settled_successor');p=Path(__file__).with_name('normal-successor.py');M.__file__=str(p);exec(compile(p.read_bytes(),str(p),'exec'),M.__dict__)
class Tests(unittest.TestCase):
 def setUp(self):
  self.model=fixture();self.model['active']['revision']=M.TARGET_REVISION;self.model['state']['order']=M.TARGET_ORDER;self.model['state']['hold']=False
  self.binding=({'old':'marker'},{'old':'package'},('old','edge','proof'));self.guards=[];self.commits=0;outer=self
  class Ops:
   observe_normal_pair=U.NormalOps.observe_normal_pair
   bound_source=outer.binding
   def checked(self):pass
   def note(self,*a):pass
   def committed(self,packet=None):
    outer.commits+=1;return outer.binding[:2]
   def read(self):return copy.deepcopy(outer.model['state'])
   def pair(self):return ({'api':outer.model['selected']},None,None)
  def signed(proof,selected):
   mounts=outer.model['active_mounts' if selected else 'retained_mounts']
   return ({'run':M.TARGET_ORDER[0],'attempt':1},{r:{'Mounts':copy.deepcopy(v)} for r,v in mounts.items()},(selected,selected),{})
  self.ops=Ops()
  self.ops.builder=types.SimpleNamespace(retained=lambda *a,**k:copy.deepcopy(self.model['active']),verify_active=lambda _:None)
  self.ops.authority=types.SimpleNamespace(signed_observation=lambda p:signed(p,True),signed_inactive_observation=lambda p,*a:signed(p,False),broker_snapshot=lambda:copy.deepcopy(self.model['snapshot']),enrollment_observation=lambda *_:copy.deepcopy(self.model['enrollment']))
  self.ops.fresh=types.SimpleNamespace(fresh_edge_identity=lambda _:self.binding[2],PACKAGE='f'*64)
  self.ops.base=types.SimpleNamespace(source_proof=lambda _:dict(manifest_sha256=F.EDGE_MANIFEST,marker_sha256='c'*64,water_sha256='d'*64))
  self.patches=[patch.object(U.C,'compatible_pair',return_value=True),patch.object(U.R,'retained_diagnostic',side_effect=lambda *_:copy.deepcopy(self.model['retained'])),patch.object(U.R,'normal_pair_identity',return_value=b'fixture exact normalized pair')]
  for p in self.patches:p.start();self.addCleanup(p.stop)
 def test_actual_observation_equal_and_only_phase_reads(self):
  old=self.ops.observe_normal_pair();self.assertEqual(self.commits,2)
  before=dict(self.ops.__dict__)
  result=M.settled_probe(self.ops,self.binding,lambda:self.guards.append(True),N,T)
  self.assertEqual(M.raw(result),M.raw(old));self.assertEqual(self.commits,2);self.assertEqual(self.ops.__dict__,before);self.assertGreaterEqual(len(self.guards),4)
 def test_no_unknown_journal_or_target(self):
  for key in ('stage_intent','stage_recovery','stage_recovery_handoff','route_handoff','pending','retiring','singleton_checkpoint'):
   with self.subTest(key=key),self.assertRaises(RuntimeError):M.settled_state(dict(self.model['state'],**{key:{}}),N,T)
  with self.assertRaises(RuntimeError):M.settled_state(dict(self.model['state'],order=[1,1]),N,T)
  self.model['active']['revision']='a'*64
  with self.assertRaisesRegex(RuntimeError,'SETTLED_TARGET_REVISION'):M.settled_probe(self.ops,self.binding,lambda:None,N,T)
 def test_phase_guard_fails_closed(self):
  def guard():
   self.guards.append(True)
   if len(self.guards)==2:raise RuntimeError('fixture custody drift')
  with self.assertRaisesRegex(RuntimeError,'fixture custody drift'):M.settled_probe(self.ops,self.binding,guard,N,T)
  self.assertEqual(self.commits,0)
 def test_held_no_source_io(self):
  with patch.object(M,'READY',False),self.assertRaisesRegex(RuntimeError,'NOT_COMMISSIONED'):M.commission(*[None]*10)
if __name__=='__main__':unittest.main()
