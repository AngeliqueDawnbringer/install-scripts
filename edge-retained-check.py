#!/usr/bin/python3
"""Owner-local read-only #33 active / #24 retained exact proof; no activation."""
import contextlib,hashlib,io,json,os,pathlib,stat,sys,time,types
P=pathlib.Path;ROOT=P('/opt/dawn-edge-production');PIN='47c4b2b92141d8109463f41931ed38e83813d864765f025173bd949a35c29b0f'
ACTIVE='sha256:03e2c955595c037ed574391c80622fa8665c2835b41562d51df158c99b54cb0c';PREVIOUS='sha256:4ae4ebd633b6eba146673062d48fd8cb763d891684f1d7884c90c47a2c33a58c'
def need(ok):
 if not ok:raise ValueError('EXACT_RETAINED_READBACK_HOLD')
def raw_source():
 p=ROOT/'update.py';need(p.resolve(strict=True)==p)
 for q in (P('/'),P('/opt'),ROOT):
  st=q.lstat();need(stat.S_ISDIR(st.st_mode) and st.st_uid==0 and not st.st_mode&0o022 and not os.listxattr(q))
 st=p.lstat();need(stat.S_ISREG(st.st_mode) and st.st_uid==0 and st.st_nlink==1 and not st.st_mode&0o022 and 0<st.st_size<=1048576 and not os.listxattr(p))
 ident=lambda x:(x.st_dev,x.st_ino,x.st_mode,x.st_uid,x.st_gid,x.st_nlink,x.st_size,x.st_mtime_ns,x.st_ctime_ns)
 with os.fdopen(os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:
  a=os.fstat(f.fileno());raw=f.read(1048577);b=os.fstat(f.fileno());need(not os.listxattr(f.fileno()))
 need(ident(st)==ident(a)==ident(b)==ident(p.lstat()) and len(raw)==st.st_size and hashlib.sha256(raw).hexdigest()==PIN)
 return p,raw
def proof(u):
 legacy,module,manifest=u.load_legacy();legacy.safe(u.DATA,True,private=True);legacy.safe(u.ETC,True,private=True);legacy.auth_config(module);u.local_daemon(legacy)
 with contextlib.ExitStack() as locks:
  for p in (P('/run/dawn-patch.lock'),P('/run/dawn-new.lock'),P('/run/dawn-api-bootstrap.lock'),P('/run/dawn-api-admin.lock'),P('/var/lib/techshift-web-production/update.lock'),u.ETC/'install.lock'):locks.enter_context(u.status_lock(legacy,p))
  u.verify_installed_source(legacy,module,manifest);route=u.route_sources(legacy,manifest);route.update_admission(legacy)
  journal=u.Journal(u.DATA/'state.json',legacy.read);s=journal.load();a=s['active'];p=s['previous'];now=int(time.time())
  need(s['phase']=='stable' and s['hold'] is False and s['pending'] is None and p is not None and a['carrier']==ACTIVE and p['carrier']==PREVIOUS and s['order']==[52838389105,1] and u.order(a)==(52838389105,1) and now<min(a['expires_at'],a['risk_expires_at'],p['expires_at'],p['risk_expires_at']))
  ops=u.LocalOps(legacy,module);ops.strict_mode=legacy.integration_module().mode_read(legacy)=='strict'
  # Existing exact status verifies active healthy/local route and signature.
  anchor=u.runtime_anchor(legacy,module,journal,ops);need(anchor['carrier']==ACTIVE and anchor['healthy'] is True)
  need(ops.record_scope(a)==3 and ops.record_scope(p)==2 and a['container']!=p['container'])
  obj=ops.checked(p,(u.rollback_name(p),));need(obj['State']['Running'] is False and obj['State']['Pid']==0 and obj['State']['Status']=='exited');ops.rollback_ready(p)
  old=u.read_carrier(legacy,module,p['carrier'],now,adoption=True,historical=True,pull=False);need(old['carrier']==PREVIOUS and old['order']==u.order(p)==(52628419226,1) and old['carrier_config']=='sha256:bbc821498b35ee4c403cc89af9e0cc70d2824209aa648661c27a95a78bd1654c')
  u.unchanged_journal(journal,s);need(ops.active_healthy(a)==a);ops.rollback_ready(a);obj=ops.checked(p,(u.rollback_name(p),));need(obj['State']['Running'] is False and obj['State']['Pid']==0 and obj['State']['Status']=='exited');ops.rollback_ready(p);u.unchanged_journal(journal,s)
  checked=int(time.time());need(now<=checked<=now+600 and checked<min(a['expires_at'],p['expires_at'],a['risk_expires_at'],p['risk_expires_at']))
  return {'schema':'edge-owner-direct-successor-runtime-v1','active':anchor,'active_container':a['container'],'active_scope':3,'previous_carrier':p['carrier'],'previous_carrier_config':old['carrier_config'],'previous_order':list(u.order(p)),'previous_container':p['container'],'previous_scope':2,'previous_stopped':True,'previous_rollback_ready':True,'pending':False,'hold':False,'checked_at':checked}
def main():
 need(os.geteuid()==0 and len(sys.argv)==1)
 p,raw=raw_source();u=types.ModuleType('edge_retained_readonly');u.__file__=str(p);sys.modules[u.__name__]=u
 # Exact installed updater must set its own fixed runtime environment.
 exec(compile(raw,str(p),'exec'),u.__dict__);os.environ.clear();os.environ.update(u.ENV)
 with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):out=proof(u)
 need(raw_source()==(p,raw));print(json.dumps(out,sort_keys=True,separators=(',',':')))
if __name__=='__main__':
 try:main()
 except Exception:
  print('HOLD_EXACT_RETAINED_READBACK');sys.exit(1)
