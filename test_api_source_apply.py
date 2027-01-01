import pathlib,types,sys,importlib.util,unittest,hashlib,copy,contextlib,json,stat,tempfile,subprocess,os
from unittest.mock import patch
from pathlib import Path
P=Path(__file__).parent

def load(name,p):
 # Compile the exact extracted source without import machinery writing .pyc
 # into the checksum-closed package. Keep strict file closure unchanged.
 m=types.ModuleType(name);m.__file__=str(p);sys.modules[name]=m;exec(compile(p.read_bytes(),str(p),'exec'),m.__dict__);return m

def setUpModule():
 global TMP,ORIGINAL,APPLY,C,Q,ROLL,G,A,R
 TMP=tempfile.TemporaryDirectory();root=Path(TMP.name);ORIGINAL=root/'original';APPLY=root/'apply';ORIGINAL.mkdir();APPLY.mkdir()
 path=P/'install-app-route.sh';text=path.read_text();isolated=text.rsplit('main "$@"\n',1)[0];script=root/'fixture.sh';script.write_text(isolated+'unpack_api "$1"\nunpack_api_receive_held "$1"\nunpack_api_apply_held "$2"\n')
 subprocess.run(['/bin/bash',str(script),str(ORIGINAL),str(APPLY)],env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},capture_output=True,timeout=30,check=True)
 C=load('fixture_apply_original_checker',ORIGINAL/'api-receive-check.py');Q=load('fixture_apply_original_sequence',ORIGINAL/'combined-sequence.py');ROLL=load('fixture_apply_original_roll',ORIGINAL/'candidate-roll.py');G=load('fixture_actual_apply_guard',APPLY/'api-apply-receive-guard.py');A=load('fixture_actual_adopter',APPLY/'api-source-adopt.py');R=load('fixture_actual_roll_v2',APPLY/'candidate-roll.py')

def tearDownModule():
 TMP.cleanup()

class ReceiveBase(unittest.TestCase):
 def setUp(self):
  self.assertEqual(C.sha((ORIGINAL/'candidate-roll.py').read_bytes()),'53aef2b6e13b4156fbe57e9062bf0b8c64eb6bf39dd08c36337d4da31944b088')
  self.source=(ORIGINAL/'candidate/edge-reader.py').read_bytes();self.assertEqual(C.sha(self.source),C.READER_PIN)
  self.root=pathlib.Path('/root/.dawn-route-app.fixture/candidate');self.locks=tuple(pathlib.Path('/run')/str(i) for i in range(4));self.fds=(9,10,11,12);self.calls=[]
  self.env={'PATH':'/usr/bin:/bin:/usr/sbin:/sbin'};self.state=C.canon({'active':'blue','order':[10,1]});self.old=b'exact incumbent fixture';self.pin={'custody':'fixture'};self.scope={'scope':'fixture'}
  self.target={'revision':'a'*64,'carrier_ref':C.API_CARRIER+'@sha256:'+'1'*64,'order':[11,1]}
  self.manifest=C.canon({'schema':'edge-installed-updater-v1','source_carrier':'sha256:'+'2'*64,'archive_sha256':'b'*64,'files':{}})
  self.marker=C.canon({'schema':'edge-normal-source-current-v1','carrier':'sha256:'+'2'*64,'manifest_sha256':C.sha(self.manifest),'source_order':[20,1],'carrier_config':'sha256:'+'3'*64});self.water=C.canon({'schema':'edge-normal-source-water-v1','order':[20,1]})
  fields={'SOURCE_CARRIER':'sha256:'+'2'*64,'SOURCE_CONFIG':'sha256:'+'3'*64,'SOURCE_ARCHIVE':'b'*64,'SOURCE_MANIFEST':C.sha(self.manifest)}
  for name,value in fields.items():
   guard=patch.object(C,name,value);guard.start();self.addCleanup(guard.stop)
  def row(n):return dict(carrier='sha256:'+str(n)*64,container_id=str(n)*64,vector={'api':'blue'},signed_mounts=[{'target':'/b'},{'target':'/a'}],actual_mounts=[{'Destination':'/b','RW':False},{'Destination':'/a','RW':False}],mount_metadata={},route_scope=['web','techshift','jeanie','tino','api'],generation_sha256='1'*64)
  self.pair=[{'api':'blue'},row(1),row(2)]
  self.paths={C.EDGE_ROOT/'source-manifest.json':self.manifest,C.EDGE_DATA/'normal-source-current.json':self.marker,C.EDGE_DATA/'normal-source-water.json':self.water,self.root/'edge-reader.py':self.source,pathlib.Path('/fixture/state'):self.state,pathlib.Path('/fixture/current'):self.old}
  def fence(paths):self.assertEqual(tuple(paths),tuple(map(str,self.locks)));self.calls.append('fence')
  self.fence=fence
  @contextlib.contextmanager
  def held():
   self.fence(tuple(map(str,self.locks)));yield self.fds,self.fence;self.fence(tuple(map(str,self.locks)))
  def read(p,*a):
   try:return self.paths[p]
   except KeyError:raise FileNotFoundError(p)
  self.adapter=types.SimpleNamespace(LOCKS=self.locks,ENV=self.env,STATE=pathlib.Path('/fixture/state'),raw=C.canon,strict=__import__('json').loads,read=read,held_app_locks=held)
  self.local=types.SimpleNamespace(read=read,exists=lambda p:p in self.paths,safe_state=lambda raw:self.assertEqual(raw,self.state))
  self.adopter=types.SimpleNamespace(READY=False,STATE=pathlib.Path('/fixture/state'),CURRENT=pathlib.Path('/fixture/current'),INTENT=pathlib.Path('/fixture/api-intent'),COMMITTED=pathlib.Path('/fixture/api-committed'),OLD=C.sha(self.old),paused=lambda local:self.calls.append('paused'))
  self.anchor=types.SimpleNamespace(scope=lambda:self.scope,release=lambda:self.target)
  self.broker=types.SimpleNamespace(observe=lambda:self.pin,plan=lambda x:x,verify_mount_rows=lambda snap,slot,mounts:self.assertEqual(slot,'blue'),custody_fence=lambda a,b:self.assertEqual(a,b))
  self.oldproof={'slot':'blue','roles':{}}
  self.controller=types.SimpleNamespace(pre_stage=lambda ops:ops.read(),pair_fence=lambda ops:ops.pair()[0])
  self.capability=types.SimpleNamespace(current_custody=lambda auth:self.pin)
  class Authority:
   def __init__(this,f,s,p,runner):self.assertEqual((s,p),(self.scope,self.pin));this.runner=runner
   def broker_snapshot(this):return {'snapshot':'fixture'}
   def signed(this,old):self.assertEqual(old,self.oldproof);return {},{},(True,True)
   def broker_capability(this,old):return False
   def broker_stage_mounts(this,old):return {}
   def broker_host_custody(this):return self.pin
  class Builder:
   def __init__(this,ops,authority,legacy,runner):this.ops=ops;this.runner=runner
   def verify_receive_anchor(this):self.calls.append('cached_target');return self.target
   def retained(this,slot,before,active):self.assertTrue(active);self.assertEqual(slot,'blue');return self.oldproof
   def verify_active(this,old):self.assertEqual(old,self.oldproof)
  self.authority=types.SimpleNamespace(Authority=Authority);self.builder=types.SimpleNamespace(Builder=Builder)
 def runner(self,args,**kw):
  self.assertEqual(args[:4],['/usr/bin/python3','-I','-B','-c']);self.assertEqual(args[4],C.PAIR_LOADER);self.assertEqual(args[5:], [str(self.root/'edge-reader.py'),C.READER_PIN]);self.assertEqual(kw['input'],self.source);self.assertEqual(kw['pass_fds'],self.fds);self.calls.append('pair');return types.SimpleNamespace(stdout=C.canon({'schema':'api-receive-edge-pair-proof-v1','pair':self.pair,'source_proof':C.source_proof((self.manifest,self.marker,self.water))}))
 def execute(self):
  with patch.dict(sys.modules,{'controller':self.controller,'broker_mounts':self.broker,'controller_capability':self.capability}):
   return C.receive_check(ROLL,object(),self.adapter,self.authority,self.builder,self.root,self.local,self.adopter,self.anchor,self.broker,self.runner)

class APIApplyGuard(ReceiveBase):
 def prove(self,guard=lambda:None,approval=None):
  attrs={k:getattr(C,k) for k in ('SOURCE_CARRIER','SOURCE_CONFIG','SOURCE_ARCHIVE','SOURCE_MANIFEST')};self.adopter.READY=True
  with patch.multiple(G,**attrs),patch.dict(sys.modules,{'controller':self.controller,'broker_mounts':self.broker,'controller_capability':self.capability}):
   return G.prove_locked(R,object(),self.adapter,self.authority,self.builder,self.root,self.local,self.adopter,self.anchor,self.broker,self.runner,self.fds,self.fence,guard,approval)
 def test_locked_proof_no_reacquisition_and_same_receipt(self):
  calls=[];approval,proof=self.prove(lambda:calls.append('caller-fence'));self.assertEqual(proof['summary']['status'],'PASS_API_COMPATIBLE_RECEIVE');self.assertEqual(proof['source']['manifest_sha256'],C.sha(self.manifest));self.assertEqual(len(proof['pair_sha256']),64);self.assertEqual(self.prove(approval=approval),(approval,proof));self.assertGreaterEqual(len(calls),3)
 def test_bad_approval_and_guard_loss(self):
  with self.assertRaises(G.Hold):self.prove(approval={'scope':{},'owner_pin':{}})
  with self.assertRaises(RuntimeError):self.prove(lambda:(_ for _ in ()).throw(RuntimeError('custody lost')))
 def test_late_pair_drift(self):
  original=self.runner
  def drift(*a,**kw):
   out=original(*a,**kw);v=json.loads(out.stdout)
   if self.calls.count('pair')>=2:v['pair'][2]['actual_mounts'][0]['RW']=True
   return types.SimpleNamespace(stdout=G.canon(v))
  with patch.object(self,'runner',side_effect=drift),self.assertRaises(G.Hold):self.prove()
class APIApplyTransaction(unittest.TestCase):
 def runx(self,fault=None,ready=True):
  old=b'old fixture';new=b'new fixture';state=b'{}';source=pathlib.Path('/fixture/source');guard_path=source/'api-apply-receive-guard.py';guard_raw=b'import sys\ndef prove_locked(*args):return sys.modules["fixture_proof_callback"].prove(*args)\n';files={A.CURRENT:old,A.STATE:state,guard_path:guard_raw};dirs=set();calls=[];locks=[['fixture']];boot='aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa';pin={'vault':'fixture'}
  proof={'schema':'api-controller-fresh-receive-v2','source':{'manifest_sha256':'1'*64,'marker_sha256':'2'*64,'water_sha256':'3'*64},'pair_sha256':'4'*64,'receipt':{'controller_compatible':True},'summary':{}};approval={'scope':{'scope':'fixture'},'owner_pin':pin}
  class Local:
   def read(self,p):return files[p]
   def exists(self,p):return p in files or p in dirs
   def safe_state(self,x):assert x==state
   def backup(self,p,b):assert p not in files;files[p]=b
   def replace(self,p,a,b):assert files[p]==a;files[p]=b;calls.append(('replace',b))
   def syncdir(self,p):pass
   def lineage(self,p):pass
  local=Local();count=0
  @contextlib.contextmanager
  def held():
   calls.append('held');yield (1,2,3,4),lambda _:None;calls.append('exit')
  adapter=types.SimpleNamespace(LOCKS=(1,2,3,4),raw=G.canon,held_app_locks=held);roll=types.SimpleNamespace(load_package=lambda _: (None,adapter,None,None,None),source_lock_identities=lambda _:locks,source_boot_id=lambda:boot)
  def prove(*args):
   nonlocal count
   count+=1;args[-2]();calls.append(('proof',count))
   if fault==count:raise RuntimeError('fixture failure')
   return approval,proof
  def staged(*args):dirs.add(A.DST);calls.append('staged')
  def unlink(p,*args,**kw):del files[p]
  def lstat(p):return types.SimpleNamespace(st_mode=stat.S_IFREG|0o600)
  mods={'release_anchor':types.SimpleNamespace(scope=lambda:approval['scope']),'broker_mounts':types.SimpleNamespace(observe=lambda:pin),'fixture_proof_callback':types.SimpleNamespace(prove=prove)}
  with patch.multiple(A,READY=ready,OLD=A.sha(old),GUARD_PIN=A.sha(guard_raw),package=lambda *args:{'fixture':b'package'},paused=lambda _:None,load_roll=lambda *args:(roll,new),stage_locked=staged,prefetch=lambda *args:self.fail('unexpected pull')),patch.dict(sys.modules,mods),patch.object(pathlib.Path,'unlink',unlink),patch.object(pathlib.Path,'lstat',lstat):
   try:out=A.commission(local,source,'--apply')
   except RuntimeError:out=None
  return out,files,calls,old,new
 def test_held_before_stage(self):
  out,files,calls,old,new=self.runx(ready=False);self.assertIsNone(out);self.assertEqual(files[A.CURRENT],old);self.assertFalse(calls)
 def test_success_same_lock_proof_and_durable_binding(self):
  out,files,calls,old,new=self.runx();self.assertIn('timer remains paused',out);self.assertEqual(calls.count('held'),1);self.assertEqual(files[A.CURRENT],new);self.assertNotIn(A.INTENT,files);v=json.loads(files[A.COMMITTED]);self.assertEqual(v['schema'],'api-controller-source-committed-v2');self.assertEqual(v['edge_pair_sha256'],'4'*64);self.assertEqual(v['edge_source_marker_sha256'],'2'*64);self.assertEqual(v['edge_source_water_sha256'],'3'*64);self.assertEqual(v['edge_source_manifest_sha256'],'1'*64);self.assertEqual(len(v['receive_proof_sha256']),64)
 def test_pre_stage_failure_no_source_write(self):
  out,files,calls,old,new=self.runx(1);self.assertIsNone(out);self.assertEqual(files[A.CURRENT],old);self.assertNotIn('staged',calls)
 def test_post_swap_failure_exact_rollback(self):
  out,files,calls,old,new=self.runx(3);self.assertIsNone(out);self.assertEqual(files[A.CURRENT],old);self.assertNotIn(A.COMMITTED,files);self.assertNotIn(A.INTENT,files)
 def test_pre_commit_failure_after_verified_swap_sticky(self):
  out,files,calls,old,new=self.runx(4);self.assertIsNone(out);self.assertEqual(files[A.CURRENT],new);self.assertIn(A.INTENT,files);self.assertNotIn(A.COMMITTED,files)
 def test_v2_commit_parser_requires_exact_historical_source(self):
  boot='aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa';locks=[[1,2,3,4,5,6]]*4;src=b'new';appr=b'approval';dig=lambda b:hashlib.sha256(b).hexdigest();row={'schema':'api-controller-source-committed-v2','old_sha256':'f5d471547835ac4b566f55cd1b45c123dd4a6fcb7eaaa9deaca3eb246269f5eb','new_sha256':dig(src),'package_sha256':R.PACKAGE,'approval_sha256':dig(appr),'initial_state_sha256':'1'*64,'receive_receipt_sha256':'2'*64,'lock_identities':locks,'boot_id':boot,'boot_attestation_sha256':'3'*64,'receive_proof_sha256':'4'*64,'edge_source_manifest_sha256':'b084aa17ad40d4c2c8e86a10addec4d5765efe2cd7c9987ab88fa2c77e88951f','edge_source_marker_sha256':'5'*64,'edge_source_water_sha256':'6'*64,'edge_pair_sha256':'7'*64};files={R.SOURCE:src,R.APPROVAL:appr,R.SOURCE_RECEIPT:G.canon(row)}
  with patch.multiple(R,trusted_read=lambda p,*_:files[p],source_boot_id=lambda:boot,source_lock_identities=lambda _:locks),patch.object(pathlib.Path,'exists',lambda p:p in files),patch.object(pathlib.Path,'is_symlink',lambda _:False),patch.object(pathlib.Path,'lstat',lambda _:types.SimpleNamespace(st_mode=stat.S_IFREG|0o600)):
   self.assertEqual(R.committed_source(),files[R.SOURCE_RECEIPT])
   for bad in (row|{'schema':'api-controller-source-committed-v1'},row|{'edge_source_manifest_sha256':'f'*64},row|{'edge_pair_sha256':True}):
    files[R.SOURCE_RECEIPT]=G.canon(bad)
    with self.assertRaises(RuntimeError):R.committed_source()
 def test_final_marker_failure_sticky_hold(self):
  out,files,calls,old,new=self.runx(5);self.assertIsNone(out);self.assertEqual(files[A.CURRENT],new);self.assertIn(A.INTENT,files);self.assertIn(A.COMMITTED,files)

class APIApplyPackaging(unittest.TestCase):
 def test_exact_separate_packages_and_flags(self):
  import hashlib
  old={'adopt-controller.py': '8eed80f325aa2820ca51ce5cbb945c1b2aefc44ef6859e5676ff95e38323aeab', 'api-source-adopt.py': '6de945055c7ac3cb9b4a4b1b26b9afdd84e31a787a3fbcc1589b5912a8466671', 'candidate-roll.py': '53aef2b6e13b4156fbe57e9062bf0b8c64eb6bf39dd08c36337d4da31944b088', 'candidate/SHA256SUMS': '6550599af88e12e28cb19f063c3f815b129169bf0b2235a16684aed6b82db845', 'candidate/api_adoption_gate.py': '4541503013fa29c72bea148fd454cfc3c5ed3c52d2181f4213e1660493e2aa78', 'candidate/api_route_authority_v3.py': '1894b3547cf40499f88ec31767337f9f3bf7639406f3f2291ec3cedd0d0fb168', 'candidate/api_route_contract.py': '7a0607b0cf4e9884ce513c0753de333f5becfc44ed0cae642c1cd331dab711ae', 'candidate/broker_inactive_stage.py': '62efd4b77507ece0bf8e5cb6d8c184d7e551d7e6c8c2acf093b9c5c812836aba', 'candidate/broker_mounts.py': 'f2f8c845ad87cad4ef82d052d810e0fc26ee52290a5f4becf06b049633d86383', 'candidate/canonical-roll.py': 'f5d471547835ac4b566f55cd1b45c123dd4a6fcb7eaaa9deaca3eb246269f5eb', 'candidate/controller.py': '3d651a1a2f7bbd20286daf7ba8ac4d039040bf0c7b29ab5f8bf2ea8b44104f1e', 'candidate/controller_capability.py': 'eaf1bf66a1a0bef2c65661e9839aa15d33349a9f08e40be7729abbd81f7783d9', 'candidate/edge-checkpoint-reader.py': 'a50c80f0b729497d27a295150f3d1e457f01b9144dcf1056b334dbf4cc31e3d2', 'candidate/edge-reader.py': '8313f90c1411da691ea832037319c5c38712c04002294bfa4e1633fdeabe4515', 'candidate/edge_checkpoint_reader.py': '83b414f818960b1f31c661ca9872b335d9215dcc27f6972646d131cb17eb3d90', 'candidate/fifth_scope.py': 'fb1339c1d23709f8ff554189d5921d7840ef1876f8bc273241a561dfb23c2514', 'candidate/release_anchor.py': '2b699a376828983aa3d8577a166d8a9d293108263fcb46daf13ef9dee1844499', 'candidate/route_authority.py': 'ba715f7c639a8df2b040f2272b4e15215cd2cadeec6c34e7c7e2cdf73f905519', 'candidate/route_core_v3.py': '78a249b7b5ee81eaa759f6cea777ccc6509e48515cb93ba7625e54f7624d7ffc', 'candidate/route_generation_v3.py': 'c5af0e630e4f655076c4324ed567c3516858ecb7cb7631da84ab81f1505a50e9', 'candidate/route_handoff.py': '810d3018ff6d4507eefe28a2bfba69357e9921e4ee860302149e87f706503b28', 'candidate/route_local.py': '248b7cc8c01a7a9857db542ad0b4e72314fabebe4dc2871e78fac084187ec434', 'candidate/route_local_v3.py': 'b205c2009fef1e7deb14beb8877c30b6f478674096aa1cd37c4e2881ebebfba7', 'candidate/route_mount_contract_v3.py': 'c56ef15e1bf2ba345c7991e77dad17f0cbc9ffee10ce2683881e07c31311049a', 'candidate/route_runtime.py': '278db754d8816e9a6158d1953b2df0042c58c9d3564198b1c17328e098ed64ee', 'candidate/route_scope_migration.py': '433513bcc3b37d6a26edd33add12d0d4228c01647416f7ea9eb852a661d3f654', 'candidate/route_store.py': '7cae0a2bea6bcc625c4d1b3df533fe1993324ebed775a2fb45d8c4b50dd656e8', 'candidate/runtime.py': '33b8452750ce706d1bf7e0b0d1c5dc6848e9b15e6e113d616f10e4702ff1224c', 'candidate/runtime_adapter.py': '550a11d4be9044438ca7b2147abd14ffcf021cddaeeed92d83964bbb66806473', 'candidate/signed_authority.py': 'b7a498bc432331bebf060d7c8d6e0ad9133b42fbe5d6ec572d5fc4439cbf49d4', 'candidate/stage_builder.py': '7dfa0f168fb96601abe1efd8e9ea0178af7e2c3cc095c2e863d82513dc92548a', 'candidate/stage_transaction.py': 'b7fa43eb5dbe7e0372ee5a9f6e11813515878f41daacd8a19ef487c68f0021ba'};new={'adopt-controller.py': '8eed80f325aa2820ca51ce5cbb945c1b2aefc44ef6859e5676ff95e38323aeab', 'api-source-adopt.py': '589ed083fa5e2df06c64db171e01a286ec4b0d641579f16ee05d6820c19ff5f0', 'candidate-roll.py': '3d7da234730c15eb21f49af627e3ae3d39e90be977e9fe006fea1773b7a82b01', 'candidate/SHA256SUMS': '6550599af88e12e28cb19f063c3f815b129169bf0b2235a16684aed6b82db845', 'candidate/api_adoption_gate.py': '4541503013fa29c72bea148fd454cfc3c5ed3c52d2181f4213e1660493e2aa78', 'candidate/api_route_authority_v3.py': '1894b3547cf40499f88ec31767337f9f3bf7639406f3f2291ec3cedd0d0fb168', 'candidate/api_route_contract.py': '7a0607b0cf4e9884ce513c0753de333f5becfc44ed0cae642c1cd331dab711ae', 'candidate/broker_inactive_stage.py': '62efd4b77507ece0bf8e5cb6d8c184d7e551d7e6c8c2acf093b9c5c812836aba', 'candidate/broker_mounts.py': 'f2f8c845ad87cad4ef82d052d810e0fc26ee52290a5f4becf06b049633d86383', 'candidate/canonical-roll.py': 'f5d471547835ac4b566f55cd1b45c123dd4a6fcb7eaaa9deaca3eb246269f5eb', 'candidate/controller.py': '3d651a1a2f7bbd20286daf7ba8ac4d039040bf0c7b29ab5f8bf2ea8b44104f1e', 'candidate/controller_capability.py': 'eaf1bf66a1a0bef2c65661e9839aa15d33349a9f08e40be7729abbd81f7783d9', 'candidate/edge-checkpoint-reader.py': 'a50c80f0b729497d27a295150f3d1e457f01b9144dcf1056b334dbf4cc31e3d2', 'candidate/edge-reader.py': '8313f90c1411da691ea832037319c5c38712c04002294bfa4e1633fdeabe4515', 'candidate/edge_checkpoint_reader.py': '83b414f818960b1f31c661ca9872b335d9215dcc27f6972646d131cb17eb3d90', 'candidate/fifth_scope.py': 'fb1339c1d23709f8ff554189d5921d7840ef1876f8bc273241a561dfb23c2514', 'candidate/release_anchor.py': '2b699a376828983aa3d8577a166d8a9d293108263fcb46daf13ef9dee1844499', 'candidate/route_authority.py': 'ba715f7c639a8df2b040f2272b4e15215cd2cadeec6c34e7c7e2cdf73f905519', 'candidate/route_core_v3.py': '78a249b7b5ee81eaa759f6cea777ccc6509e48515cb93ba7625e54f7624d7ffc', 'candidate/route_generation_v3.py': 'c5af0e630e4f655076c4324ed567c3516858ecb7cb7631da84ab81f1505a50e9', 'candidate/route_handoff.py': '810d3018ff6d4507eefe28a2bfba69357e9921e4ee860302149e87f706503b28', 'candidate/route_local.py': '248b7cc8c01a7a9857db542ad0b4e72314fabebe4dc2871e78fac084187ec434', 'candidate/route_local_v3.py': 'b205c2009fef1e7deb14beb8877c30b6f478674096aa1cd37c4e2881ebebfba7', 'candidate/route_mount_contract_v3.py': 'c56ef15e1bf2ba345c7991e77dad17f0cbc9ffee10ce2683881e07c31311049a', 'candidate/route_runtime.py': '278db754d8816e9a6158d1953b2df0042c58c9d3564198b1c17328e098ed64ee', 'candidate/route_scope_migration.py': '433513bcc3b37d6a26edd33add12d0d4228c01647416f7ea9eb852a661d3f654', 'candidate/route_store.py': '7cae0a2bea6bcc625c4d1b3df533fe1993324ebed775a2fb45d8c4b50dd656e8', 'candidate/runtime.py': '33b8452750ce706d1bf7e0b0d1c5dc6848e9b15e6e113d616f10e4702ff1224c', 'candidate/runtime_adapter.py': '550a11d4be9044438ca7b2147abd14ffcf021cddaeeed92d83964bbb66806473', 'candidate/signed_authority.py': 'b7a498bc432331bebf060d7c8d6e0ad9133b42fbe5d6ec572d5fc4439cbf49d4', 'candidate/stage_builder.py': '7dfa0f168fb96601abe1efd8e9ea0178af7e2c3cc095c2e863d82513dc92548a', 'candidate/stage_transaction.py': 'b7fa43eb5dbe7e0372ee5a9f6e11813515878f41daacd8a19ef487c68f0021ba', 'api-apply-receive-guard.py': '28d1d6e6e0c1249ecac20bc0d3bf2d95d6b4ce3e170161a90d1582746866b28a'};extras={'api-receive-check.py': '5a58d4303b743dde88211e21c6e36a9688498d26de210f804eb85f7730edfa46', 'combined-sequence.py': 'a2ae01a68e1a9c9b4b32b5c90eba7c132c7a44af6915fb75bee5a0936ccc3b8c', 'install-edge-source.py': '07eaf7696486c660ba4382bacf81ae15db702f05282e27b3c67e4bc7eb492ba8'}
  for n,s in old.items():self.assertEqual(hashlib.sha256((ORIGINAL/n).read_bytes()).hexdigest(),s)
  for n,s in extras.items():self.assertEqual(hashlib.sha256((ORIGINAL/n).read_bytes()).hexdigest(),s)
  self.assertEqual({str(x.relative_to(ORIGINAL)) for x in ORIGINAL.rglob('*') if x.is_file()},set(old)|set(extras))
  self.assertEqual({str(x.relative_to(APPLY)) for x in APPLY.rglob('*') if x.is_file()},set(new))
  for n,s in new.items():self.assertEqual(hashlib.sha256((APPLY/n).read_bytes()).hexdigest(),s)
  self.assertTrue(C.RECEIVE_READY);self.assertFalse(A.READY);self.assertFalse(Q.READY);self.assertEqual(A.GUARD_PIN,hashlib.sha256((APPLY/'api-apply-receive-guard.py').read_bytes()).hexdigest());self.assertEqual(A.ROLL_PIN,hashlib.sha256((APPLY/'candidate-roll.py').read_bytes()).hexdigest())
 def test_held_apply_and_explicit_mode(self):
  path=P/'install-app-route.sh'
  for args,t in ((['api','--apply'],b'HOLD_API_CONTROLLER_SOURCE_APPLY_NOT_COMMISSIONED'),(['api'],b'API requires explicit'),(['edge-api-receive'],b'HOLD_EDGE_API_RECEIVE_NOT_COMMISSIONED')):
   result=subprocess.run(['/bin/bash',str(path),*args],env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},capture_output=True,timeout=30);self.assertNotEqual(result.returncode,0);self.assertIn(t,result.stderr)
