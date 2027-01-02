#!/usr/bin/env python3
"""Held read-only API compatible-receive receipt; never applies controller.
Existing reviewed #109 package remains unmodified; no registry pull or writes.
"""
import contextlib,copy,hashlib,json,os,pathlib,re,stat,subprocess,sys,types
P=pathlib.Path
RECEIVE_READY=True
ADOPTER_PIN='6de945055c7ac3cb9b4a4b1b26b9afdd84e31a787a3fbcc1589b5912a8466671'
READER_PIN='8313f90c1411da691ea832037319c5c38712c04002294bfa4e1633fdeabe4515'
SOURCE_CARRIER='sha256:db4762f913a6d2b07066f0042d4dc83f61358a24ff51b5001330c67dfef783da'
SOURCE_CONFIG='sha256:1ba3011a659d27959f43cfe45b0e2deac1427fd9222ceef9ccea34b98016ee7e'
SOURCE_ARCHIVE='375358bd239c4bfe01b055e43f5742319a73ee8f6b8ce2989ab5ade818be3eb7'
SOURCE_MANIFEST='b084aa17ad40d4c2c8e86a10addec4d5765efe2cd7c9987ab88fa2c77e88951f'
EDGE_ROOT=P('/opt/dawn-edge-production');EDGE_DATA=P('/var/lib/dawn-edge-production')
API_CARRIER='ghcr.io/angeliquedawnbringer/dawn-api-release'
ROLES=('public','broker','intake','review','notify','observer','issuer')
class Hold(ValueError):pass
def need(ok):
 if not ok:raise Hold('API_RECEIVE_CHECK_HOLD')
def sha(b):return hashlib.sha256(b).hexdigest()
def canon(v):return json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode()
def h(v):return type(v) is str and bool(re.fullmatch(r'(?!0+$)[a-f0-9]{64}',v))
def exact_docker_read(args):
 # Current exact #109 Builder/Authority only use these Docker read shapes.
 # Never permit pull, exec, login, create, stop, update, rm, tag or push.
 need(type(args) is list and len(args)>=2 and all(type(x) is str for x in args) and args[0] in ('docker','/usr/bin/docker'))
 tail=args[1:]
 if len(tail)==3 and tail[0] in ('image','container') and tail[1]=='inspect':
  ref=tail[2];need(bool(re.fullmatch(r'(?:sha256:)?[a-f0-9]{64}',ref)) or tail[0]=='image' and bool(re.fullmatch(re.escape(API_CARRIER)+r'@sha256:[a-f0-9]{64}',ref)));return True
 if tail==['image','ls','--digests','--no-trunc','--format','{{json .}}',API_CARRIER]:return True
 names={'name=^/'+('dawn-broker' if role=='broker' else 'dawn-api-'+role)+'-'+slot+'$' for role in ROLES for slot in ('blue','green')}
 need(len(tail)==6 and tail[:5]==['ps','-a','--no-trunc','-q','--filter'] and tail[5] in names);return True
def read_runner(run,expected_env):
 def invoke(args,**kw):
  need(exact_docker_read(args) is True and kw.get('env')==expected_env and set(kw)=={'env','stdout','stderr','check','timeout'} and kw['stdout']==kw['stderr']==subprocess.PIPE and kw['check'] is True and type(kw['timeout']) is int and 0<kw['timeout']<=60)
  return run(['/usr/bin/docker',*args[1:]],**kw)
 return invoke
# Actual already-reviewed Edge reader bytes are executed once in a child
# with pair-only argv and fixed temporary package root. The current reader
# acquires canonical Edge after four inherited app OFDs. No route operation.
PAIR_LOADER="""import contextlib,hashlib,io,json,sys,types,pathlib
p=pathlib.Path(sys.argv[1]);b=sys.stdin.buffer.read(1048577)
if len(b)>1048576 or hashlib.sha256(b).hexdigest()!=sys.argv[2] or p.name!='edge-reader.py' or p.parent.name!='candidate' or p.parent.parent.parent!=pathlib.Path('/root') or not p.parent.parent.name.startswith('.dawn-route-app.'):raise SystemExit(1)
m=types.ModuleType('api_receive_pair_only');m.__file__=str(p);sys.modules[m.__name__]=m
exec(compile(b,str(p),'exec'),m.__dict__)
if m.PKG!=pathlib.Path('/var/lib/dawn-rollout/api/typed-controller-v1'):raise SystemExit(1)
m.PKG=p.parent;sys.argv=[str(p),'pair']
original=m.verify_source;proofs=[]
def bound(fence):
 root,manifest,files=original(fence)
 fence()
 marker=m.read(m.DATA/'normal-source-current.json',65536);water=m.read(m.DATA/'normal-source-water.json',65536)
 q=m.strict(manifest);c=m.strict(marker);w=m.strict(water)
 proof={'manifest_sha256':m.sha(manifest),'archive_sha256':q['archive_sha256'],'marker_sha256':m.sha(marker),'water_sha256':m.sha(water)}
 m.need(c['manifest_sha256']==proof['manifest_sha256'] and c['carrier']==q['source_carrier'] and m.order(w['order'])>=m.order(c['source_order']))
 fence();proofs.append(proof)
 return root,manifest,files
m.verify_source=bound
buf=io.StringIO()
with contextlib.redirect_stdout(buf):m.main()
pair=m.strict(buf.getvalue().strip().encode())
m.need(len(proofs)==2 and proofs[0]==proofs[1] and type(pair) is list and len(pair)==3)
print(m.raw({'schema':'api-receive-edge-pair-proof-v1','pair':pair,'source_proof':proofs[0]}).decode())
"""
def pair_read(adapter,root,fds,fence,run,expected):
 # Existing package verifier independently verified all temp source files
 # before this invocation. Reader hash is independently fixed, forwarded
 # as bytes; child current source check owns actual Edge lock custody.
 need(isinstance(root,P) and root.is_absolute() and root.name=='candidate' and root.parent.parent==P('/root') and root.parent.name.startswith('.dawn-route-app.') and type(fds) is tuple and len(fds)==4 and len(set(fds))==4)
 fence(tuple(map(str,adapter.LOCKS)));path=root/'edge-reader.py';source=adapter.read(path,1048576);need(sha(source)==READER_PIN)
 env=dict(adapter.ENV,DAWN_EDGE_APP_LOCK_FDS=','.join(map(str,fds)))
 q=run(['/usr/bin/python3','-I','-B','-c',PAIR_LOADER,str(path),READER_PIN],input=source,env=env,pass_fds=fds,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=600,check=True)
 need(adapter.read(path,1048576)==source and type(q.stdout) is bytes and 0<len(q.stdout)<=262144)
 v=adapter.strict(q.stdout);need(type(v) is dict and set(v)=={'schema','pair','source_proof'} and v['schema']=='api-receive-edge-pair-proof-v1' and type(v['pair']) is list and len(v['pair'])==3 and adapter.raw(v['source_proof'])==adapter.raw(expected));fence(tuple(map(str,adapter.LOCKS)));return tuple(v['pair'])
def pair_identity(pair,raw):
 # Existing Edge pair reader verifies the complete signed roles, retained
 # bound receipt and actual mount rows. Normalize only Docker row ordering,
 # identical to its own repeated internal comparison. No field omitted.
 need(type(pair) in (tuple,list) and len(pair)==3 and type(pair[0]) is dict)
 vector,active,retained=copy.deepcopy(pair)
 fields={'carrier','container_id','vector','signed_mounts','actual_mounts','mount_metadata','route_scope','generation_sha256'}
 for row in (active,retained):
  need(type(row) is dict and set(row)==fields and raw(row['vector'])==raw(vector))
  for key,field in (('actual_mounts','Destination'),('signed_mounts','target')):
   rows=row[key];need(type(rows) is list and all(type(x) is dict and type(x.get(field)) is str and x[field] for x in rows) and len({x[field] for x in rows})==len(rows));row[key]=sorted(rows,key=lambda x:x[field])
 need(active['carrier']!=retained['carrier'] and active['container_id']!=retained['container_id'])
 return raw([vector,active,retained])
def readonly_adapters(adapter,authority_module,builder_module,root,run,expected,expected_pair):
 # New temporary wrapper does not replace installed package, or modify its
 # trusted local code. Actual unchanged #109 checker gets a restricted ops
 # object without any mutating methods or additional route action.
 checked_runner=read_runner(run,adapter.ENV)
 class ReadOnly:
  def __init__(self,fds,fence,authority):self.fds=fds;self.lock=fence;self.authority=authority
  def fence(self,paths):self.lock(paths)
  def checked(self):self.fence(tuple(map(str,adapter.LOCKS)))
  def read(self):self.checked();return adapter.strict(adapter.read(adapter.STATE))
  def pair(self):
   pair=pair_read(adapter,root,self.fds,self.lock,run,expected);need(pair_identity(pair,adapter.raw)==expected_pair[0]);return pair
  def broker_snapshot(self):self.checked();return self.authority.broker_snapshot()
 return (types.SimpleNamespace(LocalOps=ReadOnly,raw=adapter.raw),
         types.SimpleNamespace(Authority=lambda fence,scope,pin:authority_module.Authority(fence,scope,pin,runner=checked_runner)),
         types.SimpleNamespace(Builder=lambda ops,authority,legacy:builder_module.Builder(ops,authority,legacy,runner=checked_runner)))
def edge_identity(adapter):
 # Marker and high-water readback (no bytes from secrets); actual pair
 # reader independently verifies immutable Ed25519 source + V3 runtime.
 def read(p):return adapter.read(p,262144)
 try:
  intent=read(EDGE_DATA/'normal-source-intent.json');need(False)
 except FileNotFoundError:pass
 try:manifest=read(EDGE_ROOT/'source-manifest.json');marker=read(EDGE_DATA/'normal-source-current.json');water=read(EDGE_DATA/'normal-source-water.json')
 except FileNotFoundError:raise Hold('HOLD_EDGE_ABI1_SOURCE_REQUIRED') from None
 m=adapter.strict(manifest);c=adapter.strict(marker);w=adapter.strict(water)
 need(adapter.raw(m)==manifest and adapter.raw(c)==marker and adapter.raw(w)==water and m['schema']=='edge-installed-updater-v1' and c['schema']=='edge-normal-source-current-v1' and c['manifest_sha256']==sha(manifest) and c['carrier']==m['source_carrier'] and h(m['archive_sha256']) and w['schema']=='edge-normal-source-water-v1')
 def order(v):need(type(v) is list and len(v)==2 and all(type(x) is int and 0<x<=2**53-1 for x in v));return tuple(v)
 need(order(w['order'])>=order(c['source_order']))
 # Exact first source commission target; signature and pair are reverified
 # by the retained Edge child before any compatible receipt is admitted.
 need(sha(manifest)==SOURCE_MANIFEST and m['source_carrier']==SOURCE_CARRIER and m['archive_sha256']==SOURCE_ARCHIVE and c.get('carrier_config')==SOURCE_CONFIG)
 return manifest,marker,water
def source_proof(edge):
 manifest,marker,water=edge;return dict(manifest_sha256=sha(manifest),archive_sha256=json.loads(manifest)['archive_sha256'],marker_sha256=sha(marker),water_sha256=sha(water))
def summarize(receipt,target,manifest,raw):
 need(type(receipt) is dict and set(receipt)=={'schema','revision','carrier_ref','order','controller_compatible','current_pair_verified','owner_vault_custody_verified','both_slots_adopted','publication_authorized','activation_authorized','drone0_activation_authorized'} and receipt['schema']=='api-compatible-receive-v1')
 need(receipt['revision']==target['revision'] and receipt['carrier_ref']==target['carrier_ref'] and raw(receipt['order'])==raw(target['order']))
 need(all(receipt[k] is True for k in ('controller_compatible','current_pair_verified','owner_vault_custody_verified')) and all(receipt[k] is False for k in ('both_slots_adopted','publication_authorized','activation_authorized','drone0_activation_authorized')))
 m=json.loads(manifest)
 return dict(schema='api-source-compatible-receive-summary-v1',status='PASS_API_COMPATIBLE_RECEIVE',edge_source_archive_sha256=m['archive_sha256'],edge_source_manifest_sha256=sha(manifest),compatible_receipt_sha256=sha(raw(receipt)),controller_compatible=True,current_pair_verified=True,owner_vault_custody_verified=True,both_slots_adopted=False,publication_authorized=False,activation_authorized=False,drone0_activation_authorized=False,source_controller_applied=False,timer_started=False)
def receive_check(roll,legacy,adapter,authority_module,builder_module,root,local,adopter,authority_anchor,broker,run):
 need(adopter.READY is False and roll.READY is True)
 with adapter.held_app_locks() as (fds,fence):
  def custody():fence(tuple(map(str,adapter.LOCKS)));adopter.paused(local)
  custody();before=local.read(adopter.STATE);old=local.read(adopter.CURRENT)
  need(sha(old)==adopter.OLD and not local.exists(adopter.INTENT) and not local.exists(adopter.COMMITTED));local.safe_state(before)
  edge=edge_identity(adapter);expected=source_proof(edge);expected_pair=[None];safe,sa,sb=readonly_adapters(adapter,authority_module,builder_module,root,run,expected,expected_pair);custody()
  pin=broker.observe();approval={'scope':authority_anchor.scope(),'owner_pin':pin}
  # Separate target-cache test; no pull, including on unavailable image.
  authority=sa.Authority(fence,approval['scope'],pin);ops=safe.LocalOps(fds,fence,authority);builder=sb.Builder(ops,authority,legacy)
  try:target=builder.verify_receive_anchor()
  except (subprocess.CalledProcessError,FileNotFoundError,ValueError,RuntimeError,KeyError,TypeError):raise Hold('HOLD_TARGET_CACHE_UNPROVED') from None
  need(target==authority_anchor.release());custody()
  initial_pair=pair_read(adapter,root,fds,fence,run,expected);expected_pair[0]=pair_identity(initial_pair,adapter.raw);custody();need(edge_identity(adapter)==edge)
  receipt=roll.check_receive_locked(approval,legacy,safe,sa,sb,fds,fence)
  custody();need(local.read(adopter.STATE)==before and local.read(adopter.CURRENT)==old and not local.exists(adopter.INTENT) and not local.exists(adopter.COMMITTED) and broker.observe()==pin and edge_identity(adapter)==edge)
  final_pair=pair_read(adapter,root,fds,fence,run,expected);need(pair_identity(final_pair,adapter.raw)==expected_pair[0]);custody();need(edge_identity(adapter)==edge)
  receipt_summary=summarize(receipt,target,edge[0],adapter.raw);custody();need(edge_identity(adapter)==edge);custody()
 return receipt_summary
def trusted_root_file(path,cap=1048576):
 need(path.is_absolute() and path.resolve(strict=True)==path)
 for parent in path.parents:
  st=parent.lstat();need(stat.S_ISDIR(st.st_mode) and st.st_uid==0 and not st.st_mode&0o022 and not {'system.posix_acl_access','system.posix_acl_default'}&set(os.listxattr(parent,follow_symlinks=False)))
 with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:
  a=os.fstat(f.fileno());need(stat.S_ISREG(a.st_mode) and a.st_uid==a.st_gid==0 and a.st_nlink==1 and not a.st_mode&0o022 and 0<a.st_size<=cap and not {'system.posix_acl_access','system.posix_acl_default','security.capability'}&set(os.listxattr(f.fileno())));b=f.read(cap+1);z=os.fstat(f.fileno())
 ident=lambda x:(x.st_dev,x.st_ino,x.st_mode,x.st_uid,x.st_gid,x.st_size,x.st_mtime_ns,x.st_ctime_ns,x.st_nlink)
 need(len(b)==a.st_size and ident(a)==ident(z)==ident(path.lstat()));return b
def run_verified_package(root,runner):
 # Integrate only into the exact unpack_api root. All existing 32 source
 # files verified unchanged; no persistent staging folder creation.
 need(isinstance(root,P) and root.is_absolute() and root.parent==P('/root') and root.name.startswith('.dawn-route-app.') and stat.S_IMODE(root.lstat().st_mode)==0o700 and root.lstat().st_uid==0)
 path=root/'api-source-adopt.py';data=trusted_root_file(path);need(sha(data)==ADOPTER_PIN);adopter=types.ModuleType('api_receive_adopter');adopter.__file__=str(path);exec(compile(data,str(path),'exec'),adopter.__dict__);need(adopter.READY is False and trusted_root_file(path)==data)
 m=adopter.original(root/'adopt-controller.py');local=m.Local();local.safe_state=m.safe_state
 source=root/'candidate';adopter.package(local,source);roll,_=adopter.load_roll(local,root/'candidate-roll.py');legacy,adapter,authority_module,builder_module,_=roll.load_package(source)
 return receive_check(roll,legacy,adapter,authority_module,builder_module,source,local,adopter,sys.modules['release_anchor'],sys.modules['broker_mounts'],runner)
def main():
 need(RECEIVE_READY is True and os.geteuid()==0 and sys.argv[1:] in ([],['--verbose'],['--debug']))
 os.umask(0o077);os.environ.clear();os.environ.update(PATH='/usr/sbin:/usr/bin:/sbin:/bin',HOME='/root',LANG='C.UTF-8')
 print('API_RECEIVE_CHECK: exact source, paused incumbent, cached target and current compatible pair; no source or role mutation',flush=True)
 receipt=run_verified_package(P(__file__).absolute().parent,subprocess.run);print(canon(receipt).decode(),flush=True)
if __name__=='__main__':
 try:main()
 except Exception as failure:
  category=str(failure) if type(failure) is Hold and str(failure) in ('HOLD_EDGE_ABI1_SOURCE_REQUIRED','HOLD_TARGET_CACHE_UNPROVED') else 'HOLD_API_COMPATIBLE_RECEIVE'
  raise SystemExit(category+'; no apply, role or timer action') from None
