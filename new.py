"""Public staging bootstrap for the existing Debian Docker and nginx host."""
import fcntl, json, os, re, shutil, socket, subprocess as sp, sys, tempfile, time
from pathlib import Path

HOST = "new.dawnbringer.net"
REPO = "AngeliqueDawnbringer/dawnbringer.net"
REV = "922e1067474c0e9a7ca153755293b38cade5f82d"
BASE = Path("/opt/dawn-web")
STATE = Path("/var/lib/dawn-web")
SITE = Path("/etc/nginx/sites-enabled/zz-dawn-new.conf")
LIVE = Path("/etc/letsencrypt/live") / HOST
WEB = Path("/var/lib/dawn-new-acme")
MARK = "# Managed by Dawn public staging v1\n"
SRC = BASE / REV
KEY = BASE / "deploy"

def require(ok, message):
    if not ok:
        raise RuntimeError(message)

def run(*cmd, capture=False, **kw):
    return sp.run(cmd, check=True, text=True, stdout=sp.PIPE if capture else None, **kw).stdout

def read(*cmd):
    return run(*cmd, capture=True).strip()

def config():
    result = sp.run(["nginx","-T"], text=True, capture_output=True)
    require(result.returncode == 0, "Existing nginx check failed. Run sudo nginx -t.")
    require(not any(HOST in line and "conflicting server name" in line for line in result.stderr.splitlines()), "Conflicting nginx server name")
    return result.stdout

def inspect(cfg):
    files = re.split(r"(?m)^# configuration file (.+):$",cfg)
    seen = set()
    for path, body in zip(files[1::2],files[2::2]):
        for names in re.findall(r"\bserver_name\s+([^;]+);",re.sub(r"#.*","",body)):
            if HOST in names.lower().replace('"','').replace("'","").split():
                seen.add(path)
    require(not (seen-{str(SITE)}), "Existing staging hostname in "+", ".join(sorted(seen))+". No overwrite.")
    if os.path.lexists(SITE):
        require(not SITE.is_symlink() and SITE.is_file() and SITE.read_text().startswith(MARK), "Unmanaged staging site")
    require(re.search(r"(?m)^\s*include\s+/etc/nginx/sites-enabled/\*(?:\.conf)?\s*;",cfg), "Review custom nginx includes first")

def render(ipv6, secure):
    def listen(port):
        opt = ' ssl' if port == 443 else ''
        return f'listen {port}{opt};' + (f'\n    listen [::]:{port}{opt};' if ipv6 else '')
    action = 'return 301 https://'+HOST+'$request_uri;' if secure else 'return 404;'
    text = MARK + f"""server {{
    {listen(80)}
    server_name {HOST};
    location ^~ /.well-known/acme-challenge/ {{ root {WEB}; }}
    location / {{ {action} }}
}}
"""
    if secure:
        text += f"""server {{
    {listen(443)}
    server_name {HOST};
    ssl_certificate {LIVE}/fullchain.pem;
    ssl_certificate_key {LIVE}/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    add_header X-Robots-Tag noindex always;
    location / {{
        limit_except GET {{ deny all; }}
        access_log off;
        proxy_cache off;
        proxy_set_header Host {HOST};
        proxy_set_header X-Dawn-Client $remote_addr;
        proxy_set_header Authorization "";
        proxy_set_header Cookie "";
        proxy_pass http://127.0.0.1:18081;
    }}
}}
"""
    return text

def atomic(text):
    if text is None:
        SITE.unlink(missing_ok=True)
        return
    with tempfile.NamedTemporaryFile(dir=SITE.parent,prefix=".dawn-stage-",delete=False,mode="w") as f:
        f.write(text)
        os.fchmod(f.fileno(),0o644)
    os.replace(f.name,SITE)

def activate(text,ipv6):
    atomic(text)
    cfg = config()
    inspect(cfg)
    label = "# configuration file "+str(SITE)+":"
    require(label in cfg, "nginx did not include staging")
    before = cfg.split(label,1)[0]
    for port in (80,443):
        for addr in (["","[::]:"] if ipv6 else [""]):
            if f"listen {addr}{port}" not in text: continue
            prefix = re.escape(addr) if addr else r"(?:(?:0\.0\.0\.0|\*):)?"
            pattern = r"\blisten\s+"+prefix+str(port)+r"(?=[;\s])[^;]*;"
            clean = lambda s: re.sub(r"#.*","",s)
            require(re.search(pattern,clean(before)) or any("default_server" in x for x in re.findall(pattern,clean(cfg))),"Refusing a new default listener on "+addr+str(port))
    run("systemctl","reload","nginx")

def probe(tls):
    origin = "https://"+HOST if tls else "http://127.0.0.1:18081"
    args = ["curl","-qfsS","--noproxy","*","--max-time","10","--resolve",HOST+":443:127.0.0.1"]
    for path in ["/","/about/","/tools/","/tools/services/","/cookies","/sitemap.xml"]:
        result = read(*args,"-i",origin+path)
        require(re.search(r"^HTTP/\S+ 200\b",result) and re.search(r"(?im)^x-robots-tag:\s*noindex",result),"Unexpected staging response: "+path)
        if path=="/":
            require("https://"+HOST+"/" in result and "replace@example.org" not in result,"Review staging settings")

def checkout():
    if not KEY.exists():
        require(not Path(str(KEY)+".pub").exists(),"Existing public key without private key")
        run("ssh-keygen","-q","-t","ed25519","-N","","-C","new.dawnbringer.net","-f",KEY)
    known = BASE/"known_hosts"
    known.write_text("github.com ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl\n")
    os.environ["GIT_SSH_COMMAND"]=f"ssh -F /dev/null -i {KEY} -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile={known} -o GlobalKnownHostsFile=/dev/null -o BatchMode=yes -o ConnectTimeout=10"
    remote="git@github.com:"+REPO+".git"
    if not SRC.exists():
        if sp.run(["git","ls-remote","--exit-code",remote,"refs/heads/main"],stdout=sp.DEVNULL).returncode:
            print("Add this read-only website deploy key at https://github.com/"+REPO+"/settings/keys/new")
            print(Path(str(KEY)+".pub").read_text())
            run("ssh-keygen","-lf",str(KEY)+".pub")
            input("Press Enter after adding it: ")
        with tempfile.TemporaryDirectory(dir=BASE) as tmp:
            run("git","clone","--no-tags","--single-branch","--branch","main","--no-checkout",remote,tmp+"/repo")
            run("git","-C",tmp+"/repo","checkout","--detach",REV,umask=0o022)
            os.rename(tmp+"/repo",SRC)
    require(read("git","-C",SRC,"rev-parse","HEAD")==REV and not read("git","-C",SRC,"status","--porcelain"),"Check staging checkout")

def prepare():
    fresh = not (BASE/"started").exists()
    if fresh:
        require(not os.path.lexists(STATE) and not read("docker","ps","-aq","--filter","label=com.docker.compose.project=dawn-web") and "dawn-web_web_data" not in read("docker","volume","ls","-q").split(),"Existing website resources. Inspect before reusing.")
        with socket.socket() as sock: sock.bind(("127.0.0.1",18081))
        (BASE/"started").touch()
    def web(*args,**kw):
        return run("bash",SRC/"stack/web.sh",*args,**kw)
    web("prepare")
    for path,file in [("settings","settings.json"),("articles/10","cookies.json")]:
        marker=BASE/("published-"+file)
        if marker.exists(): continue
        data=json.loads((SRC/"stack"/file).read_text())
        if path=="settings":
            email=input("Public contact email for the website: ").strip()
            require(re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+",email) and email!="replace@example.org","Enter a valid contact email")
            data["data"]["email"]=email
        # The publisher refuses overwrites at expected version zero.
        web("put",path,input=json.dumps(data),capture=True)
        marker.touch()
    probe(False)
    (BASE/"ready").touch()

def main():
    require(os.geteuid()==0,"Use sudo python3 -I new.py")
    os.umask(0o077)
    os.environ.clear()
    os.environ.update(PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",HOME="/root",LANG="C.UTF-8",WEB_STATE=str(STATE),WEB_PORT="18081",WEB_ORIGIN="https://"+HOST,COMPOSE_PROJECT_NAME="dawn-web",GIT_TERMINAL_PROMPT="0")
    lock=open("/run/dawn-new.lock","w")
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    require(read("docker","context","show")=="default","Expected local Docker")
    run("docker","compose","version")
    require(" --wait " in read("docker","compose","up","--help"),"Compose with --wait required")
    inspect(config())
    ips=sorted({x[4][0] for x in socket.getaddrinfo(HOST,443,type=socket.SOCK_STREAM)})
    print(HOST, *ips)
    ipv6=any(":" in ip for ip in ips)
    if os.path.lexists(BASE):
        require(not BASE.is_symlink() and (BASE/".managed").is_file(),"Unmanaged /opt/dawn-web")
    else:
        BASE.mkdir(mode=0o700)
        (BASE/".managed").touch()
    checkout()
    if not (BASE/"ready").exists(): prepare()
    else: probe(False)
    print("Local website checks passed. Live homepage and API unchanged.")
    if input("Type PUBLIC to enable public staging over HTTPS: ").strip()!="PUBLIC": return
    prior=SITE.read_text() if SITE.exists() else None
    issue=not (LIVE/"fullchain.pem").exists()
    if issue:
        require(not prior and shutil.which("certbot") and not os.path.lexists(LIVE),"Check existing TLS files and Certbot")
        email=input("Private Certbot contact email: ").strip()
        require("@" in email and input("Type AGREE to accept the Let's Encrypt subscriber agreement: ")=="AGREE","ACME cancelled")
        require(not WEB.is_symlink(),"Unexpected ACME webroot")
        WEB.mkdir(exist_ok=True)
        WEB.chmod(0o755)
    try:
        if issue:
            activate(render(ipv6,False),ipv6)
            run("certbot","certonly","--non-interactive","--webroot","-w",WEB,"--cert-name",HOST,"-d",HOST,"--agree-tos","--email",email,"--deploy-hook","nginx -t && systemctl reload nginx")
        activate(render(ipv6,True),ipv6)
        for retry in range(6):
            time.sleep(1)
            try:
                probe(True)
                break
            except (RuntimeError,sp.CalledProcessError):
                if retry==5: raise
    except BaseException:
        print("Restoring prior staging nginx configuration.")
        atomic(prior)
        run("nginx","-t")
        run("systemctl","reload","nginx")
        raise
    print("Local HTTPS checks passed. Verify externally at https://"+HOST+"/")

if __name__=="__main__":
    try: main()
    except (OSError,RuntimeError,sp.CalledProcessError,EOFError) as err: sys.exit(str(err))
