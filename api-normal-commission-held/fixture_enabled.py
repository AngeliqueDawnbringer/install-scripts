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

# Sole proposed public source selector. Existing V19 wrapper is restored
# exactly for historical fixture replay; never execute a public commission
# against a real host from this fixture module.
PUBLIC_BASE='c8f7eb2f5fe73742975d03b092c199fff701ad64aa9a11addf711cff24fd1bd9'
SELECTOR=b'    if [[ ${1-} = api && ${2-} = --commission-normal ]]; then\n        shift 2\n        api_normal_commission_held "$@"\n        return\n    fi\n'
MAIN=b'\nmain() {\n'
ANCHOR=b'    if [[ ${1-} = api && ${2-} = --receive-check-normal ]]; then\n'
def public_block(data):
 # Keep actual public root/self-byte loader exactly the established V19
 # read-only entry pattern; only fixed destination/command/source hash differ.
 fragment=unpack_fragment(data).replace(b'unpack_fixture_commission()',b'unpack_api_normal_commission_held()').replace(b'FIXTURE_COMMISSION_',b'NORMAL_COMMISSION_HELD_')
 fn=b"""api_normal_commission_held() (
    [[ $# -le 1 ]] || return 2
    if [[ $# = 1 ]]; then case "$1" in --verbose|--debug) ;; *) return 2;; esac; fi
    local ready=true
    if [[ $ready != true ]]; then
        echo 'HOLD_API_NORMAL_SOURCE_COMMISSION_NOT_AUTHORIZED; no source, role, vault or timer action' >&2
        return 1
    fi
    [[ $EUID = 0 ]] || return 2
    [[ -d /root && ! -L /root ]]
    work=$(mktemp -d /root/.dawn-route-app.XXXXXXXX)
    trap 'rm -rf -- "$work"' EXIT
    unpack_api "$work"
    unpack_api_receive_held "$work"
    unpack_api_fresh_receive "$work"
    unpack_api_normal_commission_held "$work"
"""
 # Use exact original V19 self loader text, fixed independently authenticated
 # byte snapshot from the original wrapper; this constant matches its line.
 fn+=PUBLIC_EXEC.replace(b'normal-receive/normal-entry.py',b'normal-commission/normal-entry.py').replace(b'5783b22af5ee482e0436af5ae036c079060d99a678ea0dc150aa74084b913ff4',sha(data['normal-entry.py']).encode()).replace(b' "$@"',b' --commission "$@"')+b'\n)\n'
 return fragment+fn
def public_wrapper(base,data):
 if sha(base)!=PUBLIC_BASE:raise RuntimeError('PUBLIC_BASE')
 return replace(replace(base,MAIN,b'\n'+public_block(data)+b'main() {\n'),ANCHOR,SELECTOR+ANCHOR)
def restore_public(raw,data):
 original=replace(replace(raw,b'\n'+public_block(data)+b'main() {\n',MAIN),SELECTOR,b'')
 if sha(original)!=PUBLIC_BASE or public_wrapper(original,data)!=raw:raise RuntimeError('PUBLIC_CLOSURE')
 return original

PUBLIC_EXEC=b'    /usr/bin/python3 -I -B -c \'import hashlib,os,stat,sys; p=sys.argv[1]; expected=sys.argv[2]; fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK); a=os.fstat(fd); f=os.fdopen(fd,\'"\'"\'rb\'"\'"\'); b=f.read(65537); z=os.fstat(f.fileno()); q=os.lstat(p); ident=lambda x:(x.st_dev,x.st_ino,x.st_size,x.st_mode,x.st_uid,x.st_gid,x.st_mtime_ns,x.st_ctime_ns,x.st_nlink); ok=stat.S_ISREG(a.st_mode) and a.st_uid==a.st_gid==0 and a.st_nlink==1 and not a.st_mode&0o022 and 0<a.st_size<=65536 and len(b)==a.st_size and ident(a)==ident(z)==ident(q) and hashlib.sha256(b).hexdigest()==expected; f.close(); ok or sys.exit(2); sys.argv=[p,*sys.argv[3:]]; __file__=p; SELF_RAW=b; SELF_SHA=expected; exec(compile(b,p,\'"\'"\'exec\'"\'"\'),globals())\' "$work/normal-receive/normal-entry.py" 5783b22af5ee482e0436af5ae036c079060d99a678ea0dc150aa74084b913ff4 "$@"'
