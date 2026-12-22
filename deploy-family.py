import argparse, os, subprocess as sp, tempfile, time, re, sys
from pathlib import Path
def run(*a):
    return sp.run(a,check=True,stdout=sp.PIPE).stdout
import json, hashlib
def download():
    base=Path('/opt/dawn-web')
    for f in [base/'deploy',base/'known_hosts']:
        if not f.is_file():sys.exit('Missing web deployment file: '+str(f))
    env=dict(os.environ,GIT_TERMINAL_PROMPT='0',GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL='/dev/null',
        GIT_SSH_COMMAND='ssh -F /dev/null -i /opt/dawn-web/deploy -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile=/opt/dawn-web/known_hosts -o GlobalKnownHostsFile=/dev/null -o BatchMode=yes -o ConnectTimeout=10')
    with tempfile.TemporaryDirectory(dir='/var/tmp') as tmp:
        def git(*args):
            return sp.check_output(['git',*args],cwd=tmp,env=env)
        git('init','--bare','-q')
        git('fetch','--no-tags','--depth=1','--no-recurse-submodules','git@github.com:AngeliqueDawnbringer/dawnbringer.net.git','refs/heads/offline/family-placeholders-20261222')
        raw=git('show','FETCH_HEAD:family-placeholders.json')
    if hashlib.sha256(raw).hexdigest()!='261d885cccc769d88eb8b78dfdab683c4fd421c0c8d1195777fdf0487a65d065':
        sys.exit('Unexpected site bundle checksum')
    return json.loads(raw)
import fcntl, shutil, secrets
from contextlib import contextmanager
LIVE=Path('/etc/letsencrypt/live')
WEB=Path('/var/www/dawn-family-acme')
ETC=Path('/etc/nginx')
TAG='# Managed by dawn-family-v2\n'

def check(ok,msg):
    if not ok: raise RuntimeError(msg)

def layout(conf,host):
    patterns=re.findall(r'^\s*include\s+["\x27]?([^;\s"\x27]+)["\x27]?\s*;',conf,re.M)
    for folder in ('sites-enabled','conf.d'):
        for suffix in ('','.conf'):
            for prefix in (str(ETC)+'/', ''):
                if prefix+folder+'/*'+suffix in patterns:
                    link=ETC/folder/(host+suffix)
                    return (ETC/'sites-available'/link.name if folder=='sites-enabled' else link),link
    raise RuntimeError('No supported nginx site include in nginx -T')

def render(host,port,cert,v6):
    def listen(p,opt=''):
        return f'listen {p}{opt};'+(f'\n    listen [::]:{p}{opt};' if v6 else '')
    action=f'return 301 https://{host}$request_uri;' if cert else 'return 404;'
    text=TAG+f"""server {{
    {listen(80)}
    server_name {host};
    location ^~ /.well-known/acme-challenge/ {{
        root {WEB};
        default_type text/plain;
        try_files $uri =404;
    }}
    location / {{ {action} }}
}}
"""
    if cert:
        text+=f"""server {{
    {listen(443,' ssl')}
    server_name {host};
    ssl_certificate {cert}/fullchain.pem;
    ssl_certificate_key {cert}/privkey.pem;
    location / {{
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto https;
        proxy_pass http://127.0.0.1:{port};
    }}
}}
"""
    return text

def atomic(path,text):
    with tempfile.NamedTemporaryFile(mode='w',dir=path.parent,delete=False) as t:
        t.write(text)
    os.replace(t.name,path)

def reload_nginx():
    r=sp.run(['nginx','-t'],stderr=sp.PIPE)
    msg=r.stderr.decode()
    check(r.returncode==0 and 'conflicting server name' not in msg,msg)
    run('systemctl','reload','nginx')
    time.sleep(2)

@contextmanager
def configuration(dest,link):
    dest.parent.mkdir(exist_ok=True,mode=0o755)
    before=dest.read_text() if dest.exists() else None
    created=False
    def apply(text):
        nonlocal created
        atomic(dest,text)
        if dest!=link and not link.is_symlink():
            link.symlink_to(dest)
            created=True
        reload_nginx()
    try: yield apply
    except BaseException:
        if created: link.unlink()
        if before is None: dest.unlink(missing_ok=True)
        else: atomic(dest,before)
        reload_nginx()
        raise

def matching(d,host):
    if not re.fullmatch('/[a-zA-Z0-9_./-]+',str(d)): return False
    chain=d/'fullchain.pem'
    if not chain.is_file() or not (d/'privkey.pem').is_file(): return False
    r=sp.run(['openssl','x509','-in',chain,'-noout','-checkhost',host],stdout=sp.PIPE)
    return r.returncode==0 and b'does match certificate' in r.stdout and sp.run(['openssl','x509','-in',chain,'-noout','-checkend','3600'],stdout=sp.PIPE).returncode==0

def issue(host):
    token=secrets.token_hex(18)
    probe=WEB/'.well-known/acme-challenge'/token
    probe.write_text(token)
    probe.chmod(0o644)
    try:
        url='http://'+host+'/.well-known/acme-challenge/'+token
        for extra in (['--resolve',host+':80:127.0.0.1'],[]):
            check(run('curl','-fsSL','--max-time','20',*extra,url)==token.encode(),
                  'Challenge failed at '+url+' Check A/AAAA, port 80 and CDN redirects.')
    finally: probe.unlink(missing_ok=True)
    name='dawn-family-'+host
    print('Requesting certificate for',host,flush=True)
    sp.run(['certbot','certonly','--webroot','-w',WEB,'--cert-name',name,'-d',host,
            '--keep-until-expiring'],umask=0o022,check=True)
    check(matching(LIVE/name,host),'Certificate verification failed')
    return LIVE/name

def renewal():
    hook=Path('/etc/letsencrypt/renewal-hooks/deploy/95-dawn-family')
    hook.parent.mkdir(parents=True,exist_ok=True)
    text="""#!/bin/sh
case "$RENEWED_LINEAGE" in
  /etc/letsencrypt/live/dawn-family-jeanie.dawnbringer.net|/etc/letsencrypt/live/dawn-family-tino.dawnbringer.net)
    /usr/sbin/nginx -t && /usr/bin/systemctl reload nginx ;;
esac
"""
    if os.path.lexists(hook):
        check(not hook.is_symlink() and hook.read_text()==text,'Existing renewal hook differs')
    else: atomic(hook,text)
    hook.chmod(0o755)
def renewal_status():
    try:
        state=run('systemctl','show','certbot.timer','-p','LoadState','-p','ActiveState','-p','UnitFileState').decode().splitlines()
        print('certbot.timer (unchanged):',', '.join(state),flush=True)
        if 'ActiveState=active' in state and not any('masked' in v for v in state):
            return
    except (OSError,sp.CalledProcessError) as e:
        print('Could not inspect certbot.timer:',e,flush=True)
    print('WARNING: Verify that your existing renewal job covers both certificates and reloads nginx.',flush=True)

BOUNDARY='# End of preserved nginx configuration. Managed Jeanie servers follow.\n'

def split_jeanie(raw):
    if raw.startswith(TAG):
        return raw[len(TAG):].partition(BOUNDARY)[0] if BOUNDARY in raw else ''
    host='jeanie.dawnbringer.net'
    found=0
    def move(match):
        nonlocal found
        body=match['names']
        # Skip comments, preserve all other names and spacing verbatim.
        tokens=list(re.finditer(r'#[^\n]*|"[^"]*"|\x27[^\x27]*\x27|[^\s#]+',body))
        names=[t for t in tokens if not t[0].startswith('#')]
        hits=[t for t in names if t[0].strip('"\x27').lower().rstrip('.')==host]
        if not hits: return match[0]
        check(all(re.fullmatch(r'[a-zA-Z0-9_.*-]+',t[0].strip('"\x27')) for t in names),
              'Review complex server_name at line '+str(raw.count('\n',0,match.start())+1))
        # Keep a sole-name block valid without assigning any other public name.
        replacement='retired-jeanie.invalid' if len(hits)==len(names) else ''
        for t in reversed(hits):
            body=body[:t.start()]+replacement+body[t.end():]
        found+=len(hits)
        return match['lead']+body+';'
    out=re.sub(r'(?m)(?P<lead>^[ \t]*server_name\s+|(?<=\{)[ \t]*server_name\s+)(?P<names>(?:#[^\n]*|[^;#{}])+);',move,raw)
    check(found,'No explicit Jeanie server_name found. Inspect server_name and include lines in the existing file.')
    print('Moving',found,'exact Jeanie name(s). Preserving other nginx directives.',flush=True)
    return out

def backup_jeanie(dest):
    check(dest==ETC/'sites-available'/'jeanie.dawnbringer.net' and dest.is_file()
          and not dest.is_symlink() and dest.stat().st_nlink==1,'Unexpected Jeanie site path')
    raw=dest.read_text()
    preserved=split_jeanie(raw)
    folder=Path(tempfile.mkdtemp(prefix='dawn-jeanie-',dir='/var/backups'))
    copy=folder/dest.name
    shutil.copy2(dest,copy)
    check(copy.read_bytes()==dest.read_bytes(),'Backup verification failed')
    print('Jeanie nginx backup:',copy,flush=True)
    return preserved

def deploy(n,port,data,custom,replace=False):
    host=n+'.dawnbringer.net'
    conf=run('nginx','-T').decode()
    dest,link=layout(conf,host)
    print(host,'using',link,flush=True)
    takeover=replace and n=='jeanie' and dest==ETC/'sites-available'/host
    if os.path.lexists(dest):
        check(not dest.is_symlink() and dest.is_file() and (takeover or dest.read_text().startswith(TAG)),
              'Review existing file '+str(dest))
    if dest!=link and os.path.lexists(link):
        check(link.is_symlink() and link.resolve()==dest and dest.exists(),'Review existing link '+str(link))
    for section in re.split(r'(?m)^# configuration file ',conf):
        if any(host in names.split() for names in re.findall(r'(?m)^\s*server_name\s+([^;]+);',section)):
            check(section.startswith(str(link)+':\n') and (takeover or section.startswith(str(link)+':\n'+TAG)),
                  'Existing nginx host in '+section.splitlines()[0])
    preserved=''
    if dest.exists() and n=='jeanie':
        if takeover: preserved=backup_jeanie(dest)
        elif dest.read_text().startswith(TAG): preserved=split_jeanie(dest.read_text())
    def merged(text):
        return TAG+preserved.rstrip('\n')+'\n'+BOUNDARY+text[len(TAG):] if preserved else text
    root=Path('/opt')/host
    check(not root.is_symlink(),'Unexpected site symlink')
    existing=run('docker','ps','-aq','--filter','label=com.docker.compose.project=dawnbringer-'+n).strip()
    if root.exists():
        check(root.stat().st_uid==0 and not root.stat().st_mode&0o022 and
              {p.name for p in root.iterdir()}==set(data) and all(
              not (root/f).is_symlink() and (root/f).read_text()==body for f,body in data.items()),
              'Review existing directory '+str(root))
    else:
        check(not existing,'Compose project already exists')
        with tempfile.TemporaryDirectory(dir=root.parent) as tmp:
            for f,body in data.items():
                p=Path(tmp)/f
                p.write_text(body)
                p.chmod(0o644)
            Path(tmp).rename(root)
    dc=['docker','compose','--project-directory',root,'-f',root/'compose.yaml']
    page=data['index.html'].encode()
    backend=f'http://127.0.0.1:{port}/'
    if existing:
        ids=run(*dc,'ps','-aq','web').split()
        check(len(ids)==1,'Unknown Compose project')
        info=json.loads(run('docker','inspect',ids[0].decode()))[0]
        check(info['Config']['Labels']['com.docker.compose.project.working_dir']==str(root),'Wrong project directory')
    try:
        run(*dc,'config','-q')
        if not existing:
            print('Building',host,flush=True)
            run(*dc,'build','--pull')
            run(*dc,'run','--rm','--no-deps','web','-t')
        run(*dc,'up','-d','--no-recreate','--wait','--wait-timeout','90')
        check(run('curl','-fsS','--max-time','10',backend)==page,'Container returned unexpected content')
        dirs=[custom] if custom else [LIVE/('dawn-family-'+host),LIVE/host,LIVE/'dawnbringer.net',*sorted(LIVE.glob('*'))]
        cert=next((d for d in dirs if matching(d,host)),None)
        if custom: check(cert,'Supplied certificate does not cover '+host)
        v6=Path('/proc/net/if_inet6').exists() and bool(Path('/proc/net/if_inet6').read_text().strip())
        with configuration(dest,link) as apply:
            if not cert:
                if not shutil.which('certbot'):
                    sp.run(['apt-get','update'],umask=0o022,check=True)
                    sp.run(['apt-get','install','-y','--no-remove','--no-install-recommends','certbot'],umask=0o022,check=True)
                apply(merged(render(host,port,None,v6)))
                cert=issue(host)
            if cert==LIVE/('dawn-family-'+host): renewal()
            apply(merged(render(host,port,cert,v6)))
            check(run('curl','-fsS','--max-time','15','--resolve',host+':443:127.0.0.1','https://'+host+'/')==page,
                  'Origin HTTPS content mismatch')
    except BaseException:
        if not existing: sp.run(dc+['down'])
        raise
    print(host,'origin HTTPS verified',flush=True)
    result=sp.run(['curl','-fsS','--max-time','20','https://'+host+'/'],stdout=sp.PIPE)
    check(result.returncode==0 and result.stdout==page,'Origin active, public HTTPS pending. Check DNS and CDN settings.')
    print(host,'public URL verified')

def main():
    parser=argparse.ArgumentParser(description='Install family placeholders on Debian with nginx and Certbot.')
    parser.add_argument('--cert-dir',type=Path)
    parser.add_argument('--replace-jeanie',action='store_true',help='Only deploy Jeanie and back up and replace her dedicated nginx site')
    opt=parser.parse_args()
    if opt.cert_dir: check(re.fullmatch('/[a-zA-Z0-9_./-]+',str(opt.cert_dir)),'Invalid certificate path')
    check(os.geteuid()==0,'Run with sudo')
    os.environ.clear()
    os.environ.update(PATH='/usr/sbin:/usr/bin:/sbin:/bin:/usr/local/bin:/snap/bin',HOME='/root',LANG='C.UTF-8')
    os.umask(0o077)
    os.chdir('/')
    lock=open('/run/dawn-family.lock','a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    run('docker','compose','version')
    run('nginx','-t')
    data=download()
    for d in [WEB,WEB/'.well-known',WEB/'.well-known/acme-challenge']:
        check(not d.is_symlink() and (not d.exists() or (d.stat().st_uid==0 and not d.stat().st_mode&0o022)),'Unsafe webroot')
        d.mkdir(exist_ok=True)
        d.chmod(0o755)
    failed=[]
    results=[]
    for n,port in [('jeanie',18181),('tino',18182)]:
        if opt.replace_jeanie and n!='jeanie': continue
        try:
            deploy(n,port,data[n],opt.cert_dir,opt.replace_jeanie)
            results.append(n+': origin and public HTTPS verified')
        except Exception as e:
            print(n,'FAILED:',e,file=sys.stderr,flush=True)
            failed.append(n)
            results.append(n+': FAILED - '+str(e))
    print('\nDeployment summary',*results,sep='\n',flush=True)
    renewal_status()
    if failed: sys.exit('Check above errors for '+', '.join(failed))

if __name__=='__main__': main()
