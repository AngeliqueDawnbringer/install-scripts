"""Execute actual composed receive path under bounded synthetic host callbacks."""
import hashlib,json,unittest,copy
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
import normal_receive as R
import normal_plan as N
import normal_target as T
import normal_authority as A
import first_target as F
ROOT=Path(__file__).parent
def raw(v):return json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
class Tests(unittest.TestCase):
 def setUp(self):
    self.receipt=(ROOT/'normal-controller-v1/normal-target-receipt.json').read_bytes()
    self.before={'active':'blue','previous':'green','order':[2,1]}
    self.old=b'old exact root source';self.expected=hashlib.sha256(self.old).hexdigest();self.events=[];self.selected='blue'
    self.active={'slot':'blue'};self.inactive={'slot':'green'}
    self.layout={'test':'exact validated layout'};self.mounts={'broker':{'Mounts':[{'Destination':'/socket'}]}}
    self.pair=lambda:({'api':self.selected},{'typed':'first'},{'typed':'second'})
    self.adapter=SimpleNamespace(LOCKS=('a','b','c','d'),ENV={},raw=raw,strict=json.loads)
    self.fresh=SimpleNamespace(PACKAGE='pkg',fresh_edge_identity=lambda _:{'edge':'exact'})
    self.roll=SimpleNamespace(READY=True,PACKAGE='pkg')
    self.base=SimpleNamespace(source_proof=lambda _:dict(manifest_sha256='a'*64,marker_sha256='b'*64,water_sha256='c'*64),
      pair_read=lambda *a:self.pair(),read_runner=lambda *a:None)
    self.local=SimpleNamespace(read=lambda p:raw(self.before) if p=='state' else self.old,safe_state=lambda a:self.assertEqual(a,raw(self.before)),exists=lambda p:False)
    self.adopter=SimpleNamespace(READY=False,PACKAGE='pkg',STATE='state',CURRENT='source',INTENT='intent',COMMITTED='committed',OLD=self.expected,paused=lambda _:self.events.append('paused'))
    self.legacy=SimpleNamespace(verify_key=lambda *a:True,API_POLICY={'key':'key'})
    self.auth=SimpleNamespace(signed_observation=lambda proof:({'run':2,'attempt':1},self.mounts,(True,True),{}),
      signed_inactive_observation=self.inactive_observation,enrollment_observation=lambda *a:dict(state='not-commissioned',active_marker=False,retained_marker=False))
    self.ops=SimpleNamespace(read=lambda:copy.deepcopy(self.before),pair=self.pair,broker_snapshot=lambda:{'test':'snapshot'})
    self.builder=SimpleNamespace(retained=lambda *a,**kw:self.active,verify_active=lambda p:self.assertEqual(p,self.active))
    self.target=dict(mode='normal-upgrade-v1',compose_blob=T.COMPOSE_BLOB,receipt_sha256=T.RECEIPT_SHA,release=dict(order=list(T.CONTROL_ORDER)),activation_authorized=False,publication_authorized=False)
 def inactive_observation(self,proof,state,selected):
    self.events.append('inactive-signed');self.assertEqual((proof,state,selected),(self.inactive,self.before,'blue'))
    return {},self.mounts,(False,False),{}
 def retained(self,builder,target,before,selected,*,active=False):
    if active:
      self.events.append('active-search');self.assertEqual((target,before,selected),('blue',self.before,'blue'));return self.active
    self.events.append('retained-search');self.assertEqual((target,before,selected),('green',self.before,'blue'));return self.inactive
 def run_receive(self,incumbent_only=False):
    def target(*args):
      self.events.append('target');self.assertFalse(incumbent_only);return self.target
    self.auth.inspect=lambda *_:None
    with patch.object(R,'normal_pair_identity',side_effect=lambda *a:raw(self.pair())),patch.object(R,'normal_readonly_adapters',return_value=(lambda *a:self.ops,lambda *a:self.builder)),patch.object(A,'build_authority',return_value=self.auth),patch.object(R,'retained_diagnostic',side_effect=self.retained),patch.object(N,'normal_observation',return_value=self.layout),patch.object(T,'resolve',side_effect=target),patch.object(T,'evidence',return_value=({}, {}, {})),patch.object(R,'stage',side_effect=lambda s:self.events.append(s)):
      return R.normal_check_locked(self.base,self.fresh,self.roll,None,self.adapter,self.legacy,None,None,self.local,self.adopter,None,lambda:1798760000,lambda:self.events.append('package-guard'),self.receipt,(1,2,3,4),lambda x:self.assertEqual(x,self.adapter.LOCKS),self.expected,lambda:self.events.append('journal-guard'),incumbent_only=incumbent_only)
 def test_prefetch_and_full_packet_same_authenticated_inactive_scope(self):
    pre=self.run_receive(True)
    self.assertEqual(pre['schema'],'api-normal-cache-preflight-v1');self.assertNotIn('target',self.events);self.assertEqual(self.events.count('retained-search'),2);self.assertEqual(self.events.count('inactive-signed'),2)
    self.assertLess(self.events.index('OBSERVE_EDGE_VECTOR'),self.events.index('active-search'));self.assertLess(self.events.index('active-search'),self.events.index('retained-search'))
    self.events.clear();out=self.run_receive(False)
    self.assertEqual(out['schema'],'api-normal-stage-authority-v1');self.assertEqual(out['source'],pre['source']);self.assertEqual(out['initial_state_sha256'],pre['initial_state_sha256']);self.assertEqual(out['mount_plan_sha256'],pre['mount_plan_sha256'])
    self.assertEqual(self.events.count('target'),2);self.assertEqual(self.events.count('retained-search'),2)
    self.assertFalse(out['activation_authorized']);self.assertFalse(out['publication_authorized']);self.assertFalse(out['source_controller_applied'])
 def test_selected_drift_before_inactive_proof(self):
    self.selected='green'
    with self.assertRaisesRegex(RuntimeError,'ROUTE'):self.run_receive(True)
    self.assertNotIn('retained-search',self.events);self.assertNotIn('target',self.events)
 def test_custody_bad_old_source_before_any_observation(self):
    self.expected='f'*64
    with self.assertRaisesRegex(RuntimeError,'SOURCE'):self.run_receive(False)
    self.assertNotIn('retained-search',self.events);self.assertNotIn('target',self.events)
