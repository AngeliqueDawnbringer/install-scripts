"""Update the existing staging website only. Run as root with python3 -I."""
import fcntl, json, os, statistics, subprocess as sp, sys, tempfile, time
from pathlib import Path

HOST = "new.dawnbringer.net"
REPO = "AngeliqueDawnbringer/dawnbringer.net"
REV = "6b8fa21cb71f98a606312b999f009c03274e2fbc"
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
    elif (data["headline"], data["accent"]) == ("Seamless,", "simplified IT."):
        data.update(headline="Digital trust.", accent="Practical security.")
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
    require(bool(cid) and read("docker","port",cid,"8080/tcp")=="127.0.0.1:18081","Check staging port")
    image=read("docker","inspect","-f","{{.Image}}",cid)
    tag=read("docker","inspect","-f","{{.Config.Image}}",cid)
    require(tag in ("dawn-web-website","dawn-web-website:latest"),"Check staging image")
    stamp=str(time.time_ns())
    backup=STATE/("before-site-"+stamp+".dump")
    with backup.open("xb") as f:
        sp.run(["bash",SRC/"stack/web.sh","backup"],stdout=f,check=True)
    with backup.open("rb") as f:
        sp.run(dc+["exec","-T","db-web","pg_restore","-l"],stdin=f,stdout=sp.DEVNULL,check=True)
    print("Staging database backup",backup,flush=True)
    # Recheck the same deployment in place.
    marker = BASE/"website-revision"
    if marker.is_file() and marker.read_text().strip() == REV:
        check()
        run("python3","-I",SRC/"stack/import_published.py")
        check()
        marker.write_text(REV+"\n")
        print("Staging content checked without restarting containers.")
        return
    timings("Before")
    run("docker","tag",image,"dawn-web-website:before-"+stamp)
    run(*dc,"build","website")
    with (SRC/"stack/feed.sql").open("rb") as sql:
        sp.run(dc+["exec","-T","db-web","psql","-X","-v","ON_ERROR_STOP=1",
                   "-U","postgres","-d","dawnbringer_web"],stdin=sql,check=True)
    run("python3","-I",SRC/"stack/import_published.py")
    profile()
    start=dc+["up","-d","--no-deps","--no-build","--force-recreate","website"]
    try:
        run(*start)
        check()
    except BaseException:
        print("Reverting website image. Published content remains in PostgreSQL.",file=sys.stderr)
        run("docker","tag",image,tag)
        run(*start)
        raise
    (BASE/"website-revision").write_text(REV+"\n")
    timings("After")
    print("Website checks passed. Open https://"+HOST+"/")

if __name__=="__main__":
    main()
