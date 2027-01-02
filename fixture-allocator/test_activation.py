import os,socket,unittest
from unittest.mock import patch
import activation as A
class Tests(unittest.TestCase):
 def test_exact_systemd_fd_context(self):
  e={'LISTEN_PID':'9','LISTEN_FDS':'1','LISTEN_FDNAMES':'fixture-control'}
  self.assertEqual(A.activation_context(e,9,0,0),3)
  for k,v in [('LISTEN_PID','10'),('LISTEN_FDS','2'),('LISTEN_FDNAMES','wrong')]:
   with self.assertRaises(A.Hold):A.activation_context(dict(e,**{k:v}),9,0,0)
  with self.assertRaises(A.Hold):A.activation_context(e,9,1001,1001)
 def test_held_no_socket_creation(self):
  with patch.object(A.socket,'socket',side_effect=AssertionError('unexpected transport')):
   with self.assertRaises(A.Hold):A.adopt({},None,None)
 def test_listener_predicates(self):
  class L:
   family=socket.AF_UNIX;type=socket.SOCK_STREAM
   def getsockopt(self,*a):return 1
   def getsockname(self):return A.SOCKET
  A.check_listener(L(),A.SOCKET)
  l=L();l.family=socket.AF_INET
  with self.assertRaises(A.Hold):A.check_listener(l,A.SOCKET)
  l=L();l.getsockname=lambda:'/wrong'
  with self.assertRaises(A.Hold):A.check_listener(l,A.SOCKET)
if __name__=='__main__':unittest.main(verbosity=2)
