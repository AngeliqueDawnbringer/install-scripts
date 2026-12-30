"""Held transactional root-private verified package staging.
No service start, runner recreate, Docker, credentials or network.
"""
import os,stat,pathlib,hashlib,json,re
P=pathlib.Path
READY=False
EXPECTED_MANIFEST_SHA256=None # external independently authenticated pin
DIR=os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW|os.O_NONBLOCK
FILE=os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK
MAX=4*1024*1024
INSTALL={'allocator.py':('binary','allocator.py',0o644),'activation.py':('binary','activation.py',0o644),'client.py':('binary','client.py',0o644),'service.proposal':('units','dawn-edge-fixture-allocator.service',0o644),'socket.proposal':('units','dawn-edge-fixture-allocator.socket',0o644)}
class Hold(Exception):pass
def need(ok,reason):
 if not ok:raise Hold(reason)
def sha(b):return hashlib.sha256(b).hexdigest()
def identity(a):return (a.st_dev,a.st_ino,a.st_uid,a.st_gid,stat.S_IMODE(a.st_mode))
def file_identity(a):return (*identity(a),a.st_nlink,a.st_size,a.st_mtime_ns,a.st_ctime_ns)
def safe_path(path):
 # Production package and target ancestors must be root-owned and nonwritable
 # by others. Walk every path component without following symlinks.
 p=P(path);need(p.is_absolute() and p==P(os.path.normpath(p)),'PATH_IDENTITY')
 fd=os.open('/',DIR)
 try:
  for name in p.parts[1:]:
   n=os.open(name,DIR,dir_fd=fd);a=os.fstat(n)
   try:need(stat.S_ISDIR(a.st_mode) and a.st_uid==0 and not stat.S_IMODE(a.st_mode)&0o022 and not os.listxattr(n) and identity(a)==identity(os.stat(name,dir_fd=fd,follow_symlinks=False)),'ANCESTOR_CUSTODY')
   except BaseException:os.close(n);raise
   os.close(fd);fd=n
  return fd
 except BaseException:os.close(fd);raise
def fence_dir(fd,expected):
 a=os.fstat(fd);need(stat.S_ISDIR(a.st_mode) and identity(a)==expected and a.st_uid==0 and not stat.S_IMODE(a.st_mode)&0o022 and not os.listxattr(fd),'DIRECTORY_CUSTODY')
def read_leaf(fd,name,limit,mode=None):
 need(type(name) is str and re.fullmatch(r'[A-Za-z0-9_.-]+',name) and name not in ('.','..'),'LEAF_NAME')
 f=os.open(name,FILE,dir_fd=fd)
 try:
  a=os.fstat(f);need(stat.S_ISREG(a.st_mode) and a.st_nlink==1 and a.st_uid==a.st_gid==0 and not stat.S_IMODE(a.st_mode)&0o022 and (mode is None or stat.S_IMODE(a.st_mode)==mode) and 0<a.st_size<=limit and not os.listxattr(f),'PACKAGE_METADATA')
  raw=bytearray()
  while len(raw)<=limit:
   b=os.read(f,min(65536,limit+1-len(raw)))
   if not b:break
   raw.extend(b)
  c=os.fstat(f);d=os.stat(name,dir_fd=fd,follow_symlinks=False)
  need(file_identity(a)==file_identity(c)==file_identity(d) and len(raw)==a.st_size,'PACKAGE_RACE')
  return bytes(raw)
 finally:os.close(f)
def verified_package(fd,expected,manifest_pin):
 need(expected[2:]==(0,0,0o700) and type(manifest_pin) is str and re.fullmatch('[a-f0-9]{64}',manifest_pin),'PACKAGE_PIN')
 fence_dir(fd,expected);raw=read_leaf(fd,'SHA256SUMS',65536);need(sha(raw)==manifest_pin,'MANIFEST_DIGEST')
 rows={}
 for line in raw.decode('ascii').splitlines():
  digest,name=line.split('  ',1);need(re.fullmatch('[a-f0-9]{64}',digest) and re.fullmatch('[A-Za-z0-9_.-]+',name) and name not in ('.','..','SHA256SUMS') and name not in rows,'MANIFEST_INVENTORY');rows[name]=digest
 need(set(INSTALL)<=set(rows) and 0<len(rows)<=64,'MANIFEST_INVENTORY')
 vals={};total=0
 # Verify every manifest member and hold exact installed bytes in memory.
 # Never re-open source files during staging.
 for name,digest in rows.items():
  b=read_leaf(fd,name,MAX);total+=len(b);need(total<=16*1024*1024 and sha(b)==digest,'PACKAGE_DIGEST')
  if name in INSTALL:vals[name]=(b,digest)
 fence_dir(fd,expected);return vals
class Transaction:
 def __init__(self):self.dirs=[];self.files=[]
 def new_dir(self,parent,parent_pin,name,mode,gid):
  fence_dir(parent,parent_pin);need(re.fullmatch('[A-Za-z0-9_.-]+',name) and name not in ('.','..'),'TARGET_NAME')
  os.mkdir(name,mode,dir_fd=parent);fd=os.open(name,DIR,dir_fd=parent);a=os.fstat(fd)
  try:
   need(identity(a)==identity(os.stat(name,dir_fd=parent,follow_symlinks=False)) and a.st_uid==a.st_gid==0,'TARGET_DIRECTORY')
   self.dirs.append((os.dup(parent),parent_pin,name,fd,identity(a)))
   os.fchown(fd,0,gid);os.fchmod(fd,mode);os.fsync(fd);os.fsync(parent)
   pin=identity(os.fstat(fd));need(pin[2:]==(0,gid,mode) and pin==identity(os.stat(name,dir_fd=parent,follow_symlinks=False)),'TARGET_DIRECTORY')
   self.dirs[-1]=(self.dirs[-1][0],parent_pin,name,fd,pin);return fd,pin
  except BaseException:
   if not self.dirs or self.dirs[-1][3]!=fd:os.close(fd)
   raise
 def put(self,fd,pin,name,b,digest,mode):
  fence_dir(fd,pin);need(sha(b)==digest and mode in (0o600,0o644) and re.fullmatch('[A-Za-z0-9_.-]+',name),'INSTALL_PIN')
  f=os.open(name,os.O_RDWR|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=fd)
  try:
   a=os.fstat(f);need(stat.S_ISREG(a.st_mode) and a.st_uid==a.st_gid==0 and a.st_nlink==1,'INSTALL_METADATA')
   self.files.append((os.dup(fd),pin,name,None,digest))
   view=memoryview(b)
   while view:
    n=os.write(f,view);need(n>0,'SHORT_WRITE');view=view[n:]
   os.fchmod(f,mode);os.fsync(f);os.fsync(fd);os.lseek(f,0,os.SEEK_SET)
   got=bytearray()
   while len(got)<=len(b):
    chunk=os.read(f,min(65536,len(b)+1-len(got)))
    if not chunk:break
    got.extend(chunk)
   c=os.fstat(f);d=os.stat(name,dir_fd=fd,follow_symlinks=False)
   need(bytes(got)==b and sha(got)==digest and file_identity(c)==file_identity(d) and identity(c)[:2]==identity(a)[:2] and c.st_uid==c.st_gid==0 and c.st_nlink==1 and stat.S_IMODE(c.st_mode)==mode and not os.listxattr(f),'INSTALLED_READBACK')
   fence_dir(fd,pin)
   self.files[-1]=(self.files[-1][0],pin,name,file_identity(c),digest)
  finally:os.close(f)
 def rollback(self):
  # Only exact known own complete bytes; otherwise leave uncertain object.
  for fd,pin,name,installed,digest in reversed(self.files):
   try:
    fence_dir(fd,pin);a=os.stat(name,dir_fd=fd,follow_symlinks=False)
    if installed is None or file_identity(a)!=installed or sha(read_leaf(fd,name,MAX))!=digest:continue
    if file_identity(os.stat(name,dir_fd=fd,follow_symlinks=False))!=installed:continue
    os.unlink(name,dir_fd=fd);os.fsync(fd)
   except (OSError,Hold):pass
  for parent,pin,name,fd,child_pin in reversed(self.dirs):
   try:
    fence_dir(parent,pin)
    if identity(os.fstat(fd))==child_pin==identity(os.stat(name,dir_fd=parent,follow_symlinks=False)) and not os.listdir(fd):
     os.rmdir(name,dir_fd=parent);os.fsync(parent)
   except (OSError,Hold):pass
 def close(self):
  for fd,*_ in self.files:os.close(fd)
  for parent,_,_,fd,_ in self.dirs:os.close(fd);os.close(parent)
def stage(roots,vals,tx):
 # roots mapping is independently opened trusted ancestor fd/pin pairs.
 for key,(fd,pin) in roots.items():fence_dir(fd,pin)
 for name,(key,leaf,mode) in INSTALL.items():
  b,digest=vals[name];fd,pin=roots[key];tx.put(fd,pin,leaf,b,digest,mode)
def main():
 # Actual host commissioning and external manifest pin are unverified.
 # No caller/environment override; no service start or runner change.
 need(READY is True and EXPECTED_MANIFEST_SHA256 is not None,'COMMISSIONING_REQUIRED')
 raise Hold('NATIVE_DAEMON_DENIAL_AND_ISSUER_UNVERIFIED')
if __name__=='__main__':
 try:main()
 except Hold as exc:raise SystemExit('Fixture allocator staging HOLD: '+str(exc))
