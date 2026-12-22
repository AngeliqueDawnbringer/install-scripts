"""One-time Debian installer. Run with sudo python3 -I deploy-family.py.
Requires existing matching Let's Encrypt certificates or --cert-dir /path/to/wildcard.
The directory must contain fullchain.pem and privkey.pem.
"""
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
def main():
    parser=argparse.ArgumentParser(description='Requires Docker Compose v2, host nginx and existing TLS certificates.')
    parser.add_argument('--cert-dir',type=Path,help='Absolute wildcard certificate directory containing fullchain.pem and privkey.pem')
    opt=parser.parse_args()
    if os.geteuid(): sys.exit('Run as root')
    os.environ.clear()
    os.environ.update(PATH='/usr/sbin:/usr/bin:/sbin:/bin:/usr/local/bin',HOME='/root',LANG='C.UTF-8')
    os.umask(0o077)
    conf=run('nginx','-T').decode()
    if not re.search(r'include\s+/etc/nginx/conf.d/\*\.conf;',conf): sys.exit('Check nginx conf.d include')
    run('docker','compose','version')
    jobs=[]
    for n,port in [('jeanie',18181),('tino',18182)]:
        host=n+'.dawnbringer.net'
        dest=Path('/etc/nginx/conf.d')/(host+'.conf')
        root=Path('/opt')/host
        if host in conf or any(os.path.lexists(p) for p in (dest,root)):
            sys.exit('Review existing host configuration for '+host)
        if run('docker','ps','-aq','--filter','label=com.docker.compose.project=dawnbringer-'+n).strip():
            sys.exit('Existing Compose project for '+host)
        cert=None
        for d in ([opt.cert_dir] if opt.cert_dir else [Path('/etc/letsencrypt/live')/k for k in (host,'dawnbringer.net')]):
            if not re.fullmatch('/[a-zA-Z0-9_./-]+',str(d)): sys.exit('Invalid certificate path')
            chain=d/'fullchain.pem'
            key=d/'privkey.pem'
            if not chain.is_file() or not key.is_file(): continue
            if b'does match certificate' in run('openssl','x509','-in',chain,'-noout','-checkhost',host):
                run('openssl','x509','-in',chain,'-noout','-checkend','3600')
                cert=d
                break
        if not cert: sys.exit('Missing matching TLS certificate for '+host+' (see --help)')
        jobs.append((n,host,port,dest,root,cert))
    DATA=download()
    added=[]; started=[]
    try:
        for n,host,port,dest,root,cert in jobs:
            root.mkdir()
            for f,body in DATA[n].items():
                p=root/f
                p.write_text(body)
                p.chmod(0o644)
            dc=['docker','compose','--project-directory',root,'-f',root/'compose.yaml']
            print('Building',host,flush=True)
            run(*dc,'config','-q')
            run(*dc,'build','--pull')
            run(*dc,'run','--rm','--no-deps','web','-t')
            started.append(dc)
            run(*dc,'up','-d','--wait','--wait-timeout','90')
            if run('curl','-fsS','--max-time','10',f'http://127.0.0.1:{port}/')!=DATA[n]['index.html'].encode():
                raise RuntimeError(host+' failed content check')
        for n,host,port,dest,root,cert in jobs:
            with dest.open('x') as out:
                added.append(dest)
                out.write(f"""server {{
    listen 80;
    server_name {host};
    return 301 https://{host}$request_uri;
}}
server {{
    listen 443 ssl;
    server_name {host};
    ssl_certificate {cert}/fullchain.pem;
    ssl_certificate_key {cert}/privkey.pem;
    location / {{
        proxy_set_header Host $host;
        proxy_pass http://127.0.0.1:{port};
    }}
}}
""")
        run('nginx','-t')
        run('systemctl','reload','nginx')
        time.sleep(2)
        for n,host,port,dest,root,cert in jobs:
            if run('curl','-fsS','--max-time','10','--resolve',host+':443:127.0.0.1','https://'+host+'/')!=DATA[n]['index.html'].encode():
                raise RuntimeError(host+' failed HTTPS check')
            print(host,'origin HTTPS verified')
    except BaseException:
        for p in added: p.unlink(missing_ok=True)
        if added:
            run('nginx','-t')
            run('systemctl','reload','nginx')
        for dc in started: sp.run(dc+['down'])
        print('Inspect newly created /opt site directories before retrying.',file=sys.stderr)
        raise
if __name__=='__main__': main()
