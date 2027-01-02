"""Non-host, offline AF_UNIX transport fixture; actual CI only after review.
Does not commission the allocator or grant any execution/signing authority.
"""
import hashlib,os,pathlib,socket,stat,struct,sys,tempfile,types,unittest,threading,json
P=pathlib.Path
ROOT=P(__file__).resolve().parent
PINS={'allocator':'e97d65080340379ba9a0957ba746ae78258489e166188f108f410faceb6be756','client':'417ffe2535c19e2286abf43320ce0b54ee4f264a886dae506601ab1bef0de0db'}
def load(root,name):
 p=root/(name+'.py');a=p.lstat()
 if not stat.S_ISREG(a.st_mode) or a.st_nlink!=1 or p.resolve(strict=True)!=p.absolute() or not 0<a.st_size<=131072:raise RuntimeError('exact transport source held')
 with os.fdopen(os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:
  b=os.fstat(f.fileno());raw=f.read(131073);c=os.fstat(f.fileno())
 ident=lambda x:(x.st_dev,x.st_ino,x.st_mode,x.st_size,x.st_mtime_ns,x.st_ctime_ns,x.st_nlink)
 if len(raw)!=a.st_size or ident(a)!=ident(b) or ident(b)!=ident(c) or ident(c)!=ident(p.lstat()) or hashlib.sha256(raw).hexdigest()!=PINS[name] or name in sys.modules:raise RuntimeError('exact transport source held')
 m=types.ModuleType(name);m.__file__=str(p);sys.modules[name]=m;exec(compile(raw,str(p),'exec'),m.__dict__);return m
# In repository candidate, copy exact reviewed V3 allocator/client next to test.
A=load(ROOT,'allocator');C=load(ROOT,'client')
class Probe:
 """Transport spy, not allocator or trusted admission implementation.
 Actual service-owner/runner separation is not proved by same-UID socket."""
 def __init__(self,peer):self.peer=peer;self.calls=0
 def request(self,peer,request):
  if peer!=self.peer or request!={'action':'allocate'}:raise A.Hold('UNEXPECTED_TEST_REQUEST')
  self.calls+=1;return {'fixture_transport_only':True,'execution_authorized':False,'publication_authorized':False,'signing_authorized':False,'activation_authorized':False}
 def delivery_fence(self,out):return out
def local_metadata(path,parent_pin,leaf_pin):
 # Transport-only metadata comparison at the actual disposable CI UID.
 # The production client requires *root-owned* metadata additionally.
 d=path.parent;a=d.lstat();b=path.lstat()
 if not (path.resolve(strict=True)==path and d.resolve(strict=True)==d and stat.S_ISDIR(a.st_mode) and stat.S_ISSOCK(b.st_mode) and A.identity(a)==parent_pin and A.identity(b)==leaf_pin and stat.S_IMODE(a.st_mode)==0o750 and stat.S_IMODE(b.st_mode)==0o660):raise ValueError('transport path custody')
 return A.identity(a),A.identity(b)
class Test(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(prefix='edge-allocator-transport-');self.addCleanup(self.tmp.cleanup);self.d=P(self.tmp.name).resolve();self.d.chmod(0o750);self.p=self.d/'fixture.sock'
  # Genuine AF_UNIX; not attempted locally while sandbox restriction exists.
  self.listener=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM);self.addCleanup(self.listener.close);self.listener.bind(str(self.p));self.p.chmod(0o660);self.listener.listen(1);self.listener.settimeout(5)
  self.peer=(os.getuid(),os.getgid());self.dp=A.identity(self.d.lstat());self.sp=A.identity(self.p.lstat())
 def recv(self,c):
  data=bytearray()
  while len(data)<=4096 and not data.endswith(b'\n'):
   chunk=c.recv(4097-len(data))
   if not chunk:break
   data.extend(chunk)
  self.assertTrue(data.endswith(b'\n') and len(data)<=4096);return json.loads(data)
 def run_probe(self,probe,request=True):
  failures=[]
  def server():
   try:
    with self.listener.accept()[0] as x:A.handle(x,probe)
   except BaseException as e:failures.append(type(e).__name__)
  t=threading.Thread(target=server,daemon=True);t.start()
  with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as c:
   c.settimeout(5);self.assertEqual(local_metadata(self.p,self.dp,self.sp),(self.dp,self.sp));c.connect(str(self.p))
   # Actual client verifies kernel server peer; wrong expected identity fails.
   C.server_peer(c,self.peer)
   with self.assertRaises(ValueError):C.server_peer(c,(self.peer[0]+1,self.peer[1]))
   self.assertEqual(local_metadata(self.p,self.dp,self.sp),(self.dp,self.sp))
   if request:c.sendall(A.canonical({'action':'allocate'})+b'\n')
   out=self.recv(c)
  t.join(5);self.assertFalse(t.is_alive());self.assertEqual(failures,[]);return out
 def test_actual_peer_and_offline_frame(self):
  p=Probe(self.peer);out=self.run_probe(p);self.assertEqual(p.calls,1);self.assertEqual(out['status'],'ok');self.assertTrue(out['lease']['fixture_transport_only']);self.assertFalse(out['lease']['execution_authorized'])
 def test_untrusted_actual_peer_rejected_before_request(self):
  p=Probe((self.peer[0]+1,self.peer[1]));out=self.run_probe(p,False);self.assertEqual(out,{'status':'hold','reason':'PEER_NOT_AUTHORIZED'});self.assertEqual(p.calls,0)
 def test_actual_path_mode_inode_replace(self):
  self.p.chmod(0o666)
  with self.assertRaises(ValueError):local_metadata(self.p,self.dp,self.sp)
  self.p.chmod(0o660);self.assertEqual(local_metadata(self.p,self.dp,self.sp),(self.dp,self.sp))
  self.p.rename(self.d/'old.sock') # retain original inode/socket live
  with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as other:
   other.bind(str(self.p));self.p.chmod(0o660)
   self.assertNotEqual(self.p.lstat().st_ino,self.sp[1])
   with self.assertRaises(ValueError):local_metadata(self.p,self.dp,self.sp)
   with self.assertRaises(ValueError):C.socket_metadata(str(self.p),self.dp,self.sp)
 def test_actual_symlink_alias_rejected(self):
  alias=self.d/'alias.sock';alias.symlink_to(self.p)
  with self.assertRaises(ValueError):local_metadata(alias,self.dp,self.sp)
  with self.assertRaises(ValueError):C.socket_metadata(str(alias),self.dp,self.sp)
  alias_dir=self.d/'nested';alias_dir.symlink_to(self.d,target_is_directory=True)
  with self.assertRaises(ValueError):local_metadata(alias_dir/'fixture.sock',self.dp,self.sp)
 def test_production_root_metadata_guard(self):
  if os.geteuid()==0:
   self.assertEqual(C.socket_metadata(str(self.p),self.dp,self.sp),(self.dp,self.sp))
  else:
   # Deliberately do not claim root-owned positive proof from nonroot CI.
   with self.assertRaises(ValueError):C.socket_metadata(str(self.p),self.dp,self.sp)
 def test_actual_allocator_and_client_remain_held(self):
  self.assertFalse(A.READY);self.assertFalse(C.READY);self.assertIsNone(C.SOCKET_PIN);self.assertIsNone(C.SERVER_PEER)
if __name__=='__main__':
 unittest.main(verbosity=2)
