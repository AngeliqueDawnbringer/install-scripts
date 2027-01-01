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
  self.assertTrue(G.diagnostic(RuntimeError('HOLD_TARGET_CACHE_OR_RUNTIME_UNPROVED'),2)[0].startswith('HOLD_TARGET_CACHE_OR_RUNTIME_UNPROVED'))


