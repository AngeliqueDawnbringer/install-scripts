"""Source-only local configurator. No network, execution, key generation or signing."""
import ast,hashlib,json,os,re,stat,sys,time
from pathlib import Path
SOURCE_SHA='ee6573516930f164200198478ba1e9869d3ae0be3a6ecc7ffba8f7bc9debd6b2'
SOURCE_BYTES=20077
ANCHOR=b'ROUTE=None # separately reviewed literal URL/id/expiry/recipient-cert SHA, no token'
CUT=1798250217
def need(x):
 if not x:raise ValueError('HOLD exact configuration')
def sha(x):return hashlib.sha256(x).hexdigest()
def hx(x):return type(x)is str and re.fullmatch('[a-f0-9]{64}',x) is not None
def attributes(a):return a.st_dev,a.st_ino,a.st_uid,a.st_gid,a.st_mode,a.st_nlink,a.st_size,a.st_ctime_ns,a.st_mtime_ns
def check_dir(p,uid):
 need(p.is_absolute() and p.resolve(strict=True)==p)
 for d in (p,*p.parents):
  a=d.lstat();need(stat.S_ISDIR(a.st_mode) and a.st_uid in (0,uid) and not a.st_mode&0o022 and not {'system.posix_acl_access','system.posix_acl_default'}&set(os.listxattr(d)))
 a=p.lstat();need(a.st_uid==uid and stat.S_IMODE(a.st_mode)==0o700)
def read(p,limit,uid=None,mode=None):
 p=Path(p).absolute();need(p.resolve(strict=True)==p)
 fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
 with os.fdopen(fd,'rb') as f:
  a=os.fstat(f.fileno());need(stat.S_ISREG(a.st_mode) and a.st_nlink==1 and 0<a.st_size<=limit and (uid is None or a.st_uid==uid) and (mode is None or stat.S_IMODE(a.st_mode)==mode));raw=f.read(limit+1);need(len(raw)==a.st_size and attributes(a)==attributes(os.fstat(f.fileno()))==attributes(p.lstat()));return raw
def validate(r,now):
 need(type(r)is dict and set(r)=={'origin','id','expires','cleanup_until','recipient_cert_sha256','sender_pin','owner_pin'})
 need(type(now)is int and 0<now<CUT and type(r['origin'])is str and re.fullmatch(r'https://[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?)*\.chatgpt\.site',r['origin']) is not None and len(r['origin'])<=120)
 need(type(r['id'])is str and re.fullmatch('[a-f0-9]{32}',r['id']) is not None and r['id']!='0'*32)
 need(all(hx(r[k]) and r[k]!='0'*64 for k in ('recipient_cert_sha256','sender_pin','owner_pin')) and r['sender_pin']!=r['owner_pin'])
 need(type(r['expires'])is type(r['cleanup_until'])is int and now<r['expires']<=min(CUT,now+2100) and r['expires']<=r['cleanup_until']<=r['expires']+3600)
 return r
def bind(raw,r,now):
 validate(r,now);need(type(raw)is bytes and len(raw)==SOURCE_BYTES and sha(raw)==SOURCE_SHA and raw.count(ANCHOR)==1)
 lit=json.dumps(r,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode()
 out=raw.replace(ANCHOR,b'ROUTE='+lit,1);a=ast.parse(raw.decode());b=ast.parse(out.decode())
 # Confirm exactly the expected top-level assignment and no other AST changes.
 aa=[x for x in a.body if isinstance(x,ast.Assign) and len(x.targets)==1 and isinstance(x.targets[0],ast.Name) and x.targets[0].id=='ROUTE']
 bb=[x for x in b.body if isinstance(x,ast.Assign) and len(x.targets)==1 and isinstance(x.targets[0],ast.Name) and x.targets[0].id=='ROUTE']
 need(len(aa)==len(bb)==1 and isinstance(aa[0].value,ast.Constant) and aa[0].value.value is None and ast.literal_eval(bb[0].value)==r)
 bb[0].value=ast.Constant(None);need(ast.dump(a)==ast.dump(b));need(out.replace(b'ROUTE='+lit,ANCHOR,1)==raw);return out
def short(prompt,n,pattern):
 x=input(prompt).strip();need(type(x)is str and len(x)<=n and re.fullmatch(pattern,x) is not None);return x
def hash_input(label):
 return short(label+' first32: ',32,'[a-f0-9]{32}')+short(label+' last32: ',32,'[a-f0-9]{32}')
def main():
 need(sys.flags.isolated==1 and sys.dont_write_bytecode and sys.stdin.isatty() and sys.stdout.isatty() and os.getuid()==os.geteuid() and len(sys.argv)==3 and sys.argv[1] in ('--owner','--sender'));os.umask(0o077)
 role=sys.argv[1];uid=os.getuid();need((role=='--sender' and uid==0) or (role=='--owner' and uid!=0))
 dest=Path('/opt/dawn-dev/cache-cipher-transfer-v1') if uid==0 else Path.home()/'p0-cache-cipher-owner-v1'
 check_dir(dest,uid);raw=read(Path(sys.argv[2]),SOURCE_BYTES);need(sha(raw)==SOURCE_SHA and len(raw)==SOURCE_BYTES)
 output=dest/'configured-client.py';need(not os.path.lexists(output))
 first=short('Origin part1: ',50,'[a-z0-9:/.-]{1,50}');second=short('Origin part2: ',50,'[a-z0-9./-]{0,50}')
 r={'origin':first+second,'id':short('Transfer ID: ',32,'[a-f0-9]{32}'),'expires':int(short('Expiry epoch: ',10,'[1-9][0-9]{9}')),'cleanup_until':int(short('Cleanup epoch: ',10,'[1-9][0-9]{9}')),'owner_pin':hash_input('Owner SPKI'),'sender_pin':hash_input('Sender SPKI'),'recipient_cert_sha256':hash_input('Recipient cert')}
 validate(r,int(time.time()))
 own=read(dest/'signing.pub.der',44,uid,0o600);need(len(own)==44 and sha(own)==r['sender_pin' if uid==0 else 'owner_pin'])
 if uid!=0:need(sha(read(dest/'recipient.crt',8192,uid,0o600))==r['recipient_cert_sha256'])
 out=bind(raw,r,int(time.time()));print('CONFIGURED SOURCE SHA256',sha(out));print('CONFIGURATION SHA256',sha(json.dumps(r,sort_keys=True,separators=(',',':')).encode()))
 need(input('BIND EXACT LOCAL TRANSFER CONFIG ONLY\n> ')=='BIND EXACT LOCAL TRANSFER CONFIG ONLY')
 validate(r,int(time.time()));check_dir(dest,uid)
 fd=os.open(output,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o400)
 with os.fdopen(fd,'wb') as f:f.write(out);f.flush();os.fsync(f.fileno())
 d=os.open(dest,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
 try:os.fsync(d)
 finally:os.close(d)
 need(read(output,len(out),uid,0o400)==out)
 print('LOCAL CONFIGURED SOURCE ONLY',sha(out),'NO NETWORK OR TRANSFER')
if __name__=='__main__':
 try:main()
 except Exception:raise SystemExit('HOLD exact local configuration; preserve files; no retry')
