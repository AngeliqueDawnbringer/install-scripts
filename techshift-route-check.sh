#!/bin/bash
# Fixed read-only TechShift route-status diagnosis for signed Edge #24.
set -eu
if (( EUID != 0 || $# != 0 )); then echo 'HOLD ROOT_OR_ARGUMENTS'; exit 1; fi
exec /usr/bin/python3 -IB - <<'PYTHON'
import fcntl, hashlib, json, os, re, stat, sys, types
from pathlib import Path
BASE=Path('/opt/dawn-edge-production')
REQUEST=Path('/var/lib/techshift-web-production/route-handoff.json')
LOCK=REQUEST.with_name('update.lock')
MANIFEST_SHA='a6750d4c4fcf2da385105e28101520bca948a3718e7df0e96640b4f5d4384632'
UPDATE_SHA='2e7f99e54d6019fa24e0656a2bb47384d2c9ac538950b8666e3ed8656e819505'
FILES={'update.py','update_contract.py','install-edge.py','install_integration.py','route_handoff.py','route_store.py','route_authority.py','route_runtime.py','route_local.py','edge/controller.py','edge/release.py','edge/runtime.py','edge/sites.py','edge/transaction.py'}
def need(ok):
    if not ok: raise ValueError()
def identity(st):
    return st.st_dev,st.st_ino,st.st_mode,st.st_uid,st.st_gid,st.st_nlink,st.st_size,st.st_mtime_ns,st.st_ctime_ns
def secure_open(p,private=False):
    for parent in p.parents:
        q=parent.lstat();need(stat.S_ISDIR(q.st_mode) and q.st_uid==0 and not q.st_mode&0o022)
    q=p.lstat()
    need(stat.S_ISREG(q.st_mode) and q.st_uid==0 and q.st_nlink==1 and not q.st_mode&0o022)
    if private:need(stat.S_IMODE(q.st_mode)==0o600 and q.st_gid==0)
    fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    try:need(identity(os.fstat(fd))==identity(q)==identity(p.lstat()))
    except BaseException:os.close(fd);raise
    return fd
def read(p,limit,private=False):
    with os.fdopen(secure_open(p,private),'rb') as f:
        q=os.fstat(f.fileno());need(0<q.st_size<=limit)
        raw=f.read(limit+1)
        need(len(raw)==q.st_size and identity(q)==identity(os.fstat(f.fileno()))==identity(p.lstat()))
        return raw
def pairs(xs):
    d={}
    for k,v in xs:need(k not in d);d[k]=v
    return d
def stable(raw):
    q=json.loads(raw,object_pairs_hook=pairs,parse_constant=lambda _:need(False))
    need(type(q) is dict and set(q)=={'schema','app','nonce','old','new','rollback'} and q['schema']=='dawn-edge-route-request-v1' and q['app']=='techshift' and q['rollback'] is False and type(q['old']) is dict and q['old']==q['new'] and q['old'].get('slot') in ('blue','green'))
def frames(e):
    out=[];t=e.__traceback__
    while t:
        f=t.tb_frame.f_code
        try:rel=str(Path(f.co_filename).relative_to(BASE))
        except ValueError:rel=''
        if rel in FILES and re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,79}|<module>|<lambda>|<genexpr>|<listcomp>|<dictcomp>|<setcomp>',f.co_name) and 1<=t.tb_lineno<=10000:
            out.append(rel+':'+f.co_name+':'+str(t.tb_lineno))
        t=t.tb_next
    return out[-12:]
def main():
    phase='SOURCE';fd=None
    try:
        manifest=read(BASE/'source-manifest.json',262144)
        b=read(BASE/'update.py',1048576)
        need(hashlib.sha256(manifest).hexdigest()==MANIFEST_SHA and hashlib.sha256(b).hexdigest()==UPDATE_SHA)
        phase='LOCK';fd=secure_open(LOCK,True);fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        phase='REQUEST';r=read(REQUEST,65536,True);stable(r)
        phase='ROUTE_STATUS'
        m=types.ModuleType('edge_diag');m.__file__=str(BASE/'update.py');sys.modules[m.__name__]=m
        sys.argv=[m.__file__,'route-status','--request',str(REQUEST)]
        os.environ['DAWN_EDGE_APP_LOCK_FDS']=str(fd)
        # Native exact source checks all sibling hashes; no cached module or
        # bytecode. Its normal status path uses only transient render scratch.
        exec(compile(b,m.__file__,'exec'),m.__dict__)
        m.main()
        phase='POSTCHECK';need(read(REQUEST,65536,True)==r and identity(os.fstat(fd))==identity(LOCK.lstat()))
        return 0,'PASS ROUTE_STATUS',[]
    except BaseException as e:
        kind=type(e).__name__
        if kind not in {'Hold','ValueError','RuntimeError','OSError','FileNotFoundError','PermissionError','BlockingIOError','CalledProcessError','TimeoutExpired','KeyError','TypeError','AssertionError','IndexError','AttributeError','SystemExit','KeyboardInterrupt','JSONDecodeError'}:kind='OtherError'
        return 1,'HOLD '+phase+' '+kind,frames(e)
    finally:
        if fd is not None:os.close(fd)
def entry():
    saved=(os.dup(1),os.dup(2))
    try:
        with open('/dev/null','wb') as sink:
            os.dup2(sink.fileno(),1);os.dup2(sink.fileno(),2)
            result=main()
            sys.stdout.flush();sys.stderr.flush()
    finally:
        for i,fd in enumerate(saved,1):os.dup2(fd,i);os.close(fd)
    rc,status,locations=result
    print(status)
    for line in locations:print(line)
    return rc
if __name__=='__main__':sys.exit(entry())
PYTHON
