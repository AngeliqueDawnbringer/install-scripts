"""Held source of disposable systemd socket native acceptance, never real socket.
Actual root owner execution only after independent source review.
"""
import os,socket,stat,struct,pathlib,json,sys,fcntl
P=pathlib.Path
READY=False
class Hold(Exception):pass
def need(ok,r):
 if not ok:raise Hold(r)
def ident(a):return (a.st_dev,a.st_ino,a.st_uid,a.st_gid,stat.S_IMODE(a.st_mode))
def meta(path):
 p=P(path);d=p.parent;need(p.resolve(strict=True)==p and d.resolve(strict=True)==d,'PROBE_PATH')
 a=d.lstat();b=p.lstat();need(stat.S_ISDIR(a.st_mode) and a.st_uid==0 and a.st_gid==1001 and stat.S_IMODE(a.st_mode)==0o750 and stat.S_ISSOCK(b.st_mode) and b.st_uid==0 and b.st_gid==1001 and stat.S_IMODE(b.st_mode)==0o660,'PROBE_SOCKET_METADATA')
 return ident(a),ident(b)
def path_checked(path):
 p=P(path);need(p.parent.parent==P('/run') and __import__('re').fullmatch('dawn-fixture-activation-probe-[a-f0-9]{32}',p.parent.name) and p.name=='control.sock','PROBE_PATH');return p
def peer(sock):
 _,u,g=struct.unpack('3i',sock.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12));return u,g
def frame(conn,expected):
 raw=bytearray()
 while len(raw)<=64 and not raw.endswith(b'\n'):
  chunk=conn.recv(65-len(raw));need(bool(chunk),'PROBE_FRAME');raw.extend(chunk)
 need(bytes(raw)==expected,'PROBE_FRAME')
def service(path):
 need(READY is True,'NATIVE_ACTIVATION_PROBE_NOT_COMMISSIONED')
 p=path_checked(path);need(os.geteuid()==os.getegid()==0,'SERVICE_IDENTITY')
 need(os.environ.get('LISTEN_PID')==str(os.getpid()) and os.environ.get('LISTEN_FDS')=='1' and os.environ.get('LISTEN_FDNAMES')=='fixture-probe','SYSTEMD_FD')
 before=meta(p);need(stat.S_ISSOCK(os.fstat(3).st_mode),'SYSTEMD_FD')
 with socket.socket(fileno=3) as listener:
  need(listener.family==socket.AF_UNIX and listener.type==socket.SOCK_STREAM and listener.getsockopt(socket.SOL_SOCKET,socket.SO_ACCEPTCONN)==1 and listener.getsockname()==str(p),'LISTENER')
  listener.settimeout(15);conn,_=listener.accept()
  with conn:
   conn.settimeout(5);need(peer(conn)==(1001,1001) and meta(p)==before,'CLIENT_PEER_OR_PATH')
   frame(conn,b'fixture-probe\n')
   conn.sendall(b'fixture-probe-ok\n');frame(conn,b'fixture-client-fenced\n');need(meta(p)==before,'CLIENT_FINAL_FENCE')
  # Actual stale listener/path replacement negative on disposable path only.
  # Preserve original inode by rename; replacement socket exists at original
  # name, old listener's getsockname remains original and cannot authorize it.
  old=p.with_name('old.sock');need(not old.exists(),'PROBE_OLD_PATH')
  os.rename(p,old);replacement=None
  try:
   with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as other:
    other.bind(str(p));os.chown(p,0,1001);p.chmod(0o660);replacement=meta(p);need(replacement!=before and listener.getsockname()==str(p),'STALE_LISTENER_NOT_DISTINGUISHED')
  finally:
   # Only exact disposable replacement may be removed; unknown path or old
   # inode leaves test evidence in place and holds without a guessed restore.
   if replacement is not None:
    need(meta(p)==replacement,'PROBE_REPLACEMENT_CHANGED');p.unlink()
   need(not p.exists() and not p.is_symlink() and ident(old.lstat())==before[1],'PROBE_OLD_IDENTITY');old.rename(p)
   need(meta(p)==before,'PROBE_RESTORE_IDENTITY')
 print('ACTIVATION_FD_PEER_STALE_PATH_PASS')
def client(path):
 need(READY is True,'NATIVE_ACTIVATION_PROBE_NOT_COMMISSIONED')
 p=path_checked(path);need(os.geteuid()==os.getegid()==1001,'CLIENT_IDENTITY');before=meta(p)
 with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as s:
  s.settimeout(15);s.connect(str(p));need(peer(s)==(0,0) and meta(p)==before,'SERVER_PEER_OR_PATH');s.sendall(b'fixture-probe\n');frame(s,b'fixture-probe-ok\n');need(peer(s)==(0,0) and meta(p)==before,'SERVER_FINAL_FENCE');s.sendall(b'fixture-client-fenced\n')
 print('ACTUAL_CLIENT_PEER_PASS')
if __name__=='__main__':
 try:
  need(len(sys.argv)==3 and sys.argv[1] in ('service','client'),'USAGE');(service if sys.argv[1]=='service' else client)(sys.argv[2])
 except Hold as exc:raise SystemExit('Fixture activation probe HOLD: '+str(exc))
