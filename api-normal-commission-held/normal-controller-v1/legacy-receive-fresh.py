"""Held explicit 054.1 read-only target receipt; existing 044.1 path unchanged."""
import hashlib,json,os,pathlib,re,stat,subprocess,sys,time,types
P=pathlib.Path
READY=True
BASE_CHECK_SHA='5a58d4303b743dde88211e21c6e36a9688498d26de210f804eb85f7730edfa46'
LEVEL=0
CURRENT_STAGE='ENTRY'
STAGES=frozenset({'ENTRY','FIXED_PACKAGE_CUSTODY','PAUSED_SOURCE_AND_LOCKS','EDGE_ABI1_AND_RETAINED_PAIR','OWNER_VAULT_AND_SIGNED_INCUMBENT','CACHED_054_TARGET_AND_MOUNT_PLAN','FINAL_READBACK'})
def stage(name):
 global CURRENT_STAGE
 need(name in STAGES);CURRENT_STAGE=name
 print('API_FRESH_RECEIVE_STAGE '+name,flush=True)
PACKAGE='6550599af88e12e28cb19f063c3f815b129169bf0b2235a16684aed6b82db845'
MEMBERS={'capacity_profile.py':'8f79734136e428611dea7e92f0b5998d43135281b45fe0699a0f5356fbc8c983','receive_target.py':'0c32d9279d9ffa021cf8ba975cb1056fd9c32d13aebbfb31458183432e8be6bb','first_target.py':'3f913c447f37a8391adf4220a73eea62f2211ae488f3b406c1c8af9c8ac36069','receipt.json':'7a47d52e704716c397eb03098c9ec407e2442dec8fd0fa1dfd72eb7e88c16e1c'}
def need(ok):
 if not ok:raise RuntimeError('HOLD_API_FRESH_RECEIVE')
def sha(b):return hashlib.sha256(b).hexdigest()
def load(name,path,b):
 need(name not in sys.modules);m=types.ModuleType(name);m.__file__=str(path);sys.modules[name]=m;exec(compile(b,str(path),'exec'),m.__dict__);return m
SOURCE_CARRIER='sha256:8a5ef8e0b3d25b9455c598596195a390d2b66c54247109f58107fcecb1ca7ecd'
SOURCE_CONFIG='sha256:529617e5c5511c687f8661fc5717a6de7d08c5c642feab08f4f506e741e55c8a'
SOURCE_ARCHIVE='329ac1dba15df9b516c587b086732433a4ab080c4bdb678b10fc5b57842307b6'
SOURCE_MANIFEST='dd1091f5aa37da2d75746cba9d79e5fe659d8793dea293e5932f9bf2fdc164b3'
SOURCE_ORDER=(53149706378,1)
SOURCE_BODY='4bca23d93ad3017210ded68814c7d560e393b90c7e0f8648cd77223ef492f98d'
SOURCE_RICH='0a48f2ae21467b7f629b7a3ff737d8f41d445f8a7fbfa7bbba3758a9865c0de5'
# Exact signed rich digest above binds control revision e46e702b6f639bbfd76948d69927f213cb2311eb74579620d79c8ca7d27a51a7.
EDGE_ROOT=P('/opt/dawn-edge-production');EDGE_DATA=P('/var/lib/dawn-edge-production')
def fresh_edge_identity(adapter):
 # Marker and high-water readback (no bytes from secrets); actual pair
 # reader independently verifies immutable Ed25519 source + V3 runtime.
 def read(p):return adapter.read(p,262144)
 try:
  read(EDGE_DATA/'normal-source-intent.json');need(False)
 except FileNotFoundError:pass
 try:manifest=read(EDGE_ROOT/'source-manifest.json');marker=read(EDGE_DATA/'normal-source-current.json');water=read(EDGE_DATA/'normal-source-water.json')
 except FileNotFoundError:raise RuntimeError('HOLD_EDGE_ABI1_SOURCE_REQUIRED') from None
 m=adapter.strict(manifest);c=adapter.strict(marker);w=adapter.strict(water)
 need(adapter.raw(m)==manifest and adapter.raw(c)==marker and adapter.raw(w)==water and m['schema']=='edge-installed-updater-v1' and c['schema']=='edge-normal-source-current-v1' and c['manifest_sha256']==sha(manifest) and c['carrier']==m['source_carrier'] and re.fullmatch(r'(?!0+$)[a-f0-9]{64}',m['archive_sha256']) and w['schema']=='edge-normal-source-water-v1')
 def order(v):need(type(v) is list and len(v)==2 and all(type(x) is int and 0<x<=2**53-1 for x in v));return tuple(v)
 need(order(w['order'])>=order(c['source_order'])==SOURCE_ORDER)
 # Exact first source commission target; signature and pair are reverified
 # by the retained Edge child before any compatible receipt is admitted.
 need(sha(manifest)==SOURCE_MANIFEST and m['source_carrier']==SOURCE_CARRIER and m['archive_sha256']==SOURCE_ARCHIVE and c.get('carrier_config')==SOURCE_CONFIG and c.get('carrier_sha256')==SOURCE_BODY and c.get('rich_sha256')==SOURCE_RICH)
 return manifest,marker,water
def fresh_check(base,roll,legacy,adapter,authority_module,builder_module,root,local,adopter,anchor,broker,first,receipt,run,clock,package_guard):
 need(adopter.READY is False and roll.READY is True and roll.PACKAGE==adopter.PACKAGE==PACKAGE)
 with adapter.held_app_locks() as (fds,fence):
  def lock():fence(tuple(map(str,adapter.LOCKS)))
  def custody():
   lock();adopter.paused(local);package_guard();lock()
  stage('PAUSED_SOURCE_AND_LOCKS');custody();before=local.read(adopter.STATE);old=local.read(adopter.CURRENT)
  def source_stable():
   custody();need(local.read(adopter.STATE)==before and local.read(adopter.CURRENT)==old and not local.exists(adopter.INTENT) and not local.exists(adopter.COMMITTED));lock()
  need(sha(old)==adopter.OLD);local.safe_state(before);source_stable()
  stage('EDGE_ABI1_AND_RETAINED_PAIR');edge=fresh_edge_identity(adapter);expected=base.source_proof(edge);expected_pair=[None]
  pair=base.pair_read(adapter,root,fds,fence,run,expected);expected_pair[0]=base.pair_identity(pair,adapter.raw);source_stable()
  safe,sa,sb=base.readonly_adapters(adapter,authority_module,builder_module,root,run,expected,expected_pair)
  stage('OWNER_VAULT_AND_SIGNED_INCUMBENT');pin=broker.observe();authority=sa.Authority(fence,anchor.scope(),pin);ops=safe.LocalOps(fds,fence,authority);builder=sb.Builder(ops,authority,legacy)
  def observe():
   source_stable();need(fresh_edge_identity(adapter)==edge);s=ops.read();need(adapter.raw(s)==adapter.raw(adapter.strict(before)))
   active=builder.retained(s['active'],s,active=True);retained=builder.retained(s['previous'],s);need(active is not None and retained is not None)
   builder.verify_active(active);av,rows,aj=authority.signed(active);rv,rrows,rj=authority.signed(retained)
   need(aj==(True,True) and rj==(False,False) and first.R.order([av['run'],av['attempt']])<=first.R.order(s['order']))
   need(authority.broker_capability(active) is False)
   vector=ops.pair()[0];need(vector['api']==s['active'])
   snap=ops.broker_snapshot();broker.custody_fence(pin,authority.broker_host_custody());broker.custody_fence(pin,broker.observe())
   def mounts(p):
    rows=authority.broker_stage_mounts(p)
    # Normalize only Docker mount-row order as in current V9 pair proof.
    return {role:sorted(v,key=lambda row:row['Destination']) for role,v in rows.items()}
   result={'state':s,'active':active,'retained':retained,'source':dict(manifest_sha256=expected['manifest_sha256'],marker_sha256=expected['marker_sha256'],water_sha256=expected['water_sha256'],pair_sha256=sha(expected_pair[0]),package_sha256=PACKAGE),'custody':pin,'snapshot':snap,'active_mounts':mounts(active),'retained_mounts':mounts(retained),'selected':vector['api'],'active_jobs':[True,True],'active_capability':False}
   source_stable();need(fresh_edge_identity(adapter)==edge and broker.observe()==pin);lock()
   return result
  stage('CACHED_054_TARGET_AND_MOUNT_PLAN')
  try:
   packet=first.prepare(receipt,observe,authority.inspect,lambda b,s:authority_module.verify_key(authority_module.API_POLICY['key'],b,s),lock,clock)
  except (subprocess.CalledProcessError,FileNotFoundError):raise RuntimeError('HOLD_TARGET_CACHE_OR_RUNTIME_UNPROVED') from None
  stage('FINAL_READBACK');source_stable();need(fresh_edge_identity(adapter)==edge and broker.observe()==pin)
  need(base.pair_identity(ops.pair(),adapter.raw)==expected_pair[0]);source_stable()
  # No raw metadata, mount, keys or source bytes in output. Receipt hash binds
  # independently authenticated packet. No durable marker is created by check.
  t=packet['target'];return {'schema':'api-fresh-compatible-receive-summary-v1','status':'PASS_API_FRESH_COMPATIBLE_RECEIVE','target_version':t['release']['version'],'target_revision':t['release']['revision'],'target_carrier_ref':t['release']['carrier_ref'],'target_order':t['release']['order'],'target_receipt_sha256':t['receipt_sha256'],'profile_sha256':t['profile_sha256'],'binding_sha256':first.sha(packet),'edge_source_manifest_sha256':expected['manifest_sha256'],'controller_compatible':True,'current_pair_verified':True,'owner_vault_custody_verified':True,'both_slots_adopted':False,'publication_authorized':False,'activation_authorized':False,'drone0_activation_authorized':False,'source_controller_applied':False,'timer_started':False}
def self_read(base,path,expected,digest):
 need(type(expected) is bytes and sha(expected)==digest and base.trusted_root_file(path)==expected)
def run_verified(root,runner):
 stage('FIXED_PACKAGE_CUSTODY')
 # Exact existing temporary package root (validated by existing checker).
 folder=root/'fresh-receive';need(root.parent==P('/root') and root.name.startswith('.dawn-route-app.') and root.resolve(strict=True)==root and stat.S_IMODE(root.lstat().st_mode)==0o700 and root.lstat().st_uid==0)
 # Bootstrap fixed exact base checker bytes from existing unpacker verified
 # hash; use no importlib or ambient pyc. Its trusted read verifies custody.
 path=root/'api-receive-check.py';before=path.lstat();need(stat.S_ISREG(before.st_mode) and before.st_uid==before.st_gid==0 and before.st_nlink==1 and not before.st_mode&0o022 and 0<before.st_size<=65536)
 with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:
  b=f.read(65537);now=os.fstat(f.fileno())
  ident=lambda x:(x.st_dev,x.st_ino,x.st_size,x.st_mode,x.st_uid,x.st_gid,x.st_mtime_ns,x.st_ctime_ns,x.st_nlink)
  need(len(b)==before.st_size and ident(before)==ident(now)==ident(path.lstat()) and sha(b)==BASE_CHECK_SHA)
 base=load('api_original_receive_checker',path,b);need(base.trusted_root_file(path)==b and base.RECEIVE_READY is True)
 self_read(base,folder/'check.py',SELF_RAW,SELF_SHA)
 need(folder.resolve(strict=True)==folder and stat.S_IMODE(folder.lstat().st_mode)==0o700 and folder.lstat().st_uid==0 and {x.name for x in folder.iterdir()}==set(MEMBERS)|{'check.py'})
 files={name:base.trusted_root_file(folder/name) for name in MEMBERS};need(all(sha(files[name])==MEMBERS[name] for name in MEMBERS))
 a_path=root/'api-source-adopt.py';a_data=base.trusted_root_file(a_path);need(sha(a_data)==base.ADOPTER_PIN);adopter=load('api_fresh_receive_adopter',a_path,a_data);need(adopter.READY is False)
 original=adopter.original(root/'adopt-controller.py');local=original.Local();local.safe_state=original.safe_state
 package=root/'candidate';original_package=adopter.package(local,package);roll,roll_raw=adopter.load_roll(local,root/'candidate-roll.py');legacy,adapter,authority_module,builder_module,_=roll.load_package(package)
 # Exact original modules loaded via V9 manifest, then new pure modules from
 # separately fixed root-private overlay; historical A and B untouched.
 for name in ('capacity_profile','receive_target','first_target'):load(name,folder/(name+'.py'),files[name+'.py'])
 def guard():
  self_read(base,folder/'check.py',SELF_RAW,SELF_SHA)
  need(base.trusted_root_file(path)==b and base.trusted_root_file(a_path)==a_data and base.trusted_root_file(root/'candidate-roll.py')==roll_raw and adopter.package(local,package)==original_package)
  need({x.name for x in folder.iterdir()}==set(MEMBERS)|{'check.py'} and all(base.trusted_root_file(folder/k)==v for k,v in files.items()))
 return fresh_check(base,roll,legacy,adapter,authority_module,builder_module,package,local,adopter,sys.modules['release_anchor'],sys.modules['broker_mounts'],sys.modules['first_target'],files['receipt.json'],runner,lambda:int(time.time()),guard)
def main():
 global LEVEL
 need(READY is True and 'SELF_RAW' in globals() and 'SELF_SHA' in globals() and sha(SELF_RAW)==SELF_SHA and os.geteuid()==0 and sys.argv[1:] in ([],['--verbose'],['--debug']))
 LEVEL=2 if sys.argv[1:]==['--debug'] else 1 if sys.argv[1:]==['--verbose'] else 0
 os.umask(0o077);os.environ.clear();os.environ.update(PATH='/usr/sbin:/usr/bin:/sbin:/bin',HOME='/root',LANG='C.UTF-8')
 print('API_FRESH_RECEIVE_CHECK: exact 054.1 cached target and installed source; no pull or apply',flush=True)
 receipt=run_verified(P(__file__).absolute().parent.parent,subprocess.run)
 print(json.dumps(receipt,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False),flush=True)
def diagnostic(failure,level):
 category=str(failure) if type(failure) is RuntimeError and str(failure) in ('HOLD_TARGET_CACHE_OR_RUNTIME_UNPROVED','HOLD_API_FRESH_RECEIVE') else 'HOLD_API_FRESH_COMPATIBLE_RECEIVE'
 classes=(RuntimeError,ValueError,TypeError,KeyError,FileNotFoundError,OSError,subprocess.CalledProcessError)
 kind=type(failure).__name__ if type(failure) in classes else 'Exception'
 return category+'; stage='+CURRENT_STAGE+'; no pull, apply, role or timer action', 'DEBUG API_FRESH_RECEIVE '+kind if level==2 else None
if __name__=='__main__':
 try:main()
 except Exception as failure:
  message,debug=diagnostic(failure,LEVEL)
  if debug:print(debug,flush=True)
  raise SystemExit(message) from None
