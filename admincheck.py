#!/usr/bin/env python3
"""Read-only GitHub admin retirement diagnosis. No credentials or mutation."""
import hashlib,json,os,re,stat,subprocess
from pathlib import Path
RECEIPT=Path('/var/lib/dawn-rollout/github-admin-retirement.json')
API=Path('/etc/dawn-api/api.inc')
NAME='dawn-github-admin'
OLD_SHA='cdb95ef1ab9b06d44abdb3399beeac53cf649680d6c23994dd4cf225d0cd6055'
PATHS={'admin':'/v1/fleet-admin/github','admin_slash':'/v1/fleet-admin/github/',
       'control':'/v1/fleet-admin/__dawn_retired_admin_control_7b93f2c1__',
       'api_health':'/health'}
def need(ok,msg):
    if not ok:raise RuntimeError(msg)
def sha(b):return hashlib.sha256(b).hexdigest()
def fixed(p,limit=1<<20):
    need(p.resolve(strict=True)==p,'Protected path changed')
    fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,'rb') as f:
        a=os.fstat(f.fileno())
        need(stat.S_ISREG(a.st_mode) and a.st_uid==0 and a.st_nlink==1 and not a.st_mode&0o022 and a.st_size<=limit,'Unsafe protected file')
        b=f.read(limit+1);z=os.fstat(f.fileno())
    attrs=lambda t:(t.st_dev,t.st_ino,t.st_size,t.st_mtime_ns,t.st_ctime_ns,t.st_mode,t.st_uid,t.st_nlink)
    need(attrs(a)==attrs(z)==attrs(p.lstat()) and len(b)==a.st_size,'Protected file changed')
    return b
def run(*a,timeout=12):
    return subprocess.run(a,capture_output=True,timeout=timeout)
def http(path):
    p=run('curl','-q','-sS','--noproxy','*','--max-time','8','--resolve','api.dawnbringer.net:443:127.0.0.1',
          '-o','/dev/null','-w','%{http_code}','https://api.dawnbringer.net'+path)
    raw=p.stdout.decode('ascii').strip()
    return int(raw) if p.returncode==0 and re.fullmatch('[1-5][0-9]{2}',raw) else None
def check():
    raw=fixed(RECEIPT,4096);r=json.loads(raw)
    need(type(r) is dict and set(r)=={'approval','state','after'} and r['state']=='pending','Unexpected retirement receipt')
    a=r['approval']
    need(type(a) is dict and set(a)=={'schema','container_id','image','api_include_sha256'}
         and a['schema']=='dawn-github-admin-retirement-v1' and re.fullmatch('[a-f0-9]{64}',a['container_id'])
         and re.fullmatch('sha256:[a-f0-9]{64}',a['image'])
         and a['api_include_sha256']==OLD_SHA and re.fullmatch('[a-f0-9]{64}',r['after']),
         'Unexpected retirement approval')
    digest=sha(fixed(API))
    q=run('docker','inspect','--format','{{.Id}} {{.Image}} {{.State.Running}}',NAME)
    parts=q.stdout.decode('ascii').strip().split() if q.returncode==0 else []
    match=len(parts)==3 and parts[:2]==[a['container_id'],a['image']] and parts[2] in ('true','false')
    n=run('nginx','-T',timeout=30)
    need(n.returncode==0,'Nginx configuration check failed')
    config=n.stdout
    statuses={k:http(v) for k,v in PATHS.items()}
    return {'receipt_sha256':sha(raw),'receipt_state':r['state'],'api_include_sha256':digest,
            'route_matches_old':digest==a['api_include_sha256'],'route_matches_after':digest==r['after'],
            'admin_identity_matches':match,'admin_running':parts[2]=='true' if match else None,
            'nginx_include_present':b'/etc/dawn-api/github-admin.inc' in config,
            'nginx_socket_present':b'/var/lib/dawn-api/sockets/github-admin/http.sock' in config,
            'nginx_admin_location_present':b'/v1/fleet-admin/github' in config,
            'http_status':statuses}
if __name__=='__main__':
    os.umask(0o077)
    os.environ.clear()
    os.environ.update(PATH='/usr/sbin:/usr/bin:/sbin:/bin',HOME='/root',LANG='C.UTF-8')
    try:
        need(os.geteuid()==0,'Run read-only check as root using sudo')
        print(json.dumps(check(),sort_keys=True))
    except Exception as e:
        print('HOLD read-only admin check: '+(str(e) if isinstance(e,RuntimeError) else type(e).__name__))
        raise SystemExit(1)
