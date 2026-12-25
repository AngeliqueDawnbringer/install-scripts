#!/usr/bin/env python3
"""One separately approved inert local export of exact old cache image only.
No scanner, network, pull, image load, run, tag, build, restart, signing, or deploy.
Raw image and baseline stay in root-only evidence directory, no transfer here.
"""
import contextlib,datetime,fcntl,gzip,hashlib,json,os,re,resource,shutil,stat,subprocess,sys,tarfile,tempfile,time
from pathlib import Path
CUTOFF=1798250217;ROLES=('website','publisher','cache','db-web');LOCKS=('/run/dawn-patch.lock','/run/dawn-new.lock');LIMIT=1024**2;ENV={'PATH':'/usr/bin:/bin:/usr/sbin:/sbin','HOME':'/nonexistent','LANG':'C','LC_ALL':'C','DOCKER_HOST':'unix:///var/run/docker.sock','DOCKER_CONFIG':'/nonexistent'};BASE=('/usr/bin/docker','--host','unix:///var/run/docker.sock')
class Hold(ValueError):pass

def need(ok,r):
 if not ok:raise Hold(r)

def sha(raw):return hashlib.sha256(raw).hexdigest()

def canon(x):return json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False).encode()

def hx(s):return type(s)is str and re.fullmatch('[a-f0-9]{64}',s) is not None and s!='0'*64

def im(s):return type(s)is str and s.startswith('sha256:') and hx(s[7:])

def deadline():need(int(time.time())<CUTOFF,'original cutoff');return CUTOFF-int(time.time())

def attrs(a):return a.st_dev,a.st_ino,a.st_uid,a.st_gid,a.st_mode,a.st_nlink,a.st_size,a.st_ctime_ns,a.st_mtime_ns

def readfile(p,limit,uid=0):
 a=p.lstat();need(p.resolve(strict=True)==p and stat.S_ISREG(a.st_mode) and a.st_uid==uid and a.st_nlink==1 and not a.st_mode&0o022 and 0<a.st_size<=limit,'protected evidence file')
 with os.fdopen(os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:b=f.read(limit+1);need(len(b)==a.st_size and attrs(a)==attrs(os.fstat(f.fileno()))==attrs(p.lstat()),'evidence file drift');return b

def digestfile(p,limit=8*1024**3):
 a=p.lstat();need(p.resolve(strict=True)==p and stat.S_ISREG(a.st_mode) and a.st_nlink==1 and not a.st_mode&0o022 and 0<a.st_size<=limit,'evidence digest scope')
 with os.fdopen(os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:
  h=hashlib.sha256();count=0
  while True:
   deadline();block=f.read(1024**2)
   if not block:break
   count+=len(block);need(count<=limit,'bounded digest');h.update(block)
  need(count==a.st_size and attrs(a)==attrs(os.fstat(f.fileno()))==attrs(p.lstat()),'evidence digest drift');return h.hexdigest()

def write(p,b,mode=0o600):
 fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,mode)
 with os.fdopen(fd,'wb') as f:f.write(b);f.flush();os.fsync(f.fileno())

def command(args,timeout=30,out=None,limit=LIMIT):
 deadline();t=min(timeout,deadline());need(t>0,'original deadline');lim=lambda:resource.setrlimit(resource.RLIMIT_FSIZE,(limit,limit))
 if out is None:
  with tempfile.TemporaryFile(mode='w+b',dir=ROOT.parent) as f:
   p=subprocess.run(args,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.DEVNULL,env=ENV,timeout=t,check=False,preexec_fn=lim);size=os.fstat(f.fileno()).st_size;need(p.returncode==0 and size<=limit,'bounded fixed local command');f.seek(0);b=f.read(limit+1);need(len(b)==size,'local command output drift');deadline();return b
 with out.open('xb') as f:
  p=subprocess.run(args,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.DEVNULL,env=ENV,timeout=t,check=False,preexec_fn=lim);f.flush();os.fsync(f.fileno());need(p.returncode==0 and 0<out.stat().st_size<=limit,'fixed local evidence command')

def docker(*args,**kw):return command((*BASE,*args),**kw)

def txt(*args,**kw):return docker(*args,**kw).decode('utf-8').strip()

def lockmeta(a):return a.st_dev,a.st_ino,a.st_uid,a.st_gid,a.st_mode,a.st_nlink

@contextlib.contextmanager
def locks():
 held=[]
 try:
  for n in LOCKS:
   fd=os.open(n,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK);a=os.fstat(fd);held.append((n,fd,lockmeta(a)));need(lockmeta(a)==lockmeta(os.lstat(n)) and stat.S_ISREG(a.st_mode) and a.st_uid==a.st_gid==0 and stat.S_IMODE(a.st_mode)==0o600 and a.st_nlink==1 and not {'system.posix_acl_access','system.posix_acl_default'}&set(os.listxattr(fd)),'existing protected lock');fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
  def check():
   for n,fd,a in held:need(lockmeta(os.fstat(fd))==a==lockmeta(os.lstat(n)),'lock identity drift')
  check();yield check;check()
 finally:
  for _,fd,_ in held[::-1]:os.close(fd)

def snapshot():
 result={}
 for role in ROLES:
  ids=txt('ps','--all','--quiet','--no-trunc','--filter','label=com.docker.compose.project=dawn-web','--filter','label=com.docker.compose.service='+role).splitlines();need(len(ids)==1 and hx(ids[0]),'exact managed role');v=txt('inspect','--type','container','--format','{{.Id}}|{{.Image}}|{{.Config.Image}}|{{.State.StartedAt}}|{{.State.Running}}|{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}',ids[0]).split('|');need(len(v)==6 and v[0]==ids[0] and im(v[1]) and v[4:]==['true','healthy'],'healthy fixed role');result[role]=dict(container_id=v[0],image_id=v[1],tag=v[2],started_at=v[3])
 c=result['cache'];need(c['tag']=='dawn-patch-cache:active' and txt('image','inspect','--format','{{.Id}}',c['tag'])==c['image_id'] and txt('port',c['container_id'],'8080/tcp')=='127.0.0.1:18081','approved old cache identity');apk=docker('exec','--user','101:101',c['container_id'],'/bin/busybox','cat','/lib/apk/db/installed',limit=8*1024**2);osrel=docker('exec','--user','101:101',c['container_id'],'/bin/busybox','cat','/etc/os-release',limit=16384).decode();need(re.search(r'^VERSION_ID=["\']?3[.]23[.]8["\']?$',osrel,re.M) is not None,'old Alpine version');pkgs=apk_packages(apk);need(pkgs.get('nginx')=='1.28.3-r1','old NGINX version');return dict(roles=result,old_apk_sha256=sha(apk),old_packages_count=len(pkgs))

def apk_packages(raw):
 out={}
 for line in raw.decode().split('\n\n'):
  n=[x[2:] for x in line.splitlines() if x.startswith('P:')];v=[x[2:] for x in line.splitlines() if x.startswith('V:')]
  if n:need(len(n)==len(v)==1 and n[0] not in out,'APK inventory shape');out[n[0]]=v[0]
 return out

def old_archive_config(path,image):
 with tarfile.open(path,'r:') as t:
  names={}
  for member in t:
   deadline();need(len(names)<512 and member.name not in names,'bounded unique archive members');names[member.name]=member
  need('manifest.json' in names and names['manifest.json'].isreg() and names['manifest.json'].size<=1048576,'old image archive manifest');m=json.load(t.extractfile(names['manifest.json']));need(type(m)is list and len(m)==1,'single saved cache image');n=m[0]['Config'];need(n in (image[7:]+'.json','blobs/sha256/'+image[7:]) and n in names and names[n].isreg() and names[n].size<=1048576,'saved cache config path');raw=t.extractfile(names[n]).read();need('sha256:'+sha(raw)==image,'saved actual cache config digest')
  cfg=json.loads(raw);need(cfg['os']=='linux' and cfg['architecture']=='amd64','saved cache platform');layers=m[0]['Layers'];diffs=cfg['rootfs']['diff_ids'];need(cfg['rootfs']['type']=='layers' and len(layers)==len(diffs) and len(layers)<=128 and len(set(layers))==len(layers),'saved image layer inventory')
  expanded=0
  for n,d in zip(layers,diffs):
   need(type(n)is str and n in names and names[n].isreg() and 0<names[n].size<=2*1024**3 and not n.startswith('/') and '..' not in n.split('/') and im(d),'saved image layer path');f=t.extractfile(names[n]);magic=f.read(2);f.seek(0);stream=gzip.GzipFile(fileobj=f) if magic==b'\x1f\x8b' else f;h=hashlib.sha256();count=0
   while True:
    deadline();block=stream.read(1024**2)
    if not block:break
    count+=len(block);expanded+=len(block);need(count<=2*1024**3 and expanded<=2*1024**3,'bounded total saved image expansion');h.update(block)
   need('sha256:'+h.hexdigest()==d,'saved image layer diffid')

ROOT=Path('/opt/dawn-dev/cache-offline-export-v1')
MAX_ARCHIVE=2*1024**3
MIN_MEM=1024**3
MIN_DISK=4*1024**3
def sync_dir(p):
 fd=os.open(p,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
 try:os.fsync(fd)
 finally:os.close(fd)
def protected_parent(p):
 need(p.resolve(strict=True)==p,'fixed export parent')
 for q in (p,*p.parents):
  fd=os.open(q,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
  try:
   a=os.fstat(fd);need(a.st_uid==0 and not a.st_mode&0o022 and not {'system.posix_acl_access','system.posix_acl_default'}&set(os.listxattr(fd)),'protected export parent')
  finally:os.close(fd)
def export_capacity():
 m=re.search(r'^MemAvailable:\s+(\d+) kB$',Path('/proc/meminfo').read_text(),re.M)
 need(m is not None and int(m[1])*1024>=MIN_MEM,'insufficient streaming export memory')
 dr=Path(txt('info','--format','{{.DockerRootDir}}'))
 need(dr.is_absolute() and dr.resolve(strict=True)==dr and dr.lstat().st_uid==0,'actual Docker storage')
 need(shutil.disk_usage(dr).free>=MIN_DISK and shutil.disk_usage(ROOT.parent).free>=MIN_DISK,'insufficient streaming export disk')
 deadline()
def main():
 need(os.geteuid()==0 and sys.flags.isolated==1 and sys.dont_write_bytecode and sys.argv[1:]==[] and sys.stdin.isatty() and sys.stdout.isatty(),'fixed root invocation')
 need(input('EXPORT EXACT OLD CACHE EVIDENCE ONLY\n> ')=='EXPORT EXACT OLD CACHE EVIDENCE ONLY','local export consent');deadline();os.umask(0o077)
 protected_parent(ROOT.parent);need(not os.path.lexists(ROOT),'prior export; no retry');export_capacity()
 ROOT.mkdir(mode=0o700);sync_dir(ROOT.parent)
 with locks() as check:
  check();before=snapshot();old=before['roles']['cache']['image_id'];write(ROOT/'baseline-before.json',canon(before));export_capacity();check()
  out=ROOT/'old-image.tar';docker('image','save',old,out=out,timeout=120,limit=MAX_ARCHIVE);check();old_archive_config(out,old)
  need(snapshot()==before,'live baseline drift');check();export_capacity();write(ROOT/'baseline-after.json',canon(before));deadline()
  archive_bytes=out.stat().st_size;archive_sha256=digestfile(out,MAX_ARCHIVE);need(out.stat().st_size==archive_bytes,'archive size drift');rec=canon(dict(schema='dawn-cache-old-export-evidence-v1',observed_at=int(time.time()),old_image_id=old,old_archive_bytes=archive_bytes,old_archive_sha256=archive_sha256,old_apk_sha256=before['old_apk_sha256'],baseline_sha256=sha(canon(before)),evidence_only=True,independent_attestation=False,release_signed=False,deployment_authority=False));check();need(snapshot()==before,'live baseline drift');check();deadline();write(ROOT/'export-receipt.json',rec);sync_dir(ROOT)
 print(canon(dict(schema='dawn-cache-old-export-summary-v1',receipt_sha256=sha(rec),archive_sha256=archive_sha256,archive_bytes=archive_bytes,deployment_authority=False)).decode())
if __name__=='__main__':
 try:main()
 except Exception:raise SystemExit('HOLD inert old-cache export; preserve partial evidence, no retry')
