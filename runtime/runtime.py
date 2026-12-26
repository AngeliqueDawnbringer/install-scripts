"""Reconcile two existing host-mounted applications to the signed live broker runtime."""
import os,sys,re,fcntl,json,subprocess as sp,runpy,time,hashlib
from pathlib import Path
os.umask(0o077)
os.environ.clear()
os.environ.update(PATH='/usr/sbin:/usr/bin:/sbin:/bin',HOME='/root',LANG='C.UTF-8',DOCKER_CONFIG='/etc/dawn-web-production')
D=Path('/var/lib/dawn-rollout/api')
A=Path('/var/lib/dawn-api')
roles=('github-admin','drone-standby')
def need(x,reason):
    if not x:raise RuntimeError(reason)
def run(*a,timeout=60):
    return sp.check_output(a,text=True,timeout=timeout,stderr=sp.DEVNULL).strip()
def docker(*a):return run('docker',*a)
def inspect(n):return json.loads(docker('container','inspect',n))[0]
def save(p,v):
    tmp=p.with_suffix('.next')
    with tmp.open('w') as f:
        json.dump(v,f,sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp,p)
    fd=os.open(D,os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)
def deny(role,cid):
    admin=role==roles[0]
    for _ in range(18):
        try:
            c=inspect(cid)
            need(c['State']['Running'] and not c['State']['Restarting'],'Process down')
            status=run('curl','-qsS','--noproxy','*','--max-time','2','--unix-socket',str(A/'sockets'/role/'http.sock'),'-o','/dev/null','-w','%{http_code}',*(() if admin else ('-d','{}')),'http://localhost'+('/v1/fleet-admin/github' if admin else '/exchange'))
            if status=='403':return
        except (RuntimeError,sp.SubprocessError):pass
        time.sleep(1)
    raise RuntimeError(role+' socket denial test failed')
def spec(role,c):
    admin=role==roles[0]
    app='/issuer' if admin else '/dawn-extension'
    path='github-issuer' if admin else 'drone-standby'
    user='32007' if admin else '32001'
    net='bridge' if admin else 'none'
    h=c['HostConfig']
    cfg=c['Config']
    need(c['Name']=='/dawn-'+role and cfg['WorkingDir']==app and re.fullmatch(user+':[0-9]+',cfg['User']),'Unexpected workload identity')
    need(h['NetworkMode']==net and not h.get('Privileged') and not h.get('PortBindings') and h['ReadonlyRootfs'] and 'ALL' in (h['CapDrop'] or []) and not h.get('CapAdd') and any(x in ('no-new-privileges','no-new-privileges:true') for x in h['SecurityOpt']),'Isolation drift')
    need(h['RestartPolicy']['Name']=='unless-stopped' and h['PidsLimit']==64 and h['Memory']==134217728,'Runtime limits changed')
    need(not h.get('Devices') and not h.get('GroupAdd') and not h.get('Privileged') and not h.get('CapAdd'),'Unexpected runtime permissions')
    need(not h.get('NetworkMode','').startswith('container:'),'Unexpected shared network')
    need(all(x.split('=',1)[0] in ('PATH','HOME','PYTHONDONTWRITEBYTECODE','PYTHONUNBUFFERED','DAWN_QUEUE_DIR','LANG','TZ','DEBIAN_FRONTEND') for x in cfg.get('Env',[])),'Unreviewed environment overrides')
    command=['--workers','1','--threads','2','--timeout','60'] if admin else ['--workers','2']
    command+=['--umask','7','--bind','unix:/socket/http.sock']
    command+=['--error-logfile','/dev/null','github_onboarding_wsgi:application'] if admin else ['standby:application']
    need(cfg['Entrypoint']==['gunicorn'] and cfg['Cmd']==command,'Command drift')
    binds={app:(path+'/code',False),'/socket':('sockets/'+role,True)}
    if admin:binds.update({'/var/lib/dawn-github-issuer':(path+'/private',True),'/run/secrets/github-admin-proxy':(path+'/admin-proof',False)})
    else:binds.update({'/orders':(path+'/orders',True),'/vault-master':(path+'/master',False),'/decisions':('decisions',False),'/issued':('issued',False),'/proxy-token':('proxy/broker',False)})
    actual={x['Destination']:(x['Source'],x['RW']) for x in c['Mounts'] if x['Type']=='bind'}
    need(all(x['Type']=='bind' or (x['Type']=='tmpfs' and x['Destination']=='/tmp') for x in c['Mounts']),'Unexpected mount')
    need(actual=={k:(str(A/v),rw) for k,(v,rw) in binds.items()},'Bind contract changed')
    options=['--network',net,'--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--pids-limit','64','--memory','128m','--user',cfg['User'],'--tmpfs','/tmp:rw,noexec,nosuid,nodev,size=16m','--workdir',app,'-e','PYTHONDONTWRITEBYTECODE=1','--log-driver','local','--log-opt','max-size=2m']
    for dst,(rel,rw) in binds.items():
        src=A/rel
        need(src.resolve(strict=True)==src,'Redirected mount')
        options+=['--mount','type=bind,src='+str(src)+',dst='+dst+('' if rw else ',readonly')]
    entry=A/path/'code'/('github_onboarding_wsgi.py' if admin else 'standby.py')
    allowed=({'ff6e0aee8af2fde516b54095a75db680e38eab8ef75ff742962b37596593a5dd','77cacb18c8941b5e4b12f6f4535f16990d2f6184f84d6480e1cde5e8aee1f90c'} if admin else {'1295d4eed7243f6e630cf4af317d61b4733aaca33e1e6af5d153c9a458c1b4ee','501fbdd75f28ae6cd3c0e150639fb5fc8d34969d982f06ef232e16537fc58c71','a1f5e78311cf3f343f8f780ae8f35904701a736805040e3f8e780e1e977e5ca4'})
    need(entry.resolve(strict=True)==entry and hashlib.sha256(entry.read_bytes()).hexdigest() in allowed,'Unreviewed mounted entrypoint')
    return options,command
def signed():
    sys.argv=[str(D/'roll.py'),'api']
    g=runpy.run_path(sys.argv[0])['tick'].__globals__
    s=json.loads(g['trusted'](D/'state.json'))
    slot=s['active']
    need(slot in ('blue','green') and not s.get('pending') and not (D/'hold').exists(),'API transition or hold')
    g['state']=s
    g['check'](slot,True)
    v=g['fetch']()
    need([v['run'],v['attempt']]==s['order'] and v['version']==s['versions'][slot],'Await active signed API release')
    ref='ghcr.io/angeliquedawnbringer/dawn-broker@'+v['images'][1]
    img=json.loads(docker('image','inspect',ref))[0]
    need(img['Id']==s['ids'][slot][1] and img['Config']['Labels']['org.opencontainers.image.revision']==v['sha'] and ref in img['RepoDigests'],'Live broker mismatch')
    return v,img['Id']
def rollback(role,p,tx):
    name='dawn-'+role
    old=tx['old']
    new=tx['new']
    c=inspect(new)
    need(c['Config']['Labels'].get('net.dawn.runtime')==role and c['Image']==tx['image'],'Candidate identity drift')
    need(inspect(old)['Name'] in ('/'+name,'/'+name+'-previous'),'Original identity drift')
    docker('update','--restart=no',new)
    if c['State']['Running']:docker('stop',new)
    if inspect(new)['Name']=='/'+name:docker('rename',new,name+'-failed-'+new[:12])
    if inspect(old)['Name']!='/'+name:docker('rename',old,name)
    docker('update','--restart=unless-stopped',old)
    if not inspect(old)['State']['Running']:docker('start',old)
    deny(role,old)
    save(p,dict(active=old,rejected=tx['image'],failed=new))
    docker('rm',new)
    raise RuntimeError(role+' restored, candidate quarantined')
def update(role,v,image):
    name='dawn-'+role
    p=D/(role+'-runtime.json')
    prev=json.loads(p.read_bytes()) if p.is_file() else {}
    if prev.get('pending'):rollback(role,p,prev)
    digest=v.get('runtimes',{}).get(role)
    need(digest and re.fullmatch('sha256:[a-f0-9]{64}',digest),'Await signed runtime digest')
    if digest!=v['images'][1]:
        ref='ghcr.io/angeliquedawnbringer/dawn-'+role+'@'+digest
        run('docker','pull',ref,timeout=240)
        need(docker('image','inspect','-f','{{.Id}}',ref)==image,'Runtime must match active broker image')
    c=inspect(name)
    old=c['Id']
    need(not prev or prev['active']==old,'Unmanaged replacement')
    opts,cmd=spec(role,c)
    deny(role,old)
    if c['Image']==image:
        print(name,'current')
        return
    need(prev.get('rejected')!=image,'Rejected image')
    tag=name+':'+v['version']
    docker('tag',image,tag)
    docker('run','--rm','--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--user',c['Config']['User'],'--entrypoint','python3',image,'-B','-c','import gunicorn,cryptography,psycopg')
    if prev.get('previous'):
        prior=inspect(prev['previous'])
        need(prior['Name']=='/'+name+'-previous' and not prior['State']['Running'],'Unexpected fallback')
        docker('rm',prior['Id'])
        prev.pop('previous')
        save(p,prev)
    new=docker('create','--pull=never','--restart=no','--name',name+'-next','--label','net.dawn.runtime='+role,*opts,'--entrypoint','gunicorn',tag,*cmd)
    try:
        need(inspect(new)['Image']==image and inspect(name)['Id']==old,'Tag or source changed')
    except Exception:
        docker('rm',new)
        raise
    tx=dict(old=old,new=new,image=image,pending=True)
    save(p,tx)
    try:
        docker('update','--restart=no',old)
        docker('stop',old)
        docker('rename',old,name+'-previous')
        docker('rename',new,name)
        docker('start',new)
        deny(role,new)
        time.sleep(3)
        deny(role,new)
        docker('update','--restart=unless-stopped',new)
        save(p,dict(active=new,previous=old,version=v['version']))
        print(name,'promoted',v['version'])
    except Exception:rollback(role,p,tx)
def main():
    locks=[]
    for key in ('dawn-patch','dawn-new','dawn-api-bootstrap','dawn-api-admin'):
        locks.append(open('/run/'+key+'.lock','a'))
        fcntl.flock(locks[-1],fcntl.LOCK_EX)
    for role in roles:
        p=D/(role+'-runtime.json')
        if p.is_file():
            tx=json.loads(p.read_bytes())
            if tx.get('pending'):rollback(role,p,tx)
    txfile=D.parent/'pg-transaction.json'
    if txfile.exists():need(json.loads(txfile.read_bytes())['phase'] in ('committed','recovered'),'Database maintenance pending')
    v,image=signed()
    failed=[]
    for role in roles:
        try:update(role,v,image)
        except Exception as e:
            failed.append(role)
            print(role,'HOLD',str(e) if isinstance(e,RuntimeError) else type(e).__name__)
    need(not failed,'Check '+','.join(failed))
if __name__=='__main__':main()
