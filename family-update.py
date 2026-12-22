"""Install with sudo python3 -I family-update.py install on the Debian web host."""
import fcntl, hashlib, json, os, subprocess as sp, sys, tempfile
from pathlib import Path
BASE=Path('/var/lib/dawn-family-updates')
BIN=Path('/usr/local/sbin/dawn-family-update')
UNITS=Path('/etc/systemd/system')
KNOWN=Path('/opt/dawn-web/known_hosts')
SITES={'jeanie':18181,'tino':18182}
HASHES={
    "jeanie": {
        ".dockerignore": "be881787028849aeda672fb47fdbf568688ec725078ef0331f957b9f22533996",
        "Dockerfile": "bc47fa1953830d3b543ac692e084719466a78c7e4fb6544aff3c71fd5118d862",
        "compose.yaml": "b15143365728aae8e789f3059f0f9b3ffb755bdfe9368b7bd7428af1ced26104",
        "index.html": "ca2d440bba28bbb8463d01e1cb3e1a224bf7005c4cbb81a3e858884dc19c2c75",
        "nginx.conf": "b3c3e5e348a04796465ef2c22413cc53e064ee35271483ca0e6eacd9b81b9b82"
    },
    "tino": {
        ".dockerignore": "be881787028849aeda672fb47fdbf568688ec725078ef0331f957b9f22533996",
        "Dockerfile": "bc47fa1953830d3b543ac692e084719466a78c7e4fb6544aff3c71fd5118d862",
        "compose.yaml": "f88af94096e9f7c53e20e1bb70c672a39054dbbe822a3963ca051afc20c47d07",
        "index.html": "de758c509468e0dead31bac5878b76cc8a8023361feda2890e536cd2c92ab144",
        "nginx.conf": "b3c3e5e348a04796465ef2c22413cc53e064ee35271483ca0e6eacd9b81b9b82"
    }
}
SERVICE="""[Unit]
Description=Check Dawnbringer placeholder %i
After=docker.service network-online.target
Requires=docker.service
[Service]
Type=oneshot
ExecStart=/usr/bin/python3 -I /usr/local/sbin/dawn-family-update %i
UMask=0077
TimeoutStartSec=10min
PrivateTmp=true
NoNewPrivileges=true
"""
TIMER="""[Unit]
Description=Poll Dawnbringer placeholder %i
[Timer]
OnActiveSec=15s
OnUnitInactiveSec=2min
AccuracySec=5s
RandomizedDelaySec=10s
[Install]
WantedBy=timers.target
"""
def check(ok,msg):
    if not ok: raise RuntimeError(msg)

def run(*args,env=None):
    return sp.check_output(args,env=env).strip()

def save(path,data,mode=0o600):
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        f.write(data)
        os.fchmod(f.fileno(),mode)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name,path)

def digest(data):
    return hashlib.sha256(data).hexdigest()

def private(d):
    d.mkdir(exist_ok=True,mode=0o700)
    check(not d.is_symlink() and d.stat().st_uid==0 and not d.stat().st_mode&0o077,'Unsafe directory '+str(d))

def install():
    check(KNOWN.is_file(),'Missing trusted website GitHub known_hosts')
    private(BASE)
    for n in SITES:
        d=BASE/n
        private(d)
        key=d/'deploy'
        if not key.exists():
            run('ssh-keygen','-q','-t','ed25519','-N','','-C','debian-'+n,'-f',key)
        print('Add read-only at https://github.com/AngeliqueDawnbringer/'+n+'.dawnbringer.net/settings/keys/new')
        print(run('ssh-keygen','-y','-f',key).decode(),flush=True)
    save(BIN,Path(__file__).read_bytes(),0o700)
    for ext,body in [('service',SERVICE),('timer',TIMER)]:
        save(UNITS/('dawn-family-update@.'+ext),body.encode(),0o644)
    run('systemctl','daemon-reload')
    for n in SITES: run('systemctl','enable','--now','dawn-family-update@'+n+'.timer')
    print('Timers enabled. Each site requires its installed container and its own read-only key.')

def source(n,d):
    env=dict(os.environ,GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL='/dev/null',GIT_TERMINAL_PROMPT='0',
        GIT_SSH_COMMAND=f"ssh -F /dev/null -i {d}/deploy -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile={KNOWN} -o GlobalKnownHostsFile=/dev/null -o ConnectTimeout=15")
    remote='git@github.com:AngeliqueDawnbringer/'+n+'.dawnbringer.net.git'
    repo=d/'git'
    if not repo.exists(): run('git','init','-q','--bare',repo,env=env)
    def git(*args): return sp.check_output(['git','-C',repo,*args],env=env)
    git('fetch','-q','--no-tags','--no-recurse-submodules',remote,'+refs/heads/main:refs/dawn/main')
    rev=git('rev-parse','refs/dawn/main^{commit}').strip()
    if (d/'active').exists():
        old=(d/'active').read_bytes()
        if rev==old: return None
        git('merge-base','--is-ancestor',old,rev)
    if (d/'held').exists() and rev==(d/'held').read_bytes():
        raise RuntimeError('Failed revision held. Push a corrected commit or use retry.')
    files={}
    for name in HASHES[n]:
        check(git('ls-tree',rev,'--',name).startswith(b'100644 blob '),'Expected regular file '+name)
        obj=rev+b':'+name.encode()
        check(int(git('cat-file','-s',obj))<=2097152,'Oversize file '+name)
        files[name]=git('cat-file','blob',obj)
        if name!='index.html':
            check(digest(files[name])==HASHES[n][name],'Infrastructure change requires review: '+name)
    check(b'<html' in files['index.html'].lower() and b'</html>' in files['index.html'].lower(),'Invalid HTML')
    return rev,files

def request(url,*extra):
    return sp.check_output(['curl','--noproxy','*','--max-time','10','--retry','3','--retry-connrefused','-fsS',*extra,url])

def update(n,retry):
    d=BASE/n
    host=n+'.dawnbringer.net'
    root=Path('/opt')/host
    check(root.is_dir() and not root.is_symlink() and root.stat().st_uid==0 and not root.stat().st_mode&0o022,'Install site first')
    for name,expected in HASHES[n].items():
        p=root/name
        check(not p.is_symlink() and digest(p.read_bytes())==expected,'Unexpected baseline '+name)
    check(not (root/'.env').exists(),'Unexpected Compose environment')
    dc=['docker','compose','--project-directory',root,'-f',root/'compose.yaml']
    img='dawnbringer-'+n+':'
    pending=d/'pending'
    def activate(tag):
        run('docker','tag',img+tag,img+'local')
        run(*dc,'up','-d','--no-build','--pull','never','--force-recreate','--wait','--wait-timeout','90','web')
    def live():
        return request('http://127.0.0.1:'+str(SITES[n])+'/')
    def origin():
        return request('https://'+host+'/','--resolve',host+':443:127.0.0.1')
    def recover():
        rev=pending.read_bytes()
        if not (d/'active').exists() or (d/'active').read_bytes()!=rev:
            print('Restoring previous image',flush=True)
            activate('previous')
            check(live()==origin()==(d/'previous.html').read_bytes(),'Check rollback immediately')
            save(d/'held',rev)
        pending.unlink()
    if pending.exists(): recover()
    if retry: (d/'held').unlink(missing_ok=True)
    target=source(n,d)
    if not target: return
    rev,files=target
    page=files['index.html']
    cid=run(*dc,'ps','-q','web').decode()
    check(bool(cid),'Start the installed site first')
    info=json.loads(run('docker','inspect',cid))[0]
    check(info['Config']['Labels']['com.docker.compose.project.working_dir']==str(root),'Wrong Compose project')
    before=live()
    check(before==origin(),'Check origin before deployment')
    if before!=page:
        with tempfile.TemporaryDirectory(dir=d) as tmp:
            for name,data in files.items():
                p=Path(tmp)/name
                p.write_bytes(data)
                p.chmod(0o644)
            run('docker','build','--network=none','-t',img+'candidate',tmp)
        probe='dawn-family-probe-'+n+'-'+rev.decode()[:12]+'-'+str(os.getpid())
        token=run('docker','run','--rm','-d','--name',probe,'--read-only','--tmpfs','/tmp:rw,noexec,nosuid,nodev,size=8m,mode=1777','--cap-drop=ALL','--security-opt=no-new-privileges','--pids-limit=32','--memory=64m','--network=none',img+'candidate').decode()
        try:
            run('docker','exec',token,'nginx','-t')
            check(sp.check_output(['docker','exec',token,'sh','-c','for i in 1 2 3 4 5; do wget -qO- http://127.0.0.1:8080/ && exit 0; sleep 1; done; exit 1'])==page,'Candidate HTML mismatch')
        finally: run('docker','rm','-f',token)
        run('docker','tag',info['Image'],img+'previous')
        save(d/'previous.html',before)
        save(pending,rev)
        try:
            activate('candidate')
            check(live()==origin()==page,'Origin content mismatch')
            save(d/'active',rev)
        finally: recover()
    else: save(d/'active',rev)
    (d/'held').unlink(missing_ok=True)
    print(host,'verified',rev.decode())

def main(args):
    check(os.geteuid()==0,'Use sudo')
    os.environ.clear()
    os.environ.update(PATH='/usr/sbin:/usr/bin:/sbin:/bin:/usr/local/bin',HOME='/root',LANG='C.UTF-8')
    os.umask(0o077)
    lock=open('/run/dawn-family.lock','a')
    fcntl.flock(lock,fcntl.LOCK_EX)
    if args==['install']: return install()
    check(args and args[0] in SITES and args[1:] in ([],['retry']),'Use install, jeanie [retry], or tino [retry]')
    os.chdir('/')
    update(args[0],len(args)==2)
if __name__=='__main__': main(sys.argv[1:])
