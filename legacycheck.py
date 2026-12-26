#!/usr/bin/env python3
"""Read-only status of the existing legacy admin continuation and standby."""
import hashlib,json,os,re,stat,subprocess
from pathlib import Path
PRIOR_SHA='d1f2b3620a34ab913098ae0333e99e83f9a3bb79b2d62d99ed4ae5013acf564c'
BASE=Path('/var/lib/dawn-rollout')
TIMER='dawn-lifecycle-retirement.timer'
SERVICE='dawn-lifecycle-retirement.service'
OLD='/var/lib/dawn-rollout/lifecycle-admin-df6fe3fcda3a07b5/host.py'
NEW='/var/lib/dawn-rollout/lifecycle-admin-d85c799a4b4cf578/host.py'
HEX=re.compile(r'[a-f0-9]{64}')
IMAGE=re.compile(r'sha256:[a-f0-9]{64}')
def require(ok):
    if not ok: raise ValueError('status evidence invalid')
def sha(raw): return hashlib.sha256(raw).hexdigest()
def fixed(path):
    try:
        require(path.resolve(strict=False)==path)
        fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    except FileNotFoundError: return None
    with os.fdopen(fd,'rb') as f:
        a=os.fstat(f.fileno())
        require(stat.S_ISREG(a.st_mode) and a.st_uid==0 and a.st_nlink==1 and stat.S_IMODE(a.st_mode)==0o600 and a.st_size<=4096)
        raw=f.read(4097); b=os.fstat(f.fileno()); c=path.lstat()
        fields=lambda t:(t.st_dev,t.st_ino,t.st_size,t.st_mtime_ns,t.st_ctime_ns,t.st_mode,t.st_uid,t.st_nlink)
        require(fields(a)==fields(b)==fields(c) and len(raw)==a.st_size)
    return raw
def unique(pairs):
    x={}
    for k,v in pairs:
        require(k not in x);x[k]=v
    return x
def parse(raw):
    if raw is None:return None
    return json.loads(raw,object_pairs_hook=unique,parse_constant=lambda _:require(False))
def approval(a):
    return type(a) is dict and set(a)=={'schema','container_id','image','api_include_sha256'} and a['schema']=='dawn-github-admin-retirement-v1' and type(a['container_id']) is str and HEX.fullmatch(a['container_id']) is not None and type(a['image']) is str and IMAGE.fullmatch(a['image']) is not None and type(a['api_include_sha256']) is str and HEX.fullmatch(a['api_include_sha256']) is not None
def command(*args):
    require((args[:2] in (('docker','inspect'),('docker','ps'))) or (args[:2]==('systemctl','show') and len(args)==6 and args[2] in (TIMER,SERVICE) and args[3]=='-p' and args[4] in ('ActiveState','UnitFileState','Result','ExecStart') and args[5]=='--value'))
    p=subprocess.run(args,capture_output=True,timeout=12)
    require(p.returncode==0 and len(p.stdout)<=65536)
    return p.stdout.decode('utf-8').strip()
def enum(v,allowed):return v if v in allowed else 'unknown'
def unit(name,key):
    return command('systemctl','show',name,'-p',key,'--value')
def unit_status():
    t=enum(unit(TIMER,'ActiveState'),{'active','inactive','failed','activating','deactivating'})
    e=enum(unit(TIMER,'UnitFileState'),{'enabled','disabled','static','masked'})
    s=enum(unit(SERVICE,'ActiveState'),{'active','inactive','failed','activating','deactivating'})
    result=enum(unit(SERVICE,'Result'),{'success','exit-code','timeout','signal','resources','start-limit-hit','dependency','protocol','watchdog','oom-kill'})
    v=unit(SERVICE,'ExecStart')
    def matches(path):return ('argv[]=/usr/bin/python3 -I '+path+' retire ;') in v and v.count('argv[]=')==1
    return {'timer':t,'timer_enabled':e,'service':s,'service_result':result,'controller':'original' if matches(OLD) else 'continuation' if matches(NEW) else 'unknown'}
def receipt_status():
    p=fixed(BASE/'github-admin-retirement.json')
    a=fixed(BASE/'github-admin-retirement-authorized.json')
    c=fixed(BASE/'github-admin-retirement-continuation.json')
    prior=parse(p);auth=parse(a);cont=parse(c)
    historical=(p is not None and sha(p)==PRIOR_SHA and type(prior) is dict and set(prior)=={'approval','state','after'} and prior['state']=='pending' and approval(prior['approval']) and type(prior['after']) is str and HEX.fullmatch(prior['after']) is not None)
    matched=historical and approval(auth) and auth==prior['approval']
    state='absent' if c is None else 'unknown'
    if c is not None and matched and type(cont) is dict and set(cont)=={'approval','state','after','previous_pending_sha256'} and cont['approval']==auth and cont['previous_pending_sha256']==PRIOR_SHA and type(cont['after']) is str and HEX.fullmatch(cont['after']) is not None:
        state=enum(cont['state'],{'pending','retired','rolled-back'})
    return {'historical_pending_exact':bool(historical),'approval_matches':bool(matched),'continuation_receipt':state},auth if matched else None
def admin_identity(auth):
    ids=command('docker','ps','-a','--no-trunc','-q','--filter','name=^/dawn-github-admin$').split()
    if not ids:return {'present':False,'approved_identity_match':False}
    require(len(ids)==1 and HEX.fullmatch(ids[0]) is not None)
    fmt='{{.Id}} {{.Image}} {{.State.Running}} {{.HostConfig.RestartPolicy.Name}}'
    parts=command('docker','inspect','--format',fmt,ids[0]).split()
    require(len(parts)==4 and parts[0]==ids[0] and IMAGE.fullmatch(parts[1]) is not None and parts[2] in ('true','false'))
    require(command('docker','ps','-a','--no-trunc','-q','--filter','name=^/dawn-github-admin$').split()==ids)
    return {'present':True,'running':parts[2]=='true','restart_policy':enum(parts[3],{'unless-stopped','always','on-failure','no'}),'approved_identity_match':bool(auth and parts[0]==auth['container_id'] and parts[1]==auth['image'])}
NAME='dawn-drone-standby'
ROOT=Path('/var/lib/dawn-api')
CODE=ROOT/'drone-standby'/'code'
SOCKET=ROOT/'sockets'/'drone-standby'/'http.sock'
MOUNTS={
 '/dawn-extension':(str(CODE),False),'/orders':(str(ROOT/'drone-standby'/'orders'),True),
 '/vault-master':(str(ROOT/'drone-standby'/'master'),False),'/decisions':(str(ROOT/'decisions'),False),
 '/issued':(str(ROOT/'issued'),False),'/proxy-token':(str(ROOT/'proxy'/'broker'),False),
 '/socket':(str(SOCKET.parent),True)}
ORIGINAL={'standby.py':'1295d4eed7243f6e630cf4af317d61b4733aaca33e1e6af5d153c9a458c1b4ee',
 'dawn_orders.py':'e2c0fe500601a67d2acf109980195f20184f850b4c14499a9eb7aac5bcba5cfc',
 'release.json':'c7c294e110f343f89dd7573a3a2c6da8ba31bb232474fa366805a2fd6d3f0345'}
PERMANENT=dict(ORIGINAL,**{'standby.py':'501fbdd75f28ae6cd3c0e150639fb5fc8d34969d982f06ef232e16537fc58c71',
 'prepare_order.py':'bfe85a0719228c2e38775de9b9d96bd7433845a84250eaab3fcf9067fed3699c',
 'github-prep.json':'e65d68d010675ce1285b68f42a900312488d141375df3045d610e700663ffb14',
 'trigger_prepare.py':'d75f6a3ce33cf7438753c755e26ed75dbe9915d52c085266f7826e55e784cb9f',
 'fleet_control.py':'29b56fc7b57c681c179f29a757ba9983b8089280bc3425006d8440dd8b4ae646',
 'fleet_admin.py':'24224b3cd4aa67a473aeb1c815ae0dd70eb6e50888ea0e6413910bd4d1ff42fd',
 'permanent-prep.json':'19d58f7ba8beae7d874519a68499c867a5afd95705bcbdc84da0f536bc22d84e',
 'fleet-release-v2.json':'c65956f7fee9f194077177a9b77874a75fcadea3b10d242062b808ae44c118c6'})
PILOT=dict(PERMANENT,**{'standby.py':'a1f5e78311cf3f343f8f780ae8f35904701a736805040e3f8e780e1e977e5ca4',
 'github_control_client.py':'4eb254998748b2909d8b783f3c5f7f71dcc508894d58e485e52dd5c4d853ad9a'})
def need(ok,msg):
    if not ok:raise RuntimeError(msg)
def fixed_bytes(p,limit=1<<20):
    need(p.resolve(strict=True)==p,'Protected code path changed')
    fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,'rb') as f:
        a=os.fstat(f.fileno())
        need(stat.S_ISREG(a.st_mode) and a.st_uid==0 and a.st_nlink==1 and not a.st_mode&0o022 and a.st_size<=limit,'Unsafe code member')
        b=f.read(limit+1);z=os.fstat(f.fileno())
    attrs=lambda t:(t.st_dev,t.st_ino,t.st_size,t.st_mtime_ns,t.st_ctime_ns,t.st_mode,t.st_uid,t.st_nlink)
    need(attrs(a)==attrs(z)==attrs(p.lstat()) and len(b)==a.st_size,'Code member changed')
    return b
def fixed_hash(p):return hashlib.sha256(fixed_bytes(p)).hexdigest()
def code_manifest():
    d=CODE.lstat()
    need(stat.S_ISDIR(d.st_mode) and d.st_uid==0 and not d.st_mode&0o022 and CODE.resolve()==CODE,'Unsafe standby code directory')
    names={x.name for x in CODE.iterdir()}
    hashes={n:fixed_hash(CODE/n) for n in sorted(names&set(PILOT))}
    known=next((k for k,p in (('permanent',PERMANENT),('original',ORIGINAL),('pilot',PILOT))
                if names==set(p) and hashes==p),'unknown')
    return known,hashes,len(names-set(PILOT))
def standby():
    fmt='{{.Id}} {{.Image}} {{.State.Running}} {{.State.Status}} {{.RestartCount}} {{.HostConfig.RestartPolicy.Name}} {{.Config.User}}'
    parts=command('docker','inspect','--format',fmt,NAME).split()
    require(len(parts)==7 and HEX.fullmatch(parts[0]) is not None and IMAGE.fullmatch(parts[1]) is not None
            and parts[2] in ('true','false') and re.fullmatch('[a-z]+',parts[3]) is not None
            and re.fullmatch('[0-9]{1,10}',parts[4]) is not None and re.fullmatch('[a-z-]+',parts[5]) is not None
            and re.fullmatch('[0-9]+:[0-9]+',parts[6]) is not None)
    cid,image,running,state,restarts,restart,user=parts
    mounts=json.loads(command('docker','inspect','--format','{{json .Mounts}}',cid))
    require(type(mounts) is list and all(type(m) is dict for m in mounts))
    bindings=[m for m in mounts if m.get('Destination')!='/tmp' or m.get('Type')!='tmpfs']
    mount_ok=len(bindings)==len(MOUNTS) and all(m.get('Type')=='bind' for m in bindings) and {m['Destination']:(m['Source'],m['RW']) for m in bindings}==MOUNTS
    isolation=command('docker','inspect','--format','{{.HostConfig.NetworkMode}} {{.HostConfig.ReadonlyRootfs}} {{.HostConfig.Privileged}} {{json .HostConfig.CapDrop}} {{json .HostConfig.PortBindings}}',cid)
    isolation_ok=isolation in ('none true false ["ALL"] null','none true false ["ALL"] {}')
    launch=command('docker','inspect','--format','{{json .Config.Entrypoint}} {{json .Config.Cmd}} {{.Config.WorkingDir}}',cid)
    launch_ok=(launch=='["gunicorn"] ["--workers","2","--umask","7","--bind","unix:/socket/http.sock","standby:application"] /dawn-extension'
               and re.fullmatch('32001:[0-9]+',user) is not None)
    image_raw=fixed_bytes(ROOT/'drone-standby'/'image',128)
    image_ok=image_raw.decode('ascii').strip()==image
    kind,hashes,extra=code_manifest()
    require(command('docker','inspect','--format',fmt,NAME).split()==parts)
    require(code_manifest()==(kind,hashes,extra))
    require(fixed_bytes(ROOT/'drone-standby'/'image',128)==image_raw)
    return {'running':running=='true','state':enum(state,{'created','running','paused','restarting','removing','exited','dead'}),
            'restart_count':int(restarts),'restart_policy':enum(restart,{'unless-stopped','always','on-failure','no'}),
            'exact_mount_contract':mount_ok,'exact_isolation_contract':isolation_ok,'protected_image_record_matches':image_ok,
            'exact_launch_contract':launch_ok,'code_lineage':kind,'unexpected_member_count':extra,
            'route_evidence':'unknown-not-probed','network_probes_performed':False}
def report():
    result={}
    try: result['admin_timer']=unit_status()
    except Exception: result['admin_timer']={'status':'HOLD'}
    try:
        result['admin_receipts'],auth=receipt_status()
    except Exception:
        result['admin_receipts']={'status':'HOLD'};auth=None
    try: result['admin_container']=admin_identity(auth)
    except Exception: result['admin_container']={'status':'HOLD'}
    try: result['standby_readonly']=standby()
    except Exception: result['standby_readonly']={'status':'HOLD'}
    result['route_evidence']='unknown-not-probed'
    result['network_probes_performed']=False
    return result
def main():
    require(os.geteuid()==0)
    os.umask(0o077)
    os.environ.clear()
    os.environ.update(PATH='/usr/sbin:/usr/bin:/sbin:/bin',HOME='/root',LANG='C.UTF-8',DOCKER_HOST='unix:///var/run/docker.sock')
    print(json.dumps(report(),sort_keys=True))
if __name__=='__main__':main()
