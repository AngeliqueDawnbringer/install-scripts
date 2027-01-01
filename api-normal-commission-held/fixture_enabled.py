"""Generate exact enabled bytes only within disposable test tree. Never publish or execute on host."""
from pathlib import Path
import ast,base64,hashlib,re
def sha(x):return hashlib.sha256(x).hexdigest()
def replace(data,old,new):
 if data.count(old)!=1:raise RuntimeError('EXACT_REPLACEMENT_REQUIRED')
 return data.replace(old,new)
BASE_PACKAGE='a02cd7d0bc72b281dc8502286fe49776622e91dd3d3ed6d163b00400e5772735'
BASE_ENTRY='84eed053ad00675e356615e4340056eb54f8ec07127a60f14d707cc41cf486af'
BASE_ROLL='03115e106e1990b07eee1c67721ff74d3a8899c90565f45479f616a6b3e0c52e'
BASE_ADOPT='d5c7bc65ae041f555fb6c00fdddfc6423f77e8f5f47b5dcb7ffdddcf3bf79230'
BASE_PREFETCH='1db4fd919db499c84c45de34f1d3ff6db54572df2f2e704d5a9afcb45a5ae7ff'
def enable(src):
 src=Path(src);pkg=src/'normal-controller-v1'
 entry=(src/'normal-entry.py').read_bytes();roll=(src/'normal-roll.py').read_bytes();adopt=(src/'normal-adopt.py').read_bytes();prefetch=(src/'normal-prefetch.py').read_bytes()
 if tuple(map(sha,(entry,roll,adopt,prefetch,(pkg/'SHA256SUMS').read_bytes())))!=(BASE_ENTRY,BASE_ROLL,BASE_ADOPT,BASE_PREFETCH,BASE_PACKAGE):raise RuntimeError('BASE_CUSTODY')
 pins=ast.literal_eval(next(n.value for n in ast.parse(entry).body if isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name) and n.targets[0].id=='NORMAL_MEMBERS'))
 data={n:(pkg/n).read_bytes() for n in pins}
 if {p.name for p in pkg.iterdir()}!=set(pins)|{'SHA256SUMS'} or any(sha(b)!=pins[n] for n,b in data.items()):raise RuntimeError('BASE_CLOSURE')
 for n in ('normal_apply.py','normal_builder.py','normal_runtime.py'):
  data[n]=replace(data[n],b'READY=False',b'READY=True')
 now={n:sha(b) for n,b in data.items()}
 manifest=''.join(v+'  '+n+'\n' for n,v in sorted(now.items())).encode('ascii');newpkg=sha(manifest)
 data['SHA256SUMS']=manifest
 roll=replace(replace(roll,b'READY=False',b'READY=True'),BASE_PACKAGE.encode(),newpkg.encode())
 adopt=replace(replace(replace(adopt,b'READY=False',b'READY=True'),BASE_PACKAGE.encode(),newpkg.encode()),BASE_ROLL.encode(),sha(roll).encode())
 prefetch=replace(prefetch,b'READY=False',b'READY=True')
 entry=replace(entry,b'ADOPT_READY=False',b'ADOPT_READY=True')
 entry=replace(entry,repr(pins).encode(),repr(now).encode())
 for old,new in ((BASE_PACKAGE,newpkg),(BASE_ROLL,sha(roll)),(BASE_ADOPT,sha(adopt)),(BASE_PREFETCH,sha(prefetch))):entry=replace(entry,old.encode(),new.encode())
 # Clean-root failure is typed only during acquisition, not later observation.
 entry=replace(entry,b'import hashlib,json,os,pathlib,re,stat,subprocess,sys,time,types\n',b'import contextlib,hashlib,json,os,pathlib,re,stat,subprocess,sys,time,types\n')
 entry=replace(entry,b'   with C.stable_app_locks(adapter) as (fds,fence):\n',b"   stage('PAUSED_SOURCE_AND_LOCKS')\n   with contextlib.ExitStack() as stack:\n    try:fds,fence=stack.enter_context(C.stable_app_locks(adapter))\n    except FileNotFoundError:raise RuntimeError('API_NORMAL_PLAN_APP_LOCK_MISSING') from None\n")
 entry=replace(entry,b"reasons|={'INACTIVE_NOT_SELECTED'",b"reasons|={'APP_LOCK_MISSING','INACTIVE_NOT_SELECTED'")
 return {'normal-controller-v1/'+n:b for n,b in data.items()}|{'normal-entry.py':entry,'normal-roll.py':roll,'normal-adopt.py':adopt,'normal-prefetch.py':prefetch}
def unpack_fragment(data):
 block=['unpack_fixture_commission() {','    local package=$1','    mkdir -m700 -- "$package/normal-commission" "$package/normal-commission/normal-controller-v1"']
 for i,(n,b) in enumerate(sorted(data.items())):
  tag=f'FIXTURE_COMMISSION_{i}'
  block += [f'    base64 -d > "$package/normal-commission/{n}" <<\'{tag}\'',base64.encodebytes(b).decode().rstrip('\n'),tag]
 block += ['    (cd -- "$package/normal-commission"','        /usr/bin/sha256sum --strict --check --status <<\'FIXTURE_COMMISSION_SHA256\'']
 block += [sha(b)+'  '+n for n,b in sorted(data.items())]
 block += ['FIXTURE_COMMISSION_SHA256','    )','}']
 return ('\n'.join(block)+'\n').encode()
