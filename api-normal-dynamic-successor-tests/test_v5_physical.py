"""Disposable actual source successor transaction filesystem regression.
Actual Linux locks/rename/fsync and original Local backup; synthetic signed
observation seam is separately exercised by actual recovery composition.
"""
import base64,contextlib,fcntl,hashlib,os,re,stat,subprocess,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
import first_target as F,normal_target as T,normal_plan as N
from test_normal_plan import fixture
ROOT=Path(__file__).parent
M=types.ModuleType('fixture_successor');p=ROOT/'normal-successor.py';M.__file__=str(p);exec(compile(p.read_bytes(),str(p),'exec'),M.__dict__)
def unpack_old():
 source=Path(os.environ['DAWN_TEST_OLD_INSTALLER_PATH']).read_bytes()
 # Exact previous signed wrapper contains actual enabled old source.
 rows={}
 for match in re.finditer(rb'base64 -d > "\$package/normal-independent-successor/([^"\n]+)" <<\x27([^\x27\n]+)\x27\n(.*?)\n\2\n',source,re.S):
  rows[match[1].decode()]=base64.b64decode(match[3])
 data={n.split('/',1)[1]:b for n,b in rows.items() if n.startswith('normal-controller-v4/')}
 old=rows['normal-roll.py'];M.need(M.sha(old)==M.OLD_SOURCE_SHA,'OLD_FIXTURE_SOURCE');M.package(data,M.OLD_PACKAGE_SHA,M.OLD_MEMBERS)
 def original(name,pin):
  pat=rb'base64 -d > "\$package/'+name.encode()+rb'" <<\x27([^\x27\n]+)\x27\n(.*?)\n\1\n'
  block=source.split(b'unpack_api() {\n',1)[1].split(b'\n}\n',1)[0];match=re.search(pat,block,re.S);b=base64.b64decode(match[2]);M.need(M.sha(b)==pin,'FIXTURE_ORIGINAL_PIN')
  mod=types.ModuleType('fixture_'+name);mod.__file__=name;exec(compile(b,name,'exec'),mod.__dict__);return mod
 return old,data,original('adopt-controller.py','8eed80f325aa2820ca51ce5cbb945c1b2aefc44ef6859e5676ff95e38323aeab'),original('api-source-adopt.py','6de945055c7ac3cb9b4a4b1b26b9afdd84e31a787a3fbcc1589b5912a8466671')
class Transaction(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup)
  self.root=Path(self.t.name);r=self.root
  self.paths=tuple(r/('lock-'+str(i)) for i in range(4))
  for p in self.paths:p.touch(mode=0o600)
  self.source=r/'roll.py';self.oldpkg=r/'normal-controller-v4';self.newpkg=r/'normal-controller-v5'
  self.state=r/'state.json';self.intent=r/'source-intent';self.commit=r/'source-commit';self.witness=r/'source-witness'
  self.request=r/'route-handoff.json';self.optional=(r/'optional-intent',r/'optional-commit')
  self.patcher=patch.multiple(M,ROOT=r,SOURCE=self.source,OLD_PACKAGE=self.oldpkg,NEW_PACKAGE=self.newpkg,STATE=self.state,INTENT=self.intent,COMMIT=self.commit,WITNESS=self.witness,REQUEST=self.request,OPTIONAL=self.optional);self.patcher.start();self.addCleanup(self.patcher.stop)
  old,data,original,actual_adopter=unpack_old();self.source.write_bytes(old);self.source.chmod(0o700);self.oldpkg.mkdir(mode=0o700)
  for n,b in data.items():q=self.oldpkg/n;q.write_bytes(b);q.chmod(0o600)
  self.new_source=(ROOT/'normal-roll.py').read_bytes();newdata={n:b for n,b in data.items() if n!='SHA256SUMS'}
  for line in (ROOT/'PACKAGE-SHA256SUMS').read_text().splitlines():
   _,n=line.split('  ',1)
   if (ROOT/n).is_file():newdata[n]=(ROOT/n).read_bytes()
  newdata['SHA256SUMS']=(ROOT/'PACKAGE-SHA256SUMS').read_bytes()
  M.package(newdata,M.NEW_PACKAGE_SHA,M.NEW_MEMBERS);self.assertEqual(M.sha(self.new_source),M.NEW_SOURCE_SHA)
  self.newdata=newdata;self.pins=patch.multiple(M,READY=True,NEW_SOURCE_SHA=M.sha(self.new_source),NEW_PACKAGE_SHA=M.sha(newdata['SHA256SUMS']),RECOVERY_SHA=M.sha(newdata['normal_stage_recovery.py']));self.pins.start();self.addCleanup(self.pins.stop)
  self.model=fixture();self.model['active']['revision']='9'*64
  self.s=self.model['state'];self.s['order']=[60000000000,3];self.s['hold']=False
  self.a=self.model['active'];self.ret=self.model['retained'];before=dict(self.s,order=[1,1])
  self.state_raw=M.raw(self.s);self.state.write_bytes(self.state_raw);self.state.chmod(0o600)
  self.marker=dict(schema='api-normal-controller-source-committed-v4',mode='normal-existing-v1',source_sha256=M.OLD_SOURCE_SHA,source_identity=list(M.identity(self.source.lstat())),package_sha256=M.OLD_PACKAGE_SHA,receipt_sha256=M.RECEIPT_SHA,initial_state_sha256=F.sha(before),initial_packet_sha256='b'*64,boot_id='fixture-boot',lock_identities=[list(M.identity(p.lstat())[:6]) for p in self.paths],edge_source={'fixture':'old exact source'})
  self.commit.write_bytes(M.raw(self.marker));self.commit.chmod(0o600)
  self.witness.write_bytes(M.raw({'schema':'api-normal-controller-source-completion-witness-v1','completion_sha256':M.sha(self.commit.read_bytes()),'completion_identity':list(M.identity(self.commit.lstat()))}));self.witness.chmod(0o600)
  self.trace=[];self.opened=[];self.closed=[]
  outer=self
  class Local(original.Local):
   # Root UID projection only for disposable nonroot fixture. Retain
   # actual nofollow, mode, nlink, inode/bytes, path and fsync operations.
   def lineage(self,p):
    p=Path(p);outer.assertTrue(p.resolve(strict=True)==p and (p==r or r in p.parents))
   def read(self,p):
    self.lineage(Path(p).parent)
    with os.fdopen(os.open(p,os.O_NOFOLLOW|os.O_NONBLOCK|os.O_RDONLY),'rb') as f:
     a=os.fstat(f.fileno());outer.assertTrue(stat.S_ISREG(a.st_mode) and a.st_nlink==1 and not a.st_mode&0o022 and 0<a.st_size<=262144);b=f.read(262145);z=os.fstat(f.fileno())
    outer.assertTrue(M.identity(a)==M.identity(z)==M.identity(Path(p).lstat()) and len(b)==a.st_size);return b
  self.local=Local()
  # Actual old signed #143 normal_runtime read_package function, not a
  # fabricated inclusive fixture. Exact module bytes come from old wrapper.
  old_runtime=types.ModuleType('fixture_actual_old_normal_runtime');old_runtime.__file__='normal_runtime.py'
  self.assertEqual(M.sha(data['normal_runtime.py']),'42346096c5396096f808cce2046aa251ec9d9434787bd56e0e9b241e6a1bfaf0')
  exec(compile(data['normal_runtime.py'],old_runtime.__file__,'exec'),old_runtime.__dict__)
  self.actual_runtime=old_runtime;old_runtime.NORMAL_ROOT=self.oldpkg
  read_roll=types.SimpleNamespace(NORMAL_PACKAGE_SHA=M.OLD_PACKAGE_SHA,NORMAL_RECEIPT_SHA=M.RECEIPT_SHA,NORMAL_SELF_SHA=M.OLD_SOURCE_SHA,trusted_read=self.local.read)
  self.data=old_runtime.read_package(read_roll)
  self.assertEqual(set(self.data),M.OLD_MEMBERS);self.assertNotIn('SHA256SUMS',self.data)
  def snap(local,p,mode=None):
   a=p.lstat();outer.assertTrue(stat.S_ISREG(a.st_mode) and a.st_nlink==1 and not a.st_mode&0o022 and (mode is None or stat.S_IMODE(a.st_mode)==mode));b=local.read(p);i=M.identity(a);outer.assertEqual(M.identity(p.lstat()),i);return b,i
  self.snap=patch.object(M,'snapshot',side_effect=snap);self.snap.start();self.addCleanup(self.snap.stop)
  self.adopter=types.SimpleNamespace(paused=lambda _:None,rename_new=actual_adopter.rename_new)
  class Projection:
   def __init__(self,x):
    for k in ('st_dev','st_ino','st_mode','st_nlink','st_size','st_mtime_ns','st_ctime_ns'):setattr(self,k,getattr(x,k))
    self.st_uid=self.st_gid=0
  class LockPath:
   def __init__(self,p):self.p=p
   def __str__(self):return str(self.p)
   def __fspath__(self):return str(self.p)
   @property
   def parent(self):return self.p.parent
   def lstat(self):return Projection(self.p.lstat())
  def op(path,*args):
   fd=os.open(path,*args);self.opened.append(fd);return fd
  def close(fd):self.closed.append(fd);os.close(fd)
  osproj=types.SimpleNamespace(open=op,close=close,fstat=lambda fd:Projection(os.fstat(fd)),listxattr=os.listxattr,O_RDWR=os.O_RDWR,O_NOFOLLOW=os.O_NOFOLLOW,O_NONBLOCK=os.O_NONBLOCK)
  def need(ok):
   if not ok:raise RuntimeError('fixture lock custody')
  self.adapter=types.SimpleNamespace(LOCKS=tuple(LockPath(p) for p in self.paths),os=osproj,stat=stat,fcntl=fcntl,dircheck=lambda p:None,need=need,strict=lambda b:__import__('json').loads(b))
  self.roll=types.SimpleNamespace(source_boot_id=lambda:'fixture-boot',source_lock_identities=lambda fds:[list(M.identity(os.fstat(fd))[:6]) for fd in fds])
  def deny(*args,**kwargs):raise AssertionError('EDGE_IO_FORBIDDEN_IN_SOURCE_ONLY')
  def roles(ops):
   ops.builder=types.SimpleNamespace(retained=lambda *a,**k:outer.model['active'],verify_active=lambda p:True)
   def signed(side,slots):
    proof=outer.model[side];order=outer.s['order'] if side=='active' else [59000000000,1]
    return ({'run':order[0],'attempt':order[1],'sha':proof['revision'],'version':outer.s['versions'][proof['slot']]}, {r:{'Mounts':v} for r,v in outer.model[side+'_mounts'].items()},tuple(outer.model[side+'_jobs']),{})
   ops.authority=types.SimpleNamespace(signed_observation=lambda p:signed('active',None),signed_inactive_observation=lambda *a:signed('retained',None),broker_snapshot=lambda:outer.model['snapshot'],enrollment_observation=lambda *a:outer.model['enrollment'])
   return ops
  self.roles=roles
  self.deny=deny
  self.old_ops=roles(types.SimpleNamespace(roll=self.roll,committed=lambda:(self.marker,self.data),checked=lambda:None,read=lambda:__import__('json').loads(self.state.read_bytes()),pair=deny,verify_normal_committed_source=deny,observe_normal_pair=deny,fresh=types.SimpleNamespace(fresh_edge_identity=deny)))
  self.readback_patch=patch('normal_receive.retained_diagnostic',side_effect=lambda *_:self.model['retained']);self.readback_patch.start();self.addCleanup(self.readback_patch.stop)
 def run_successor(self):
  return M.commission(self.local,self.adopter,self.roll,self.adapter,lambda *_:self.old_ops,self.new_source,self.newdata,F,T,lambda:None)
 def test_actual_old_manifest_exclusive_contract_and_wrong_metadata(self):
  self.assertEqual(set(self.data),M.OLD_MEMBERS);self.assertNotIn('SHA256SUMS',self.data)
  original=self.source.read_bytes();m=self.commit.read_bytes()
  # A fabricated inclusive return or a changed member must not admit.
  self.data['SHA256SUMS']=(self.oldpkg/'SHA256SUMS').read_bytes()
  with self.assertRaisesRegex(RuntimeError,'OLD_PACKAGE'):self.run_successor()
  self.data.pop('SHA256SUMS');self.data['normal_runtime.py']+=b'x'
  with self.assertRaisesRegex(RuntimeError,'OLD_PACKAGE'):self.run_successor()
  self.assertEqual(self.source.read_bytes(),original);self.assertEqual(self.commit.read_bytes(),m);self.assertEqual(self.state.read_bytes(),self.state_raw);self.assertFalse(self.intent.exists())
 def test_actual_old_normalops_committed_to_source_receipt(self):
  # Actual old NormalOps class/committed/read_package/marker/witness/identity
  # and source verification. Only synthetic local root, boot/Edge read-only
  # boundaries and actual partial-role probe seam are projected; no Docker.
  U=self.actual_runtime;L=U.L
  edge={'manifest_sha256':F.EDGE_MANIFEST,'marker_sha256':'c'*64,'water_sha256':'d'*64,'pair_sha256':'e'*64,'package_sha256':'f'*64}
  self.marker['edge_source']=edge;self.commit.write_bytes(M.raw(self.marker))
  self.witness.write_bytes(M.raw({'schema':'api-normal-controller-source-completion-witness-v1','completion_sha256':M.sha(self.commit.read_bytes()),'completion_identity':list(M.identity(self.commit.lstat()))}))
  self.roll.NORMAL_PACKAGE_SHA=M.OLD_PACKAGE_SHA;self.roll.NORMAL_RECEIPT_SHA=M.RECEIPT_SHA;self.roll.NORMAL_SELF_SHA=M.OLD_SOURCE_SHA;self.roll.trusted_read=self.local.read
  base=types.SimpleNamespace(source_proof=self.deny)
  fresh=types.SimpleNamespace(fresh_edge_identity=self.deny)
  def factory(fds,fence):
   ops=self.roles(U.NormalOps(fds,fence,None,self.roll,base,fresh,None,self.deny))
   self.old_ops=ops
   self.assertEqual(ops.committed(),(self.marker,self.data))
   return ops
  with patch.multiple(U,SOURCE=self.source,SOURCE_INTENT=self.intent,SOURCE_COMMITTED=self.commit,SOURCE_WITNESS=self.witness,OPTIONAL_INTENT=self.optional[0],OPTIONAL_COMMITTED=self.optional[1]),patch.multiple(L,LOCKS=self.adapter.LOCKS,STATE=self.state,REQUEST=self.request,read=lambda path,*a:self.local.read(path)):
   with patch.object(U.NormalOps,'observe_normal_pair',self.deny),patch.object(U.NormalOps,'verify_normal_committed_source',self.deny),patch.object(U.NormalOps,'pair',self.deny):
    result=M.commission(self.local,self.adopter,self.roll,self.adapter,factory,self.new_source,self.newdata,F,T,lambda:None)
  self.assertEqual(result['schema'],'api-normal-source-successor-readback-v1');self.assertTrue(result['source_applied']);self.assertIs(result['edge_pair_verified'],False);self.assertIs(result['route_selection_asserted'],False);self.assertFalse(result['activation_authorized']);self.assertFalse(result['publication_authorized']);self.assertFalse(result['timer_started'])
  self.assertEqual(self.state.read_bytes(),self.state_raw);self.assertEqual(self.source.read_bytes(),self.new_source);self.assertFalse(self.intent.exists())
 def test_actual_v5_already_current_readonly_and_sticky_denials(self):
  import normal_runtime as U
  L=U.L;edge={"manifest_sha256":F.EDGE_MANIFEST,"marker_sha256":"c"*64,"water_sha256":"d"*64,"pair_sha256":"e"*64,"package_sha256":"f"*64}
  self.marker["edge_source"]=edge;self.commit.write_bytes(M.raw(self.marker));self.witness.write_bytes(M.raw({"schema":"api-normal-controller-source-completion-witness-v1","completion_sha256":M.sha(self.commit.read_bytes()),"completion_identity":list(M.identity(self.commit.lstat()))}))
  self.run_successor()
  self.roll.NORMAL_PACKAGE_SHA=M.NEW_PACKAGE_SHA;self.roll.NORMAL_RECEIPT_SHA=M.RECEIPT_SHA;self.roll.NORMAL_SELF_SHA=M.NEW_SOURCE_SHA;self.roll.trusted_read=self.local.read
  def factory(fds,fence):
   return self.roles(U.NormalOps(fds,fence,None,self.roll,types.SimpleNamespace(source_proof=self.deny),types.SimpleNamespace(fresh_edge_identity=self.deny),None,self.deny))
  def call():return M.commission(self.local,self.adopter,self.roll,self.adapter,factory,self.new_source,self.newdata,F,T,lambda:None,already_current=True)
  paths=(self.source,self.commit,self.witness,self.state);before={p:(p.read_bytes(),M.identity(p.lstat())) for p in paths}
  with patch.multiple(U,NORMAL_ROOT=self.newpkg,SOURCE=self.source,SOURCE_INTENT=self.intent,SOURCE_COMMITTED=self.commit,SOURCE_WITNESS=self.witness,OPTIONAL_INTENT=self.optional[0],OPTIONAL_COMMITTED=self.optional[1]),patch.multiple(L,LOCKS=self.adapter.LOCKS,STATE=self.state,REQUEST=self.request,read=lambda path,*a:self.local.read(path)),patch.object(U.NormalOps,"observe_normal_pair",self.deny),patch.object(U.NormalOps,"verify_normal_committed_source",self.deny),patch.object(U.NormalOps,"pair",self.deny),patch.object(self.adopter,"paused",self.deny),patch.object(M,"stage_package",self.deny),patch.object(M,"replace",self.deny):
   for _ in range(2):
    result=call();self.assertIs(result["source_already_current"],True);self.assertIs(result["source_applied"],False);self.assertTrue(all(result[k] is False for k in ("activation_authorized","publication_authorized","timer_started","edge_pair_verified","route_selection_asserted")));self.assertEqual(before,{p:(p.read_bytes(),M.identity(p.lstat())) for p in paths})
   self.intent.touch(mode=0o600)
   with self.assertRaises(RuntimeError):call()
   self.intent.unlink();self.witness.write_bytes(b"{}")
   with self.assertRaises(RuntimeError):call()
  self.assertEqual(self.state.read_bytes(),self.state_raw);self.assertEqual(self.source.read_bytes(),self.new_source)
 def test_successor_preserves_exact_settled_state(self):
  result=self.run_successor();self.assertTrue(result['source_applied']);self.assertFalse(result['activation_authorized']);self.assertFalse(self.intent.exists())
  self.assertEqual(self.state.read_bytes(),self.state_raw);self.assertEqual(self.source.read_bytes(),self.new_source);self.assertTrue(self.oldpkg.exists() and self.newpkg.exists());self.assertEqual(sorted(self.opened),sorted(self.closed))
  m=__import__('json').loads(self.commit.read_bytes());self.assertEqual(m['initial_state_sha256'],self.marker['initial_state_sha256']);self.assertEqual(m['initial_packet_sha256'],self.marker['initial_packet_sha256']);self.assertEqual(m['source_identity'],list(M.identity(self.source.lstat())));self.assertEqual(m['schema'],'api-normal-controller-source-committed-v5')
 def test_pending_journals_denied_without_source_or_state_mutation(self):
  before=self.source.read_bytes();mark=self.commit.read_bytes()
  for name in ('stage_intent','stage_recovery','stage_recovery_handoff','route_handoff','pending','singleton_checkpoint'):
   raw=M.raw(dict(self.s,**{name:{'fixture':True}}));self.state.write_bytes(raw)
   with self.assertRaisesRegex(RuntimeError,'SETTLED_STATE_REQUIRED'):self.run_successor()
   self.assertEqual(self.state.read_bytes(),raw);self.assertEqual(self.source.read_bytes(),before);self.assertEqual(self.commit.read_bytes(),mark);self.assertFalse(self.intent.exists())
  self.state.write_bytes(self.state_raw)
 def test_busy_before_mutation_releases_every_fd_and_retries(self):
  busy=os.open(self.paths[2],os.O_RDWR);self.addCleanup(os.close,busy);fcntl.flock(busy,fcntl.LOCK_EX|fcntl.LOCK_NB)
  now=[0];sleeps=[]
  def sleep(n):
   self.assertEqual(sorted(self.opened),sorted(self.closed));self.assertEqual(self.state.read_bytes(),self.state_raw);self.assertFalse(self.intent.exists())
   self.assertEqual(self.source.read_bytes(),unpack_old()[0]);sleeps.append(n);now[0]+=n;fcntl.flock(busy,fcntl.LOCK_UN)
  with patch.object(M.time,'monotonic',side_effect=lambda:now[0]),patch.object(M.time,'sleep',side_effect=sleep):
   result=self.run_successor()
  self.assertTrue(result['source_applied']);self.assertEqual(sleeps,[10]);self.assertEqual(sorted(self.opened),sorted(self.closed))
 def test_late_successful_acquisition_defers_and_releases_all(self):
  before={p:p.read_bytes() for p in (self.source,self.commit,self.witness,self.state)}
  for times in ([0,300],[0,0,300],[0,0,301]):
   with patch.object(M.time,"monotonic",side_effect=times),patch.object(M,"commission_locked",self.deny),patch.object(M.time,"sleep",self.deny):
    with self.assertRaisesRegex(RuntimeError,"FLOCK_BUSY_TIMEOUT"):self.run_successor()
   self.assertEqual(sorted(self.opened),sorted(self.closed));self.assertEqual(before,{p:p.read_bytes() for p in before});self.assertFalse(self.intent.exists())
  self.assertTrue(self.opened)
 def test_preintent_package_crash_recovers_exact_staged_inode(self):
  old_source=self.source.read_bytes();old_commit=self.commit.read_bytes();old_witness=self.witness.read_bytes()
  real=M.stage_package
  def interrupted(*args):
   real(*args);raise OSError('fixture crash after package publication')
  with patch.object(M,'stage_package',side_effect=interrupted),self.assertRaises(OSError):self.run_successor()
  self.assertFalse(self.intent.exists());self.assertEqual(self.state.read_bytes(),self.state_raw);self.assertEqual(self.source.read_bytes(),old_source)
  self.assertEqual(self.commit.read_bytes(),old_commit);self.assertEqual(self.witness.read_bytes(),old_witness)
  staged=M.read_package(self.local,self.newpkg,M.NEW_PACKAGE_SHA,M.NEW_MEMBERS)
  with patch.object(M,'stage_package',side_effect=AssertionError('existing exact package must not be replaced')):
   result=self.run_successor()
  self.assertTrue(result['source_applied']);self.assertEqual(M.read_package(self.local,self.newpkg,M.NEW_PACKAGE_SHA,M.NEW_MEMBERS),staged)
  self.assertEqual(self.state.read_bytes(),self.state_raw);self.assertFalse(self.intent.exists());self.assertEqual(sorted(self.opened),sorted(self.closed))
 def test_foreign_preintent_package_stays_untouched(self):
  self.newpkg.mkdir(mode=0o700)
  foreign=self.newpkg/'foreign';foreign.write_bytes(b'foreign');foreign.chmod(0o600)
  original=self.source.read_bytes();marker=self.commit.read_bytes();identity=M.identity(foreign.lstat())
  with self.assertRaises(RuntimeError):self.run_successor()
  self.assertEqual(foreign.read_bytes(),b'foreign');self.assertEqual(M.identity(foreign.lstat()),identity)
  self.assertEqual(self.source.read_bytes(),original);self.assertEqual(self.commit.read_bytes(),marker);self.assertEqual(self.state.read_bytes(),self.state_raw);self.assertFalse(self.intent.exists())
 def test_late_fsync_failure_restores_sticky_without_state_change(self):
  real=os.fsync;failed=[]
  def sync(fd):
   if self.source.read_bytes()==self.new_source and not self.intent.exists() and not failed:
    failed.append(True);raise OSError('fixture late fsync failure')
   return real(fd)
  with patch.object(M.os,'fsync',side_effect=sync),self.assertRaises(OSError):self.run_successor()
  self.assertEqual(failed,[True]);self.assertTrue(self.intent.exists());self.assertEqual(self.state.read_bytes(),self.state_raw);self.assertEqual(sorted(self.opened),sorted(self.closed))
if __name__=='__main__':unittest.main()
