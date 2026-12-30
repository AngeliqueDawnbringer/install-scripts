#!/usr/bin/env python3
"""Read-only exact owner-local first v3 failure diagnosis; no private data output."""
import contextlib,hashlib,os,pathlib,re,stat,sys,traceback,types
P=pathlib.Path
ROOT=P('/opt/dawn-edge-production')
DATA=P('/var/lib/dawn-edge-production')
CONFIG=P('/etc/dawn-edge')
PIN='1b3fe29662f1d4f154b9b86c391dd7abf5437e7d1b002074312d215b371519c0'
MANIFEST='9bf9c7bd5ac965894d40fed6ccc3b3bb7a50121390182f6174805c60420675b0'
OLD='sha256:4ae4ebd633b6eba146673062d48fd8cb763d891684f1d7884c90c47a2c33a58c'
NEW='sha256:c491687b1fc6c244e149e7c5ee630edb6497110dbe089e4df7777384b3866c37'
INV='6aaec0fc363eca0d8ccd899075c22cfe'
ORDER=[52661450323,1]
LOCKS=(P('/run/dawn-patch.lock'),P('/run/dawn-new.lock'),P('/run/dawn-api-bootstrap.lock'),P('/run/dawn-api-admin.lock'),P('/var/lib/techshift-web-production/update.lock'),CONFIG/'install.lock')
FILES={'update.py','install-edge.py','install_integration.py','route_local.py','route_local_v3.py','route_runtime.py','route_store.py','route_generation_v3.py','route_scope_migration.py','route_handoff.py','route_core_v3.py','api_route_authority_v3.py','api_route_contract.py','route_mount_contract_v3.py','fifth_scope.py','controller.py','runtime.py','release.py','sites.py','update_contract.py','edge-first-v3-check.py'}
CLASSES={'Hold','RuntimeError','ValueError','TypeError','KeyError','OSError','PermissionError','FileNotFoundError','BlockingIOError','CalledProcessError','TimeoutExpired','AssertionError'}
PHASES=('SOURCE','LOCAL_READERS','LOCKS','SOURCE_LINEAGE','OWNER_STATE','CANDIDATE_META','OLD_HEALTH','CANDIDATE_READBACK','OLD_ROLLBACK_READY','SCOPE_RECORD','SCOPE_OLD','SCOPE_CANDIDATE','SCOPE_GENERATIONS','FINAL')
def need(x):
 if not x:raise ValueError('fixed diagnostic scope')
def sha(b):return hashlib.sha256(b).hexdigest()
def exact_read(path,limit):
 need(path.is_absolute() and path.resolve(strict=True)==path)
 for parent in path.parents:
  st=parent.lstat();need(stat.S_ISDIR(st.st_mode) and st.st_uid==0 and not st.st_mode&0o022 and not parent.is_symlink())
 a=path.lstat();need(stat.S_ISREG(a.st_mode) and a.st_uid==0 and a.st_nlink==1 and not a.st_mode&0o022 and 0<a.st_size<=limit and not path.is_symlink())
 ident=lambda q:(q.st_dev,q.st_ino,q.st_size,q.st_mode,q.st_uid,q.st_gid,q.st_mtime_ns,q.st_ctime_ns,q.st_nlink)
 with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:
  b=os.fstat(f.fileno());raw=f.read(limit+1);c=os.fstat(f.fileno())
 need(ident(a)==ident(b)==ident(c)==ident(path.lstat()) and len(raw)==a.st_size)
 return raw
def checked_docker(command):
 def run(*a,**kw):
  need(all(type(v) is str for v in a));x=tuple(a)
  allowed=(len(x)>=2 and x[:2] in (('container','inspect'),('image','inspect'),('volume','inspect'),('container','ls'),('image','ls'),('compose','version'))) or (len(x)>=1 and x[0] in ('info','port')) 
  # Actual old gateway mount stat includes final exact path argument.
  if len(x)==8 and x[:3]==('exec','--user','33:33') and re.fullmatch(r'[a-f0-9]{64}',x[3]) and x[4:7]==('/usr/bin/stat','-Lc','%d %i %a %u %g') and x[7]=='/run/edge-routes':allowed=True
  need(allowed);return command(*a,**kw)
 return run
def failure(phase,e):
 need(phase in PHASES)
 cls=type(e).__name__;cls=cls if cls in CLASSES else 'OTHER'
 frames=[x for x in traceback.extract_tb(e.__traceback__) if P(x.filename).name in FILES and (P(x.filename).parent==ROOT or P(x.filename).parent==ROOT/'edge' or P(x.filename).name=='edge-first-v3-check.py')]
 loc='NONE'
 if frames:
  f=frames[-1];name=f.name if re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,80}',f.name) else 'OTHER';loc=f'{P(f.filename).name}:{f.lineno}:{name}'
 return f'{phase} HOLD {cls} {loc}'
def run():
 need(os.geteuid()==0 and len(sys.argv)==1)
 os.umask(0o077);os.environ.clear();os.environ.update({'PATH':'/usr/bin:/bin:/usr/sbin:/sbin','HOME':'/root','LANG':'C.UTF-8'})
 phase='SOURCE';lines=[]
 def check_phase(name,fn,*,required=False):
  need(name in PHASES)
  try:
   result=fn();lines.append(name+' PASS');return result
  except Exception as e:
   lines.append(failure(name,e))
   if required:raise
   return None
 try:
  updater=ROOT/'update.py';raw=exact_read(updater,1048576);manifest_raw=exact_read(ROOT/'source-manifest.json',262144)
  need(sha(raw)==PIN and sha(manifest_raw)==MANIFEST)
  m=types.ModuleType('edge_exact_diagnostic_updater');m.__file__=str(updater);need(m.__name__ not in sys.modules);sys.modules[m.__name__]=m;exec(compile(raw,str(updater),'exec'),m.__dict__)
  need(exact_read(updater,1048576)==raw)
  legacy,module,manifest=m.load_legacy();need(m.canonical(manifest)==manifest_raw and manifest['source_carrier']==NEW)
  m.docker=checked_docker(m.docker)
  original_run=legacy.run;legacy.docker=checked_docker(lambda *a,**kw:original_run('docker',*a,**kw))
  def read_run(*a,**kw):
   if a and a[0] in ('docker','/usr/bin/docker'):return legacy.docker(*a[1:],**kw)
   need(a and a[0] in ('/usr/bin/openssl','openssl','/usr/bin/systemctl') and (a[0]!='/usr/bin/systemctl' or len(a)>1 and a[1]=='show'))
   return original_run(*a,**kw)
  legacy.run=read_run;lines.append('SOURCE PASS');phase='LOCAL_READERS'
  legacy.safe(DATA,True,private=True);legacy.safe(CONFIG,True,private=True);legacy.auth_config(module);m.local_daemon(legacy);lines.append('LOCAL_READERS PASS')
  phase='LOCKS'
  with contextlib.ExitStack() as st:
   for q in LOCKS:st.enter_context(m.status_lock(legacy,q))
   lines.append('LOCKS PASS');phase='SOURCE_LINEAGE'
   need(m.verify_installed_source(legacy,module,manifest) is True);route=m.route_sources(legacy,manifest);lines.append('SOURCE_LINEAGE PASS')
   phase='OWNER_STATE';journal=m.Journal(DATA/'state.json',legacy.read);state=journal.load();old=state['active'];state_raw=m.canonical(state)
   need(state['phase']=='stable' and state['hold'] is True and state['pending'] is None and state['order']==ORDER and old['carrier']==OLD and not (DATA/'provisional.json').exists())
   def fence():
    need(exact_read(updater,1048576)==raw and exact_read(ROOT/'source-manifest.json',262144)==manifest_raw and legacy.read(DATA/'state.json',262144,private=True)==state_raw)
   fence();lines.append('OWNER_STATE PASS');phase='CANDIDATE_META'
   recpath=DATA/('record-'+INV+'.json');recraw=legacy.read(recpath,262144,private=True);rec=m.strict(recraw);need(recraw==m.canonical(rec));c=m.record(rec['record'])
   need(c['invocation']==INV and c['carrier']==NEW and list(m.order(c))==ORDER and c['container']!=old['container'])
   ops=m.LocalOps(legacy,module,lock_check=fence);ops.command=m.docker;ops._active=old;ops.strict_mode=legacy.integration_module().mode_read(legacy)=='strict';need(ops.meta(c)==rec and ops.record_scope(old)==2 and ops.record_scope(c)==3)
   lines.append('CANDIDATE_META PASS')
   check_phase('OLD_HEALTH',lambda:need(ops.active_healthy(old)==old))
   check_phase('CANDIDATE_READBACK',lambda:need(ops.candidate_stopped(c)==c))
   check_phase('OLD_ROLLBACK_READY',lambda:need(ops.rollback_ready(old) is True))
   phase='SCOPE_RECORD'
   with ops._scope_context(old,c) as migration:
    scope=migration.read();need(scope['phase']=='rolled-back' and scope['binding']==migration.ops.binding());migration.old_unchanged(scope);lines.append('SCOPE_RECORD PASS')
    check_phase('SCOPE_OLD',lambda:migration.ops.verify_old(scope['binding'],scope['old_vector'],scope['new_vector']['api']))
    check_phase('SCOPE_CANDIDATE',lambda:migration.ops.verify_candidate(scope['binding'],scope['new_vector']))
    def generations():
     scope_module=sys.modules['route_scope_migration'];need(migration.new()==scope_module.initial_v3(scope));migration.g.verify(scope['old_vector']);migration.g.verify(scope['new_vector']);need(migration.g.pointer((scope['old_vector'],))==scope['old_vector']);migration.old_unchanged(scope)
    check_phase('SCOPE_GENERATIONS',generations)
   phase='FINAL';fence();need(legacy.read(recpath,262144,private=True)==recraw);lines.append('FINAL PASS')
 except Exception as e:lines.append(failure(phase,e))
 for line in lines:print(line)
 return 1 if any(' HOLD ' in line for line in lines) else 0
if __name__=='__main__':raise SystemExit(run())
