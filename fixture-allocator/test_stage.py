import os,pathlib,tempfile,unittest,hashlib
from unittest.mock import patch
import stage as S
class Tests(unittest.TestCase):
 def setUp(self):
  self.assertEqual(os.geteuid(),0,'root-mapped disposable test only')
  self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);r=pathlib.Path(self.t.name)
  self.src=r/'src';self.src.mkdir(mode=0o700);self.binary=r/'binary';self.binary.mkdir(mode=0o700);self.units=r/'units';self.units.mkdir(mode=0o700)
  self.vals={n:('fixture '+n).encode() for n in S.INSTALL}
  for n,b in self.vals.items():(self.src/n).write_bytes(b);(self.src/n).chmod(0o600)
  m=b''.join((S.sha(v)+'  '+n+'\n').encode() for n,v in sorted(self.vals.items()));(self.src/'SHA256SUMS').write_bytes(m);(self.src/'SHA256SUMS').chmod(0o600);self.pin=S.sha(m)
  self.fd=os.open(self.src,S.DIR);self.addCleanup(os.close,self.fd);self.sid=S.identity(os.fstat(self.fd))
  self.roots={}
  for k,p in [('binary',self.binary),('units',self.units)]:
   fd=os.open(p,S.DIR);self.addCleanup(os.close,fd);self.roots[k]=(fd,S.identity(os.fstat(fd)))
 def test_verified_once_and_installed_exact_readback(self):
  vals=S.verified_package(self.fd,self.sid,self.pin)
  # Source changes after authenticated read; staging uses only held exact bytes.
  (self.src/'allocator.py').write_bytes(b'changed later')
  tx=S.Transaction()
  try:
   S.stage(self.roots,vals,tx)
   for n,(k,leaf,m) in S.INSTALL.items():
    p=(self.binary if k=='binary' else self.units)/leaf
    self.assertEqual(p.read_bytes(),self.vals[n]);self.assertEqual(S.identity(p.lstat())[2:],(0,0,m))
  finally:tx.rollback();tx.close()
  self.assertEqual(os.listdir(self.binary),[]);self.assertEqual(os.listdir(self.units),[])
 def test_wrong_digest_symlink_and_alias(self):
  with self.assertRaises(S.Hold):S.verified_package(self.fd,self.sid,'1'*64)
  p=self.src/'allocator.py';p.unlink();p.symlink_to(self.src/'client.py')
  with self.assertRaises((OSError,S.Hold)):S.verified_package(self.fd,self.sid,self.pin)
 def test_rollback_leaves_changed_unknown_bytes(self):
  vals=S.verified_package(self.fd,self.sid,self.pin);tx=S.Transaction()
  try:
   S.stage(self.roots,vals,tx);p=self.binary/'allocator.py';p.write_bytes(b'foreign change')
   tx.rollback();self.assertEqual(p.read_bytes(),b'foreign change')
  finally:tx.close()
 def test_changed_mode_same_bytes_preserved(self):
  vals=S.verified_package(self.fd,self.sid,self.pin);tx=S.Transaction()
  try:
   S.stage(self.roots,vals,tx);p=self.binary/'allocator.py';p.chmod(0o600)
   tx.rollback();self.assertEqual(p.read_bytes(),self.vals['allocator.py'])
  finally:tx.close()
 def test_same_bytes_rewrite_preserved(self):
  vals=S.verified_package(self.fd,self.sid,self.pin);tx=S.Transaction()
  try:
   S.stage(self.roots,vals,tx);p=self.binary/'allocator.py';before=p.stat();p.write_bytes(self.vals['allocator.py'])
   if p.stat().st_ctime_ns==before.st_ctime_ns:os.utime(p,ns=(before.st_atime_ns,before.st_mtime_ns+1000000))
   tx.rollback();self.assertEqual(p.read_bytes(),self.vals['allocator.py'])
  finally:tx.close()
 def test_bad_target_mode_and_existing_file(self):
  vals=S.verified_package(self.fd,self.sid,self.pin);tx=S.Transaction()
  try:
   (self.binary/'allocator.py').write_bytes(b'foreign')
   with self.assertRaises(FileExistsError):S.stage(self.roots,vals,tx)
   self.assertEqual((self.binary/'allocator.py').read_bytes(),b'foreign')
  finally:tx.rollback();tx.close()
 def test_root_private_ancestor_guard(self):
  # Explicit unsafe ancestor, independent of local temp directory policy.
  self.src.parent.chmod(0o770)
  try:
   with self.assertRaises(S.Hold):S.safe_path(self.src)
  finally:self.src.parent.chmod(0o700)
 def test_held_main(self):
  with self.assertRaises(S.Hold):S.main()
if __name__=='__main__':unittest.main(verbosity=2)
