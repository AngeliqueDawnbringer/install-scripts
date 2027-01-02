"""Held exact Docker/GHCR ordinary candidate acquisition.
No user supplied URL, token, credential read, role activation, alias write or
registry permission change. Existing root private Docker config is reused by
Docker CLI; source remains uncommissioned pending real native transfer.
"""
import os
import re
import subprocess
import tempfile
import time
from capacity_profile import need
import normal_candidate_v5 as C

READY=False
ENV={'PATH':'/usr/bin:/bin:/usr/sbin:/sbin','LANG':'C.UTF-8','HOME':'/root',
     'DOCKER_HOST':'unix:///var/run/docker.sock','DOCKER_CONFIG':'/etc/dawn-web-production'}
_MAX=1048576
class Hold(RuntimeError):pass

def command(runner,args,timeout):
    # No shell, no env inheritance, no raw child output in diagnostics.
    # Linux prlimit caps the child file before readback; use the existing
    # Debian Docker+util-linux command paths only, no automatic package install.
    need(type(args) is list and all(type(x) is str for x in args))
    with tempfile.TemporaryFile(mode='w+b',dir='/tmp') as out:
        try:
            runner(['/usr/bin/prlimit','--fsize='+str(_MAX+1)+':'+str(_MAX+1),'--','/usr/bin/docker',*args],
                   env=dict(ENV),stdin=subprocess.DEVNULL,stdout=out,stderr=subprocess.DEVNULL,
                   timeout=timeout,check=True)
        except (OSError,subprocess.SubprocessError):
            raise Hold('API_NORMAL_CANDIDATE_TRANSPORT_HOLD') from None
        need(0<os.fstat(out.fileno()).st_size<=_MAX)
        out.seek(0);raw=out.read(_MAX+1);need(0<len(raw)<=_MAX)
        return raw

def pull(runner,ref,expected=None):
    raw=command(runner,['pull',ref],300)
    # Docker's own authenticated pull reports the manifest digest. Do not
    # infer it from human-readable status or a repo's mutable local alias.
    hits=re.findall(rb'(?m)^Digest: (sha256:[0-9a-f]{64})\r?$',raw)
    need(len(hits)==1)
    actual=hits[0].decode('ascii');need(C.digest(actual) and (expected is None or actual==expected))
    return actual

def raw_manifest(runner,ref,expected):
    raw=command(runner,['buildx','imagetools','inspect','--raw',ref],60)
    # Match the existing producer readback: one optional CLI framing LF only
    # against independently observed pull or signed immutable manifest digest.
    if 'sha256:'+C.sha(raw)!=expected:
        need(raw.endswith(b'\n') and 'sha256:'+C.sha(raw[:-1])==expected)
        raw=raw[:-1]
    return raw

def _capture_prepared(runner,inspect,verify_key,fence,clock,incumbent):
    # The first network operation is exactly the fixed discovery alias; it
    # cannot select a user supplied repository. Cache writes only through the
    # already-authorized Docker client. No container or route commands here.
    def checked(fn,*args):
        fence()
        try:return fn(*args)
        finally:fence()
    def exact_inspect(kind,ref):
        return checked(inspect,kind,ref)
    def exact_verify(body,sig):
        return checked(verify_key,body,sig)
    md=checked(pull,runner,C.CHANNEL)
    dm,config=C.manifest(checked(raw_manifest,runner,C.CHANNEL,md),md,zero=True)
    ref=C.CARRIER+'@'+dm
    need(C.manifest(checked(raw_manifest,runner,ref,md),md,zero=True)==(dm,config))
    checked(pull,runner,ref,md)
    _,labels=C.inspect_exact(exact_inspect,ref,config)
    body=C.decode(labels.get('net.dawn.release'),65536)
    sig=C.decode(labels.get('net.dawn.signature'),64)
    tick=clock();doc,values=C.payload(body,sig,exact_verify,tick,True)
    prior=C.order(incumbent['order']);target=C.order((doc['run'],doc['attempt']))
    need(target>=prior)
    if target==prior:
        need(incumbent['carrier_ref']==ref and incumbent['carrier_config']==config
             and incumbent['payload_sha256']==C.sha(body) and incumbent['revision']==doc['sha'])
    allowed={C.CHANNEL:md,ref:md}
    for role in C.ROLES:
        fence()
        digest_value=values[role];role_ref=C.PREFIX+role+'@'+digest_value
        allowed[role_ref]=digest_value
        need(C.manifest(checked(raw_manifest,runner,role_ref,digest_value),digest_value)[0]==digest_value)
        checked(pull,runner,role_ref,digest_value)
        fence()
    last=[tick]
    def now():
        n=clock()
        need(type(n) in (int,float) and n>=last[-1])
        last.append(n);return n
    def read_exact(name):
        need(name in allowed)
        return checked(raw_manifest,runner,name,allowed[name])
    result=C.capture(read_exact,exact_inspect,exact_verify,fence,now,incumbent)
    fence();need(result['release']['carrier_ref']==ref and result['release']['carrier_config']==config)
    return result

def capture_current(ops,authority,verify_key,incumbent):
    if READY is not True:raise Hold('HOLD_API_NORMAL_CANDIDATE_INGRESS_NOT_COMMISSIONED')
    need(ops.authority is authority and ops.bound_source is not None)
    ops.checked()
    result=_capture_prepared(ops.runner,authority.inspect,verify_key,ops.checked,time.time,incumbent)
    ops.checked();return result
