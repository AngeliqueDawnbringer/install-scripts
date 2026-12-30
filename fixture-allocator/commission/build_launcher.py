import pathlib,hashlib,tarfile,io,gzip,base64
R=pathlib.Path(__file__).resolve().parent;P=R/'payload'
files={p.name:p.read_bytes() for p in P.iterdir() if p.is_file() and p.name!='PAYLOAD.SHA256SUMS'}
manifest=b''.join((hashlib.sha256(b).hexdigest()+'  '+n+'\n').encode() for n,b in sorted(files.items()))
files['PAYLOAD.SHA256SUMS']=manifest
out=io.BytesIO()
with tarfile.open(fileobj=out,mode='w',format=tarfile.USTAR_FORMAT) as t:
 for name,b in sorted(files.items()):
  i=tarfile.TarInfo(name);i.mode=0o600;i.uid=i.gid=0;i.mtime=0;i.size=len(b);t.addfile(i,io.BytesIO(b))
raw=gzip.compress(out.getvalue(),mtime=0);pin=hashlib.sha256(raw).hexdigest();encoded=base64.b64encode(raw).decode()
head='''#!/bin/bash
# Single offline fixture allocator commissioning source candidate.
# Default read-only --check; --apply explicit local tty approval.
set -euo pipefail
umask 077
export PATH=/usr/bin:/bin:/usr/sbin:/sbin
[[ $EUID == 0 ]] || { echo 'Fixture commissioning HOLD: owner sudo required'; exit 1; }
[[ $(hostname -s) == drone1 ]] || { echo 'Fixture commissioning HOLD: dedicated Drone1 only'; exit 1; }
# Never use ambient download locations. Private ephemeral exact payload only.
work=$(mktemp -d /run/dawn-fixture-commission.XXXXXXXX)
cleanup(){
 local n
 for n in NAMES; do
  [[ ! -L "$work/$n" && -f "$work/$n" ]] && rm -- "$work/$n" || true
 done
 rmdir -- "$work/docker-empty" 2>/dev/null || true
 rmdir -- "$work" 2>/dev/null || true
}
trap cleanup EXIT
/usr/bin/python3 -I -B - "$work" <<'PY_PAYLOAD'
import pathlib,sys,base64,hashlib,gzip,tarfile,io,os,stat
p=pathlib.Path(sys.argv[1]);raw=base64.b64decode('ENCODED',validate=True)
def need(x):
 if not x:raise SystemExit('Fixture commissioning HOLD: embedded package identity')
need(hashlib.sha256(raw).hexdigest()=='PIN')
a=p.lstat();need(p.resolve(strict=True)==p and a.st_uid==a.st_gid==0 and stat.S_IMODE(a.st_mode)==0o700 and not list(p.iterdir()))
data=gzip.decompress(raw);need(len(data)<4*1024*1024)
expected=set(EXPECTED)
values={}
with tarfile.open(fileobj=io.BytesIO(data),mode='r:') as t:
 for m in t:
  need(m.name in expected and m.name not in values and m.isfile() and m.uid==m.gid==0 and m.mode==0o600 and not m.pax_headers and not m.linkname and 0<m.size<1048576)
  values[m.name]=t.extractfile(m).read()
 need(set(values)==expected and len(data)-t.offset>=1024 and not any(data[t.offset:]))
manifest=values['PAYLOAD.SHA256SUMS'];need(manifest==b''.join((hashlib.sha256(values[n]).hexdigest()+'  '+n+'\\n').encode() for n in sorted(expected-{'PAYLOAD.SHA256SUMS'})))
d=os.open(p,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
try:
 for n,b in values.items():
  fd=os.open(n,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=d)
  try:
   need(os.write(fd,b)==len(b));os.fsync(fd)
  finally:os.close(fd)
 os.fsync(d)
finally:os.close(d)
PY_PAYLOAD
/usr/bin/python3 -I -B "$work/commission.py" "$@"
'''
head=head.replace('NAMES',' '.join(sorted(files))).replace('ENCODED',encoded).replace('PIN',pin).replace('EXPECTED',repr(sorted(files)))
(R/'install-fixture-allocator.sh').write_text(head);(R/'install-fixture-allocator.sh').chmod(0o755)
print(pin,hashlib.sha256(head.encode()).hexdigest())
