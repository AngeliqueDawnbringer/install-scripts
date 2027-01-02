#!/bin/bash
# Fixed read-only diagnosis of signed Edge #22 to #23 source migration.
set +x
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C.UTF-8
if (( EUID != 0 || $# != 0 )); then echo 'HOLD: run sudo bash edge-source-check.sh with no arguments.' >&2; exit 1; fi
exec /usr/bin/python3 -I -B - <<'PYTHON'
#!/usr/bin/env python3
"""Read-only bounded diagnosis of exact #22->#23 source admission; no install."""
import contextlib,hashlib,os,sys,time,types
from pathlib import Path
BASE=Path('/opt/dawn-edge-production'); DATA=Path('/var/lib/dawn-edge-production'); ETC=Path('/etc/dawn-edge')
OLD_SOURCE_SHA='57b6b16928d5d9dc9f0a5030653a06c591fda09cdc67d164b37562b6cb496243'
OLD_MANIFEST_SHA='cf09686705bddf2316a397758fe85954584ebf0e98f29564a0cc0d8001e05fac'
NEW='sha256:9fb47fb00de1c9a27eb5bd365001f15929832be4e259cca36b06351ed5fe1ed5'
NEW_ARCHIVE='62da12ac57dc33e617105297b53f46058fe8e097b52b729964728072584ce325'
NEW_INTEGRATION='0dfb9256d5266a843cba5374bb620300fa339d8509d5ee53c5040ea37c4326ba'
PHASE='START'
def sha(b):return hashlib.sha256(b).hexdigest()
def need(ok):
 if not ok:raise RuntimeError('held')
def step(code,fn):
 global PHASE
 PHASE=code;return fn()
# Only fixed root-owned source paths; no ordinary module imports or pycache.
def local_source(p,n):
 import stat
 for q in p.parents:
  s=q.lstat();need(stat.S_ISDIR(s.st_mode) and s.st_uid==0 and not s.st_mode&0o022 and not q.is_symlink())
 with os.fdopen(os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:
  a=os.fstat(f.fileno());need(stat.S_ISREG(a.st_mode) and a.st_uid==0 and a.st_nlink==1 and not a.st_mode&0o022 and 0<a.st_size<=n)
  b=f.read(n+1);c=os.fstat(f.fileno());d=p.lstat();identity=lambda x:(x.st_dev,x.st_ino,x.st_mode,x.st_uid,x.st_gid,x.st_size,x.st_nlink,x.st_mtime_ns,x.st_ctime_ns)
  need(len(b)==a.st_size and identity(a)==identity(c)==identity(d));return b
def main():
 need(os.geteuid()==0 and len(sys.argv)==1)
 os.umask(0o077);os.environ.clear();os.environ.update(PATH='/usr/bin:/bin:/usr/sbin:/sbin',HOME='/root',LANG='C.UTF-8',DOCKER_CONFIG=str(ETC),DOCKER_HOST='unix:///var/run/docker.sock')
 p=BASE/'update.py';raw=step('INSTALLED_SOURCE',lambda:local_source(p,1048576));need(sha(raw)==OLD_SOURCE_SHA and sha(local_source(BASE/'source-manifest.json',262144))==OLD_MANIFEST_SHA)
 u=types.ModuleType('edge_migration_diagnostic');u.__file__=str(p);exec(compile(raw,str(p),'exec'),u.__dict__)
 legacy,module,manifest=step('INSTALLED_SOURCE_CLOSURE',u.load_legacy)
 with contextlib.ExitStack() as locks:
  def lock_all():
   for q in (Path('/run/dawn-patch.lock'),Path('/run/dawn-new.lock'),Path('/run/dawn-api-bootstrap.lock'),Path('/run/dawn-api-admin.lock'),Path('/var/lib/techshift-web-production/update.lock'),ETC/'install.lock'):locks.enter_context(u.status_lock(legacy,q))
  step('READ_ONLY_LOCKS',lock_all)
  step('LOCAL_DAEMON',lambda:u.local_daemon(legacy));prior_integration=legacy.integration_module()
  now=int(time.time());oi=u.V8_SOURCE_CARRIER
  old=step('ORIGINAL_RUNTIME_SIGNED',lambda:u.read_carrier(legacy,module,oi,now,adoption=True,historical=True,pull=False))
  new=step('NEW_SOURCE_SIGNED',lambda:u.read_carrier(legacy,module,NEW,now,previous=old,pull=False))
  pin,files=step('NEW_SOURCE_ARCHIVE',lambda:prior_integration.archive_members(new['verified']));need(pin==NEW_ARCHIVE and sha(files['install_integration.py'])==NEW_INTEGRATION)
  i=types.ModuleType('edge_new_integration_diagnostic');exec(compile(files['install_integration.py'],'signed-install-integration.py','exec'),i.__dict__)
  step('MODE_STATE',lambda:i.mode_read(legacy))
  def original_archive():
   need(old['carrier']==i.V8_CARRIER and sha(i.canonical(old['rich']))==i.V8_RICH and old['carrier_sha256']==i.V8_CARRIER_BYTES)
   pp,ff=i.archive_members(old['verified']);need(pp==i.V8_ARCHIVE);return pp,ff
  oldpin,oldfiles=step('ORIGINAL_ARCHIVE',original_archive)
  step('UNIT_IDENTITY',lambda:i.unit_exact(legacy,oldfiles,files))
  def stable():
   legacy.safe(DATA,True,private=True);legacy.safe(BASE.parent,True);j=u.Journal(DATA/'state.json',legacy.read);s=j.load()
   need(s['phase']=='stable' and s['pending'] is None and not s['hold'] and s['active']['carrier']==i.V8_CARRIER and i.absent(DATA/'provisional.json'));return j,s
  journal,state=step('STABLE_JOURNAL',stable)
  def boot_check():
   b=legacy.read(DATA/'bootstrap.json',262144,private=True);boot=u.read_bootstrap(legacy);need(b==u.canonical(boot) and boot['archive_sha256']==i.V8_ARCHIVE);return b
  boot=step('BOOTSTRAP',boot_check);state_raw=legacy.read(DATA/'state.json',262144,private=True)
  step('ACTIVE_GATEWAY_ANCHOR',lambda:u.source_install_anchor(legacy,module,journal,u.LocalOps(legacy,module)))
  def prior_receipts():
   oldmanifest=i.manifest_for(oldpin,oldfiles,i.V8_CARRIER);intent=DATA/'source-migration.json';complete=DATA/'source-migration-complete.json';activated=DATA/'source-migration-activated.json';need(i.absent(DATA/'source-migration-rollback.json'));r=legacy.read(intent,262144,private=True);p=u.strict(r)
   need(r==i.canonical(p) and set(p)=={'schema','old','new','bootstrap_sha256','state_sha256'} and p['schema']=='edge-source-migration-v1' and p['old']==oldmanifest and p['bootstrap_sha256']==sha(boot))
   need(legacy.read(complete,262144,private=True)==i.canonical({'schema':'edge-source-migration-complete-v1','intent_sha256':sha(r)}));a=legacy.read(activated,262144,private=True);v=u.strict(a);at=v.get('activated_at');need(a==i.canonical(v) and set(v)=={'schema','intent_sha256','activated_at'} and v['schema']=='edge-source-migration-activated-v1' and v['intent_sha256']==sha(r) and type(at) is int and 0<at<=now);return p,at
  proof,at=step('PRIOR_SOURCE_RECEIPTS',prior_receipts)
  prior=step('PRIOR_SOURCE_SIGNED_AT_ACTIVATION',lambda:u.read_carrier(legacy,module,i.V22_CARRIER,at,previous=old,pull=False))
  def prior_archive():
   need(prior['carrier']==i.V22_CARRIER and prior['kind'] is True and sha(i.canonical(prior['rich']))==i.V22_RICH and prior['carrier_sha256']==i.V22_CARRIER_BYTES)
   pp,ff=i.archive_members(prior['verified']);mm=i.manifest_for(pp,ff,i.V22_CARRIER);need(pp==i.V22_ARCHIVE and proof['new']==mm);return ff,mm
  priorfiles,priormanifest=step('PRIOR_ARCHIVE',prior_archive)
  step('ORIGINAL_BACKUP',lambda:i.source_tree(legacy,BASE.with_name(BASE.name+'-v8-rollback'),oldfiles,i.manifest_for(oldpin,oldfiles,i.V8_CARRIER)))
  step('INSTALLED_PRIOR_TREE',lambda:i.source_tree(legacy,BASE,priorfiles,priormanifest))
  def order_check():
   need(old['order']<prior['order']<new['order'] and proof['state_sha256']==sha(state_raw) and state_raw==u.canonical(state))
  step('SOURCE_ORDER_STATE_CONTINUITY',order_check)
  step('NEXT_RECEIPT_ABSENCE',lambda:need(all(i.absent(DATA/('source-migration-next'+x+'.json')) for x in ('','-complete','-activated','-rollback'))))
  step('NEXT_ROLLBACK_ABSENCE',lambda:need(i.absent(BASE.with_name(BASE.name+'-v22-rollback'))))
  step('TIMER_QUIESCENCE',lambda:need(i.timer_state(legacy)==('enabled','active','inactive')))
  step('FINAL_READBACK',lambda:need(legacy.read(DATA/'state.json',262144,private=True)==state_raw and legacy.read(DATA/'bootstrap.json',262144,private=True)==boot and sha(legacy.read(BASE/'source-manifest.json',262144,private=True))==OLD_MANIFEST_SHA))
def entry():
 import io
 try:
  with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):main()
 except Exception:
  print('HOLD '+PHASE+'; no raw private diagnostics');return 1
 print('PASS READ_ONLY_MIGRATION_PREFLIGHT; no source or runtime change');return 0
if __name__=='__main__':raise SystemExit(entry())
PYTHON
