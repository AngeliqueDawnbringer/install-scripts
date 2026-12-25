"""HELD one-time ciphertext relay client. No automatic route or authority.
Actual reviewed literal ROUTE and exact owner approvals required. Never uploads raw.
"""
import base64,hashlib,json,os,re,resource,signal,ssl,stat,subprocess,sys,tarfile,time,urllib.request
from pathlib import Path
ROUTE=None # separately reviewed literal URL/id/expiry/recipient-cert SHA, no token
CUT=1798250217;CHUNK=1024**2;CAP=128*1024**2
SITE=Path('/opt/dawn-dev/cache-cipher-transfer-v1')
EXPORT=Path('/opt/dawn-dev/cache-offline-export-v1');APK=Path('/opt/dawn-dev/cache-offline-old-apk-v1')
FILES={'old-image.tar':EXPORT/'old-image.tar','export-receipt.json':EXPORT/'export-receipt.json','baseline-before.json':EXPORT/'baseline-before.json','baseline-after.json':EXPORT/'baseline-after.json','old-apk.raw':APK/'old-apk.raw','old-apk-receipt.json':APK/'receipt.json'}
ENV={'PATH':'/usr/bin:/bin','LANG':'C','LC_ALL':'C','HOME':'/nonexistent'}
def need(x):
 if not x:raise ValueError('HOLD exact encrypted transfer')
def sha(b):return hashlib.sha256(b).hexdigest()
def canon(x):return json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def parse(raw):
 def pairs(items):
  x={}
  for k,v in items:need(k not in x);x[k]=v
  return x
 x=json.loads(raw,object_pairs_hook=pairs,parse_constant=lambda k:(_ for _ in ()).throw(ValueError('nonfinite')));need(type(x) is dict and canon(x)==raw);return x
def hx(x):return type(x)is str and re.fullmatch('[a-f0-9]{64}',x) is not None
def attrs(a):return a.st_dev,a.st_ino,a.st_uid,a.st_gid,a.st_mode,a.st_nlink,a.st_size,a.st_ctime_ns,a.st_mtime_ns
def checkpath(p,uid,mode,limit):
 need(p.resolve(strict=True)==p)
 for d in p.parents:
  a=d.lstat();need(stat.S_ISDIR(a.st_mode) and a.st_uid in (0,uid) and not a.st_mode&0o022 and not {'system.posix_acl_access','system.posix_acl_default'}&set(os.listxattr(d)))
 fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK);a=os.fstat(fd)
 try:
  need(stat.S_ISREG(a.st_mode) and a.st_uid==uid and stat.S_IMODE(a.st_mode)==mode and a.st_nlink==1 and 0<a.st_size<=limit and attrs(a)==attrs(p.lstat()) and not {'system.posix_acl_access','system.posix_acl_default'}&set(os.listxattr(fd)));return os.fdopen(fd,'rb'),a
 except BaseException:os.close(fd);raise
def read(p,uid,mode,limit):
 f,a=checkpath(p,uid,mode,limit)
 with f:
  b=f.read(limit+1);need(len(b)==a.st_size and attrs(a)==attrs(os.fstat(f.fileno()))==attrs(p.lstat()));return b
def write(p,b,mode=0o600):
 with os.fdopen(os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,mode),'wb') as f:f.write(b);f.flush();os.fsync(f.fileno())
def command(args,raw=None,limit=16384):
 p=subprocess.run(['/usr/bin/openssl',*args],input=raw,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=20,env=ENV,check=False);need(p.returncode==0 and 0<len(p.stdout)<=limit);return p.stdout
def freshdir(p):
 need(not os.path.lexists(p));p.mkdir(mode=0o700);need(p.resolve(strict=True)==p and stat.S_IMODE(p.stat().st_mode)==0o700)
def route(cleanup=False):
 need(type(cleanup)is bool and type(ROUTE)is dict and set(ROUTE)=={'origin','id','expires','cleanup_until','recipient_cert_sha256','sender_pin','owner_pin'})
 r=ROUTE;need(re.fullmatch(r'https://[a-z0-9.-]+\.chatgpt\.site',r['origin']) is not None and re.fullmatch('[a-f0-9]{32}',r['id']) is not None and all(hx(r[k]) for k in ('recipient_cert_sha256','sender_pin','owner_pin')) and r['sender_pin']!=r['owner_pin'] and type(r['expires'])is type(r['cleanup_until'])is int and r['expires']<=CUT and r['expires']<=r['cleanup_until']<=r['expires']+3600 and time.time()<(r['cleanup_until'] if cleanup else r['expires']))
 return r
def prepare(p,owner):
 freshdir(p);k=p/'signing.pem';write(k,command(['genpkey','-algorithm','ED25519']))
 pub=command(['pkey','-in',str(k),'-pubout','-outform','DER']);need(len(pub)==44);write(p/'signing.pub.der',pub)
 print('PUBLIC SPKI SHA256',sha(pub));b64=base64.b64encode(pub).decode()
 for i in range(0,len(b64),44):print(b64[i:i+44])
 if owner:
  k=p/'recipient.pem';write(k,command(['genpkey','-algorithm','EC','-pkeyopt','ec_paramgen_curve:prime256v1']))
  cert=command(['req','-new','-x509','-key',str(k),'-subj','/CN=one-time-cache-recipient','-days','1']);write(p/'recipient.crt',cert)
  print('LOCAL PUBLIC CERT SHA256',sha(cert))
 # Private signing and recipient keys never printed/transmitted.
def frame(r,role,method,path,ts,nonce,size,digest):return '\n'.join(['dawn-cache-cipher-relay-v1',r['id'],role,method,path,str(ts),nonce,str(size),digest]).encode()
class NoRedirect(urllib.request.HTTPRedirectHandler):
 def redirect_request(self,*_args,**_kwargs):raise ValueError('HOLD redirect')
def request(r,key,role,method,op,data=b'',limit=16384):
 need(type(data)is bytes and len(data)<=CHUNK and re.fullmatch(r'(recipient|manifest|seal|ack|cleanup|chunk/(0|[1-9][0-9]{0,2}))',op) is not None)
 need(time.time()<r['expires'] or (role=='owner' and op=='cleanup' and time.time()<r['cleanup_until']))
 path='/v1/'+r['id']+'/'+op;ts=int(time.time());nonce=os.urandom(16).hex();h=sha(data)
 msg=frame(r,role,method,path,ts,nonce,len(data),h)
 # Ed25519 OpenSSL one-shot needs seekable message source; anonymous memfd.
 fd=os.memfd_create('dawn-transfer-sign-frame',os.MFD_CLOEXEC)
 try:
  os.write(fd,msg);os.lseek(fd,0,os.SEEK_SET)
  p=subprocess.run(['/usr/bin/openssl','pkeyutl','-sign','-rawin','-inkey',str(key),'-in','/proc/self/fd/'+str(fd)],stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,pass_fds=(fd,),env=ENV,timeout=10,check=False);need(p.returncode==0 and len(p.stdout)==64);sig=p.stdout.hex()
 finally:os.close(fd)
 hds={'X-Transfer-Timestamp':str(ts),'X-Transfer-Nonce':nonce,'X-Transfer-Size':str(len(data)),'X-Transfer-SHA256':h,'X-Transfer-Signature':sig}
 req=urllib.request.Request(r['origin']+path,data=None if method=='GET' else data,headers=hds,method=method)
 opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect(),urllib.request.HTTPSHandler(context=ssl.create_default_context()))
 with opener.open(req,timeout=30) as z:
  need(z.status==200 and z.geturl()==r['origin']+path);b=z.read(limit+1);need(len(b)<=limit);return b
def stream_sha(p,uid,mode,limit):
 f,a=checkpath(p,uid,mode,limit);h=hashlib.sha256();n=0
 with f:
  while True:
   b=f.read(1024**2)
   if not b:break
   n+=len(b);need(n<=limit);h.update(b)
  need(n==a.st_size and attrs(a)==attrs(os.fstat(f.fileno()))==attrs(p.lstat()))
 return h.hexdigest(),n
def source_inventory():
 for p,names in ((EXPORT,{'old-image.tar','export-receipt.json','baseline-before.json','baseline-after.json'}),(APK,{'old-apk.raw','receipt.json'})):
  a=p.lstat();need(p.resolve(strict=True)==p and a.st_uid==a.st_gid==0 and stat.S_ISDIR(a.st_mode) and stat.S_IMODE(a.st_mode)==0o700 and set(os.listdir(p))==names and not {'system.posix_acl_access','system.posix_acl_default'}&set(os.listxattr(p)))
 records={k:dict(zip(('sha256','size'),stream_sha(p,0,0o600,CAP))) for k,p in FILES.items()};need(sum(x['size'] for x in records.values())+1024**2<=CAP)
 rec=parse(read(FILES['export-receipt.json'],0,0o600,65536));apk=parse(read(FILES['old-apk-receipt.json'],0,0o600,65536))
 need(type(rec['observed_at']) is type(apk['observed_at']) is int and 0<rec['observed_at']<=apk['observed_at']<=int(time.time())<CUT)
 need(rec['schema']=='dawn-cache-old-export-evidence-v1' and apk['schema']=='dawn-cache-old-apk-capture-evidence-v1' and rec['old_archive_sha256']==records['old-image.tar']['sha256'] and rec['old_archive_bytes']==records['old-image.tar']['size'] and rec['baseline_sha256']==records['baseline-before.json']['sha256']==records['baseline-after.json']['sha256'] and rec['old_apk_sha256']==records['old-apk.raw']['sha256']==apk['old_apk_sha256'] and apk['export_receipt_sha256']==records['export-receipt.json']['sha256'] and apk['baseline_sha256']==rec['baseline_sha256'] and apk['old_image_id']==rec['old_image_id'] and apk['old_apk_bytes']==records['old-apk.raw']['size'] and all(x['evidence_only'] is True and x['independent_attestation'] is x['release_signed'] is x['deployment_authority'] is False for x in (rec,apk)))
 return records
def encrypt(p,cert,records):
 out=p/'evidence.cms';need(not os.path.lexists(out));write(p/'recipient.crt',cert)
 raw=canon(dict(schema='dawn-cache-cipher-inner-v1',files=records,evidence_only=True,deployment_authority=False))
 # Stream tar directly to authenticated CMS. No plaintext bundle file.
 with os.fdopen(os.open(out,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),'wb') as f:
  lim=lambda:resource.setrlimit(resource.RLIMIT_FSIZE,(CAP,CAP))
  proc=subprocess.Popen(['/usr/bin/openssl','cms','-encrypt','-aes-256-gcm','-binary','-stream','-outform','DER','-recip',str(p/'recipient.crt')],stdin=subprocess.PIPE,stdout=f,stderr=subprocess.DEVNULL,env=ENV,preexec_fn=lim)
  try:
   with tarfile.open(fileobj=proc.stdin,mode='w|') as t:
    import io
    a=tarfile.TarInfo('manifest.json');a.size=len(raw);a.mode=0o600;t.addfile(a,io.BytesIO(raw))
    for n,path in FILES.items():
     h,st=checkpath(path,0,0o600,CAP)
     with h:
      need(st.st_size==records[n]['size']);a=tarfile.TarInfo(n);a.size=st.st_size;a.mode=0o600;t.addfile(a,h);need(attrs(st)==attrs(os.fstat(h.fileno()))==attrs(path.lstat()))
   proc.stdin.close();need(proc.wait(timeout=60)==0)
  except BaseException:proc.kill();proc.wait();raise
  f.flush();os.fsync(f.fileno())
 need(source_inventory()==records);return out
def upload(p):
 r=route();key=p/'signing.pem';q,a=checkpath(key,0,0o600,8192);q.close();pub=command(['pkey','-in',str(key),'-pubout','-outform','DER']);need(sha(pub)==r['sender_pin']);need(not os.path.lexists(p/'upload-attempt.json'))
 records=source_inventory();need(os.statvfs(p).f_bavail*os.statvfs(p).f_frsize>=sum(x['size'] for x in records.values())+8*1024**2);print('EXACT PRIVATE RECEIPT HASHES ONLY',records['export-receipt.json']['sha256'],records['old-apk-receipt.json']['sha256'])
 need(input('UPLOAD EXACT ENCRYPTED CACHE EVIDENCE ONLY\n> ')=='UPLOAD EXACT ENCRYPTED CACHE EVIDENCE ONLY');write(p/'upload-attempt.json',canon(dict(id=r['id'],source_receipts=[records['export-receipt.json']['sha256'],records['old-apk-receipt.json']['sha256']])))
 cert=request(r,key,'sender','GET','recipient',limit=8192);need(sha(cert)==r['recipient_cert_sha256']);out=encrypt(p,cert,records)
 chunks=[];total=0;h=hashlib.sha256()
 with out.open('rb') as f:
  while b:=f.read(CHUNK):
   total+=len(b);need(total<=CAP and len(chunks)<128);h.update(b);chunks.append(dict(index=len(chunks),size=len(b),sha256=sha(b)))
 m=dict(schema='dawn-cache-cipher-manifest-v1',transfer_id=r['id'],total_bytes=total,ciphertext_sha256=h.hexdigest(),chunks=chunks);raw=canon(m);mh=sha(raw);need(parse(request(r,key,'sender','POST','manifest',raw))=={'manifest_sha256':mh})
 with out.open('rb') as f:
  for c in chunks:
   b=f.read(c['size']);need(len(b)==c['size'] and sha(b)==c['sha256']);v=parse(request(r,key,'sender','PUT','chunk/'+str(c['index']),b));need(v.get('stored') is True and v.get('index')==c['index'])
  need(f.read(1)==b'')
 s=parse(request(r,key,'sender','POST','seal',canon({'manifest_sha256':mh})));need(s['sealed'] is True and s['manifest_sha256']==mh and s['ciphertext_sha256']==m['ciphertext_sha256']);print('SEALED CIPHERTEXT ONLY',mh,m['ciphertext_sha256'],total)
def cms_gcm_stream(f,size):
 # Exact OpenSSL streaming AuthEnvelopedData / AES-256-GCM profile.
 # Inspect complete BER structure without loading ciphertext into memory.
 need(type(size)is int and 0<size<=CAP)
 def raw(n):
  need(type(n)is int and 0<=n<=65536 and f.tell()+n<=size);b=f.read(n);need(len(b)==n);return b
 def tlv(tag,limit,indef=False):
  need(raw(1)==bytes([tag]));a=raw(1)[0]
  if a==128:need(indef);return None
  if a<128:n=a
  else:
   k=a&127;need(1<=k<=4);b=raw(k);need(b[0]!=0);n=int.from_bytes(b,'big');need(n>=128)
  need(n<=limit and f.tell()+n<=size);return n
 def exact(tag,value):
  n=tlv(tag,len(value));need(n==len(value) and raw(n)==value)
 def indefinite(tag):
  need(tlv(tag,CAP,True) is None)
 indefinite(0x30);exact(6,bytes.fromhex('2a864886f70d0109100117'));indefinite(0xa0);indefinite(0x30);exact(2,b'\x00')
 n=tlv(0x31,16384);need(n>0);raw(n) # RecipientInfo bounded; OpenSSL verifies actual recipient.
 indefinite(0x30);exact(6,bytes.fromhex('2a864886f70d010701'))
 a=tlv(0x30,64);end=f.tell()+a;exact(6,bytes.fromhex('60864801650304012e'))
 b=tlv(0x30,32);pe=f.tell()+b;n=tlv(4,12);need(n==12);raw(n);exact(2,b'\x10');need(f.tell()==pe==end)
 indefinite(0xa0);count=0;total=0
 while True:
  tag=raw(1)[0]
  if tag==0:need(raw(1)==b'\x00');break
  need(tag==4);f.seek(-1,os.SEEK_CUR);n=tlv(4,1024**2);need(n>0);count+=1;total+=n;need(count<=65536 and total<=CAP);f.seek(n,os.SEEK_CUR)
 need(count>0 and total>0 and raw(2)==b'\x00\x00')
 n=tlv(4,16);need(n==16);raw(n) # AuthEnvelopedData ICV; decrypt performs authentication.
 need(raw(6)==b'\x00'*6 and f.tell()==size and not f.read(1));return True
def download(p):
 r=route();uid=os.getuid();key=p/'signing.pem';q,a=checkpath(key,uid,0o600,8192);q.close();public=command(['pkey','-in',str(key),'-pubout','-outform','DER']);need(sha(public)==r['owner_pin'])
 need(not os.path.lexists(p/'download-attempt.json'))
 # Owner enters separately observed site receipt hashes, not from destination.
 er=input('SITE EXPORT RECEIPT SHA256: ').strip();ar=input('SITE APK RECEIPT SHA256: ').strip();sm=input('SITE SEALED MANIFEST SHA256: ').strip();sc=input('SITE SEALED CIPHERTEXT SHA256: ').strip();need(all(hx(x) for x in (er,ar,sm,sc)))
 need(input('RECEIVE EXACT ENCRYPTED CACHE EVIDENCE ONLY\n> ')=='RECEIVE EXACT ENCRYPTED CACHE EVIDENCE ONLY')
 write(p/'download-attempt.json',canon(dict(id=r['id'],site_export_receipt=er,site_apk_receipt=ar,site_sealed_manifest=sm,site_sealed_ciphertext=sc)))
 meta=parse(request(r,key,'owner','GET','manifest'));m=meta['manifest'];mh=meta['manifest_sha256'];need(mh==sm and m['ciphertext_sha256']==sc and set(m)=={'schema','transfer_id','total_bytes','ciphertext_sha256','chunks'} and sha(canon(m))==mh and m['schema']=='dawn-cache-cipher-manifest-v1' and m['transfer_id']==r['id'] and type(m['total_bytes'])is int and 0<m['total_bytes']<=CAP and hx(m['ciphertext_sha256']) and type(m['chunks'])is list and 0<len(m['chunks'])<=128)
 need(os.statvfs(p).f_bavail*os.statvfs(p).f_frsize>=3*m['total_bytes']+8*1024**2)
 out=p/'received.cms';h=hashlib.sha256();n=0
 with os.fdopen(os.open(out,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),'wb') as f:
  for i,c in enumerate(m['chunks']):
   need(set(c)=={'index','size','sha256'} and type(c['index'])is int and c['index']==i and type(c['size'])is int and 0<c['size']<=CHUNK and hx(c['sha256']) and (i==len(m['chunks'])-1 or c['size']==CHUNK))
   b=request(r,key,'owner','GET','chunk/'+str(i),limit=CHUNK);need(len(b)==c['size'] and sha(b)==c['sha256']);n+=len(b);need(n<=CAP);h.update(b);f.write(b)
  need(n==m['total_bytes'] and h.hexdigest()==m['ciphertext_sha256']);f.flush();os.fsync(f.fileno())
 cert=read(p/'recipient.crt',uid,0o600,8192);need(sha(cert)==r['recipient_cert_sha256'])
 private=p/'recipient.pem';q,a=checkpath(private,uid,0o600,8192);q.close()
 tar=p/'authenticated.tar'
 src,st=checkpath(out,uid,0o600,CAP)
 with src:
  need(st.st_size==n and cms_gcm_stream(src,n));src.seek(0);ch=hashlib.sha256()
  while block:=src.read(1024**2):ch.update(block)
  need(ch.hexdigest()==sc and attrs(st)==attrs(os.fstat(src.fileno()))==attrs(out.lstat()));src.seek(0)
  with os.fdopen(os.open(tar,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),'wb') as f:
   lim=lambda:resource.setrlimit(resource.RLIMIT_FSIZE,(CAP,CAP));z=subprocess.run(['/usr/bin/openssl','cms','-decrypt','-binary','-inform','DER','-recip',str(p/'recipient.crt'),'-inkey',str(private),'-in','/proc/self/fd/'+str(src.fileno())],stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.DEVNULL,env=ENV,timeout=60,preexec_fn=lim,pass_fds=(src.fileno(),));need(z.returncode==0 and attrs(st)==attrs(os.fstat(src.fileno()))==attrs(out.lstat()));f.flush();os.fsync(f.fileno())
 dest=p/'verified-evidence';freshdir(dest);names={};sizes=0;expected=set(FILES)|{'manifest.json'}
 with tarfile.open(tar,'r:') as t:
  for a in t:
   need(a.name in expected and a.name not in names and a.isreg() and 0<a.size<=CAP);sizes+=a.size;need(sizes<=CAP);h=hashlib.sha256();n=0
   with os.fdopen(os.open(dest/a.name,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),'wb') as f:
    q=t.extractfile(a);need(q is not None)
    while b:=q.read(1024**2):n+=len(b);need(n<=a.size);h.update(b);f.write(b)
    need(n==a.size);f.flush();os.fsync(f.fileno())
   names[a.name]=dict(sha256=h.hexdigest(),size=n)
 need(set(names)==expected)
 inner=parse(read(dest/'manifest.json',uid,0o600,65536));del names['manifest.json'];need(inner==dict(schema='dawn-cache-cipher-inner-v1',files=names,evidence_only=True,deployment_authority=False))
 need(names['export-receipt.json']['sha256']==er and names['old-apk-receipt.json']['sha256']==ar)
 ex=parse(read(dest/'export-receipt.json',uid,0o600,65536));ak=parse(read(dest/'old-apk-receipt.json',uid,0o600,65536));need(ex['schema']=='dawn-cache-old-export-evidence-v1' and ak['schema']=='dawn-cache-old-apk-capture-evidence-v1' and ex['old_archive_sha256']==names['old-image.tar']['sha256'] and ex['old_archive_bytes']==names['old-image.tar']['size'] and ex['baseline_sha256']==names['baseline-before.json']['sha256']==names['baseline-after.json']['sha256'] and ex['old_apk_sha256']==names['old-apk.raw']['sha256']==ak['old_apk_sha256'] and ak['export_receipt_sha256']==er and ak['baseline_sha256']==ex['baseline_sha256'] and ak['old_image_id']==ex['old_image_id'] and ak['old_apk_bytes']==names['old-apk.raw']['size'] and all(x['evidence_only'] is True and x['independent_attestation'] is x['release_signed'] is x['deployment_authority'] is False for x in (ex,ak)))
 print('VERIFIED PRIVATE SOURCE EVIDENCE ONLY',mh,m['ciphertext_sha256'],m['total_bytes'])
 need(input('ACK VERIFIED EVIDENCE AND CLOSE RELAY\n> ')=='ACK VERIFIED EVIDENCE AND CLOSE RELAY')
 ack=parse(request(r,key,'owner','POST','ack',canon({'manifest_sha256':mh,'ciphertext_sha256':m['ciphertext_sha256']})));need(ack=={'closed':True,'live_ciphertext_zero_observed':True,'independent_native_readback_required':True,'physical_erasure_verified':False});print('RELAY CLOSED; INDEPENDENT CLEANUP READBACK REQUIRED')
def main():
 need(sys.flags.isolated==1 and sys.dont_write_bytecode and sys.stdin.isatty() and sys.stdout.isatty());os.umask(0o077)
 signal.signal(signal.SIGALRM,lambda *_:(_ for _ in ()).throw(TimeoutError('HOLD transfer deadline')));signal.alarm(1500)
 if sys.argv[1:]!=['--cleanup-owner']:need(time.time()<CUT)
 if sys.argv[1:]==['--prepare-sender']:
  need(os.getuid()==os.geteuid()==0 and input('PREPARE ONE-TIME PUBLIC SENDER ONLY\n> ')=='PREPARE ONE-TIME PUBLIC SENDER ONLY');prepare(SITE,False)
 elif sys.argv[1:]==['--prepare-owner']:
  need(os.getuid()==os.geteuid()!=0 and input('PREPARE ONE-TIME RECIPIENT ONLY\n> ')=='PREPARE ONE-TIME RECIPIENT ONLY');prepare(Path.home()/'p0-cache-cipher-owner-v1',True)
 elif sys.argv[1:]==['--upload']:
  need(os.getuid()==os.geteuid()==0);upload(SITE)
 elif sys.argv[1:]==['--download']:
  need(os.getuid()==os.geteuid()!=0);download(Path.home()/'p0-cache-cipher-owner-v1')
 elif sys.argv[1:]==['--cleanup-owner']:
  need(os.getuid()==os.geteuid()!=0 and input('CLOSE EXACT CIPHERTEXT RELAY ONLY\n> ')=='CLOSE EXACT CIPHERTEXT RELAY ONLY');r=route(True);p=Path.home()/'p0-cache-cipher-owner-v1';k=p/'signing.pem';q,a=checkpath(k,os.getuid(),0o600,8192);q.close();need(sha(command(['pkey','-in',str(k),'-pubout','-outform','DER']))==r['owner_pin']);v=parse(request(r,k,'owner','POST','cleanup',canon({'transfer_id':r['id']})));need(v=={'closed':True,'live_ciphertext_zero_observed':True,'independent_native_readback_required':True,'physical_erasure_verified':False});print('RELAY CLOSED; INDEPENDENT CLEANUP READBACK REQUIRED')
 else:raise ValueError('HOLD unknown exact mode')
if __name__=='__main__':
 try:main()
 except Exception:raise SystemExit('HOLD exact encrypted transfer; preserve private evidence, no retry')
