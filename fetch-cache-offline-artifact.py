#!/usr/bin/env python3
"""One fixed owner-authorized private artifact transfer, inert bytes only.
No checkout, Docker, image import, signing, tag, configuration or deployment.
Existing read-only website Git identity only; no key contents or credentials printed.
"""
import hashlib,json,os,re,stat,subprocess,sys,time
from pathlib import Path
REPO='git@github.com:AngeliqueDawnbringer/dawnbringer.net.git'
REF='review/cache-offline-artifact-dec25';COMMIT='13c02931db703678df8e4e964191eeb21bea3163';TREE='3b2ae5a6706115f3668668ff8526a7e015639333';PREFIX='offline-cache-artifact-20261225/'
MANIFEST='8afea2279d54f68982e2d74116fb2cb4c7f4f5a0aa927ba706786b8e30e65456';ZIP='a051e5be092c93dd780ca35fa82a04572ea1e18406f6be419668d847df1231fa';SIZE=29570966;CUTOFF=1798250217
FILENAME='drone1-cache-proof-51609928812-17778355930.zip';BARE=Path('/root/dawn-cache-offline-artifact-13c02931.git');DEST=Path('/opt/dawn-dev/cache-offline-maintenance-inbox')
KEY=Path('/opt/dawn-web/deploy');KNOWN=Path('/opt/dawn-web/known_hosts');GIT=Path('/usr/bin/git');SSH=Path('/usr/bin/ssh')
ENV={'PATH':'/usr/bin:/bin','HOME':'/nonexistent','LC_ALL':'C','GIT_CONFIG_NOSYSTEM':'1','GIT_CONFIG_GLOBAL':'/dev/null','GIT_TERMINAL_PROMPT':'0','GIT_ALLOW_PROTOCOL':'ssh','GIT_SSH_VARIANT':'ssh','GIT_SSH_COMMAND':'/usr/bin/ssh -F /dev/null -i /opt/dawn-web/deploy -o IdentitiesOnly=yes -o IdentityAgent=none -o BatchMode=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile=/opt/dawn-web/known_hosts -o GlobalKnownHostsFile=/dev/null -o ConnectTimeout=10'}
GIT_ARGS=('/usr/bin/git','--no-replace-objects','-c','core.hooksPath=/dev/null','-c','protocol.file.allow=never','-c','protocol.ext.allow=never','-c','protocol.https.allow=never')
class Hold(ValueError):pass
def need(ok,reason):
 if not ok:raise Hold(reason)
def sha(raw):return hashlib.sha256(raw).hexdigest()
def blob_sha(raw):return hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
def canon(x):return json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def attrs(a):return a.st_dev,a.st_ino,a.st_uid,a.st_gid,a.st_mode,a.st_nlink,a.st_size,a.st_ctime_ns,a.st_mtime_ns
def no_acl(fd):need(not {'system.posix_acl_access','system.posix_acl_default'}&set(os.listxattr(fd)),'protected metadata')
def directory(path,private=False):
 need(path.resolve(strict=True)==path,'protected directory');fd=os.open('/',os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
 try:
  for n in path.parts[1:]:
   nxt=os.open(n,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd);os.close(fd);fd=nxt;a=os.fstat(fd);need(a.st_uid==0 and not a.st_mode&0o022 and stat.S_ISDIR(a.st_mode),'protected directory owner');no_acl(fd)
  a=os.fstat(fd);need(not private or a.st_gid==0 and stat.S_IMODE(a.st_mode)==0o700,'private directory');return fd
 except BaseException:os.close(fd);raise

def metadata(path,private):
 # Key metadata only: do not read key or host-key contents into this process.
 parent=directory(path.parent)
 try:
  fd=os.open(path.name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=parent)
  try:
   a=os.fstat(fd);need(stat.S_ISREG(a.st_mode) and a.st_uid==0 and not a.st_mode&0o022 and a.st_nlink==1 and a.st_size>0 and attrs(a)==attrs(os.stat(path.name,dir_fd=parent,follow_symlinks=False)),'fixed key or executable metadata');no_acl(fd)
   need((a.st_gid==0 and stat.S_IMODE(a.st_mode)==0o600) if private else bool(a.st_mode&0o111),'fixed key permissions or executable missing');return attrs(a)
  finally:os.close(fd)
 finally:os.close(parent)
def git_read(repo,*args,limit):
 p=subprocess.run((*GIT_ARGS,'-C',str(repo),*args),stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,env=ENV,timeout=10,check=False);need(p.returncode==0 and len(p.stdout)<=limit,'fixed Git object read');return p.stdout

def assemble(repo,read=git_read):
 need(read(repo,'rev-parse','HEAD','HEAD^{tree}',limit=128).decode('ascii').split()==[COMMIT,TREE],'immutable private ref or tree differs')
 raw=read(repo,'cat-file','blob',COMMIT+':'+PREFIX+'MANIFEST.json',limit=7679);need(len(raw)==7679 and sha(raw)==MANIFEST,'manifest hash');m=json.loads(raw);need(canon(m)==raw and m['schema']=='dawn-cache-offline-artifact-transport-v1' and m['zip_name']==FILENAME and m['zip_sha256']==ZIP and m['zip_bytes']==SIZE and m['chunk_bytes']==716800 and m['artifact_id']==17778355930 and m['run_id']==51609928812 and m['job_id']==159519431023 and m['deployment_authority'] is False and m['execution_authority'] is False and len(m['parts'])==42,'manifest scope')
 out=bytearray()
 for i,x in enumerate(m['parts']):
  n=f'part-{i:03d}.bin';need(set(x)=={'name','bytes','sha256','git_blob_sha1'} and x['name']==n and x['bytes']==(716800 if i<41 else 182166),'part inventory');b=read(repo,'cat-file','blob',COMMIT+':'+PREFIX+n,limit=x['bytes']);need(len(b)==x['bytes'] and sha(b)==x['sha256'] and blob_sha(b)==x['git_blob_sha1'],'part digest');out.extend(b)
 need(len(out)==SIZE and sha(out)==ZIP,'reassembled ZIP digest');return out

def main():
 need(os.geteuid()==0 and sys.flags.isolated==1 and sys.dont_write_bytecode and sys.argv[1:]==[] and int(time.time())<CUTOFF,'root fixed invocation or deadline')
 os.umask(0o077);fd=directory(BARE.parent,True);os.close(fd);fd=directory(DEST.parent);os.close(fd)
 need(not os.path.lexists(BARE) and not os.path.lexists(DEST),'prior inert destination exists; no retry')
 before={p:metadata(p,p in (KEY,KNOWN)) for p in (GIT,SSH,KEY,KNOWN)}
 # No checkout or hook, no user/system Git config, restricted SSH protocol,
 # only exact private repo ref and previously accepted host key file.
 p=subprocess.run((*GIT_ARGS,'clone','--bare','--no-tags','--depth=1','--single-branch','--template=','--branch',REF,REPO,str(BARE)),stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,env=ENV,timeout=120,check=False);need(p.returncode==0,'fixed private Git fetch unavailable')
 fd=directory(BARE,True);os.close(fd);need({p:metadata(p,p in (KEY,KNOWN)) for p in before}==before,'fixed executable or key metadata drift');out=assemble(BARE)
 need(int(time.time())<CUTOFF and not os.path.lexists(DEST) and {p:metadata(p,p in (KEY,KNOWN)) for p in before}==before,'deadline or fixed metadata changed');parent=directory(DEST.parent)
 try:
  os.mkdir(DEST.name,0o700,dir_fd=parent);os.fsync(parent)
 finally:os.close(parent)
 fd=directory(DEST,True)
 try:
  q=os.open(FILENAME,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=fd)
  with os.fdopen(q,'wb') as f:f.write(out);f.flush();os.fsync(f.fileno())
  os.fsync(fd);q=os.open(FILENAME,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=fd)
  with os.fdopen(q,'rb') as f:
   a=os.fstat(f.fileno());no_acl(f.fileno());actual=f.read(SIZE+1);need(a.st_uid==a.st_gid==0 and stat.S_ISREG(a.st_mode) and stat.S_IMODE(a.st_mode)==0o600 and a.st_nlink==1 and attrs(a)==attrs(os.fstat(f.fileno()))==attrs(os.stat(FILENAME,dir_fd=fd,follow_symlinks=False)) and len(actual)==SIZE and sha(actual)==ZIP,'inert local readback')
 finally:os.close(fd)
 print('INERT ARTIFACT ONLY:',SIZE,ZIP)
if __name__=='__main__':
 try:main()
 except Hold as e:raise SystemExit('HOLD inert fetch: '+str(e)+'; preserve partial state, no retry')
 except Exception:raise SystemExit('HOLD inert fetch unavailable; preserve partial state, no retry')
