#!/usr/bin/python3
"""TechShift first nginx cutover. Run with sudo python3 -I ts-route.py apply or undo."""
import fcntl, json, os, re, runpy, stat, subprocess, sys, tempfile
from pathlib import Path

LINK = Path('/etc/nginx/sites-enabled/techshift')
DATA = Path('/var/lib/techshift-web-production')
AGENT = Path('/opt/techshift-web-production/site.py')
ENV = {'PATH':'/usr/sbin:/usr/bin:/sbin:/bin','HOME':'/root'}

def check(ok, msg):
    if not ok:
        raise RuntimeError(msg)

def candidate(src):
    blocks=list(re.finditer(rb'(?ms)^[ \t]*server[ \t]*\{[^{}]*\}',src))
    check(len(blocks)==3 and len(re.findall(rb'(?m)^\s*server\s*\{',src))==3,'Unexpected server layout')
    target=[b for b in blocks if re.search(rb'(?m)^[ \t]*server_name[ \t]+techshift\.eu[ \t]+www\.techshift\.eu[ \t]*;',b[0])]
    check(len(target)==1,'Expected one exact TechShift server')
    block=target[0]
    for name in (b'letsencrypt',b'default_site',b'default_ssl'):
        pattern=rb'(?m)^[ \t]*include[ \t]+/etc/nginx/conf\.d/'+name+rb'\.conf[ \t]*;'
        check(len(re.findall(pattern,block[0]))==1,'Missing or repeated '+name.decode())
    php=rb'(?m)^([ \t]*include[ \t]+)/etc/nginx/conf\.d/default_php8\.conf([ \t]*;)'
    changed,n=re.subn(php,rb'\1/etc/techshift-web-production/route.conf\2',block[0])
    check(n==1 and changed.count(b'/etc/techshift-web-production/route.conf')==1,'Expected only one PHP include')
    return src[:block.start()]+changed+src[block.end():]

def run(*args):
    subprocess.run(args,env=ENV,check=True,timeout=45)

def replace(path,old,new):
    check(LINK.resolve(strict=True)==path and path.read_bytes()==old,'Concurrent change. Inspect manually.')
    st=path.stat()
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        try:
            f.write(new)
            f.flush()
            os.fchown(f.fileno(),st.st_uid,st.st_gid)
            os.fchmod(f.fileno(),stat.S_IMODE(st.st_mode))
            os.fsync(f.fileno())
            os.replace(f.name,path)
        finally:
            Path(f.name).unlink(missing_ok=True)

def cutover(action,agent):
    path=LINK.resolve(strict=True)
    check(path.parent in (LINK.parent,LINK.parent.parent/'sites-available') and path.is_file(),'Unexpected site path')
    st=path.stat()
    check(st.st_uid==os.geteuid() and st.st_nlink==1 and not st.st_mode & 0o022,'Unexpected site ownership or permissions')
    state=json.loads((DATA/'state.json').read_bytes())
    check(state.get('active')=='blue' and state.get('hold') is True and not state.get('pending'),'Need prepared, held blue')
    agent['unchanged']('blue')
    backup=DATA/'nginx-before-cutover.bak'
    current=path.read_bytes()
    if action=='apply':
        new=candidate(current)
        agent['wait']('blue',state['slots']['blue'])
        run('nginx','-t')
        if not backup.exists():
            with backup.open('xb') as f:
                f.write(current)
                f.flush()
                os.fsync(f.fileno())
        check(not backup.is_symlink() and backup.read_bytes()==current,'Backup differs. Stop for review.')
        print('Backup',backup,flush=True)
    else:
        new=backup.read_bytes()
        check(candidate(new)==current,'Configuration drift. Refusing rollback.')
    replace(path,current,new)
    reload_attempted=False
    try:
        run('nginx','-t')
        reload_attempted=True
        run('systemctl','reload','nginx')
        if action=='apply':
            agent['wait']('blue',state['slots']['blue'],True)
    except BaseException:
        replace(path,new,current)
        run('nginx','-t')
        if reload_attempted:
            run('systemctl','reload','nginx')
        print('Restored previous configuration.',file=sys.stderr)
        raise
    print('TechShift blue verified via local HTTPS. Updater still held.' if action=='apply' else 'Previous site restored.')

if __name__=='__main__':
    os.umask(0o077)
    try:
        check(os.geteuid()==0 and sys.argv[1:] in (['apply'],['undo']),'Use sudo python3 -I ts-route.py apply or undo')
        for folder in (DATA,AGENT.parent,AGENT):
            check(folder.resolve()==folder and folder.stat().st_uid==0 and not folder.stat().st_mode & 0o022,'Unsafe updater path')
        with (DATA/'update.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            cutover(sys.argv[1],runpy.run_path(str(AGENT)))
    except Exception as e:
        sys.exit('Stopped: '+str(e))
