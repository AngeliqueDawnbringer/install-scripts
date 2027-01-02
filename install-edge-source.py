#!/usr/bin/env python3
"""One-time exact immutable signed Edge source-only bootstrap.
No production pointer write, no new credential, no role pull or runtime cutover.
Exact signed immutable source-only commission; no runtime deployment claim.
"""
import base64,contextlib,datetime,errno,fcntl,gzip,hashlib,io,json,os,pathlib,re,stat,subprocess,sys,tarfile,tempfile,time
P=pathlib.Path
READY=True
COMMISSIONED_CARRIER='sha256:8a5ef8e0b3d25b9455c598596195a390d2b66c54247109f58107fcecb1ca7ecd'
COMMISSIONED_CONFIG='sha256:529617e5c5511c687f8661fc5717a6de7d08c5c642feab08f4f506e741e55c8a'
COMMISSIONED_ARCHIVE='329ac1dba15df9b516c587b086732433a4ab080c4bdb678b10fc5b57842307b6'
# Explicit existing-source successor; no authority until independently signed exact pin.
SUCCESSOR_READY=True
SUCCESSOR_CARRIER='sha256:a94174a26603c599985beeeaf943c8625b0579792925fac7c3783307aa5af96a'
SUCCESSOR_CONFIG='sha256:6a23ba9a6de7c81dfded31ff4dcbe1d0f39c0abf0272282a8db7d7fb05efc56b'
SUCCESSOR_ARCHIVE='7f8e75c5314e3365be7edbf329829618ea3c2a5e0fa32a76eedc1eb4976603c6'
SUCCESSOR_REVISION='5954bbb13a60ef5f7186858a8c2813fa449e216598250a7bf71684dd69c75718'
SUCCESSOR_ORDER=(53248819310,1)
KEY_PIN='f860bf9f6f34b414cbc72fd846b01d993233e9125cf14d210f4ea82f366c2e36'
DER_PIN='c2887d24f24c4f56416b7a9ea09024af52f4bdc4ba4d029ecf986c054090c94e'
RISK_MAX_EXPIRY=1799110882
PREFIX='ghcr.io/angeliquedawnbringer/dawn-edge-release'
REPO='AngeliqueDawnbringer/dawnbringer-edge';ETC=P('/etc/dawn-edge')
BASE='docker.io/library/debian:trixie-slim@sha256:faa19aad47c2bab02ff384beff2e98af8a452d6a089015a639b502e123d48979'
HOLDS=['production-cutover','certificate-handoff','admin-retirement','openvas-retirement','blocking-mode']
NAMES=['dawn-edge','dawn-edge-acme']
FIELDS={'evidence','bases','environment','version','names','site','branch','repo','sha','run','attempt','time','images','image_ids','scope','action_holds'}
RICH={'schema','repo','component','branch','environment','version','sha','run','run_number','attempt','time','bases','source_sha256','bundle_sha256','configuration_sha256','roles','evidence','holds','scope','normal_delivery'}
EVIDENCE={'source_sbom_sha256','rehearsal_sha256','review_sha256','rollback_sha256','base_resolution_sha256','upstream_waf_sha256','compiled_sbom_sha256','compiled_findings_sha256','package_risk_sha256','engine_deviation_sha256','owner_candidate_sha256','raw_download_proof_sha256','installer_archive_sha256','risk_expires_at'}
CONTROL={'schema','action','control_revision','control_order','source_revision','source_order','source_interface','compatible_runtime','runtime_order','runtime_interface','members_sha256','assurance_id','assurance_sha256','role_review_sha256','source_proof','approval','approved_at','expires_at'}
FILES={'install-edge.py','install_integration.py','update.py','update_contract.py','dawn-edge-production.service','dawn-edge-production.timer','edge/controller.py','edge/decisions.json','edge/ownership.json','edge/release.py','edge/retired.json','edge/runtime.py','edge/sites.py','edge/transaction.py','route_authority.py','route_handoff.py','route_runtime.py','route_store.py','route-nginx.conf','route_local.py','api_route_contract.py','api_adoption_gate.py','api_route_authority_v3.py','fifth_scope.py','route_generation_v3.py','route_mount_contract_v3.py','route_core_v3.py','route_scope_migration.py','route_local_v3.py','route-scope.json'}
ENV={'PATH':'/usr/bin:/bin:/usr/sbin:/sbin','HOME':'/root','LANG':'C.UTF-8','DOCKER_CONFIG':str(ETC),'DOCKER_HOST':'unix:///var/run/docker.sock'}
# One-time legacy direct-caller custody only. Preserve existing exact
# app-before-Edge ordering. No app timer stop, creation, unlink or wait.
APP_LOCKS=(P('/run/dawn-patch.lock'),P('/run/dawn-new.lock'),P('/run/dawn-api-bootstrap.lock'),P('/run/dawn-api-admin.lock'),P('/var/lib/techshift-web-production/update.lock'))
SOURCE_COMMISSION_TIMEOUT=600
SOURCE_SUCCESSOR_TIMEOUT=900
class Hold(ValueError):pass
def need(ok):
 if not ok:raise Hold('EXACT_SOURCE_BOOTSTRAP_HOLD')
def sha(b):return hashlib.sha256(b).hexdigest()
def canon(v):return json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode()
def h(v):return type(v) is str and bool(re.fullmatch(r'(?!0+$)[a-f0-9]{64}',v))
def digest(v):return type(v) is str and v.startswith('sha256:') and h(v[7:])
def pos(v):return type(v) is int and 0<v<=2**53-1
def order(v):need(type(v) is list and len(v)==2 and all(pos(x) for x in v));return tuple(v)
def parse(b,canonical=False):
 def pairs(rows):
  d={}
  for k,v in rows:need(k not in d);d[k]=v
  return d
 x=json.loads(b,object_pairs_hook=pairs,parse_constant=lambda _:need(False))
 if canonical:need(canon(x)==b)
 return x
def label(labels,name,cap):
 x=labels[name];need(type(x) is str and 0<len(x)<=4*((cap+2)//3));b=base64.b64decode(x,validate=True);need(0<len(b)<=cap and base64.b64encode(b).decode()==x);return b
def bundle(raw,pin):
 need(type(raw) is bytes and 0<len(raw)<=4*1024*1024 and h(pin) and sha(raw)==pin)
 with gzip.GzipFile(fileobj=io.BytesIO(raw)) as z:data=z.read(3*1024*1024+1)
 need(0<len(data)<=3*1024*1024 and len(data)%512==0)
 files={}
 with tarfile.open(fileobj=io.BytesIO(data),mode='r:') as t:
  rows=t.getmembers();need(len(rows)==len(FILES)+1 and {r.name for r in rows}==FILES|{'SHA256SUMS'} and len(data)-t.offset>=1024 and not any(data[t.offset:]))
  for r in rows:
   need(r.isfile() and r.type in (tarfile.REGTYPE,tarfile.AREGTYPE) and not r.linkname and not r.pax_headers and not r.sparse and r.mode==0o600 and r.uid==r.gid==0 and 0<r.size<=1048576)
   b=t.extractfile(r).read(r.size+1);need(len(b)==r.size);files[r.name]=b
 m=files.pop('SHA256SUMS');need(m==b''.join((sha(files[n])+'  '+n+'\n').encode() for n in ('install-edge.py',*sorted(FILES-{'install-edge.py'}))))
 need(files['route-scope.json']==b'{"route_scope":"held-signed-edge-route-v3","schema":"edge-route-runtime-scope-v1"}')
 need(("INTEGRATION_PIN='"+sha(files['install_integration.py'])+"'").encode() in files['install-edge.py'] and ("ADAPTER_PIN='"+sha(files['install-edge.py'])+"'").encode() in files['update.py'])
 return files
# Optional strictly local classic Moby image config proof: only for an
# omitted (not contradictory) zero-layer Docker inspect projection. No
# additional registry request, credential parsing, daemon API or file scan.
CLASSIC_CONFIG_CAP=4*1024*1024
CLASSIC_ROOT=P('/var/lib/docker')
def classic_config_bytes(row,requested,inspect,runner,reader):
 # Runtime functions supplied explicitly after authenticated local Docker
 # pull/inspect. Never trust a caller path; fixed classic Docker layout.
 need(callable(inspect) and callable(runner) and callable(reader) and type(row) is dict and digest(row.get('Id')) and digest(requested))
 ref=PREFIX+'@'+requested
 def same():
  got=inspect(ref);need(type(got) is list and len(got)==1 and canon(got[0])==canon(row))
 def layout():
  root=parse(runner(['/usr/bin/docker','info','--format','{{json .DockerRootDir}}'],30));driver=parse(runner(['/usr/bin/docker','info','--format','{{json .Driver}}'],30));need(type(root) is str and P(root)==CLASSIC_ROOT and root==str(CLASSIC_ROOT) and driver=='overlay2');return root,driver
 same();before=layout();p=CLASSIC_ROOT/'image'/'overlay2'/'imagedb'/'content'/'sha256'/row['Id'][7:];raw=reader(p,CLASSIC_CONFIG_CAP);need(type(raw) is bytes and 0<len(raw)<=CLASSIC_CONFIG_CAP and 'sha256:'+sha(raw)==row['Id']);need(layout()==before);same();need(reader(p,CLASSIC_CONFIG_CAP)==raw and layout()==before);same();return raw
# Historical protected readback proved this producer dialect NULL_ZERO.
# Permit only the exact independently signed immutable carrier/config pair.
CLASSIC_NULL_DIFF_IDS_PROVEN=False
SCRATCH_PATH='PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin'
def scratch_config(c):
 need(type(c) is dict)
 labels=c.get('Labels');need(type(labels) is dict and set(labels)=={'net.dawn.release','net.dawn.signature','net.dawn.evidence','net.dawn.installer'} and all(type(v) is str for v in labels.values()))
 need(all(c.get(k) is None or type(c[k]) is list and c[k]==[] for k in ('Entrypoint','Cmd','OnBuild','Shell')))
 need(all(c.get(k) is None or type(c[k]) is dict and c[k]=={} for k in ('Volumes','Healthcheck','ExposedPorts')))
 need(all(c.get(k) is None or type(c[k]) is str and c[k]=='' for k in ('User','StopSignal')))
 need(c.get('WorkingDir') in (None,'','/') and (c.get('Env') is None or type(c['Env']) is list and c['Env'] in ([],[SCRATCH_PATH])))
 need(all(c.get(k) is None or c[k] is False for k in ('Tty','OpenStdin','StdinOnce','ArgsEscaped')))
 return labels
def scratch_projection(row,requested,fallback):
 c=row.get('Config');root=row.get('RootFS');labels=scratch_config(c)
 need(root is None or type(root) is dict and set(root)<={'Type','Layers'} and ('Type' not in root or root['Type']=='layers') and (root.get('Layers') is None or type(root['Layers']) is list and root['Layers']==[]))
 need(row.get('Os') in (None,'linux') and row.get('Architecture') in (None,'amd64'))
 if type(root) is dict and root.get('Type')=='layers' and type(root.get('Layers')) is list and root['Layers']==[] and c.get('Env') in (None,[]) and c.get('WorkingDir') in (None,''):return labels
 need(callable(fallback));raw=fallback(row,requested);need(type(raw) is bytes and 0<len(raw)<=CLASSIC_CONFIG_CAP and 'sha256:'+sha(raw)==row['Id'])
 v=parse(raw);need(type(v) is dict and v.get('os')=='linux' and v.get('architecture')=='amd64')
 rf=v.get('rootfs');need(type(rf) is dict and set(rf)=={'type','diff_ids'} and rf['type']=='layers' and (type(rf['diff_ids']) is list and rf['diff_ids']==[] or (CLASSIC_NULL_DIFF_IDS_PROVEN is True or ((requested==COMMISSIONED_CARRIER and row['Id']==COMMISSIONED_CONFIG) or (SUCCESSOR_READY is True and requested==SUCCESSOR_CARRIER and row['Id']==SUCCESSOR_CONFIG))) and rf['diff_ids'] is None))
 need(canon(scratch_config(v.get('config')))==canon(labels));return labels
def verify_carrier(obj,requested,pin,key,now,verify,*,fallback=None):
 # Verify the carrier signature before any rich source or archive decoding.
 need(digest(requested) and h(pin) and type(key) is bytes and sha(key)==KEY_PIN and pos(now) and type(obj) is list and len(obj)==1)
 row=obj[0];need(type(row) is dict and digest(row.get('Id')))
 if requested==COMMISSIONED_CARRIER:need(row['Id']==COMMISSIONED_CONFIG and pin==COMMISSIONED_ARCHIVE)
 if SUCCESSOR_READY is True and requested==SUCCESSOR_CARRIER:need(row['Id']==SUCCESSOR_CONFIG and pin==SUCCESSOR_ARCHIVE)
 refs=row.get('RepoDigests');full=PREFIX+'@'+requested;need(type(refs) is list and all(type(x) is str for x in refs) and len(set(refs))==len(refs) and [x for x in refs if x.startswith(PREFIX+'@')]==[full])
 labels=scratch_projection(row,requested,fallback)
 raw=label(labels,'net.dawn.release',65536);sig=label(labels,'net.dawn.signature',64);need(len(sig)==64 and verify(raw,sig,key) is True)
 v=parse(raw,True);need(type(v) is dict and set(v)==FIELDS and (v['repo'],v['site'],v['branch'],v['environment'],v['scope'],v['action_holds'],v['names'],v['bases'])==(REPO,'dawnbringer-edge','staging','production','signed-detection-only-artifact',HOLDS,NAMES,[BASE,BASE]))
 need(h(v['sha']) and h(v['evidence']) and all(pos(v[k]) for k in ('run','attempt','time')) and -300<=now-v['time']<=604800)
 need(type(v['version']) is str and bool(re.fullmatch(r'[0-9]{4}\.[0-9]{2}\.[0-9]{2}-[0-9]{3,}\.[1-9][0-9]*',v['version'])))
 day,serial=v['version'].split('-');number,attempt=serial.split('.');need(pos(int(number)) and pos(int(attempt)) and int(attempt)==v['attempt'] and day==datetime.datetime.fromtimestamp(v['time'],datetime.timezone.utc).strftime('%Y.%m.%d'))
 for n in ('images','image_ids'):need(type(v[n]) is list and len(v[n])==2 and all(digest(x) for x in v[n]) and len(set(v[n]))==2)
 richraw=label(labels,'net.dawn.evidence',262144);need(sha(richraw)==v['evidence']);r=parse(richraw,True);need(type(r) is dict and set(r)==RICH and r['schema']=='dawn-edge-release-v3' and r['component']=='edge' and r['holds']==HOLDS and pos(r['run_number']) and r['version']==f"{day}-{r['run_number']:03d}.{r['attempt']}")
 need(all(canon(r[k])==canon(v[k]) for k in ('repo','branch','environment','version','sha','run','attempt','time','scope')) and r['bases']=={'gateway':BASE,'acme':BASE} and all(h(r[k]) for k in ('source_sha256','bundle_sha256','configuration_sha256')))
 need(set(r['roles'])=={'gateway','acme'})
 for i,n in enumerate(('gateway','acme')):
  q=r['roles'][n];need(set(q)=={'package','manifest_digest','config_id','sbom_sha256','findings_sha256'} and q['package']==NAMES[i] and q['manifest_digest']==v['images'][i] and q['config_id']==v['image_ids'][i] and h(q['sbom_sha256']) and h(q['findings_sha256']))
 e=r['evidence'];need(type(e) is dict and set(e)==EVIDENCE and all(h(e[k]) for k in EVIDENCE-{'risk_expires_at'}) and e['installer_archive_sha256']==pin and pos(e['risk_expires_at']) and max(now,v['time'])<e['risk_expires_at']<=RISK_MAX_EXPIRY)
 x=r['normal_delivery'];need(type(x) is dict and set(x)==CONTROL and x['schema']=='edge-normal-control-v1' and x['action']=='SOURCE_ONLY' and x['source_revision']==x['control_revision'] and h(x['source_revision']) and order(x['control_order'])==order(x['source_order']) and order(x['runtime_order'])==(v['run'],v['attempt']) and order(x['source_order'])>order(x['runtime_order']))
 need(type(x['source_interface']) is int and x['source_interface']==1 and type(x['runtime_interface']) is int and x['runtime_interface']==3 and canon(x['compatible_runtime'])==b'[3]' and h(x['members_sha256']) and pos(x['assurance_id']) and x['assurance_sha256']==r['bundle_sha256'] and x['role_review_sha256']==e['review_sha256'] and pos(x['approved_at']) and pos(x['expires_at']) and x['approved_at']<=now<x['expires_at']<=e['risk_expires_at'])
 a=x['approval'];need(type(a) is dict and set(a)=={'review','native','record'} and all(h(z) for z in a.values()))
 expected={'schema':'edge-normal-source-native-proof-v1','revision':x['source_revision'],'order':x['source_order'],'archive_sha256':pin,'members_sha256':x['members_sha256'],'approved_at':x['approved_at'],'expires_at':x['expires_at'],**a}
 need(canon(x['source_proof'])==canon(expected))
 files=bundle(label(labels,'net.dawn.installer',4*1024*1024),pin);need(sha(canon({n:sha(b) for n,b in files.items()}))==x['members_sha256'])
 if SUCCESSOR_READY is True and requested==SUCCESSOR_CARRIER:need(x['source_revision']==SUCCESSOR_REVISION and order(x['source_order'])==SUCCESSOR_ORDER)
 return files,x
def private_read(path,cap):
 need(path.is_absolute() and path.resolve(strict=True)==path)
 for p in (path,*path.parents):
  s=p.lstat();need(s.st_uid==0 and not s.st_mode&0o022 and not p.is_symlink() and (p==path or stat.S_ISDIR(s.st_mode)) and not any(x in ('system.posix_acl_access','system.posix_acl_default','security.capability') for x in os.listxattr(p,follow_symlinks=False)))
 a=path.lstat();need(stat.S_ISREG(a.st_mode) and a.st_nlink==1 and not a.st_mode&0o077 and 0<a.st_size<=cap)
 def ident(x):return x.st_dev,x.st_ino,x.st_mode,x.st_uid,x.st_gid,x.st_size,x.st_mtime_ns,x.st_ctime_ns,x.st_nlink
 with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:
  b=os.fstat(f.fileno());raw=f.read(cap+1);c=os.fstat(f.fileno())
 need(len(raw)==a.st_size and ident(a)==ident(b)==ident(c)==ident(path.lstat()));return raw
def classic_private_read(path,cap):
 from pathlib import Path
 path=Path(path);sensitive={'system.posix_acl_access','system.posix_acl_default','security.capability'}
 def ancestors():
  need(path.is_absolute() and path.resolve(strict=True)==path)
  for p in path.parents:
   x=p.lstat();need(stat.S_ISDIR(x.st_mode) and x.st_uid==0 and not x.st_mode&0o022 and not sensitive&set(os.listxattr(p,follow_symlinks=False)))
 def ident(x):return (x.st_dev,x.st_ino,x.st_mode,x.st_uid,x.st_gid,x.st_size,x.st_mtime_ns,x.st_ctime_ns,x.st_nlink)
 ancestors();a=path.lstat();need(stat.S_ISREG(a.st_mode) and a.st_uid==a.st_gid==0 and a.st_nlink==1 and not a.st_mode&0o077 and 0<a.st_size<=cap and not sensitive&set(os.listxattr(path,follow_symlinks=False)))
 with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:
  x=os.fstat(f.fileno());need(ident(a)==ident(x) and not sensitive&set(os.listxattr(f.fileno())));b=f.read(cap+1);y=os.fstat(f.fileno());need(ident(a)==ident(y) and not sensitive&set(os.listxattr(f.fileno())))
 ancestors();need(len(b)==a.st_size and ident(a)==ident(path.lstat()) and not sensitive&set(os.listxattr(path,follow_symlinks=False)));return b
def lock_identity(st):return st.st_dev,st.st_ino,st.st_mode,st.st_uid,st.st_gid,st.st_nlink
LOCK_ROLES=('WEB_PATCH','WEB_NEW','API_BOOTSTRAP','API_ADMIN','TECHSHIFT')
LOCK_BUSY_BUDGET=300
CHILD_STARTED=False
class LockHold(RuntimeError):
 def __init__(self,role,category):
  need(role in (*LOCK_ROLES,'EDGE') and category in ('MISSING','METADATA','ACL','BUSY','RACE','IO'))
  self.role=role;self.category=category
  super().__init__('SOURCE_BOOTSTRAP_LOCK_'+role+'_'+category)
def safe_lock(path,role,*,after_open=False):
 def check(ok,category):
  if not ok:raise LockHold(role,category)
 try:
  check(path.is_absolute(),'METADATA')
  check(path.resolve(strict=True)==path,'METADATA')
  for p in (path,*path.parents):
   s=p.lstat()
   check(s.st_uid==0 and not s.st_mode&0o022 and not p.is_symlink() and (p==path or stat.S_ISDIR(s.st_mode)),'METADATA')
   check(not any(x in ('system.posix_acl_access','system.posix_acl_default','security.capability') for x in os.listxattr(p,follow_symlinks=False)),'ACL')
  st=path.lstat();check(stat.S_ISREG(st.st_mode) and st.st_uid==st.st_gid==0 and stat.S_IMODE(st.st_mode)==0o600 and st.st_nlink==1,'METADATA');return st
 except FileNotFoundError:raise LockHold(role,'RACE' if after_open else 'MISSING') from None
 except OSError:raise LockHold(role,'IO') from None
def acquire_one(p,role,held):
 before=safe_lock(p,role)
 try:fd=os.open(p,os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK)
 except FileNotFoundError:raise LockHold(role,'RACE') from None
 except OSError:raise LockHold(role,'IO') from None
 held.callback(os.close,fd)
 def reprove():
  if lock_identity(before)!=lock_identity(os.fstat(fd)) or lock_identity(before)!=lock_identity(safe_lock(p,role,after_open=True)):
   raise LockHold(role,'RACE')
  if {'system.posix_acl_access','system.posix_acl_default','security.capability'}&set(os.listxattr(fd)):
   raise LockHold(role,'ACL')
 reprove()
 try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
 except BlockingIOError as e:
  reprove()
  if e.errno not in (errno.EAGAIN,errno.EWOULDBLOCK):raise LockHold(role,'IO') from None
  error=LockHold(role,'BUSY');error.identity=lock_identity(before);raise error from None
 except OSError:raise LockHold(role,'IO') from None
 reprove();return fd,reprove
@contextlib.contextmanager
def bounded_custody(paths,roles):
 # Total elapsed monotonic budget, release complete attempted set before
 # sleeping, same exact observed inode on every attempt. No mutation retry.
 need(type(paths) is tuple and type(roles) is tuple and len(paths)==len(roles) and len(paths)>0)
 started=time.monotonic();last=started;waited=0;identities={};busy=None
 def clock():
  nonlocal last
  now=time.monotonic();need(now>=last);last=now;return now
 def reprove_known():
  for p,role in zip(paths,roles):
   if role in identities and lock_identity(safe_lock(p,role,after_open=True))!=identities[role]:raise LockHold(role,'RACE')
 def budget(role):
  if waited>=LOCK_BUSY_BUDGET or clock()-started>=LOCK_BUSY_BUDGET:
   if busy is not None:reprove_known();raise busy from None
   raise LockHold(role,'IO')
 while True:
  held=contextlib.ExitStack();fds=[];checks=[]
  try:
   for p,role in zip(paths,roles):
    budget(role)
    if role in identities and lock_identity(safe_lock(p,role))!=identities[role]:raise LockHold(role,'RACE')
    fd,check=acquire_one(p,role,held);check();identity=lock_identity(os.fstat(fd))
    if role in identities and identities[role]!=identity:raise LockHold(role,'RACE')
    identities[role]=identity;fds.append(fd);checks.append(check);budget(role)
  except LockHold as error:
   held.close()
   if error.category!='BUSY':raise
   identity=getattr(error,'identity',None)
   if identity is not None:
    if error.role in identities and identities[error.role]!=identity:raise LockHold(error.role,'RACE') from None
    identities[error.role]=identity
   busy=error
   remaining=min(LOCK_BUSY_BUDGET-waited,LOCK_BUSY_BUDGET-(clock()-started))
   if remaining<=0:reprove_known();raise
   pause=min(10,remaining);print(str(error)+'; bounded retry in '+str(round(pause,3))+'s',flush=True);time.sleep(pause);waited+=pause
   reprove_known();budget(error.role)
   continue
  except BaseException:
   held.close();raise
  def fence():
   need(len(fds)==len(paths) and len(set(fds))==len(fds))
   for check in checks:check()
  with held:
   fence();budget(roles[-1]);yield tuple(fds),fence;fence()
  return
@contextlib.contextmanager
def app_custody():
 need(len(APP_LOCKS)==len(LOCK_ROLES)==5)
 with bounded_custody(APP_LOCKS,LOCK_ROLES) as value:yield value

def successor_probe():
 # Read-only availability check. Release before signed child acquires the
 # same canonical OFD itself. Race after release is the child's own HOLD,
 # never grounds to retry a child that may already have mutated source.
 with bounded_custody((ETC/'install.lock',),('EDGE',)) as (_,fence):fence()

def source_options(argv):
 need(type(argv) is list and argv.count('--successor')<=1)
 successor='--successor' in argv;check,flags=options([x for x in argv if x!='--successor']);return successor,check,flags

def run(args,timeout,*,out=True):
 p=subprocess.run(args,env=ENV,stdout=subprocess.PIPE if out else None,stderr=subprocess.DEVNULL if out else None,timeout=timeout,check=True)
 if out:need(type(p.stdout) is bytes and len(p.stdout)<=8*1024*1024)
 return p.stdout if out else None
def options(argv):
 need(type(argv) is list and len(argv)<=2 and len(set(argv))==len(argv) and all(x in ('--check','--verbose','--debug') for x in argv) and not ('--verbose' in argv and '--debug' in argv))
 return '--check' in argv,[x for x in argv if x!='--check']
def main():
 global CHILD_STARTED
 successor,check,flags=source_options(sys.argv[1:]);carrier,config,pin=(SUCCESSOR_CARRIER,SUCCESSOR_CONFIG,SUCCESSOR_ARCHIVE) if successor else (COMMISSIONED_CARRIER,COMMISSIONED_CONFIG,COMMISSIONED_ARCHIVE)
 need((SUCCESSOR_READY if successor else READY) is True and digest(carrier) and digest(config) and h(pin));need(os.geteuid()==0)
 os.umask(0o077);os.environ.clear();os.environ.update(ENV)
 print('SOURCE_BOOTSTRAP_VERIFY_EXISTING_CONFIG',flush=True)
 cfg=parse(private_read(ETC/'config.json',65536));need(type(cfg) is dict and set(cfg)=={'auths'} and set(cfg['auths'])=={'ghcr.io'} and type(cfg['auths']['ghcr.io']) is dict and set(cfg['auths']['ghcr.io'])=={'auth'} and type(cfg['auths']['ghcr.io']['auth']) is str and bool(cfg['auths']['ghcr.io']['auth']))
 key=private_read(ETC/'public.pem',4096);need(sha(key)==KEY_PIN)
 # Existing root-only Docker credential reused, never copied or printed.
 ref=PREFIX+'@'+carrier
 print('SOURCE_BOOTSTRAP_CACHE_EXACT_IMMUTABLE_CARRIER',flush=True);run(['/usr/bin/docker','pull',ref],300)
 obj=parse(run(['/usr/bin/docker','image','inspect',ref],60));need(type(obj) is list)
 with tempfile.TemporaryDirectory(prefix='dawn-edge-source.',dir='/run') as td:
  w=P(td);(w/'key.pem').write_bytes(key)
  der=run(['/usr/bin/openssl','pkey','-pubin','-in',str(w/'key.pem'),'-outform','DER'],10);need(len(der)==44 and sha(der)==DER_PIN)
  def verify(raw,sig,exact_key):
   need(exact_key==key);(w/'body').write_bytes(raw);(w/'sig').write_bytes(sig)
   p=subprocess.run(['/usr/bin/openssl','pkeyutl','-verify','-rawin','-pubin','-inkey',str(w/'key.pem'),'-in',str(w/'body'),'-sigfile',str(w/'sig')],env=ENV,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=10)
   return p.returncode==0
  def fallback(row,requested):
   print('SOURCE_BOOTSTRAP_LOCAL_CLASSIC_CONFIG_PROOF',flush=True)
   return classic_config_bytes(row,requested,lambda ref:parse(run(['/usr/bin/docker','image','inspect',ref],60)),run,classic_private_read)
  files,ctrl=verify_carrier(obj,carrier,pin,key,int(time.time()),verify,fallback=fallback)
  print('SOURCE_BOOTSTRAP_SIGNED_SOURCE_ONLY_VERIFIED',flush=True)
  if check:print('CHECK_ONLY: immutable carrier cached; no installed source or runtime mutation');return
  root=w/'source';root.mkdir(mode=0o700);(root/'edge').mkdir(mode=0o700)
  for n,b in files.items():
   fd=os.open(root/n,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
   with os.fdopen(fd,'wb') as f:f.write(b);f.flush();os.fsync(f.fileno())
  need(int(time.time())<ctrl['expires_at'] and private_read(ETC/'public.pem',4096)==key)
  if successor:
   # Exact existing-source successor has its own canonical Edge lock,
   # not historical bootstrap app custody. Never infer a clean install.
   current=P('/opt/dawn-edge-production/source-manifest.json')
   need(type(parse(private_read(current,262144),True)) is dict)
   print('SOURCE_SUCCESSOR_EDGE_LOCK_AVAILABILITY',flush=True);successor_probe()
   need(int(time.time())<ctrl['expires_at'] and private_read(ETC/'public.pem',4096)==key)
   print('SOURCE_SUCCESSOR_OWN_EDGE_COMMISSION',flush=True);CHILD_STARTED=True
   subprocess.run(['/usr/bin/python3','-I','-B',str(root/'install-edge.py'),ref,*flags],env=ENV,cwd=str(root),timeout=SOURCE_SUCCESSOR_TIMEOUT,check=True)
   installed=parse(private_read(current,262144),True)
   need(installed=={'schema':'edge-installed-updater-v1','archive_sha256':pin,'source_carrier':carrier,'files':{n:sha(b) for n,b in files.items()}})
  else:
   print('SOURCE_BOOTSTRAP_LEGACY_APP_CUSTODY',flush=True)
   with app_custody() as (fds,fence):
    fence();need(int(time.time())<ctrl['expires_at'] and private_read(ETC/'public.pem',4096)==key)
    print('SOURCE_BOOTSTRAP_INITIAL_SOURCE_COMMISSION',flush=True)
    # Pass actual held app OFDs to the source-only child as inherited fds,
    # so even launcher interruption cannot release them during child life.
    # The authenticated child acquires canonical Edge afterwards; no double
    # app acquisition and no other app timer control.
    CHILD_STARTED=True
    subprocess.run(['/usr/bin/python3','-I','-B',str(root/'install-edge.py'),ref,*flags],env=ENV,cwd=str(root),pass_fds=fds,timeout=SOURCE_COMMISSION_TIMEOUT,check=True)
    fence()
    # Child's runtime/journal/rollback/own-timer fences own installation.
    installed=parse(private_read(P('/opt/dawn-edge-production/source-manifest.json'),262144),True)
    need(installed=={'schema':'edge-installed-updater-v1','archive_sha256':pin,'source_carrier':carrier,'files':{n:sha(b) for n,b in files.items()}})
    fence()
  print('SOURCE_BOOTSTRAP_EXACT_INSTALLED_SOURCE_READBACK; no runtime deployment claim',flush=True)
if __name__=='__main__':
 try:main()
 except LockHold as error:
  if error.category=='BUSY' and not CHILD_STARTED:
   print('EDGE_LOCK_DEFER_V1: verified writer contention; no source or runtime mutation',file=sys.stderr,flush=True);raise SystemExit(75) from None
  raise SystemExit(str(error)+('; installed source outcome unverified' if CHILD_STARTED else '; no source or runtime mutation')) from None
 except Exception:raise SystemExit('HOLD source-only bootstrap; inspect fixed stage above; no automatic retry') from None
