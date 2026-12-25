#!/usr/bin/env python3
"""One separately approved evidence-only scan of fixed local cache role.
No cache import/run, tag, build, restart, deployment, signing or host packages.
Only two exact official scanner image pulls, one fixed DB download and local
nonroot offline scanner containers. Raw evidence stays in root-only directory.
"""
import contextlib,datetime,fcntl,gzip,hashlib,io,json,os,re,resource,shutil,stat,subprocess,sys,tarfile,time,zipfile
from pathlib import Path
CUTOFF=1798250217;ROOT=Path('/opt/dawn-dev/cache-offline-scan-evidence-v1');INBOX=Path('/opt/dawn-dev/cache-offline-maintenance-inbox/drone1-cache-proof-51609928812-17778355930.zip');ZIP='a051e5be092c93dd780ca35fa82a04572ea1e18406f6be419668d847df1231fa';TAR='ac20e368f6282e9386e6f2388dc869e27df0a96557c3bce8b51b85c822cd4b5f';NEW='sha256:0f31117a85984b2f91b4c905e6aae99237d97bc236d81fd6770809870dd7a0bd';NEWAPK='c9fc8df05ece34ddee579ca35729262fbd5242758779bb454f1f4d16e59549f1'
SYFT='anchore/syft@sha256:1be4f32a53fdf0e20751603b88a26853044648089a017cc5cad7f5778a9fda03';SYFT_ID='sha256:dd8fc7fd2bb71d3157859e60732c8337dbe11694c03b5307381fff0e63ce9260';GRYPE='anchore/grype@sha256:4a04a5aa499cf7b31034a7a64adc098d642ab35b76535db878503dfacf8e9a77';GRYPE_ID='sha256:b006056dd5291f074ba2c98fcede8f4ef078e7ec5020c5e158f98f33db60b28d';DB='c626ea3f2f76281e0e5f393c0be017d0bc523aad72d21a97de639fb073df68ef';ARCH='201570a2b35b41bea692b4e9aa0a059a1c0dc154f2cc0e4448985db0d04fe11f';ASIZE=242112372;BUILT='2026-12-24T06:22:58Z';URL='https://grype.anchore.io/databases/v6/vulnerability-db_v6.1.11_2026-12-23T00:18:54Z_1798093378.tar.zst?checksum=sha256%3A'+ARCH
ROLES=('website','publisher','cache','db-web');LOCKS=('/run/dawn-patch.lock','/run/dawn-new.lock');UID=65534;LIMIT=128*1024**2;ENV={'PATH':'/usr/bin:/bin:/usr/sbin:/sbin','HOME':'/nonexistent','LANG':'C','LC_ALL':'C','DOCKER_HOST':'unix:///var/run/docker.sock','DOCKER_CONFIG':'/nonexistent'};BASE=('/usr/bin/docker','--host','unix:///var/run/docker.sock')
class Hold(ValueError):pass
def need(ok,r):
 if not ok:raise Hold(r)
def sha(raw):return hashlib.sha256(raw).hexdigest()
def canon(x):return json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def hx(s):return type(s)is str and re.fullmatch('[a-f0-9]{64}',s) is not None and s!='0'*64
def im(s):return type(s)is str and s.startswith('sha256:') and hx(s[7:])
def deadline():need(int(time.time())<CUTOFF,'original cutoff');return CUTOFF-int(time.time())
def feed_age():b=int(datetime.datetime.fromisoformat(BUILT.replace('Z','+00:00')).timestamp());need(0<=time.time()-b<=2*86400,'historical DB age');deadline()
def attrs(a):return a.st_dev,a.st_ino,a.st_uid,a.st_gid,a.st_mode,a.st_nlink,a.st_size,a.st_ctime_ns,a.st_mtime_ns
def readfile(p,limit,uid=0):
 a=p.lstat();need(p.resolve(strict=True)==p and stat.S_ISREG(a.st_mode) and a.st_uid==uid and a.st_nlink==1 and not a.st_mode&0o022 and 0<a.st_size<=limit,'protected evidence file')
 with os.fdopen(os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:b=f.read(limit+1);need(len(b)==a.st_size and attrs(a)==attrs(os.fstat(f.fileno()))==attrs(p.lstat()),'evidence file drift');return b

def digestfile(p,limit=8*1024**3):
 a=p.lstat();need(p.resolve(strict=True)==p and stat.S_ISREG(a.st_mode) and a.st_nlink==1 and not a.st_mode&0o022 and 0<a.st_size<=limit,'evidence digest scope')
 with os.fdopen(os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:h=hashlib.file_digest(f,'sha256').hexdigest();need(attrs(a)==attrs(os.fstat(f.fileno()))==attrs(p.lstat()),'evidence digest drift');return h

def write(p,b,mode=0o600):
 fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,mode)
 with os.fdopen(fd,'wb') as f:f.write(b);f.flush();os.fsync(f.fileno())

def command(args,timeout=30,out=None,limit=LIMIT):
 deadline();t=min(timeout,deadline());need(t>0,'original deadline');lim=lambda:resource.setrlimit(resource.RLIMIT_FSIZE,(limit,limit))
 if out is None:
  p=subprocess.run(args,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,env=ENV,timeout=t,check=False);need(p.returncode==0 and len(p.stdout)<=limit,'fixed local command');return p.stdout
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
 c=result['cache'];need(c['tag']=='dawn-patch-cache:active' and c['image_id']!=NEW and txt('image','inspect','--format','{{.Id}}',c['tag'])==c['image_id'] and txt('port',c['container_id'],'8080/tcp')=='127.0.0.1:18081','approved old cache identity');apk=docker('exec','--user','101:101',c['container_id'],'/bin/busybox','cat','/lib/apk/db/installed',limit=8*1024**2);osrel=docker('exec','--user','101:101',c['container_id'],'/bin/busybox','cat','/etc/os-release',limit=16384).decode();need(re.search(r'^VERSION_ID=["\']?3[.]23[.]8["\']?$',osrel,re.M) is not None,'old Alpine version');pkgs=apk_packages(apk);need(pkgs.get('nginx')=='1.28.3-r1','old NGINX version');return dict(roles=result,old_apk_sha256=sha(apk),old_packages_count=len(pkgs))
def apk_packages(raw):
 out={}
 for line in raw.decode().split('\n\n'):
  n=[x[2:] for x in line.splitlines() if x.startswith('P:')];v=[x[2:] for x in line.splitlines() if x.startswith('V:')]
  if n:need(len(n)==len(v)==1 and n[0] not in out,'APK inventory shape');out[n[0]]=v[0]
 return out

def capacity():
 m=Path('/proc/meminfo').read_text();v=re.search(r'^MemAvailable:\s+(\d+) kB$',m,re.M);need(v is not None and int(v[1])*1024>=4*1024**3,'insufficient available memory for bounded DB import');dr=Path(txt('info','--format','{{.DockerRootDir}}'));need(dr.is_absolute() and dr.resolve(strict=True)==dr and dr.lstat().st_uid==0,'actual Docker storage');sec=json.loads(txt('info','--format','{{json .SecurityOptions}}'));need(type(sec)is list and not any('rootless' in x or 'userns' in x for x in sec),'rootful non-remapped scanner UID required; no policy change');need(shutil.disk_usage(dr).free>=8*1024**3 and shutil.disk_usage(ROOT.parent).free>=8*1024**3,'insufficient evidence/Docker capacity')

def inspect_scanner(ref,config):
 v=txt('image','inspect','--format','{{.Os}}/{{.Architecture}}|{{.Id}}|{{json .RepoDigests}}',ref).split('|');need(len(v)==3 and v[:2]==['linux/amd64',config] and (ref in json.loads(v[2]) or 'docker.io/'+ref in json.loads(v[2])),'pinned official scanner identity')
def run_scanner(ref,name,*args,memory='1g',out=None,timeout=180):
 need(name in ('syft-version','grype-version','db-import','db-status','syft-old','syft-new','grype-old','grype-new'),'fixed scanner operation');full='dawn-cache-evidence-'+name;need(not txt('ps','--all','--quiet','--filter','name=^/'+full+'$'),'prior scanner container exists; no retry');flags=['run','--rm','--name',full,'--label','net.dawn.purpose=cache-evidence-only','--pull','never','--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--user',f'{UID}:{UID}','--pids-limit','160','--cpus','2','--memory',memory,'--tmpfs','/tmp:rw,noexec,nosuid,nodev,size=512m,mode=1777','-e','HOME=/tmp','-e','TMPDIR=/tmp','-e','SYFT_CHECK_FOR_APP_UPDATE=false','-e','GRYPE_CHECK_FOR_APP_UPDATE=false','-e','GRYPE_DB_CACHE_DIR=/db','-e','GRYPE_DB_AUTO_UPDATE=false','-e','GRYPE_DB_VALIDATE_AGE=true','-e','GRYPE_DB_VALIDATE_BY_HASH_ON_START=true'];return docker(*flags,*args,ref,*({'syft-version':('version',),'grype-version':('version',),'db-import':('db','import','/input.tar.zst'),'db-status':('db','status','-o','json'),'syft-old':('scan','docker-archive:/input.tar','-o','syft-json'),'syft-new':('scan','oci-archive:/input.tar','-o','syft-json'),'grype-old':('sbom:/input.json','-o','json'),'grype-new':('sbom:/input.json','-o','json')}[name]),out=out,timeout=timeout)

def import_status(raw):
 v=json.loads(raw);need(v.get('valid') is True and not v.get('error') and v.get('schemaVersion')=='v6.1.11' and v.get('built')==BUILT and v.get('path')=='/db/6/vulnerability.db','actual Grype DB status');feed_age()
def old_archive_config(path,image):
 with tarfile.open(path,'r:') as t:
  members=t.getmembers();names={x.name:x for x in members};need(len(names)==len(members) and 'manifest.json' in names and names['manifest.json'].isreg() and names['manifest.json'].size<=1048576,'old image archive manifest');m=json.load(t.extractfile(names['manifest.json']));need(type(m)is list and len(m)==1,'single saved cache image');n=m[0]['Config'];need(n in (image[7:]+'.json','blobs/sha256/'+image[7:]) and n in names and names[n].isreg() and names[n].size<=1048576,'saved cache config path');raw=t.extractfile(names[n]).read();need('sha256:'+sha(raw)==image,'saved actual cache config digest')
  cfg=json.loads(raw);need(cfg['os']=='linux' and cfg['architecture']=='amd64','saved cache platform');layers=m[0]['Layers'];diffs=cfg['rootfs']['diff_ids'];need(cfg['rootfs']['type']=='layers' and len(layers)==len(diffs) and len(layers)<=128 and len(set(layers))==len(layers),'saved image layer inventory')
  for n,d in zip(layers,diffs):
   need(type(n)is str and n in names and names[n].isreg() and 0<names[n].size<=2*1024**3 and not n.startswith('/') and '..' not in n.split('/') and im(d),'saved image layer path');f=t.extractfile(names[n]);magic=f.read(2);f.seek(0);stream=gzip.GzipFile(fileobj=f) if magic==b'\x1f\x8b' else f;h=hashlib.sha256();count=0
   while True:
    block=stream.read(1024**2)
    if not block:break
    count+=len(block);need(count<=2*1024**3,'saved image layer expansion');h.update(block)
   need('sha256:'+h.hexdigest()==d,'saved image layer diffid')
def scanner_identity(s,g,image):
 need(s.get('source',{}).get('type')==g.get('source',{}).get('type')=='image' and isinstance(s.get('artifacts'),list) and s['artifacts'] and isinstance(g.get('matches'),list),'scan shape');sm=s['source']['metadata'];gm=g['source']['target'];need(sm['imageID']==gm['imageID']==image and im(sm['manifestDigest']) and sm['manifestDigest']==gm['manifestDigest'] and sm['architecture']==gm['architecture']=='amd64' and sm['os']==gm['os']=='linux','actual scan identity')
def freeze_db(p):
 rows={}
 for f in p.rglob('*'):
  a=f.lstat();need(not f.is_symlink() and a.st_uid in (0,UID) and (stat.S_ISDIR(a.st_mode) or stat.S_ISREG(a.st_mode) and a.st_nlink==1),'isolated DB tree')
  if stat.S_ISREG(a.st_mode):rows[str(f.relative_to(p))]=dict(size=a.st_size,sha256=digestfile(f));os.chown(f,0,0);os.chmod(f,0o444)
  else:os.chown(f,0,0);os.chmod(f,0o555)
 need('6/vulnerability.db' in rows and rows['6/vulnerability.db']['sha256']==DB and sum(x['size'] for x in rows.values())<=8*1024**3,'exact historical DB file');os.chown(p,0,0);os.chmod(p,0o555);return rows

def db_readback(p,rows):
 actual={};dirs=set();expected_dirs={str(x) for k in rows for x in Path(k).parents if str(x)!='.'};a=p.lstat();need(p.resolve(strict=True)==p and a.st_uid==a.st_gid==0 and stat.S_IMODE(a.st_mode)==0o555,'immutable DB root')
 for f in p.rglob('*'):
  a=f.lstat();need(not f.is_symlink() and a.st_uid==a.st_gid==0,'immutable DB metadata');n=str(f.relative_to(p))
  if stat.S_ISDIR(a.st_mode):need(stat.S_IMODE(a.st_mode)==0o555,'immutable DB directory');dirs.add(n)
  else:need(stat.S_ISREG(a.st_mode) and a.st_nlink==1 and stat.S_IMODE(a.st_mode)==0o444,'immutable DB file');actual[n]=dict(size=a.st_size,sha256=digestfile(f))
 return actual==rows and dirs==expected_dirs

def main():
 need(os.geteuid()==0 and sys.flags.isolated==1 and sys.dont_write_bytecode and sys.argv[1:]==[],'root fixed invocation');feed_age();os.umask(0o077);a=ROOT.parent.lstat();need(ROOT.parent.resolve()==ROOT.parent and a.st_uid==0 and not a.st_mode&0o022 and not os.path.lexists(ROOT),'private evidence destination exists; no retry');capacity()
 original=readfile(INBOX,29570966);need(stat.S_IMODE(INBOX.lstat().st_mode)==0o600 and len(original)==29570966 and sha(original)==ZIP,'exact retained ZIP');ROOT.mkdir(mode=0o700)
 with locks() as check:
  before=snapshot();old=before['roles']['cache']['image_id'];write(ROOT/'baseline-before.json',canon(before));oldtar=ROOT/'old-image.tar';need(not oldtar.exists(),'prior old image archive');docker('image','save',old,out=oldtar,timeout=120,limit=2*1024**3);old_archive_config(oldtar,old);need(snapshot()==before,'live cache drift during save');check()
 with zipfile.ZipFile(io.BytesIO(original)) as z:newtar=ROOT/'candidate-oci.tar';raw=z.read('cache-proof-evidence/cache-image.tar');need(len(raw)==71286272 and sha(raw)==TAR,'candidate OCI bytes');write(newtar,raw)
 for p in (oldtar,newtar):os.chmod(p,0o444)
 # Only authorized temporary scanner pulls by immutable official digest.
 for ref,pin,name,version in ((SYFT,SYFT_ID,'syft-version','1.58.0'),(GRYPE,GRYPE_ID,'grype-version','0.124.0')):
  docker('pull','--platform','linux/amd64',ref,timeout=180);inspect_scanner(ref,pin);v=run_scanner(ref,name,timeout=30).decode();need(re.search(r'^Version:\s*'+re.escape(version)+r'\s*$',v,re.M) is not None,'official scanner version')
 capacity();archive=ROOT/'historical-db.tar.zst';need(not archive.exists(),'prior DB archive');command(('/usr/bin/curl','-fSs','--proto','=https','--tlsv1.2','--max-time','180','--max-filesize',str(ASIZE),URL),out=archive,timeout=190,limit=ASIZE);need(archive.stat().st_size==ASIZE and digestfile(archive,ASIZE)==ARCH,'historical vendor archive digest');os.chmod(archive,0o444)
 dbdir=ROOT/'db';dbdir.mkdir(mode=0o700);os.chown(dbdir,UID,UID);run_scanner(GRYPE,'db-import','--mount',f'type=bind,src={archive},dst=/input.tar.zst,readonly','--mount',f'type=bind,src={dbdir},dst=/db',memory='3g',timeout=300);import_status(run_scanner(GRYPE,'db-status','--mount',f'type=bind,src={dbdir},dst=/db',timeout=30));rows=freeze_db(dbdir);need(db_readback(dbdir,rows),'DB freeze readback');write(ROOT/'feed-manifest.json',canon(rows))
 evidence={};source_hashes={p.name:digestfile(p) for p in (oldtar,newtar)}
 for role,p,image in (('old',oldtar,old),('new',newtar,NEW)):
  inspect_scanner(SYFT,SYFT_ID);inspect_scanner(GRYPE,GRYPE_ID);need(db_readback(dbdir,rows),'DB changed before scan');sfile=ROOT/(role+'-syft.json');gfile=ROOT/(role+'-grype.json');run_scanner(SYFT,'syft-'+role,'--mount',f'type=bind,src={p},dst=/input.tar,readonly',out=sfile);os.chmod(sfile,0o444);run_scanner(GRYPE,'grype-'+role,'--mount',f'type=bind,src={sfile},dst=/input.json,readonly','--mount',f'type=bind,src={dbdir},dst=/db,readonly',out=gfile);need(db_readback(dbdir,rows) and digestfile(p)==source_hashes[p.name],'scanner input changed');s=json.loads(readfile(sfile,LIMIT));g=json.loads(readfile(gfile,LIMIT));scanner_identity(s,g,image);evidence[role]=dict(image_id=image,components=len(s['artifacts']),findings=len(g['matches']),syft_sha256=digestfile(sfile),grype_sha256=digestfile(gfile))
 with locks() as check:
  after=snapshot();need(after==before,'actual website runtime drift; no current baseline');check();feed_age();write(ROOT/'baseline-after.json',canon(after))
 result=dict(schema='dawn-cache-historical-same-feed-evidence-v1',observed_at=int(time.time()),old=evidence['old'],candidate=evidence['new'],archive_sha256=ARCH,db_sha256=DB,db_built=BUILT,feed_manifest_sha256=sha(canon(rows)),before_sha256=sha(canon(before)),after_sha256=sha(canon(after)),old_archive_sha256=source_hashes[oldtar.name],candidate_archive_sha256=source_hashes[newtar.name],same_historical_feed=True,latest_feed_verified=False,independent_attestation=False,release_signed=False,deployment_authority=False);write(ROOT/'evidence.json',canon(result));fd=os.open(ROOT,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW);os.fsync(fd);os.close(fd);print(canon(result).decode())
if __name__=='__main__':
 try:main()
 except Hold as e:raise SystemExit('HOLD evidence only: '+str(e)+'; preserve partial evidence, no retry')
 except Exception:raise SystemExit('HOLD evidence-only scan unavailable; preserve partial evidence, no retry')
