#!/bin/bash
# Diagnose the exact #83 TechShift controller adoption without applying it.
set -eu
if (( EUID != 0 || $# != 0 )); then echo 'HOLD ROOT_OR_ARGUMENTS'; exit 1; fi
exec /usr/bin/python3 -IB - <<'PYTHON'
import fcntl, hashlib, json, os, re, stat, subprocess, sys, time, types
from pathlib import Path
SHELL_SHA='38d42dfc70380a72c3bf0b1067d54980a47f5d0a3377fc582191cf8c8ad8e2cb'
EDGE_SHA='2e7f99e54d6019fa24e0656a2bb47384d2c9ac538950b8666e3ed8656e819505'
EDGE_MANIFEST='a6750d4c4fcf2da385105e28101520bca948a3718e7df0e96640b4f5d4384632'
SITE_SHA='b6b110d04807b7945848fcf0656747adbd0d6f4eb9e22ed296793812930ae6e4'
SOURCE='techshift-adopter.py'
CONTROLLER='/opt/techshift-web-production/site.py'
EDGE='/opt/dawn-edge-production/update.py'
REQUEST='/var/lib/techshift-web-production/route-handoff.json'
FILES={SOURCE,CONTROLLER,EDGE}
def need(ok):
    if not ok:raise ValueError()
def sha(b):return hashlib.sha256(b).hexdigest()
def identity(st):return st.st_dev,st.st_ino,st.st_mode,st.st_uid,st.st_gid,st.st_nlink,st.st_size,st.st_mtime_ns,st.st_ctime_ns
def local_shell():
    p=Path.cwd()/'ts.sh';q=p.lstat()
    need(stat.S_ISREG(q.st_mode) and q.st_nlink==1 and 0<q.st_size<=131072)
    with os.fdopen(os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:
        need(identity(q)==identity(os.fstat(f.fileno())))
        b=f.read(131073);need(len(b)==q.st_size and identity(q)==identity(os.fstat(f.fileno()))==identity(p.lstat()))
    need(sha(b)==SHELL_SHA)
    start=b"<<'PYUPGRADE'\n";end=b'\nPYUPGRADE\n'
    need(b.count(start)==1 and b.count(end)==1)
    return b.split(start,1)[1].split(end,1)[0]
def module(name,source,filename):
    m=types.ModuleType(name);m.__file__=filename;sys.modules[name]=m
    exec(compile(source,filename,'exec'),m.__dict__)
    return m
def receipt(mod,result,request,raw):
    need(result.returncode==0 and 0<len(result.stdout)<=65536 and len(result.stderr)<=65536)
    q=mod.route_json(result.stdout)
    need(type(q) is dict and set(q)=={'schema','app','nonce','phase','slot','revision','request_sha256','generation_sha256'} and q['schema']==mod.RECEIPT_SCHEMA and q['app']=='techshift' and q['nonce']==request['nonce'] and q['request_sha256']==sha(raw) and type(q['generation_sha256']) is str and re.fullmatch(r'(?!0+$)[a-f0-9]{64}',q['generation_sha256']) and q['phase']=='stable' and q['slot']==request['old']['slot'] and q['revision']==request['old']['revision'])
    return q
def frames(e):
    out=[];t=e.__traceback__
    while t:
        f=t.tb_frame.f_code
        if f.co_filename in FILES and re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,79}|<module>|<lambda>|<genexpr>|<listcomp>|<dictcomp>|<setcomp>',f.co_name) and 1<=t.tb_lineno<=10000:
            out.append(Path(f.co_filename).name+':'+f.co_name+':'+str(t.tb_lineno))
        t=t.tb_next
    return out[-12:]
def route_child(fd,direct=False):
    env={'PATH':'/usr/bin:/bin:/usr/sbin:/sbin','HOME':'/root','LANG':'C.UTF-8','DAWN_EDGE_APP_LOCK_FDS':str(fd)}
    argv=['/usr/bin/python3','-I',EDGE,'route-status','--request',REQUEST]
    if direct:
        # Exact source comparison only, not a bypass: same fixed command/FD.
        code="import hashlib,os,sys,types; p=sys.argv[1]; f=os.fdopen(os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb'); b=f.read(1048577); f.close(); assert hashlib.sha256(b).hexdigest()=="+repr(EDGE_SHA)+"; m=types.ModuleType('edge_diag'); m.__file__=p; sys.modules[m.__name__]=m; exec(compile(b,p,'exec'),m.__dict__); sys.argv=sys.argv[1:]; m.main()"
        argv=['/usr/bin/python3','-IB','-c',code,EDGE,'route-status','--request',REQUEST]
    return subprocess.run(argv,env=env,pass_fds=(fd,),stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=420)
def main():
    phase='SOURCE';fd=None;extra=[]
    try:
        a=module('techshift_adopter_diagnostic',local_shell(),SOURCE)
        need(a.NEW==SITE_SHA and a.EDGE_UPDATER==EDGE_SHA and a.EDGE_MANIFEST==EDGE_MANIFEST)
        phase='LOCK'
        for p in (a.BASE,a.D,a.ETC,a.UNIT):a.ancestor(p)
        lock=a.D/'update.lock';st=lock.lstat()
        need(stat.S_ISREG(st.st_mode) and st.st_uid==0 and st.st_nlink==1 and stat.S_IMODE(st.st_mode)==0o600)
        fd=os.open(lock,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK);fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        def fence():need(a.oid(st)==a.oid(os.fstat(fd))==a.oid(lock.lstat()))
        fence();phase='PAUSED';a.paused()
        phase='INSTALLED';before,credential=a.installed();s=a.state_from(before[a.D/'state.json'])
        phase='EDGE_SOURCE';edge_before=a.edge_source()
        phase='CACHED_CARRIER';carrier,config,labels=a.carrier_read()
        phase='SIGNED_BUNDLE';v,code=a.signed_bundle(labels,before[a.ETC/'public.pem'],s['order'],int(time.time()));need(sha(code)==SITE_SHA)
        phase='CONTROLLER';mod=module('reviewed_techshift_controller',code,CONTROLLER)
        with mod.edge_app_lock(fd,fence):
            phase='ACTIVE_SOURCE';active=mod.route_slot_proof(s['active'],s['slots'][s['active']],False)
            phase='REQUEST';raw=a.read(Path(REQUEST),65536,0o600);request=mod.validate_request(s,mod.route_json(raw))
            need(request['old']==request['new']==active and request['rollback'] is False and raw==mod.route_canonical(request))
            phase='ROUTE_CHILD';mod.checked_edge_cli();fence();child=route_child(fd);fence()
            if child.returncode!=0:
                need(a.edge_source()==edge_before and a.read(Path(REQUEST),65536,0o600)==raw)
                try:
                    direct=route_child(fd,True);fence();receipt(mod,direct,request,raw);extra.append('DIRECT_COMPILE_PASS')
                except Exception:extra.append('DIRECT_COMPILE_HOLD')
                need(False)
            phase='ROUTE_RECEIPT';receipt(mod,child,request,raw)
            need(a.read(Path(REQUEST),65536,0o600)==raw)
            proofs={}
            for slot,x in s['slots'].items():
                phase='SLOT_BLUE' if slot=='blue' else 'SLOT_GREEN'
                proofs[slot]=mod.route_slot_proof(slot,x,target=(slot==s['active']))
            phase='DIRECT_HTTP';mod.wait(s['active'],s['slots'][s['active']],False)
            phase='FRONT_HTTP';mod.wait(s['active'],s['slots'][s['active']],True)
            phase='POSTCHECK';fence();a.paused()
            need(a.installed()==(before,credential) and a.carrier_read()==(carrier,config,labels) and a.edge_source()==edge_before and a.read(Path(REQUEST),65536,0o600)==raw)
        return 0,'PASS ADOPTION_READ_ONLY',[]
    except BaseException as e:
        kind=type(e).__name__
        if kind not in {'Hold','ValueError','RuntimeError','OSError','FileNotFoundError','PermissionError','BlockingIOError','CalledProcessError','TimeoutExpired','KeyError','TypeError','AssertionError','IndexError','AttributeError','SystemExit','KeyboardInterrupt','JSONDecodeError'}:kind='OtherError'
        return 1,'HOLD '+phase+' '+kind,frames(e)+extra
    finally:
        if fd is not None:os.close(fd)
def entry():
    saved=(os.dup(1),os.dup(2))
    try:
        with open('/dev/null','wb') as sink:
            os.dup2(sink.fileno(),1);os.dup2(sink.fileno(),2)
            result=main();sys.stdout.flush();sys.stderr.flush()
    finally:
        for i,fd in enumerate(saved,1):os.dup2(fd,i);os.close(fd)
    rc,status,locations=result
    print(status)
    for line in locations:print(line)
    return rc
if __name__=='__main__':sys.exit(entry())
PYTHON
