"""Update the existing staging website only. Run as root with python3 -I."""
import fcntl, json, os, statistics, subprocess as sp, sys, tempfile, time
from pathlib import Path

HOST = "new.dawnbringer.net"
REPO = "AngeliqueDawnbringer/dawnbringer.net"
REV = "fd453edee6ad92dc6bfdaf00a56f3894842a5a5b"
BASE = Path("/opt/dawn-web")
STATE = Path("/var/lib/dawn-web")
SRC = BASE / REV
KEY = BASE / "deploy"

def require(ok, message):
    if not ok:
        raise RuntimeError(message)

def run(*cmd, capture=False, **kw):
    return sp.run(cmd, check=True, text=True, stdout=sp.PIPE if capture else None, **kw).stdout

def read(*cmd):
    return run(*cmd, capture=True).strip()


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

def profile():
    web = ["bash", SRC/"stack/web.sh"]
    record = json.loads(read(*web, "get", "settings"))
    data = record["data"]
    default = json.loads((SRC/"stack/settings.json").read_text())["data"]
    starter = dict(default, email=data["email"], background="")
    expanded = dict(starter,
        bio="I’m Angelique Dawnbringer. I started tinkering with computers at five. More than 30 years in IT later, I still want to know what happens when something breaks.",
        work="As a CISO, security consultant and ethical hacker, I work with the people who design systems and the teams who keep them running. We trace where information goes, decide who needs access and test how to recover when a control fails.",
        blog_intro="Browse my field notes and tutorials on security, infrastructure, AI and data protection."
    )
    if data == starter:
        data = expanded
    else:
        print("Keeping existing profile and headline.")
        return
    run(*web, "put", "settings", input=json.dumps({"expected":record["version"],"data":data}),capture=True)

def timings(stage):
    for path in ("/", "/blog/", "/assets/dm-400.woff"):
        samples=[]
        for _ in range(3):
            r=sp.run(["curl","-qfsS","--noproxy","*","--max-time","5","-o","/dev/null",
                      "-w","%{time_starttransfer}","http://127.0.0.1:18081"+path],
                     text=True, capture_output=True)
            if r.returncode: break
            samples.append(float(r.stdout)*1000)
        if samples:
            print(f"{stage} local first byte {path} {statistics.median(samples):.1f} ms",flush=True)

def check():
    for path, marker in [("/", "DNS record inspector"), ("/about/", "Why I write"),
                         ("/experience/", "Networks and infrastructure"), ("/tools/", "Worker status"),
                         ("/tools/services/", "Fictional owner map"), ("/blog/", "Article archive"),
                         ("/sitemap.xml", "/experience/")]:
        result = read("curl","-qfsS","--retry","5","--retry-connrefused","--max-time","15",
                      "--noproxy","*", "http://127.0.0.1:18081"+path)
        require(marker in result, "Unexpected response at "+path)
    print("Sitemap article count:", result.count("/blog/")-1)

    for path in ("/", "/api/articles/latest"):
        args=["curl","-qfsS","--noproxy","*","--max-time","15","http://127.0.0.1:18081"+path]
        body=read(*args)
        if path!="/":
            require(0<len(json.loads(body)["items"][0]["cards"])<=5,"Unexpected feed")
        headers=read(*args,"-D","-","-o","/dev/null")
        require("x-dawn-cache: hit" in headers.lower(),"Cache check failed for "+path)
        print("Cache HIT", path)

def main():
    require(os.geteuid()==0,"Run as root")
    os.umask(0o077)
    os.environ.clear()
    os.environ.update(PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",HOME="/root",LANG="C.UTF-8",WEB_STATE=str(STATE),WEB_PORT="18081",WEB_ORIGIN="https://"+HOST,COMPOSE_PROJECT_NAME="dawn-web",GIT_TERMINAL_PROMPT="0")
    lock=open("/run/dawn-new.lock","w")
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    require(not BASE.is_symlink() and (BASE/".managed").is_file() and (BASE/"ready").is_file()
            and KEY.is_file() and (STATE/".initialized").is_file(),"Existing managed staging install required")
    checkout()
    dc=["docker","compose","--env-file","/dev/null","-f",SRC/"stack/compose.yaml"]
    cid=read(*dc,"ps","-q","website")
    cached=read(*dc,"ps","-q","cache")
    require(bool(cid) and read("docker","port",cached or cid,"8080/tcp")=="127.0.0.1:18081","Check staging port")
    previous=Path(read("docker","inspect","-f",'{{index .Config.Labels "com.docker.compose.project.config_files"}}',cid))
    require(previous.name=="compose.yaml" and previous.parent.name=="stack" and previous.parents[2]==BASE and
            previous.is_file() and previous.resolve()==previous,"Check running staging release")
    old=dc[:-1]+[previous]
    stamp=str(time.time_ns())
    backup=STATE/("before-site-"+stamp+".dump")
    with backup.open("xb") as f:
        sp.run(["bash",SRC/"stack/web.sh","backup"],stdout=f,check=True)
    with backup.open("rb") as f:
        sp.run(dc+["exec","-T","db-web","pg_restore","-l"],stdin=f,stdout=sp.DEVNULL,check=True)
    print("Staging database backup",backup,flush=True)
    marker = BASE/"website-revision"
    if cached and marker.is_file() and marker.read_text().strip()==REV:
        run("python3","-I",SRC/"stack/import_published.py")
        check()
        timings("Current")
        return
    timings("Before")
    tags={}
    for service in ("website","publisher"):
        container=read(*dc,"ps","-q",service)
        image=read("docker","inspect","-f","{{.Image}}",container)
        tag=read("docker","inspect","-f","{{.Config.Image}}",container)
        require(tag in ("dawn-web-"+service,"dawn-web-"+service+":latest"),"Check staging image")
        run("docker","tag",image,"dawn-web-"+service+":before-"+stamp)
        tags[tag]=image
    run(*dc,"pull","cache")
    run(*dc,"build","--pull","website","publisher")
    with (SRC/"stack/feed.sql").open("rb") as sql:
        sp.run(dc+["exec","-T","db-web","psql","-X","-v","ON_ERROR_STOP=1",
                   "-U","postgres","-d","dawnbringer_web"],stdin=sql,check=True)
    run("python3","-I",SRC/"stack/import_published.py")
    profile()
    start=["up","-d","--no-deps","--no-build","--force-recreate"]
    try:
        # Release the old loopback binding before publishing it on nginx.
        run(*dc,*start,"website","publisher")
        run(*dc,"exec","-T","publisher","php","-r",
            'exit(file_put_contents("/var/lib/dawn-cache/version",bin2hex(random_bytes(16)),LOCK_EX)===32?0:1);')
        run(*dc,*start,"cache")
        check()
    except BaseException:
        print("Restoring prior staging containers. Published content remains in PostgreSQL.",file=sys.stderr)
        sp.run(dc+["rm","-s","-f","cache"])
        for tag,image in tags.items():
            run("docker","tag",image,tag)
        run(*old,*start,"website","publisher")
        if cached:
            run(*old,*start,"cache")
        raise
    marker.write_text(REV+"\n")
    timings("After")
    print("Website checks passed. Open https://"+HOST+"/")

AUTO=BASE/"staging-updater.py"
UNIT=Path("/etc/systemd/system/dawn-staging")
CHANNEL="refs/heads/staging"

def install_timer():
    import shutil
    main()  # bootstrap the pinned cache and verify the existing installation
    tmp=BASE/".staging-updater.new"
    shutil.copyfile(Path(__file__),tmp)
    tmp.chmod(0o700)
    tmp.replace(AUTO)
    UNIT.with_suffix(".service").write_text("""[Unit]
Description=Apply promoted Dawn website changes on staging
After=docker.service network-online.target
Requires=docker.service
[Service]
Type=oneshot
UMask=0077
ExecStart=/usr/bin/python3 -I /opt/dawn-web/staging-updater.py --poll
TimeoutStartSec=20min
""")
    UNIT.with_suffix(".timer").write_text("""[Unit]
Description=Check Dawn staging releases every two minutes
[Timer]
OnBootSec=90s
OnUnitInactiveSec=2min
AccuracySec=5s
[Install]
WantedBy=timers.target
""")
    run("systemctl","daemon-reload")
    run("systemctl","enable","--now","dawn-staging.timer")
    run("systemctl","start","--no-block","dawn-staging.service")
    print("Staging automatic updates enabled.")

def allowed(paths):
    return all(name.startswith(("views/","app/","public/","tests/","docs/")) or name=="README.md"
               for name in paths.split(chr(0)) if name)

def poll():
    require(os.geteuid()==0,"Run as root")
    os.umask(0o077)
    os.environ.clear()
    os.environ.update(PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",HOME="/root",
        LANG="C.UTF-8",WEB_STATE=str(STATE),WEB_PORT="18081",WEB_ORIGIN="https://"+HOST,
        COMPOSE_PROJECT_NAME="dawn-web",GIT_TERMINAL_PROMPT="0")
    with open("/run/dawn-new.lock","w") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        deploy_promoted()

def deploy_promoted():
    require(KEY.is_file() and (BASE/".managed").is_file() and (BASE/"ready").is_file()
            and (BASE/"website-revision").read_text().strip()==REV and SRC.is_dir(),"Verify staging baseline")
    checkout()
    git=["git","-C",SRC]
    remote="git@github.com:"+REPO+".git"
    run(*git,"fetch","--quiet","--no-tags","--no-recurse-submodules",remote,"+"+CHANNEL+":refs/dawn/staging")
    target=read(*git,"rev-parse","refs/dawn/staging^{commit}")
    active=BASE/"staging-active"
    failed=BASE/"staging-failed"
    prior=active.read_text().strip() if active.exists() else REV
    if target==prior:
        print("Already running",target)
        return
    require(not failed.exists() or failed.read_text().strip()!=target,"Release held after failure")
    run(*git,"merge-base","--is-ancestor",prior,target)
    require(allowed(run(*git,"diff","--no-renames","--name-only","-z",REV,target,capture=True)),
            "Infrastructure or database changes require a manual upgrade")
    dc=["docker","compose","--env-file","/dev/null","-f",SRC/"stack/compose.yaml"]
    cid=read(*dc,"ps","-q","website")
    cache=read(*dc,"ps","-q","cache")
    require(cid and cache and read("docker","port",cache,"8080/tcp")=="127.0.0.1:18081","Check staging port")
    tag=read("docker","inspect","-f","{{.Config.Image}}",cid)
    require(tag in ("dawn-web-website","dawn-web-website:latest"),"Unexpected image")
    old=read("docker","inspect","-f","{{.Image}}",cid)
    candidate="dawn-web-website:candidate"
    print("Building staging website",target,flush=True)
    with tempfile.TemporaryDirectory(dir=BASE) as tmp:
        run(*git,"archive","--format=tar","--output="+tmp+"/build.tar",target,
            "app","views","public","stack/Dockerfile","stack/Dockerfile.dockerignore","stack/publisher","stack/http.conf")
        with open(tmp+"/build.tar","rb") as context:
            sp.run(["docker","build","--target","website","-f","stack/Dockerfile","-t",candidate,"-"],
                   stdin=context,check=True)
    run("docker","tag",old,"dawn-web-website:previous")
    def activate(image):
        run("docker","tag",image,tag)
        run(*dc,"up","-d","--no-build","--no-deps","--force-recreate","website")
        run(*dc,"exec","-T","publisher","php","-r",
            'exit(file_put_contents("/var/lib/dawn-cache/version",bin2hex(random_bytes(16)),LOCK_EX)===32?0:1);')
        check()
    try:
        activate(candidate)
        tmpfile=BASE/".staging-next"
        tmpfile.write_text(target+"\n")
        tmpfile.replace(active)
    except BaseException:
        print("Restoring prior website",prior,flush=True)
        failed.write_text(target+"\n")
        activate(old)
        raise
    failed.unlink(missing_ok=True)
    print("Staging checks passed",target)

if __name__=="__main__":
    if sys.argv[1:]==["--install-auto"]: install_timer()
    elif sys.argv[1:]==["--poll"]: poll()
    elif len(sys.argv)==1: main()
    else: raise SystemExit("Use --install-auto or --poll")
