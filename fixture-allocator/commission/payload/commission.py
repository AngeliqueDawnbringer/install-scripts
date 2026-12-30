"""Owner-run one-time commissioning, source-only candidate; not executed here."""
import argparse,copy,ctypes,hashlib,json,os,pathlib,re,secrets,stat,subprocess,sys,time,fcntl
P=pathlib.Path
ROOT=P(__file__).resolve().parent
PAYLOAD={} # populated from exact embedded manifest before any host mutation
sys.path.insert(0,str(ROOT))
import allocator as A
import stage as S
import compose_plan as C
import native_custody_probe as N
import native_activation_probe as V
ENV={'PATH':'/usr/bin:/bin:/usr/sbin:/sbin','LANG':'C.UTF-8','DOCKER_CONFIG':str(ROOT/'docker-empty')}
DIR='/srv/github-runner-edge';FILE=P(DIR)/'compose.yaml';SOCK='/srv/dawn-image-build/socket/docker.sock'
UNIT='dawn-edge-fixture-allocator';RUNDIR='/run/dawn-edge-fixture-allocator'
LEVEL=0
STAGE='PREFLIGHT'
FAILURE_STAGE=None
FIRST_FAILURE=None
FAILURE_REASON=None
def progress(stage,why,detail=None):
 global STAGE
 STAGE=stage
 print('FIXTURE_PROGRESS '+stage+' '+why,file=sys.stderr,flush=True)
 if LEVEL>=1 and detail:print('FIXTURE_VERBOSE '+stage+' '+detail,file=sys.stderr,flush=True)
def failure_reason(exc):
 message=str(exc)
 return message if isinstance(exc,(Hold,A.Hold,S.Hold,C.Hold,N.Hold)) and re.fullmatch('[A-Z0-9_]{1,120}',message) else type(exc).__name__
def diagnosis(exc):
 global FAILURE_STAGE,FIRST_FAILURE,FAILURE_REASON
 if FIRST_FAILURE is exc:return
 if FIRST_FAILURE is None:
  FIRST_FAILURE=exc;FAILURE_STAGE=STAGE;FAILURE_REASON=failure_reason(exc)
  print('FIXTURE_FAILURE '+STAGE+' '+FAILURE_REASON,file=sys.stderr,flush=True)
 else:print('FIXTURE_ROLLBACK_FAILURE '+STAGE+' '+failure_reason(exc),file=sys.stderr,flush=True)
 # No raw exception messages or local values in debug. Fixed Hold reasons
 # are already specified by source; unexpected exceptions get class only.
 kind=type(exc).__name__
 if LEVEL>=2:
  tb=exc.__traceback__;last=None
  while tb:
   if pathlib.Path(tb.tb_frame.f_code.co_filename).name in {'commission.py','allocator.py','stage.py','compose_plan.py','native_custody_probe.py','native_activation_probe.py'}:last=tb
   tb=tb.tb_next
  if last:print('FIXTURE_DEBUG '+STAGE+' '+kind+' '+pathlib.Path(last.tb_frame.f_code.co_filename).name+':'+str(last.tb_lineno),file=sys.stderr,flush=True)
 return kind
class Hold(Exception):pass
class UncertainCompose(Hold):pass
def need(ok,r):
 if not ok:raise Hold(r)
def payload_bytes(name):
 need(name in PAYLOAD,'PAYLOAD_IDENTITY');return PAYLOAD[name]
def run(*a,stdin=None,timeout=60,ok=True):
 p=subprocess.run(a,input=stdin,env=ENV,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout)
 need(len(p.stdout)+len(p.stderr)<=2*1024*1024,'COMMAND_OUTPUT_BOUND')
 if ok:need(p.returncode==0,'LOCAL_COMMAND_HOLD')
 return p
def docker(*a,**kw):return run('/usr/bin/docker','--host','unix:///var/run/docker.sock',*a,**kw)
def compose(*a,**kw):return docker('compose','--project-name','drone1-edge','--project-directory',DIR,'--env-file','/dev/null','-f',str(FILE),*a,**kw)
def system(*a,**kw):return run('/usr/bin/systemctl',*a,**kw)
def statid(p):return S.identity(P(p).lstat())
def root_file(path):
 p=P(path);d=S.safe_path(p.parent)
 try:
  pin=S.identity(os.fstat(d));raw=S.read_leaf(d,p.name,1048576);a=os.stat(p.name,dir_fd=d,follow_symlinks=False);need(S.read_leaf(d,p.name,1048576)==raw and S.file_identity(a)==S.file_identity(os.stat(p.name,dir_fd=d,follow_symlinks=False)),'COMPOSE_FILE_RACE');S.fence_dir(d,pin);return raw,S.file_identity(a),pin
 finally:os.close(d)
def accounts():
 need(os.geteuid()==os.getegid()==0 and run('/usr/bin/hostname','-s').stdout.strip()==b'drone1','OWNER_DRONE1_REQUIRED')
 for name,n in [('dawn-ci-build-web',1001),('dawn-image-build',1002),('dawn-ci-build-proxy',989)]:
  need(run('/usr/bin/id','-u',name).stdout.strip()==str(n).encode() and run('/usr/bin/id','-g',name).stdout.strip()==str(n).encode(),'ACCOUNT_IDENTITY')
 g=run('/usr/bin/getent','group','1001').stdout.decode('ascii').strip().split(':')
 need(len(g)==4 and g[2]=='1001' and g[3] in ('','dawn-ci-build-web'),'RUNNER_GROUP')
def container(expected_mount=False,allow_stopped=False):
 cid=docker('inspect','-f','{{.Id}}','drone1-edge').stdout.decode().strip();need(re.fullmatch('[a-f0-9]{64}',cid) is not None,'RUNNER_ID')
 # Read only selected fields, no container env or credentials.
 def field(fmt):return docker('inspect','-f',fmt,cid).stdout.decode().strip()
 image=field('{{.Image}}');need(field('{{.Config.Image}}')==image and field('{{.Config.User}}')=='1001:1001','RUNNER_IMAGE_USER')
 need(field('{{.HostConfig.Privileged}}')=='false' and json.loads(field('{{json .HostConfig.CapDrop}}'))==['ALL'] and json.loads(field('{{json .HostConfig.GroupAdd}}'))==['1002'] and field('{{.HostConfig.UsernsMode}}')=='' and json.loads(field('{{json .HostConfig.SecurityOpt}}')) in (['no-new-privileges:true'],['no-new-privileges']),'RUNNER_PRIVILEGE')
 running=field('{{.State.Running}}')=='true';need((running or allow_stopped) and field('{{.Config.WorkingDir}}')=='/home/runner' and json.loads(field('{{json .Config.Entrypoint}}'))==['/bin/bash','./run.sh'],'RUNNER_EXEC')
 m=json.loads(field('{{json .Mounts}}'));need(type(m) is list and len(m)==(3 if expected_mount else 2) and len({x['Destination'] for x in m})==len(m),'RUNNER_MOUNTS')
 x={r['Destination']:r for r in m};a=x['/run/dawn-engine'];b=x['/home/runner'];need(a['Type']=='bind' and a['Source']=='/srv/dawn-image-build/socket' and a['RW'] is False and b['Type']=='volume' and b['Name']=='drone1-edge-home' and b['RW'] is True,'RUNNER_MOUNTS')
 if expected_mount:
  a=x[RUNDIR];need(a['Type']=='bind' and a['Source']==RUNDIR and a['RW'] is False,'RUNNER_NARROW_SOCKET')
 rows=[]
 if running:
  top=docker('top',cid,'-eo','pid,uid,gid,comm').stdout.decode().splitlines();rows=[x.split() for x in top[1:]]
  need(rows and all(len(r)==4 and r[1:3]==['1001','1001'] for r in rows) and sum(r[3]=='Runner.Listener' for r in rows)==1,'RUNNER_PROCESS_IDENTITY')
 busy=any('Runner.Worker' in r[3] for r in rows)
 need(compose('ps','--all','-q','runner').stdout.decode().strip()==cid,'COMPOSE_CONTAINER')
 return {'cid':cid,'image':image,'busy':busy,'running':running}
def normalized(raw):
 p=docker('compose','--project-name','drone1-edge','--project-directory',DIR,'--env-file','/dev/null','-f','-','config','--format','json',stdin=raw)
 return json.loads(p.stdout)
def exact_plan():
 accounts();raw,meta,parent=root_file(FILE);old=container();plan,new=C.plan(raw,old['image'],old['cid'])
 a=normalized(raw);b=normalized(new);ac=copy.deepcopy(a);vol=ac['services']['runner']['volumes'];bv=b['services']['runner']['volumes'];need(len(bv)==len(vol)+1,'COMPOSE_SEMANTIC_SCOPE')
 candidates=[x for x in bv if x.get('target')==RUNDIR];need(len(candidates)==1 and candidates[0].get('type')=='bind' and candidates[0].get('source')==RUNDIR and candidates[0].get('read_only') is True,'COMPOSE_NARROW_MOUNT')
 vol.append(candidates[0]);need(ac==b,'COMPOSE_SEMANTIC_SCOPE')
 sock=N.socket_identity();return {'raw':raw,'new':new,'meta':meta,'parent':parent,'old':old,'plan':plan,'daemon_socket':sock}
def recheck(p):
 raw,meta,parent=root_file(FILE);old=container()
 need(raw==p['raw'] and meta==p['meta'] and parent==p['parent'] and old['cid']==p['old']['cid'] and old['image']==p['old']['image'] and old['busy'] is False and N.socket_identity()==p['daemon_socket'],'INCUMBENT_OR_BUSY_CHANGED')
def display_check():
 # Always display actual root-owned Compose hash even if template or busy
 # differs, so owner never has to separately type a hash into chat.
 accounts();raw,_,_=root_file(FILE);print('Observed incumbent Compose SHA256: '+C.sha(raw))
 p=exact_plan();print('Proposed Compose SHA256: '+p['plan']['proposed_sha256']);print('Only mount: '+p['plan']['added_read_only_mount']);print('Runner.Worker present: '+str(p['old']['busy']).lower());print('Rootless daemon socket identity: '+':'.join(map(str,p['daemon_socket'][:2])));return p
def tty_yes(path='/dev/tty'):
 fd=os.open(path,os.O_RDWR|os.O_NOCTTY|os.O_CLOEXEC|os.O_NOFOLLOW)
 try:
  need(os.isatty(fd),'OWNER_TTY_REQUIRED')
  prompt=b'Type YES only after pausing runner admission/confirming offline quiet window. This approves disposable tests, one-time root service and exact listed mount/recreate. No execution ticket issuer.\n'
  need(os.write(fd,prompt)==len(prompt),'OWNER_TTY_WRITE')
  # Accept exactly one bounded canonical line; no seeking or unbounded read.
  answer=bytearray()
  while len(answer)<5:
   part=os.read(fd,1)
   if not part:break
   answer.extend(part)
   if part==b'\n':break
  return answer==b'YES\n'
 finally:os.close(fd)
def approve(p):
 need(not p['old']['busy'],'RUNNER_ACTIVE')
 need(tty_yes(),'OWNER_DECLINED');recheck(p)
 # Operator attestation of quiet/admission is separate from worker absence.
 return True
def native_command(label,*a,**kw):
 # The label is a fixed source-defined operation, never argv or stderr.
 progress(label,'Run bounded disposable activation check.')
 try:returncode=run(*a,ok=False,**kw)
 except (OSError,subprocess.TimeoutExpired):raise Hold(label+'_COMMAND_HOLD') from None
 need(returncode.returncode==0,label+'_COMMAND_HOLD')
 return returncode
def probe_file(path,b,gid,mode):
 fd=os.open(path,os.O_RDWR|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
 try:
  before=os.fstat(fd);need(stat.S_ISREG(before.st_mode) and before.st_nlink==1,'PROBE_FILE_TYPE')
  os.fchown(fd,0,gid);os.fchmod(fd,mode)
  need(os.write(fd,b)==len(b),'PROBE_UNIT_WRITE');os.fsync(fd)
  os.lseek(fd,0,os.SEEK_SET);got=os.read(fd,len(b)+1);a=os.fstat(fd);leaf=path.lstat()
  need(got==b and a.st_uid==0 and a.st_gid==gid and stat.S_IMODE(a.st_mode)==mode and a.st_nlink==1 and S.identity(a)[:2]==S.identity(before)[:2] and S.file_identity(a)==S.file_identity(leaf) and not os.listxattr(fd),'PROBE_FILE_READBACK')
  return S.file_identity(a),hashlib.sha256(got).hexdigest()
 finally:os.close(fd)
def probe_file_fence(path,expected,digest):
 fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
 try:
  a=os.fstat(fd);need(S.file_identity(a)==expected and stat.S_ISREG(a.st_mode) and a.st_size<=1048576 and not os.listxattr(fd),'PROBE_FILE_CHANGED')
  b=os.read(fd,a.st_size+1)
  need(len(b)==a.st_size and hashlib.sha256(b).hexdigest()==digest and S.file_identity(os.fstat(fd))==expected==S.file_identity(path.lstat()),'PROBE_FILE_CHANGED')
 finally:os.close(fd)
def native_activation():
 nonce=secrets.token_hex(16);name='dawn-fixture-activation-probe-'+nonce;p=P('/run')/name
 p.mkdir(mode=0o750);os.chown(p,0,1001);p.chmod(0o750);pin=statid(p)
 # Exact reviewed probe accessible only inside dedicated test directory.
 core=payload_bytes('native_activation_probe.py');core_sha=hashlib.sha256(core).hexdigest()
 wrapper=("import hashlib,pathlib,types,sys\np=pathlib.Path(__file__).with_name('probe.py');b=p.read_bytes();\nif hashlib.sha256(b).hexdigest()!="+repr(core_sha)+":raise SystemExit(1)\nm=types.ModuleType('probe');exec(compile(b,str(p),'exec'),m.__dict__);m.READY=True;getattr(m,sys.argv[1])(sys.argv[2])\n").encode()
 files={p/'probe.py':core,p/'entry.py':wrapper}
 udir=P('/run/systemd/system');sockunit=udir/(name+'.socket');svcunit=udir/(name+'.service')
 files[sockunit]=(f'[Socket]\nListenStream={p}/control.sock\nSocketUser=root\nSocketGroup=1001\nSocketMode=0660\nFileDescriptorName=fixture-probe\nAccept=no\nRemoveOnStop=yes\n').encode()
 files[svcunit]=(f'[Service]\nType=oneshot\nRemainAfterExit=yes\nUser=root\nGroup=root\nExecStart=/usr/bin/python3 -I -B {p}/entry.py service {p}/control.sock\nNoNewPrivileges=yes\nCapabilityBoundingSet=CAP_CHOWN\nPrivateNetwork=yes\nRestrictAddressFamilies=AF_UNIX\nProtectSystem=strict\nReadWritePaths={p}\n').encode()
 owned={};passed=False
 try:
  for path,b in files.items():
   # Only the two disposable client-visible source leaves are group readable.
   gid,mode=(1001,0o640) if path in (p/'probe.py',p/'entry.py') else (0,0o600)
   owned[path]=probe_file(path,b,gid,mode)
  for f,(i,h) in owned.items():probe_file_fence(f,i,h)
  native_command('ACTIVATION_RELOAD','/usr/bin/systemctl','daemon-reload')
  native_command('ACTIVATION_SOCKET_START','/usr/bin/systemctl','start',name+'.socket')
  q=native_command('ACTIVATION_CLIENT','/usr/sbin/runuser','-u','dawn-ci-build-web','--','/usr/bin/python3','-I','-B',str(p/'entry.py'),'client',str(p/'control.sock'))
  need(q.stdout==b'ACTUAL_CLIENT_PEER_PASS\n','ACTUAL_CLIENT_PEER')
  for _ in range(20):
   if native_command('ACTIVATION_SERVICE_STATE','/usr/bin/systemctl','show',name+'.service','-p','ActiveState','--value').stdout.strip()==b'active':break
   time.sleep(.25)
  need(native_command('ACTIVATION_SERVICE_RESULT','/usr/bin/systemctl','show',name+'.service','-p','Result','--value').stdout.strip()==b'success','ACTIVATION_RESULT')
  j=native_command('ACTIVATION_JOURNAL','/usr/bin/journalctl','-u',name+'.service','-o','cat','--no-pager','-n','20').stdout
  need(j.splitlines().count(b'ACTIVATION_FD_PEER_STALE_PATH_PASS')==1,'ACTIVATION_RECEIPT')
  passed=True
 except BaseException as exc:
  diagnosis(exc);raise
 finally:
  # Only this exact unique probe unit names. Unknown cleanup holds.
  for u in (name+'.socket',name+'.service'):system('stop',u,ok=False)
  for u in (name+'.socket',name+'.service'):
   st=system('show',u,'-p','ActiveState','--value',ok=False)
   need(st.stdout.strip() in (b'inactive',b'failed'),'PROBE_UNIT_CLEANUP')
  for f,(i,h) in reversed(list(owned.items())):
   probe_file_fence(f,i,h);f.unlink()
  native_command('ACTIVATION_CLEANUP_RELOAD','/usr/bin/systemctl','daemon-reload');need(statid(p)==pin,'PROBE_PATH_CHANGED')
  need(not list(p.iterdir()),'PROBE_PATH_NOT_EMPTY');p.rmdir()
 need(passed,'ACTIVATION_HOLD')
def rename(fd,a,b,flags):
 lib=ctypes.CDLL(None,use_errno=True);fn=lib.renameat2;fn.argtypes=[ctypes.c_int,ctypes.c_char_p,ctypes.c_int,ctypes.c_char_p,ctypes.c_uint]
 if fn(fd,a.encode(),fd,b.encode(),flags)!=0:raise OSError(ctypes.get_errno(),'atomic rename')
 os.fsync(fd)
def compose_exchange(p):
 # Exact current source and container re-fenced after native tests and owner
 # approval. Same directory atomic exchange preserves actual old inode.
 recheck(p);fd=S.safe_path(FILE.parent);name=FILE.name;tmp='.fixture-next-'+secrets.token_hex(16);backup='compose.allocator-prior-'+p['plan']['current_sha256'][:16]
 try:
  need(S.identity(os.fstat(fd))==p['parent'],'COMPOSE_PARENT')
  f=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=fd)
  try:
   need(os.write(f,p['new'])==len(p['new']),'COMPOSE_WRITE');os.fchmod(f,p['meta'][4]);os.fsync(f);newpin=S.file_identity(os.fstat(f))
  finally:os.close(f)
  need(S.read_leaf(fd,name,1048576)==p['raw'] and S.file_identity(os.stat(name,dir_fd=fd,follow_symlinks=False))==p['meta'] and S.read_leaf(fd,tmp,1048576)==p['new'],'COMPOSE_CAS')
  # RENAME_EXCHANGE=2: actual displaced old file remains available.
  displaced=tmp
  try:
   rename(fd,tmp,name,2)
   need(S.read_leaf(fd,tmp,1048576)==p['raw'] and S.identity(os.stat(tmp,dir_fd=fd,follow_symlinks=False))==p['meta'][:5] and S.read_leaf(fd,name,1048576)==p['new'] and S.identity(os.stat(name,dir_fd=fd,follow_symlinks=False))==newpin[:5],'COMPOSE_EXCHANGE_READBACK')
   rename(fd,tmp,backup,1);displaced=backup # RENAME_NOREPLACE
   return {'backup':backup,'newpin':S.file_identity(os.stat(name,dir_fd=fd,follow_symlinks=False)),'oldpin':S.file_identity(os.stat(backup,dir_fd=fd,follow_symlinks=False))}
  except BaseException:
   try:
    # rename+fsync may fail after actual exchange or backup rename. Check
    # actual old/new custody rather than infer operation from exception.
    current=S.read_leaf(fd,name,1048576);ci=S.identity(os.stat(name,dir_fd=fd,follow_symlinks=False))
    if current==p['raw'] and ci==p['meta'][:5]:
     pass # original still selected; no service/runner mutation needed
    else:
     need(current==p['new'] and ci==newpin[:5],'COMPOSE_UNCERTAIN')
     candidates=[]
     for leaf in (tmp,backup):
      try:
       if S.read_leaf(fd,leaf,1048576)==p['raw'] and S.identity(os.stat(leaf,dir_fd=fd,follow_symlinks=False))==p['meta'][:5]:candidates.append(leaf)
      except FileNotFoundError:pass
     need(len(candidates)==1,'COMPOSE_UNCERTAIN')
     rename(fd,candidates[0],name,2);need(S.read_leaf(fd,name,1048576)==p['raw'],'COMPOSE_UNCERTAIN')
   except BaseException:raise UncertainCompose('COMPOSE_UNCERTAIN_KEEP_SOCKET') from None
   raise
 finally:os.close(fd)
def restore_compose(p,x):
 fd=S.safe_path(FILE.parent)
 try:
  need(S.identity(os.fstat(fd))==p['parent'] and S.read_leaf(fd,FILE.name,1048576)==p['new'] and S.file_identity(os.stat(FILE.name,dir_fd=fd,follow_symlinks=False))==x['newpin'] and S.read_leaf(fd,x['backup'],1048576)==p['raw'] and S.file_identity(os.stat(x['backup'],dir_fd=fd,follow_symlinks=False))==x['oldpin'],'ROLLBACK_CAS')
  rename(fd,x['backup'],FILE.name,2);need(S.read_leaf(fd,FILE.name,1048576)==p['raw'],'ROLLBACK_READBACK')
 finally:os.close(fd)
def install(tx):
 # New paths only; all ancestors opened nofollow and root-owned. No old
 # manual scratch path touches. Exact package already embedded/pinned.
 roots={}
 def parent(path):
  fd=S.safe_path(P(path).parent);roots.setdefault('parents',[]).append(fd);return fd,S.identity(os.fstat(fd))
 def new(path,mode,gid):
  q=P(path);fd,pin=parent(path);return tx.new_dir(fd,pin,q.name,mode,gid)
 lease,lp=new(A.SCRATCH,0o710,1002);ledger,sp=new(A.STATE,0o700,0);pol,pp=new('/etc/dawn-edge-fixture-allocator',0o700,0)
 tickets,tp=tx.new_dir(pol,pp,'tickets',0o700,0);binary,bp=new('/opt/dawn-edge-fixture-allocator',0o755,0);runtime,rp=new(RUNDIR,0o750,1001)
 uf,up=parent('/etc/systemd/system/'+UNIT+'.service');tf,tpp=parent('/etc/tmpfiles.d/'+UNIT+'.conf')
 for src,name,fd,pin,mode in [('allocator.py','allocator.py',binary,bp,0o644),('service_runtime.py','service_runtime.py',binary,bp,0o644),('client_runtime.py','client_runtime.py',binary,bp,0o644),('allocator.service',UNIT+'.service',uf,up,0o644),('allocator.socket',UNIT+'.socket',uf,up,0o644),('allocator.tmpfiles',UNIT+'.conf',tf,tpp,0o644)]:
  b=payload_bytes(src);tx.put(fd,pin,name,b,hashlib.sha256(b).hexdigest(),mode)
 b=A.canonical({'schema':'edge-fixture-routine-policy-v1','lease_root':list(lp),'ledger':list(sp),'tickets':list(tp),'runner_peer':[1001,1001],'child_owner':[1002,1002],'routine_only':True})
 tx.put(pol,pp,'policy.json',b,hashlib.sha256(b).hexdigest(),0o600)
 return roots
def recreate():
 compose('up','-d','--no-deps','--pull','never','--force-recreate','runner',timeout=120)
def basic_lease(new):
 source=payload_bytes('client_runtime.py')
 p=docker('exec','-i','--user','1001:1001',new['cid'],'/usr/bin/python3','-I','-B','-',stdin=source,timeout=30)
 v=json.loads(p.stdout);need(v.get('status')=='ok' and v['lease']['status']=='allocated' and v['lease']['execution_authorized'] is False,'ACTUAL_ROUTINE_LEASE')
def verify_tx(tx):
 for fd,pin,name,installed,digest in tx.files:
  S.fence_dir(fd,pin);need(installed is not None and S.file_identity(os.stat(name,dir_fd=fd,follow_symlinks=False))==installed and hashlib.sha256(S.read_leaf(fd,name,4*1024*1024)).hexdigest()==digest and S.file_identity(os.stat(name,dir_fd=fd,follow_symlinks=False))==installed,'STAGED_FILE_CHANGED')
def apply(p):
 progress('OWNER_CONFIRMATION','Require exact quiet-window consent before changing runner.','No active worker and matching incumbent are rechecked.')
 need(approve(p),'OWNER_CONFIRMATION')
 progress('NATIVE_CUSTODY','Prove disposable builder access and protected root denial before installing.','Exact cached image only; no network or production state.')
 N.READY=True;N.probe(p['daemon_socket'])
 progress('NATIVE_ACTIVATION','Check actual systemd listener and peer using disposable test units.','Check stale listener identity and remove only known test files.')
 native_activation();recheck(p)
 tx=S.Transaction();roots=None;x=None;runner_changed=False;enabled=False;started=False;complete=False
 try:
  progress('STAGE_SERVICE','Install exact new root-owned allocator paths.','Verify each installed byte and metadata before starting socket.')
  roots=install(tx);verify_tx(tx);system('daemon-reload');started=True;system('start',UNIT+'.socket')
  progress('RUNNER_MOUNT','Atomically add only the narrow read-only socket directory.','Retain the previous exact configuration for rollback.')
  x=compose_exchange(p);cur=container(False);need(not cur['busy'] and cur['cid']==p['old']['cid'] and cur['image']==p['old']['image'],'RUNNER_BUSY_BEFORE_RECREATE');progress('RUNNER_RECREATE','Recreate only the owner-approved idle runner.','No image pull or privilege change.');recreate();runner_changed=True;new=container(True);need(not new['busy'] and new['image']==p['old']['image'],'NEW_RUNNER_ACTIVE_OR_CHANGED');progress('OFFLINE_LEASE','Prove a routine lease from actual runner.','Lease cannot authorize native execution or deployment.');basic_lease(new)
  progress('ENABLE_SOCKET','Enable socket only after successful native and runner checks.','Read back active and enabled states.');verify_tx(tx);enabled=True;system('enable',UNIT+'.socket');need(system('is-enabled',UNIT+'.socket').stdout.strip()==b'enabled' and system('is-active',UNIT+'.socket').stdout.strip()==b'active','SOCKET_ENABLE_READBACK');complete=True;print('PASS routine offline lease from actual runner; protected execution admission remains disabled.')
 except UncertainCompose as exc:
  diagnosis(exc);progress('ROLLBACK_UNKNOWN','Preserve known socket and configuration; owner review required.')
  # Configuration may reference new socket. Do not remove service or files.
  raise
 except BaseException as exc:
  diagnosis(exc);progress('ROLLBACK_STARTED','Restore only exact owned changes; retain unknown state.')
  # If runner replacement touched incumbent, only restore exact known
  # proposed config while owner-confirmed quiet window remains observable.
  if x is not None:
   try:
    try:cur=container(True,allow_stopped=True)
    except Hold:cur=container(False,allow_stopped=True)
    need(not cur['busy'] and cur['image']==p['old']['image'],'ROLLBACK_RUNNER_BUSY')
    restore_compose(p,x)
    if cur['cid']!=p['old']['cid'] or not cur['running']:recreate()
    current=container(False);need(not current['busy'] and current['image']==p['old']['image'],'ROLLBACK_RUNNER_READBACK')
   except BaseException:raise Hold('ROLLBACK_REQUIRES_OWNER_REVIEW_KEEP_SOCKET') from None
  if enabled:
   disabled=system('disable',UNIT+'.socket',ok=False)
   need(disabled.returncode==0,'ROLLBACK_DISABLE_HOLD_KEEP_SOCKET')
   observed=system('is-enabled',UNIT+'.socket',ok=False)
   need(observed.returncode==1 and observed.stdout.strip()==b'disabled','ROLLBACK_DISABLE_READBACK_HOLD_KEEP_SOCKET')
  if started:
   system('stop',UNIT+'.socket',UNIT+'.service',ok=False)
   for u in (UNIT+'.socket',UNIT+'.service'):need(system('show',u,'-p','ActiveState','--value',ok=False).stdout.strip() in (b'inactive',b'failed'),'ROLLBACK_SERVICE_HOLD')
  tx.rollback();system('daemon-reload');progress('ROLLBACK_ATTEMPT_FINISHED','Exact owned rollback attempted; unknown or nonempty state may remain. Original failure remains.');raise
 finally:
  tx.close()
  if roots:
   for fd in roots['parents']:os.close(fd)
def parse_args(argv=None):
 parser=argparse.ArgumentParser();g=parser.add_mutually_exclusive_group();g.add_argument('--check',action='store_true');g.add_argument('--apply',action='store_true');v=parser.add_mutually_exclusive_group();v.add_argument('--verbose',action='store_true');v.add_argument('--debug',action='store_true');return parser.parse_args(argv)
def main():
 global LEVEL
 args=parse_args();LEVEL=2 if args.debug else 1 if args.verbose else 0
 progress('PREFLIGHT','Verify embedded source and exact local incumbent.','No external download or unreviewed host access.')
 # Embedded launcher extracts exact pinned bytes into new root-private directory.
 fd=S.safe_path(ROOT)
 try:
  pin=S.identity(os.fstat(fd));need(pin[2:]==(0,0,0o700),'PAYLOAD_DIRECTORY')
  manifest=S.read_leaf(fd,'PAYLOAD.SHA256SUMS',65536);rows={}
  for line in manifest.decode('ascii').splitlines():
   digest,name=line.split('  ',1);need(re.fullmatch('[a-f0-9]{64}',digest) and re.fullmatch('[A-Za-z0-9_.-]+',name) and name not in rows,'PAYLOAD_MANIFEST');rows[name]=digest
  for name,digest in rows.items():
   raw=S.read_leaf(fd,name,4*1024*1024);need(hashlib.sha256(raw).hexdigest()==digest,'PAYLOAD_DIGEST');PAYLOAD[name]=raw
 finally:os.close(fd)
 empty=ROOT/'docker-empty';empty.mkdir(mode=0o700);need(not list(empty.iterdir()),'DOCKER_CONFIG_NOT_EMPTY');N.ENV['DOCKER_CONFIG']=str(empty)
 p=display_check()
 if not args.apply:
  print('CHECK ONLY: no native test or host changes. Use --apply only in owner-approved quiet window.');return
 # Root-owned exclusive commissioning lock; distinct from runner/daemon.
 fd=os.open('/run/lock/dawn-fixture-commission.lock',os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
 try:
  a=os.fstat(fd);need(stat.S_ISREG(a.st_mode) and a.st_uid==a.st_gid==0 and a.st_nlink==1 and stat.S_IMODE(a.st_mode)==0o600,'COMMISSION_LOCK')
  fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB);recheck(p);apply(p)
 finally:os.close(fd)
if __name__=='__main__':
 try:main()
 except (Hold,A.Hold,S.Hold,C.Hold,N.Hold) as e:
  diagnosis(e);raise SystemExit('Fixture commissioning HOLD ['+(FAILURE_STAGE or STAGE)+']: '+(FAILURE_REASON or failure_reason(e))+(' / rollback: '+failure_reason(e) if FIRST_FAILURE is not e else ''))
 except Exception as e:
  diagnosis(e);raise SystemExit('Fixture commissioning HOLD ['+(FAILURE_STAGE or STAGE)+']: '+(FAILURE_REASON or failure_reason(e))+(' / rollback: '+failure_reason(e) if FIRST_FAILURE is not e else ''))
