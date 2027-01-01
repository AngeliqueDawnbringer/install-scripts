"""Native isolated fresh target adapter regression; no real Docker or host calls."""
from pathlib import Path
import base64,contextlib,copy,hashlib,json,os,subprocess,sys,tempfile,types,unittest
from unittest.mock import patch
KEY=base64.b64decode('MCowBQYDK2VwAyEAN01wSfcMHa4rNjGF4gj39LBiWXwaTft5vJjQx4LEaGE=')
def setup(test):
 global RAW,RECEIPT,NOW,R,P,B,G,first_target,broker_mounts,release_anchor
 with tempfile.TemporaryDirectory() as td,tempfile.TemporaryDirectory() as wd:
  root=Path(td);wrapper=Path(__file__).with_name('install-app-route.sh').read_text()
  script=Path(wd)/'fixture.sh';script.write_text(wrapper.rsplit('main "$@"\n',1)[0]+'unpack_api "$1"\nunpack_api_receive_held "$1"\nunpack_api_fresh_receive "$1"\n')
  result=subprocess.run(['/bin/bash',str(script),td],env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},capture_output=True,timeout=30);test.assertEqual(result.returncode,0,result.stderr)
  # compile exact extracted bytes; restore module names after each test
  names=('broker_mounts','release_anchor','capacity_profile','receive_target','first_target')
  prior={k:sys.modules.get(k) for k in names}
  def restore():
   for k,v in prior.items():
    if v is None:sys.modules.pop(k,None)
    else:sys.modules[k]=v
  test.addCleanup(restore)
  def load(name,file,register=False):
   m=types.ModuleType(name);m.__file__=str(file)
   if register:sys.modules[name]=m
   exec(compile(file.read_bytes(),str(file),'exec'),m.__dict__);return m
  broker_mounts=load('broker_mounts',root/'candidate/broker_mounts.py',True)
  release_anchor=load('release_anchor',root/'candidate/release_anchor.py',True)
  P=load('capacity_profile',root/'fresh-receive/capacity_profile.py',True)
  R=load('receive_target',root/'fresh-receive/receive_target.py',True)
  first_target=load('first_target',root/'fresh-receive/first_target.py',True)
  G=load('fixture_actual_checker',root/'fresh-receive/check.py')
  B=load('fixture_original_checker',root/'api-receive-check.py')
  RAW=(root/'fresh-receive/receipt.json').read_bytes();RECEIPT=json.loads(RAW);NOW=RECEIPT['observed_at']+1

def verify(body,sig):
 if hashlib.sha256(KEY).hexdigest()!=R.KEY_DER_SHA:return False
 fds=[]
 try:
  for b in (KEY,body,sig):
   fd=os.memfd_create('fixture');fds.append(fd);os.write(fd,b);os.lseek(fd,0,os.SEEK_SET)
  out=subprocess.run(['/usr/bin/openssl','pkeyutl','-verify','-rawin','-pubin','-keyform','DER','-inkey',f'/proc/self/fd/{fds[0]}','-in',f'/proc/self/fd/{fds[1]}','-sigfile',f'/proc/self/fd/{fds[2]}'],pass_fds=tuple(fds),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
  return out.returncode==0
 finally:
  for fd in fds:os.close(fd)

def images():
 r,d,v=R.evidence(RAW,verify,NOW)
 profile=P.canon(dict(schema='api-runtime-profile-v1',revision=v['revision'],compose_blob=R.COMPOSE_BLOB,roles={role:dict(memory_bytes=P.MEMORY[role],command=list(P.COMMANDS[role])) for role in P.ROLES})).decode()
 c={'Id':v['carrier_config'],'RepoDigests':[v['carrier_ref']],'Config':{'Labels':{'net.dawn.release':r['release_payload'],'net.dawn.signature':r['release_signature']}}}
 a={'Id':v['api_config'],'RepoDigests':[R.G+'api@'+v['api_manifest'],R.G+'broker@'+v['broker_manifest']],'Config':{'Labels':{'org.opencontainers.image.revision':v['revision'],P.LABEL:profile,'net.dawn.broker-capability':'drone0-private-bootstrap-ready-v1'}}}
 return v,c,a

def digest(c):return 'sha256:'+c*64
def stored(slot,c):
 return dict(slot=slot,revision=c*64,carrier_ref=first_target.R.G+'api-release@'+digest(c),carrier_config=digest(c),payload_sha256=c*64,roles={r:dict(manifest=digest(c),config=digest(c),container_id=c*62+f'{i+1:02x}') for i,r in enumerate(broker_mounts.ROLES)})
def mounts(snap,slot):
 out={}
 for r in broker_mounts.ROLES:
  rows=copy.deepcopy(snap[r]['Mounts'])
  for m in rows:
   if m['Destination']=='/socket':m['Source']=broker_mounts.API_ROOT+'/'+slot+'/'+r
   if m['Destination'] in broker_mounts.wanted():m['Propagation']='rprivate'
  out[r]=rows
 return out
def fixture():
 v,c,a=images();old=stored('blue','1');ret=stored('green','2');s={'active':'blue','previous':'green','ids':{'blue':[digest('1')]*2,'green':[digest('2')]*2},'versions':{'blue':'old','green':'older'},'order':[52904520456,1]}
 snap={r:{'Config':{'User':'32001:33'} if r=='broker' else {},'Mounts':[{'Type':'bind','Source':broker_mounts.API_ROOT+'/sockets/'+r,'Destination':'/socket','RW':True}]} for r in broker_mounts.ROLES}
 custody={'dirs':{k:[1,i+5,32001 if k=='drone0-vault' else 0,33,0o700] for i,k in enumerate(broker_mounts.NAMES)},'vault_files':{'master':[1,40,32001,33,0o600,1,32,1,1],'lock':[1,41,32001,33,0o600,1,0,1,1]}}
 source=dict(manifest_sha256=first_target.EDGE_MANIFEST,marker_sha256='5'*64,water_sha256='6'*64,pair_sha256='7'*64,package_sha256='8'*64)
 initial=dict(state=s,active=old,retained=ret,source=source,custody=custody,snapshot=snap,active_mounts=mounts(snap,'blue'),retained_mounts=mounts(snap,'green'),selected='blue',active_jobs=[True,True],active_capability=False)
 def inspect(kind,ref):
  if kind!='image':raise RuntimeError()
  if ref==v['carrier_ref']:return copy.deepcopy(c)
  if ref==v['api_config'] or ref==v['broker_config']:return copy.deepcopy(a)
  raise FileNotFoundError()
 new={k:v[k] for k in ('revision','carrier_ref','carrier_config','payload_sha256')};new['slot']='green';new['roles']={r:dict(manifest=v[('broker' if r=='broker' else 'api')+'_manifest'],config=v[('broker' if r=='broker' else 'api')+'_config'],container_id='3'*62+f'{i+1:02x}') for i,r in enumerate(broker_mounts.ROLES)}
 stage=copy.deepcopy(s);stage['previous']=None;stage['ids']['green']=[v['api_config'],v['broker_config']];stage['versions']['green']=v['version'];stage['order']=v['order']
 consumers={r:{'Id':x['container_id'],'Image':x['config'],'HostConfig':{'Memory':P.MEMORY[r]},'Config':{'Cmd':list(P.COMMANDS[r])}} for r,x in new['roles'].items()}
 x=dict(state=stage,old=old,new=new,source=source,custody=custody,snapshot=snap,old_mounts=mounts(snap,'blue'),new_mounts=mounts(broker_mounts.plan(snap),'green'),new_bound=custody,selected='blue',old_jobs=[True,True],new_jobs=[False,False],old_capability=False,new_capability=True,new_containers=consumers)
 return initial,x,inspect

class FreshReceiveAdapter(unittest.TestCase):
 def setUp(self):
  setup(self)

 def runx(self,fault=None):
  i,x,inspect=fixture();s=i['state'];before=json.dumps(s).encode();old=b'original';pin=i['custody'];calls=[];current={'edge':'edge','pair':'pair','vault':pin,'old':old}
  class Local:
   def read(self,p):return before if p=='state' else current['old']
   def exists(self,p):return fault=='intent' and p=='intent'
   def safe_state(self,v):self.read('state')
  local=Local()
  def fence(paths):
   self.assertEqual(paths,('1','2','3','4'));calls.append('fence')
  @contextlib.contextmanager
  def held():
   calls.append('held');yield (1,2,3,4),fence;calls.append('released')
  adapter=types.SimpleNamespace(LOCKS=(1,2,3,4),held_app_locks=held,raw=first_target.raw,strict=json.loads)
  def pair_read(*args):
   return ({'api':'blue'},current['pair'],'retained')
  def pair_identity(p,raw):return raw(p)
  def observe():return current['vault']
  def sign(p):
   isold=p['slot']=='blue'
   return ({'run':int(s['order'][0]),'attempt':1},{},(True,True) if isold else (False,False))
  def mounts(p):
   return i['active_mounts'] if p['slot']=='blue' else i['retained_mounts']
  def actual_inspect(kind,ref):
   calls.append('inspect')
   if fault=='cache':raise FileNotFoundError()
   q=inspect(kind,ref)
   if fault=='late-source':current['edge']='changed'
   return q
  authority=types.SimpleNamespace(inspect=actual_inspect,signed=sign,broker_capability=lambda p:False,broker_host_custody=observe,broker_stage_mounts=mounts)
  ops=types.SimpleNamespace(read=lambda:copy.deepcopy(s),pair=lambda:pair_read(),broker_snapshot=lambda:copy.deepcopy(i['snapshot']))
  builder=types.SimpleNamespace(retained=lambda slot,*a,**kw:copy.deepcopy(i['active'] if slot=='blue' else i['retained']),verify_active=lambda p:True)
  base=types.SimpleNamespace(edge_identity=lambda *_:current['edge'],source_proof=lambda e:dict(manifest_sha256=first_target.EDGE_MANIFEST,marker_sha256='5'*64,water_sha256='6'*64),pair_read=pair_read,pair_identity=pair_identity,readonly_adapters=lambda *args:(types.SimpleNamespace(LocalOps=lambda *a:ops),types.SimpleNamespace(Authority=lambda *a:authority),types.SimpleNamespace(Builder=lambda *a:builder)))
  authority_module=types.SimpleNamespace(verify_key=lambda _,b,s:verify(b,s),API_POLICY={'key':'existing pinned'})
  broker=types.SimpleNamespace(observe=observe,custody_fence=broker_mounts.custody_fence)
  adopter=types.SimpleNamespace(READY=False,PACKAGE=G.PACKAGE,paused=lambda _:None,STATE='state',CURRENT='roll',OLD=G.sha(old),INTENT='intent',COMMITTED='commit')
  roll=types.SimpleNamespace(READY=True,PACKAGE=G.PACKAGE)
  if fault=='old':current['old']=b'foreign'
  if fault=='pair':ops.pair=lambda:({'api':'green'},'pair','retained')
  if fault=='vault':authority.broker_host_custody=lambda:dict(pin,foreign=True)
  with patch.object(G,"fresh_edge_identity",lambda _:current["edge"]):
   result=G.fresh_check(base,roll,None,adapter,authority_module,None,Path('/fixture'),local,adopter,release_anchor,broker,first_target,RAW,None,lambda:NOW,lambda:None)
  self.assertEqual(calls.count('held'),1);self.assertEqual(calls.count('released'),1)
  self.assertEqual(result['target_version'],'2027.01.01-054.1');self.assertTrue(all(result[k] is False for k in ('activation_authorized','publication_authorized','source_controller_applied','timer_started')))
  self.assertNotIn('vault_files',json.dumps(result));return result
 def test_readonly(self):self.runx()
 def test_failure(self):
  for f in ('cache','late-source','old','intent','pair','vault'):
   with self.subTest(f=f),self.assertRaises((RuntimeError,ValueError,FileNotFoundError)):self.runx(f)
 def test_old_read_boundary(self):
  for args in (['docker','pull','x'],['docker','rm','x'],['docker','image','inspect','production']):
   with self.assertRaises(ValueError):B.exact_docker_read(args)
  self.assertTrue(B.exact_docker_read(['docker','image','inspect','sha256:'+'1'*64]))
  with tempfile.TemporaryDirectory() as td:
   f=Path(td)/'check.py';original=b'known exact source';f.write_bytes(original)
   base=types.SimpleNamespace(trusted_root_file=lambda p:p.read_bytes())
   G.self_read(base,f,original,G.sha(original))
   f.write_bytes(b'changed source')
   with self.assertRaises(RuntimeError):G.self_read(base,f,original,G.sha(original))
  secret='private-path-value-SENTINEL'
  self.assertNotIn(secret,str(G.diagnostic(RuntimeError(secret),2)))
  self.assertEqual(G.diagnostic(RuntimeError(secret),2)[1],'DEBUG API_FRESH_RECEIVE RuntimeError')
  self.assertIsNone(G.diagnostic(RuntimeError(secret),1)[1])
  with patch('builtins.print') as output:
   G.stage('FIXED_PACKAGE_CUSTODY')
   output.assert_called_once_with('API_FRESH_RECEIVE_STAGE FIXED_PACKAGE_CUSTODY',flush=True)
  self.assertIn('stage=FIXED_PACKAGE_CUSTODY',G.diagnostic(RuntimeError(secret),0)[0])
  with self.assertRaises(RuntimeError):G.stage(secret)
  self.assertNotIn(secret,G.diagnostic(RuntimeError(secret),0)[0])
  self.assertTrue(G.diagnostic(RuntimeError('HOLD_TARGET_CACHE_OR_RUNTIME_UNPROVED'),2)[0].startswith('HOLD_TARGET_CACHE_OR_RUNTIME_UNPROVED'))



 def test_edge62_pin(self):
  manifest=base64.b64decode("eyJhcmNoaXZlX3NoYTI1NiI6IjMyOWFjMWRiYTE1ZGY5YjUxNmM1ODdiMDg2NzMyNDMzYTRhYjA4MGM0YmRiNjc4YjEwZmM1YjU3ODQyMzA3YjYiLCJmaWxlcyI6eyJhcGlfYWRvcHRpb25fZ2F0ZS5weSI6IjQ1NDE1MDMwMTNmYTI5YzcyYmVhMTQ4ZmQ0NTRjZmMzYzVlZDNjNTJkMjE4MWY0MjEzZTE2NjA0OTNlMmFhNzgiLCJhcGlfcm91dGVfYXV0aG9yaXR5X3YzLnB5IjoiMTg5NGIzNTQ3Y2Y0MDQ5OWY4OGVjMzE3NjczMzdmOWYzYmY3NjM5NDA2ZjNmMjI5MWVjM2NlZGQwZDBmYjE2OCIsImFwaV9yb3V0ZV9jb250cmFjdC5weSI6IjdhMDYwN2IwY2Y0ZTk4ODRjZTUxM2MwNzUzZGUzMzNmNWJlY2ZjNDRlZDBjYWU2NDJjMWNkMzMxZGFiNzExYWUiLCJkYXduLWVkZ2UtcHJvZHVjdGlvbi5zZXJ2aWNlIjoiZjEyMTk2N2FiYmRmZjZjZjRiYTMzYzYzZGRkNGY3YWMyNjgwMjhmOGUwOGQ3N2NkNWY5YTMyN2UxODA3YmYzZiIsImRhd24tZWRnZS1wcm9kdWN0aW9uLnRpbWVyIjoiYmM2N2NjZjExOWU0NjQ1MDliZTRkMDE1NGM4N2ZmODMxOTQ2NmM3ZWFkOTliMGE5NzVmZmEzZDMzZGZmOGNmOSIsImVkZ2UvY29udHJvbGxlci5weSI6IjAzMzI5OWQ3ZmQwNzBlNGU5ZGFlZDdiYWJiMWQ5MTVlMDFlMjYxNjM3NmUyYmM3YTUxOGZjMTMyMGQyYmViODQiLCJlZGdlL2RlY2lzaW9ucy5qc29uIjoiN2NjMTEyNjI2MDA2NDVjMzU5YTdjNWUzNDI2MTM3MDk3MThmZTNhOTMxNDc0YTI3NTRmNzdkZjNjODUzZGVmNiIsImVkZ2Uvb3duZXJzaGlwLmpzb24iOiJhMDVmMmU1NWY0MmE3ZTNhNDYxYjIxOTMxOTFkMGMzYzBmMThmYWZhMzJhNjI5YTNhMTEyOGU3YjhiOTFlMWNlIiwiZWRnZS9yZWxlYXNlLnB5IjoiN2QwZTlkZThjMTY0OGQzZWNmNmM1NTQwYTcyNDYyYzg1MjRlNDJmNDRkZjQ4NGFmMzhhMmY0NmQ4ZTIxYzk3MiIsImVkZ2UvcmV0aXJlZC5qc29uIjoiNDZhYjk5MWEzMmQyMTA5N2VhZDFhMGExMjg5MzBiZTcyN2JmZDY1ZGQyNTU1MmE2YjA0NGYwY2VhYTBjODE0OSIsImVkZ2UvcnVudGltZS5weSI6IjMzYjg0NTI3NTBjZTcwNmQxYmY3ZTBiMGQxYzVkYzY4NDhlOWIxNWU2ZTExM2Q2MTZmMTBlNDcwMmZmMTIyNGMiLCJlZGdlL3NpdGVzLnB5IjoiMjg1OWRkMjIyYzkwOGI3MDJlZGIyMmI5OTllYzQ2ZjJjYmMxNWE5ZTBjMGYzZjZlYWQxMWQ2ZDFlMTAwNmUzMyIsImVkZ2UvdHJhbnNhY3Rpb24ucHkiOiIyMTYzMDBkNTAwOWY0Zjc2NWU5MjczYjQwYjFmNjhlMzkzODZhMmQ0NzEyYjFjYWJkZDMzYzRmZWMwZWEwZmVjIiwiZmlmdGhfc2NvcGUucHkiOiJmYjEzMzljMWQyMzcwOWY4ZmY1NTQxODlkNTkyMWQ3ODQwZWYxODc2ZjhiYzI3MzI0MWE1NjFkZmIyM2MyNTE0IiwiaW5zdGFsbC1lZGdlLnB5IjoiOTNmZGFlODY4NTkxYTdhNmIzZDAzMjhiYTNiODkzZTg0YjI4ZWMzODA2N2MwYmYxOGUzYWJjNTUzNWFhM2YzMyIsImluc3RhbGxfaW50ZWdyYXRpb24ucHkiOiI1MDg4NWIyODJiZjM5ZjRjMjM4ODA1ODY3MzVmYzFkM2M1MmU1YWIwYzczNzllMTU0MGM0NDFkMDAyMWNjZTE3Iiwicm91dGUtbmdpbnguY29uZiI6ImVhN2VjMWQxYThkOGNlNzgwZDU2MjI2Mzc1YzhlYmQ1ZjgxNzFhMjZlNzllNTljMjZiMDlmOGM2MGUzMWRiMGYiLCJyb3V0ZS1zY29wZS5qc29uIjoiYmEyMzcxZWI1ZjExODljZjUxZTU0ZTViYjRhNTI0ZGRlYjY5MzJjM2RhNWVjZDcxZDMzYWQ0OWViZjFhMGZiOSIsInJvdXRlX2F1dGhvcml0eS5weSI6ImJhNzE1ZjdjNjM5YThkZjJiMDQwZjIyNzJiNGUxNTIxNWNkMmNhZGVlYzZjMzRlN2M3ZTJjZGY3M2Y5MDU1MTkiLCJyb3V0ZV9jb3JlX3YzLnB5IjoiNzhhMjQ5YjdiNWVlODFlYWE3NTlmNmNlYTc3N2NjYzY1MDllNDg1MTVjYjkzYmE3NjI1ZTU0Zjc2MjRkN2ZmYyIsInJvdXRlX2dlbmVyYXRpb25fdjMucHkiOiJjNWFmMGU2MzBlNGY2NTUwNzZjNDMyNGVkNTY3YzM1MTY4NThlY2I3Y2I3NjMxZGE4NGFiODFmMTUwNWE1MGU5Iiwicm91dGVfaGFuZG9mZi5weSI6IjgxMGQzMDE4ZmY2ZDQ1MDdlZWZlMjhhMmJmYmE2OTM1N2U5OTIxZTRlZTg2MDMwMjE0OWU4N2Y3MDY1MDNiMjgiLCJyb3V0ZV9sb2NhbC5weSI6IjI0OGI3Y2M4YzAxYTdhOTg1N2RiNTQyYWQwYjRlNzIzMTRmYWJlYmU0ZGMyODcxZTc4ZmFjMDg0MTg3ZWM0MzQiLCJyb3V0ZV9sb2NhbF92My5weSI6ImIyMDVjMjAwOWZlZjFlN2RlYjE0YmViODg3N2MzMGI2ZjQ3ODY3NDA5NmFhMWNkMzdjNGUyODgxZWJlYmZiYTciLCJyb3V0ZV9tb3VudF9jb250cmFjdF92My5weSI6ImM1NmVmMTVlMWJmMmJhMzQ1Yzc5OTFlNzdkYWQxN2YwY2JjOWZmZWUxMGNlMjY4Mzg4MWUwN2MzMTMxMTA0OWEiLCJyb3V0ZV9ydW50aW1lLnB5IjoiMjc4ZGI3NTRkODgxNmU5YTYxNThkMTk1M2IyZGYwMDQyYzU4YzlkMzU2NDE5OGIxYzE3MzI4ZTA5OGVkNjRlZSIsInJvdXRlX3Njb3BlX21pZ3JhdGlvbi5weSI6IjQzMzUxM2JjYzNiMzdkNmEyNmVkZDMzYWRkMTJkMGQ0MjI4YzAxNjQ3NDE2ZjdlYTllYjg1MmE2NjFkM2Y2NTQiLCJyb3V0ZV9zdG9yZS5weSI6IjdjYWUwYTJiZWE2YmNjNjI1YzRkMWIzZGY1MzNmZTE5OTMzMjRlYmVkNzc1YTJmYjQ1ZDhjNGI1MGRkNjU2ZTgiLCJ1cGRhdGUucHkiOiJmZTVkYjAxM2ViNWYzY2Y0ZTg5OTQ0OWEzOGFkNDRiMGFlNjdlYmMxOGYyYjk4MDRlODUxN2JlNTliMmI0ZWU1IiwidXBkYXRlX2NvbnRyYWN0LnB5IjoiOWIyYTdiMzBhYjNlMjhhYjJhNDBhMjY3ZTEyM2JmNGFiMjI4NjVhMzU3M2QzZjVhMWEwZTNhMmYzNDUyZWE2OCJ9LCJzY2hlbWEiOiJlZGdlLWluc3RhbGxlZC11cGRhdGVyLXYxIiwic291cmNlX2NhcnJpZXIiOiJzaGEyNTY6OGE1ZWY4ZTBiM2QyNWI5NDU1YzU5ODU5NjE5NWEzOTBkMmI2NmM1NDI0NzEwOWY1ODEwN2ZjZWNiMWNhN2VjZCJ9")
  self.assertEqual(G.sha(manifest),G.SOURCE_MANIFEST)
  def canon(v):return json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode()
  marker=dict(schema='edge-normal-source-current-v1',carrier=G.SOURCE_CARRIER,carrier_config=G.SOURCE_CONFIG,carrier_sha256=G.SOURCE_BODY,rich_sha256=G.SOURCE_RICH,manifest_sha256=G.SOURCE_MANIFEST,source_order=list(G.SOURCE_ORDER),admitted_at=1798812354)
  water=dict(schema='edge-normal-source-water-v1',order=list(G.SOURCE_ORDER))
  def run(m=manifest,c=marker,w=water,intent=False):
   files={'source-manifest.json':m,'normal-source-current.json':canon(c),'normal-source-water.json':canon(w)}
   if intent:files['normal-source-intent.json']=b'{}'
   def read(p,cap):
    if p.name not in files:raise FileNotFoundError()
    return files[p.name]
   return G.fresh_edge_identity(types.SimpleNamespace(read=read,strict=json.loads,raw=canon))
  self.assertEqual(run()[0],manifest)
  for k,v in [('carrier','sha256:'+'1'*64),('carrier_config','sha256:'+'2'*64),('carrier_sha256','3'*64),('rich_sha256','4'*64),('source_order',[53149706378,True]),('source_order',[53149706377,1]),('manifest_sha256','5'*64)]:
   with self.subTest(field=k,value=v),self.assertRaises(RuntimeError):run(c=dict(marker,**{k:v}))
  with self.assertRaises(RuntimeError):run(w=dict(water,order=[53149706377,1]))
  with self.assertRaises(RuntimeError):run(intent=True)
  with self.assertRaises(RuntimeError):run(m=canon(dict(json.loads(manifest),archive_sha256='6'*64)))
