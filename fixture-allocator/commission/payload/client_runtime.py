"""Routine offline lease only; no trusted execution or signing grant."""
import os,stat,pathlib,socket,struct,json,sys
SOCK=pathlib.Path('/run/dawn-edge-fixture-allocator/control.sock')
def need(x):
 if not x:raise RuntimeError('LOCAL_SOCKET_IDENTITY')
def identity(a):return (a.st_dev,a.st_ino,a.st_uid,a.st_gid,stat.S_IMODE(a.st_mode))
def meta():
 d=SOCK.parent;a=d.lstat();b=SOCK.lstat()
 need(d.resolve(strict=True)==d and SOCK.resolve(strict=True)==SOCK and stat.S_ISDIR(a.st_mode) and identity(a)[2:]==(0,1001,0o750) and stat.S_ISSOCK(b.st_mode) and identity(b)[2:]==(0,1001,0o660))
 return identity(a),identity(b)
def peer(s):
 _,u,g=struct.unpack('3i',s.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12));need((u,g)==(0,0))
def allocate():
 need(os.getuid()==os.getgid()==1001);before=meta()
 with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as s:
  s.settimeout(10);s.connect(str(SOCK));peer(s);need(meta()==before)
  s.sendall(b'{"action":"allocate"}\n');raw=bytearray()
  while len(raw)<=16384 and not raw.endswith(b'\n'):
   x=s.recv(16385-len(raw));need(bool(x));raw.extend(x)
  need(0<len(raw)<=16384 and raw.endswith(b'\n') and raw.count(10)==1);peer(s);need(meta()==before)
  v=json.loads(raw);need(v.get('status')=='ok' and v['lease']['status']=='allocated' and v['lease']['execution_authorized'] is False);return v
if __name__=='__main__':
 try:print(json.dumps(allocate(),sort_keys=True,separators=(',',':')))
 except Exception as e:raise SystemExit('Fixture routine lease HOLD: '+type(e).__name__)
