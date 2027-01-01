#!/usr/bin/python3
"""Fixed read-only isolated-child diagnosis for exact signed Edge #24."""
import fcntl, os, re, stat, subprocess, sys
COMMON="import fcntl, hashlib, json, os, re, stat, sys, types\nfrom pathlib import Path\nBASE=Path('/opt/dawn-edge-production')\nREQUEST=Path('/var/lib/techshift-web-production/route-handoff.json')\nLOCK=REQUEST.with_name('update.lock')\nMANIFEST_SHA='a6750d4c4fcf2da385105e28101520bca948a3718e7df0e96640b4f5d4384632'\nUPDATE_SHA='2e7f99e54d6019fa24e0656a2bb47384d2c9ac538950b8666e3ed8656e819505'\nFILES={'update.py','update_contract.py','install-edge.py','install_integration.py','route_handoff.py','route_store.py','route_authority.py','route_runtime.py','route_local.py','edge/controller.py','edge/release.py','edge/runtime.py','edge/sites.py','edge/transaction.py'}\ndef need(ok):\n    if not ok: raise ValueError()\ndef identity(st):\n    return st.st_dev,st.st_ino,st.st_mode,st.st_uid,st.st_gid,st.st_nlink,st.st_size,st.st_mtime_ns,st.st_ctime_ns\ndef secure_open(p,private=False,readwrite=False):\n    for parent in p.parents:\n        q=parent.lstat();need(stat.S_ISDIR(q.st_mode) and q.st_uid==0 and not q.st_mode&0o022)\n    q=p.lstat()\n    need(stat.S_ISREG(q.st_mode) and q.st_uid==0 and q.st_nlink==1 and not q.st_mode&0o022)\n    if private:need(stat.S_IMODE(q.st_mode)==0o600 and q.st_gid==0)\n    fd=os.open(p,(os.O_RDWR if readwrite else os.O_RDONLY)|os.O_NOFOLLOW|os.O_NONBLOCK)\n    try:need(identity(os.fstat(fd))==identity(q)==identity(p.lstat()))\n    except BaseException:os.close(fd);raise\n    return fd\ndef read(p,limit,private=False):\n    with os.fdopen(secure_open(p,private),'rb') as f:\n        q=os.fstat(f.fileno());need(0<q.st_size<=limit)\n        raw=f.read(limit+1)\n        need(len(raw)==q.st_size and identity(q)==identity(os.fstat(f.fileno()))==identity(p.lstat()))\n        return raw\ndef pairs(xs):\n    d={}\n    for k,v in xs:need(k not in d);d[k]=v\n    return d\ndef stable(raw):\n    q=json.loads(raw,object_pairs_hook=pairs,parse_constant=lambda _:need(False))\n    need(type(q) is dict and set(q)=={'schema','app','nonce','old','new','rollback'} and q['schema']=='dawn-edge-route-request-v1' and q['app']=='techshift' and q['rollback'] is False and type(q['old']) is dict and q['old']==q['new'] and q['old'].get('slot') in ('blue','green'))\ndef frames(e):\n    out=[];t=e.__traceback__\n    while t:\n        f=t.tb_frame.f_code\n        try:rel=str(Path(f.co_filename).relative_to(BASE))\n        except ValueError:rel=''\n        if rel in FILES and re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,79}|<module>|<lambda>|<genexpr>|<listcomp>|<dictcomp>|<setcomp>',f.co_name) and 1<=t.tb_lineno<=10000:\n            out.append(rel+':'+f.co_name+':'+str(t.tb_lineno))\n        t=t.tb_next\n    return out[-12:]\n"
exec(compile(COMMON,'<fixed-diagnostic>','exec'),globals())

def exact_source():
    manifest=read(BASE/'source-manifest.json',262144)
    code=read(BASE/'update.py',1048576)
    need(hashlib.sha256(manifest).hexdigest()==MANIFEST_SHA and hashlib.sha256(code).hexdigest()==UPDATE_SHA)
    return code

def stable_request():
    raw=read(REQUEST,65536,True);stable(raw);return raw

def child_main():
    phase='CHILD_SOURCE'
    try:
        b=exact_source()
        phase='CHILD_LOCK'
        f=os.environ.get('DAWN_EDGE_APP_LOCK_FDS','')
        need(re.fullmatch(r'[1-9][0-9]{0,5}',f) is not None)
        fd=int(f);need(fd>=9 and identity(os.fstat(fd))==identity(LOCK.lstat()))
        phase='CHILD_REQUEST';raw=stable_request()
        phase='CHILD_MAIN'
        m=types.ModuleType('edge_diag');m.__file__=str(BASE/'update.py');sys.modules[m.__name__]=m
        sys.argv=[m.__file__,'route-status','--request',str(REQUEST)]
        exec(compile(b,m.__file__,'exec'),m.__dict__)
        m.main()
        phase='CHILD_POSTCHECK';need(stable_request()==raw and identity(os.fstat(fd))==identity(LOCK.lstat()))
        return 0,'PASS CHILD_MAIN',[]
    except BaseException as e:
        kind=type(e).__name__
        if kind not in {'Hold','ValueError','RuntimeError','OSError','FileNotFoundError','PermissionError','BlockingIOError','CalledProcessError','TimeoutExpired','KeyError','TypeError','AssertionError','IndexError','AttributeError','SystemExit','KeyboardInterrupt','JSONDecodeError'}:kind='OtherError'
        return 1,'HOLD '+phase+' '+kind,frames(e)

def child_entry():
    # The exact updater outputs a receipt and its subprocesses may have
    # diagnostic output. Suppress both streams before invoking any of it.
    saved=os.dup(1)
    try:
        with open('/dev/null','wb') as sink:
            os.dup2(sink.fileno(),1);os.dup2(sink.fileno(),2)
            result=child_main();sys.stdout.flush();sys.stderr.flush()
    finally:os.dup2(saved,1);os.close(saved)
    rc,status,locations=result
    print(status)
    for line in locations:print(line)
    return rc

CHILD_IMPL="def exact_source():\n    manifest=read(BASE/'source-manifest.json',262144)\n    code=read(BASE/'update.py',1048576)\n    need(hashlib.sha256(manifest).hexdigest()==MANIFEST_SHA and hashlib.sha256(code).hexdigest()==UPDATE_SHA)\n    return code\n\ndef stable_request():\n    raw=read(REQUEST,65536,True);stable(raw);return raw\n\ndef child_main():\n    phase='CHILD_SOURCE'\n    try:\n        b=exact_source()\n        phase='CHILD_LOCK'\n        f=os.environ.get('DAWN_EDGE_APP_LOCK_FDS','')\n        need(re.fullmatch(r'[1-9][0-9]{0,5}',f) is not None)\n        fd=int(f);need(fd>=9 and identity(os.fstat(fd))==identity(LOCK.lstat()))\n        phase='CHILD_REQUEST';raw=stable_request()\n        phase='CHILD_MAIN'\n        m=types.ModuleType('edge_diag');m.__file__=str(BASE/'update.py');sys.modules[m.__name__]=m\n        sys.argv=[m.__file__,'route-status','--request',str(REQUEST)]\n        exec(compile(b,m.__file__,'exec'),m.__dict__)\n        m.main()\n        phase='CHILD_POSTCHECK';need(stable_request()==raw and identity(os.fstat(fd))==identity(LOCK.lstat()))\n        return 0,'PASS CHILD_MAIN',[]\n    except BaseException as e:\n        kind=type(e).__name__\n        if kind not in {'Hold','ValueError','RuntimeError','OSError','FileNotFoundError','PermissionError','BlockingIOError','CalledProcessError','TimeoutExpired','KeyError','TypeError','AssertionError','IndexError','AttributeError','SystemExit','KeyboardInterrupt','JSONDecodeError'}:kind='OtherError'\n        return 1,'HOLD '+phase+' '+kind,frames(e)\n\ndef child_entry():\n    # The exact updater outputs a receipt and its subprocesses may have\n    # diagnostic output. Suppress both streams before invoking any of it.\n    saved=os.dup(1)\n    try:\n        with open('/dev/null','wb') as sink:\n            os.dup2(sink.fileno(),1);os.dup2(sink.fileno(),2)\n            result=child_main();sys.stdout.flush();sys.stderr.flush()\n    finally:os.dup2(saved,1);os.close(saved)\n    rc,status,locations=result\n    print(status)\n    for line in locations:print(line)\n    return rc\n\n"
def child_program():
    return COMMON+'\nimport subprocess\n'+CHILD_IMPL+'\nsys.exit(child_entry())\n'

def checked_output(result):
    raw=result.stdout
    need(type(raw) is bytes and 0<len(raw)<=4096)
    lines=raw.decode('ascii').splitlines();need(1<=len(lines)<=13)
    if result.returncode==0:need(lines==['PASS CHILD_MAIN'])
    else:
        need(result.returncode==1 and re.fullmatch(r'HOLD CHILD_(?:SOURCE|LOCK|REQUEST|MAIN|POSTCHECK) (?:Hold|ValueError|RuntimeError|OSError|FileNotFoundError|PermissionError|BlockingIOError|CalledProcessError|TimeoutExpired|KeyError|TypeError|AssertionError|IndexError|AttributeError|SystemExit|KeyboardInterrupt|JSONDecodeError|OtherError)',lines[0]) is not None)
        for line in lines[1:]:
            path,func,num=line.split(':')
            need(path in FILES and re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,79}|<module>|<lambda>|<genexpr>|<listcomp>|<dictcomp>|<setcomp>',func) and re.fullmatch(r'[1-9][0-9]{0,4}',num) and int(num)<=10000)
    return lines

def main():
    fd=dup=None;phase='SOURCE'
    try:
        need(os.geteuid()==0 and len(sys.argv)==1 and sys.flags.isolated and sys.dont_write_bytecode)
        exact_source()
        phase='LOCK';fd=secure_open(LOCK,True,readwrite=True)
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        dup=fcntl.fcntl(fd,fcntl.F_DUPFD_CLOEXEC,9)
        expect=identity(os.fstat(fd));need(dup>=9 and expect==identity(os.fstat(dup))==identity(LOCK.lstat()))
        phase='REQUEST';raw=stable_request()
        phase='CHILD';env={'PATH':'/usr/bin:/bin:/usr/sbin:/sbin','HOME':'/root','LANG':'C.UTF-8','DAWN_EDGE_APP_LOCK_FDS':str(dup)}
        result=subprocess.run(['/usr/bin/python3','-IB','-c',child_program()],env=env,pass_fds=(dup,),stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=420)
        phase='CHILD_OUTPUT';lines=checked_output(result)
        phase='POSTCHECK';need(expect==identity(os.fstat(fd))==identity(os.fstat(dup))==identity(LOCK.lstat()) and stable_request()==raw)
        for line in lines:print(line)
        return result.returncode
    except BaseException:
        print('HOLD PARENT_'+phase);return 1
    finally:
        if dup is not None:os.close(dup)
        if fd is not None:os.close(fd)

if __name__=='__main__':sys.exit(main())
