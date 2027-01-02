"""Synthetic source-only tests; no actual owner runtime identities asserted."""
import contextlib,copy,datetime,importlib.util,io,pathlib,types,unittest,sys
from unittest.mock import patch
import hashlib,json
P=pathlib.Path(__file__).parent
def load(n,f):
 s=importlib.util.spec_from_file_location(n,P/f);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
H=load('helper','edge-current-rollback-check.py');C=types.SimpleNamespace(PRIOR=H.ACTIVE,PREVIOUS=H.PREVIOUS,RISK=1799110882)
# All module/role/clock data below is synthetic, never private source or owner observation.
def route_sha(v):return hashlib.sha256(H.canonical(v)).hexdigest()
def name(v):return 'gen-'+route_sha(v)
def strict(b):
 v=json.loads(b);assert H.canonical(v)==b;return v
def project(m,v):
 if not (v['pending'] is None and v['vector']['api']==m['new_vector']['api'] and 'api' not in v['terminal']):raise ValueError('synthetic API scope hold')
 return {'vector':{k:x for k,x in v['vector'].items() if k!='api'},'pending':None,'terminal':v['terminal']}
SCOPE=types.SimpleNamespace(record=lambda m:m,projected_rollback=project,ROLLBACK='route-v2-rollback-v3.json')
CORE=types.SimpleNamespace(validate_state=lambda v:v)
GENERATION=types.SimpleNamespace(name=name)
STORE=types.SimpleNamespace(strict=strict)
NOW=1798682400
def h(n):return f'{n:064x}'
def t(n):return datetime.datetime.fromtimestamp(n,datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
def anchor(clock=NOW+1):
 return {'schema':'edge-owner-runtime-anchor-v1','carrier':C.PRIOR,'carrier_config':'sha256:73537d43bf2dd119d2337c8e0c8bd2fb738598a6fc1150434718c44a0ed60b7a','gateway_config':'sha256:6f0b51ea4f6a46319ca50d6e980643255c112c72821338345eaeb70bb4d73017','order':[52838389105,1],'rich_sha256':'4cb8fc49d9636d5c35324ed2d146d96f51f94d4a4d85dad0da1b11ae90d5cad9','carrier_sha256':'33148d3bc4a591ee413ac3c948457a670b2163bd7daec75ea00340d968a6e582','checked_at':clock,'healthy':True}
class Fixture:
 def __init__(self):
  self.data=pathlib.Path('/var/lib/dawn-edge-production');self.root=self.data/'route-journal';self.calls=[];self.fail=None;self.anchor_count=0;self.t=NOW
  self.a=dict(carrier=C.PRIOR,container=h(10),expires_at=C.RISK,risk_expires_at=C.RISK,order=(52838389105,1));self.b=dict(carrier=C.PREVIOUS,container=h(20),expires_at=C.RISK,risk_expires_at=C.RISK,order=(52628419226,1))
  self.state=dict(active=self.a,previous=self.b,pending=None,phase='stable',hold=False,order=list(self.a['order']))
  old={k:'blue' for k in ('web','techshift','jeanie','tino')};initial=dict(old,api='green');new=dict(initial,tino='green');oldstate=dict(vector=old,pending=None,terminal={})
  mig=dict(schema='edge-five-route-migration-v1',phase='committed',binding=dict(old_carrier=self.b['carrier'],old_container=self.b['container'],new_carrier=self.a['carrier'],new_receipt_sha256=h(500)),old_state=oldstate,old_sha256=route_sha(oldstate),old_vector=old,new_vector=initial,old_generation=name(old),new_generation=name(initial))
  j={'schema':'edge-route-journal-v3','vector':new,'pending':None,'terminal':{},'prior_v2_sha256':mig['old_sha256']}
  self.files={self.root/'route-state.json':H.canonical(oldstate),self.root/'route-state-v3.json':H.canonical(j),self.root/'route-scope-v3.json':H.canonical(mig)}
  self.old=self.files[self.root/'route-state.json'];self.oldm=self.files[self.root/'route-scope-v3.json']
  def read(p,*a,**k):
   if p not in self.files:raise FileNotFoundError
   return self.files[p]
  self.legacy=types.SimpleNamespace(safe=lambda *a,**k:None,auth_config=lambda *a:None,integration_module=lambda:types.SimpleNamespace(mode_read=lambda _: 'normal'),read=read)
  def active_ready(r):
   self.calls.append(('rollback_ready',r['carrier']))
   if r['carrier']!=C.PRIOR:raise AssertionError('historical rollback ready attempted')
   return self.fail!='active'
  def checked(r,names):
   self.calls.append(('checked',r['carrier']))
   return dict(Id=r['container'],Image='sha256:'+h(100),Name=names[0],State={'Running':self.fail=='stopped','Pid':0,'Status':'exited','StartedAt':'synthetic','FinishedAt':'synthetic'})
  self.ops=types.SimpleNamespace(record_scope=lambda r:3 if r['carrier']==C.PRIOR else 2,rollback_ready=active_ready,checked=checked)
  def runtime(*a):
   self.anchor_count+=1;self.calls.append(('runtime_anchor',C.PRIOR))
   if self.anchor_count==2 and self.fail=='route':
    x=strict(self.files[self.root/'route-state-v3.json']);x['vector']['web']='green';self.files[self.root/'route-state-v3.json']=H.canonical(x)
   return dict(anchor(NOW+self.anchor_count),**({'carrier_config':'sha256:'+h(999)} if self.anchor_count==2 and self.fail=='anchor' else {}))
  def signed(*args,**kw):
   self.calls.append(('read_carrier',args[2]));return dict(carrier=C.PREVIOUS,carrier_config='sha256:bbc821498b35ee4c403cc89af9e0cc70d2824209aa648661c27a95a78bd1654c',carrier_sha256=h(120),rich={'synthetic':True},order=self.b['order'])
  def clock():self.t+=1;return self.t
  self.clock=clock
  @contextlib.contextmanager
  def lock(*a):yield
  self.u=types.SimpleNamespace(DATA=self.data,ETC=pathlib.Path('/etc/dawn-edge'),load_legacy=lambda:(self.legacy,object(),{}),local_daemon=lambda _:None,status_lock=lock,verify_installed_source=lambda *a:None,route_sources=lambda *a:types.SimpleNamespace(update_admission=lambda _:None),Journal=lambda *a:types.SimpleNamespace(load=lambda:self.state),order=lambda r:r['order'],LocalOps=lambda *a:self.ops,runtime_anchor=runtime,read_carrier=signed,rollback_name=lambda r:'/dawn-edge-rollback-synthetic',unchanged_journal=lambda j,s:None)
 def proof(self):
  with patch.object(H.time,'time',self.clock),patch.dict(sys.modules,{'route_scope_migration':SCOPE,'route_core_v3':CORE,'route_generation_v3':GENERATION,'route_store':STORE}):return H.proof(self.u)
class CurrentRollback(unittest.TestCase):
 def test_normal_active_rollback_and_historical_only(self):
  f=Fixture();out=f.proof();self.assertEqual(out['schema'],'edge-owner-direct-successor-runtime-v2')
  self.assertTrue(out['active_rollback_ready']);self.assertFalse(out['previous_rollback_ready']);self.assertTrue(out['previous_retained_custody_verified'])
  self.assertFalse(out['historical_scope']['historical_v2_projection_matches_current']);self.assertEqual(out['historical_scope']['current_v3_vector']['tino'],'green')
  self.assertEqual(f.calls.count(('runtime_anchor',C.PRIOR)),2);self.assertEqual(f.calls.count(('rollback_ready',C.PRIOR)),2);self.assertEqual(f.calls.count(('rollback_ready',C.PREVIOUS)),0)
  self.assertEqual(f.files[f.root/'route-state.json'],f.old);self.assertEqual(f.files[f.root/'route-scope-v3.json'],f.oldm)
 def test_active_anchor_and_route_and_rollback_failures_hold(self):
  for fail in ('anchor','route','active','stopped'):
   f=Fixture();f.fail=fail
   with self.assertRaises(Exception):f.proof()
   self.assertEqual(f.files[f.root/'route-state.json'],f.old);self.assertEqual(f.files[f.root/'route-scope-v3.json'],f.oldm)
   self.assertNotIn(('rollback_ready',C.PREVIOUS),f.calls)
 def test_historical_scope_change_holds_but_api_slot_not_v2_gate(self):
  f=Fixture();path=f.root/'route-state.json';row=strict(f.files[path]);row['pending']={'foreign':True};f.files[path]=H.canonical(row)
  with self.assertRaises(Exception):f.proof()
  f=Fixture();path=f.root/'route-state-v3.json';row=strict(f.files[path]);row['vector']['api']='blue';f.files[path]=H.canonical(row)
  out=f.proof();self.assertEqual(out['historical_scope']['current_v3_vector']['api'],'blue');self.assertFalse(out['previous_rollback_ready'])
 def test_readonly_entrypoint_and_no_mutation(self):
  import ast
  tree=ast.parse(P.joinpath('edge-current-rollback-check.py').read_text())
  calls={n.func.attr for n in ast.walk(tree) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute)}
  self.assertFalse(calls & {'start','stop','rename','pull','save','replace','mkdir','unlink','write','cutover_exact','recover_exact','prepare_stopped','sync','prepare','select','finish'})
  self.assertTrue({'status_lock','runtime_anchor','rollback_ready','checked','unchanged_journal'}<=calls);self.assertNotIn('projected_rollback',calls)
  with patch.object(H,'main') as main:
   self.assertEqual(H.entrypoint(),0);main.assert_called_once_with()
 def test_lock_busy_only_and_bounded_retry(self):
  now=[0.0];calls=[]
  def run():
   calls.append(now[0])
   if len(calls)==1:raise H.LockBusy()
   return 'pass'
  def sleep(n):now[0]+=n
  self.assertEqual(H.contention_retry(run,clock=lambda:now[0],sleep=sleep,jitter=lambda a,b:a), 'pass')
  self.assertEqual(len(calls),2)
  with self.assertRaises(RuntimeError):H.contention_retry(lambda:(_ for _ in ()).throw(RuntimeError('unverified')),clock=lambda:0,sleep=lambda _:self.fail('proof failure retried'))
