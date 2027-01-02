import os,pathlib,tempfile,unittest
import allocator as A
class Spool(unittest.TestCase):
 def test_root_custody_and_tamper(self):
  self.assertEqual(os.geteuid(),0,'use isolated root-mapped namespace only')
  with tempfile.TemporaryDirectory() as td:
   d=pathlib.Path(td)/'tickets';d.mkdir(mode=0o700);raw=b'local cached fixture proof';digest=A.sha(raw);p=d/(digest+'.json');p.write_bytes(raw);p.chmod(0o600)
   s=A.OfflineTickets(d,A.identity(d.lstat()),os.getgid());self.assertEqual(s(digest),raw)
   p.chmod(0o660)
   with self.assertRaises(A.Hold):s(digest)
if __name__=='__main__':unittest.main(verbosity=2)
