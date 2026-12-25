"""HELD one-shot read-only old APK evidence capture after exact old export.
No scanner/DB/pull/load/tag/build/restart/network, no image export rerun,
no key, signing, transfer or deployment. Actual owner separately approves.
"""
import hashlib,json,os,re,stat,sys,time,types
from pathlib import Path
BOOT=Path('/root/p0exp-v2.py');PIN='ee352cdefd525cdea95155a7adb69f0e61278d3f77902026c1c03b2da9a9764f'
SELF=Path('/root/p0apk.py')
EXPORT=Path('/opt/dawn-dev/cache-offline-export-v1');DEST=Path('/opt/dawn-dev/cache-offline-old-apk-v1')
PHRASE='CAPTURE EXACT OLD CACHE APK EVIDENCE ONLY';CUT=1798250217
def need(x):
 if not x:raise ValueError('HOLD exact old APK evidence')
def sha(b):return hashlib.sha256(b).hexdigest()
def canon(v):return json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def parse(raw):
 need(type(raw) is bytes and 0<len(raw)<=65536)
 def pairs(xs):
  d={}
  for k,v in xs:need(k not in d);d[k]=v
  return d
 x=json.loads(raw,object_pairs_hook=pairs,parse_constant=lambda _:(_ for _ in ()).throw(ValueError('nonfinite')));need(type(x) is dict and canon(x)==raw);return x
def attrs(s):return s.st_dev,s.st_ino,s.st_uid,s.st_gid,s.st_mode,s.st_nlink,s.st_size,s.st_ctime_ns,s.st_mtime_ns
def read(p,limit,modes=(0o600,)):
 need(p.resolve(strict=True)==p)
 for d in p.parents:
  a=d.lstat();need(stat.S_ISDIR(a.st_mode) and a.st_uid==0 and not a.st_mode&0o022 and not {'system.posix_acl_access','system.posix_acl_default'}&set(os.listxattr(d)))
 fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
 with os.fdopen(fd,'rb') as f:
  a=os.fstat(f.fileno());need(stat.S_ISREG(a.st_mode) and a.st_uid==a.st_gid==0 and a.st_nlink==1 and stat.S_IMODE(a.st_mode) in modes and 0<a.st_size<=limit and not {'system.posix_acl_access','system.posix_acl_default'}&set(os.listxattr(f.fileno())));b=f.read(limit+1);need(len(b)==a.st_size and attrs(a)==attrs(os.fstat(f.fileno()))==attrs(p.lstat()));return b
def load():
 raw=read(BOOT,131072,(0o400,0o600));need(sha(raw)==PIN);m=types.ModuleType('_exact_export_source');m.__file__=str(BOOT);exec(compile(raw,str(BOOT),'exec'),m.__dict__);need(m.ROOT==EXPORT and m.CUTOFF==CUT);return m
def derive(E,rec,before,after,actual,apk,now):
 need(type(now) is int and 0<now<CUT and before==after==canon(actual));r=parse(rec);b=parse(before)
 need(set(r)==set('schema observed_at old_image_id old_archive_bytes old_archive_sha256 old_apk_sha256 baseline_sha256 evidence_only independent_attestation release_signed deployment_authority'.split()) and r['schema']=='dawn-cache-old-export-evidence-v1' and type(r['observed_at']) is int and 0<r['observed_at']<=now and r['baseline_sha256']==sha(before) and r['old_image_id']==b['roles']['cache']['image_id'] and r['old_apk_sha256']==b['old_apk_sha256']==sha(apk) and E.hx(r['old_archive_sha256']) and type(r['old_archive_bytes']) is int and 0<r['old_archive_bytes']<=E.MAX_ARCHIVE and r['evidence_only'] is True and r['independent_attestation'] is r['release_signed'] is r['deployment_authority'] is False)
 need(type(apk) is bytes and 0<len(apk)<=8*1024**2);pkgs=E.apk_packages(apk);need(len(pkgs)==b['old_packages_count'] and pkgs.get('nginx')=='1.28.3-r1')
 return canon(dict(schema='dawn-cache-old-apk-capture-evidence-v1',export_receipt_sha256=sha(rec),baseline_sha256=sha(before),old_image_id=r['old_image_id'],old_apk_sha256=sha(apk),old_apk_bytes=len(apk),old_package_count=len(pkgs),observed_at=now,evidence_only=True,independent_attestation=False,release_signed=False,deployment_authority=False))
def main():
 need(os.geteuid()==0 and sys.flags.isolated==1 and sys.dont_write_bytecode and sys.argv[1:]==[] and sys.stdin.isatty() and sys.stdout.isatty() and Path(__file__).resolve()==SELF)
 E=load();need(input(PHRASE+'\n> ')==PHRASE);E.deadline();os.umask(0o077);E.protected_parent(DEST.parent);E.protected_parent(EXPORT)
 a=EXPORT.lstat();need(a.st_uid==a.st_gid==0 and stat.S_IMODE(a.st_mode)==0o700 and set(os.listdir(EXPORT))=={'old-image.tar','export-receipt.json','baseline-before.json','baseline-after.json'} and not os.path.lexists(DEST))
 def export():return tuple(read(EXPORT/n,65536) for n in ('export-receipt.json','baseline-before.json','baseline-after.json'))
 rec,before,after=export();r=parse(rec);a=(EXPORT/'old-image.tar').lstat();need(stat.S_ISREG(a.st_mode) and a.st_uid==a.st_gid==0 and a.st_nlink==1 and stat.S_IMODE(a.st_mode)==0o600 and a.st_size==r['old_archive_bytes'])
 with E.locks() as check:
  check();now=E.snapshot();need(canon(now)==before==after);cid=now['roles']['cache']['container_id'];need(E.hx(cid))
  apk=E.docker('exec','--user','101:101',cid,'/bin/busybox','cat','/lib/apk/db/installed',limit=8*1024**2)
  receipt=derive(E,rec,before,after,now,apk,int(time.time()));check();need(E.snapshot()==now and export()==(rec,before,after));E.deadline()
  DEST.mkdir(mode=0o700);E.sync_dir(DEST.parent);E.write(DEST/'old-apk.raw',apk);E.write(DEST/'receipt.json',receipt);E.sync_dir(DEST)
  need(read(DEST/'old-apk.raw',8*1024**2)==apk and read(DEST/'receipt.json',65536)==receipt and E.snapshot()==now and export()==(rec,before,after));check();E.deadline()
 print(canon(dict(schema='dawn-cache-old-apk-capture-summary-v1',receipt_sha256=sha(receipt),old_apk_sha256=sha(apk),old_apk_bytes=len(apk),deployment_authority=False)).decode())
if __name__=='__main__':
 try:main()
 except Exception:raise SystemExit('HOLD exact old APK capture; preserve partial evidence, no retry')
