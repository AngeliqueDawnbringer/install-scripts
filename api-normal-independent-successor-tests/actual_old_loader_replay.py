"""Replay actual signed #137 full loader with only disposable path custody."""
import hashlib,base64,re,pathlib,types,sys,ast
from unittest.mock import patch
P=pathlib.Path
def sha(x):return hashlib.sha256(x).hexdigest()
def need(ok):
 if not ok:raise RuntimeError('ACTUAL_SIGNED_OLD_LOADER_FIXTURE_HOLD')
raw=P(sys.argv[1]).read_bytes();entry=P(sys.argv[2]).read_bytes();mode=sys.argv[3]
need(sha(raw)=='9602b263492132d6181d4bf33ff4566a97bde4ef72ca007bbd2f8543f53a97e6')
root=P('/var/lib/dawn-rollout/api')
files={}
def add(path,b):
 need(path not in files);files[path]=b
for pattern in (rb'base64 -d > "\$package/(candidate/[^"\n]+)" <<\x27([^\x27\n]+)\x27\n(.*?)\n\2\n',rb'base64 -d > "\$package/normal-settled-successor/(normal-roll.py|normal-controller-v3/[^"\n]+)" <<\x27([^\x27\n]+)\x27\n(.*?)\n\2\n'):
 # Only exact unpack_api() and old normal commissioning blocks; some
 # historical staged functions may contain same member names.
 block=raw.split(b'unpack_api() {\n',1)[1].split(b'\n}\n',1)[0] if b'candidate/' in pattern else raw.split(b'unpack_api_normal_settled_successor() {\n',1)[1].split(b'\n}\n',1)[0]
 for m in re.finditer(pattern,block,re.S):
  name=m[1].decode();name='typed-controller-v1/'+name.split('/',1)[1] if name.startswith('candidate/') else 'roll.py' if name=='normal-roll.py' else name
  add(root/name,base64.b64decode(m[3]))
need(sha(files[root/'roll.py'])=='438593b485adf8a989cb6b455031a1a65e3bbbe78df38e2ae0062777bba42442')
need(sha(files[root/'normal-controller-v3/SHA256SUMS'])=='67ccad2128492c7d9e1a9627bdba2c8d03ffe29a1ffc238bf152583e95a6d5fc')
need(sha(files[root/'typed-controller-v1/SHA256SUMS'])=='6550599af88e12e28cb19f063c3f815b129169bf0b2235a16684aed6b82db845')
def read(p,*a):return files[P(p)]
def iterdir(p):return iter(x for x in files if x.parent==p)
wrapper=types.ModuleType('actual_old_normal');wrapper.__file__=str(root/'roll.py')
exec(compile(files[root/'roll.py'],wrapper.__file__,'exec'),wrapper.__dict__)
wrapper.trusted_read=read
load=wrapper.load
def custody_load(name,path,b):
 m=load(name,path,b)
 if name=='api_normal_original_loader':m.trusted_read=read
 return m
wrapper.load=custody_load
m=types.ModuleType('fixture_successor_entry');m.__file__='normal-successor-entry.py'
exec(compile(entry,m.__file__,'exec'),m.__dict__)
args=['normal-successor-entry.py']+([] if mode=='none' else [mode]);sys.argv=args
with patch.object(P,'iterdir',iterdir):
 if mode=='--unfixed':
  try:wrapper.load_all()
  except KeyError as exc:need(exc.args==('--unfixed',))
  else:raise AssertionError('original loader accepted wrong role')
 elif mode=='--error':
  # Actual old loader authenticates module closure; corrupt one member.
  key=root/'typed-controller-v1/canonical-roll.py';files[key]+=b'x'
  try:m.installed_package(wrapper)
  except RuntimeError: pass
  else:raise AssertionError('corrupt exact old source accepted')
 else:
  value=m.installed_package(wrapper);need(value[1].role=='api' and value[1].repo=='dawnbringer-api' and len(value[6])==15)
  value[-1]()
need(sys.argv is args)
print('ACTUAL_SIGNED_OLD_LOADER_PASS')
