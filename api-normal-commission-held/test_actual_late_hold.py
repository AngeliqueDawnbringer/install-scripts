"""Actual unpacked Local and kernel OFDs, disposable root projection only."""
import contextlib,fcntl,hashlib,importlib.util,json,os,stat,subprocess,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).parent
import normal_runtime as U
import runtime_adapter as L
spec=importlib.util.spec_from_file_location('fixture_late_adoption',ROOT/'normal-adopt.py');A=importlib.util.module_from_spec(spec);spec.loader.exec_module(A)
def load(n,p):
 m=types.ModuleType(n);m.__file__=str(p);exec(compile(p.read_bytes(),str(p),'exec'),m.__dict__);return m
class RootProjection:
 def __init__(self,st):
  for n in ('st_dev','st_ino','st_mode','st_nlink','st_size','st_mtime_ns','st_ctime_ns'):setattr(self,n,getattr(st,n))
  self.st_uid=self.st_gid=0
class P:
 def __init__(self,p):self.p=p
 def __str__(self):return str(self.p)
 def __fspath__(self):return str(self.p)
 @property
 def parent(self):return self.p.parent
 def lstat(self):return RootProjection(self.p.lstat())
class Cases(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name);self.work=self.root/'unpack';self.work.mkdir()
  wrapper=Path(os.environ['DAWN_TEST_INSTALLER_PATH']).read_bytes();script=self.root/'fixture.sh'
  script.write_bytes(wrapper.rsplit(b'main "$@"\n',1)[0]+b'unpack_api "$1"\nunpack_api_receive_held "$1"\n')
  subprocess.run(['/bin/bash',str(script),str(self.work)],env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},capture_output=True,check=True,timeout=30)
  self.adopter=load('actual_adopter',self.work/'api-source-adopt.py')
  original=self.adopter.original(self.work/'adopt-controller.py');self.local=original.Local()
  self.rootdir=self.root/'installed';self.rootdir.mkdir(mode=0o700)
  self.intent=self.rootdir/'intent';self.complete=self.rootdir/'complete';self.witness=self.rootdir/'witness';self.source=self.rootdir/'roll.py';self.source.write_bytes(b'normal source')
  self.ib=b'owned intent';self.cb=b'owned complete';self.sb=self.source.read_bytes()
  # Real Local.backup/syncdir/exists; project root lineage/read to disposable
  # nonroot directories. No source or production path is used.
  def lineage(p):
   p=Path(p);self.assertTrue(p.resolve().is_relative_to(self.root));self.assertFalse(p.is_symlink())
  def read(p):
   p=Path(p);lineage(p.parent);self.assertFalse(p.is_symlink())
   with os.fdopen(os.open(p,os.O_RDONLY|os.O_NOFOLLOW),'rb') as f:return f.read()
  self.local.lineage=lineage;self.local.read=read
  self.local.backup(self.complete,self.cb)
  self.paths=[P(self.rootdir/('lock'+str(i))) for i in range(4)]
  for p in self.paths:p.p.touch(mode=0o600)
  self.opened=[];self.closed=[]
  def op(path,*args):
   fd=os.open(path,*args);self.opened.append(fd);return fd
  def close(fd):self.closed.append(fd);os.close(fd)
  osproj=types.SimpleNamespace(open=op,close=close,fstat=lambda fd:RootProjection(os.fstat(fd)),listxattr=os.listxattr,O_RDWR=os.O_RDWR,O_NOFOLLOW=os.O_NOFOLLOW,O_NONBLOCK=os.O_NONBLOCK)
  self.adapter=types.SimpleNamespace(LOCKS=tuple(self.paths),os=osproj,stat=stat,fcntl=fcntl,dircheck=lambda p:None,identity=L.identity,need=L.need)
  self.patch=patch.multiple(U,SOURCE_INTENT=self.intent,SOURCE_COMMITTED=self.complete,SOURCE_WITNESS=self.witness,SOURCE=self.source,NORMAL_ROOT=self.rootdir/'normal-controller-v1');self.patch.start();self.addCleanup(self.patch.stop)
  self.p2=patch.object(U.L,'ROOT',self.rootdir);self.p2.start();self.addCleanup(self.p2.stop)
  self.owner=A.completion_identity(self.local,self.cb)
 def late(self,fds,fence):
  self.assertEqual(len(fds),4)
  def checks():
   fence(tuple(map(str,self.paths)))
   for fd in fds:os.fstat(fd)
   self.assertEqual(self.source.read_bytes(),self.sb)
  A.preserve_late_hold(self.local,self.sb,self.ib,self.cb,self.owner,checks)
 def induce(self,action=lambda:None):
  with A.source_app_locks(self.adapter,self.late):
   action();raise RuntimeError('late failure')
 def test_actual_late_intent_restore_before_fd_close(self):
  with self.assertRaisesRegex(RuntimeError,'late failure'):self.induce()
  self.assertEqual(self.intent.read_bytes(),self.ib);self.assertEqual(self.complete.read_bytes(),self.cb)
  self.assertEqual(len(self.opened),len(self.closed))
 def test_actual_backup_failure_revokes_exact_marker_no_delete(self):
  with patch.object(self.local,'backup',side_effect=OSError('fixture write failed')),self.assertRaisesRegex(OSError,'fixture write failed'):self.induce()
  self.assertFalse(self.intent.exists());self.assertTrue(self.complete.exists())
  v=json.loads(self.complete.read_bytes());self.assertEqual(v['schema'],'api-normal-controller-source-revoked-v1');self.assertEqual(v['completion_sha256'],hashlib.sha256(self.cb).hexdigest())
  self.assertEqual(len(self.opened),len(self.closed))
  with patch.object(U,'pins',return_value=('a'*64,'b'*64,'c'*64)),self.assertRaisesRegex(RuntimeError,'NORMAL_COMMITTED_SCHEMA'):U.validate_committed(self.complete.read_bytes(),None,None,None,None)
 def test_same_bytes_foreign_completion_not_revoked(self):
  def replace():
   other=self.rootdir/'foreign';other.write_bytes(self.cb);other.chmod(0o600);os.replace(other,self.complete)
  with self.assertRaisesRegex(RuntimeError,'late failure'):self.induce(replace)
  self.assertEqual(self.complete.read_bytes(),self.cb);self.assertEqual(self.intent.read_bytes(),self.ib);self.assertNotEqual(A.completion_identity(self.local,self.cb),self.owner)
 def test_lost_canonical_lock_never_mutates_late_marker(self):
  def drift():
   p=self.paths[0].p;p.rename(p.with_suffix('.retained'));p.touch(mode=0o600)
  with patch.object(self.local,'backup',side_effect=AssertionError('unexpected write')),self.assertRaises(RuntimeError):self.induce(drift)
  self.assertFalse(self.intent.exists());self.assertEqual(self.complete.read_bytes(),self.cb);self.assertEqual(len(self.opened),len(self.closed))
 def test_actual_postyield_fence_failure_never_mutates_unknown_domain(self):
  with patch.object(self.local,'backup',side_effect=AssertionError('unexpected write')),self.assertRaises(RuntimeError):
   with A.source_app_locks(self.adapter,self.late):
    p=self.paths[0].p;p.rename(p.with_suffix('.retained'));p.touch(mode=0o600)
  self.assertFalse(self.intent.exists());self.assertEqual(self.complete.read_bytes(),self.cb);self.assertEqual(len(self.opened),len(self.closed))
 def test_foreign_intent_preserved(self):
  self.local.backup(self.intent,b'foreign intent')
  with patch.object(self.local,'backup',side_effect=AssertionError('unexpected write')),self.assertRaisesRegex(RuntimeError,'FOREIGN_NORMAL_INTENT'):self.induce()
  self.assertEqual(self.intent.read_bytes(),b'foreign intent');self.assertEqual(self.complete.read_bytes(),self.cb)
 def test_legacy_temp_same_bytes_replacement_and_lost_fence_quarantined(self):
  self.adopter.DST=self.rootdir/'typed-controller-v1';self.adopter.CURRENT=self.source;self.adopter.STATE=U.L.STATE
  original=self.adopter.package(self.local,self.work/'candidate');count=[0];replacement=[]
  def checks():
   count[0]+=1
   if count[0]==2:
    q=next(x for x in self.rootdir.iterdir() if x.name.startswith('.typed-controller-'))
    f=q/'SHA256SUMS';old=f.stat().st_ino;other=q/'replacement';other.write_bytes(f.read_bytes());other.chmod(0o600);os.replace(other,f);replacement.append(f.stat().st_ino);self.assertNotEqual(old,replacement[0]);raise RuntimeError('fence lost')
  with self.assertRaisesRegex(RuntimeError,'fence lost'):A.stage_legacy_locked(self.local,self.adopter,self.work/'candidate',checks)
  q=next(x for x in self.rootdir.iterdir() if x.name.startswith('.typed-controller-'))
  self.assertEqual((q/'SHA256SUMS').stat().st_ino,replacement[0]);self.assertEqual(self.adopter.package(self.local,q),original);self.assertFalse(self.adopter.DST.exists());self.assertEqual(self.source.read_bytes(),self.sb)
 def test_normal_temp_same_bytes_replacement_quarantined(self):
  data={'SHA256SUMS':b'exact','normal_plan.py':b'fixture'};replacement=[]
  def checks():
   q=next(x for x in self.rootdir.iterdir() if x.name.startswith('.normal-controller-'))
   f=q/'SHA256SUMS';old=f.stat().st_ino;other=q/'replacement';other.write_bytes(f.read_bytes());other.chmod(0o600);os.replace(other,f);replacement.append(f.stat().st_ino);self.assertNotEqual(old,replacement[0]);raise RuntimeError('fence lost')
  with self.assertRaisesRegex(RuntimeError,'fence lost'):A.write_new_package(self.local,self.adopter,data,checks)
  q=next(x for x in self.rootdir.iterdir() if x.name.startswith('.normal-controller-'))
  self.assertEqual((q/'SHA256SUMS').stat().st_ino,replacement[0]);self.assertEqual((q/'SHA256SUMS').read_bytes(),data['SHA256SUMS']);self.assertFalse(U.NORMAL_ROOT.exists())
 def test_same_bytes_temp_replacement_rejected_even_guard_passes(self):
  data={'SHA256SUMS':b'exact','normal_plan.py':b'fixture'};record=[]
  def checks():
   q=next(x for x in self.rootdir.iterdir() if x.name.startswith('.normal-controller-'))
   f=q/'SHA256SUMS';old=f.stat().st_ino;other=q/'replacement';other.write_bytes(f.read_bytes());other.chmod(0o600);os.replace(other,f);record.append(f.stat().st_ino);self.assertNotEqual(old,record[0])
  with self.assertRaisesRegex(RuntimeError,'STAGED_FILE_IDENTITY'):A.write_new_package(self.local,self.adopter,data,checks)
  q=next(x for x in self.rootdir.iterdir() if x.name.startswith('.normal-controller-'))
  self.assertEqual((q/'SHA256SUMS').stat().st_ino,record[0]);self.assertFalse(U.NORMAL_ROOT.exists())
 def commission_fixture(self,variant):
  # Actual commission filesystem path and actual unpacked Local/adopter.
  # Only authoritative source/Edge/role observation is a bounded synthetic
  # callback; readiness enabled in local test process, never source.
  self.complete.unlink();old=b'fixture old source';self.source.write_bytes(old);self.source.chmod(0o700)
  state=self.rootdir/'state.json';state.write_bytes(b'fixture state')
  self.adopter.DST=self.rootdir/'typed-controller-v1';self.adopter.CURRENT=self.source;self.adopter.STATE=state;self.adopter.OLD=hashlib.sha256(old).hexdigest()
  source=(ROOT/'normal-roll.py').read_bytes();package={p.name:p.read_bytes() for p in (ROOT/'normal-controller-v1').iterdir()}
  packet={'initial_state_sha256':'a'*64,'source':dict(manifest_sha256=U.F.EDGE_MANIFEST,marker_sha256='b'*64,water_sha256='c'*64,pair_sha256='d'*64,package_sha256='e'*64)}
  roll=types.SimpleNamespace(source_boot_id=lambda:'fixture-boot',source_lock_identities=lambda fds:[list(L.identity(os.fstat(fd))[:6]) for fd in fds],trusted_read=self.local.read,NORMAL_PACKAGE_SHA=A.NORMAL_PACKAGE_SHA,NORMAL_RECEIPT_SHA=A.NORMAL_RECEIPT_SHA,NORMAL_SELF_SHA=A.NORMAL_SOURCE_SHA)
  observations=[];synced=[];guard_fails=[];real_sync=self.local.syncdir;real_backup=self.local.backup
  def prove(*args):
   args[-1]();observations.append((self.intent.exists(),self.complete.exists(),self.source.read_bytes()))
   if variant=='final_proof_failure' and len(observations)==4:raise RuntimeError('fixture final proof failure')
   return packet
  def sync(path):
   if variant=='unlink_sync_failure' and path==self.intent and not path.exists() and not synced:
    synced.append(True);raise OSError('fixture intent directory sync failure')
   real_sync(path)
  def package_guard():
   if variant in ('guard_after_unlink','guard_revoke_after_unlink','foreign_source_after_unlink','foreign_marker_after_unlink','foreign_marker_revoke_after_unlink') and self.complete.exists() and not self.intent.exists():
    guard_fails.append(True)
    if variant=='foreign_source_after_unlink':
     other=self.rootdir/'foreign-source';other.write_bytes(self.source.read_bytes());other.chmod(0o700);os.replace(other,self.source)
    if variant in ('foreign_marker_after_unlink','foreign_marker_revoke_after_unlink'):
     other=self.rootdir/'foreign-marker';other.write_bytes(self.complete.read_bytes());other.chmod(0o600);os.replace(other,self.complete)
    raise RuntimeError('fixture repeated package guard failure')
  def backup(path,raw):
   if variant in ('guard_revoke_after_unlink','foreign_marker_revoke_after_unlink') and path==self.intent and guard_fails:raise OSError('fixture intent restore failed')
   return real_backup(path,raw)
  optional_intent=self.rootdir/'optional-intent';optional_commit=self.rootdir/'optional-committed'
  with patch.object(A,'READY',True),patch.object(U,'READY',True),patch.object(U.L,'STATE',state),patch.object(U,'OPTIONAL_INTENT',optional_intent),patch.object(U,'OPTIONAL_COMMITTED',optional_commit),patch.object(self.adopter,'paused',return_value=None),patch.object(A.R,'normal_check_locked',side_effect=prove),patch.object(self.local,'syncdir',side_effect=sync),patch.object(self.local,'backup',side_effect=backup):
   def run():return A.commission(None,None,roll,None,self.adapter,None,None,self.work/'candidate',self.local,self.adopter,None,None,package_guard,package['normal-target-receipt.json'],source,package,packet)
   if variant=='good':
    result=run();self.assertTrue(result['source_applied']);self.assertFalse(result['activation_authorized']);self.assertFalse(self.intent.exists())
   else:
    with self.assertRaises((RuntimeError,OSError)):run()
    if variant in ('guard_revoke_after_unlink','foreign_source_after_unlink','foreign_marker_revoke_after_unlink'):self.assertFalse(self.intent.exists())
    else:self.assertTrue(self.intent.exists())
  self.assertEqual(len(observations),4);self.assertEqual(observations[-1],(True,True,source))
  self.assertEqual(self.source.read_bytes(),source);self.assertEqual(json.loads(self.complete.read_bytes())['schema'],'api-normal-controller-source-revoked-v1' if variant=='guard_revoke_after_unlink' else 'api-normal-controller-source-committed-v3')
  if variant in ('guard_after_unlink','guard_revoke_after_unlink','foreign_source_after_unlink','foreign_marker_after_unlink','foreign_marker_revoke_after_unlink'):self.assertEqual(guard_fails,[True])
  if variant=='guard_revoke_after_unlink':
   with patch.object(U,'pins',return_value=('a'*64,'b'*64,'c'*64)),self.assertRaisesRegex(RuntimeError,'NORMAL_COMMITTED_SCHEMA'):U.validate_committed(self.complete.read_bytes(),None,None,None,None)
  # Actual runtime committed() under same real disposable lock domain.
  # Only root-owned file reads are projected to this nonroot fixture.
  if variant in ('good','foreign_source_after_unlink','foreign_marker_revoke_after_unlink'):
   with patch.object(U,'READY',True),patch.object(U.L,'LOCKS',tuple(self.paths)),patch.object(U,'OPTIONAL_INTENT',optional_intent),patch.object(U,'OPTIONAL_COMMITTED',optional_commit),patch.object(U.L,'read',side_effect=lambda path,*a:self.local.read(path)):
    with A.source_app_locks(self.adapter,lambda *_:None) as (fds,fence):
     ops=U.NormalOps(fds,fence,None,roll,None,None,None,None)
     if variant=='good':
      obj,_=ops.committed();self.assertEqual(obj['source_identity'],list(L.identity(self.source.lstat())))
     else:
      reason='NORMAL_COMPLETION_WITNESS' if variant=='foreign_marker_revoke_after_unlink' else 'NORMAL_COMMITTED_SOURCE_IDENTITY'
      with self.assertRaisesRegex(RuntimeError,reason):ops.committed()
  self.assertEqual(len(self.opened),len(self.closed))
 def test_actual_commission_final_proof_precedes_intent_unlink(self):self.commission_fixture('good')
 def test_actual_commission_final_proof_failure_sticky(self):self.commission_fixture('final_proof_failure')
 def test_actual_commission_unlink_sync_failure_sticky_restored(self):self.commission_fixture('unlink_sync_failure')
 def test_actual_commission_repeating_package_guard_after_unlink_restores_sticky(self):self.commission_fixture('guard_after_unlink')
 def test_actual_commission_repeating_package_guard_and_intent_failure_revokes(self):self.commission_fixture('guard_revoke_after_unlink')
 def test_actual_commission_same_byte_foreign_source_not_touched(self):self.commission_fixture('foreign_source_after_unlink')
 def test_actual_commission_foreign_completion_sticky_restored_no_marker_mutation(self):self.commission_fixture('foreign_marker_after_unlink')
 def test_actual_commission_foreign_completion_restore_failure_witness_denies(self):self.commission_fixture('foreign_marker_revoke_after_unlink')
if __name__=='__main__':unittest.main()
