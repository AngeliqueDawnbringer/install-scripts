"""Routine-only offline allocator service. No execution grant issuer."""
import os,stat,pathlib,socket,fcntl,json,sys
# Executed only by reviewed root installer at blessed root-owned package path.
ROOT=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
import allocator as A
POLICY=pathlib.Path('/etc/dawn-edge-fixture-allocator/policy.json')
SOCK=pathlib.Path(A.SOCKET)
def need(x,r):
 if not x:raise A.Hold(r)
def directory(path,uid,gid,mode):
 p=pathlib.Path(path);need(p.resolve(strict=True)==p,'DIRECTORY_PATH');a=p.lstat()
 need(stat.S_ISDIR(a.st_mode) and A.identity(a)[2:]==(uid,gid,mode),'DIRECTORY_IDENTITY');return A.identity(a)
def policy():
 d=directory(POLICY.parent,0,0,0o700);fd=A.safe_dir(POLICY.parent,d)
 try:raw=A.read(fd,POLICY.name,65536,0,0,0o600)
 finally:os.close(fd)
 v=A.parse(raw);need(A.canonical(v)==raw and set(v)=={'schema','lease_root','ledger','tickets','runner_peer','child_owner','routine_only'} and v['schema']=='edge-fixture-routine-policy-v1' and v['routine_only'] is True and v['runner_peer']==[1001,1001] and v['child_owner']==[1002,1002],'POLICY')
 for k,path,owner in [('lease_root',A.SCRATCH,(0,1002,0o710)),('ledger',A.STATE,(0,0,0o700)),('tickets',A.TICKETS,(0,0,0o700))]:
  need(v[k]==list(directory(path,*owner)),'POLICY_DIRECTORY')
 return v
def sockmeta():
 d=directory(SOCK.parent,0,1001,0o750);s=SOCK.lstat();need(SOCK.resolve(strict=True)==SOCK and stat.S_ISSOCK(s.st_mode) and A.identity(s)[2:]==(0,1001,0o660),'SOCKET_IDENTITY');return d,A.identity(s)
def listener(e):
 need(os.geteuid()==os.getegid()==0 and e.get('LISTEN_PID')==str(os.getpid()) and e.get('LISTEN_FDS')=='1' and e.get('LISTEN_FDNAMES')=='fixture-control','ACTIVATION_FDS')
 fds=set()
 for x in os.listdir('/proc/self/fd'):
  if x.isdigit():
   try:os.fstat(int(x))
   except OSError:continue
   fds.add(int(x))
 need(fds=={0,1,2,3} and stat.S_ISSOCK(os.fstat(3).st_mode),'ACTIVATION_DESCRIPTOR')
 pin=sockmeta();s=socket.socket(fileno=3)
 try:
  need(s.family==socket.AF_UNIX and s.type==socket.SOCK_STREAM and s.getsockopt(socket.SOL_SOCKET,socket.SO_ACCEPTCONN)==1 and s.getsockname()==str(SOCK) and sockmeta()==pin,'LISTENER_IDENTITY')
  fcntl.fcntl(3,fcntl.F_SETFD,fcntl.fcntl(3,fcntl.F_GETFD)|fcntl.FD_CLOEXEC)
  return s,pin
 except BaseException:s.close();raise
def deny_ticket(_):raise A.Hold('PROTECTED_EXECUTION_ISSUER_NOT_COMMISSIONED')
def sandbox_denial():
 # No Docker/runner credential access: known paths must be inaccessible
 # inside actual service mount namespace. No contents read.
 for path in ('/srv/dawn-image-build/socket/docker.sock','/srv/dawn-ci-build-web/store/home/.credentials','/srv/github-runner-edge/compose.yaml','/run/docker.sock'):
  try:os.stat(path)
  except (FileNotFoundError,PermissionError):continue
  # No credential or Docker socket bytes opened. If any known restricted
  # leaf is visible, the sandbox does not satisfy this source's gate.
  raise A.Hold('SANDBOX_PATH_ACCESSIBLE')
def main():
 sandbox_denial()
 v=policy();A.production_policy(A.SCRATCH,A.STATE,tuple(v['lease_root']),tuple(v['ledger']),(1002,1002),(1001,1001))
 core=A.Allocator(A.SCRATCH,A.STATE,tuple(v['lease_root']),tuple(v['ledger']),(1001,1001),deny_ticket)
 s,pin=listener(dict(os.environ))
 with s:
  while True:
   need(sockmeta()==pin,'LISTENER_PATH_CHANGED')
   conn,_=s.accept()
   with conn:
    need(sockmeta()==pin,'LISTENER_PATH_CHANGED')
    try:A.handle(conn,core)
    except OSError:pass
if __name__=='__main__':
 try:main()
 except A.Hold as e:raise SystemExit('Fixture routine service HOLD: '+str(e))
