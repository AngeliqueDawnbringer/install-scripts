"""Actual wrapper-unpacked legacy adopter API, disposable files only."""
import contextlib,hashlib,importlib.util,os,shutil,subprocess,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).parent
import normal_runtime as U
spec=importlib.util.spec_from_file_location('fixture_legacy_stage_adoption',ROOT/'normal-adopt.py')
A=importlib.util.module_from_spec(spec);spec.loader.exec_module(A)
def load(n,p):
 m=types.ModuleType(n);m.__file__=str(p);exec(compile(p.read_bytes(),str(p),'exec'),m.__dict__);return m
class ActualLegacyStage(unittest.TestCase):
 def test_verify_or_stage_actual_unpacked_adopter(self):
  with tempfile.TemporaryDirectory() as td,tempfile.TemporaryDirectory() as wd:
   temp=Path(td);script=Path(wd)/'fixture.sh'
   wrapper=Path(os.environ['DAWN_TEST_INSTALLER_PATH']).read_bytes()
   script.write_bytes(wrapper.rsplit(b'main "$@"\n',1)[0]+b'unpack_api "$1"\nunpack_api_receive_held "$1"\n')
   subprocess.run(['/bin/bash',str(script),td],env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},capture_output=True,check=True,timeout=30)
   base=load('actual_base_checker',temp/'api-receive-check.py')
   actual=(temp/'api-source-adopt.py').read_bytes();self.assertEqual(hashlib.sha256(actual).hexdigest(),base.ADOPTER_PIN)
   adopter=load('actual_legacy_adopter',temp/'api-source-adopt.py')
   self.assertFalse(hasattr(adopter,'stage_locked'));self.assertTrue(callable(adopter.stage))
   source=temp/'candidate';root=temp/'fixture-installed';root.mkdir(mode=0o700);dst=root/'typed-controller-v1';current=root/'roll.py';state=root/'state.json'
   old=b'old untouched incumbent';current.write_bytes(old);state.write_bytes(b'old state')
   class Local:
    def lineage(self,p):
      if not Path(p).resolve().is_relative_to(root):raise RuntimeError('fixture root')
    def read(self,p):return Path(p).read_bytes()
    def exists(self,p):return Path(p).exists() or Path(p).is_symlink()
    def syncdir(self,p):
      fd=os.open(Path(p).parent,os.O_DIRECTORY|os.O_NOFOLLOW)
      try:os.fsync(fd)
      finally:os.close(fd)
   local=Local()
   with patch.object(adopter,'DST',dst),patch.object(adopter,'CURRENT',current),patch.object(adopter,'STATE',state),patch.object(adopter,'ROOT',root),patch.object(U.L,'ROOT',root),patch.object(U.L,'STATE',state),patch.object(U,'SOURCE',current),patch.object(adopter,'app_locks',side_effect=AssertionError('self reacquire')):
    original=adopter.package(local,source);checks=[]
    def check():
      checks.append(True);self.assertEqual(current.read_bytes(),old);self.assertEqual(state.read_bytes(),b'old state')
    A.stage_legacy_locked(local,adopter,source,check)
    self.assertEqual(adopter.package(local,dst),original);self.assertEqual(len(checks),3)
    first_inode=dst.stat().st_ino;checks.clear();A.stage_legacy_locked(local,adopter,source,check)
    self.assertEqual(dst.stat().st_ino,first_inode);self.assertEqual(len(checks),2)
    (dst/'foreign.py').write_bytes(b'foreign')
    with self.assertRaises(RuntimeError):A.stage_legacy_locked(local,adopter,source,check)
    self.assertEqual((dst/'foreign.py').read_bytes(),b'foreign');self.assertEqual(current.read_bytes(),old)
    shutil.rmtree(dst);count=[0]
    def drift():
     count[0]+=1
     if count[0]==2:raise RuntimeError('fixture state drift before exclusive rename')
     check()
    with self.assertRaisesRegex(RuntimeError,'fixture state drift'):A.stage_legacy_locked(local,adopter,source,drift)
    self.assertFalse(dst.exists());quarantine=[x for x in root.iterdir() if x.name.startswith('.typed-controller-')];self.assertEqual(len(quarantine),1);self.assertEqual(adopter.package(local,quarantine[0]),original);self.assertEqual(current.read_bytes(),old)
if __name__=='__main__':unittest.main()
