"""Read-only local Dawn deployment and capacity summary. No credentials or logs."""
import datetime as dt
from pathlib import Path
import re
import shutil
import subprocess as sp
import sys
import time

def command(*args):
    try:
        p=sp.run(args,capture_output=True,text=True,timeout=10)
        return p.stdout.strip() if p.returncode==0 else ''
    except (OSError,sp.TimeoutExpired):
        return ''

def read(path):
    try: return Path(path).read_text().strip()
    except OSError: return ''

def revision(path):
    value=read(path)
    return value[:12] if re.fullmatch('[a-f0-9]{40}(?:[a-f0-9]{24})?',value) else 'unconfirmed'

def report():
    print(dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds'))
    end=read('/opt/dawn-dev/until')
    if end.isdecimal() and len(end)<12:
        left=int(end)-time.time()
        print('Development window', 'expired' if left<=0 else '%.1f hours remaining'%(left/3600))
    else: print('No readable development deadline')
    for role,project,marker,failed in [
        ('site','dawn-web','/opt/dawn-web/staging-active','/opt/dawn-web/staging-failed'),
        ('api','dawn-api','/opt/dawn-dev/api-active','/opt/dawn-dev/api-failed'),
        ('worker','dawn-mail-worker','/opt/dawn-worker/revision',None)]:
        containers=command('docker','ps','-aq','--filter','label=com.docker.compose.project='+project).splitlines()
        if not containers and not Path('/opt/dawn-dev',role).exists(): continue
        unit='dawn-dev@'+role
        print('\n'+role,'last recorded revision',revision(marker))
        if failed and Path(failed).exists(): print('HELD',revision(failed))
        for name in (unit+'.timer',unit+'.service'):
            print(name,command('systemctl','show',name,'-p','ActiveState,Result,ExecMainExitTimestamp,NextElapseUSecRealtime') or 'status unavailable')
        if not containers: print('No containers visible')
        for cid in containers:
            detail=command('docker','inspect','--format','{{.Name}} {{.Image}} {{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{else}}no-healthcheck{{end}} {{.State.StartedAt}} restarts={{.RestartCount}}',cid)
            print(re.sub('sha256:([a-f0-9]{12})[a-f0-9]{52}',r'\1',detail) or 'Container unavailable')
    root=command('docker','info','--format','{{.DockerRootDir}}')
    print()
    for path in dict.fromkeys(['/opt','/var/lib',root]):
        if path and Path(path).is_dir():
            total,_,free=shutil.disk_usage(path)
            print(path, '%.1f GiB free (%.0f%%)'%(free/2**30,100*free/total))
    for name in ('issuer','ca'):
        cert=Path('/var/lib/dawn-api/public',name+'.pem')
        if cert.is_file(): print(name,command('openssl','x509','-noout','-enddate','-in',cert) or 'unreadable')
    worker=Path('/etc/dawn-worker')
    if (worker/'worker.crt').is_file():
        for cert in [worker/'worker.crt']:
            expiry=command('openssl','x509','-noout','-enddate','-in',cert)
            if expiry: print(cert.name,expiry)
    print('Recorded revisions and running image IDs are separate evidence. A service start alone does not prove a successful release.')

if __name__=='__main__':
    if sys.argv[1:] not in ([],['--watch']):raise SystemExit('Use --watch for 15-second snapshots')
    try:
        while True:
            report()
            if len(sys.argv)==1:break
            time.sleep(15)
    except KeyboardInterrupt:pass
