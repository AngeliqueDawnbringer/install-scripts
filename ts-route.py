#!/usr/bin/python3
"""TechShift first nginx cutover. Run with sudo python3 -I ts-route.py plan, apply or undo."""
import fcntl, json, os, re, runpy, stat, subprocess, sys, tempfile
from pathlib import Path

LINK = Path('/etc/nginx/sites-enabled/techshift')
DATA = Path('/var/lib/techshift-web-production')
AGENT = Path('/opt/techshift-web-production/site.py')
ENV = {'PATH':'/usr/sbin:/usr/bin:/sbin:/bin','HOME':'/root'}

def check(ok, msg):
    if not ok:
        raise RuntimeError(msg)

CONF=Path('/etc/nginx/conf.d')
ROUTE='/etc/techshift-web-production/route.conf'
TAG='# Managed TechShift production v2'

def snippet(name):
    p=CONF.parent/'snippets/security.txt.conf' if name=='security.txt' else CONF/(name+'.conf')
    st=p.stat()
    check(st.st_uid==os.geteuid() and not st.st_mode & 0o022 and stat.S_ISREG(st.st_mode),'Unsafe snippet '+name)
    return p.read_text().strip()

def clean(s):
    return re.sub(r'(?m)^\s*#.*$','',s).strip()

def indent(s):
    return '\n'.join('    '+line for line in s.splitlines())

def candidate(src):
    text=clean(src.decode())
    parts=re.findall(r'(?ms)^\s*server\s*\{([^{}]*)\}',text)
    check(len(parts)==3 and not re.sub(r'(?ms)^\s*server\s*\{[^{}]*\}','',text).strip(),
          'Expected the three original TechShift blocks. No change.')
    wildcard='techshift.* www.techshift.*'
    exact='techshift.eu www.techshift.eu'
    blocks=[]
    for block,expected in zip(parts,(wildcard,wildcard,exact)):
        rows=[s.strip()+';' for s in re.sub(r'(?m)\s+#.*$','',block).split(';') if s.strip()]
        names=[' '.join(r[:-1].split()[1:]) for r in rows if r.startswith('server_name ' ) or r.startswith('server_name\t')]
        check(names==[expected],'Unexpected domain or block order. No change.')
        check(all(r.split()[0] in ('server_name','return','root','access_log','error_log','include',
              'ssl_certificate','ssl_certificate_key','ssl_trusted_certificate') for r in rows),
              'Unrecognised directive in original vhost. No change.')
        check(all(re.fullmatch(r'include\s+/etc/nginx/conf\.d/(default_listen|default_site|default_ssl|default_php8|letsencrypt)\.conf;',r)
                  for r in rows if r.split()[0]=='include'),'Unknown include. No change.')
        blocks.append(rows)
    http,aliases,site=blocks
    def select(rows,keyword):
        return [r for r in rows if r.split()[0]==keyword]
    def compact(row):
        return ' '.join(row.split())
    check(list(map(compact,select(http,'return')))==['return 301 https://$host$request_uri;'] and
          list(map(compact,select(aliases,'return')))==['return 301 https://techshift.eu$request_uri;']
          and not select(site,'return'),'Unexpected redirect layout.')
    listeners=snippet('default_listen')
    tls=snippet('default_ssl')
    acme=snippet('letsencrypt')
    security=snippet('default_site')
    for name,value in [('default_listen',listeners),('default_ssl',tls),('letsencrypt',acme)]:
        check(not re.search(r'(?m)(?:^|[;{}])\s*(?:server_name|server\s*\{|include|fastcgi_pass|proxy_pass|uwsgi_pass|scgi_pass)\b',clean(value)),
              'Review nested routing in '+name+'. No change.')
    # Debian host layout: port 80 in default_listen, 443 in default_site.
    # Older layouts can also declare 443 in default_ssl. Never emit it twice.
    def binds(value):
        return [re.sub(r'\s+',' ',x.strip()) for x in
                re.findall(r'(?m)^[ \t]*listen[ \t]+[^;#\n]+;',clean(value))]
    plain=binds(listeners)
    https=binds(security)+binds(tls)
    check(plain and all(re.match(r'listen (?:\S+:)?80(?: |;)',x) for x in plain),
          'Expected HTTP listeners in default_listen.conf. No change.')
    check(https and all(re.match(r'listen (?:\S+:)?443 ',x) and 'ssl' in x[:-1].split() for x in https),
          'Expected HTTPS listeners in default_site.conf or default_ssl.conf. No change.')
    check(not any('default_server' in x for x in plain+https),'Refusing to become default server.')
    listeners='\n'.join(dict.fromkeys(plain))
    tls='\n'.join([*dict.fromkeys(https),re.sub(r'(?m)^[ \t]*listen[ \t]+[^;#\n]+;', '',tls)])
    check(not re.search(r'\blocation\s',clean(tls)+'\n'+clean(listeners)),'Review routing inside listener snippets.')
    check(re.search(r'(?m)^\s*location\s+[^{}\n]*well-known',clean(acme)),'Cannot identify the ACME handler. No change.')
    # Copy the local challenge location. A relative webroot previously inherited the old site root.
    if not re.search(r'\b(?:root|alias)\s',clean(acme)):
        roots=select(site,'root')
        check(len(roots)==1 and compact(roots[0])=='root /var/www/techshift/html;','Unknown ACME webroot.')
        acme,n=re.subn(r'(?m)^(\s*location\s+[^{}\n]*well-known[^{}\n]*\{)',r'\1\n        root /var/www/techshift/html;\n',acme)
        check(n==1,'Review ACME location before switching.')
    # Preserve server-level security headers, never legacy PHP or static content locations.
    headers=[]
    depth=0
    for line in clean(security).splitlines():
        if depth==0 and re.match(r'^\s*add_header\s',line):
            check(line.strip().endswith(';'),'Review multiline header in default_site.conf')
            headers.append(line.strip())
        if depth==0:
            leaf=re.fullmatch(r'\s*include\s+/etc/nginx/(conf\.d/default_headers|snippets/security\.txt)\.conf;\s*(?:#.*)?',line)
            if leaf:
                value=snippet(leaf[1].split('/')[-1])
                check(not re.search(r'(?m)^\s*(?:include|listen|server_name|fastcgi_pass|proxy_pass)\b',clean(value)),
                      'Review nested directives in '+leaf[1])
                headers.append(value)
        depth+=line.count('{')-line.count('}')
    def server(*items):
        return 'server {\n'+indent('\n'.join(x for x in items if x))+'\n}\n'
    def secure(rows,names,handler):
        certs=[r for r in rows if r.startswith('ssl_')]
        check(len(select(certs,'ssl_certificate'))==len(select(certs,'ssl_certificate_key'))==2,
              'Expected both TechShift certificate pairs.')
        check(all(r.split()[1].startswith('/etc/letsencrypt/live/techshift') for r in certs),
              'Unexpected certificate path.')
        return server('server_name '+names+';',*select(rows,'access_log'),*select(rows,'error_log'),
                      *certs,tls,*headers,acme,handler)
    check(not re.search(r'(?m)^\s*(?:location\s+(?:=\s+)?/\s*\{|root\s|alias\s)',clean(acme).split('location',1)[0]),'Check ACME scope.')
    result=TAG+'\n'+server(listeners,'server_name '+wildcard+';',acme,
             'location / { return 301 https://$host$request_uri; }')
    result+='\n'+secure(aliases,wildcard,'location / { return 301 https://techshift.eu$request_uri; }')
    result+='\n'+secure(site,exact,'proxy_cache off;\ninclude '+ROUTE+';')
    return result.encode()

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

def verify_names(agent,sha):
    def fetch(name,port,path):
        scheme='https' if port==443 else 'http'
        return agent['run']('curl','-qsS','--noproxy','*','--max-time','7',
                   '--resolve',f'{name}:{port}:127.0.0.1','-o','/dev/null','-D','-',
                   '-w','\n%{http_code}',f'{scheme}://{name}{path}',timeout=10).replace('\r','')
    for name in ('techshift.eu','www.techshift.eu'):
        path='/customer-cases/?check=1'
        result=fetch(name,80,path)
        check(result.endswith('\n301') and re.findall(r'(?im)^location:[ \t]*(\S+)',result)==
              ['https://'+name+path],'HTTP redirect mismatch for '+name)
    result=fetch('www.techshift.eu',443,'/')
    check(result.endswith('\n200') and re.findall(r'(?im)^x-techshift-build:[ \t]*(\S+)',result)==[sha] and
          re.findall(r'(?im)^x-techshift-slot:[ \t]*(\S+)',result)==['blue'],'WWW HTTPS mismatch')

def cutover(action,agent):
    path=LINK.resolve(strict=True)
    check(path.parent in (LINK.parent,LINK.parent.parent/'sites-available') and path.is_file(),'Unexpected site path')
    st=path.stat()
    check(st.st_uid==os.geteuid() and st.st_nlink==1 and not st.st_mode & 0o022,'Unexpected site ownership or permissions')
    state=json.loads((DATA/'state.json').read_bytes())
    check(state.get('active')=='blue' and state.get('hold') is True and not state.get('pending'),'Need prepared, held blue')
    agent['unchanged']('blue')
    backup=DATA/'nginx-before-v2.bak'
    receipt=DATA/'nginx-applied-v2.conf'
    current=path.read_bytes()
    if action in ('apply','plan'):
        new=candidate(current)
        if action=='plan':
            print(new.decode())
            return
        agent['wait']('blue',state['slots']['blue'])
        run('nginx','-t')
        if not backup.exists():
            with backup.open('xb') as f:
                f.write(current)
                f.flush()
                os.fsync(f.fileno())
        check(not backup.is_symlink() and backup.read_bytes()==current,'Backup differs. Stop for review.')
        check(not receipt.is_symlink(),'Unsafe receipt')
        agent['atomic'](receipt,new)
        print('Backup',backup,flush=True)
    else:
        new=backup.read_bytes()
        check(current.startswith(TAG.encode()) and receipt.read_bytes()==current,'Configuration drift. Refusing rollback.')
    replace(path,current,new)
    reload_attempted=False
    try:
        run('nginx','-t')
        reload_attempted=True
        run('systemctl','reload','nginx')
        if action=='apply':
            agent['wait']('blue',state['slots']['blue'],True)
            verify_names(agent,state['slots']['blue']['sha'])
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
        check(os.geteuid()==0 and sys.argv[1:] in (['apply'],['undo'],['plan']),'Use sudo python3 -I ts-route.py plan, apply or undo')
        for folder in (DATA,AGENT.parent,AGENT):
            check(folder.resolve()==folder and folder.stat().st_uid==0 and not folder.stat().st_mode & 0o022,'Unsafe updater path')
        with (DATA/'update.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            cutover(sys.argv[1],runpy.run_path(str(AGENT)))
    except Exception as e:
        sys.exit('Stopped: '+str(e))
