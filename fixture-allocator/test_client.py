import os,stat,struct,types,unittest
from unittest.mock import patch
import client as C
class Tests(unittest.TestCase):
 def test_no_commission_no_socket_creation(self):
  with patch.object(C.socket,'socket',side_effect=AssertionError('unexpected transport')),patch('sys.argv',['client.py','--debug','allocate']):
   self.assertEqual(C.main(),1)
 def test_server_peer_identity(self):
  class Fake:
   def getsockopt(self,*a):return struct.pack('3i',123,1002,1002)
  C.server_peer(Fake(),(1002,1002))
  with self.assertRaises(ValueError):C.server_peer(Fake(),(0,0))
 def test_socket_metadata_held_wrong_owner(self):
  d=types.SimpleNamespace(st_dev=1,st_ino=2,st_uid=0,st_gid=100,st_mode=stat.S_IFDIR|0o750)
  s=types.SimpleNamespace(st_dev=1,st_ino=3,st_uid=0,st_gid=100,st_mode=stat.S_IFSOCK|0o660)
  p='/run/dawn-edge-fixture-allocator/control.sock'
  def fake_lstat(x):return s if str(x)==p else d
  with patch.object(C.Path,'resolve',lambda p,strict:p),patch.object(C.Path,'lstat',fake_lstat):
   self.assertEqual(C.socket_metadata(p,C.identity(d),C.identity(s)),(C.identity(d),C.identity(s)))
   with self.assertRaises(ValueError):C.socket_metadata(p,C.identity(d),(1,4,0,100,0o660))
   s.st_uid=1002
   with self.assertRaises(ValueError):C.socket_metadata(p,C.identity(d),C.identity(s))
if __name__=='__main__':unittest.main(verbosity=2)
