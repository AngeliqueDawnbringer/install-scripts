"""Held source-only systemd socket activation adapter. No installation or bind.
Root-owned protected ledger design; actual daemon denial/activated path handshake remains unproved.
"""
import os,socket,stat,fcntl,pathlib,sys
SOCKET='/run/dawn-edge-fixture-allocator/control.sock'
SERVICE_UID=0;SERVICE_GID=0;RUNNER_UID=1001;RUNNER_GID=1001
FDNAME='fixture-control'
READY=False
PARENT_PIN=None;SOCKET_PIN=None
# Future actual activated listener/path connectivity must be independently
# verified; getsockname alone is not inode or peer proof.
ACTIVATED_HANDSHAKE_ACCEPTED=False
class Hold(Exception):pass
def need(ok,message):
 if not ok:raise Hold(message)
def identity(a):return (a.st_dev,a.st_ino,a.st_uid,a.st_gid,stat.S_IMODE(a.st_mode))
def activation_context(e,pid,uid,gid):
 need(uid==SERVICE_UID and gid==SERVICE_GID,'SERVICE_IDENTITY')
 need(e.get('LISTEN_PID')==str(pid) and e.get('LISTEN_FDS')=='1' and e.get('LISTEN_FDNAMES')==FDNAME,'ACTIVATION_FDS')
 return 3
def path_identity(path,parent_pin,socket_pin):
 p=pathlib.Path(path);d=p.parent
 need(p.is_absolute() and p.resolve(strict=True)==p and d.resolve(strict=True)==d,'SOCKET_PATH')
 a=d.lstat();b=p.lstat()
 need(stat.S_ISDIR(a.st_mode) and identity(a)==parent_pin and a.st_uid==0 and a.st_gid==RUNNER_GID and stat.S_IMODE(a.st_mode)==0o750,'SOCKET_PARENT')
 need(stat.S_ISSOCK(b.st_mode) and identity(b)==socket_pin and b.st_uid==0 and b.st_gid==RUNNER_GID and stat.S_IMODE(b.st_mode)==0o660,'SOCKET_LEAF')
 return identity(a),identity(b)
def check_listener(listener,path):
 need(listener.family==socket.AF_UNIX and listener.type==socket.SOCK_STREAM and listener.getsockopt(socket.SOL_SOCKET,socket.SO_ACCEPTCONN)==1 and listener.getsockname()==path,'LISTENER_IDENTITY')
def open_fds():
 out=set()
 for raw in os.listdir('/proc/self/fd'):
  if not raw.isdigit():continue
  fd=int(raw)
  try:os.fstat(fd)
  except OSError:continue
  out.add(fd)
 return out
def adopt(e,parent_pin,socket_pin):
 """No activation until exact external policy + custody and independent
 sandbox/daemon denial proof accepted. FD3 is inherited, never bound here."""
 need(READY is True and ACTIVATED_HANDSHAKE_ACCEPTED is True and parent_pin is not None and socket_pin is not None,'COMMISSIONING_REQUIRED')
 fd=activation_context(e,os.getpid(),os.geteuid(),os.getegid())
 need(open_fds()=={0,1,2,fd},'AMBIENT_DESCRIPTOR')
 before=path_identity(SOCKET,parent_pin,socket_pin)
 need(stat.S_ISSOCK(os.fstat(fd).st_mode),'ACTIVATION_DESCRIPTOR_TYPE')
 # Python socket.fromfd duplicates; use actual inherited descriptor, no dup.
 listener=socket.socket(fileno=fd)
 try:
  check_listener(listener,SOCKET)
  need(path_identity(SOCKET,parent_pin,socket_pin)==before,'SOCKET_RACE')
  flags=fcntl.fcntl(fd,fcntl.F_GETFD);fcntl.fcntl(fd,fcntl.F_SETFD,flags|fcntl.FD_CLOEXEC)
  for k in ('LISTEN_PID','LISTEN_FDS','LISTEN_FDNAMES'):os.environ.pop(k,None)
  return listener
 except BaseException:listener.close();raise
def main():
 # No service/policy or trusted issuer instantiated. No host start or bind.
 need(READY is True,'COMMISSIONING_REQUIRED')
 raise Hold('PROTECTED_LEDGER_AND_OFFLINE_ISSUER_UNVERIFIED')
if __name__=='__main__':
 try:main()
 except Hold as e:raise SystemExit('Fixture allocator activation HOLD: '+str(e))
