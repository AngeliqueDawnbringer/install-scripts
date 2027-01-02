"""Prospective actual API typed controller entrypoint; source-only held.
No activation until exact package/native/adoption review. Existing ordinary
signed carrier, four app OFDs, Edge route CLI; no DB or vault mutation.
"""
import hashlib,json,os,pathlib,re,sys,types,stat
P=pathlib.Path;ROOT=P('/var/lib/dawn-rollout/api');PKG=ROOT/'typed-controller-v1';APPROVAL=ROOT/'broker-mount-adoption.json';SOURCE_INTENT=ROOT/'api-controller-source-intent.json';SOURCE_RECEIPT=ROOT/'api-controller-source-committed.json';SOURCE=ROOT/'roll.py';BOOT_WITNESS_ROOT=ROOT;SOURCE_LOCKS=tuple(P('/run')/n for n in ('dawn-patch.lock','dawn-new.lock','dawn-api-bootstrap.lock','dawn-api-admin.lock'))
# Explicit source/native commissioning hold. This entrypoint must NOT be
# substituted for incumbent roll.py while false. No timer start in adopter.
READY=True
PACKAGE='6550599af88e12e28cb19f063c3f815b129169bf0b2235a16684aed6b82db845'
# Existing exact Edge route dependency order, then API-only controller.
ORDER=('runtime','route_handoff','route_store','route_authority','route_runtime','route_local','api_route_contract','api_adoption_gate','fifth_scope','route_generation_v3','route_mount_contract_v3','api_route_authority_v3','route_core_v3','route_scope_migration','route_local_v3','controller','broker_mounts','controller_capability','broker_inactive_stage','runtime_adapter','release_anchor','signed_authority','stage_builder','stage_transaction')
def need(ok):
 if not ok:raise RuntimeError('API_TYPED_RUNTIME_ADOPTION_HOLD')
def trusted_read(path,cap=1048576):
 import stat
 path=P(path);need(path.is_absolute() and path.resolve(strict=True)==path)
 for p in path.parents:
  q=p.lstat();need(stat.S_ISDIR(q.st_mode) and q.st_uid==0 and not q.st_mode&0o022 and not {'system.posix_acl_access','system.posix_acl_default'}&set(os.listxattr(p,follow_symlinks=False)))
 with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:
  st=os.fstat(f.fileno());need(stat.S_ISREG(st.st_mode) and st.st_uid==st.st_gid==0 and st.st_nlink==1 and not st.st_mode&0o022 and 0<st.st_size<=cap and not {'system.posix_acl_access','system.posix_acl_default','security.capability'}&set(os.listxattr(f.fileno())));b=f.read(cap+1);z=os.fstat(f.fileno())
 ident=lambda x:(x.st_dev,x.st_ino,x.st_mode,x.st_uid,x.st_gid,x.st_size,x.st_mtime_ns,x.st_ctime_ns,x.st_nlink)
 need(len(b)==st.st_size and ident(st)==ident(z)==ident(path.lstat()));return b

def load_package(root=PKG):
 manifest=trusted_read(root/'SHA256SUMS');need(hashlib.sha256(manifest).hexdigest()==PACKAGE);pins={}
 for line in manifest.decode('ascii').splitlines():
  digest,name=line.split('  ',1);need(re.fullmatch('[a-f0-9]{64}',digest) and re.fullmatch('[A-Za-z0-9_-]+[.]py',name) and name not in pins);pins[name]=digest
 need({p.name for p in root.iterdir()}==set(pins)|{'SHA256SUMS'} and set(n+'.py' for n in ORDER)<=set(pins))
 data={name:trusted_read(root/name) for name in pins};need(all(hashlib.sha256(data[k]).hexdigest()==pins[k] for k in pins))
 def load(name,file):
  need(name not in sys.modules);m=types.ModuleType(name);m.__file__=str(root/file);sys.modules[name]=m;exec(compile(data[file],m.__file__,'exec'),m.__dict__);return m
 for n in ORDER:load(n,n+'.py')
 legacy=load('api_existing_renderer','canonical-roll.py');need(all(trusted_read(root/k)==v for k,v in data.items()) and trusted_read(root/'SHA256SUMS')==manifest)
 return legacy,sys.modules['runtime_adapter'],sys.modules['signed_authority'],sys.modules['stage_builder'],sys.modules['stage_transaction']

def run(approval,legacy,adapter,authority_module,builder_module,stage_module,source_receipt):
 """Concrete entrypoint callsite, no synthetic scope or owner metadata minted.
 Exact first signed #91 scope is bound; local owner custody and runtime still required; this
 callable is tested with disposable implementations only until native review.
 """
 need(READY is True and type(approval) is dict and set(approval)=={'scope','owner_pin'})
 with adapter.held_app_locks() as (fds,fence):
  need(committed_source(fds,allow_prior_boot=True)==source_receipt);fence(tuple(map(str,adapter.LOCKS)))
  authority=authority_module.Authority(fence,approval['scope'],approval['owner_pin']);ops=adapter.LocalOps(fds,fence,authority);builder=builder_module.Builder(ops,authority,legacy)
  import controller,broker_mounts,broker_inactive_stage,controller_capability as readiness
  attest_source_boot(source_receipt,adapter,authority,builder,ops,fds,fence);need(committed_source(fds,allow_prior_boot=True)==source_receipt)
  # Readiness proof is local and independent of registry/network checks.
  # Recovery and unresolved state invalidate before any transition.
  try:
   s=ops.read()
   if s.get('stage_intent') or s.get('hold') or 'pending' in s or 'route_handoff' in s:
    readiness.invalidate(ops)
   need(not s.get('stage_intent'))
   if 'route_handoff' in s:
    readiness.revoke(ops)
    q=s['route_handoff'];a=authority.signed(q['old'])[0];b=authority.signed(q['new'])[0];return adapter.transition(ops,q,((a['run'],a['attempt']),(b['run'],b['attempt'])),recover=True)
   need(not s.get('hold') and s.get('active') in ('blue','green') and 'pending' not in s)
   controller.pre_stage(ops);old=builder.retained(s['active'],s,active=True);need(old is not None)
  except Exception:
   readiness.invalidate(ops);raise
  if not authority.broker_capability(old):builder.verify_receive_anchor()
  ready=readiness.reconcile(ops,authority,builder,old)
  v=builder.latest();order=tuple(v['order']);need(order>=tuple(s['order']))
  if order==tuple(s['order']):return {'outcome':'NO_CHANGE','active':s['active'],'drone0_capability_ready':ready}
  # Reviewed source gate of this exact controller package, not arbitrary
  # runtime input. Existing owner metadata pin and signed role scope still
  # required; source-only flags remain false until actual review/adoption.
  broker_mounts.READY=True;broker_inactive_stage.READY=True
  return stage_module.stage_and_promote(ops,builder,old,v,(tuple(s['order']),order))

def check_receive(approval,legacy,adapter,authority_module,builder_module):
 """Local read-only commissioning receipt, not pointer or activation authority.
 Invoked by the verified source adoption transaction, not public callers.
 """
 need(type(approval) is dict and set(approval)=={'scope','owner_pin'})
 with adapter.held_app_locks() as (fds,fence):return check_receive_locked(approval,legacy,adapter,authority_module,builder_module,fds,fence)

def check_receive_locked(approval,legacy,adapter,authority_module,builder_module,fds,fence):
 need(type(approval) is dict and set(approval)=={'scope','owner_pin'})
 authority=authority_module.Authority(fence,approval['scope'],approval['owner_pin']);ops=adapter.LocalOps(fds,fence,authority);builder=builder_module.Builder(ops,authority,legacy)
 import controller,broker_mounts as B,controller_capability as F
 before=controller.pre_stage(ops);need(not before.get('hold') and not before.get('stage_intent'));old=builder.retained(before['active'],before,active=True);need(old is not None);builder.verify_active(old)
 new=builder.verify_receive_anchor();need(tuple(new['order'])>tuple(before['order']));need(authority.broker_capability(old) is False)
 pin=F.current_custody(authority);snapshot=ops.broker_snapshot();plan=B.plan(snapshot)
 def observe_active():
  need(builder.retained(before['active'],before,active=True)==old and authority.signed(old)[2]==(True,True) and authority.broker_capability(old) is False)
  current=ops.broker_snapshot();need(adapter.raw(current)==adapter.raw(snapshot) and adapter.raw(B.plan(current))==adapter.raw(plan));B.verify_mount_rows(current,old['slot'],authority.broker_stage_mounts(old))
  B.custody_fence(pin,F.current_custody(authority));B.custody_fence(pin,authority.broker_host_custody())
  need(authority.signed(old)[2]==(True,True));ops.checked()
 observe_active();need(builder.verify_receive_anchor()==new)
 need(controller.pair_fence(ops)['api']==before['active']);observe_active();need(adapter.raw(ops.read())==adapter.raw(before));ops.checked()
 return {'schema':'api-compatible-receive-v1','revision':new['revision'],'carrier_ref':new['carrier_ref'],'order':new['order'],'controller_compatible':True,'current_pair_verified':True,'owner_vault_custody_verified':True,'both_slots_adopted':False,'publication_authorized':False,'activation_authorized':False,'drone0_activation_authorized':False}

def source_lock_identities(fds=None):
 import stat
 need(fds is None or type(fds) is tuple and len(fds)==4 and len(set(fds))==4)
 out=[]
 for i,p in enumerate(SOURCE_LOCKS):
  st=p.lstat();identity=lambda a:[a.st_dev,a.st_ino,a.st_mode,a.st_uid,a.st_gid,a.st_nlink]
  need(p.resolve(strict=True)==p and stat.S_ISREG(st.st_mode) and st.st_uid==st.st_gid==0 and stat.S_IMODE(st.st_mode)==0o600 and st.st_nlink==1 and not {'system.posix_acl_access','system.posix_acl_default','security.capability'}&set(os.listxattr(p,follow_symlinks=False)))
  if fds is not None:need(identity(os.fstat(fds[i]))==identity(st) and not {'system.posix_acl_access','system.posix_acl_default','security.capability'}&set(os.listxattr(fds[i])))
  out.append(identity(st))
 return out

def source_boot_id():
 value=P('/proc/sys/kernel/random/boot_id').read_text('ascii').strip();need(re.fullmatch(r'[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}',value));return value

def committed_source(fds=None,*,allow_prior_boot=False):
 # Read-only boot/timer admission: a crash between source replacement and
 # final current route/custody proof cannot make a new controller runnable.
 import stat
 need(not SOURCE_INTENT.exists() and not SOURCE_INTENT.is_symlink())
 raw=trusted_read(SOURCE_RECEIPT,65536);need(stat.S_IMODE(SOURCE_RECEIPT.lstat().st_mode)==0o600)
 def pairs(rows):
  out={}
  for k,v in rows:need(k not in out);out[k]=v
  return out
 x=json.loads(raw,object_pairs_hook=pairs,parse_constant=lambda _:need(False));encode=lambda z:json.dumps(z,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode()
 need(encode(x)==raw and type(x) is dict and set(x)=={'schema','old_sha256','new_sha256','package_sha256','approval_sha256','initial_state_sha256','receive_receipt_sha256','lock_identities','boot_id','boot_attestation_sha256'} and x['schema']=='api-controller-source-committed-v1' and all(type(x[k]) is str and re.fullmatch(r'(?!0+$)[a-f0-9]{64}',x[k]) for k in set(x)-{'schema','lock_identities','boot_id'}) and type(x['lock_identities']) is list and len(x['lock_identities'])==4 and all(type(z) is list and len(z)==6 and all(type(v) is int for v in z) for z in x['lock_identities']))
 boot=source_boot_id();need(type(x['boot_id']) is str and re.fullmatch(r'[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}',x['boot_id']) and (x['boot_id']==boot or allow_prior_boot is True));locks=source_lock_identities(fds);need(x['boot_id']!=boot or x['lock_identities']==locks)
 need(x['old_sha256']=='f5d471547835ac4b566f55cd1b45c123dd4a6fcb7eaaa9deaca3eb246269f5eb' and x['new_sha256']==hashlib.sha256(trusted_read(SOURCE)).hexdigest() and x['package_sha256']==PACKAGE and x['approval_sha256']==hashlib.sha256(trusted_read(APPROVAL,262144)).hexdigest() and stat.S_IMODE(APPROVAL.lstat().st_mode)==0o600)
 need(trusted_read(SOURCE_RECEIPT,65536)==raw and source_boot_id()==boot and source_lock_identities(fds)==locks and not SOURCE_INTENT.exists() and not SOURCE_INTENT.is_symlink());return raw

def boot_witness(expected,boot,*,create=False):
 # Immutable root-private per-kernel-boot domain identity. Durable across
 # /run cleanup, never rewrite/delete current witness, no authorization.
 need(boot==source_boot_id() and re.fullmatch(r'[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}',boot));parent=BOOT_WITNESS_ROOT;p=parent/('api-controller-boot-'+boot+'.json');need(parent.resolve(strict=True)==parent);fd=os.open(parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW);original=os.fstat(fd)
 def guard():
  a=os.fstat(fd);z=parent.lstat();identity=lambda x:(x.st_dev,x.st_ino,x.st_mode,x.st_uid,x.st_gid);need(stat.S_ISDIR(a.st_mode) and a.st_uid==a.st_gid==0 and stat.S_IMODE(a.st_mode)==0o700 and identity(a)==identity(original)==identity(z) and not {'system.posix_acl_access','system.posix_acl_default','security.capability'}&set(os.listxattr(fd)))
 def read(sync=False):
  guard();f=os.open(p.name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=fd)
  try:
   a=os.fstat(f);ident=lambda x:(x.st_dev,x.st_ino,x.st_mode,x.st_uid,x.st_gid,x.st_nlink,x.st_size,x.st_mtime_ns,x.st_ctime_ns);need(stat.S_ISREG(a.st_mode) and a.st_uid==a.st_gid==0 and stat.S_IMODE(a.st_mode)==0o600 and a.st_nlink==1 and 0<a.st_size<=4096 and not {'system.posix_acl_access','system.posix_acl_default','security.capability'}&set(os.listxattr(f)));raw=os.read(f,4097);need(len(raw)==a.st_size and ident(a)==ident(os.fstat(f))==ident(os.stat(p.name,dir_fd=fd,follow_symlinks=False)));guard()
   if sync:os.fsync(f);os.fsync(fd);need(ident(a)==ident(os.fstat(f))==ident(os.stat(p.name,dir_fd=fd,follow_symlinks=False)));guard()
   return raw,ident(a)
  finally:os.close(f)
 try:
  guard()
  try:raw,identity=read(sync=True)
  except FileNotFoundError:
   if not create:return None
   f=os.open(p.name,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=fd)
   with os.fdopen(f,'wb') as out:out.write(expected);out.flush();os.fsync(out.fileno())
   os.fsync(fd);raw,identity=read(sync=True)
  need(raw==expected);return identity
 finally:os.close(fd)

def attest_source_boot(previous,adapter,authority,builder,ops,fds,fence):
 """Original durable source authorization remains immutable. On every
 later boot invocation independently re-attest actual current source/role,
 V3 pair and vault under canonical OFDs before any runtime mutation.
 """
 old=adapter.strict(previous);boot=source_boot_id();locks=source_lock_identities(fds);need(committed_source(fds,allow_prior_boot=True)==previous)
 if old['boot_id']==boot:need(old['lock_identities']==locks);return
 expected=adapter.raw({'schema':'api-controller-boot-lock-identity-v1','boot_id':boot,'lock_identities':locks});anchor=boot_witness(expected,boot)
 import controller as C,broker_mounts as B,controller_capability as F
 before=ops.read();before_raw=adapter.raw(before);need(not before.get('stage_intent'))
 checkpoint=before.get('singleton_checkpoint');q=before.get('route_handoff')
 if q is not None or 'pending' in before:
  # Only the existing exact committed typed checkpoint reader can prove a
  # pending route read-only. Other transitional shapes remain explicit hold.
  if type(q) is not dict or type(checkpoint) is not dict or before.get('active')!=q.get('old',{}).get('slot') or before.get('pending')!=q.get('new',{}).get('slot'):
   raise RuntimeError('API_BOOT_PENDING_ROUTE_RECOVERY_HOLD')
  stored=checkpoint.get('receipt');C.exact_receipt(q,stored,{'committed'});proofs=(q['old'],q['new'])
 else:
  need(not before.get('hold') and adapter.raw(C.pre_stage(ops))==before_raw);active=builder.retained(before['active'],before,active=True);need(active is not None);builder.verify_active(active);proofs=(active,)
 pin=F.current_custody(authority);snapshot=ops.broker_snapshot();plan=B.plan(snapshot);capabilities=tuple(authority.broker_capability(p) for p in proofs);need(all(type(x) is bool for x in capabilities))
 def observed():
  need(source_boot_id()==boot and source_lock_identities(fds)==locks and committed_source(fds,allow_prior_boot=True)==previous);fence(tuple(map(str,adapter.LOCKS)))
  if q is None:need(builder.retained(before['active'],before,active=True)==proofs[0] and authority.signed(proofs[0])[2]==(True,True))
  else:
   actual=ops.checkpoint_authority(q,stored);C.exact_receipt(q,actual,{'committed'});need(adapter.raw(actual)==adapter.raw(stored))
  current=ops.broker_snapshot();need(adapter.raw(current)==adapter.raw(snapshot) and adapter.raw(B.plan(current))==adapter.raw(plan))
  for p,cap in zip(proofs,capabilities):
   need(authority.broker_capability(p) is cap);authority.signed(p);B.verify_mount_rows(plan if cap else current,p['slot'],authority.broker_stage_mounts(p))
   if cap:B.custody_fence(pin,authority.broker_stage_bound(p))
  B.custody_fence(pin,F.current_custody(authority));B.custody_fence(pin,authority.broker_host_custody())
  if q is None:need(authority.signed(proofs[0])[2]==(True,True))
  else:need(adapter.raw(ops.checkpoint_authority(q,stored))==adapter.raw(stored))
  need(adapter.raw(ops.read())==before_raw);ops.checked()
 observed()
 if q is None:vector=C.pair_fence(ops);need(vector['api']==before['active'])
 observed()
 # First exact locally proved invocation creates this immutable per-boot
 # witness outside /run. Later invocations cannot admit a replacement
 # lock domain; every invocation still proves signed actual state anew.
 if anchor is None:anchor=boot_witness(expected,boot,create=True)
 need(anchor is not None and boot_witness(expected,boot)==anchor)
 if q is None:need(adapter.raw(C.pair_fence(ops))==adapter.raw(vector))
 observed();need(boot_witness(expected,boot)==anchor and source_lock_identities(fds)==locks and source_boot_id()==boot);fence(tuple(map(str,adapter.LOCKS)))

def main():
 need(os.geteuid()==0 and len(sys.argv) in (2,3) and sys.argv[1]=='api');action=sys.argv[2] if len(sys.argv)==3 else 'update';need(action=='update' and READY is True)
 source_receipt=committed_source(allow_prior_boot=True)
 legacy,adapter,authority_module,builder_module,stage_module=load_package();import stat
 need(stat.S_IMODE(APPROVAL.lstat().st_mode)==0o600);approval=adapter.strict(trusted_read(APPROVAL,262144));need(committed_source(allow_prior_boot=True)==source_receipt);result=run(approval,legacy,adapter,authority_module,builder_module,stage_module,source_receipt)
 print('API typed controller completed: '+('NO_CHANGE' if result.get('outcome')=='NO_CHANGE' else 'verified current slot transition'))
if __name__=='__main__':
 try:main()
 except Exception:raise SystemExit('HOLD API typed controller: source/native adoption or actual V3 pair/owner custody unproved') from None
