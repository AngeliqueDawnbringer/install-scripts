"""Held first Jeanie role bridge; no operational import or deployment."""
from __future__ import annotations
import contextlib,hashlib,os,re,stat,sys,types
from pathlib import Path
READY=False
ROLE="jeanie"
FRAMEWORK_SHA="3739403bc46f45b7dde0b4d8d49ad5f0edb86bead36af27cbe65b46da6093f64"
REVIEWED_OLD_ROLL_SHA="2a59f76f876503b0499a2d296b4ceb0b9f74986e7398fb3e566f091a91a918ac"
ROOT=Path("/var/lib/dawn-rollout/jeanie")
SOURCE=ROOT/"roll.py"
FRAMEWORK=ROOT/"common-updater-v1/controller_v1.py"
LOCKS=(Path("/run/dawn-patch.lock"),Path("/run/dawn-new.lock"))
ACL={"system.posix_acl_access","system.posix_acl_default","security.capability"}
class Hold(RuntimeError):pass
def need(ok):
 if not ok:raise Hold("JEANIE_UPDATER_FRAMEWORK_CUSTODY_HOLD")
def sha(b):return hashlib.sha256(b).hexdigest()
def identity(st):return (st.st_dev,st.st_ino,st.st_mode,st.st_uid,st.st_gid,st.st_nlink,st.st_size,st.st_mtime_ns,st.st_ctime_ns)
def capture(path,pin,mode,uid,gid,lineage):
 try:
  need(type(path) is type(Path()) and path.is_absolute() and path.resolve(strict=True)==path);lineage(path.parent)
  fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
  try:
   a=os.fstat(fd);i=identity(a)
   need(stat.S_ISREG(a.st_mode) and a.st_uid==uid and a.st_gid==gid and stat.S_IMODE(a.st_mode)==mode and a.st_nlink==1 and 0<a.st_size<=131072 and identity(path.lstat())==i and not ACL&set(os.listxattr(fd)))
   data=bytearray()
   while len(data)<=131072:
    part=os.read(fd,min(65536,131073-len(data)))
    if not part:break
    data.extend(part)
   lineage(path.parent);need(len(data)==a.st_size and identity(os.fstat(fd))==identity(path.lstat())==i and sha(bytes(data))==pin)
   return bytes(data),i
  finally:os.close(fd)
 except (OSError,ValueError,TypeError):raise Hold("JEANIE_UPDATER_FRAMEWORK_CUSTODY_HOLD") from None
@contextlib.contextmanager
def exact_module(data):
 # Signed package must bind this exact source value. This testable loader
 # does not use mutable sys.path or resolve a sibling installed module.
 need(type(data) is bytes and sha(data)==FRAMEWORK_SHA)
 name="_dawn_jeanie_common_updater_abi1";need(name not in sys.modules)
 module=types.ModuleType(name);module.__file__="controller_v1.py"
 sys.modules[name]=module
 try:
  exec(compile(data,module.__file__,"exec"),module.__dict__)
  need(module.ABI==1 and module.READY is False);yield module
 finally:
  need(sys.modules.get(name) is module);del sys.modules[name]
@contextlib.contextmanager
def verified_lock_scope(paths,source,framework,source_pin,*,lineage,uid=0,gid=0,clock=None,sleep=None,report=lambda *_:None):
 # Internal held source fixture/interface. Future source adoption must
 # pin the new exact own controller and framework closure, then enable
 # only the fixed public adapter after independent native review.
 need(type(paths) is tuple and len(paths)==2 and len(set(paths))==2 and re.fullmatch(r"[a-f0-9]{64}",source_pin) is not None)
 own=capture(source,source_pin,0o700,uid,gid,lineage);abi=capture(framework,FRAMEWORK_SHA,0o600,uid,gid,lineage)
 def source_guard():
  need(capture(source,source_pin,0o700,uid,gid,lineage)==own and capture(framework,FRAMEWORK_SHA,0o600,uid,gid,lineage)==abi)
 def lock_lineage(parent):lineage(parent);source_guard()
 def wait(n):
  source_guard()
  if sleep is None:
   import time;time.sleep(n)
  else:sleep(n)
  source_guard()
 def notice(delay,remaining):source_guard();report(delay,remaining)
 with exact_module(abi[0]) as C:
  kw=dict(lineage=lock_lineage,uid=uid,gid=gid,sleep=wait,report=notice)
  if clock is not None:kw["clock"]=clock
  source_guard()
  with C.app_locks(paths,**kw) as (fds,lock_guard):
   def fence():source_guard();lock_guard();source_guard()
   fence()
   rows=tuple((path,fd,C.identity(os.fstat(fd))) for path,fd in zip(paths,fds))
   need(len(rows)==2 and len({row[2][:2] for row in rows})==2)
   yield rows,fence
   fence()
  source_guard()
@contextlib.contextmanager
def family_runtime_locks(*,lineage,source_pin,report=lambda *_:None):
 # Held until an independently reviewed signed own source successor pins
 # source_pin, framework file, marker/witness and native role lifecycle.
 need(READY is True and os.geteuid()==0)
 with verified_lock_scope(LOCKS,SOURCE,FRAMEWORK,source_pin,lineage=lineage,report=report) as held:yield held
