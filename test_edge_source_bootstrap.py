"""Public synthetic source-only launcher fixtures; no private archive/key."""
import base64,copy,fcntl,gzip,importlib.util,io,os,pathlib,subprocess,sys,tarfile,tempfile,unittest
from unittest.mock import patch
ROOT=pathlib.Path(__file__).parent
s=importlib.util.spec_from_file_location('fixture_source_launcher',ROOT/'install-edge-source.py');B=importlib.util.module_from_spec(s);s.loader.exec_module(B)
PUBLIC_PEM=b'-----BEGIN PUBLIC KEY-----\nMCowBQYDK2VwAyEApMCKPpEhQM7SFZ+wxlTrwH6hypyg339sgYPSTo496H0=\n-----END PUBLIC KEY-----\n'
def fake_archive():
 files={n:b'# public fixture\n' for n in B.FILES}
 files['route-scope.json']=b'{"route_scope":"held-signed-edge-route-v3","schema":"edge-route-runtime-scope-v1"}'
 files['install-edge.py']=("INTEGRATION_PIN='"+B.sha(files['install_integration.py'])+"'\n").encode()
 files['update.py']=("ADAPTER_PIN='"+B.sha(files['install-edge.py'])+"'\n").encode()
 manifest=b''.join((B.sha(files[n])+'  '+n+'\n').encode() for n in ('install-edge.py',*sorted(B.FILES-{'install-edge.py'})))
 raw=io.BytesIO()
 with tarfile.open(fileobj=raw,mode='w',format=tarfile.USTAR_FORMAT) as t:
  for n,b in {**files,'SHA256SUMS':manifest}.items():
   m=tarfile.TarInfo(n);m.mode=0o600;m.uid=m.gid=0;m.size=len(b);t.addfile(m,io.BytesIO(b))
 out=io.BytesIO()
 with gzip.GzipFile(fileobj=out,filename='',mode='wb',mtime=0) as g:g.write(raw.getvalue())
 return out.getvalue(),files
class EdgeSourceBootstrap(unittest.TestCase):
 def setUp(self):
  self.archive,self.files=fake_archive();self.pin=B.sha(self.archive);self.key=PUBLIC_PEM;self.now=1767225700;self.control='a'*64;self.run=1001;self.runtime=1000
  self.assertEqual(B.sha(self.key),B.KEY_PIN)
  def h(n):return f'{n:064x}'
  def d(n):return 'sha256:'+h(n)
  r={'schema':'dawn-edge-release-v3','repo':B.REPO,'component':'edge','branch':'staging','environment':'production','version':'2026.01.01-001.1','sha':h(3),'run':self.runtime,'run_number':1,'attempt':1,'time':1767225600,'bases':{'gateway':B.BASE,'acme':B.BASE},'source_sha256':h(4),'bundle_sha256':h(5),'configuration_sha256':h(6),'roles':{'gateway':dict(package=B.NAMES[0],manifest_digest=d(7),config_id=d(8),sbom_sha256=h(9),findings_sha256=h(10)),'acme':dict(package=B.NAMES[1],manifest_digest=d(11),config_id=d(12),sbom_sha256=h(13),findings_sha256=h(14))},'evidence':{k:h(i+20) for i,k in enumerate(sorted(B.EVIDENCE-{'risk_expires_at'}))},'holds':B.HOLDS,'scope':'signed-detection-only-artifact'}
  r['evidence'].update(installer_archive_sha256=self.pin,risk_expires_at=self.now+600)
  a=dict(review=h(50),native=h(51),record=h(52));members=B.sha(B.canon({n:B.sha(v) for n,v in self.files.items()}))
  x=dict(schema='edge-normal-control-v1',action='SOURCE_ONLY',control_revision=self.control,control_order=[self.run,1],source_revision=self.control,source_order=[self.run,1],source_interface=1,compatible_runtime=[3],runtime_order=[self.runtime,1],runtime_interface=3,members_sha256=members,assurance_id=1234,assurance_sha256=r['bundle_sha256'],role_review_sha256=r['evidence']['review_sha256'],approval=a,approved_at=self.now-1,expires_at=self.now+600)
  x['source_proof']=dict(schema='edge-normal-source-native-proof-v1',revision=self.control,order=x['source_order'],archive_sha256=self.pin,members_sha256=members,approved_at=x['approved_at'],expires_at=x['expires_at'],**a)
  r['normal_delivery']=x;self.r=r
  self.v={k:r[k] for k in ('repo','branch','environment','version','sha','run','attempt','time','scope')};self.v.update(site='dawnbringer-edge',action_holds=B.HOLDS,names=B.NAMES,bases=[B.BASE,B.BASE],images=[d(7),d(11)],image_ids=[d(8),d(12)])
  self.digest=d(1)
 def object(self,r=None,v=None):
  r=copy.deepcopy(self.r if r is None else r);v=copy.deepcopy(self.v if v is None else v);rich=B.canon(r);v['evidence']=B.sha(rich);carrier=B.canon(v)
  labels={n:base64.b64encode(b).decode() for n,b in {'net.dawn.release':carrier,'net.dawn.signature':b's'*64,'net.dawn.evidence':rich,'net.dawn.installer':self.archive}.items()}
  obj=[dict(Id='sha256:'+'2'*64,RepoDigests=[B.PREFIX+'@'+self.digest],RootFS={'Type':'layers','Layers':[]},Config={'Labels':labels})]
  # Deliberately synthetic signature callback; production checks exact trusted
  # Ed25519 PEM/DER through OpenSSL and independently commissioned pin.
  return obj,lambda raw,sig,key:(raw,sig,key)==(carrier,b's'*64,self.key)
 def test_held_before_host_read(self):
  with patch.object(B,'READY',False),patch.object(sys,'argv',['install-edge-source.py']),patch.object(B,'private_read',side_effect=AssertionError),patch.object(B,'run',side_effect=AssertionError):
   with self.assertRaises(B.Hold):B.main()
 def test_prospective_control_signed_projection_fixture(self):
  obj,verify=self.object();files,ctrl=B.verify_carrier(obj,self.digest,self.pin,self.key,self.now,verify)
  self.assertEqual(files,self.files);self.assertEqual(ctrl['source_order'],[self.run,1])
 def test_signature_before_archive_and_wrong_digest_pin(self):
  obj,verify=self.object()
  with patch.object(B,'bundle',side_effect=AssertionError):
   for args in ((obj,self.digest,self.pin,self.key,self.now,lambda *a:False),(obj,'sha256:'+'3'*64,self.pin,self.key,self.now,verify),(obj,self.digest,'c'*64,self.key,self.now,verify)):
    with self.assertRaises(B.Hold):B.verify_carrier(*args)
 def test_ordinary_runtime_and_mutated_signed_source_held(self):
  r=copy.deepcopy(self.r);r.pop('normal_delivery');obj,verify=self.object(r)
  with self.assertRaises(B.Hold):B.verify_carrier(obj,self.digest,self.pin,self.key,self.now,verify)
  obj,verify=self.object()
  with self.assertRaises(B.Hold):B.verify_carrier(obj,self.digest,self.pin,self.key,B.RISK_MAX_EXPIRY,verify)
  for change in (('RootFS',{'Type':'layers','Layers':['foreign']}),('RepoDigests',[B.PREFIX+'@'+self.digest,B.PREFIX+'@'+'sha256:'+'3'*64])):
   obj,verify=self.object();obj[0][change[0]]=change[1]
   with self.assertRaises(B.Hold):B.verify_carrier(obj,self.digest,self.pin,self.key,self.now,verify)
 def test_classic_fallback_only_for_omitted_projection(self):
  obj,verify=self.object();row=obj[0];labels=row['Config']['Labels']
  raw=B.canon({'os':'linux','architecture':'amd64','rootfs':{'type':'layers','diff_ids':[]},'config':{'Labels':labels}})
  row['Id']='sha256:'+B.sha(raw);row.pop('RootFS');calls=[]
  def proof(asked,digest):calls.append((asked['Id'],digest));return raw
  self.assertEqual(B.verify_carrier(obj,self.digest,self.pin,self.key,self.now,verify,fallback=proof)[0],self.files);self.assertEqual(len(calls),1)
  for invalid in ({'Type':'','Layers':[]},{'Type':None,'Layers':[]},{'Type':'layers','Layers':[],'Unknown':True},{'Layers':[],'Unknown':True}):
   row['RootFS']=invalid
   with self.assertRaises(B.Hold):B.verify_carrier(obj,self.digest,self.pin,self.key,self.now,verify,fallback=lambda *a:self.fail('noncanonical projection fallback'))
  for missing in (None,{}, {'Layers':[]}):
   row['RootFS']=missing
   self.assertEqual(B.verify_carrier(obj,self.digest,self.pin,self.key,self.now,verify,fallback=proof)[0],self.files)
  row['RootFS']={'Type':'foreign','Layers':[]}
  with self.assertRaises(B.Hold):B.verify_carrier(obj,self.digest,self.pin,self.key,self.now,verify,fallback=lambda *a:self.fail('contradiction fallback'))
  row['RootFS']={'Type':'layers','Layers':['foreign']}
  with self.assertRaises(B.Hold):B.verify_carrier(obj,self.digest,self.pin,self.key,self.now,verify,fallback=lambda *a:self.fail('foreign layer fallback'))
  row['RootFS']={'Type':'layers','Layers':[]}
  self.assertEqual(B.verify_carrier(obj,self.digest,self.pin,self.key,self.now,verify,fallback=lambda *a:self.fail('valid projection fallback'))[0],self.files)
  row.pop('RootFS')
  for bad in (raw+b' ',B.canon({'rootfs':{'type':'layers','diff_ids':['evil']},'config':{'Labels':labels}}),B.canon({'rootfs':{'type':'layers','diff_ids':[]},'config':{'Labels':{},'Cmd':['evil']}})):
   row['Id']='sha256:'+B.sha(bad) if bad!=raw+b' ' else 'sha256:'+B.sha(raw)
   with self.assertRaises(B.Hold):B.verify_carrier(obj,self.digest,self.pin,self.key,self.now,verify,fallback=lambda *a:bad)
 def test_defaults_require_raw_and_executable_metadata_holds(self):
  obj,verify=self.object();row=obj[0];labels=row['Config']['Labels']
  rawdict={'os':'linux','architecture':'amd64','rootfs':{'type':'layers','diff_ids':[]},'config':{'Labels':labels,'Env':[B.SCRATCH_PATH],'WorkingDir':'/'}}
  row['Config'].update(Env=[B.SCRATCH_PATH],WorkingDir='/')
  def proof():
   raw=B.canon(rawdict);row['Id']='sha256:'+B.sha(raw);return lambda *_:raw
  with self.assertRaises(B.Hold):B.verify_carrier(obj,self.digest,self.pin,self.key,self.now,verify)
  self.assertEqual(B.verify_carrier(obj,self.digest,self.pin,self.key,self.now,verify,fallback=proof())[0],self.files)
  rawdict['rootfs']['diff_ids']=None
  with self.assertRaises(B.Hold):B.verify_carrier(obj,self.digest,self.pin,self.key,self.now,verify,fallback=proof())
  with patch.object(B,'CLASSIC_NULL_DIFF_IDS_PROVEN',True):self.assertEqual(B.verify_carrier(obj,self.digest,self.pin,self.key,self.now,verify,fallback=proof())[0],self.files)
  rawdict['rootfs']['diff_ids']=[]
  for key,val in (('Env',['EVIL=1']),('Env',[B.SCRATCH_PATH,'EVIL=1']),('WorkingDir','/foreign'),('Entrypoint',['/bin/sh']),('Cmd',['/bin/sh']),('OnBuild',['RUN x']),('Shell',['/bin/sh']),('User','root'),('Healthcheck',{'Test':['CMD','x']}),('Volumes',{'/x':{}}),('ExposedPorts',{'80/tcp':{}}),('OpenStdin',True),('ArgsEscaped',1)):
   for baseline in ({'Labels':labels},{'Labels':labels,'Env':[B.SCRATCH_PATH],'WorkingDir':'/'}):
    row['Config']={**baseline,key:val}
    with self.subTest(key=key,val=val),self.assertRaises(B.Hold):B.verify_carrier(obj,self.digest,self.pin,self.key,self.now,verify,fallback=lambda *_:self.fail('contradiction must not read raw'))
   row['Config']={'Labels':labels,'Env':[B.SCRATCH_PATH]};before=rawdict['config'];rawdict['config']={**before,key:val}
   with self.assertRaises(B.Hold):B.verify_carrier(obj,self.digest,self.pin,self.key,self.now,verify,fallback=proof())
   rawdict['config']=before
  for key,val in (('os','windows'),('architecture','arm64')):
   before=rawdict[key];rawdict[key]=val
   with self.assertRaises(B.Hold):B.verify_carrier(obj,self.digest,self.pin,self.key,self.now,verify,fallback=proof())
   rawdict[key]=before
 def test_explicit_empty_layers_only_fast_path(self):
  obj,verify=self.object();row=obj[0];labels=row['Config']['Labels']
  raw=B.canon({'os':'linux','architecture':'amd64','rootfs':{'type':'layers','diff_ids':None},'config':{'Labels':labels}});row['Id']='sha256:'+B.sha(raw)
  for root in ({'Type':'layers'},{'Type':'layers','Layers':None}):
   row['RootFS']=root
   with self.assertRaises(B.Hold):B.verify_carrier(obj,self.digest,self.pin,self.key,self.now,verify)
   with self.assertRaises(B.Hold):B.verify_carrier(obj,self.digest,self.pin,self.key,self.now,verify,fallback=lambda *_:raw)
   with patch.object(B,'COMMISSIONED_CARRIER',self.digest),patch.object(B,'COMMISSIONED_CONFIG',row['Id']),patch.object(B,'COMMISSIONED_ARCHIVE',self.pin):
    self.assertEqual(B.verify_carrier(obj,self.digest,self.pin,self.key,self.now,verify,fallback=lambda *_:raw)[0],self.files)
  row['RootFS']={'Type':'layers','Layers':[]};self.assertEqual(B.verify_carrier(obj,self.digest,self.pin,self.key,self.now,verify,fallback=lambda *_:self.fail('explicit empty layers uses fast path'))[0],self.files)
 def test_exact_commissioned_config_and_archive_pair(self):
  obj,verify=self.object();row=obj[0];labels=row['Config']['Labels']
  raw=B.canon({'os':'linux','architecture':'amd64','rootfs':{'type':'layers','diff_ids':None},'config':{'Labels':labels,'Env':[B.SCRATCH_PATH],'WorkingDir':'/'}})
  row['Id']='sha256:'+B.sha(raw);row['Config'].update(Env=[B.SCRATCH_PATH],WorkingDir='/');proof=lambda *_:raw
  with patch.object(B,'COMMISSIONED_CARRIER',self.digest),patch.object(B,'COMMISSIONED_CONFIG',row['Id']),patch.object(B,'COMMISSIONED_ARCHIVE',self.pin):
   self.assertEqual(B.verify_carrier(obj,self.digest,self.pin,self.key,self.now,verify,fallback=proof)[0],self.files)
   with self.assertRaises(B.Hold):B.verify_carrier(obj,self.digest,'c'*64,self.key,self.now,verify,fallback=lambda *_:self.fail('wrong archive read'))
   row['Id']='sha256:'+'f'*64
   with self.assertRaises(B.Hold):B.verify_carrier(obj,self.digest,self.pin,self.key,self.now,verify,fallback=lambda *_:self.fail('wrong config read'))
   row['Id']='sha256:'+B.sha(raw);foreign='sha256:'+'f'*64;row['RepoDigests']=[B.PREFIX+'@'+foreign]
   with self.assertRaises(B.Hold):B.verify_carrier(obj,foreign,self.pin,self.key,self.now,verify,fallback=proof)
 def test_classic_private_file_root_only_and_fd_fences(self):
  import stat,types
  with tempfile.TemporaryDirectory() as d:
   path=pathlib.Path(d)/'raw-config';path.write_bytes(b'fixture');path.chmod(0o600)
   lstat=pathlib.Path.lstat;fstat=os.fstat;gid=0;fd_attrs=[];ancestor_drift=False;anc_calls=0
   def trusted(x,mode=None,group=0):
    keys=('st_dev','st_ino','st_mode','st_uid','st_gid','st_size','st_mtime_ns','st_ctime_ns','st_nlink')
    a={k:getattr(x,k) for k in keys};a.update(st_uid=0,st_gid=group)
    if mode is not None:a['st_mode']=stat.S_IFMT(x.st_mode)|mode
    return types.SimpleNamespace(**a)
   def ls(p):
    nonlocal anc_calls
    if p==path:return trusted(lstat(p),group=gid)
    anc_calls+=1;return trusted(lstat(p),0o777 if ancestor_drift and anc_calls>len(path.parents) else 0o700)
   def fs(fd):return trusted(fstat(fd),group=gid)
   def xa(arg,**kw):return fd_attrs if isinstance(arg,int) else []
   with patch.object(pathlib.Path,'lstat',ls),patch.object(pathlib.Path,'resolve',lambda p,strict:p),patch.object(os,'fstat',fs),patch.object(os,'listxattr',side_effect=xa):
    self.assertEqual(B.classic_private_read(path,4096),b'fixture')
    for mode in (0o640,0o604,0o644,0o610,0o601,0o620,0o602):
     path.chmod(mode)
     with self.assertRaises(B.Hold):B.classic_private_read(path,4096)
    path.chmod(0o600);gid=1
    with self.assertRaises(B.Hold):B.classic_private_read(path,4096)
    gid=0;fd_attrs=['system.posix_acl_access']
    with self.assertRaises(B.Hold):B.classic_private_read(path,4096)
    fd_attrs=['user.fixture'];self.assertEqual(B.classic_private_read(path,4096),b'fixture')
    fd_attrs=[];ancestor_drift=True;anc_calls=0
    with self.assertRaises(B.Hold):B.classic_private_read(path,4096)
 def test_classic_store_exact_daemon_layout_only(self):
  obj,verify=self.object();row=obj[0];raw=b'fixture config';row['Id']='sha256:'+B.sha(raw);calls=[]
  def inspect(ref):self.assertEqual(ref,B.PREFIX+'@'+self.digest);return [copy.deepcopy(row)]
  def runner(args,timeout):
   self.assertEqual(timeout,30);self.assertEqual(args[:4],['/usr/bin/docker','info','--format','{{json .DockerRootDir}}'] if '.DockerRootDir' in args[-1] else ['/usr/bin/docker','info','--format','{{json .Driver}}']);return B.canon('/var/lib/docker' if '.DockerRootDir' in args[-1] else 'overlay2')
  def reader(p,cap):
   self.assertEqual(p,pathlib.Path('/var/lib/docker/image/overlay2/imagedb/content/sha256')/row['Id'][7:]);self.assertEqual(cap,B.CLASSIC_CONFIG_CAP);calls.append(p);return raw
  self.assertEqual(B.classic_config_bytes(row,self.digest,inspect,runner,reader),raw);self.assertEqual(len(calls),2)
  for driver,root in (('overlayfs','/var/lib/docker'),('overlay2','/foreign'),('overlay2','/var/lib/docker/../docker'),('overlay2','/var/lib/docker/')):
   def wrong(args,timeout):return B.canon(root if '.DockerRootDir' in args[-1] else driver)
   with self.assertRaises(B.Hold):B.classic_config_bytes(row,self.digest,inspect,wrong,lambda *a:self.fail('unknown store accessed'))
  with self.assertRaises(B.Hold):B.classic_config_bytes(row,self.digest,lambda _:[],runner,lambda *a:self.fail('unbound image accessed'))
 def test_signed_scalar_and_exact_version_serial_reject(self):
  def mutated(change):
   r=copy.deepcopy(self.r);v=copy.deepcopy(self.v);change(r,v);obj,verify=self.object(r,v)
   with self.assertRaises(B.Hold):B.verify_carrier(obj,self.digest,self.pin,self.key,self.now,verify)
  def huge_version(r,v):
   r['run_number']=2**53;day=r['version'].split('-')[0];r['version']=v['version']=f"{day}-{r['run_number']}.{r['attempt']}"
  def huge_order(r,v):
   x=r['normal_delivery'];x['control_order']=x['source_order']=[2**53,1];x['source_proof']['order']=[2**53,1]
  for change in (lambda r,v:r.update(run_number=r['run_number']+1),huge_version,huge_order,lambda r,v:r['normal_delivery'].update(assurance_id=2**53),lambda r,v:r['evidence'].update(risk_expires_at=B.RISK_MAX_EXPIRY+1)):
   mutated(change)
 def test_legacy_app_lock_actual_nonblocking_and_child_inheritance(self):
  with tempfile.TemporaryDirectory() as td:
   paths=tuple(pathlib.Path(td)/str(i) for i in range(5))
   for p in paths:p.write_bytes(b'');p.chmod(0o600)
   with patch.object(B,'APP_LOCKS',paths),patch.object(B,'safe_lock',lambda p,*a,**kw:p.lstat()),patch.object(B.time,'sleep') as sleep,patch.object(B.time,'monotonic',return_value=0):
    with os.fdopen(os.open(paths[2],os.O_RDWR),'rb') as busy:
     fcntl.flock(busy.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
     with self.assertRaises(B.LockHold) as err:
      with B.app_custody():self.fail('busy source custody admitted')
     self.assertEqual(err.exception.category,'BUSY');self.assertEqual([x.args[0] for x in sleep.call_args_list],[10]*30)
     with os.fdopen(os.open(paths[0],os.O_RDWR),'rb') as free:fcntl.flock(free.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
    with B.app_custody() as (fds,fence):
     fence();self.assertEqual(len(fds),5)
     child=subprocess.Popen([sys.executable,'-I','-c','import os,sys; [os.fstat(int(x)) for x in sys.argv[1:]]; sys.stdin.buffer.read(1)',*[str(fd) for fd in fds]],pass_fds=fds,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    try:
     with os.fdopen(os.open(paths[1],os.O_RDWR),'rb') as competitor:
      with self.assertRaises(BlockingIOError):fcntl.flock(competitor.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
    finally:child.communicate(b'x',timeout=10)
    self.assertEqual(child.returncode,0)
    with os.fdopen(os.open(paths[1],os.O_RDWR),'rb') as free:fcntl.flock(free.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
    with self.assertRaises(B.LockHold) as err:
     with B.app_custody() as (fds,fence):
      paths[0].rename(paths[0].with_name('retained'));paths[0].write_bytes(b'');fence()
    self.assertEqual(err.exception.category,'RACE')
 def test_flag_contract_preserve_mode(self):
  self.assertEqual(B.options(['--check','--debug']),(True,['--debug']))
  for args in (['--normal'],['--strict'],['--debug','--verbose'],['--check','--check'],['--carrier','sha256:x']):
   with self.assertRaises(B.Hold):B.options(args)
 def test_missing(self):
  with tempfile.TemporaryDirectory() as td:
   with self.assertRaises(B.LockHold) as e:B.safe_lock(pathlib.Path(td)/'missing','WEB_PATCH')
   self.assertEqual(e.exception.category,'MISSING')
 def test_actual_contention_releases_all(self):
  with tempfile.TemporaryDirectory() as td:
   pts=[pathlib.Path(td)/str(i) for i in range(5)]
   for p in pts:p.touch(mode=0o600)
   busy=os.open(pts[2],os.O_RDWR);fcntl.flock(busy,fcntl.LOCK_EX|fcntl.LOCK_NB);calls=[]
   def sleep(_):
    calls.append(1)
    # Earlier opened app FDs must have been released before sleeping.
    for p in pts[:2]:
     fd=os.open(p,os.O_RDWR)
     try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
     finally:os.close(fd)
    fcntl.flock(busy,fcntl.LOCK_UN)
   try:
    with patch.object(B,'APP_LOCKS',tuple(pts)),patch.object(B,'safe_lock',lambda p,*a,**kw:p.lstat()),patch.object(B.time,'sleep',sleep):
     with B.app_custody() as (fds,fence):self.assertEqual(len(fds),5);fence()
    self.assertEqual(calls,[1])
   finally:os.close(busy)
 def test_no_retry_nonbusy(self):
  for category in ('MISSING','METADATA','ACL','RACE','IO'):
   with patch.object(B,'acquire_one',side_effect=B.LockHold('WEB_PATCH',category)),patch.object(B.time,'sleep') as sleep,patch.object(B.time,'monotonic',return_value=0):
    with self.assertRaises(B.LockHold):
     with B.app_custody():self.fail()
    sleep.assert_not_called()
 def test_bounded_busy(self):
  with patch.object(B,'acquire_one',side_effect=B.LockHold('API_ADMIN','BUSY')),patch.object(B.time,'sleep') as sleep,patch.object(B.time,'monotonic',return_value=0):
   with self.assertRaises(B.LockHold):
    with B.app_custody():self.fail()
   self.assertEqual([x.args[0] for x in sleep.call_args_list],[10]*30)
 def test_strict_acquisition_deadline_and_prior_busy(self):
  from unittest.mock import Mock
  for prior in (False,True):
   for late in (300,301):
    for phase in ('before','after','final'):
     with self.subTest(prior=prior,late=late,phase=phase):
      clock=[0];closed=[];calls=[];checks=[]
      identity=Mock()
      def acquire(p,role,held):
       calls.append(role);held.callback(closed.append,role)
       if prior and len(calls)==1:raise B.LockHold(role,'BUSY')
       def check():
        checks.append(role)
        if phase=='after' or phase=='final' and len(checks)==2:clock[0]=late
       return 7,check
      def sleep(x):clock[0]+=x
      def now():
       if phase=='before' and (not prior or len(calls)==1 and clock[0]>0) and clock[0]!=late:
        if not prior:clock[0]=late
        else:clock[0]=late
       return clock[0]
      # For no-prior pre-attempt deadline, initial reading must establish zero.
      first=[True]
      def monotonic():
       if first[0]:first[0]=False;return 0
       return now()
      with patch.object(B,'acquire_one',side_effect=acquire),patch.object(B,'lock_identity',return_value=identity),patch.object(B,'safe_lock',return_value=identity),patch.object(B.os,'fstat',return_value=identity),patch.object(B.time,'monotonic',side_effect=monotonic),patch.object(B.time,'sleep',side_effect=sleep):
       with self.assertRaises(B.LockHold) as err:
        with B.bounded_custody((pathlib.Path('/fixture'),),('EDGE',)):self.fail('late custody admitted')
      self.assertEqual(err.exception.category,'BUSY' if prior else 'IO')
      self.assertEqual(closed,calls)
      if phase=='before':self.assertEqual(len(calls),int(prior))
 def test_final_sleep_custody_drift_is_not_busy_timeout(self):
  clock=[0];closed=[];waits=[];old=object();new=object()
  def acquire(p,role,held):
   held.callback(closed.append,role)
   error=B.LockHold(role,'BUSY');error.identity=old;raise error
  def sleep(x):waits.append(x);clock[0]+=x
  for drift in ('RACE','ACL'):
   clock[0]=0;closed.clear();waits.clear()
   def safe(p,role,**kw):
    if clock[0]>=300:
     if drift=='ACL':raise B.LockHold(role,'ACL')
     return new
    return old
   with patch.object(B,'acquire_one',side_effect=acquire) as attempt,patch.object(B,'safe_lock',side_effect=safe),patch.object(B,'lock_identity',side_effect=lambda x:x),patch.object(B.time,'monotonic',side_effect=lambda:clock[0]),patch.object(B.time,'sleep',side_effect=sleep):
    with self.assertRaises(B.LockHold) as err:
     with B.bounded_custody((pathlib.Path('/fixture'),),('EDGE',)):self.fail('late custody admitted')
   self.assertEqual(err.exception.category,drift)
   self.assertEqual(waits,[10]*30);self.assertEqual(attempt.call_count,30);self.assertEqual(closed,['EDGE']*30)
 def test_successor_explicit_held_and_legacy_options_unchanged(self):
  self.assertTrue(B.SUCCESSOR_READY);self.assertEqual(B.source_options(['--successor','--check','--debug']),(True,True,['--debug']))
  self.assertEqual(B.source_options(['--check']),(False,True,[]))
  with self.assertRaises(B.Hold):B.source_options(['--successor','--successor'])
  with patch.object(B,'SUCCESSOR_READY',False),patch.object(sys,'argv',['install-edge-source.py','--successor']),patch.object(B,'private_read',side_effect=AssertionError),patch.object(B,'run',side_effect=AssertionError):
   with self.assertRaises(B.Hold):B.main()
 def test_exact_successor_pin_order_and_config(self):
  obj,verify=self.object()
  with patch.multiple(B,SUCCESSOR_READY=True,SUCCESSOR_CARRIER=self.digest,SUCCESSOR_CONFIG=obj[0]['Id'],SUCCESSOR_ARCHIVE=self.pin,SUCCESSOR_REVISION=self.control,SUCCESSOR_ORDER=(self.run,1)):
   self.assertEqual(B.verify_carrier(obj,self.digest,self.pin,self.key,self.now,verify)[0],self.files)
   with patch.object(B,'SUCCESSOR_ORDER',(self.run+1,1)),self.assertRaises(B.Hold):B.verify_carrier(obj,self.digest,self.pin,self.key,self.now,verify)
   with patch.object(B,'SUCCESSOR_CONFIG','sha256:'+'f'*64),self.assertRaises(B.Hold):B.verify_carrier(obj,self.digest,self.pin,self.key,self.now,verify)
 def test_successor_probe_only_contends_own_lock_and_releases(self):
  with tempfile.TemporaryDirectory() as td:
   etc=pathlib.Path(td);p=etc/'install.lock';p.touch(mode=0o600);fd=os.open(p,os.O_RDWR);fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB);calls=[]
   def release(delay):calls.append(delay);fcntl.flock(fd,fcntl.LOCK_UN)
   try:
    with patch.object(B,'ETC',etc),patch.object(B,'safe_lock',lambda p,*a,**kw:p.lstat()),patch.object(B,'app_custody',side_effect=AssertionError('peer custody forbidden')),patch.object(B.time,'sleep',side_effect=release):
     B.successor_probe()
    self.assertEqual(calls,[10]);fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
   finally:os.close(fd)
 def test_successor_lock_inode_replaced_while_waiting_holds(self):
  with tempfile.TemporaryDirectory() as td:
   etc=pathlib.Path(td);p=etc/'install.lock';p.touch(mode=0o600);fd=os.open(p,os.O_RDWR);fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
   def replace(_):p.rename(etc/'retained');p.touch(mode=0o600)
   try:
    with patch.object(B,'ETC',etc),patch.object(B,'safe_lock',lambda p,*a,**kw:p.lstat()),patch.object(B.time,'sleep',side_effect=replace) as sleep:
     with self.assertRaises(B.LockHold) as err:B.successor_probe()
     self.assertEqual(err.exception.category,'RACE');sleep.assert_called_once()
   finally:os.close(fd)
 def test_eacces_not_retryable(self):
  import errno
  with tempfile.TemporaryDirectory() as td:
   etc=pathlib.Path(td);p=etc/'install.lock';p.touch(mode=0o600)
   with patch.object(B,'ETC',etc),patch.object(B,'safe_lock',lambda p,*a,**kw:p.lstat()),patch.object(B.fcntl,'flock',side_effect=BlockingIOError(errno.EACCES,'permission')),patch.object(B.time,'sleep') as sleep:
    with self.assertRaises(B.LockHold) as err:B.successor_probe()
    self.assertEqual(err.exception.category,'IO');sleep.assert_not_called()
if __name__=='__main__':unittest.main()
