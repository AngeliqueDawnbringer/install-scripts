import os,pathlib,sys,tempfile,unittest
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent/'payload'))
import commission as C
class Test(unittest.TestCase):
 def setUp(self):
  self.assertEqual(os.geteuid(),0)
  self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup)
  self.file=pathlib.Path(self.t.name)/'compose.yaml';old=C.C.incumbent('sha256:'+'1'*64);self.file.write_bytes(old);self.file.chmod(0o644)
  self.patcher=patch.object(C,'FILE',self.file);self.patcher.start();self.addCleanup(self.patcher.stop)
  raw,meta,parent=C.root_file(self.file);plan,new=C.C.plan(raw,'sha256:'+'1'*64,'2'*64);self.p={'raw':raw,'new':new,'meta':meta,'parent':parent,'plan':plan}
 def test_real_atomic_exchange_and_restore(self):
  with patch.object(C,'recheck',lambda p:None):
   x=C.compose_exchange(self.p);self.assertEqual(self.file.read_bytes(),self.p['new']);self.assertEqual((self.file.parent/x['backup']).read_bytes(),self.p['raw'])
   C.restore_compose(self.p,x);self.assertEqual(self.file.read_bytes(),self.p['raw'])
 def test_exchange_fsync_failure_restores_original(self):
  original=C.rename;calls=[0]
  def fail_after(fd,a,b,flags):
   original(fd,a,b,flags);calls[0]+=1
   if calls[0]==1:raise OSError('fixture fsync uncertain')
  with patch.object(C,'recheck',lambda p:None),patch.object(C,'rename',fail_after):
   with self.assertRaises(OSError):C.compose_exchange(self.p)
  self.assertEqual(self.file.read_bytes(),self.p['raw'])
 def test_changed_incumbent_holds(self):
  self.file.write_bytes(b'changed')
  with patch.object(C,'recheck',lambda p:None),self.assertRaises(C.Hold):C.compose_exchange(self.p)
  self.assertEqual(self.file.read_bytes(),b'changed')
 def test_changed_after_exchange_not_overwritten(self):
  with patch.object(C,'recheck',lambda p:None):
   x=C.compose_exchange(self.p);self.file.write_bytes(b'foreign')
   with self.assertRaises(C.Hold):C.restore_compose(self.p,x)
   self.assertEqual(self.file.read_bytes(),b'foreign')
if __name__=='__main__':unittest.main(verbosity=2)
