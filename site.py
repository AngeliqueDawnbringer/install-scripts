"""Update the existing staging website only. Run as root with python3 -I."""
import gzip, hashlib, re, fcntl, io, json, os, shutil, statistics, subprocess as sp, sys, tarfile, tempfile, time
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

CHANNEL="refs/heads/staging"

def allowed(paths):
    # This reviewed CI metadata never enters the explicit website build archive.
    # Do not accept arbitrary workflows or host/infrastructure files.
    return all(name.startswith(("views/","app/","public/","tests/","docs/")) or name in ("README.md",".github/workflows/supply.yml")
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

def website_preflight(previous,candidate):
    """Probe immutable local images before touching the running tag or cache."""
    def probe(image,script):
        require(re.fullmatch(r'sha256:[a-f0-9]{64}',image),'Unexpected website image ID')
        return read('docker','run','--rm','--pull','never','--network','none','--read-only',
                    '--cap-drop','ALL','--security-opt','no-new-privileges','--pids-limit','96',
                    '--memory','256m','--tmpfs','/tmp:rw,noexec,nosuid,size=32m',
                    '--entrypoint','/bin/sh',image,'-ec',script)
    versions=[]
    for image in (previous,candidate):
        version=probe(image,"php -r 'echo PHP_VERSION;'")
        require(re.fullmatch(r'8[.]4[.][0-9]+',version),'Website requires the approved PHP 8.4 series')
        versions.append(version)
    require(int(versions[1].split('.')[-1])>=int(versions[0].split('.')[-1]),'Website PHP downgrade')
    server_check=('php-fpm -t -y /usr/local/etc/dawn-fpm.conf && command -v cgi-fcgi && ! command -v apache2'
                  if (SRC/'stack/fpm.conf').is_file() else 'apache2 -f /etc/dawn.conf -t')
    probe(candidate,server_check+" || exit 1"+"""
php -r 'exit(extension_loaded("pdo_pgsql") ? 0 : 1);'
test -f /srv/web/public/index.php
test -d /srv/web/views
test -d /srv/web/app
find /srv/web -type f -name '*.php' -print0 | xargs -0 -r -n1 php -l >/dev/null""")
    print('Website candidate passed',candidate,'PHP',versions[0],'->',versions[1],flush=True)

def source_dockerfile(kind,base):
    """Keep the tested runtime, including previously applied security fixes.

    A build can replace only the same application paths as the pinned original
    Dockerfile. The bind mount is the disposable build context, not a host mount.
    No package manager, external build dependency or new runtime configuration.
    """
    if kind=='website':
        require(base in ('dawn-web-website','dawn-web-website:latest'),'Unexpected source base')
        return f"""FROM {base}
USER root
RUN --mount=type=bind,target=/source,readonly set -eu; \\
    rm -rf /srv/web/app /srv/web/views /srv/web/public; \\
    install -d /srv/web/app /srv/web/views /srv/web/public/assets; \\
    install -m 0644 /source/app/content.php /source/app/article.php /source/app/media.php /source/app/network.php /source/app/BetaGate.php /srv/web/app/; \\
    cp -R /source/views/. /srv/web/views/; \\
    install -m 0644 /source/public/assets/*.woff /source/public/assets/mark.svg /srv/web/public/assets/; \\
    install -m 0644 /source/public/index.php /srv/web/public/
USER www-data
"""
    require(kind=='api' and re.fullmatch(r'dawn-api-local:(?:[0-9a-f]{40}|[0-9a-f]{64}|patch-current|dev-blue|dev-green)',base),
            'Unexpected source base')
    return f"""FROM {base}
USER root
RUN --mount=type=bind,target=/source,readonly set -eu; \\
    install -m 0644 /source/basic.py /source/broker.py /source/observe.py /source/pgstore.py /app/
USER 32001:32001
"""

def source_archive(path,base):
    data=source_dockerfile('website',base).encode()
    with tarfile.open(path,'a') as archive:
        # A Git archive must not supply our generated build instructions.
        require('Dockerfile' not in archive.getnames(),'Unexpected build instructions')
        member=tarfile.TarInfo('Dockerfile')
        member.size=len(data)
        member.mode=0o644
        archive.addfile(member,io.BytesIO(data))
    # Docker's stdin mode must unambiguously identify a context archive.
    # Use gzip magic and a default root Dockerfile instead of -f plus stdin.
    packed=str(path)+'.gz'
    with open(path,'rb') as raw, gzip.open(packed,'wb',compresslevel=1) as output:
        shutil.copyfileobj(raw,output)
    return packed

def source_image(image):
    require(re.fullmatch(r'sha256:[a-f0-9]{64}',image),'Unexpected source image ID')
    info=json.loads(read('docker','image','inspect',image))
    require(len(info)==1 and info[0]['Id']==image,'Image changed')
    layers=info[0]['RootFS']['Layers']
    require(isinstance(layers,list) and layers and all(re.fullmatch(r'sha256:[a-f0-9]{64}',x) for x in layers),
            'Unexpected image layer inventory')
    config=info[0]['Config']
    return layers,{k:config.get(k) for k in ('User','Env','Entrypoint','Cmd','WorkingDir','Healthcheck','ExposedPorts','Volumes','StopSignal')}

def source_capacity(image):
    layers,_=source_image(image)
    # One filesystem layer per source release. Leave headroom for the storage
    # driver's limits; never prune images belonging to this or another project.
    require(len(layers)<90,'Source layer budget reached; reviewed runtime refresh required')

def source_verify(previous,candidate):
    old,oldconfig=source_image(previous)
    new,newconfig=source_image(candidate)
    require(new[:len(old)]==old and len(new) in (len(old),len(old)+1),'Source candidate replaced runtime layers')
    require(oldconfig==newconfig,'Source candidate changed runtime configuration')

# Single reviewed staging baseline. Never execute infrastructure from a moving ref.
CACHE_REV='e2f1b9ff49aa68e35e02166d7b13ba772eee4f4b'
CACHE_HASH='5c602477087d7cd3b9c2edc8872f58a0b0b0d6a3b2b59a73d5cc6857f540f7b6'

def cache_switch(candidate,previous):
    marker=BASE/'website-revision'
    hold=BASE/'cache-v1.attempt'
    def compose(root):
        return ['docker','compose','--env-file','/dev/null','-f',root/'stack/compose.yaml']
    def image(root):
        cid=read(*compose(root),'ps','-q','cache')
        require(cid and read('docker','port',cid,'8080/tcp')=='127.0.0.1:18081','Check cache port')
        return read('docker','inspect','-f','{{.Image}}',cid)
    def replace(root):
        extra=[]
        if tag=='dawn-patch-cache:active':
            override=BASE/'cache-v1-image.json'
            write(override,json.dumps({'services':{'cache':{'image':tag}}}))
            extra=['-f',override]
        run(*compose(root),*extra,'up','-d','--no-build','--pull','never','--no-deps','--force-recreate',
            '--wait','--wait-timeout','90','cache')
        require(image(root)==current,'Unexpected cache image')
    conf=candidate/'stack/cache.conf'
    require(hashlib.sha256(conf.read_bytes()).hexdigest()==CACHE_HASH and not conf.is_symlink(),
            'Unexpected cache config')
    current=image(previous)
    tag=read('docker','inspect','-f','{{.Config.Image}}',read(*compose(previous),'ps','-q','cache'))
    require(tag in ('nginx:1.28-alpine','dawn-patch-cache:active'),'Unknown cache tag')
    require(re.fullmatch('sha256:[0-9a-f]{64}',current) and
        read('docker','image','inspect','-f','{{.Id}}',tag)==current,
        'Cache tag drift. Keep the existing image.')
    run('docker','run','--rm','--pull','never','--user','101:101','--read-only','--network','none',
        '--cap-drop','ALL','--security-opt','no-new-privileges','--tmpfs','/tmp:rw,noexec,nosuid,size=80m',
        '-v',str(conf)+':/etc/nginx/nginx.conf:ro','--entrypoint','nginx',current,'-t')
    check()
    require(window_deadline()==(DEV/'release-window').read_text() and marker.read_text().strip()==FPM_REV
            and not hold.exists(),'Cache change not authorised')
    write(hold,CACHE_REV)
    try:
        replace(candidate)
        check()
        for path in ('/','/blog/','/api/articles/latest'):
            hdr=read('curl','-qfsS','--noproxy','*','--max-time','10','-D','-','-o','/dev/null',
                'http://127.0.0.1:18081'+path)
            require('x-dawn-cache-policy: get-only-v1' in hdr.lower().splitlines(),'Cache policy missing')
        write(marker,CACHE_REV+'\n')
    except BaseException:
        replace(previous)
        check()
        raise
    hold.rename(BASE/'cache-v1.done')

def cache_upgrade(git,remote):
    if REV!=FPM_REV or not (DEV/'release-window').is_file() or (DEV/'worker').exists():return
    if (BASE/'cache-v1.attempt').exists() or (BASE/'cache-v1.done').exists():return
    if (DEV/'release-window').read_text()!=window_deadline():return
    if not (BASE/'staging-active').is_file():return
    candidate=BASE/CACHE_REV
    if not candidate.exists():
        run(*git,'fetch','--quiet','--no-tags','--no-recurse-submodules',remote,'refs/pull/47/head')
        require(read(*git,'rev-parse','FETCH_HEAD')==CACHE_REV,'Reviewed cache revision changed')
        run(*git,'worktree','add','--detach',candidate,CACHE_REV,umask=0o022)
    require(not candidate.is_symlink() and read('git','-C',candidate,'rev-parse','HEAD')==CACHE_REV
        and not read('git','-C',candidate,'status','--porcelain'),'Check pinned cache worktree')
    run(*git,'diff','--exit-code',FPM_REV,CACHE_REV,'--','stack',':(exclude)stack/cache.conf',':(exclude)stack/README.md')
    cache_switch(candidate,SRC)

def source_allowed(git,target):
    # During rollout staging may still be on the previous reviewed stack.
    for baseline in ((CACHE_REV,FPM_REV) if REV==CACHE_REV else (REV,)):
        if allowed(run(*git,'diff','--no-renames','--name-only','-z',baseline,target,capture=True)):
            return True
    return False


# One exact owner-approved source release; no general protected authority.
# Current runtime identity is not assumed: independently capture and bind the
# original receiver's current actual website state before and after the build.
SOURCE_REVIEW_AUTHORIZED=True
SOURCE_REVIEW_REF='refs/heads/review/backlog-bridge-link-dec24'
SOURCE_REVIEW_TARGET='286771eabd4a5451710e77bce2ed0d33c1c35e15'
SOURCE_REVIEW_TREE='206ed65039d475ab786dcc567c5c039d613f2953'
SOURCE_REVIEW_PROTECTED={
    '.github/workflows/runner-acceptance.yml':'cdeaee97b734f9dcc937e6e065f6bdf9584c6c2b',
    '.github/workflows/status-export.yml':'4df2f5ecd60b8f1ebf889c4370c12384571b9a46',
    'ops/status-export.php':'88b6267fd8cda74268bc229f931a001b56b087ac',
    'ops/status.compose.yaml':'9bcd5ca7cdfd7a7dd391fcbdf10dedbdb6e6b45a',
}
def source_review_inventory(git,target):
    # Exact target/tree and independently verified blocked additions only.
    # Every other changed path must pass the unmodified general allowlist.
    require(REV==CACHE_REV and target==SOURCE_REVIEW_TARGET
        and read(*git,'rev-parse',target+'^{tree}')==SOURCE_REVIEW_TREE,'Wrong protected source target/tree')
    rows=run(*git,'diff','--no-renames','--name-status','-z',CACHE_REV,target,capture=True).split(chr(0))
    require(rows[-1]=='' and len(rows)%2==1,'Invalid protected source diff')
    seen=set();blocked=set()
    for status,path in zip(rows[0:-1:2],rows[1:-1:2]):
        require(path not in seen and path and '\n' not in path,'Invalid duplicate source diff');seen.add(path)
        if allowed(path+chr(0)):continue
        require(status=='A' and path in SOURCE_REVIEW_PROTECTED and not path.startswith(('app/','views/','public/')),
                'Unreviewed protected source addition')
        expected='100644 blob '+SOURCE_REVIEW_PROTECTED[path]+'\t'+path
        require(read(*git,'ls-tree',target,'--',path)==expected and read(*git,'ls-tree',CACHE_REV,'--',path)=='',
                'Protected source addition differs')
        blocked.add(path)
    require(blocked==set(SOURCE_REVIEW_PROTECTED),'Protected source set differs')
    # No symlink, gitlink or special-mode archive entry. The existing fixed
    # archive and source_dockerfile are unchanged and cannot include these ops.
    raw=run(*git,'ls-tree','-r','-z',target,'--','app','views','public',capture=True).split(chr(0))
    require(raw[-1]=='' and len(raw)==195,'Unexpected protected runtime archive inventory')
    paths=set()
    for row in raw[:-1]:
        meta,path=row.split('\t',1)
        require(re.fullmatch(r'100(?:644|755) blob [a-f0-9]{40}',meta) and path.startswith(('app/','views/','public/'))
                and path not in paths and all(x not in ('','.','..') for x in path.split('/')) and '\\' not in path,'Unsafe exact runtime archive entry')
        paths.add(path)
    return True

def source_review_precondition(prior,expected=None):
    # This gate must run under both website and patch locks before fetching the
    # fixed review ref, and again immediately before activation of a candidate.
    require(SOURCE_REVIEW_AUTHORIZED is True and bool(re.fullmatch(r'[a-f0-9]{40}',prior))
        and REV==CACHE_REV and 'website' in core_local_roles(),'Exact website source authorization absent')
    root=core_root();core_sixth_receipt(root,core_fixed(DEV/'dev.py',262144,0o700),core_deadline())
    require(core_fixed(DEV/'release-window',32,0o600).decode().strip()==str(core_deadline()),'Website source window changed')
    require(not any(os.path.lexists(PATCH_PATH.parent/(r+'.pending')) for r in ('web','api')),'Pending runtime recovery')
    require(core_fixed(BASE/'staging-active',128).decode().strip()==prior,'Website source predecessor changed')
    raw=core_fixed(root/'website.baseline.json',65536,0o600);stored=core_json(raw);actual=core_observe('website');again=core_observe('website')
    digest=core_hash(core_encode(actual));binding=(prior,digest,core_hash(raw))
    require(core_exact(stored,('schema','role','node_sha256','checked','state','state_sha256','deployment'))
            and stored['schema']=='dawn-core-baseline-v1' and stored['role']=='website' and stored['deployment'] is False
            and stored['node_sha256']==core_node() and stored['state_sha256']==digest
            and stored['state']==actual==again
            and actual['reviewed_stack']==CACHE_REV and actual['source_revision']==prior
            and core_num(stored['checked']) and 0<=int(time.time())-stored['checked']
            and ((expected is None and int(time.time())-stored['checked']<=180) or expected==binding),
            'Exact current website baseline not verified')
    return root,binding

def source_review_postflight(root,binding,candidate_id):
    # The source marker has just been atomically switched after both local
    # health checks. Independently confirm actual website image and every
    # other role member unchanged; retain pre-state separately and never turn
    # a postflight proof into independent release consent.
    require(root==core_root(),'Exact fifth website receiver changed')
    core_sixth_receipt(root,core_fixed(DEV/'dev.py',262144,0o700),core_deadline())
    raw=core_fixed(root/'website.baseline.json',65536,0o600);before=core_json(raw)['state']
    require(core_hash(raw)==binding[2] and core_hash(core_encode(before))==binding[1],'Original website baseline changed')
    a=core_observe('website');b=core_observe('website')
    require(a==b and a['source_revision']==SOURCE_REVIEW_TARGET and a['reviewed_stack']==CACHE_REV
        and a['role']==before['role']=='website' and a['repository']==before['repository']
        and set(a['services'])==set(before['services']),'Website postflight role drift')
    for service in before['services']:
        previous=before['services'][service];current=a['services'][service]
        if service=='website':
            require(current['image']==candidate_id and {k:v for k,v in current.items() if k not in ('container_sha256','image','started')}==
                    {k:v for k,v in previous.items() if k not in ('container_sha256','image','started')},'Website postflight runtime changed')
        else:require(previous==current,'Website source changed another service')
    require(core_deadline()>int(time.time()),'Original website window closed')
    path=root/'website-source-review.post.json'
    require(not os.path.lexists(path),'Existing exact website postflight receipt')
    result=dict(target=SOURCE_REVIEW_TARGET,role='website',prior_binding_sha256=binding[1],state_sha256=core_hash(core_encode(a)),
        checked=int(time.time()),state=a,source_deployed=True,release_authority=False)
    core_write(path,core_encode(result)+b'\n')
    return result

def source_review_bridge_check():
    # Postflight only on the fixed local GET-only staging loopback; never follow
    # the external bridge or test a third party. Require both exact links.
    base='http://127.0.0.1:18081';args=('curl','-qfsS','--noproxy','*','--max-time','15','-H','Host: '+HOST)
    for path in ('/backlog','/status/backlog'):
        body=read(*args,base+path)
        require(body.count('href="/status/bridge">Angel Observatory')==1,'Website bridge link missing')
    headers=read(*args,'-D','-','-o','/dev/null',base+'/status/bridge')
    require(bool(re.search(r'^HTTP/\S+ 302(?: |$)',headers,re.M)) and
        re.findall(r'^Location: ([^\r\n]+)',headers,re.M|re.I)==['https://angel-observatory.dawnbringer.chatgpt.site/'],
        'Website bridge redirect mismatch')

def deploy_promoted():
    require(not (PATCH_PATH.parent/'web.pending').exists(),'Pending website patch recovery')
    if SOURCE_REVIEW_AUTHORIZED is True:
        require('website' in core_local_roles(),'Website source review requires the existing website role')
        # No fall-through to a different source ref when this exact path holds.
        with core_lock(Path('/run/dawn-patch.lock')):
            return deploy_source_target(exact=True)
    return deploy_source_target(exact=False)

def deploy_source_target(exact=False):
    if exact:require('website' in core_local_roles(),'Website source review requires the existing website role')
    require(not (PATCH_PATH.parent/'web.pending').exists(),'Pending website patch recovery')
    require(KEY.is_file() and (BASE/".managed").is_file() and (BASE/"ready").is_file()
            and (BASE/"website-revision").read_text().strip()==REV and SRC.is_dir(),"Verify staging baseline")
    checkout()
    git=["git","-C",SRC]
    remote="git@github.com:"+REPO+".git"
    marker=BASE/'staging-active';failed=BASE/'staging-failed'
    prior=marker.read_text().strip() if marker.exists() else REV
    approved_root=None;attempt=None;done=None;binding=None
    if exact:
        approved_root=core_root();attempt=approved_root/'website-source-review.attempt';done=approved_root/'website-source-review.done'
        require(not os.path.lexists(attempt),'Interrupted exact website source activation held')
        if os.path.lexists(done):
            previous=core_json(core_fixed(done,4096,0o600))
            require(previous['target']==SOURCE_REVIEW_TARGET and core_hex(previous['baseline_sha256'])
                    and prior==SOURCE_REVIEW_TARGET,'Exact source completion drift')
            return
        approved_root,binding=source_review_precondition(prior)
        require(source_allowed(git,prior),'Existing website source predecessor was not approved')
        run(*git,'fetch','--quiet','--no-tags','--no-recurse-submodules',remote,'+'+SOURCE_REVIEW_REF+':refs/dawn/website-source-review')
        target=read(*git,'rev-parse','refs/dawn/website-source-review^{commit}')
        require(target==SOURCE_REVIEW_TARGET,'Exact website review ref changed')
    else:
        run(*git,"fetch","--quiet","--no-tags","--no-recurse-submodules",remote,"+"+CHANNEL+":refs/dawn/staging")
        target=read(*git,"rev-parse","refs/dawn/staging^{commit}")
    if not exact and REV==FPM_REV and (DEV/'release-window').is_file():
        try:
            cache_upgrade(git,remote)
        except Exception as error:
            print("Cache upgrade held:",type(error).__name__,file=sys.stderr,flush=True)
            if (BASE/'cache-v1.attempt').exists():raise
        if (BASE/'website-revision').read_text().strip()==CACHE_REV:return
    marker=BASE/"staging-active"
    failed=BASE/"staging-failed"
    prior=marker.read_text().strip() if marker.exists() else REV
    if target==prior:
        print("Already running",target)
        return
    require(not failed.exists() or failed.read_text().strip()!=target,"Release held after failure")
    run(*git,"merge-base","--is-ancestor",prior,target)
    require(source_review_inventory(git,target) if exact else source_allowed(git,target),
            "Infrastructure or database changes require a manual upgrade")
    if not run(*git,"diff","--name-only","-z",prior,target,"--","app","views","public",capture=True):
        print("No website runtime changes. Keeping",prior,"for",target)
        return
    dc=["docker","compose","--env-file","/dev/null","-f",SRC/"stack/compose.yaml"]
    cid=read(*dc,"ps","-q","website")
    cache=read(*dc,"ps","-q","cache")
    require(cid and cache and read("docker","port",cache,"8080/tcp")=="127.0.0.1:18081","Check staging port")
    tag=read("docker","inspect","-f","{{.Config.Image}}",cid)
    require(tag in ("dawn-web-website","dawn-web-website:latest"),"Unexpected image")
    old=read("docker","inspect","-f","{{.Image}}",cid)
    require(read('docker','image','inspect','-f','{{.Id}}',tag)==old,'Website rollback tag does not match the running container')
    source_capacity(old)
    candidate="dawn-web-website:candidate"
    development_space()
    print("Building staging website",target,flush=True)
    with tempfile.TemporaryDirectory(dir=BASE) as tmp:
        run(*git,"archive","--format=tar","--output="+tmp+"/build.tar",target,"app","views","public")
        packed=source_archive(tmp+"/build.tar",tag)
        with open(packed,"rb") as context:
            sp.run(["docker","build","--builder","default","--pull=false","--network=none","-t",candidate,"-"],
                   stdin=context,check=True)
    development_space()
    candidate_id=read("docker","image","inspect","-f","{{.Id}}",candidate)
    try:
        source_verify(old,candidate_id)
        website_preflight(old,candidate_id)
    except Exception:
        failed.write_text(target+"\n")
        raise
    require(active(),"Development window closed during website build")
    require(read(*dc,"ps","-q","website")==cid and
            read("docker","inspect","-f","{{.Image}}",cid)==old and
            read('docker','image','inspect','-f','{{.Id}}',tag)==old,"Website changed during build")
    if exact:
        require(source_review_precondition(prior,expected=binding)==(approved_root,binding),'Exact website baseline drift during build')
        require(source_review_inventory(git,target),'Exact source inventory changed before switch')
        core_write(attempt,core_encode(dict(target=target,prior=prior,baseline_sha256=binding[1],baseline_receipt_sha256=binding[2],
             old_image=old,candidate_image=candidate_id,deadline=core_deadline()))+b'\n')
    run("docker","tag",old,"dawn-web-website:previous")
    def activate(image):
        run("docker","tag",image,tag)
        run(*dc,"up","-d","--no-build","--pull","never","--no-deps","--force-recreate","--wait","--wait-timeout","90","website")
        running=read(*dc,"ps","-q","website")
        require(running and read("docker","inspect","-f","{{.Image}}",running)==image,
                "Unexpected website image after switch")
        run(*dc,"exec","-T","publisher","php","-r",
            'exit(file_put_contents("/var/lib/dawn-cache/version",bin2hex(random_bytes(16)),LOCK_EX)===32?0:1);')
        check()
    try:
        activate(candidate_id)
        if exact:source_review_bridge_check()
        tmpfile=BASE/".staging-next"
        tmpfile.write_text(target+"\n")
        tmpfile.replace(marker)
        if exact:
            source_review_postflight(approved_root,binding,candidate_id)
            attempt.rename(done)
    except BaseException:
        print("Restoring prior website",prior,flush=True)
        failed.write_text(target+"\n")
        activate(old)
        if exact:core_write(marker,(prior+"\n").encode())
        raise
    failed.unlink(missing_ok=True)
    print("Staging checks passed",target)

# Temporary application deployments. Never import code from fetched commits on the host.
DEV=Path('/opt/dawn-dev')
UNITS=Path('/etc/systemd/system')
API=Path('/opt/dawn-api')
WORKER=Path('/opt/dawn-worker')
LIFETIME=96*3600
API_FILES=('basic.py','broker.py','observe.py','pgstore.py')
API_BASE='3bb8a9226beb55c52ff53357c90213e8235a287385319982b678ad6af6a5b761'
DROP=UNITS/'dawn-worker-update.service.d/96-dawn-dev.conf'

def write(path,data,mode=0o600):
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        f.write(data if isinstance(data,bytes) else data.encode())
        os.fchmod(f.fileno(),mode)
    os.replace(f.name,path)

def api_poll():
    if _blue_API_SOURCE_REVIEW_AUTHORIZED:
        # Fixed separate one-time source review; never advance the shared
        # staging marker or trigger unrelated migration/grant paths.
        status=_blue_review_tick(globals())
        if status in ('verified','rolled-back'):check_window_update()
        return
    with open('/run/dawn-api-bootstrap.lock','w') as boot, open('/run/dawn-api-admin.lock','w') as admin:
        for fd in (boot,admin): fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        api_release()
    # The migration acquires the same locks itself. Never nest them.
    mx_tick()
    policy_tick()
    draft_tick()
    migration_tick()
    migration_tick(DRONE_REQUEST)
    permanent_drone_tick()
    github_prepare_tick()
    github_admin_tick()
    github_admin_recovery_tick()
    github_admin_form_tick()
    github_pilot_tick()
    check_window_update()

def next_slot(names):
    require(len(set(names))==1,'Mixed API releases. Review prior deployment.')
    current=names[0]
    require(re.fullmatch(r'(?:[0-9a-f]{40}|[0-9a-f]{64}|patch-current|dev-blue|dev-green)',current),
            'Unmanaged API tag')
    return 'dev-green' if current=='dev-blue' else 'dev-blue'

def development_space():
    import shutil
    disk=shutil.disk_usage(read('docker','info','--format','{{.DockerRootDir}}'))
    require(disk.free>=max(4*1024**3,disk.total//10),'Insufficient Docker disk space')


def github_prepare_tick(state=Path('/var/lib/dawn-api'),conf=Path('/etc/dawn-api')):
    """One fixed, owner-approved Drone1 image preparation; no GitHub credentials or jobs.

    This is not a general remote command mechanism. The permanent-ready standby
    is the only applicable identity. A prior policy/attempt is never replaced.
    """
    import stat
    name='drone1-github-image-prep-v1'
    if not (DEV/'drone-permanent-v3.done').is_file():return
    if any(os.path.lexists(DEV/(name+s)) for s in ('.attempt','.done','.held')):return
    if not active() or not (DEV/'api').is_file() or (DEV/'worker').exists():return
    if window_deadline()!=str(WINDOW_END) or (DEV/'release-window').read_text()!=str(WINDOW_END):return
    if (DEV/'dev.py').read_bytes()!=Path(__file__).read_bytes():return
    base=state/'drone-standby'
    # The receipt verifier checks the original API source, exact standby sources,
    # mTLS ingress, identity, approval and active deadline, not just receipt bytes.
    def record(path):
        fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,'rb') as f:
            info=os.fstat(f.fileno())
            require(stat.S_ISREG(info.st_mode) and info.st_uid in (os.geteuid(),32001) and 0<info.st_size<=4096,'Unsafe preparation evidence')
            raw=f.read(4097)
            require(len(raw)==info.st_size,'Preparation evidence changed')
            return json.loads(raw)
    def persist(path,data):
        fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,'w') as f:json.dump(data,f,sort_keys=True);f.flush();os.fsync(f.fileno())
        fd=os.open(path.parent,os.O_DIRECTORY)
        try:os.fsync(fd)
        finally:os.close(fd)
    try:
        with (DEV/'agent.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            if any(os.path.lexists(DEV/(name+s)) for s in ('.attempt','.done','.held')):return
            require(active() and window_deadline()==str(WINDOW_END) and (DEV/'release-window').read_text()==str(WINDOW_END),'Original window changed')
            if drone_recovery_status(DEV,state,conf,read)!='permanent_verified':return
            fp=(base/'active').read_text().strip()
            require(re.fullmatch('[a-f0-9]{64}',fp),'Unexpected identity')
            d=base/'orders'/fp.upper()
            require(d.is_dir() and not d.is_symlink() and not (d/'held').exists() and not (d/'hold').exists() and not (d/'retired').exists(),'Drone unavailable')
            now=int(time.time())
            for kind in ('node','site'):
                sample=record(d/('last-'+kind))
                if type(sample.get('seen')) is not int or not 0<=now-sample['seen']<=60:return
            # Exact existing order state, never silently replace a user's role.
            policy=d/'policy'
            old=record(policy) if policy.exists() else dict(revision=0,expires=0,roles=[],apps={},firewall='',migration='')
            require(old==dict(revision=0,expires=0,roles=[],apps={},firewall='',migration=''),'Existing role, revocation or unrelated order; no automatic replacement')
            require(read('docker','inspect','--format','{{.State.Running}}','dawn-drone-standby')=='true','Standby stopped')
            # User selected Drone1 specifically for GitHub compute. Only the exact
            # pinned preparation CLI receives approval for a one-hour role.
            receipt=dict(release=name,previous=old['revision'],started=now,until=WINDOW_END)
            persist(DEV/(name+'.attempt'),receipt)
            r=sp.run(['docker','exec','-i','dawn-drone-standby','python3','trigger_prepare.py','prepare'],
                     input='YES\n',text=True,capture_output=True,timeout=30)
            require(r.returncode==0,'Fixed image preparation approval held')
            after=record(policy)
            require(after==dict(revision=old['revision']+1,expires=after.get('expires'),roles=['github'],apps={},firewall='',migration='')
                    and type(after['expires']) is int and now<after['expires']<=int(time.time())+3600,'Preparation policy postflight failed')
            persist(DEV/(name+'.done'),dict(receipt,verified=int(time.time()),expires=after['expires']))
            print('Drone1 approved to prepare its pinned GitHub runner image; no registration or job grant',flush=True)
    except (FileNotFoundError,BlockingIOError):return
    except (OSError,ValueError,TypeError,KeyError,RuntimeError,sp.SubprocessError):
        if not (DEV/(name+'.attempt')).exists() and not (DEV/(name+'.done')).exists() and not (DEV/(name+'.held')).exists():
            persist(DEV/(name+'.held'),dict(release=name,held=int(time.time())))
        print('Drone1 image preparation held; inspect private receipt',flush=True)


GITHUB_ADMIN_REV='840729e9b727b7b0703ecc2ca7c9c03db55e30e7fefa00ee1930977c624be258'
GITHUB_ADMIN_FILES={
    'github_onboarding.py':'b698227b3aaa1ad3401d78d873446c5ce037feed773d3c2dea7301d4949f7130',
    'github_onboarding_wsgi.py':'ff6e0aee8af2fde516b54095a75db680e38eab8ef75ff742962b37596593a5dd',
    'github_app_issuer.py':'503f0f80937e911d71994c91db72d225ba74110734bf341536ee2258e0463739',
    'nginx-github-admin.inc':'1882258f9ed796a148644c57e485b9df88cd99a8136c348ab20b41bd08e44bcf',
    'nginx-github-admin-location.inc':'30fb80e764278f98260e0b19dff7d90cf58bd84d74f8672df46eedce10616721',
    'activate-github-admin.sh':'15f1357781ae8e98f154b0e61a8e1257693c3aa448eb328968b2b13c6288973e',
}

def github_admin_tick():
    # One reviewed private admin browser ingress. No App creation, JIT grants,
    # worker or DB changes; owner completes the provider authorization link.
    name='github-admin-v1'
    if any(os.path.lexists(DEV/(name+s)) for s in ('.attempt','.done','.auto-held')):return
    if not (DEV/'drone-permanent-v3.done').is_file():return
    if not active() or not (DEV/'api').is_file() or (DEV/'worker').exists():return
    if not (DEV/'release-window').is_file() or window_deadline()!=str(WINDOW_END):return
    if (DEV/'release-window').read_text()!=str(WINDOW_END):return
    if (DEV/'api-active').read_text().strip()!='faad57c278f20ec43b6c4d97c82221dac96d14a28d14c90cc769ebd6e5f72431':return
    if (DEV/'dev.py').read_bytes()!=Path(__file__).read_bytes():return
    if any(os.path.lexists(x) for x in (DEV/'api-failed',DEV/'history-v1.attempt',DEV/'policy-v1.attempt',PATCH_PATH.parent/'api.pending')):return
    if drone_recovery_status(DEV,Path('/var/lib/dawn-api'),Path('/etc/dawn-api'),read)!='permanent_verified':return
    try:
        with (DEV/'agent.lock').open('a') as lock:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:return
    try:
        with tempfile.TemporaryDirectory(dir=DEV) as tmp:
            d=Path(tmp);checkout=d/'api';payload=d/'broker';payload.mkdir()
            env=dict(os.environ,GIT_SSH_COMMAND=f'ssh -F /dev/null -i {API}/deploy -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile={API}/known_hosts -o GlobalKnownHostsFile=/dev/null -o ConnectTimeout=10')
            try:
                run('git','clone','--quiet','--depth','1','--no-tags','--no-checkout','--single-branch','--branch','review/github-admin-release-dec24',
                    'git@github.com:AngeliqueDawnbringer/dawnbringer-api.git',checkout,env=env,timeout=60)
            except sp.SubprocessError:
                print('GitHub admin package temporarily unavailable; no activation attempted',flush=True);return
            git=('git','--no-replace-objects','-C',checkout)
            require(read(*git,'rev-parse','HEAD')==GITHUB_ADMIN_REV,'Reviewed GitHub admin branch changed')
            for filename,checksum in GITHUB_ADMIN_FILES.items():
                data=sp.check_output([*git,'cat-file','blob',GITHUB_ADMIN_REV+':migrations/drone-permanent-v3/broker/'+filename],timeout=10)
                require(hashlib.sha256(data).hexdigest()==checksum,'GitHub admin package integrity mismatch')
                write(payload/filename,data)
            require(window_deadline()==str(WINDOW_END) and (DEV/'release-window').read_text()==str(WINDOW_END),'Original window changed')
            r=sp.run(['bash',payload/'activate-github-admin.sh','--approve-github-admin'],capture_output=True,text=True,timeout=150)
            if r.returncode!=0 and 'Deployment agent busy; try when idle' in r.stderr:return
            require(r.returncode==0 and (DEV/(name+'.done')).is_file(),'Private GitHub admin activation not verified')
            print('Private GitHub authorization page ready; no workloads enabled',flush=True)
    except (RuntimeError,ValueError,OSError,sp.SubprocessError):
        if not (DEV/(name+'.attempt')).exists() and not (DEV/(name+'.done')).exists():
            write(DEV/(name+'.auto-held'),json.dumps(dict(release=name,held=int(time.time()))))
        print('Private GitHub admin activation held; inspect receipt',flush=True)

GITHUB_PILOT_REV='143e30cb508d068eddab845b14d418429062deebe97d6072a0379c6e22ecc045'
GITHUB_PILOT_FILES={'github_reconcile.py': '99c1bd5c3162126eb22adb3b774a94500cc62323d7a46af5f6bc7181280dc21a', 'github_app_issuer.py': '503f0f80937e911d71994c91db72d225ba74110734bf341536ee2258e0463739', 'github-pilot-fixture.sql': '651cedf1e114feff510207ad171bc37096c67344ea18ca8af6b206af48106fad', 'github_control_client.py': '4eb254998748b2909d8b783f3c5f7f71dcc508894d58e485e52dd5c4d853ad9a', 'github_onboarding.py': 'b698227b3aaa1ad3401d78d873446c5ce037feed773d3c2dea7301d4949f7130', 'serve_github_control.py': 'f178b5ed723aa8d6d6979259e8c590076409659d3a6f17215993298da3aa4ce5', 'standby_capacity.py': 'a1f5e78311cf3f343f8f780ae8f35904701a736805040e3f8e780e1e977e5ca4', 'fleet-github-pilot.sql': '82e53bb5ad034b13d06f275c5e20bf7ec67cdcb0e6ac67afdafb815d3fef2874', 'github_app_issuer_v2.py': '8b206167144b89fbbc16500a2feaaa6b845007b98b2c438e70b5c90159431083', 'recover-github-admin.sh': '3a5aa45842acba04e2f82644b8d6c61392cb76f0f25ad75ef345db814ced41ed', 'activate-github-pilot.sh': '802396a94c0e38b042328220159cccfbfde5c705579345134ec5c62684ad7b9e', 'github_controller.py': '364accad4bc10f3e1a0d2baa6d85a27d5c7176089134a5718d1696c51f3edd0f'}

def github_reviewed_successor(name,files,helper,action,done,revision=None,branch=None,pins=None):
    # Exact reviewed private package only. Not a general remote executor.
    revision=revision or GITHUB_PILOT_REV; branch=branch or 'review/github-admin-recovery-pilot-release-dec24'; pins=pins or GITHUB_PILOT_FILES
    if any(os.path.lexists(DEV/(name+s)) for s in ('.attempt','.done','.auto-held','.failed')):return
    if not active() or not (DEV/'api').is_file() or (DEV/'worker').exists():return
    if not (DEV/'release-window').is_file() or window_deadline()!=str(WINDOW_END):return
    if (DEV/'release-window').read_text()!=str(WINDOW_END):return
    if (DEV/'api-active').read_text().strip()!='faad57c278f20ec43b6c4d97c82221dac96d14a28d14c90cc769ebd6e5f72431':return
    if (DEV/'dev.py').read_bytes()!=Path(__file__).read_bytes():return
    if any(os.path.lexists(x) for x in (DEV/'api-failed',DEV/'history-v1.attempt',DEV/'policy-v1.attempt',PATCH_PATH.parent/'api.pending')):return
    if drone_recovery_status(DEV,Path('/var/lib/dawn-api'),Path('/etc/dawn-api'),read)!='permanent_verified':return
    try:
        with (DEV/'agent.lock').open('a') as lock:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:return
    try:
        with tempfile.TemporaryDirectory(dir=DEV) as tmp:
            d=Path(tmp);checkout=d/'api';payload=d/'broker';payload.mkdir()
            env=dict(os.environ,GIT_SSH_COMMAND=f'ssh -F /dev/null -i {API}/deploy -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile={API}/known_hosts -o GlobalKnownHostsFile=/dev/null -o ConnectTimeout=10')
            try:
                run('git','clone','--quiet','--depth','1','--no-tags','--no-checkout','--single-branch','--branch',branch,'git@github.com:AngeliqueDawnbringer/dawnbringer-api.git',checkout,env=env,timeout=60)
            except sp.SubprocessError:
                print(name,'reviewed package temporarily unavailable',flush=True);return
            git=('git','--no-replace-objects','-C',checkout)
            require(read(*git,'rev-parse','HEAD')==revision,'Reviewed private branch changed')
            for filename in files:
                path=('migrations/'+filename if filename=='fleet-github-pilot.sql' else 'tests/fleet/'+filename if filename=='github-pilot-fixture.sql' else 'migrations/drone-permanent-v3/broker/'+filename)
                data=sp.check_output([*git,'cat-file','blob',revision+':'+path],timeout=10)
                require(hashlib.sha256(data).hexdigest()==pins[filename],'Private candidate hash mismatch')
                write(payload/filename,data)
            require(window_deadline()==str(WINDOW_END) and (DEV/'release-window').read_text()==str(WINDOW_END),'Original window changed')
            r=sp.run(['bash',payload/helper,action],capture_output=True,text=True,timeout=600 if name=='github-pilot-v1' else 150)
            if r.returncode!=0 and 'Deployment agent busy; try when idle' in r.stderr:return
            require(r.returncode==0 and (DEV/done).is_file(),'Reviewed successor failed')
            print(name,'activation verified',flush=True)
    except (RuntimeError,ValueError,OSError,sp.SubprocessError):
        if not (DEV/(name+'.attempt')).exists() and not (DEV/done).exists():write(DEV/(name+'.auto-held'),json.dumps(dict(release=name,held=int(time.time()))))
        print(name,'held; inspect specific receipt, no automatic replay',flush=True)


def github_admin_recovery_tick():
    if not (DEV/'github-admin-v1.attempt').is_file() or (DEV/'github-admin-v1.done').exists():return
    if not (DEV/'github-admin-backup.SsjJtP/api.next').is_file():return
    github_reviewed_successor('github-admin-v1.recovery',('recover-github-admin.sh',),'recover-github-admin.sh','--approve-github-admin-recovery','github-admin-v1.recovery.done')


GITHUB_FORM_REV='b32dee6c5b97051b5fede100e385c016923df3c773128f5750e66d1dc5b3a706'
GITHUB_FORM_FILES={
 'github_onboarding.py':'aaf7a062f8ab155cd9cfb661612998ddf4dba05f470540f7b46a078d26dec52b',
 'github_onboarding_wsgi.py':'77cacb18c8941b5e4b12f6f4535f16990d2f6184f84d6480e1cde5e8aee1f90c',
 'nginx-github-admin-location-v2.inc':'ac8f22b21784c0f3172ed1df409a115e86170ffbb0bbb4472a8dfd83ec6267cb',
 'activate-github-admin-form-v2.sh':'17c0552058b48331a931717c66d8bd6cf040a79833f00020f760c03ed5bedf24',
}

def github_admin_form_tick():
    if not (DEV/'github-admin-v1.recovery.done').is_file():return
    github_reviewed_successor('github-admin-form-v2',tuple(GITHUB_FORM_FILES),'activate-github-admin-form-v2.sh','--approve-github-admin-form-v2','github-admin-form-v2.done',revision=GITHUB_FORM_REV,branch='review/github-admin-form-origin-dec24',pins=GITHUB_FORM_FILES)


def github_pilot_tick():
    if not (DEV/'github-admin-form-v2.done').is_file():return
    if not (DEV/'drone1-github-image-prep-v1.done').is_file():return
    if not ((DEV/'github-admin-v1.done').is_file() or (DEV/'github-admin-v1.recovery.done').is_file()):return
    # Owner must have actually completed the existing private App installation
    # verification. No reading key material, no role demand before authorization.
    try:
        import stat
        root=Path('/var/lib/dawn-api/github-issuer/private')
        info=(root/'installation-status.json').stat(follow_symlinks=False)
        if not (stat.S_ISREG(info.st_mode) and info.st_uid==32007 and info.st_size<=1024 and not info.st_mode&0o077):return
        approval=json.loads((root/'installation-status.json').read_text())
        if approval.get('status')!='verified' or type(approval.get('checked')) is not int or not 0<=time.time()-approval['checked']<=3600:return
        if not (root/'app.json').is_file() or (root/'app.json').is_symlink():return
    except (OSError,ValueError,TypeError):return
    github_reviewed_successor('github-pilot-v1',tuple(f for f in GITHUB_PILOT_FILES if f!='recover-github-admin.sh'),'activate-github-pilot.sh','--approve-github-pilot','github-pilot-v1.done')

def api_release():
    require(not (PATCH_PATH.parent/'api.pending').exists(),'Pending API patch recovery')
    src=(API/'current').resolve(strict=True)
    require(src.parent==API/'releases' and (API/'.managed').exists(),'Managed API required')
    os.environ.update(STATE='/var/lib/dawn-api',WEB_GID=Path('/etc/dawn-api/web-gid').read_text().strip(),
        GIT_SSH_COMMAND=f'ssh -F /dev/null -i {API}/deploy -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile={API}/known_hosts -o GlobalKnownHostsFile=/dev/null -o ConnectTimeout=10')
    remote='git@github.com:AngeliqueDawnbringer/dawnbringer-api.git'
    git=['git','-C',src]
    run(*git,'fetch','--quiet','--no-tags','--no-recurse-submodules',remote,'+'+CHANNEL+':refs/dawn/staging')
    target=read(*git,'rev-parse','refs/dawn/staging^{commit}')
    marker=DEV/'api-active'
    failed=DEV/'api-failed'
    prior=marker.read_text().strip() if marker.exists() else read(*git,'rev-parse','HEAD')
    if target==prior: return
    require(not failed.exists() or failed.read_text().strip()!=target,'Failed release held')
    run(*git,'merge-base','--is-ancestor',prior,target)
    run(*git,'merge-base','--is-ancestor',API_BASE,target)
    changed=read(*git,'diff','--name-only','--no-renames',API_BASE,target,'--','debian/','pgstore.py').splitlines()
    require(not any(x.endswith(('.sql','.yaml','.sh','Dockerfile')) for x in changed),'Manual infrastructure review required')
    if not read(*git,'diff','--name-only',prior,target,'--',*API_FILES):
        write(marker,target)
        return
    dc=['docker','compose','--env-file','/dev/null','-p','dawn-api','-f',src/'debian/compose.yaml','--profile','signed']
    os.environ['DAWN_REV']=prior
    services=('public','broker','observer')
    old={}
    digests=set()
    for service in services:
        cid=read(*dc,'ps','-q',service)
        name,digest=read('docker','inspect','-f','{{.Config.Image}} {{.Image}}',cid).split()
        require(re.fullmatch(r'sha256:[a-f0-9]{64}',digest),'Unexpected running image ID')
        digests.add(digest)
        require(name.startswith('dawn-api-local:'),'Unexpected API image')
        old[service]=name.partition(':')[2]
    slot=next_slot(list(old.values()))
    require(len(digests)==1 and read('docker','image','inspect','-f','{{.Id}}',name) in digests,
            'API rollback tag does not match the running containers')
    base='dawn-api-local:'+next(iter(old.values()))
    previous=next(iter(digests))
    source_capacity(previous)
    image='dawn-api-local:'+slot
    development_space()
    with tempfile.TemporaryDirectory(dir=DEV) as tmp:
        for filename in API_FILES:
            (Path(tmp)/filename).write_bytes(sp.check_output([*git,'show',target+':'+filename]))
        dockerfile=Path(tmp)/'Dockerfile.dawn-source'
        dockerfile.write_text(source_dockerfile('api',base))
        run('docker','build','--builder','default','--pull=false','--network=none','-t',image,'-f',dockerfile,tmp)
    development_space()
    candidate_id=read('docker','image','inspect','-f','{{.Id}}',image)
    require(re.fullmatch(r'sha256:[a-f0-9]{64}',candidate_id),'Unexpected candidate image ID')
    try:
        source_verify(previous,candidate_id)
        run('docker','run','--rm','--pull','never','--network','none','--read-only','--cap-drop','ALL',candidate_id,
            'python3','-c','import basic,broker,observe,pgstore; assert callable(basic.application) and callable(broker.worker_api)')
    except Exception:
        write(failed,target)
        raise
    require(read('docker','image','inspect','-f','{{.Id}}',base)==previous,'API rollback tag changed during build')
    for service in services:
        cid=read(*dc,'ps','-q',service)
        require(read('docker','inspect','-f','{{.Config.Image}} {{.Image}}',cid)==base+' '+previous,
                'API changed during build')
    def up(service,revision):
        os.environ['DAWN_REV']=revision
        run(*dc,'up','-d','--wait','--wait-timeout','100','--no-build','--no-deps','--force-recreate',service)
        cid=read(*dc,'ps','-q',service)
        expected=candidate_id if revision==slot else next(iter(digests))
        require(read('docker','inspect','-f','{{.Image}}',cid)==expected,'Wrong image after switch')
    def health():
        socket=Path('/var/lib/dawn-api/sockets')
        public=['curl','-qfsS','--max-time','10','--unix-socket',socket/'public/http.sock']
        require(json.loads(read(*public,'http://localhost/health'))['status']=='ok','API health')
        require('online' in json.loads(read(*public,'http://localhost/v1/basic/amp/status'))['items'][0],'Worker status')
        code=read('curl','-qsS','--max-time','10','--unix-socket',socket/'broker/http.sock','-o','/dev/null','-w','%{http_code}','-d','{}','http://localhost/exchange')
        require(code=='403','Broker authorization')
    health()
    require(active(),"Development window closed during API build")
    attempted=[]
    try:
        for service in services:
            attempted.append(service)
            up(service,slot)
        health()
        write(marker,target)
    except BaseException:
        write(failed,target)
        for service in reversed(attempted):
            try: up(service,old[service])
            except Exception as e: print('Rollback error',service,e,file=sys.stderr)
        health()
        raise
    failed.unlink(missing_ok=True)
    print('API checks passed',target,slot)

def active():
    expiry=DEV/'until'
    if not expiry.is_file():return False
    end=int(expiry.read_text())
    if (DEV/'worker').exists():end=min(end,WINDOW_END)
    return time.time()<end

def worker_update():
    source=WORKER/'update.sh'
    if not active(): os.execv('/bin/bash',['bash',str(source)])
    script=source.read_text()
    require(script.count('refs/heads/main')==2,'Unexpected worker updater version')
    run('/bin/bash','-c',script.replace('refs/heads/main',CHANNEL))

def stop():
    (DEV/'until').unlink(missing_ok=True)
    for key in ('release-window','migration-approval.json'):
        (DEV/key).unlink(missing_ok=True)
    for role in ('site','api','worker'):
        timer='dawn-dev@'+role+'.timer'
        if (DEV/role).exists():
            run('systemctl','disable','--now',timer)
    if (DEV/'worker').exists():
        DROP.unlink(missing_ok=True)
        run('systemctl','daemon-reload')
    print('Development polling stopped. Existing releases stay in place.')

def install_dev(kind):
    require(kind in ('server','worker'),'Choose server or worker')
    roles=['site','api'] if kind=='server' else ['worker']
    if kind=='server':
        require((API/'.managed').exists() and (API/'deploy').exists(),'Managed API required')
        if not (BASE/'website-revision').exists() or (BASE/'website-revision').read_text().strip()!=REV:
            main()
        else: check()
    else:
        require((WORKER/'update.sh').read_text().count('refs/heads/main')==2,'Check worker installation')
        run('systemctl','cat','dawn-worker-update.service',capture=True)
    DEV.mkdir(mode=0o700,exist_ok=True)
    require(not DEV.is_symlink() and DEV.stat().st_uid==os.geteuid() and not DEV.stat().st_mode&0o022,'Unsafe installer directory')
    write(DEV/'dev.py',Path(__file__).read_bytes(),0o700)
    write(UNITS/'dawn-dev@.service',"""[Unit]
Description=Temporary Dawn development updates for %i
After=docker.service network-online.target
[Service]
Type=oneshot
UMask=0077
TimeoutStartSec=25min
ExecStart=/usr/bin/python3 -I /opt/dawn-dev/dev.py --tick %i
""",0o644)
    write(UNITS/'dawn-dev@.timer',"""[Unit]
Description=Temporary Dawn development checks for %i
[Timer]
OnBootSec=90s
OnUnitInactiveSec=2min
AccuracySec=5s
[Install]
WantedBy=timers.target
""",0o644)
    if kind=='worker':
        write(DROP,'[Service]\nExecStart=\nExecStart=/usr/bin/python3 -I /opt/dawn-dev/dev.py --worker-update\n',0o644)
    until=int(time.time())+LIFETIME
    write(DEV/'until',str(until))
    run('systemctl','daemon-reload')
    for role in roles:
        write(DEV/role,'enabled')
        run('systemctl','enable','--now','dawn-dev@'+role+'.timer')
        run('systemctl','start','--no-block','dawn-dev@'+role+'.service')
    print('Development mode expires',time.strftime('%Y-%m-%d %H:%M UTC',time.gmtime(until)))

ORIGINAL_DEV='3602a814e91964c8b8102a689554bf95f1686ac597e9b1737ae4f563caa0cc20'
PATCH_REV='3221bf85b1fbe702b850ed9d7f4c5253adc5d5ee00a23b47488c17d3aef0f277'
SINGLE_SLOT_PATCH='38953085ac68c152b9f0879b58f9d4051a1280effdf35c6d20aeb87a7c59b774'
PATCH_SHA='e30b4903bd496acc835ddcacbb4848b437580cedbb14b224ef884fbcec9bb535'
PATCH_PATH=Path('/opt/dawn-patch/patch.py')

PATCH_LOCK=Path('/run/dawn-patch.lock')

def refresh_patcher(role):
    """Replace only the reviewed patch executable on an already scheduled host."""
    import stat
    require(role in ('server','worker'),'Choose server or worker')
    root=PATCH_PATH.parent
    timer='dawn-patch@'+role
    def preflight():
        require(root.resolve(strict=True)==root and root.stat().st_uid==os.geteuid()
                and not root.stat().st_mode&0o077,'Private patch directory required')
        info=PATCH_PATH.lstat()
        require(stat.S_ISREG(info.st_mode) and info.st_uid==os.geteuid() and info.st_nlink==1
                and stat.S_IMODE(info.st_mode)==0o700 and info.st_size<=131072,'Unsafe patcher')
        require(not any(root.glob('*.pending')),'Complete pending recovery first')
        require(read('systemctl','is-enabled',timer+'.timer')=='enabled' and
                read('systemctl','is-active',timer+'.timer')=='active' and
                read('systemctl','show',timer+'.service','--property=ActiveState','--value')=='inactive',
                'Check existing patch timer and service first')
        return PATCH_PATH.read_bytes()
    with PATCH_LOCK.open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        old=preflight()
        digest=hashlib.sha256(old).hexdigest()
        if digest==PATCH_SHA:
            print('Reviewed patcher already installed')
            return
        require(digest==SINGLE_SLOT_PATCH,'Unrecognised installed patcher')
    # The candidate acquires its own patch and application locks for each group.
    candidate=Path(__file__).with_name('patch.py').read_bytes()
    require(hashlib.sha256(candidate).hexdigest()==PATCH_SHA,'Unexpected candidate patcher')
    with tempfile.TemporaryDirectory() as folder:
        path=Path(folder)/'patch.py'
        write(path,candidate)
        sp.run(['/usr/bin/python3','-I',str(path),'check',role],check=True)
    with PATCH_LOCK.open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        require(preflight()==old,'Patcher changed during rehearsal')
        backup=root/'patch.before-slots'
        require(not backup.is_symlink() and (not backup.exists() or
                (backup.is_file() and backup.read_bytes()==old)),'Unexpected patcher backup')
        if not backup.exists():write(backup,old)
        write(PATCH_PATH,candidate,0o700)
        require(PATCH_PATH.read_bytes()==candidate,'Check installed patcher')
    print('Verified patcher installed. Existing timers and application containers unchanged.')

def refresh_predecessors():
    # Accepted only for this one-time server refresh. Never trust host input as a pin.
    return (
        ORIGINAL_DEV,
        '148d359ebb199e05315ccae404a94041e6865fef266e9e691a44e6b46b2dbdde',  # confirmed admin recovery predecessor
        'b9ade40f5510a1fb2bf47000a974589d7936d7de70f3d9dd506346ad412081d8',  # confirmed admin activation predecessor
        'b24e049312df327cab6fce5aca8140c726d2b8eb244d48ff6b1db739e5b36209',  # reviewed image preparation predecessor
        '9db26730662dd8d54ae75ce608441d5c85d1f6865884bdb0ac705040207733e4',  # verified permanent broker predecessor
        'dbc236a39467863608641f59fe10e9b472ccc163c623a6fb012a0dae19d917cb',  # verified running December predecessor
        'df221c564e9e05ad62c500bcb08b7abc5e095477de597fbd613be7af7263c476',
        '98af7c70dfb3b43afcae3255a730c7fc0425fd2862d4aa232e677f1e9889c94a',
        'ff91464b26aa58ae629d8d629e4d561b39fc29354b60f346a29ad320bbbaef02',
        '3995451d9a99964098f3e6dcbc65acd7018f200c2203d50e261b85523a510fa6',
        '009ce2fb944e2c38a0568a638cb80d0a69512f2efdcc1ebb8d0a07a48a500282',
        'aaf7a0a97af9e83ec5df43dfb20d525c1e97a4ffcfcf55a7aaee82c63dda427b',
        '320697f668a7c446a76248b2fcd765bbbaaace6ed94ea975448edd5e613e1628',
        '00d3a55035cfeaafbe3e54198c24478fe4d658f93124cd525a7f13db8636b414',
        '726423d3ad583627304d745dbc91bf1330891e492e0138e3897933b34a09f116',
        '4b130733dc5c34f3638e40afe08a38cb1fb36d16d2f93b4443f99f3900f25497',
        '7100c94a45b63f89e9d8d0d36cf111d69241d2452ad6873069a2facac1a0280e',
        '282cd8c8c55581659a9300de98296585f097ba690c572f16b2a4672b238f023a',
        'fb165f5ee9778bcca39e49e9f8b99f58d51606efb08a9e74cacfefbd5963a6b8',
        '54ca56b364d942897795fddcf341191723772ded07ee382c2e05f3c83c31a9ff',
        '1e19797af514a937c9faa20c8ef68cada9857010ce2f101aadc6c990f7c920e1',  # FPM #15
        '2a6715836125838def66a12d466caf0cc09c39afeeb2989d21669bde8efef8ff',  # FPM #16
        '0a4a617be42a15b87d38ca6178919d6c8efb45595cbb78341e940f590ea80f5a',  # source-only #23
        '320697f668a7c446a76248b2fcd765bbbaaace6ed94ea975448edd5e613e1628',  # server refresh #26
    )

def refresh_server():
    # Replace the polling executable only. No timer commands or deadline writes.
    require(DEV.resolve()==DEV and DEV.stat().st_uid==os.geteuid() and not DEV.stat().st_mode&0o077,
            'Private development directory required')
    require(all((DEV/r).is_file() for r in ('api','site')) and not (DEV/'worker').exists(),
            'Active Debian development installation required')
    require(active(),'Development window has closed')
    live=DEV/'dev.py'
    require(live.is_file() and not live.is_symlink(),'Unexpected development executable')
    updated=Path(__file__).read_bytes()
    if live.read_bytes()==updated:return
    installed=live.read_bytes()
    fingerprint=hashlib.sha256(installed).hexdigest()
    require(fingerprint in refresh_predecessors(),
            'Unrecognised installed updater SHA-256: '+fingerprint)
    if PATCH_PATH.exists():
        require(hashlib.sha256(PATCH_PATH.read_bytes()).hexdigest()==PATCH_SHA,'Update patch.py first')
    require(active(),'Development window has closed')
    require(live.read_bytes()==installed,'Updater changed during refresh')
    write(DEV/'dev.previous',installed)
    write(live,updated,0o700)
    print('Updated server polling code. Development deadline unchanged.')

REVIEWED='18676941fc05c5928e10c86bb38e4c1170d6c529b8454d2ca4adf1f9a8fa42b9'
MX_SHA='7283517e537e40b8147914714661d1d92cd8ca8a9f159021d8ba05bedb96ce5f'

def pinned(name,digest,revision=REVIEWED):
    url='https://raw.githubusercontent.com/AngeliqueDawnbringer/install-scripts/'+revision+'/'+name
    data=sp.check_output(['curl','-qfsS','--proto','=https','--max-time','45',url])
    require(hashlib.sha256(data).hexdigest()==digest,'Unexpected installer checksum')
    return data

def mx_tick():
    pending=DEV/'mx.request'
    if not pending.exists() or not active():return
    with open(DEV/'mx.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if not pending.exists() or not active():return
        until=(DEV/'until').read_text().strip()
        if pending.read_text().strip()!=until:return
        retry=DEV/'mx.retry'
        if retry.exists() and time.time()<int(retry.read_text()):
            print('MX held. See earlier API unit log for the failed prerequisite.')
            return
        script=DEV/'mx.sh'
        require(script.is_file() and not script.is_symlink() and
                hashlib.sha256(script.read_bytes()).hexdigest()==MX_SHA,'MX helper checksum mismatch')
        write(retry,str(int(time.time())+1800))
        require(active(),'Development window has closed')
        sp.run(['/bin/bash',str(script),'guarded'],check=True,timeout=240)
        os.replace(pending,DEV/'mx.completed')
        retry.unlink(missing_ok=True)
        print('MX storage verified. Request consumed.')

def queue_mx():
    helper=pinned('mx.sh',MX_SHA)
    refresh_server()
    with open(DEV/'mx.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        require(active(),'Development window has closed')
        until=(DEV/'until').read_text().strip()
        done=DEV/'mx.completed'
        if done.exists() and done.read_text().strip()==until:
            print('MX request already completed')
            return
        write(DEV/'mx.sh',helper,0o700)
        (DEV/'mx.retry').unlink(missing_ok=True)
        write(DEV/'mx.request',until)
        print('MX queued for the next successful API poll. Deadline unchanged.')

def setup(role):
    require(role in ('server','worker'),'Choose server or worker')
    if role=='server':
        require(active() and all((DEV/k).is_file() for k in ('site','api')) and not (DEV/'worker').exists(),
                'Existing active server window required')
    else:
        require((WORKER/'update.sh').is_file(),'Existing worker required')
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/'patch.py'
        write(path,pinned('patch.py',PATCH_SHA,PATCH_REV))
        sp.run(['/usr/bin/python3','-I',str(path),'install',role],check=True)
    if role=='server':queue_mx()

# Local approval catalog. No commands, paths or executable SQL selected by staging.
POLICY_REV='ec83875e6cd38cef9dc6f4f533c07de48d96b5246dea6d3c1853b7be58ad5346'
POLICY_BUILD='95da67a52264e008f759597629365ce431c428d73f9b42e85c7eb8ba0e5fd707'
POLICY_SHA='bac085869431a353bba57086a7f60c1d5211946756993912d281ee2a3d565541'
def manifest():
    return json.dumps(dict(until=(DEV/'until').read_text().strip(),api=POLICY_REV,
        ci=51007993277,helper=POLICY_SHA,release='policy-v1'),sort_keys=True)

def upgrade_agent():
    require(active() and DEV.resolve()==DEV and DEV.stat().st_uid==os.geteuid()
        and not DEV.stat().st_mode&0o077 and not (DEV/'worker').exists(),'Active private server installation required')
    approval=manifest()
    helper=pinned('policies.sh',POLICY_SHA,POLICY_BUILD)
    with (DEV/'agent.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        require(active() and approval==manifest(),'Development window changed')
        refresh_server()
        write(DEV/'policy-v1.sh',helper)
        write(DEV/'agent.json',approval)
    print('Release agent ready on next API poll. Original deadline',json.loads(approval)['until'])

def policy_tick():
    if not (DEV/'agent.json').exists() or not active():return
    with (DEV/'agent.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        approval=manifest()
        if (DEV/'agent.json').read_text()!=approval:return
        done=DEV/'policy-v1.done'
        if done.exists() and done.read_text()==approval:return
        attempt=DEV/'policy-v1.attempt'
        if attempt.exists():
            print('Policy migration held for review. Check earlier API journal.')
            return
        if (DEV/'mx.request').exists():return
        rev=(DEV/'api-active').read_text().strip()
        require(re.fullmatch('[a-f0-9]{64}',rev),'Unexpected API revision')
        git=['git','-C',API/'current']
        run(*git,'merge-base','--is-ancestor',POLICY_REV,rev)
        require(not read(*git,'diff','--name-only',POLICY_REV,rev,'--',*API_FILES,
            'migrations/policies.sql','migrations/policies-disable.sql'),'Unapproved policy baseline')
        path=DEV/'policy-v1.sh'
        require(not path.is_symlink() and hashlib.sha256(path.read_bytes()).hexdigest()==POLICY_SHA,
                'Policy installer checksum mismatch')
        require(active() and manifest()==approval,'Window closed')
        write(attempt,approval)
        print('Rehearsing policy-v1',rev,flush=True)
        run('/bin/bash',str(path),'guarded',json.loads(approval)['until'])
        os.replace(attempt,done)
        print('Policy release verified',rev,flush=True)

# Only literal release IDs cross from the active staging tree. All executable
# identities and arguments are fixed in the locally installed catalog.
DRONE_REQUEST='migrations/drone-request.txt'
MIGRATIONS={
    'drone-standby-v1': (
        'faad57c278f20ec43b6c4d97c82221dac96d14a28d14c90cc769ebd6e5f72431',
        'migrations/drone-standby-v1.sh',
        'c19b63bb2fcac6e712f788d6ef256f159261a2af0938e8baf866857cd721ad96',
    ),
    'history-v1': (
        '876dfefe7dc19aea32c7e56e45e2a8a7551155d9bfc066612e08cb166d93283a',
        'migrations/history.sh',
        '685851089e658c1ca93bef3525bae164ed6f9a003b95d6138930242d013afb53',
    ),
}
MIGRATION_REQUEST='migrations/agent-request.txt'

# This bootstrap is deliberately scoped to the December development window.
# No new timers, host credentials or writes to the original expiry file.
WINDOW_END=1798250217
INSTALLER='AngeliqueDawnbringer/install-scripts'
WORKFLOW_HASH='62a578d546e4f317c3afc9ea76fa3a99ee209955e22fb077236105e70af3cc24'

WORKER_UPDATERS=(
    '272d840a36c7f0e4b9b992e475e3a30688c6daf6744f2427f869983aa5f317ff',
    '129f297af7c4a9a10076ab0e99c3af9f7b6e84140fe191941ce3e7de1d382cb1',
)
WORKER_PENDING=Path('/var/lib/dawn-manager/pending')

def worker_ready():
    return not any(p.exists() for p in (PATCH_PATH.parent/'worker.pending',WORKER_PENDING,WORKER/'.refresh-base'))

def arm_worker_window(expected=None):
    require(DEV.resolve()==DEV and DEV.stat().st_uid==os.geteuid() and not DEV.stat().st_mode&0o077
            and (DEV/'worker').is_file() and not any((DEV/k).exists() for k in ('site','api','migration-approval.json')),
            'Existing private worker window required')
    deadline=window_deadline()
    require(DROP.is_file() and not DROP.is_symlink() and
            DROP.read_text().splitlines()==['[Service]','ExecStart=','ExecStart=/usr/bin/python3 -I /opt/dawn-dev/dev.py --worker-update'],
            'Unexpected worker development override')
    require(read('systemctl','is-active','dawn-dev@worker.timer')=='active','Worker timer unavailable')
    with (DEV/'agent.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        live=DEV/'dev.py'
        source=WORKER/'update.sh'
        require(all(p.is_file() and not p.is_symlink() and p.stat().st_uid==os.geteuid()
                    and not p.stat().st_mode&0o022 for p in (live,source)),'Unsafe worker files')
        require(hashlib.sha256(source.read_bytes()).hexdigest() in WORKER_UPDATERS,
                'Worker source updater needs review')
        current=live.read_bytes()
        candidate=Path(__file__).read_bytes()
        opt=DEV/'release-window'
        if expected is not None:
            require(expected==deadline and opt.read_text()==deadline,'Worker window changed')
        if current!=candidate:
            require(hashlib.sha256(current).hexdigest() in refresh_predecessors(),'Unrecognized development agent')
            write(DEV/'dev.previous',current)
        require(worker_ready() and window_deadline()==deadline and live.read_bytes()==current,
                'Worker recovery, deadline or updater changed')
        if current!=candidate:write(live,candidate,0o700)
        if expected is None:write(opt,deadline)
    if expected is None:
        run('systemctl','start','--no-block','dawn-dev@worker.service')
    print('Worker agent enabled until',time.strftime('%Y-%m-%d %H:%M:%S UTC',time.gmtime(int(deadline))))

def window_deadline():
    until=(DEV/'until').read_text().strip()
    if (DEV/'worker').exists() and re.fullmatch('[0-9]{10}',until):
        until=str(min(int(until),WINDOW_END))
    require(re.fullmatch('[0-9]{10}',until) and time.time()<int(until)<=WINDOW_END,
            'Original window expired or changed')
    return until

def arm_window():
    deadline=window_deadline()
    require(read('systemctl','is-active','dawn-dev@api.timer')=='active','API timer unavailable')
    enable_migrations(deadline)
    require(window_deadline()==deadline,'Deadline changed during installation')
    write(DEV/'release-window',deadline)
    run('systemctl','start','--no-block','dawn-dev@api.service')
    print('Agent updates and migration checks enabled until',time.strftime('%Y-%m-%d %H:%M:%S UTC',time.gmtime(int(deadline))))

def release_fetch(url):
    return sp.check_output(['curl','-qfsS','--proto','=https','--max-time','12',
        '--max-filesize','262144','-H','User-Agent: Dawnbringer-agent',url],timeout=16)

def window_update():
    opt=DEV/'release-window'
    if not opt.is_file() or not active():return
    deadline=window_deadline()
    if opt.read_text()!=deadline:return
    if (DEV/'worker').exists() and not worker_ready():return
    if any((PATCH_PATH.parent/(k+'.pending')).exists() for k in ('web','api')):return
    live=DEV/'dev.py'
    require(DEV.resolve()==DEV and DEV.stat().st_uid==os.geteuid() and not DEV.stat().st_mode&0o077
            and not live.is_symlink() and live.is_file(),'Unsafe updater location')
    installed=live.read_bytes()
    if installed!=Path(__file__).read_bytes():return
    api='https://api.github.com/repos/'+INSTALLER
    response=json.loads(release_fetch(api+'/actions/workflows/462593177/runs?branch=main&event=push&per_page=1'))
    runs=response['workflow_runs']
    if not runs:return
    r=runs[0]
    if r['status']!='completed' or r['conclusion']!='success':return
    revision=r['head_sha']
    require(r['workflow_id']==462593177 and r['path']=='.github/workflows/dawn.yml'
        and r['head_branch']=='main' and r['event']=='push' and r['actor']['id']==7858578
        and r['repository']['id']==1505700211 and r['head_repository']['id']==1505700211
        and re.fullmatch('[a-f0-9]{64}',revision),'Untrusted installer release')
    number=r['run_number']
    marker=DEV/'release-number'
    if type(number)!=int or number<=max(165,int(marker.read_text()) if marker.exists() else 0):return
    raw='https://raw.githubusercontent.com/'+INSTALLER+'/'+revision+'/'
    release=json.loads(release_fetch(raw+'agent-release.json'))
    sha=lambda data:hashlib.sha256(data).hexdigest()
    if release['to']==sha(installed):return
    require(release=={'from':sha(installed),'to':release['to'],'until':WINDOW_END}
            and re.fullmatch('[a-f0-9]{64}',release['to']),'Wrong agent predecessor or window')
    require(sha(release_fetch(raw+'.github/workflows/dawn.yml'))==WORKFLOW_HASH,'Workflow changed')
    candidate=release_fetch(raw+'site.py')
    require(sha(candidate)==release['to'] and
            (release['to']+'  site.py') in release_fetch(raw+'SHA256SUMS').decode().splitlines(),
            'Agent checksum mismatch')
    compile(candidate,'site.py','exec')
    # The successor verifies the predecessor again before doing its atomic swap.
    with tempfile.TemporaryDirectory(dir=DEV) as tmp:
        path=Path(tmp)/'site.py'
        write(path,candidate)
        require(window_deadline()==deadline and opt.read_text()==deadline and live.read_bytes()==installed,
                'Window or installed agent changed during download')
        run('/usr/bin/python3','-I',str(path),'--accept-window-release',deadline)
        require(live.read_bytes()==candidate and window_deadline()==deadline,'Agent activation failed')
        write(marker,str(number))
        print('Updated deployment agent',revision,'original expiry',deadline)

def check_window_update():
    try:
        window_update()
    except Exception as error:
        # Temporary release feed errors must not block a verified deployment.
        print('Agent update held:',type(error).__name__,file=sys.stderr,flush=True)

def migration_approval():
    deadline=window_deadline()
    return json.dumps(dict(until=deadline,catalog=MIGRATIONS),sort_keys=True)

def enable_migrations(expected=None):
    require(active() and DEV.resolve()==DEV and DEV.stat().st_uid==os.geteuid()
        and not DEV.stat().st_mode&0o077 and not (DEV/'worker').exists(),
        'Active private API host required')
    approval=migration_approval()
    with (DEV/'agent.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if expected is not None:
            require(window_deadline()==expected,'Original window changed')
        refresh_server()
        require(active() and migration_approval()==approval,'Development window changed')
        write(DEV/'migration-approval.json',approval)
    print('Migration catalog enabled for the existing API timer. Deadline unchanged.')

# The December recovery is a specific receipt recognizer, not retry authority.
# Keep this implementation identical in site.py and monitor.py: the installed
# development agent is standalone and cannot import the diagnostic module.
DRONE_RECOVERY_ORIGINAL_INC_SHA='77dfff636032e87ecf2d42eb0b8e26f3c5f54bb9814ad151f05dbb59a9e16d2a'
CORE_SOURCE_SUCCESSOR='3faa880421cb2d4cd550b40fe57b1d5e9278741ad580f4b4e04d1a2dee3ffef1'
CORE_BROKER_SHA='a11bed220fcbf3dbc0aaa217a9c5afb8cd6c46bf0324df919e67423d0c30fa08'
TRANSITION='api-source-transition-v1'
PROXY_MOUNT_FORMAT='{{range .Mounts}}{{if eq .Destination "/proxy-token"}}{{.Type}}|{{.Source}}|{{.RW}}{{end}}{{end}}'
PROXY_ENV_FORMAT='{{range .Config.Env}}{{if eq (index (split . "=") 0) "DAWN_PROXY_TOKEN_FILE"}}{{println .}}{{end}}{{end}}'
PROXY_CHECK="from pathlib import Path; import os; assert os.environ.get('DAWN_PROXY_TOKEN_FILE')=='/proxy-token'; f=Path('/proxy-token').open('rb'); b=f.read(4097); assert 0<len(b)<=4096 and b.strip() and b.strip().isascii(); print('ok')"
def proxy_mount_verified(read_cmd,cid):
    return (re.fullmatch('[a-f0-9]{64}',cid) is not None and
        read_cmd('docker','inspect','--format',PROXY_MOUNT_FORMAT,cid)=='bind|/var/lib/dawn-api/proxy/broker|false' and
        read_cmd('docker','inspect','--format',PROXY_ENV_FORMAT,cid)=='DAWN_PROXY_TOKEN_FILE=/proxy-token' and
        read_cmd('docker','exec',cid,'python3','-I','-c',PROXY_CHECK)=='ok')

def transition_valid(start,done,old_rev,old_image,receipt_sha,permanent_sha,deadline,earliest,now):
    if type(start) is not dict or type(done) is not dict:return False
    expected=dict(schema='dawn-api-exact-source-transition-v1',predecessor=old_rev,successor=CORE_SOURCE_SUCCESSOR,
                  old_image=old_image,new_image=start.get('new_image'),recovery_done_sha256=receipt_sha,
                  permanent_done_sha256=permanent_sha,deadline=int(deadline),started=start.get('started'))
    return (start==expected and type(start.get('new_image')) is str and re.fullmatch('sha256:[a-f0-9]{64}',start['new_image']) is not None
            and start['new_image']!=old_image and type(start.get('started')) is int
            and type(done.get('verified')) is int and done==dict(start,verified=done['verified'])
            and earliest<=start['started']<=done['verified']<=now and done['verified']<int(deadline))

def core_transition_canon(v):
    return json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()+b'\n'
def core_transition_hash(v):
    return __import__('hashlib').sha256(core_transition_canon(v)).hexdigest()
def core_transition_journal_valid(a,j):
    if type(j) is not dict or set(j)!={'schema','attempt_sha256','old_tag','new_tag','history','old_role_ids'}:return False
    if type(j['old_tag']) is not str or re.fullmatch('dawn-api-local:(?:[a-f0-9]{40}|[a-f0-9]{64}|patch-current|dev-blue|dev-green)',j['old_tag']) is None:return False
    expected_tag='dawn-api-local:dev-green' if j['old_tag']=='dawn-api-local:dev-blue' else 'dawn-api-local:dev-blue'
    h=j['history'];ids=j['old_role_ids']
    hx=lambda v:type(v) is str and re.fullmatch('[a-f0-9]{64}',v) is not None
    return (j['schema']=='dawn-api-core-source-journal-v1' and j['attempt_sha256']==core_transition_hash(a)
        and j['new_tag']==expected_tag and type(h) is dict and set(h)=={'standby','recovery_done_sha256','permanent_done_sha256','workers_config_sha256','authority_sha256'}
        and all(hx(x) for x in h.values()) and h['recovery_done_sha256']==a.get('recovery_done_sha256') and h['permanent_done_sha256']==a.get('permanent_done_sha256')
        and type(ids) is dict and set(ids)=={'public','broker','observer'} and all(hx(x) for x in ids.values()) and len(set(ids.values()))==3)
def core_transition_rollback_valid(a,j,r,rev,img,recovery_sha,permanent_sha,deadline,earliest,now):
    if type(a) is not dict or type(r) is not dict or type(r.get('verified')) is not int:return False
    # The attempt itself has the identical typed predecessor/current anchors;
    # synthesize only a validation-time bound for this shape check, not a receipt.
    if not transition_valid(a,dict(a,verified=a.get('started')),rev,img,recovery_sha,permanent_sha,deadline,earliest,now):return False
    return (core_transition_journal_valid(a,j) and r==dict(schema='dawn-api-core-source-rollback-v1',
        attempt_sha256=core_transition_hash(a),journal_sha256=core_transition_hash(j),verified=r['verified'])
        and a['started']<=r['verified']<=now)

def drone_recovery_status(dev, state, conf, read_cmd, now=None, pilot_backup_root=Path('/var/backups')):
    """Match the exact reviewed recovery and current standby runtime, read-only."""
    import hashlib
    import stat
    old_helper='c19b63bb2fcac6e712f788d6ef256f159261a2af0938e8baf866857cd721ad96'
    new_helper='fa6c07f8d0920cd934b1a3dc902bd30f9c14be832466570a4ced29649e88a6a8'
    rev='faad57c278f20ec43b6c4d97c82221dac96d14a28d14c90cc769ebd6e5f72431'
    review='8355fa44918ec9406370febecb491e46e18dcae23ef523cdfee1cc0dd507f774'
    cutoff='1798250217'
    name='drone-standby-v1'
    def fixed(path,limit=4096,private=False,owners=(0,)):
        fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,'rb') as f:
            before=os.fstat(f.fileno())
            if not (stat.S_ISREG(before.st_mode) and before.st_uid in owners
                    and not before.st_mode&0o022 and (not private or stat.S_IMODE(before.st_mode)==0o600)
                    and 0<before.st_size<=limit):
                raise ValueError('unsafe evidence')
            data=f.read(limit+1)
            after=os.fstat(f.fileno())
            attrs=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns,s.st_uid,s.st_mode)
            if attrs(before)!=attrs(after) or attrs(after)!=attrs(os.stat(path,follow_symlinks=False)) or len(data)!=after.st_size:
                raise ValueError('changed evidence')
            return data
    def snapshot():
        return tuple(fixed(dev/(name+suffix),private=True) for suffix in
                     ('.attempt','.recovery.attempt','.recovery.done'))
    def absent(path):
        return not os.path.lexists(path)
    try:
        # Receipt alone cannot suppress a hold or grant any workload.
        permanent=dev/'drone-permanent-v3.done'
        permanent_attempt=dev/'drone-permanent-v3.attempt'
        successor=os.path.lexists(permanent)
        if os.path.lexists(permanent_attempt) and not successor:return 'permanent_held'
        pilot_attempt=dev/'github-pilot-v1.attempt';pilot_done=dev/'github-pilot-v1.done';pilot=os.path.lexists(pilot_done)
        if os.path.lexists(pilot_attempt) and not pilot:return 'pilot_held'
        if pilot and not successor:return 'pilot_unconfirmed'
        if not (dev/(name+'.recovery.done')).exists():
            return 'recovery_held' if os.path.lexists(dev/(name+'.recovery.attempt')) else 'unconfirmed'
        for directory in (dev,state/'drone-standby'):
            info=os.stat(directory,follow_symlinks=False)
            if not (stat.S_ISDIR(info.st_mode) and info.st_uid==0 and not info.st_mode&0o022):
                return 'recovery_unconfirmed'
        before=snapshot()
        original,start,done=map(json.loads,before)
        oldhash=hashlib.sha256(before[0]).hexdigest()
        archive=dev/(name+'.failed-'+oldhash+'.json')
        if fixed(archive,private=True)!=before[0]:return 'recovery_unconfirmed'
        when=int(time.time() if now is None else now)
        if not (set(original)=={'release','revision','sha256','until','started'} and
                original['release']==name and original['revision']==rev and
                original['sha256']==old_helper and original['until']==cutoff and
                type(original['started']) is int):
            return 'recovery_unconfirmed'
        expected=dict(release=name+'-recovery',revision=rev,review=review,sha256=new_helper,
                      old_attempt_sha256=oldhash,until=cutoff,started=start.get('started'))
        if start!=expected or type(start['started']) is not int:return 'recovery_unconfirmed'
        verified=done.get('verified')
        if not (done==dict(start,verified=verified) and type(verified) is int and
                0<original['started']<=start['started']<=verified<=when and verified<int(cutoff)):
            return 'recovery_unconfirmed'
        if successor:
            next_before=(fixed(permanent_attempt,private=True),fixed(permanent,private=True))
            start2,done2=map(json.loads,next_before)
            expected2=dict(release='drone-permanent-v3',previous=hashlib.sha256(before[2]).hexdigest(),
                           deadline=int(cutoff),started=start2.get('started'))
            if (start2!=expected2 or type(start2.get('started')) is not int
                or done2!=dict(start2,verified=done2.get('verified')) or type(done2.get('verified')) is not int
                or not verified<=start2['started']<=done2['verified']<=when or done2['verified']>=int(cutoff)):
                return 'permanent_unconfirmed'
        if pilot:
            pilot_before=(fixed(pilot_attempt,private=True),fixed(pilot_done,private=True))
            pstart,pdone=map(json.loads,pilot_before)
            backup_path=pstart.get('backup')
            if not (type(backup_path) is str and Path(backup_path).parent==pilot_backup_root and re.fullmatch(r'dawn-github-pilot\.[a-zA-Z0-9]{8}',Path(backup_path).name)
                    and pstart==dict(release='github-pilot-v1',started=pstart.get('started'),deadline=int(cutoff),backup=backup_path,
                      standby_sha256='a1f5e78311cf3f343f8f780ae8f35904701a736805040e3f8e780e1e977e5ca4',client_sha256='4eb254998748b2909d8b783f3c5f7f71dcc508894d58e485e52dd5c4d853ad9a')
                    and type(pstart.get('started')) is int and pdone==dict(pstart,verified=pdone.get('verified'))
                    and type(pdone.get('verified')) is int and done2['verified']<=pstart['started']<=pdone['verified']<=when
                    and pdone['verified']<int(cutoff)):
                return 'pilot_unconfirmed'
            if hashlib.sha256(fixed(Path(backup_path)/'standby.py',65536)).hexdigest()!='501fbdd75f28ae6cd3c0e150639fb5fc8d34969d982f06ef232e16537fc58c71':return 'pilot_unconfirmed'
        # Match the original host and deadline, never extend the window.
        active_revision=fixed(dev/'api-active').decode().strip()
        split=active_revision==CORE_SOURCE_SUCCESSOR
        transition_paths=tuple(dev/(TRANSITION+suffix) for suffix in ('.attempt','.journal','.done','.rolled-back'))
        load_transition=lambda:tuple(fixed(p,16384,private=True) if not absent(p) else None for p in transition_paths)
        split_before=load_transition()
        rolled=active_revision==rev and all(split_before[i] is not None for i in (0,1,3)) and split_before[2] is None
        if split:
            # Preserve exact historical evidence. This review does not authorize
            # any new GitHub scheduler/admin/pilot or migration operation.
            if not successor or pilot or not all(split_before[i] is not None for i in (0,1,2)) or split_before[3] is not None:return 'recovery_unconfirmed'
        elif active_revision!=rev or (any(v is not None for v in split_before) and not rolled):
            return 'recovery_unconfirmed'
        if rolled and (not successor or pilot):return 'recovery_unconfirmed'
        if (fixed(dev/'until').decode().strip()!=cutoff or
                fixed(dev/'release-window').decode().strip()!=cutoff):
            return 'recovery_unconfirmed'
        approval=json.loads(fixed(dev/'migration-approval.json',65536,private=True))
        expected_catalog={
            name:[rev,'migrations/drone-standby-v1.sh',old_helper],
            'history-v1':['876dfefe7dc19aea32c7e56e45e2a8a7551155d9bfc066612e08cb166d93283a',
                          'migrations/history.sh','685851089e658c1ca93bef3525bae164ed6f9a003b95d6138930242d013afb53']}
        if approval!=dict(until=cutoff,catalog=expected_catalog):
            return 'recovery_unconfirmed'
        if not absent(dev.parent/'dawn-patch/api.pending'):return 'recovery_unconfirmed'
        if not absent(dev/(name+'.done')):return 'recovery_unconfirmed'
        if any(not absent(p) for p in (dev/'history-v1.attempt',dev/'policy-v1.attempt',
                                      dev/'api-failed',dev/'mx.request',dev/'worker')):
            return 'recovery_unconfirmed'
        base=state/'drone-standby'
        fp=fixed(base/'active').decode().strip()
        if not re.fullmatch('[a-f0-9]{64}',fp) or fixed(state/'decisions'/fp,owners=(0,32003)).decode().strip()!='approve':
            return 'recovery_unconfirmed'
        original_config=fixed(base/'original.inc',65536)
        if hashlib.sha256(original_config).hexdigest()!=DRONE_RECOVERY_ORIGINAL_INC_SHA:
            return 'recovery_unconfirmed'
        # Reconstruct the one reviewed route transformation from the original include,
        # without storing a device identifier or private configuration in this source.
        src=original_config.decode()
        first=src.index('location = /exchange {')
        last=src.index('\n}',first)+2
        block=src[first:last]
        match='    if ($ssl_client_verify != SUCCESS) { return 403; }'
        dest='http://unix:/var/lib/dawn-api/sockets/broker/http.sock:/exchange'
        if block.count(match)!=1 or block.count(dest)!=1:return 'recovery_unconfirmed'
        extra=block.replace('location = /exchange','location @dawn_drone').replace(dest,'http://unix:/var/lib/dawn-api/sockets/drone-standby/http.sock')
        extra=extra.replace('    proxy_cache off;', '    proxy_cache off;\n    proxy_buffering off;\n    proxy_max_temp_file_size 0;')
        route=match+'\n    error_page 418 = @dawn_drone;\n    if ($ssl_client_s_dn = "CN=dawn-'+fp[:16]+'") { return 418; }'
        reviewed_config=(src[:first]+block.replace(match,route)+src[last:]+'\n'+extra+'\n').encode()
        config=fixed(base/'activated.inc',65536)
        if config!=reviewed_config or config!=fixed(conf/'workers.inc',65536):return 'recovery_unconfirmed'
        image=fixed(base/'image').decode().strip()
        if not re.fullmatch('sha256:[a-f0-9]{64}',image):return 'recovery_unconfirmed'
        core_image=image
        if split or rolled:
            split_start,split_journal=map(json.loads,split_before[:2])
            if not core_transition_journal_valid(split_start,split_journal):return 'recovery_unconfirmed'
            chain_args=(rev,image,hashlib.sha256(before[2]).hexdigest(),hashlib.sha256(next_before[1]).hexdigest(),cutoff,done2['verified'],when)
            if split:
                if not transition_valid(split_start,json.loads(split_before[2]),*chain_args):return 'recovery_unconfirmed'
                core_image=split_start['new_image']
            elif not core_transition_rollback_valid(split_start,split_journal,json.loads(split_before[3]),*chain_args):return 'recovery_unconfirmed'
        core_cmd=('docker','ps','--no-trunc','-q','--filter','label=com.docker.compose.project=dawn-api',
                  '--filter','label=com.docker.compose.service=broker')
        ext_cmd=('docker','ps','--no-trunc','-q','--filter','name=^/dawn-drone-standby$')
        core,extra=read_cmd(*core_cmd),read_cmd(*ext_cmd)
        if not (all(re.fullmatch('[a-f0-9]{64}',v) for v in (core,extra)) and core!=extra):
            return 'recovery_unconfirmed'
        core_inspect=('docker','inspect','--format','{{.Image}} {{.State.Running}} {{.State.Health.Status}} {{.State.StartedAt}}',core)
        ext_inspect=('docker','inspect','--format','{{.Image}} {{.State.Running}} {{.State.StartedAt}}',extra)
        core_before,ext_before=read_cmd(*core_inspect),read_cmd(*ext_inspect)
        if not (re.fullmatch(re.escape(core_image)+' true healthy [0-9T:Z.+-]+',core_before) and
                re.fullmatch(re.escape(image)+' true [0-9T:Z.+-]+',ext_before)):
            return 'recovery_unconfirmed'
        identity_cmd=('docker','inspect','--format','{{range .Config.Env}}{{if eq (index (split . "=") 0) "DRONE_FP"}}{{println .}}{{end}}{{end}}',extra)
        if read_cmd(*identity_cmd)!='DRONE_FP='+fp:return 'recovery_unconfirmed'
        expected_core=dict(zip(('/app/basic.py','/app/broker.py','/app/observe.py','/app/pgstore.py'),
            ('38ee4303065ea43f385773c3b694892ef6a5e2f8a6c85733586d65ab57fa5d87',
             'a612028b018fc057ae91e973f82b62891830524e9f9aa58518fa4745bb0005ff',
             'd3b966ed8d4e323657cd320521d64711c6268b0858b3f40880327f9184bb48dc',
             '38c3f495dfb158fb0da85da0f7ff3d2899f311b141796b2f72ad8297c3d4221e')))
        split_siblings=[]
        if split:
            expected_core['/app/broker.py']=CORE_BROKER_SHA
            if not proxy_mount_verified(read_cmd,core):return 'recovery_unconfirmed'
            for role in ('public','observer'):
                cmd=('docker','ps','--no-trunc','-q','--filter','label=com.docker.compose.project=dawn-api',
                     '--filter','label=com.docker.compose.service='+role)
                cid=read_cmd(*cmd)
                if not re.fullmatch('[a-f0-9]{64}',cid) or cid in (core,extra) or any(row[1]==cid for row in split_siblings):return 'recovery_unconfirmed'
                inspect=('docker','inspect','--format','{{.Image}} {{.State.Running}} {{.State.Health.Status}} {{.State.StartedAt}}',cid)
                status=read_cmd(*inspect)
                if not re.fullmatch(re.escape(core_image)+' true healthy [0-9T:Z.+-]+',status):return 'recovery_unconfirmed'
                if read_cmd('docker','exec',cid,'sha256sum',*expected_core).splitlines()!=[h+'  '+p for p,h in expected_core.items()]:return 'recovery_unconfirmed'
                split_siblings.append((cmd,cid,inspect,status))
        expected_ext={'/dawn-extension/standby.py':'1295d4eed7243f6e630cf4af317d61b4733aaca33e1e6af5d153c9a458c1b4ee',
                      '/dawn-extension/dawn_orders.py':'e2c0fe500601a67d2acf109980195f20184f850b4c14499a9eb7aac5bcba5cfc',
                      '/dawn-extension/release.json':'c7c294e110f343f89dd7573a3a2c6da8ba31bb232474fa366805a2fd6d3f0345'}
        if successor:expected_ext.update({'/dawn-extension/prepare_order.py': 'bfe85a0719228c2e38775de9b9d96bd7433845a84250eaab3fcf9067fed3699c', '/dawn-extension/github-prep.json': 'e65d68d010675ce1285b68f42a900312488d141375df3045d610e700663ffb14', '/dawn-extension/trigger_prepare.py': 'd75f6a3ce33cf7438753c755e26ed75dbe9915d52c085266f7826e55e784cb9f', '/dawn-extension/fleet_control.py': '29b56fc7b57c681c179f29a757ba9983b8089280bc3425006d8440dd8b4ae646', '/dawn-extension/fleet_admin.py': '24224b3cd4aa67a473aeb1c815ae0dd70eb6e50888ea0e6413910bd4d1ff42fd', '/dawn-extension/permanent-prep.json': '19d58f7ba8beae7d874519a68499c867a5afd95705bcbdc84da0f536bc22d84e', '/dawn-extension/fleet-release-v2.json': 'c65956f7fee9f194077177a9b77874a75fcadea3b10d242062b808ae44c118c6', '/dawn-extension/standby.py': '501fbdd75f28ae6cd3c0e150639fb5fc8d34969d982f06ef232e16537fc58c71'})
        if pilot:
            expected_ext.update({'/dawn-extension/standby.py':'a1f5e78311cf3f343f8f780ae8f35904701a736805040e3f8e780e1e977e5ca4',
                                 '/dawn-extension/github_control_client.py':'4eb254998748b2909d8b783f3c5f7f71dcc508894d58e485e52dd5c4d853ad9a'})
            ctl=read_cmd('docker','ps','--no-trunc','-q','--filter','name=^/dawn-github-fleet-control$')
            if not re.fullmatch('[a-f0-9]{64}',ctl) or ctl in (core,extra):return 'pilot_unconfirmed'
            ctl_inspect=('docker','inspect','--format','{{.Image}} {{.State.Running}} {{.State.StartedAt}}',ctl)
            ctl_before=read_cmd(*ctl_inspect)
            if not re.fullmatch(re.escape(image)+' true [0-9T:Z.+-]+',ctl_before):return 'pilot_unconfirmed'
            ctl_hashes={'/issuer/github_controller.py':'364accad4bc10f3e1a0d2baa6d85a27d5c7176089134a5718d1696c51f3edd0f',
                        '/issuer/github_app_issuer.py':'503f0f80937e911d71994c91db72d225ba74110734bf341536ee2258e0463739',
                        '/issuer/github_app_issuer_v2.py':'8b206167144b89fbbc16500a2feaaa6b845007b98b2c438e70b5c90159431083',
                        '/issuer/github_reconcile.py':'99c1bd5c3162126eb22adb3b774a94500cc62323d7a46af5f6bc7181280dc21a',
                        '/issuer/github_onboarding.py':'b698227b3aaa1ad3401d78d873446c5ce037feed773d3c2dea7301d4949f7130',
                        '/issuer/serve_github_control.py':'f178b5ed723aa8d6d6979259e8c590076409659d3a6f17215993298da3aa4ce5'}
            if read_cmd('docker','exec',ctl,'sha256sum',*ctl_hashes).splitlines()!=[h+'  '+p for p,h in ctl_hashes.items()]:return 'pilot_unconfirmed'
        for cid,expected_hashes in ((core,expected_core),(extra,expected_ext)):
            rows=read_cmd('docker','exec',cid,'sha256sum',*expected_hashes).splitlines()
            if rows!=[h+'  '+p for p,h in expected_hashes.items()]:return 'recovery_unconfirmed'
        socket=state/'sockets/drone-standby/http.sock'
        if not socket.is_socket():return 'recovery_unconfirmed'
        # This fixed invalid request exercises only the deny path; no credentials.
        if read_cmd('curl','-qsS','--max-time','5','--unix-socket',str(socket),'-d','{}',
                    '-o','/dev/null','-w','%{http_code}','http://localhost/exchange')!='403':
            return 'recovery_unconfirmed'
        if (snapshot()!=before or fixed(archive,private=True)!=before[0] or
            fixed(dev/'api-active').decode().strip()!=active_revision or fixed(dev/'until').decode().strip()!=cutoff or
            fixed(conf/'workers.inc',65536)!=config or
            json.loads(fixed(dev/'migration-approval.json',65536,private=True))!=approval or
            fixed(dev/'release-window').decode().strip()!=cutoff or
            not absent(dev.parent/'dawn-patch/api.pending') or not absent(dev/(name+'.done')) or
            fixed(base/'active').decode().strip()!=fp or fixed(base/'original.inc',65536)!=original_config or fixed(base/'activated.inc',65536)!=config or
            read_cmd(*identity_cmd)!='DRONE_FP='+fp or
            fixed(state/'decisions'/fp,owners=(0,32003)).decode().strip()!='approve' or
            (read_cmd(*core_cmd),read_cmd(*ext_cmd))!=(core,extra) or
            (read_cmd(*core_inspect),read_cmd(*ext_inspect))!=(core_before,ext_before)):
            return 'recovery_unconfirmed'
        if successor:
            if (fixed(permanent_attempt,private=True),fixed(permanent,private=True))!=next_before:return 'permanent_unconfirmed'
            if pilot and ((fixed(pilot_attempt,private=True),fixed(pilot_done,private=True))!=pilot_before or read_cmd(*ctl_inspect)!=ctl_before):return 'pilot_unconfirmed'
            if split or rolled:
                if load_transition()!=split_before or not proxy_mount_verified(read_cmd,core):return 'recovery_unconfirmed'
            if split:
                for cmd,cid,inspect,status in split_siblings:
                    if read_cmd(*cmd)!=cid or read_cmd(*inspect)!=status:return 'recovery_unconfirmed'
                # This distinct result is observational only; legacy protected
                # grant callers continue to require exact permanent_verified.
                return 'permanent_source_verified'
            return 'permanent_verified'
        return 'recovery_verified'
    except (OSError,ValueError,TypeError,KeyError,AttributeError,sp.SubprocessError):
        return 'recovery_unconfirmed'




GITHUB_PREP_REV='0f444dadeaebf102b2513d4949d54b1def028f8289edc7f85d5b6030fd3b8774'
GITHUB_PREP_MONITOR_REV='fb9eb18774f38f53b14c8c7a92c94ef3b07260500504953eb002bceae0bcb712'
GITHUB_PREP_MONITOR_SHA='f6667289c766772554952e0d9e47b287f8834bd4e657d16520c3b62153234952'
GITHUB_PREP_FILES={
    'prepare_order.py':'bfe85a0719228c2e38775de9b9d96bd7433845a84250eaab3fcf9067fed3699c',
    'github-prep.json':'e65d68d010675ce1285b68f42a900312488d141375df3045d610e700663ffb14',
    'trigger_prepare.py':'d75f6a3ce33cf7438753c755e26ed75dbe9915d52c085266f7826e55e784cb9f',
    'fleet_control.py':'29b56fc7b57c681c179f29a757ba9983b8089280bc3425006d8440dd8b4ae646',
    'fleet_admin.py':'24224b3cd4aa67a473aeb1c815ae0dd70eb6e50888ea0e6413910bd4d1ff42fd',
    'permanent-prep.json':'19d58f7ba8beae7d874519a68499c867a5afd95705bcbdc84da0f536bc22d84e',
    'fleet-release-v2.json':'c65956f7fee9f194077177a9b77874a75fcadea3b10d242062b808ae44c118c6',
    'standby.py':'501fbdd75f28ae6cd3c0e150639fb5fc8d34969d982f06ef232e16537fc58c71',
    'activate-permanent.sh':'fda7def63296d9c1ba7625aeb6839e5ac214ca98e3a2147f4f3d5aef9b5d02ba',
}
def permanent_drone_tick():
    # One reviewed preparation-only successor; not a new general release executor.
    # This runs only on the already opted-in API host under the original window.
    name='drone-permanent-v3'
    if any(os.path.lexists(DEV/(name+s)) for s in ('.attempt','.done','.auto-held')):return
    if not active() or not (DEV/'api').is_file() or (DEV/'worker').exists():return
    if not (DEV/'release-window').is_file() or window_deadline()!=str(WINDOW_END):return
    if (DEV/'release-window').read_text()!=str(WINDOW_END):return
    if (DEV/'api-active').read_text().strip()!='faad57c278f20ec43b6c4d97c82221dac96d14a28d14c90cc769ebd6e5f72431':return
    if (DEV/'dev.py').read_bytes()!=Path(__file__).read_bytes():return
    if any(os.path.lexists(x) for x in (DEV/'api-failed',DEV/'history-v1.attempt',DEV/'policy-v1.attempt',PATCH_PATH.parent/'api.pending')):return
    if drone_recovery_status(DEV,Path('/var/lib/dawn-api'),Path('/etc/dawn-api'),read)!='recovery_verified':return
    # Avoid racing the main deployment lock. The helper takes this lock itself.
    try:
        with (DEV/'agent.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:return
    try:
        with tempfile.TemporaryDirectory(dir=DEV) as tmp:
            d=Path(tmp);checkout=d/'api';payload=d/'broker';payload.mkdir()
            env=dict(os.environ,GIT_SSH_COMMAND=f'ssh -F /dev/null -i {API}/deploy -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile={API}/known_hosts -o GlobalKnownHostsFile=/dev/null -o ConnectTimeout=10')
            try:
                run('git','clone','--quiet','--depth','1','--no-tags','--no-checkout','--single-branch','--branch','review/permanent-drone-agent-dec24',
                    'git@github.com:AngeliqueDawnbringer/dawnbringer-api.git',checkout,env=env,timeout=60)
            except sp.SubprocessError:
                print('Permanent drone package temporarily unavailable; no activation attempted',flush=True)
                return
            git=('git','--no-replace-objects','-C',checkout)
            require(read(*git,'rev-parse','HEAD')==GITHUB_PREP_REV,'Reviewed preparation branch changed')
            for filename,checksum in GITHUB_PREP_FILES.items():
                data=sp.check_output([*git,'cat-file','blob',GITHUB_PREP_REV+':migrations/drone-permanent-v3/broker/'+filename],timeout=10)
                require(hashlib.sha256(data).hexdigest()==checksum,'Preparation package hash mismatch')
                write(payload/filename,data)
            try:
                monitor=release_fetch('https://raw.githubusercontent.com/'+INSTALLER+'/'+GITHUB_PREP_MONITOR_REV+'/monitor.py')
            except sp.SubprocessError:
                print('Reviewed monitor temporarily unavailable; no activation attempted',flush=True)
                return
            require(hashlib.sha256(monitor).hexdigest()==GITHUB_PREP_MONITOR_SHA,'Reviewed monitor hash mismatch')
            write(d/'monitor.py',monitor)
            require(window_deadline()==str(WINDOW_END) and (DEV/'release-window').read_text()==str(WINDOW_END),'Original window changed')
            result=sp.run(['bash',payload/'activate-permanent.sh','--approve-permanent',d/'monitor.py'],
                          capture_output=True,text=True,timeout=150)
            if result.returncode!=0 and 'Deployment agent busy; try when idle' in result.stderr:return
            require(result.returncode==0,'Permanent successor did not finish')
            require((DEV/(name+'.done')).is_file(),'Preparation activation receipt missing')
            print('Reviewed permanent drone successor activated; no job grants',flush=True)
    except (RuntimeError,ValueError,OSError,sp.SubprocessError) as error:
        # A started helper always retains its independent attempt. For a failed
        # preflight, hold this candidate rather than looping a failed rollout.
        if not (DEV/(name+'.attempt')).exists() and not (DEV/(name+'.done')).exists():
            write(DEV/(name+'.auto-held'),json.dumps(dict(time=int(time.time()),review=GITHUB_PREP_REV,reason=type(error).__name__)))
        print('Permanent drone activation held:',type(error).__name__,file=sys.stderr,flush=True)

def migration_tick(request=MIGRATION_REQUEST):
    drone=request==DRONE_REQUEST
    require(drone or request==MIGRATION_REQUEST,'Unknown catalog request')
    if drone:
        opt=DEV/'release-window'
        if (DEV/'worker').exists() or (DEV/'history-v1.attempt').exists():return
        if not active() or not opt.is_file() or opt.read_text()!=window_deadline():return
    approval_file=DEV/'migration-approval.json'
    if not active() or not approval_file.is_file():return
    with (DEV/'agent.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        approval=migration_approval()
        if approval_file.read_text()!=approval or not active():return
        if any((DEV/k).exists() for k in ('mx.request','policy-v1.attempt','api-failed')):return
        if (PATCH_PATH.parent/'api.pending').exists():return
        rev=(DEV/'api-active').read_text().strip()
        require(re.fullmatch('[a-f0-9]{64}',rev),'Unexpected API revision')
        git=['git','--no-replace-objects','-C',API/'current']
        if not read(*git,'ls-tree',rev,'--',request):return
        obj=rev+':'+request
        require(0<int(read(*git,'cat-file','-s',obj))<=64,'Invalid migration request size')
        data=sp.check_output([*git,'cat-file','blob',obj])
        name=next((k for k in MIGRATIONS if data==(k+'\n').encode()),None)
        require(name==('drone-standby-v1' if drone else 'history-v1'),'Migration outside installed catalog')
        base,helper,digest=MIGRATIONS[name]
        done=DEV/(name+'.done')
        attempt=DEV/(name+'.attempt')
        if done.exists():
            receipt=json.loads(done.read_text())
            # The previous helper used the same SQL. Its completed receipt can
            # suppress replay only. Never accept its bytes for a new migration.
            previous=(name=='history-v1' and receipt.get('sha256')=='625dbba40a2eb860e1dc03d29c5a84caf58869dd741d4a1d2d76e44bffdcb3da'
                      and receipt.get('release')==name and type(receipt.get('verified')) is int
                      and 0<receipt['verified']<=WINDOW_END)
            require(receipt.get('sha256')==digest or previous,'Migration receipt mismatch')
            return
        if attempt.exists():
            if drone and drone_recovery_status(DEV,Path('/var/lib/dawn-api'),Path('/etc/dawn-api'),read) in ('recovery_verified','permanent_verified'):
                print('Reviewed drone recovery/successor verified; original attempt retained',flush=True)
                return
            print('Migration held for review',name,flush=True)
            return
        run(*git,'merge-base','--is-ancestor',base,rev)
        require(not read(*git,'diff','--name-only',base,rev,'--',*API_FILES,helper,'debian/'),
                'Migration runtime or helper changed')
        blob=sp.check_output([*git,'cat-file','blob',base+':'+helper])
        require(hashlib.sha256(blob).hexdigest()==digest,'Migration helper checksum mismatch')
        deadline=json.loads(approval)['until']
        require(active() and migration_approval()==approval and approval_file.read_text()==approval
                and (DEV/'api-active').read_text().strip()==rev,'Deployment changed')
        if drone:
            require(opt.read_text()==deadline and not (DEV/'history-v1.attempt').exists(),
                    'Broker activation held')
        receipt=dict(release=name,revision=rev,sha256=digest,until=deadline,started=int(time.time()))
        with tempfile.TemporaryDirectory(dir=DEV) as tmp:
            path=Path(tmp)/'verified.sh'
            write(path,blob)
            write(attempt,json.dumps(receipt,sort_keys=True))
            print('Starting catalog activation',name,rev,flush=True)
            run('/bin/bash',str(path),'enable',deadline,rev)
            receipt['verified']=int(time.time())
            write(attempt,json.dumps(receipt,sort_keys=True))
            os.replace(attempt,done)
            print('Catalog activation verified',name,rev,flush=True)

def draft_bytes(git,rev,name,limit):
    obj=rev+':review/'+name
    require(0<int(read(*git,'cat-file','-s',obj))<=limit,'Draft size limit')
    return sp.check_output([*git,'cat-file','blob',obj])

def draft_tick():
    # Only read a fixed data path. Keep all versions outside public and publisher mounts.
    if not active() or not (DEV/'agent.json').exists() or (DEV/'agent.json').read_text()!=manifest():return
    rev=(DEV/'api-active').read_text().strip()
    require(re.fullmatch('[a-f0-9]{64}',rev),'Unexpected draft revision')
    marker=DEV/'draft-checked'
    if marker.exists() and marker.read_text()==rev:return
    git=['git','-C',API/'current']
    if read(*git,'ls-tree',rev,'--','review/draft.json'):
        raw=draft_bytes(git,rev,'draft.json',262144)
        data=json.loads(raw)
        require(isinstance(data,dict) and set(data)=={'id','expected','title','markdown','image_sha256'}
            and all(type(data[k]) is int and 0<data[k]<10**9 for k in ('id','expected'))
            and all(isinstance(data[k],str) and data[k].strip() for k in ('title','markdown'))
            and len(data['title'])<=240,'Invalid draft')
        image=b''
        if data['image_sha256'] is not None:
            image=draft_bytes(git,rev,'cover.webp',2097152)
            require(image[:4]==b'RIFF' and image[8:12]==b'WEBP' and
                    hashlib.sha256(image).hexdigest()==data['image_sha256'],'Draft image mismatch')
        inbox=DEV/'review'
        dest=inbox/hashlib.sha256(raw).hexdigest()
        if not dest.exists():
            inbox.mkdir(mode=0o700,exist_ok=True)
            require(len(list(inbox.iterdir()))<64,'Private draft queue full')
            with tempfile.TemporaryDirectory(dir=inbox) as tmp:
                write(Path(tmp)/'draft.json',json.dumps(dict(data,state='needs-review',revision=rev)))
                if image:write(Path(tmp)/'cover.webp',image)
                require(active(),'Window closed')
                os.rename(tmp,dest)
            print('Private review queued',rev)
    write(marker,rev)

def standby_online(base):
    try:
        fp=(base/'active').read_text().strip()
        if not re.fullmatch('[a-f0-9]{64}',fp):return False
        root=base/'orders'/fp.upper()
        if (root/'hold').exists() or (root/'retired').exists():return False
        if not all((root/k).is_file() for k in ('last-unlock','last-bundle')):return False
        now=time.time()
        if not all(0<=now-(root/k).stat().st_mtime<45 for k in ('last-node','last-site','receipt')):return False
        data=json.loads((root/'receipt').read_bytes())
        return isinstance(data,dict) and data.get('status')=='ok'
    except (OSError,ValueError):
        return False

def agent_status():
    for name in ('api-active','api-failed','until'):
        path=DEV/name
        if path.is_file():print(name,path.read_text().strip())
    print('GET-only cache baseline',REV==CACHE_REV,'release opt-in',(DEV/'release-window').is_file())
    print('Window','active' if active() else 'closed')
    ready=active() and (DEV/'agent.json').exists() and (DEV/'agent.json').read_text()==manifest()
    status='waiting' if ready else 'inactive'
    if (DEV/'policy-v1.attempt').exists():status='in progress or held, check journal'
    elif (DEV/'policy-v1.done').exists():status='verified at activation'
    print('Policy v1',status)
    print('Migration approval', (DEV/'migration-approval.json').is_file())
    recovery=None
    for name in MIGRATIONS:
        if name=='drone-standby-v1' and any(os.path.lexists(DEV/(name+s)) for s in ('.recovery.done','.recovery.attempt')):
            recovery=drone_recovery_status(DEV,Path('/var/lib/dawn-api'),Path('/etc/dawn-api'),read)
            print(name,recovery)
        else:
            print(name,'held or running' if (DEV/(name+'.attempt')).exists() else
                  'activation verified' if (DEV/(name+'.done')).exists() else 'no receipt')
    if (DEV/'drone-standby-v1.done').is_file() or recovery is not None:
        receipt_valid=(DEV/'drone-standby-v1.done').is_file() if recovery is None else recovery in ('recovery_verified','permanent_verified','permanent_source_verified')
        print('Drone standby','online' if receipt_valid and standby_online(Path('/var/lib/dawn-api/drone-standby')) else 'unconfirmed')
    prep='drone1-github-image-prep-v1'
    prep_status='not approved'
    if any((DEV/(prep+s)).is_file() for s in ('.held','.attempt')):prep_status='held or pending'
    if (DEV/(prep+'.done')).is_file():
        try:prep_status='approved' if json.loads((DEV/(prep+'.done')).read_text())['expires']>time.time() else 'approval expired'
        except (OSError,ValueError,TypeError,KeyError):prep_status='unconfirmed'
    print('Drone1 GitHub image preparation',prep_status)
    admin='github-admin-v1'
    admin_state='activation verified' if (DEV/(admin+'.done')).is_file() or (DEV/(admin+'.recovery.done')).is_file() else 'held or pending' if any((DEV/(admin+s)).is_file() for s in ('.attempt','.auto-held','.recovery.attempt','.recovery.auto-held')) else 'not active'
    if (DEV/(admin+'.recovery.failed')).is_file():
        stage=(DEV/(admin+'.recovery.failed')).read_text().strip()
        if stage in ('container','private-denial','private-status','nginx-config','nginx-reload','https-protection'):admin_state='held at '+stage
    print('Private GitHub authorization page',admin_state)
    form='github-admin-form-v2'
    print('GitHub browser form policy','activation verified' if (DEV/(form+'.done')).is_file() else 'held or pending' if any((DEV/(form+s)).is_file() for s in ('.attempt','.failed','.auto-held')) else 'not active')
    pilot='github-pilot-v1'
    print('GitHub capacity pilot','activation verified' if (DEV/(pilot+'.done')).is_file() and recovery=='permanent_verified' else 'held or pending' if any((DEV/(pilot+s)).is_file() for s in ('.attempt','.auto-held','.done')) else 'awaiting verified owner App installation')
    print('Private drafts',len(list((DEV/'review').glob('*/draft.json'))))
    saved=DEV/'service-map-active'
    print('Saved Service Map',saved.read_text().strip() if saved.is_file() else 'not verified')

SERVICE_MAP_API_REV='ffa4ebd6a26b6e6b2a83f68ff0978d02b69c49f9db7855135bb8eaaf2c8ea21b'
SERVICE_MAP_SOURCE='d779b745e61754142a61'
SERVICE_MAP_DOMAIN='dawnbringer.net'
SERVICE_MAP_FEATURES='addresses,dnssec,nameservers,rdap,tlsa'
SERVICE_MAP_FIELDS=('addresses','nameservers','tlsa','registrar','expires','dnssec')

def enable_service_map():
    """Extend the existing Dawnbringer approval and publish its passive DNS facts."""
    with open('/run/dawn-api-bootstrap.lock','w') as boot, open('/run/dawn-api-admin.lock','w') as admin:
        for lock in (boot,admin):fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        require(active(),'Development window closed')
        require(not (PATCH_PATH.parent/'api.pending').exists(),'Pending API patch recovery')
        src=(API/'current').resolve(strict=True)
        require(src.parent==API/'releases' and (API/'.managed').is_file(),
                'Managed API required')
        rev=(DEV/'api-active').read_text().strip()
        require(rev==SERVICE_MAP_API_REV,'Service Map activation requires the reviewed API release')
        os.environ.update(STATE='/var/lib/dawn-api',
                          WEB_GID=Path('/etc/dawn-api/web-gid').read_text().strip(),
                          DAWN_REV=rev)
        dc=['docker','compose','--env-file','/dev/null','-p','dawn-api','-f',src/'debian/compose.yaml','--profile','signed']
        running=[]
        allowed={'dawn-api-local:'+tag for tag in (rev,'dev-blue','dev-green','patch-current')}
        for service in ('public','broker','observer'):
            cid=read(*dc,'ps','-q',service)
            require(re.fullmatch('[0-9a-f]{12,64}',cid or ''),service+' is not running')
            name,image,state=read('docker','inspect','-f','{{.Config.Image}} {{.Image}} {{.State.Running}}',cid).split()
            require(name in allowed and re.fullmatch('sha256:[a-f0-9]{64}',image) and state=='true',
                    service+' does not match a managed running image')
            running.append((name,image))
        require(len(set(running))==1,'Mixed API release; review deployment before activation')
        name,image=running[0]
        require(read('docker','image','inspect','-f','{{.Id}}',name)==image,
                'Managed API tag no longer matches the running image')
        local=json.loads(read('curl','-qfsS','--max-time','10','--unix-socket',
            '/var/lib/dawn-api/sockets/public/http.sock','http://localhost/v1/basic/amp/status'))
        status=json.loads(read('curl','-qfsS','--max-time','15',
            'https://api.dawnbringer.net/v1/basic/amp/status?proof='+str(time.time_ns())))
        require(local.get('source_id')==status.get('source_id')==SERVICE_MAP_SOURCE,
                'Local and public API sources must match the reviewed release')
        require(active(),'Development window closed during preflight')
        observer=[*dc,'exec','-T','observer','python3','-I','observe.py']
        run(*observer,'extend',SERVICE_MAP_DOMAIN,SERVICE_MAP_FEATURES)
        observed=json.loads(read(*observer,'run',SERVICE_MAP_DOMAIN).splitlines()[-1])
        require(all(isinstance(observed.get(key),str) and observed[key] for key in SERVICE_MAP_FIELDS),
                'Passive observation did not return every approved field')
        proof=json.loads(read('curl','-qfsS','--max-time','15',
            'https://api.dawnbringer.net/v1/basic/amp/reports/'+SERVICE_MAP_DOMAIN+'?proof='+str(time.time_ns())))
        item=proof.get('items',[{}])[0]
        published={field.get('label'):field.get('latest') for field in item.get('fields',[])}
        require(all(published.get(label) for label in
                    ('Web addresses','Nameservers','TLSA','Registrar','Expiry','DNSSEC')),
                'Public report did not expose every approved field')
        write(DEV/'service-map-active',json.dumps(dict(api=rev,source=SERVICE_MAP_SOURCE,image=image,
              checked=int(time.time())),sort_keys=True)+'\n')
    print('Service Map observations verified for',SERVICE_MAP_DOMAIN,'. Timer deadlines unchanged.')

FPM_REV='f01bcac289bb8c4f6815af16aace20814d292aa3'
# SHA256SUMS at install-scripts 159b14f2eb991dacd9bd97c21f11db64c64f44d1ac1cfccfb8e708f079ac827d
EARLY_PATCH='e4b1eb588911d2ccaa9e19fc26c5df3933b9d4545ab1959ec6d1ff4ade285a56'
OLD_PATCH='35d8e7a8b65c63aa51f37f80b6515c91217833a55a1497a1b388b4cdf4dcb070'
APPROVED_DEV=(ORIGINAL_DEV,'00d3a55035cfeaafbe3e54198c24478fe4d658f93124cd525a7f13db8636b414','726423d3ad583627304d745dbc91bf1330891e492e0138e3897933b34a09f116','4b130733dc5c34f3638e40afe08a38cb1fb36d16d2f93b4443f99f3900f25497','7100c94a45b63f89e9d8d0d36cf111d69241d2452ad6873069a2facac1a0280e','282cd8c8c55581659a9300de98296585f097ba690c572f16b2a4672b238f023a','36929eb158d0333ac3fa6a75bf56540cb7935fef3fb90b440aad16c9b8bd84bc')

def verify_installed_patcher(digest):
    require(digest in (EARLY_PATCH,OLD_PATCH,SINGLE_SLOT_PATCH,PATCH_SHA),'Review installed patcher')

def switch_fpm():
    """Explicit, pinned staging migration. No database or timer changes."""
    global REV,SRC
    import contextlib
    os.environ.update(WEB_STATE=str(STATE),WEB_PORT='18081',WEB_ORIGIN='https://'+HOST,
                      COMPOSE_PROJECT_NAME='dawn-web',COMPOSE_DISABLE_ENV_FILE='1')
    with contextlib.ExitStack() as stack:
        for name in ('dawn-patch','dawn-new'):
            lock=stack.enter_context(open('/run/'+name+'.lock','a'))
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        marker=BASE/'website-revision'
        active_file=BASE/'staging-active'
        live=DEV/'dev.py'
        last=PATCH_PATH.parent/'web.last'
        require(all(p.is_file() and p.resolve()==p and p.stat().st_uid==os.geteuid() for p in
                    (BASE/'.managed',BASE/'ready',STATE/'.initialized',KEY,marker)),
                'Existing managed staging install required')
        require(not (PATCH_PATH.parent/'web.pending').exists(),'Pending patch recovery')
        if marker.read_text().strip()==FPM_REV:
            check()
            return
        require(marker.read_text().strip()==REV and SRC.is_dir(),'Check staging baseline')
        old=SRC
        prior=active_file.read_text().strip() if active_file.exists() else REV
        require(re.fullmatch('[a-f0-9]{40}',prior),'Invalid staging marker')
        managed=(marker,active_file,live,PATCH_PATH,last)
        for p in managed:
            require(p.resolve()==p and (not p.exists() or (p.is_file() and
                    p.stat().st_uid==os.geteuid() and not p.stat().st_mode&0o022)), 'Unsafe migration path')
        snapshot={p:p.read_bytes() if p.exists() else None for p in managed}
        if live.exists():
            require(live.resolve()==live and live.stat().st_uid==0 and not live.stat().st_mode&0o022,
                    'Unsafe development updater')
            require(hashlib.sha256(snapshot[live]).hexdigest() in APPROVED_DEV,'Review installed development updater')
        if PATCH_PATH.exists():
            require(not (PATCH_PATH.parent/'api.pending').exists(),'Pending API patch recovery')
            verify_installed_patcher(hashlib.sha256(snapshot[PATCH_PATH]).hexdigest())
            replacement=pinned('patch.py',PATCH_SHA,PATCH_REV)
        development_space()
        REV=FPM_REV
        SRC=BASE/REV
        checkout()
        run('git','-C',SRC,'merge-base','--is-ancestor',prior,REV)
        def dc(root,*args):
            return ['docker','compose','--env-file','/dev/null','-f',root/'stack/compose.yaml',*args]
        def inspect(root,service):
            cid=read(*dc(root,'ps','-q',service))
            require(re.fullmatch('[0-9a-f]{12,64}',cid),'Expected running '+service)
            return read('docker','inspect','-f','{{.Image}}',cid)
        services=('website','publisher','cache')
        before={k:inspect(old,k) for k in services}
        require(read(*dc(old,'port','cache','8080'))=='127.0.0.1:18081','Unexpected host binding')
        check()
        save=BASE/('before-fpm-'+str(time.time_ns()))
        save.mkdir(mode=0o700)
        for path,data in snapshot.items():
            if data is not None:write(save/path.name,data)
        write(save/'images.json',json.dumps(before))
        print('Rollback files:',save,flush=True)
        for k,image in before.items():
            run('docker','tag',image,'dawn-web-'+k+':'+save.name)
        # Keep the actual cache image, including any previously applied OS patches.
        override=save/'cache.json'
        write(override,json.dumps({'services':{'cache':{'image':'dawn-patch-cache:active'}}}))
        def start(root):
            run(*dc(root,'-f',override,'up','-d','--wait','--wait-timeout','100','--no-build',
                    '--no-deps','--pull','never','--force-recreate',*services))
            check()
            require(read(*dc(root,'exec','-T','publisher','curl','-qsS','--max-time','5',
                             '-o','/dev/null','-w','%{http_code}','http://127.0.0.1:8080/v1/settings'))=='401',
                    'Publisher authentication check failed')
        switched=False
        try:
            run(*dc(SRC,'build','--pull','website','publisher'))
            website_preflight(before['website'],read('docker','image','inspect','-f','{{.Id}}','dawn-web-website'))
            require(all(inspect(old,k)==before[k] for k in services),'Running release changed')
            require(all((p.read_bytes() if p.exists() else None)==data for p,data in snapshot.items()),
                    'Installer state changed during build')
            development_space()
            run('docker','tag',before['cache'],'dawn-patch-cache:active')
            switched=True
            start(SRC)
            if PATCH_PATH.exists():write(PATCH_PATH,replacement,0o700)
            if live.exists():write(live,Path(__file__).read_bytes(),0o700)
            last.unlink(missing_ok=True)
            write(active_file,REV+'\n')
            write(marker,REV+'\n')
        except BaseException:
            for k in ('website','publisher'):run('docker','tag',before[k],'dawn-web-'+k)
            if switched:
                for p,data in snapshot.items():
                    if data is None:p.unlink(missing_ok=True)
                    else:write(p,data,0o700 if p in (live,PATCH_PATH) else 0o600)
                start(old)
            raise
        print('PHP-FPM staging checks passed. Database and timer deadlines unchanged.')

# Exact server-only December receiver bootstrap. This embeds no runtime
# deployment adapter, executable download, broker-issued release or timer.
CORE_PREVIOUS='70262bc7c85fe88dbf97824cf6ff411ebd7be430984674dfc89c150027380275'
CORE_DIAGNOSTIC_PREVIOUS='66c024619c427d050975590d34b554a7295084acfe4d9313a7655b8284343df6'
CORE_SOURCE_PREVIOUS='4be4370ba5ef0a32dd89cc9d65568d1f2e3635b02122a5318a89416c0f4cc45e'
CORE_BLUE_PREVIOUS='1b0dddf13647a48bf4aa91490a8c088293c6041c033f0b249d819d4378d666a4'
CORE_FIFTH_PREVIOUS='6eb29211b65436883abb679e84e173988999cf45ccb5e6b3fc4936e9315c8112'
CORE_SIXTH_PREVIOUS='05978c044eb041a6881f130c9cb1025a8defbcd2f506251cc6f34443946b9c21'
CORE_SEVENTH_PREVIOUS='a9f5d687d85bedd4f108b0b452272446df39330988a5b35b1aed74f278a60b2d'
CORE_EIGHTH_PREVIOUS='d32b5ebb3cfa187a922227c1172f4cdc56698a655406aa9f857534edc3a6bee1'
CORE_SCHEMA='dawn-core-release-v1'
CORE_ROLES=('website','api','broker')
CORE_DEPLOY_ALLOWED=False
CORE_RELEASE_TARGETS={'website':frozenset(('website','cache','publisher')),'api':frozenset(('public','observer')),'broker':frozenset(('broker',))}
CORE_ENV={'PATH':'/usr/sbin:/usr/bin:/sbin:/bin','HOME':'/root','LC_ALL':'C',
          'DOCKER_HOST':'unix:///var/run/docker.sock','COMPOSE_DISABLE_ENV_FILE':'1'}
CORE_PROJECTS={'website':'dawn-web','api':'dawn-api','broker':'dawn-api'}
CORE_SERVICES={'website':('website','cache','publisher','db-web'),
               'api':('public','observer'),'broker':('broker','intake','review','issuer','notify')}
CORE_DGST=re.compile(r'[a-f0-9]{64}\Z')
CORE_IMAGE=re.compile(r'sha256:[a-f0-9]{64}\Z')
CORE_REV=re.compile(r'(?:[a-f0-9]{40}|[a-f0-9]{64})\Z')

def core_hash(v):return hashlib.sha256(v).hexdigest()
def core_encode(v):return json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=True).encode()
def core_hex(v):return type(v) is str and bool(CORE_DGST.fullmatch(v))
def core_exact(v,keys):return type(v) is dict and set(v)==set(keys)
def core_num(v):return type(v) is int and 0<v<2**53
def core_json(raw):
    def pairs(xs):
        d={}
        for k,v in xs:
            require(k not in d,'Duplicate core receipt key')
            d[k]=v
        return d
    require(type(raw) is bytes and 0<len(raw)<=65536,'Core receipt size')
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=lambda _:(require(False,'Non-JSON value')))
def core_fixed(path,limit=65536,mode=None):
    import stat
    require(path.resolve(strict=True)==path,'Unsafe fixed core path')
    with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:
        a=os.fstat(f.fileno())
        require(stat.S_ISREG(a.st_mode) and a.st_uid==0 and a.st_nlink==1 and not a.st_mode&0o022
                and (mode is None or stat.S_IMODE(a.st_mode)==mode) and 0<a.st_size<=limit,'Unsafe core file')
        raw=f.read(limit+1);b=os.fstat(f.fileno())
    attrs=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns,s.st_mode,s.st_uid)
    require(len(raw)==a.st_size and attrs(a)==attrs(b)==attrs(path.stat(follow_symlinks=False)),'Core file changed')
    return raw
def core_dir(path,mode=0o700,create=False):
    import stat
    if create and not os.path.lexists(path):path.mkdir(mode=mode)
    st=path.stat(follow_symlinks=False)
    require(path.resolve(strict=True)==path and stat.S_ISDIR(st.st_mode) and st.st_uid==0
            and stat.S_IMODE(st.st_mode)==mode,'Unsafe core receipt directory')
    return path
def core_write(path,raw,mode=0o600):
    # Atomic, fsync both file and directory. Caller holds fixed locks.
    fd,tmp=tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchmod(f.fileno(),mode);f.write(raw);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
        d=os.open(path.parent,os.O_DIRECTORY)
        try:os.fsync(d)
        finally:os.close(d)
    finally:
        if os.path.lexists(tmp):os.unlink(tmp)
def core_deadline():
    raw=core_fixed(DEV/'until',32,0o600).decode().strip()
    require(re.fullmatch(r'[0-9]{10}',raw) and int(time.time())<int(raw)<=WINDOW_END,'Original core deadline closed or changed')
    return int(raw)
def core_local_roles():
    # Server-only role markers; website host does not need API/Broker online.
    core_dir(DEV)
    require(not os.path.lexists(DEV/'worker'),'Core receiver is server only')
    roles=[]
    if os.path.lexists(DEV/'site'):
        require(core_fixed(DEV/'site',32,0o600).strip()==b'enabled','Unexpected website marker')
        roles.append('website')
    if os.path.lexists(DEV/'api'):
        require(core_fixed(DEV/'api',32,0o600).strip()==b'enabled','Unexpected API marker')
        roles+=['api','broker'] # Separate release purposes; legacy host marker only.
    require(roles,'No existing managed core roles')
    return tuple(roles)
def core_bootstrap_feed(candidate,installed,deadline,fetch=None,current_number=165,predecessor=None):
    """Independently verify the exact current trusted installer run and bytes.
    No generic URL, release command, supplied path or code except the existing
    window's fixed site.py successor. The input is the running successor bytes.
    """
    fetch=fetch or release_fetch
    predecessor=CORE_PREVIOUS if predecessor is None else predecessor
    require(predecessor in (CORE_PREVIOUS,CORE_DIAGNOSTIC_PREVIOUS,CORE_SOURCE_PREVIOUS,CORE_BLUE_PREVIOUS,CORE_FIFTH_PREVIOUS,CORE_SIXTH_PREVIOUS,CORE_SEVENTH_PREVIOUS,CORE_EIGHTH_PREVIOUS),'Unreviewed predecessor')
    response=json.loads(fetch('https://api.github.com/repos/'+INSTALLER+
        '/actions/workflows/462593177/runs?branch=main&event=push&per_page=1'))
    runs=response['workflow_runs'];require(type(runs) is list and len(runs)==1,'No exact trusted installer run')
    r=runs[0]
    require(r['status']=='completed' and r['conclusion']=='success' and r['workflow_id']==462593177
        and r['path']=='.github/workflows/dawn.yml' and r['head_branch']=='main' and r['event']=='push'
        and r['actor']['id']==7858578 and r['repository']['id']==1505700211
        and r['head_repository']['id']==1505700211 and core_hex(r['head_sha'])
        and core_num(r['run_number']) and r['run_number']>max(165,current_number),'Untrusted core bootstrap run')
    raw='https://raw.githubusercontent.com/'+INSTALLER+'/'+r['head_sha']+'/'
    release=core_json(fetch(raw+'agent-release.json'))
    require(core_hash(installed)==predecessor and release=={'from':predecessor,'to':core_hash(candidate),'until':WINDOW_END}
            and 0<deadline<=WINDOW_END,'Exact core bootstrap predecessor/window required')
    require(core_hash(fetch(raw+'.github/workflows/dawn.yml'))==WORKFLOW_HASH,'Trusted installer workflow changed')
    require(fetch(raw+'site.py')==candidate and core_hash(candidate)+'  site.py' in fetch(raw+'SHA256SUMS').decode().splitlines(),
            'Core bootstrap checksum/source mismatch')
    compile(candidate,'site.py','exec')
    return dict(revision=r['head_sha'],run_number=r['run_number'],predecessor_sha256=predecessor,
                receiver_sha256=core_hash(candidate),deadline=deadline)

def core_bootstrap(expected=None,*,manual=False,fetch=None):
    """Existing window auto acceptance or one explicit website-only invocation.
    No creation/extension of release-window, migration approval or any timer.
    """
    require(os.geteuid()==0,'Core bootstrap requires root')
    roles=core_local_roles();deadline=core_deadline()
    if not manual:
        require(expected==str(deadline) and core_fixed(DEV/'release-window',32,0o600).decode().strip()==expected,
                'Existing automatic window approval required')
    elif os.path.lexists(DEV/'release-window'):
        require(core_fixed(DEV/'release-window',32,0o600).decode().strip()==str(deadline),'Original approval mismatch')
    require(not any(os.path.lexists(PATCH_PATH.parent/(r+'.pending')) for r in ('web','api')),'Interrupted runtime switch held')
    live=DEV/'dev.py';candidate=core_fixed(Path(__file__).resolve(),262144)
    import contextlib
    with contextlib.ExitStack() as locks:
        locks.enter_context(core_lock(DEV/'agent.lock'))
        for name in ('dawn-patch',*(('dawn-new',) if 'website' in roles else ()),
                     *(('dawn-api-bootstrap','dawn-api-admin') if 'api' in roles else ())):
            locks.enter_context(core_lock(Path('/run')/(name+'.lock')))
        installed=core_fixed(live,262144,0o700)
        root=DEV/'core-receiver'
        pre=root/'bootstrap.previous';pending=root/'bootstrap.pending';done=root/'bootstrap.json'
        if installed==candidate:
            core_dir(root)
            # Recover exact crash after atomic swap without overwriting prior
            # evidence or re-fetching/arming anything.
            p=core_json(core_fixed(done if done.exists() else pending,4096,0o600))
            require(core_exact(p,('revision','run_number','predecessor_sha256','receiver_sha256','deadline'))
                and p['predecessor_sha256']==CORE_PREVIOUS and p['receiver_sha256']==core_hash(candidate)
                and p['deadline']==deadline and core_hash(core_fixed(pre,262144,0o600))==CORE_PREVIOUS,
                'Unknown installed receiver receipt')
            if not done.exists():core_write(done,core_encode(p)+b'\n')
            if pending.exists():
                require(core_json(core_fixed(pending,4096,0o600))==p,'Unknown receiver pending')
                pending.unlink()
            return p
        require(core_hash(installed)==CORE_PREVIOUS and not done.exists(),'Exact running predecessor not verified')
        marker=DEV/'release-number'
        number=int(core_fixed(marker,32,0o600)) if marker.exists() else 165
        p=core_bootstrap_feed(candidate,installed,deadline,fetch,number)
        core_dir(root,create=True)
        if pre.exists():require(core_fixed(pre,262144,0o600)==installed,'Preserved predecessor changed')
        else:core_write(pre,installed)
        if pending.exists():require(core_json(core_fixed(pending,4096,0o600))==p,'Unknown interrupted receiver bootstrap')
        else:core_write(pending,core_encode(p)+b'\n')
        require(core_deadline()==deadline and core_local_roles()==roles and core_fixed(live,262144,0o700)==installed
                and not any(os.path.lexists(PATCH_PATH.parent/(r+'.pending')) for r in ('web','api')),
                'Original core host/window changed')
        if not manual:require(core_fixed(DEV/'release-window',32,0o600).decode().strip()==expected,'Original approval changed')
        core_write(live,candidate,0o700)
        require(core_fixed(live,262144,0o700)==candidate and core_deadline()==deadline,'Core bootstrap swap verification failed')
        core_write(done,core_encode(p)+b'\n');pending.unlink()
        # The old automatic caller owns its existing release-number marker.
        # Explicit one-time bootstrap records the same verified run itself.
        if manual:core_write(marker,str(p['run_number']).encode())
        return p

def core_lock(path):
    import contextlib,stat
    @contextlib.contextmanager
    def held():
        fd=os.open(path,os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
        try:
            s=os.fstat(fd);require(stat.S_ISREG(s.st_mode) and s.st_uid==0 and s.st_nlink==1
                  and not s.st_mode&0o022,'Unsafe core lock')
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB);yield
        finally:os.close(fd)
    return held()
def core_read(*args):
    # Only fixed selectors below. Never inherit remote Docker host/context or
    # read arbitrary environment, command lines or logs.
    r=sp.run(args,env=CORE_ENV,stdin=sp.DEVNULL,stdout=sp.PIPE,stderr=sp.PIPE,timeout=12,check=True)
    require(len(r.stdout)<=65536 and len(r.stderr)<=4096,'Core observation output limit')
    return r.stdout.decode().strip()
def core_container(role,service,project,observe=core_read):
    require(role in CORE_ROLES and ((project==CORE_PROJECTS[role] and service in CORE_SERVICES[role])
        or (role in ('api','broker') and project=='dawn-api-db' and service=='db-api')),'Unknown fixed service selector')
    cid=observe('/usr/bin/docker','ps','--no-trunc','-q','--filter','label=com.docker.compose.project='+project,
                '--filter','label=com.docker.compose.service='+service)
    require(core_hex(cid),'Expected exactly one running fixed service')
    f='{{.Id}}|{{.Image}}|{{.Config.Image}}|{{.State.Running}}|{{.State.StartedAt}}|{{index .Config.Labels "com.docker.compose.project"}}|{{index .Config.Labels "com.docker.compose.service"}}|{{index .Config.Labels "com.docker.compose.config-hash"}}|{{index .Config.Labels "com.docker.compose.project.config_files"}}|{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}'
    optional=(role,service) in (('api','observer'),('broker','issuer'))
    if optional:f=f.replace('{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}','{{$h := index .State "Health"}}{{if eq $h nil}}none{{else}}{{if eq $h.Status "healthy"}}healthy{{else}}invalid{{end}}{{end}}')
    row=observe('/usr/bin/docker','inspect','--type','container','--format',f,cid).split('|')
    require(len(row)==10 and row[0]==cid and CORE_IMAGE.fullmatch(row[1]) and row[3]=='true'
         and re.fullmatch(r'\d{4}-\d{2}-\d{2}T[0-9:.]+Z',row[4]) and row[5:7]==[project,service]
         and core_hex(row[7]) and row[9] in ('healthy','none'),'Unknown fixed running service identity')
    require(observe('/usr/bin/docker','image','inspect','--format','{{.Id}}',row[1])==row[1],'Running image unavailable')
    imgs={'db-web':'postgres:17-bookworm','db-api':'postgres:17-bookworm','cache':'nginx:1.28-alpine'}
    if service in imgs:
        require(row[2]==imgs[service] or service=='cache' and row[2]=='dawn-patch-cache:active','Unexpected runtime image tag')
    elif role=='website':require(row[2] in ('dawn-web-'+service,'dawn-web-'+service+':latest'),'Unexpected website tag')
    else:require(bool(re.fullmatch(r'dawn-api-local:(?:[a-f0-9]{40}|[a-f0-9]{64}|patch-current|dev-blue|dev-green)',row[2])),'Unexpected API service tag')
    return dict(container=cid,image=row[1],tag=row[2],started=row[4],config_hash=row[7],config_files=row[8],health=row[9])

def core_config_list(role,service,row,base):
    if role in ('api','broker'):
        return _capture_checked_api_compose(role,service,row,base,core_fixed,core_hash)
    if role=='website' and base==BASE/CACHE_REV/'stack/compose.yaml':
        return _website_checked_compose(service,row,base,core_fixed,core_hash,core_dir,core_json,BASE,PATCH_PATH.parent)
    # Reject arbitrary paths even from the runtime label. The patcher cache
    # override and one prior cache transition file are exact known paths only.
    files=row['config_files'].split(',')
    known=[str(base)]
    if role=='website' and service=='cache' and row['tag']=='dawn-patch-cache:active':
        allowed=([str(base),str(PATCH_PATH.parent/'cache.json')],[str(base),str(BASE/'cache-v1-image.json')],[str(base)])
        require(files in allowed,'Unreviewed cache Compose override')
    else:require(files==known,'Unexpected running Compose reference')
    if len(files)>1:
        require(core_json(core_fixed(Path(files[1]),4096))=={'services':{'cache':{'image':'dawn-patch-cache:active'}}},
                'Unexpected cache override contents')
    return [core_hash(core_fixed(Path(p),1048576)) for p in files]
def core_version(role,service,cid,observe=core_read):
    if role in ('api','broker'):
        return _capture_fixed_api_version(role,service,cid,observe)
    args=('/usr/bin/docker','exec',cid)
    if service=='cache':
        v=observe(*args,'apk','info','-e','-v','nginx');require(re.fullmatch(r'nginx-[0-9]+\.[0-9]+\.[0-9]+-r[0-9]+',v),'Unknown actual NGINX APK')
    elif service in ('website','publisher'):
        v=observe(*args,'php','-r','echo PHP_VERSION;');require(re.fullmatch(r'8\.[0-9]+\.[0-9]+',v),'Unknown actual PHP')
    elif service in ('db-web','db-api'):
        v=observe(*args,'postgres','--version');require(re.fullmatch(r'postgres \(PostgreSQL\) 17\.[0-9]+(?: \([^\r\n]+\))?',v),'Unknown actual PostgreSQL')
    else:
        v=observe(*args,'python3','--version');require(re.fullmatch(r'Python 3\.[0-9]+\.[0-9]+',v),'Unknown actual Python')
    return v
def core_digest_exec(cid,file,observe=core_read):
    require(file in ('/etc/nginx/nginx.conf','/usr/local/etc/dawn-fpm.conf','/etc/dawn.conf'),'Unreviewed config read')
    row=observe('/usr/bin/docker','exec',cid,'sha256sum',file).split()
    require(len(row)==2 and core_hex(row[0]) and row[1]==file,'Unknown actual config digest')
    return row[0]
def core_storage(cid,observe=core_read):
    # No raw mount path/name leaves this in-memory selector. The fixed DB
    # volume identity digest is private in the baseline, not a row/query.
    row=observe('/usr/bin/docker','inspect','--type','container','--format',
      '{{range .Mounts}}{{if eq .Destination "/var/lib/postgresql/data"}}{{.Type}}|{{.Name}}|{{.RW}}{{end}}{{end}}',cid).split('|')
    require(len(row)==3 and row[0]=='volume' and bool(re.fullmatch(r'[A-Za-z0-9_.-]{1,128}',row[1])) and row[2]=='true','Unknown database storage identity')
    return core_hash(core_encode(row))
def core_observe(role,observe=core_read):
    require(role in core_local_roles(),'Core role not installed locally')
    if role=='website':
        require((BASE/'.managed').is_file() and (BASE/'ready').is_file() and (STATE/'.initialized').is_file(),'Managed website required')
        rev=core_fixed(BASE/'website-revision',128).decode().strip()
        require(bool(CORE_REV.fullmatch(rev)) and len(rev)==40,'Unknown website baseline revision')
        source=BASE/rev/'stack';cfg=source/'compose.yaml'
        active_rev=core_fixed(BASE/'staging-active',128).decode().strip() if (BASE/'staging-active').exists() else rev
        require(bool(CORE_REV.fullmatch(active_rev)) and len(active_rev)==40,'Unknown website source revision')
        pg=None
    else:
        require((API/'.managed').is_file(),'Managed API required')
        src=(API/'current').resolve(strict=True)
        require(src.parent==API/'releases' and bool(CORE_REV.fullmatch(src.name)),'Unknown API baseline checkout')
        rev=src.name;active_rev=core_fixed(DEV/'api-active',128).decode().strip() if (DEV/'api-active').exists() else rev
        require(bool(CORE_REV.fullmatch(active_rev)),'Unknown API source revision')
        cfg=src/'debian/compose.yaml';pg=src/'debian/postgres.yaml'
    groups=[(s,CORE_PROJECTS[role],cfg) for s in CORE_SERVICES[role]]
    if pg is not None:groups.append(('db-api','dawn-api-db',pg))
    out={}
    for s,project,config in groups:
        r=core_container(role,s,project,observe)
        configs=core_config_list(role,s,r,config)
        v=core_version(role,s,r['container'],observe)
        value=dict(container_sha256=core_hash(r['container'].encode()),image=r['image'],started=r['started'],
                   compose_hash=r['config_hash'],compose_files_sha256=configs,version=v,health=r['health'])
        if s=='cache':
            require(observe('/usr/bin/docker','port',r['container'],'8080/tcp')=='127.0.0.1:18081','Unexpected staging loopback')
            actual=core_digest_exec(r['container'],'/etc/nginx/nginx.conf',observe)
            require(actual==core_hash(core_fixed(source/'cache.conf',1048576)),'Actual cache config differs')
            value['cache_config_sha256']=actual
        if s in ('website','publisher'):
            fpm=core_digest_exec(r['container'],'/usr/local/etc/dawn-fpm.conf',observe)
            require(fpm==core_hash(core_fixed(source/'fpm.conf',1048576)),'Actual FPM configuration differs')
            value['fpm_config_sha256']=fpm
            if s=='publisher':
                pub=core_digest_exec(r['container'],'/etc/dawn.conf',observe)
                require(pub==core_hash(core_fixed(source/'http.conf',1048576)),'Actual publisher configuration differs')
                value['publisher_config_sha256']=pub
        if s in ('db-web','db-api'):value['volume_identity_sha256']=core_storage(r['container'],observe)
        out[s]=value
    # Independent roles may share a database and installed legacy checkout.
    # No permission to change shared DB, observer, enrollment or other roles.
    return dict(role=role,repository=REPO if role=='website' else 'AngeliqueDawnbringer/dawnbringer-api',
                reviewed_stack=rev,source_revision=active_rev,services=out)

def core_node():
    raw=core_fixed(Path('/etc/machine-id'),128).strip()
    require(bool(re.fullmatch(rb'[a-f0-9]{32}',raw)) and raw!=b'0'*32,'Unknown private host identity')
    return core_hash(raw)
def core_diagnostic_origin(root,deadline):
    # The original bootstrap and predecessor are immutable evidence. Verify
    # both before adopting any new receiver; do not overwrite either.
    raw=core_fixed(root/'bootstrap.json',4096,0o600);r=core_json(raw)
    require(core_exact(r,('revision','run_number','predecessor_sha256','receiver_sha256','deadline'))
        and core_hex(r['revision']) and core_num(r['run_number'])
        and r['predecessor_sha256']==CORE_PREVIOUS and r['receiver_sha256']==CORE_DIAGNOSTIC_PREVIOUS
        and r['deadline']==deadline and core_hash(core_fixed(root/'bootstrap.previous',262144,0o600))==CORE_PREVIOUS,
        'Original receiver bootstrap evidence differs')
    require(not os.path.lexists(root/'bootstrap.pending'),'Original receiver bootstrap incomplete')
    return r,core_hash(raw)
def core_diagnostic_receipt(root,installed,deadline):
    original,origin=core_diagnostic_origin(root,deadline)
    r=core_json(core_fixed(root/'diagnostics.json',4096,0o600))
    require(core_exact(r,('revision','run_number','predecessor_sha256','receiver_sha256','deadline','origin_sha256'))
        and core_hex(r['revision']) and core_num(r['run_number']) and r['run_number']>original['run_number']
        and r['predecessor_sha256']==CORE_DIAGNOSTIC_PREVIOUS and r['receiver_sha256']==core_hash(installed)
        and r['deadline']==deadline and r['origin_sha256']==origin and
        core_hash(core_fixed(root/'diagnostics.previous',262144,0o600))==CORE_DIAGNOSTIC_PREVIOUS,
        'Diagnostic receiver chain differs')
    return r
def core_diagnostic_bootstrap(expected,fetch=None):
    # Exactly one reviewed successor, only through the already opted-in
    # installed 66c receiver. No manual fallback, arbitrary predecessor or
    # new roles, timer, authority, key, API client or runtime mutation.
    require(os.geteuid()==0,'Core bootstrap requires root')
    roles=core_local_roles();deadline=core_deadline()
    require(expected==str(deadline) and core_fixed(DEV/'release-window',32,0o600).decode().strip()==expected,
            'Existing automatic window approval required')
    require(not any(os.path.lexists(PATCH_PATH.parent/(r+'.pending')) for r in ('web','api')),'Interrupted runtime switch held')
    live=DEV/'dev.py';candidate=core_fixed(Path(__file__).resolve(),262144)
    import contextlib
    with contextlib.ExitStack() as locks:
        locks.enter_context(core_lock(DEV/'agent.lock'))
        for name in ('dawn-patch',*(('dawn-new',) if 'website' in roles else ()),
                     *(('dawn-api-bootstrap','dawn-api-admin') if 'api' in roles else ())):
            locks.enter_context(core_lock(Path('/run')/(name+'.lock')))
        installed=core_fixed(live,262144,0o700);root=core_dir(DEV/'core-receiver')
        original,origin=core_diagnostic_origin(root,deadline)
        if installed==candidate:return core_diagnostic_receipt(root,installed,deadline)
        require(core_hash(installed)==CORE_DIAGNOSTIC_PREVIOUS,'Exact diagnostic predecessor not verified')
        marker=DEV/'release-number';number=int(core_fixed(marker,32,0o600)) if marker.exists() else original['run_number']
        p=core_bootstrap_feed(candidate,installed,deadline,fetch,max(number,original['run_number']),CORE_DIAGNOSTIC_PREVIOUS)
        p['origin_sha256']=origin;pre=root/'diagnostics.previous';done=root/'diagnostics.json'
        if os.path.lexists(pre):require(core_fixed(pre,262144,0o600)==installed,'Preserved diagnostic predecessor changed')
        else:core_write(pre,installed)
        # Write the immutable candidate receipt before the file swap. The old
        # receiver ignores this file. The successor validates installed bytes
        # against it: a power loss before the swap cannot imply installation.
        if os.path.lexists(done):require(core_json(core_fixed(done,4096,0o600))==p,'Unknown interrupted diagnostic transition')
        else:core_write(done,core_encode(p)+b'\n')
        require(core_deadline()==deadline and core_local_roles()==roles and core_fixed(live,262144,0o700)==installed
                and core_fixed(DEV/'release-window',32,0o600).decode().strip()==expected
                and core_diagnostic_origin(root,deadline)==(original,origin)
                and core_fixed(pre,262144,0o600)==installed
                and core_json(core_fixed(done,4096,0o600))==p
                and not any(os.path.lexists(PATCH_PATH.parent/(r+'.pending')) for r in ('web','api')),'Original core host/window changed')
        core_write(live,candidate,0o700)
        require(core_fixed(live,262144,0o700)==candidate and core_deadline()==deadline,'Diagnostic receiver swap verification failed')
        require(core_diagnostic_receipt(root,candidate,deadline)==p,'Diagnostic receiver readback failed')
        return p

def core_source_origin(root,deadline):
    previous=core_fixed(root/'source-review.previous',262144,0o600)
    require(core_hash(previous)==CORE_SOURCE_PREVIOUS,'Exact source-review predecessor differs')
    diag=core_diagnostic_receipt(root,previous,deadline)
    return diag,core_hash(core_fixed(root/'diagnostics.json',4096,0o600))
def core_source_receipt(root,installed,deadline):
    diag,origin=core_source_origin(root,deadline)
    r=core_json(core_fixed(root/'source-review.json',4096,0o600))
    require(core_exact(r,('revision','run_number','predecessor_sha256','receiver_sha256','deadline','origin_sha256'))
        and core_hex(r['revision']) and core_num(r['run_number']) and r['run_number']>diag['run_number']
        and r['predecessor_sha256']==CORE_SOURCE_PREVIOUS and r['receiver_sha256']==core_hash(installed)
        and r['deadline']==deadline and r['origin_sha256']==origin,'Source review receiver chain differs')
    return r
def core_source_installed_roles(roles):
    # Inert updater succession validates the already managed local role/source
    # identity, not a website runtime baseline on an API-only host. The owner
    # has not granted API, broker or other runtime deployment authority here.
    require(roles in (('website',),('api','broker'),('website','api','broker')),'Unrecognized existing server roles')
    result={}
    if 'website' in roles:
        require((BASE/'.managed').is_file() and (BASE/'ready').is_file() and (STATE/'.initialized').is_file(),'Managed website role required')
        rev=core_fixed(BASE/'website-revision',128).decode().strip()
        require(rev in ('fd453edee6ad92dc6bfdaf00a56f3894842a5a5b',FPM_REV,CACHE_REV),'Unreviewed website stack revision')
        active_rev=core_fixed(BASE/'staging-active',128).decode().strip() if os.path.lexists(BASE/'staging-active') else rev
        require(bool(re.fullmatch(r'[a-f0-9]{40}',active_rev)),'Unknown website source revision')
        result['website']=(rev,active_rev)
    if 'api' in roles:
        require((API/'.managed').is_file(),'Managed API role required')
        src=(API/'current').resolve(strict=True)
        require(src.parent==API/'releases' and bool(CORE_REV.fullmatch(src.name)),'Unreviewed API checkout')
        active_rev=core_fixed(DEV/'api-active',128).decode().strip() if os.path.lexists(DEV/'api-active') else src.name
        require(bool(CORE_REV.fullmatch(active_rev)),'Unknown API source revision')
        result['api']=(src.name,active_rev)
    return result
def core_source_bootstrap(expected,fetch=None):
    # One exact third transition, no general chain or new trust. Prior original
    # and diagnostics receipts/bytes remain immutable, independently verified.
    require(os.geteuid()==0,'Core bootstrap requires root')
    roles=core_local_roles();deadline=core_deadline()
    require(expected==str(deadline) and core_fixed(DEV/'release-window',32,0o600).decode().strip()==expected,
            'Existing server automatic window approval required')
    require(not any(os.path.lexists(PATCH_PATH.parent/(r+'.pending')) for r in ('web','api')),'Interrupted runtime switch held')
    live=DEV/'dev.py';candidate=core_fixed(Path(__file__).resolve(),262144)
    import contextlib
    with contextlib.ExitStack() as locks:
        locks.enter_context(core_lock(DEV/'agent.lock'))
        for name in ('dawn-patch',*(('dawn-new',) if 'website' in roles else ()),*(('dawn-api-bootstrap','dawn-api-admin') if 'api' in roles else ())):
            locks.enter_context(core_lock(Path('/run')/(name+'.lock')))
        role_baseline=core_source_installed_roles(roles)
        installed=core_fixed(live,262144,0o700);root=core_dir(DEV/'core-receiver')
        if installed==candidate:return core_source_receipt(root,installed,deadline)
        require(core_hash(installed)==CORE_SOURCE_PREVIOUS,'Exact source-review predecessor not verified')
        diag=core_diagnostic_receipt(root,installed,deadline);origin=core_hash(core_fixed(root/'diagnostics.json',4096,0o600))
        marker=DEV/'release-number';number=int(core_fixed(marker,32,0o600)) if marker.exists() else diag['run_number']
        r=core_bootstrap_feed(candidate,installed,deadline,fetch,max(number,diag['run_number']),CORE_SOURCE_PREVIOUS)
        r['origin_sha256']=origin;pre=root/'source-review.previous';done=root/'source-review.json'
        if os.path.lexists(pre):require(core_fixed(pre,262144,0o600)==installed,'Preserved source predecessor changed')
        else:core_write(pre,installed)
        if os.path.lexists(done):require(core_json(core_fixed(done,4096,0o600))==r,'Unknown interrupted source transition')
        else:core_write(done,core_encode(r)+b'\n')
        require(core_deadline()==deadline and core_local_roles()==roles and core_source_installed_roles(roles)==role_baseline
                and core_fixed(live,262144,0o700)==installed and core_fixed(DEV/'release-window',32,0o600).decode().strip()==expected
                and core_source_origin(root,deadline)==(diag,origin) and core_fixed(pre,262144,0o600)==installed
                and core_json(core_fixed(done,4096,0o600))==r
                and not any(os.path.lexists(PATCH_PATH.parent/(k+'.pending')) for k in ('web','api')),'Original core host/window changed')
        core_write(live,candidate,0o700)
        require(core_fixed(live,262144,0o700)==candidate and core_deadline()==deadline and core_source_receipt(root,candidate,deadline)==r,
                'Source review receiver swap verification failed')
        return r

def core_blue_origin(root,deadline):
    previous=core_fixed(root/'blue-api.previous',262144,0o600)
    require(core_hash(previous)==CORE_BLUE_PREVIOUS,'Exact Blue source predecessor differs')
    original=core_source_receipt(root,previous,deadline)
    return original,core_hash(core_fixed(root/'source-review.json',4096,0o600))

def core_blue_receipt(root,installed,deadline):
    original,origin=core_blue_origin(root,deadline)
    r=core_json(core_fixed(root/'blue-api.json',4096,0o600))
    require(core_exact(r,('revision','run_number','predecessor_sha256','receiver_sha256','deadline','origin_sha256'))
        and core_hex(r['revision']) and core_num(r['run_number']) and r['run_number']>original['run_number']
        and r['predecessor_sha256']==CORE_BLUE_PREVIOUS and r['receiver_sha256']==core_hash(installed)
        and r['deadline']==deadline and r['origin_sha256']==origin,'Blue receiver chain differs')
    return r

def core_blue_bootstrap(expected,fetch=None):
    # One exact fourth transition, no general chain or new trust. Prior original, diagnostics
    # and source-review receipts/bytes remain immutable, independently verified.
    require(os.geteuid()==0,'Core bootstrap requires root')
    roles=core_local_roles();deadline=core_deadline()
    require(expected==str(deadline) and core_fixed(DEV/'release-window',32,0o600).decode().strip()==expected,
            'Existing server automatic window approval required')
    require(not any(os.path.lexists(PATCH_PATH.parent/(r+'.pending')) for r in ('web','api')),'Interrupted runtime switch held')
    live=DEV/'dev.py';candidate=core_fixed(Path(__file__).resolve(),262144)
    import contextlib
    with contextlib.ExitStack() as locks:
        locks.enter_context(core_lock(DEV/'agent.lock'))
        for name in ('dawn-patch',*(('dawn-new',) if 'website' in roles else ()),*(('dawn-api-bootstrap','dawn-api-admin') if 'api' in roles else ())):
            locks.enter_context(core_lock(Path('/run')/(name+'.lock')))
        role_baseline=core_source_installed_roles(roles)
        installed=core_fixed(live,262144,0o700);root=core_dir(DEV/'core-receiver')
        if installed==candidate:return core_blue_receipt(root,installed,deadline)
        require(core_hash(installed)==CORE_BLUE_PREVIOUS,'Exact Blue receiver predecessor not verified')
        diag=core_source_receipt(root,installed,deadline);origin=core_hash(core_fixed(root/'source-review.json',4096,0o600))
        marker=DEV/'release-number';number=int(core_fixed(marker,32,0o600)) if marker.exists() else diag['run_number']
        r=core_bootstrap_feed(candidate,installed,deadline,fetch,max(number,diag['run_number']),CORE_BLUE_PREVIOUS)
        r['origin_sha256']=origin;pre=root/'blue-api.previous';done=root/'blue-api.json'
        if os.path.lexists(pre):require(core_fixed(pre,262144,0o600)==installed,'Preserved source predecessor changed')
        else:core_write(pre,installed)
        if os.path.lexists(done):require(core_json(core_fixed(done,4096,0o600))==r,'Unknown interrupted source transition')
        else:core_write(done,core_encode(r)+b'\n')
        require(core_deadline()==deadline and core_local_roles()==roles and core_source_installed_roles(roles)==role_baseline
                and core_fixed(live,262144,0o700)==installed and core_fixed(DEV/'release-window',32,0o600).decode().strip()==expected
                and core_blue_origin(root,deadline)==(diag,origin) and core_fixed(pre,262144,0o600)==installed
                and core_json(core_fixed(done,4096,0o600))==r
                and not any(os.path.lexists(PATCH_PATH.parent/(k+'.pending')) for k in ('web','api')),'Original core host/window changed')
        core_write(live,candidate,0o700)
        require(core_fixed(live,262144,0o700)==candidate and core_deadline()==deadline and core_blue_receipt(root,candidate,deadline)==r,
                'Blue receiver swap verification failed')
        return r

def core_fifth_origin(root,deadline):
    previous=core_fixed(root/'capture-next.previous',262144,0o600)
    require(core_hash(previous)==CORE_FIFTH_PREVIOUS,'Exact fourth receiver predecessor differs')
    original=core_blue_receipt(root,previous,deadline)
    return original,core_hash(core_fixed(root/'blue-api.json',4096,0o600))

def core_fifth_receipt(root,installed,deadline):
    original,origin=core_fifth_origin(root,deadline)
    r=core_json(core_fixed(root/'capture-next.json',4096,0o600))
    require(core_exact(r,('revision','run_number','predecessor_sha256','receiver_sha256','deadline','origin_sha256'))
        and core_hex(r['revision']) and core_num(r['run_number']) and r['run_number']>original['run_number']
        and r['predecessor_sha256']==CORE_FIFTH_PREVIOUS and r['receiver_sha256']==core_hash(installed)
        and r['deadline']==deadline and r['origin_sha256']==origin,'Fifth receiver chain differs')
    return r

def core_fifth_bootstrap(expected,fetch=None):
    # One exact fifth transition, no general chain or new trust. Prior original, diagnostics
    # source-review and fourth receipts/bytes remain immutable, independently verified.
    require(os.geteuid()==0,'Core bootstrap requires root')
    roles=core_local_roles();deadline=core_deadline()
    require(expected==str(deadline) and core_fixed(DEV/'release-window',32,0o600).decode().strip()==expected,
            'Existing server automatic window approval required')
    require(not any(os.path.lexists(PATCH_PATH.parent/(r+'.pending')) for r in ('web','api')),'Interrupted runtime switch held')
    live=DEV/'dev.py';candidate=core_fixed(Path(__file__).resolve(),262144)
    import contextlib
    with contextlib.ExitStack() as locks:
        locks.enter_context(core_lock(DEV/'agent.lock'))
        for name in ('dawn-patch',*(('dawn-new',) if 'website' in roles else ()),*(('dawn-api-bootstrap','dawn-api-admin') if 'api' in roles else ())):
            locks.enter_context(core_lock(Path('/run')/(name+'.lock')))
        role_baseline=core_source_installed_roles(roles)
        installed=core_fixed(live,262144,0o700);root=core_dir(DEV/'core-receiver')
        if installed==candidate:return core_fifth_receipt(root,installed,deadline)
        require(core_hash(installed)==CORE_FIFTH_PREVIOUS,'Exact fifth receiver predecessor not verified')
        diag=core_blue_receipt(root,installed,deadline);origin=core_hash(core_fixed(root/'blue-api.json',4096,0o600))
        marker=DEV/'release-number';number=int(core_fixed(marker,32,0o600)) if marker.exists() else diag['run_number']
        r=core_bootstrap_feed(candidate,installed,deadline,fetch,max(number,diag['run_number']),CORE_FIFTH_PREVIOUS)
        r['origin_sha256']=origin;pre=root/'capture-next.previous';done=root/'capture-next.json'
        if os.path.lexists(pre):require(core_fixed(pre,262144,0o600)==installed,'Preserved source predecessor changed')
        else:core_write(pre,installed)
        if os.path.lexists(done):require(core_json(core_fixed(done,4096,0o600))==r,'Unknown interrupted source transition')
        else:core_write(done,core_encode(r)+b'\n')
        require(core_deadline()==deadline and core_local_roles()==roles and core_source_installed_roles(roles)==role_baseline
                and core_fixed(live,262144,0o700)==installed and core_fixed(DEV/'release-window',32,0o600).decode().strip()==expected
                and core_fifth_origin(root,deadline)==(diag,origin) and core_fixed(pre,262144,0o600)==installed
                and core_json(core_fixed(done,4096,0o600))==r
                and not any(os.path.lexists(PATCH_PATH.parent/(k+'.pending')) for k in ('web','api')),'Original core host/window changed')
        core_write(live,candidate,0o700)
        require(core_fixed(live,262144,0o700)==candidate and core_deadline()==deadline and core_fifth_receipt(root,candidate,deadline)==r,
                'Fifth receiver swap verification failed')
        return r

def core_sixth_origin(root,deadline):
    previous=core_fixed(root/'capture-api-next.previous',262144,0o600)
    require(core_hash(previous)==CORE_SIXTH_PREVIOUS,'Exact fifth receiver predecessor differs')
    original=core_fifth_receipt(root,previous,deadline)
    return original,core_hash(core_fixed(root/'capture-next.json',4096,0o600))

def core_sixth_receipt(root,installed,deadline):
    original,origin=core_sixth_origin(root,deadline)
    r=core_json(core_fixed(root/'capture-api-next.json',4096,0o600))
    require(core_exact(r,('revision','run_number','predecessor_sha256','receiver_sha256','deadline','origin_sha256'))
        and core_hex(r['revision']) and core_num(r['run_number']) and r['run_number']>original['run_number']
        and r['predecessor_sha256']==CORE_SIXTH_PREVIOUS and r['receiver_sha256']==core_hash(installed)
        and r['deadline']==deadline and r['origin_sha256']==origin,'Sixth receiver chain differs')
    return r

def core_sixth_bootstrap(expected,fetch=None):
    # One exact sixth transition, no general chain or new trust. Prior original, diagnostics
    # source-review fourth and fifth receipts/bytes remain immutable, independently verified.
    require(os.geteuid()==0,'Core bootstrap requires root')
    roles=core_local_roles();deadline=core_deadline()
    require(expected==str(deadline) and core_fixed(DEV/'release-window',32,0o600).decode().strip()==expected,
            'Existing server automatic window approval required')
    require(not any(os.path.lexists(PATCH_PATH.parent/(r+'.pending')) for r in ('web','api')),'Interrupted runtime switch held')
    live=DEV/'dev.py';candidate=core_fixed(Path(__file__).resolve(),262144)
    import contextlib
    with contextlib.ExitStack() as locks:
        locks.enter_context(core_lock(DEV/'agent.lock'))
        for name in ('dawn-patch',*(('dawn-new',) if 'website' in roles else ()),*(('dawn-api-bootstrap','dawn-api-admin') if 'api' in roles else ())):
            locks.enter_context(core_lock(Path('/run')/(name+'.lock')))
        role_baseline=core_source_installed_roles(roles)
        installed=core_fixed(live,262144,0o700);root=core_dir(DEV/'core-receiver')
        if installed==candidate:return core_sixth_receipt(root,installed,deadline)
        require(core_hash(installed)==CORE_SIXTH_PREVIOUS,'Exact sixth receiver predecessor not verified')
        diag=core_fifth_receipt(root,installed,deadline);origin=core_hash(core_fixed(root/'capture-next.json',4096,0o600))
        marker=DEV/'release-number';number=int(core_fixed(marker,32,0o600)) if marker.exists() else diag['run_number']
        r=core_bootstrap_feed(candidate,installed,deadline,fetch,max(number,diag['run_number']),CORE_SIXTH_PREVIOUS)
        r['origin_sha256']=origin;pre=root/'capture-api-next.previous';done=root/'capture-api-next.json'
        if os.path.lexists(pre):require(core_fixed(pre,262144,0o600)==installed,'Preserved source predecessor changed')
        else:core_write(pre,installed)
        if os.path.lexists(done):require(core_json(core_fixed(done,4096,0o600))==r,'Unknown interrupted source transition')
        else:core_write(done,core_encode(r)+b'\n')
        require(core_deadline()==deadline and core_local_roles()==roles and core_source_installed_roles(roles)==role_baseline
                and core_fixed(live,262144,0o700)==installed and core_fixed(DEV/'release-window',32,0o600).decode().strip()==expected
                and core_sixth_origin(root,deadline)==(diag,origin) and core_fixed(pre,262144,0o600)==installed
                and core_json(core_fixed(done,4096,0o600))==r
                and not any(os.path.lexists(PATCH_PATH.parent/(k+'.pending')) for k in ('web','api')),'Original core host/window changed')
        core_write(live,candidate,0o700)
        require(core_fixed(live,262144,0o700)==candidate and core_deadline()==deadline and core_sixth_receipt(root,candidate,deadline)==r,
                'Sixth receiver swap verification failed')
        return r

def core_seventh_origin(root,deadline):
    previous=core_fixed(root/'private-stage-next.previous',262144,0o600)
    require(core_hash(previous)==CORE_SEVENTH_PREVIOUS,'Exact sixth receiver predecessor differs')
    original=core_sixth_receipt(root,previous,deadline)
    return original,core_hash(core_fixed(root/'capture-api-next.json',4096,0o600))

def core_seventh_receipt(root,installed,deadline):
    original,origin=core_seventh_origin(root,deadline)
    r=core_json(core_fixed(root/'private-stage-next.json',4096,0o600))
    require(core_exact(r,('revision','run_number','predecessor_sha256','receiver_sha256','deadline','origin_sha256'))
        and core_hex(r['revision']) and core_num(r['run_number']) and r['run_number']>original['run_number']
        and r['predecessor_sha256']==CORE_SEVENTH_PREVIOUS and r['receiver_sha256']==core_hash(installed)
        and r['deadline']==deadline and r['origin_sha256']==origin,'Seventh receiver chain differs')
    return r

def core_seventh_bootstrap(expected,fetch=None):
    # One exact seventh transition, no general chain or new trust. Prior original, diagnostics
    # source-review fourth, fifth and sixth receipts/bytes remain immutable, independently verified.
    require(os.geteuid()==0,'Core bootstrap requires root')
    roles=core_local_roles();deadline=core_deadline()
    require(expected==str(deadline) and core_fixed(DEV/'release-window',32,0o600).decode().strip()==expected,
            'Existing server automatic window approval required')
    require(not any(os.path.lexists(PATCH_PATH.parent/(r+'.pending')) for r in ('web','api')),'Interrupted runtime switch held')
    live=DEV/'dev.py';candidate=core_fixed(Path(__file__).resolve(),262144)
    import contextlib
    with contextlib.ExitStack() as locks:
        locks.enter_context(core_lock(DEV/'agent.lock'))
        for name in ('dawn-patch',*(('dawn-new',) if 'website' in roles else ()),*(('dawn-api-bootstrap','dawn-api-admin') if 'api' in roles else ())):
            locks.enter_context(core_lock(Path('/run')/(name+'.lock')))
        role_baseline=core_source_installed_roles(roles)
        installed=core_fixed(live,262144,0o700);root=core_dir(DEV/'core-receiver')
        if installed==candidate:return core_seventh_receipt(root,installed,deadline)
        require(core_hash(installed)==CORE_SEVENTH_PREVIOUS,'Exact seventh receiver predecessor not verified')
        diag=core_sixth_receipt(root,installed,deadline);origin=core_hash(core_fixed(root/'capture-api-next.json',4096,0o600))
        marker=DEV/'release-number';number=int(core_fixed(marker,32,0o600)) if marker.exists() else diag['run_number']
        r=core_bootstrap_feed(candidate,installed,deadline,fetch,max(number,diag['run_number']),CORE_SEVENTH_PREVIOUS)
        r['origin_sha256']=origin;pre=root/'private-stage-next.previous';done=root/'private-stage-next.json'
        if os.path.lexists(pre):require(core_fixed(pre,262144,0o600)==installed,'Preserved source predecessor changed')
        else:core_write(pre,installed)
        if os.path.lexists(done):require(core_json(core_fixed(done,4096,0o600))==r,'Unknown interrupted source transition')
        else:core_write(done,core_encode(r)+b'\n')
        require(core_deadline()==deadline and core_local_roles()==roles and core_source_installed_roles(roles)==role_baseline
                and core_fixed(live,262144,0o700)==installed and core_fixed(DEV/'release-window',32,0o600).decode().strip()==expected
                and core_seventh_origin(root,deadline)==(diag,origin) and core_fixed(pre,262144,0o600)==installed
                and core_json(core_fixed(done,4096,0o600))==r
                and not any(os.path.lexists(PATCH_PATH.parent/(k+'.pending')) for k in ('web','api')),'Original core host/window changed')
        core_write(live,candidate,0o700)
        require(core_fixed(live,262144,0o700)==candidate and core_deadline()==deadline and core_seventh_receipt(root,candidate,deadline)==r,
                'Seventh receiver swap verification failed')
        return r

def core_eighth_origin(root,deadline):
    previous=core_fixed(root/'health-next.previous',262144,0o600)
    require(core_hash(previous)==CORE_EIGHTH_PREVIOUS,'Exact seventh receiver predecessor differs')
    original=core_seventh_receipt(root,previous,deadline)
    require(original['revision']=='7af09b11963eddc3dbc06b7f00976cb842165ef3e7466ec730cacaddc9136a24' and original['run_number']==231,'Exact trusted seventh main receipt required')
    return original,core_hash(core_fixed(root/'private-stage-next.json',4096,0o600))

def core_eighth_receipt(root,installed,deadline):
    original,origin=core_eighth_origin(root,deadline)
    r=core_json(core_fixed(root/'health-next.json',4096,0o600))
    require(core_exact(r,('revision','run_number','predecessor_sha256','receiver_sha256','deadline','origin_sha256'))
        and core_hex(r['revision']) and core_num(r['run_number']) and r['run_number']>original['run_number']
        and r['predecessor_sha256']==CORE_EIGHTH_PREVIOUS and r['receiver_sha256']==core_hash(installed)
        and r['deadline']==deadline and r['origin_sha256']==origin,'Eighth receiver chain differs')
    return r

def core_eighth_bootstrap(expected,fetch=None):
    # One exact eighth transition, no general chain or new trust. Prior original, diagnostics
    # source-review fourth, fifth sixth and seventh receipts/bytes remain immutable, independently verified.
    require(os.geteuid()==0,'Core bootstrap requires root')
    roles=core_local_roles();deadline=core_deadline()
    require(expected==str(deadline) and core_fixed(DEV/'release-window',32,0o600).decode().strip()==expected,
            'Existing server automatic window approval required')
    require(not any(os.path.lexists(PATCH_PATH.parent/(r+'.pending')) for r in ('web','api')),'Interrupted runtime switch held')
    live=DEV/'dev.py';candidate=core_fixed(Path(__file__).resolve(),262144)
    import contextlib
    with contextlib.ExitStack() as locks:
        locks.enter_context(core_lock(DEV/'agent.lock'))
        for name in ('dawn-patch',*(('dawn-new',) if 'website' in roles else ()),*(('dawn-api-bootstrap','dawn-api-admin') if 'api' in roles else ())):
            locks.enter_context(core_lock(Path('/run')/(name+'.lock')))
        role_baseline=core_source_installed_roles(roles)
        installed=core_fixed(live,262144,0o700);root=core_dir(DEV/'core-receiver')
        if installed==candidate:return core_eighth_receipt(root,installed,deadline)
        require(core_hash(installed)==CORE_EIGHTH_PREVIOUS,'Exact eighth receiver predecessor not verified')
        diag=core_seventh_receipt(root,installed,deadline);origin=core_hash(core_fixed(root/'private-stage-next.json',4096,0o600))
        require(diag['revision']=='7af09b11963eddc3dbc06b7f00976cb842165ef3e7466ec730cacaddc9136a24' and diag['run_number']==231,'Exact trusted seventh main receipt required')
        marker=DEV/'release-number';number=int(core_fixed(marker,32,0o600)) if marker.exists() else diag['run_number']
        r=core_bootstrap_feed(candidate,installed,deadline,fetch,max(number,diag['run_number']),CORE_EIGHTH_PREVIOUS)
        r['origin_sha256']=origin;pre=root/'health-next.previous';done=root/'health-next.json'
        if os.path.lexists(pre):require(core_fixed(pre,262144,0o600)==installed,'Preserved source predecessor changed')
        else:core_write(pre,installed)
        if os.path.lexists(done):require(core_json(core_fixed(done,4096,0o600))==r,'Unknown interrupted source transition')
        else:core_write(done,core_encode(r)+b'\n')
        require(core_deadline()==deadline and core_local_roles()==roles and core_source_installed_roles(roles)==role_baseline
                and core_fixed(live,262144,0o700)==installed and core_fixed(DEV/'release-window',32,0o600).decode().strip()==expected
                and core_eighth_origin(root,deadline)==(diag,origin) and core_fixed(pre,262144,0o600)==installed
                and core_json(core_fixed(done,4096,0o600))==r
                and not any(os.path.lexists(PATCH_PATH.parent/(k+'.pending')) for k in ('web','api')),'Original core host/window changed')
        core_write(live,candidate,0o700)
        require(core_fixed(live,262144,0o700)==candidate and core_deadline()==deadline and core_eighth_receipt(root,candidate,deadline)==r,
                'Eighth receiver swap verification failed')
        return r

def core_root():
    root=core_dir(DEV/'core-receiver');installed=core_fixed(DEV/'dev.py',262144,0o700);deadline=core_deadline()
    if core_hash(installed)==CORE_SOURCE_PREVIOUS:core_diagnostic_receipt(root,installed,deadline)
    elif core_hash(installed)==CORE_BLUE_PREVIOUS:core_source_receipt(root,installed,deadline)
    elif core_hash(installed)==CORE_FIFTH_PREVIOUS:core_blue_receipt(root,installed,deadline)
    elif core_hash(installed)==CORE_SIXTH_PREVIOUS:core_fifth_receipt(root,installed,deadline)
    elif core_hash(installed)==CORE_SEVENTH_PREVIOUS:core_sixth_receipt(root,installed,deadline)
    elif core_hash(installed)==CORE_EIGHTH_PREVIOUS:core_seventh_receipt(root,installed,deadline)
    else:core_eighth_receipt(root,installed,deadline)
    return root
def core_record(role,*,replace=False,refresh_same=False,observe=core_observe):
    import contextlib
    require(role in core_local_roles(),'Core role not present')
    root=core_root();path=root/(role+'.baseline.json')
    with contextlib.ExitStack() as locks:
        for name in ('dawn-patch',* (('dawn-new',) if role=='website' else ('dawn-api-bootstrap','dawn-api-admin'))):
            locks.enter_context(core_lock(Path('/run')/(name+'.lock')))
        a=observe(role);b=observe(role);require(a==b,'Running role changed during baseline observation')
        require(core_deadline()>int(time.time()),'Original core deadline closed')
        baseline=dict(schema='dawn-core-baseline-v1',role=role,node_sha256=core_node(),checked=int(time.time()),
                      state=a,state_sha256=core_hash(core_encode(a)),deployment=False)
        if os.path.lexists(path) and not replace:
            previous=core_json(core_fixed(path,65536,0o600))
            require(core_exact(previous,('schema','role','node_sha256','checked','state','state_sha256','deployment')) and
                    previous['schema']=='dawn-core-baseline-v1' and previous['role']==role and previous['deployment'] is False
                    and previous['node_sha256']==baseline['node_sha256'] and previous['state_sha256']==baseline['state_sha256']
                    and previous['state']==baseline['state'] and core_hash(core_encode(previous['state']))==previous['state_sha256'],
                    'Existing baseline drift; explicit re-observation required')
            require(core_num(previous['checked']) and previous['checked']<=baseline['checked'],
                    'Core baseline clock changed')
            # Same exact measured state and node: refresh observation time only.
            # Changed state still requires explicit re-observation and new consent.
            if refresh_same and previous['checked']<baseline['checked']:
                core_write(path,core_encode(baseline)+b'\n')
                return baseline
            return previous
        core_write(path,core_encode(baseline)+b'\n');return baseline
# Fixed diagnostic labels, never exception repr/arguments, raw command output,
# paths, role service IDs or any runtime secrets. Local evidence only.
CORE_CAPTURE_REASONS={
    'Core role not present':'role-not-present','Core role not installed locally':'role-not-present',
    'Expected exactly one running fixed service':'service-count',
    'Unknown fixed running service identity':'service-identity',
    'Running image unavailable':'image-unavailable',
    'Unexpected runtime image tag':'image-tag','Unexpected website tag':'image-tag','Unexpected API service tag':'image-tag',
    'Unreviewed cache Compose override':'compose-reference','Unexpected running Compose reference':'compose-reference',
    'Unexpected cache override contents':'compose-override',
    'Unknown actual NGINX APK':'runtime-version','Unknown actual PHP':'runtime-version',
    'Unknown actual PostgreSQL':'runtime-version','Unknown actual Python':'runtime-version',
    'Unknown actual config digest':'config-digest','Actual cache config differs':'config-drift',
    'Actual FPM configuration differs':'config-drift','Actual publisher configuration differs':'config-drift',
    'Unknown database storage identity':'storage-identity','Unexpected staging loopback':'staging-loopback',
    'Managed website required':'managed-marker','Managed API required':'managed-marker',
    'Unknown website baseline revision':'revision','Unknown website source revision':'revision',
    'Unknown API baseline checkout':'revision','Unknown API source revision':'revision',
    'Running role changed during baseline observation':'state-changed',
    'Original core deadline closed':'deadline-closed','Existing baseline drift; explicit re-observation required':'baseline-drift',
    'Core baseline clock changed':'clock-changed','Unsafe core file':'unsafe-fixed-file',
    'Unsafe fixed core path':'unsafe-fixed-file','Core file changed':'unsafe-fixed-file',
    'Core observation output limit':'output-limit','Unknown private host identity':'node-identity',
}
def core_capture_reason(error):
    if type(error) is RuntimeError:return CORE_CAPTURE_REASONS.get(str(error),'unknown')
    if isinstance(error,sp.TimeoutExpired):return 'observation-timeout'
    if isinstance(error,sp.CalledProcessError):return 'observation-command'
    if isinstance(error,BlockingIOError):return 'lock-held'
    if isinstance(error,FileNotFoundError):return 'required-file-missing'
    if isinstance(error,PermissionError):return 'permission-held'
    if isinstance(error,(ValueError,TypeError,KeyError)):return 'invalid-evidence'
    return 'unknown'
CORE_CAPTURE_HELD=frozenset(CORE_CAPTURE_REASONS.values())|{'observation-timeout','observation-command','lock-held','required-file-missing','permission-held','invalid-evidence','unknown'}
def core_status_valid(role,status,reason):
    return role in CORE_ROLES and ((status=='verified' and reason=='none') or (status=='held' and reason in CORE_CAPTURE_HELD))
def core_capture_status(root,role,status,reason):
    require(core_status_valid(role,status,reason),'Invalid capture status')
    # Never write an expired or untrusted receiver's receipt.
    require(root==core_root(),'Core status receiver changed')
    report=dict(schema='dawn-core-capture-status-v1',role=role,checked=int(time.time()),
        status=status,reason=reason,deployment=False)
    core_write(root/(role+'.capture-status.json'),core_encode(report)+b'\n')
def core_capture_report():
    # Local-only enum summary. No raw baseline, path, signature, container or
    # device identity. Unknown or invalid evidence never appears as verified.
    root=core_root();now=int(time.time());results=[]
    for role in core_local_roles():
        try:
            r=core_json(core_fixed(root/(role+'.capture-status.json'),4096,0o600))
            require(core_exact(r,('schema','role','checked','status','reason','deployment'))
                and r['schema']=='dawn-core-capture-status-v1' and r['role']==role and r['deployment'] is False
                and core_num(r['checked']) and r['checked']<=now and core_status_valid(role,r['status'],r['reason']),
                'Invalid capture status')
            state=r['status'] if now-r['checked']<=300 else 'overdue'
            results.append(dict(role=role,status=state,reason=r['reason'],checked=r['checked'],deployment=False))
        except Exception:results.append(dict(role=role,status='unknown',reason='no-verified-capture-status',deployment=False))
    return results
def core_tick_capture(role):
    # Capture independently; do not overwrite changed baselines or consent.
    # Refresh the timestamp only after observing the exact same state twice.
    if role not in CORE_ROLES:return
    try:
        root=core_root()
        with core_lock(root/(role+'.capture.lock')):
            try:
                core_record(role,refresh_same=True)
            except Exception as error:
                core_capture_status(root,role,'held',core_capture_reason(error))
                print('Core baseline held:',role,core_capture_reason(error),flush=True)
            else:core_capture_status(root,role,'verified','none')
    except Exception:print('Core baseline held:',role,'receiver-or-status-unavailable',flush=True)

def core_edverify(raw,sig,pub):
    # Fixed RFC8410 Ed25519 SPKI DER only. No package install or private key.
    require(type(pub) is bytes and len(pub)==44 and pub[:12]==bytes.fromhex('302a300506032b6570032100') and len(sig)==64,'Wrong core Ed25519 public key')
    with tempfile.TemporaryDirectory(dir=DEV) as tmp:
        d=Path(tmp)
        for name,v in (('manifest',raw),('signature',sig),('public.der',pub)):core_write(d/name,v)
        sp.run(('/usr/bin/openssl','pkeyutl','-verify','-pubin','-inkey',str(d/'public.der'),
                '-keyform','DER','-rawin','-in',str(d/'manifest'),'-sigfile',str(d/'signature')),
               env=CORE_ENV,stdin=sp.DEVNULL,stdout=sp.DEVNULL,stderr=sp.DEVNULL,timeout=8,check=True)
    return True
def core_verify_offer(role,offer,consent,pub,baseline,now,deadline,verify=core_edverify):
    import base64
    require(role in CORE_ROLES and core_exact(offer,('manifest','signature')),'Unknown core offer')
    def unbase(v,limit):
        require(type(v) is str and 0<len(v)<=4*((limit+2)//3),'Core encoding size')
        b=base64.b64decode(v,validate=True)
        require(0<len(b)<=limit and base64.b64encode(b).decode()==v,'Core encoding')
        return b
    raw=unbase(offer['manifest'],32768);sig=unbase(offer['signature'],64);m=core_json(raw)
    require(raw==core_encode(m) and core_exact(m,('schema','role','purpose','repository','source_revision','sequence',
          'node_sha256','baseline_sha256','images','contract_sha256','created','expires')),'Unsupported signed core manifest')
    require(m['schema']==CORE_SCHEMA and m['role']==role and m['purpose']=='container-release-review'
         and m['repository']==(REPO if role=='website' else 'AngeliqueDawnbringer/dawnbringer-api')
         and type(m['source_revision']) is str and CORE_REV.fullmatch(m['source_revision']) and core_num(m['sequence'])
         and core_hex(m['node_sha256']) and core_hex(m['baseline_sha256']) and core_hex(m['contract_sha256'])
         and type(m['images']) is dict and 0<len(m['images'])<=len(CORE_RELEASE_TARGETS[role])
         and set(m['images'])<=CORE_RELEASE_TARGETS[role]
         and all(type(v) is str and CORE_IMAGE.fullmatch(v) for v in m['images'].values())
         and core_num(m['created']) and core_num(m['expires']) and m['created']<=now<m['expires']<=min(deadline,WINDOW_END),'Wrong core release purpose/window')
    require(core_exact(baseline,('schema','role','node_sha256','checked','state','state_sha256','deployment')) and
        baseline['schema']=='dawn-core-baseline-v1' and baseline['role']==role and baseline['node_sha256']==m['node_sha256']
        and baseline['state_sha256']==m['baseline_sha256']==core_hash(core_encode(baseline['state']))
        and baseline['deployment'] is False and core_num(baseline['checked']) and 0<=now-baseline['checked']<=3600,
        'Exact fresh private core baseline required')
    require(core_exact(consent,('schema','role','node_sha256','manifest_sha256','baseline_sha256','key_sha256','sequence','expires','stage_only','deploy')) and
        consent['schema']=='dawn-core-owner-consent-v1' and consent['role']==role and consent['node_sha256']==m['node_sha256']
        and consent['manifest_sha256']==core_hash(raw) and consent['baseline_sha256']==m['baseline_sha256']
        and consent['key_sha256']==core_hash(pub) and consent['sequence']==m['sequence'] and core_num(consent['expires'])
        and now<m['expires']<=consent['expires']<=deadline and consent['stage_only'] is True and consent['deploy'] is False,
        'Exact local owner consent for this core role required')
    require(verify(raw,sig,pub) is True,'Core signature verification failed')
    return m,core_hash(raw)
def core_stage(role,*,refresh_same=False):
    # Fixed local files, no URL or broker authority. Future deployment must
    # have a distinct signed/approved adapter, not this root executable.
    require(role in core_local_roles(),'Core role not present')
    root=core_root()
    with core_lock(root/(role+'.lock')):
        fresh=core_record(role,replace=False,refresh_same=refresh_same)
        # Reject if another role attempts to reuse same release key. Missing
        # other role keys are fine; each installed consent is independently pinned.
        pub=core_fixed(root/(role+'.release.der'),44,0o600)
        for other in CORE_ROLES:
            p=root/(other+'.release.der')
            if other!=role and p.exists():require(core_fixed(p,44,0o600)!=pub,'Core release identities must be separate')
        offer=core_json(core_fixed(root/(role+'.offer.json'),65536,0o600))
        consent=core_json(core_fixed(root/(role+'.consent.json'),4096,0o600))
        m,h=core_verify_offer(role,offer,consent,pub,fresh,int(time.time()),core_deadline())
        path=root/(role+'.staged.json')
        if path.exists():
            old=core_json(core_fixed(path,4096,0o600))
            require(old['sequence']<m['sequence'] or old['manifest_sha256']==h,'Core sequence replay')
            if old['manifest_sha256']==h:
                require(old['sequence']==m['sequence'] and old['baseline_sha256']==m['baseline_sha256']
                        and old['images']==m['images'] and old['expires']==m['expires']
                        and old['deployment'] is False,'Staged receipt drift')
                return 'staged-inert'
        core_write(path,core_encode(dict(role=role,manifest_sha256=h,sequence=m['sequence'],
                      baseline_sha256=m['baseline_sha256'],images=m['images'],
                      expires=m['expires'],deployment=False))+b'\n')
        return 'staged-inert'

def core_discover_website_stage():
    # Separate website-owned fixed local inbox. This is a stage-only review
    # entrypoint, not an installer, release fetcher or deployment adapter.
    # No API/broker call, timer creation, authority grant, or cutoff extension.
    require('website' in core_local_roles(),'Website role not installed locally')
    root=core_root()
    if not all(os.path.lexists(root/name) for name in
               ('website.offer.json','website.consent.json','website.release.der')):
        return 'held-no-local-website-offer'
    return core_stage('website',refresh_same=True)

# One exact website-only post-source baseline re-observation. Owner accepted
# 24 Dec 2026 20:43 Stockholm; no runtime, signer, API or broker authority.
# Integral source of the independently verified sixth receiver manifest only.
WEB_REOBSERVE_AUTHORIZED=True
WEB_REOBSERVE_TARGET='286771eabd4a5451710e77bce2ed0d33c1c35e15'
WEB_REOBSERVE_PRIOR='05978c044eb041a6881f130c9cb1025a8defbcd2f506251cc6f34443946b9c21'

def website_reobserve_once(g):
    """Fixed timer-only transition; no CLI, supplied command/path, generic replace.
    Caller uses existing site timer. Locks serialize with all site mutation.
    A durable attempt is immutable and recoverable only for this exact state.
    """
    import contextlib
    req=g['require'];read=g['core_fixed'];decode=g['core_json'];hash_=g['core_hash'];encode=g['core_encode'];write=g['core_write']
    dev=g['DEV'];root=dev/'core-receiver';base=root/'website.baseline.json'
    prior=root/'website-source-review.baseline.previous';intent=root/'website-source-reobserve.pending';done=root/'website-source-reobserve.done'
    target=WEB_REOBSERVE_TARGET;now=lambda:int(g['time'].time());exists=g['os'].path.lexists
    if not WEB_REOBSERVE_AUTHORIZED:return 'held-not-authorized'
    # This is not a fallback for arbitrary baseline drift. No source receipt
    # means no authorized transition; normal non-mutating capture continues.
    srcdone=root/'website-source-review.done';postpath=root/'website-source-review.post.json'
    if not exists(srcdone) or not exists(postpath):return 'held-no-exact-source-postflight'
    def immutable(path,raw):
        if exists(path):req(read(path,65536,0o600)==raw,'Website re-observation preserved evidence drift')
        else:write(path,raw)
        req(read(path,65536,0o600)==raw,'Website re-observation preserved evidence readback')
    with contextlib.ExitStack() as locks:
        for path in (dev/'agent.lock',g['Path']('/run/dawn-patch.lock'),g['Path']('/run/dawn-new.lock')):locks.enter_context(g['core_lock'](path))
        deadline=g['core_deadline']();req(now()<deadline<=g['WINDOW_END'] and 'website' in g['core_local_roles'](),'Website re-observation role/window')
        installed=read(dev/'dev.py',262144,0o700)
        req(installed==read(g['Path'](g['__file__']).resolve(),262144) and hash_(installed)!=WEB_REOBSERVE_PRIOR and g['CORE_SIXTH_PREVIOUS']==WEB_REOBSERVE_PRIOR,'Exact installed sixth receiver required')
        chain=g['core_sixth_receipt'](root,installed,deadline)
        prev=read(root/'capture-api-next.previous',262144,0o600);fifth=g['core_fifth_receipt'](root,prev,deadline)
        req(hash_(prev)==WEB_REOBSERVE_PRIOR and fifth['revision']=='9117b86d4c586a83863755489b552486f611a035de005728649efb0705ff5bd1' and fifth['run_number']==227 and chain['predecessor_sha256']==WEB_REOBSERVE_PRIOR and chain['receiver_sha256']==hash_(installed) and chain['deadline']==deadline,'Exact prior fifth receipt required')
        req(read(dev/'release-window',32,0o600).decode().strip()==str(deadline) and not exists(root/'website-source-review.attempt') and not any(exists(g['PATCH_PATH'].parent/(r+'.pending')) for r in ('web','api')),'Website re-observation previous scope held')
        before_raw=read(prior if exists(prior) else base,65536,0o600);before=decode(before_raw)
        source_raw=read(srcdone,4096,0o600);source=decode(source_raw);post_raw=read(postpath,65536,0o600);post=decode(post_raw)
        req(set(source)=={'target','prior','baseline_sha256','baseline_receipt_sha256','old_image','candidate_image','deadline'} and set(post)=={'target','role','prior_binding_sha256','state_sha256','checked','state','source_deployed','release_authority'} and source['target']==post['target']==target and post['role']=='website' and post['source_deployed'] is True and post['release_authority'] is False and source['deadline']==deadline and type(post['checked']) is int and 0<post['checked']<=now(),'Exact approved website source postflight required')
        req(set(before)=={'schema','role','node_sha256','checked','state','state_sha256','deployment'} and before['schema']=='dawn-core-baseline-v1' and before['role']=='website' and before['deployment'] is False and before['node_sha256']==g['core_node']() and hash_(before_raw)==source['baseline_receipt_sha256'] and before['state_sha256']==hash_(encode(before['state']))==source['baseline_sha256']==post['prior_binding_sha256'] and post['state_sha256']==hash_(encode(post['state'])),'Exact source prior baseline binding')
        old,new=before['state'],post['state'];services={'website','cache','publisher','db-web'}
        req(old['source_revision']==source['prior'] and new['source_revision']==target and old['reviewed_stack']==new['reviewed_stack']==g['CACHE_REV'] and old['role']==new['role']=='website' and old['repository']==new['repository']==g['REPO'] and set(old['services'])==set(new['services'])==services,'Website source post-state scope')
        o,n=old['services']['website'],new['services']['website'];changed={'container_sha256','image','started'}
        req(o['image']==source['old_image'] and n['image']==source['candidate_image'] and o['image']!=n['image'] and {k:v for k,v in o.items() if k not in changed}=={k:v for k,v in n.items() if k not in changed} and all(old['services'][r]==new['services'][r] for r in services-{'website'}),'Unrelated website service drift')
        binding=dict(schema='dawn-website-source-reobserve-v1',role='website',target=target,node_sha256=g['core_node'](),receiver_sha256=hash_(installed),prior_baseline_receipt_sha256=hash_(before_raw),source_done_sha256=hash_(source_raw),source_post_sha256=hash_(post_raw),post_state_sha256=post['state_sha256'],deadline=deadline,deployment=False)
        planned=encode(binding)+b'\n'
        if exists(done):
            req(exists(prior) and not exists(intent) and read(done,4096,0o600)==planned,'Website re-observation completion drift')
            return 'already-reobserved' # no repeat and no future authority
        current_raw=read(base,65536,0o600);current=decode(current_raw)
        req(current_raw==before_raw or (exists(intent) and exists(prior) and set(current)==set(before) and current['schema']==before['schema'] and current['role']=='website' and current['node_sha256']==binding['node_sha256'] and current['deployment'] is False and current['state']==new and current['state_sha256']==post['state_sha256']),'Unknown active baseline drift')
        req(g['core_observe']('website')==g['core_observe']('website')==new,'Current website differs from authorized postflight')
        immutable(prior,before_raw);immutable(intent,planned)
        # Re-read all bound files and actual state before the only baseline
        # write. If a crash follows the write, only that exact post state can
        # complete the existing intent on retry. Never replace another state.
        req(g['core_deadline']()==deadline and now()<deadline and read(dev/'dev.py',262144,0o700)==installed and read(srcdone,4096,0o600)==source_raw and read(postpath,65536,0o600)==post_raw and read(prior,65536,0o600)==before_raw and read(intent,4096,0o600)==planned and read(base,65536,0o600)==current_raw and g['core_observe']('website')==g['core_observe']('website')==new,'Website re-observation state/authority changed')
        if current_raw==before_raw:
            record=dict(before,checked=now(),state=new,state_sha256=post['state_sha256'])
            req(now()<deadline,'Website re-observation expired')
            write(base,encode(record)+b'\n')
        result=decode(read(base,65536,0o600))
        req(result['role']=='website' and result['deployment'] is False and result['node_sha256']==binding['node_sha256'] and result['state']==new and result['state_sha256']==post['state_sha256'] and g['core_deadline']()==deadline and g['core_observe']('website')==new,'Website re-observation readback held')
        # Atomic promotion of immutable one-use intent. Core timer may refresh
        # the same captured timestamp afterward, never adopt unrelated state.
        req(not exists(done),'Website re-observation completion already exists')
        intent.rename(done)
        fd=g['os'].open(root,g['os'].O_DIRECTORY|g['os'].O_NOFOLLOW)
        try:g['os'].fsync(fd)
        finally:g['os'].close(fd)
        req(read(done,4096,0o600)==planned and not exists(intent),'Website re-observation completion readback')
        return 'reobserved-website-only'

# Review-only prospective successor, fixed source-data delivery. Disabled
# until the exact private commit is independently reviewed and pinned.
# Owner authorization is staging-only, no execution/role or release grant.
P0_DELIVERY_AUTHORIZED=True
P0_DELIVERY_COMMIT='c44df3d1cc9d15d126bff2a6891f3f79839334c8'
P0_DELIVERY_REF='refs/heads/review/p0-private-source-staging-dec24'
P0_DELIVERY_PREFIX='review/p0-private-source-staging-dec24'
P0_DELIVERY_MANIFEST_SHA='a6457e6dceff261fcf1d3fb9206063e750b6ff6531995382af2567c127cfaae4'
P0_DELIVERY_MANIFEST_BLOB='ff6352b1d3d44dd80f7ee910f40395a78c601394'
P0_DELIVERY_MANIFEST_SIZE=2593
P0_DELIVERY_REPO='AngeliqueDawnbringer/dawnbringer.net'
P0_DELIVERY_PREDECESSOR='a9f5d687d85bedd4f108b0b452272446df39330988a5b35b1aed74f278a60b2d'
P0_DELIVERY_SIXTH_REV='3f2aab474f2583eb4e2c1079cc93669ec8dd577a22b5647fd82ce28e633ce4f0'
P0_DELIVERY_CUTOFF=1798250217
P0_DELIVERY_HOST_KEY=b'github.com ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl\n'

# Fixed full path inventory derived from independently reviewed package.
P0_DELIVERY_FILES=(('STAGING-ONLY.md', 1945, '88f385d250dea4d17a415e7110cba7473a2bb07873b84dc3c040298a20545114', '9e575c9bcfb3d3c986c209538d89d884ef0cc437'), ('build/Dawnbringer-P0-Drone1-Source-Review.zip', 124219, 'de8c302a34d29c0e17e24f159d81663375ea5f827433ae6692ceea9a36469645', 'd945bf8de96b988e7cac447a7fd76c295f2805cc'), ('commission/bundle/control-compose.yml', 1584, '670da5cfef6c1f0c626230fb3b0eb81ef0f2ffd79c237ab6c18ef953d97eb666', '5efecf3e3745fe2a522fe978e7207a2ced13e4d9'), ('commission/bundle/core_receipt.py', 19112, '4630eed096b6881beb19811565bac92f5c2f070f06a70458dce8db730e9026b1', '3aca196310b7313d9d4d6b8bcf3d3407ded613fb'), ('commission/bundle/receipt-compose.yml', 1735, '1003afc2fb4cd78d6d9b8f2e4bbd61f02ea03e07658b1712acf3024ae89202a5', 'e01bde600f19c1e62b705f0bc5355d249189d510'), ('commission/bundle/receipt-ingress.inc', 1830, 'a0babf9754d7b6bd0fc66c2da3a1a8a9cd15a6eb682ccebf7f49fb789a540736', '67f382e684c489c59511e5c47660cfd6ae9b2a7b'), ('commission/bundle/receipt-migration.sql', 5932, 'f359d82fe98db235a2cb90ca28463262b02c96180800e92d15530cdfad9db461', 'a3e5d7c801546c33920df2e49c9acfa8e262ee02'), ('commission/bundle/receipt-rollback.sql', 559, '39c1589a90d8cd8b90b8852f205d1c16fc0077292ba1f0e2e1f0f9a417fc9e44', 'f14fabdcc07f6cc0c7ed7a506318418260df9a92'), ('commission/bundle/receipt-zone.conf', 220, 'd4c18e3ac252547b434d4bba4a7a9dfe21a07be17221d1a160711cfdd826dd40', '969ee49a11ebd1fd137848cd2a27fe140dc89cee'), ('commission/commission_p0_services.py', 40263, '75d256cec1887383a679defbe14523270289344ae55ea7166b9f522eb52d0684', 'c4a14696d6e3656dc47acb1e9da5678c0e015666'), ('commission/proxy-compose.review.yml', 839, '605411fa6ac0b70dc4e4cf46eec51820cb96eb02bdd49ddbd40ce5933bcbe521', '8036b68ac4815ae44f80ac9aa1b9788c349a4a59'), ('commission/test_commission_p0_services.py', 11101, '74843c8b4e21928f30acd883da747bd508d4092dda5b03fd8b1e996398f90d33', 'aa6c4ec511e2e05e34e227f5f7d8a40b347205c0'))

def p0_stage_manifest(raw):
    import hashlib,json
    if len(raw)!=P0_DELIVERY_MANIFEST_SIZE or hashlib.sha256(raw).hexdigest()!=P0_DELIVERY_MANIFEST_SHA:raise ValueError('private P0 manifest hash')
    obj=json.loads(raw);expected=dict(schema='dawn-private-p0-source-stage-v1',repository=P0_DELIVERY_REPO,prefix=P0_DELIVERY_PREFIX,purpose='one-time-private-source-staging-only',expires=P0_DELIVERY_CUTOFF,deployment_authority=False,files=[dict(path=p,size=n,sha256=h,git_blob_sha1=b) for p,n,h,b in P0_DELIVERY_FILES])
    if obj!=expected or json.dumps(obj,sort_keys=True,separators=(',',':')).encode()!=raw:raise ValueError('private P0 manifest shape')
    return obj

def p0_stage_tree(raw):
    # Complete exact subtree inventory. Reject symlinks, submodules, extra
    # files, modes and arbitrary paths even if named by the remote repository.
    expected={P0_DELIVERY_PREFIX+'/MANIFEST.json':P0_DELIVERY_MANIFEST_BLOB,**{P0_DELIVERY_PREFIX+'/'+p:b for p,_,_,b in P0_DELIVERY_FILES}}
    got={}
    for row in raw.split(b'\0'):
        if not row:continue
        meta,name=row.decode('ascii').split('\t');mode,kind,blob=meta.split(' ')
        if name in got or mode!='100644' or kind!='blob' or expected.get(name)!=blob:raise ValueError('private P0 subtree mismatch')
        got[name]=blob
    if got!=expected:raise ValueError('private P0 subtree incomplete')
    return got

def p0_stage_blob(path,raw):
    import hashlib
    if path=='MANIFEST.json':p0_stage_manifest(raw);return
    matches=[(n,h,b) for p,n,h,b in P0_DELIVERY_FILES if p==path]
    if len(matches)!=1:raise ValueError('private P0 file path')
    n,h,b=matches[0]
    if len(raw)!=n or hashlib.sha256(raw).hexdigest()!=h or hashlib.sha1(b'blob '+str(n).encode()+b'\0'+raw).hexdigest()!=b:raise ValueError('private P0 exact blob mismatch')

def p0_private_git_fetch(temp,key,known,commit,run=None):
    """Fixed private website-repo read only, no checkout or remote execution.
    No caller-controlled URL/ref/blob list and no credential discovery.
    """
    import os,subprocess,resource,re,stat
    from pathlib import Path
    if commit!=P0_DELIVERY_COMMIT or type(commit) is not str or not re.fullmatch('[a-f0-9]{40}',commit):raise ValueError('private P0 exact commit required')
    if key!=Path('/opt/dawn-web/deploy') or known!=Path('/opt/dawn-web/known_hosts'):raise ValueError('private P0 fixed credential selectors')
    ks=key.lstat();ns=known.lstat()
    if not (key.resolve(strict=True)==key and known.resolve(strict=True)==known and stat.S_ISREG(ks.st_mode) and stat.S_ISREG(ns.st_mode) and ks.st_uid==ns.st_uid==0 and ks.st_nlink==ns.st_nlink==1 and stat.S_IMODE(ks.st_mode) in (0o400,0o600) and not ns.st_mode&0o022 and ns.st_size==len(P0_DELIVERY_HOST_KEY) and known.read_bytes()==P0_DELIVERY_HOST_KEY):raise ValueError('private P0 existing deploy identity or host pin')
    # The private key is never read, copied, exported, output or supplied to
    # another host. Existing SSH executable reads its already configured path.
    env={'PATH':'/usr/bin:/bin','HOME':'/nonexistent','XDG_CONFIG_HOME':'/nonexistent','LC_ALL':'C.UTF-8','GIT_CONFIG_NOSYSTEM':'1','GIT_CONFIG_GLOBAL':'/dev/null','GIT_TERMINAL_PROMPT':'0','GIT_ALLOW_PROTOCOL':'ssh','GIT_SSH_VARIANT':'ssh','GIT_SSH_COMMAND':'/usr/bin/ssh -F /dev/null -i /opt/dawn-web/deploy -o IdentitiesOnly=yes -o IdentityAgent=none -o BatchMode=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile=/opt/dawn-web/known_hosts -o GlobalKnownHostsFile=/dev/null -o ConnectTimeout=10'}
    scratch=temp/'repo.git'
    def limits():resource.setrlimit(resource.RLIMIT_FSIZE,(64*1024**2,64*1024**2))
    def fixed(args,limit=32768,timeout=30):
        if run is not None:return run(args,limit,timeout,env)
        # Bounded captured files, not raw stdout/stderr in logs/chat.
        with (temp/'stdout.tmp').open('wb+') as out,(temp/'stderr.tmp').open('wb+') as err:
            r=subprocess.run(['/usr/bin/git',*args],env=env,stdin=subprocess.DEVNULL,stdout=out,stderr=err,timeout=timeout,check=False,preexec_fn=limits)
            if r.returncode!=0 or out.tell()>limit or err.tell()>65536:raise ValueError('private P0 fixed fetch/read held')
            out.seek(0);return out.read(limit+1)
    fixed(['init','--bare','--template=','--object-format=sha1',str(scratch)])
    git=['--git-dir='+str(scratch),'-c','core.hooksPath=/dev/null','-c','protocol.file.allow=never','-c','protocol.ext.allow=never','-c','protocol.https.allow=never']
    fixed([*git,'fetch','--depth=1','--no-tags','--no-recurse-submodules','--no-write-fetch-head','git@github.com:'+P0_DELIVERY_REPO+'.git','+'+P0_DELIVERY_REF+':refs/dawn/private-p0-source-stage'],timeout=90)
    actual=fixed([*git,'rev-parse','refs/dawn/private-p0-source-stage^{commit}'],128).decode('ascii').strip()
    if actual!=commit:raise ValueError('private P0 immutable review ref drift')
    p0_stage_tree(fixed([*git,'ls-tree','-r','-z',commit,'--',P0_DELIVERY_PREFIX],32768))
    out={}
    for name,n,blob in [('MANIFEST.json',P0_DELIVERY_MANIFEST_SIZE,P0_DELIVERY_MANIFEST_BLOB),*((p,n,b) for p,n,_,b in P0_DELIVERY_FILES)]:
        raw=fixed([*git,'cat-file','blob',blob],n)
        p0_stage_blob(name,raw);out[name]=raw
    return out

def p0_private_stage_once(g,fetch=p0_private_git_fetch):
    """Prospective next receiver site-only data delivery, disabled pending pin.
    Separate exact installed seventh and preceding #229 chain required.
    No code execution, deployment, registry, approval or recipient expansion.
    """
    import contextlib,os,stat,tempfile,re
    from pathlib import Path
    if not P0_DELIVERY_AUTHORIZED or not isinstance(P0_DELIVERY_COMMIT,str) or not re.fullmatch('[a-f0-9]{40}',P0_DELIVERY_COMMIT):return 'held-private-source-pin-required'
    req=g['require'];read=g['core_fixed'];write=g['core_write'];encode=g['core_encode'];sha=g['core_hash'];root=g['DEV']/'core-receiver';dev=g['DEV'];exists=os.path.lexists
    staged=root/'private-p0-source-stage';pending=root/'private-p0-source-stage.pending';done=root/'private-p0-source-stage.done'
    def scope():
        req(g['core_dir'](root)==root,'Private source root metadata')
        deadline=g['core_deadline']();req(int(g['time'].time())<deadline<=P0_DELIVERY_CUTOFF and g['core_local_roles']()==('website','api','broker'),'Fixed cohost P0 stage scope/window')
        installed=read(dev/'dev.py',262144,0o700);req(installed==read(Path(g['__file__']).resolve(),262144) and sha(installed)!=P0_DELIVERY_PREDECESSOR and g['CORE_SEVENTH_PREVIOUS']==P0_DELIVERY_PREDECESSOR,'Exact installed staging successor required')
        # Seventh helper/paths are part of the future reviewed successor, not
        # a source supplied by the private package. Unknown helper holds.
        chain=g['core_seventh_receipt'](root,installed,deadline)
        prev=read(root/'private-stage-next.previous',262144,0o600);sixth=g['core_sixth_receipt'](root,prev,deadline)
        req(sha(prev)==P0_DELIVERY_PREDECESSOR and sixth['revision']==P0_DELIVERY_SIXTH_REV and sixth['run_number']==229 and chain['predecessor_sha256']==P0_DELIVERY_PREDECESSOR and chain['receiver_sha256']==sha(installed) and chain['deadline']==deadline,'Exact current sixth lineage required')
        req(read(dev/'release-window',32,0o600).decode().strip()==str(deadline) and not any(exists(g['PATCH_PATH'].parent/(r+'.pending')) for r in ('web','api')),'Original stage opt-in/role switch held')
        return dict(schema='dawn-private-p0-source-staging-receipt-v1',purpose='one-time-private-source-staging-only',repository=P0_DELIVERY_REPO,commit=P0_DELIVERY_COMMIT,manifest_sha256=P0_DELIVERY_MANIFEST_SHA,node_sha256=g['core_node'](),receiver_sha256=sha(installed),deadline=deadline,files=len(P0_DELIVERY_FILES)+1,bytes=P0_DELIVERY_MANIFEST_SIZE+sum(n for _,n,_,_ in P0_DELIVERY_FILES),deployment_authority=False,status='staged-private-source-only')
    def verify_stage():
        req(g['core_dir'](staged)==staged,'Private stage directory')
        entries={p.relative_to(staged).as_posix() for p in staged.rglob('*') if p.is_file()}
        expect={'MANIFEST.json',*(p for p,_,_,_ in P0_DELIVERY_FILES)}
        req(entries==expect,'Private stage unexpected file')
        directories={str(Path(p).parent) for p in expect};directories|={str(parent) for p in expect for parent in Path(p).parents}
        for p in staged.rglob('*'):
            st=p.lstat();req(not stat.S_ISLNK(st.st_mode) and (stat.S_ISDIR(st.st_mode) or stat.S_ISREG(st.st_mode)),'Private staged file metadata')
            if stat.S_ISDIR(st.st_mode):req(p.relative_to(staged).as_posix() in directories and g['core_dir'](p)==p,'Private staged directory metadata')
        for name in expect:p0_stage_blob(name,read(staged/name,P0_DELIVERY_MANIFEST_SIZE if name=='MANIFEST.json' else next(n for p,n,_,_ in P0_DELIVERY_FILES if p==name),0o600))
    with contextlib.ExitStack() as locks:
        for p in (dev/'agent.lock',Path('/run/dawn-patch.lock'),Path('/run/dawn-new.lock')):locks.enter_context(g['core_lock'](p))
        binding=scope();raw=encode(binding)+b'\n'
        if exists(done):
            req(not exists(pending) and read(done,4096,0o600)==raw,'Private stage completion drift');verify_stage();return 'already-staged-private-source-only'
        if exists(pending):req(read(pending,4096,0o600)==raw,'Private stage pending scope drift')
        else:req(not exists(staged),'Unapproved existing private source stage');write(pending,raw)
        if not exists(staged):
            with tempfile.TemporaryDirectory(prefix='.p0-private-source-',dir=root) as work:
                temp=Path(work);g['core_dir'](temp);blobs=fetch(temp,Path('/opt/dawn-web/deploy'),Path('/opt/dawn-web/known_hosts'),P0_DELIVERY_COMMIT)
                candidate=temp/'staged';candidate.mkdir(mode=0o700)
                req(set(blobs)=={'MANIFEST.json',*(p for p,_,_,_ in P0_DELIVERY_FILES)},'Private source stage inventory')
                for name,data in sorted(blobs.items()):
                    p0_stage_blob(name,data);dest=candidate/name;directory=candidate
                    for part in Path(name).parts[:-1]:
                        directory=directory/part
                        if not exists(directory):directory.mkdir(mode=0o700)
                        req(g['core_dir'](directory)==directory,'Private temporary directory metadata')
                    write(dest,data)
                req(scope()==binding and read(pending,4096,0o600)==raw and not exists(staged),'Private stage scope changed before copy')
                candidate.rename(staged)
                fd=os.open(root,os.O_DIRECTORY|os.O_NOFOLLOW)
                try:os.fsync(fd)
                finally:os.close(fd)
        verify_stage();req(scope()==binding and not exists(done) and read(pending,4096,0o600)==raw,'Private stage receipt scope changed')
        pending.rename(done);fd=os.open(root,os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(fd)
        finally:os.close(fd)
        req(read(done,4096,0o600)==raw,'Private stage completion readback')
        return 'staged-private-source-only'

def core_site_tick():
    # The independent website timer may check for its own exact trusted
    # successor after the poll releases its site/patch locks (even on hold).
    # Existing site-only predecessors need an independently approved bootstrap;
    # adding this call cannot retroactively update a receiver already running.
    require('website' in core_local_roles(),'Website tick requires installed role')
    try:
        # Completed sixth observation and seventh staged source stay immutable.
        # Do not repeat, rebind or execute the earlier private package.
        core_tick_capture('website')
        return poll()
    finally:check_window_update()

"""Exact Blue API-core source transaction, review-only. No CLI/automatic activation.
The installer must embed this fixed adapter only after its exact signed chain.
"""
import hashlib,json,os,re,time,subprocess as sp,stat,tempfile
from pathlib import Path
_blue_CUTOFF=1798250217
_blue_OLD='faad57c278f20ec43b6c4d97c82221dac96d14a28d14c90cc769ebd6e5f72431'
_blue_TARGET='3faa880421cb2d4cd550b40fe57b1d5e9278741ad580f4b4e04d1a2dee3ffef1'
_blue_TREE='b0195614bdbdac89c96b1ff42bc8b82d4d44c8dbe23090cb55f07ce06c7a08c9'
_blue_REF='refs/heads/review/api-broker-source-dec24'
_blue_BROKER_BLOB='2907b6b5eff211a9a881d5150e3523341ff3e591b95d64eea30871a6fc90b67d'
_blue_PARENT_RECEIVER='6eb29211b65436883abb679e84e173988999cf45ccb5e6b3fc4936e9315c8112'
_blue_ROLES=('public','broker','observer')
_blue_OLD_HASHES={'basic.py':'38ee4303065ea43f385773c3b694892ef6a5e2f8a6c85733586d65ab57fa5d87',
'broker.py':'a612028b018fc057ae91e973f82b62891830524e9f9aa58518fa4745bb0005ff',
'observe.py':'d3b966ed8d4e323657cd320521d64711c6268b0858b3f40880327f9184bb48dc',
'pgstore.py':'38c3f495dfb158fb0da85da0f7ff3d2899f311b141796b2f72ad8297c3d4221e'}
_blue_NEW_HASHES=dict(_blue_OLD_HASHES,**{'broker.py':'a11bed220fcbf3dbc0aaa217a9c5afb8cd6c46bf0324df919e67423d0c30fa08'})
_blue_PREFIX='api-source-transition-v1'
_blue_PROXY_MOUNT_FORMAT='{{range .Mounts}}{{if eq .Destination "/proxy-token"}}{{.Type}}|{{.Source}}|{{.RW}}{{end}}{{end}}'
_blue_PROXY_ENV_FORMAT='{{range .Config.Env}}{{if eq (index (split . "=") 0) "DAWN_PROXY_TOKEN_FILE"}}{{println .}}{{end}}{{end}}'
_blue_PROXY_CHECK="from pathlib import Path; import os; assert os.environ.get('DAWN_PROXY_TOKEN_FILE')=='/proxy-token'; f=Path('/proxy-token').open('rb'); b=f.read(4097); assert 0<len(b)<=4096 and b.strip() and b.strip().isascii(); print('ok')"
_blue_API_SOURCE_REVIEW_AUTHORIZED=False
class _blue_Hold(RuntimeError):pass
def _blue_require(ok,msg):
    if not ok:raise _blue_Hold(msg)
def _blue_canon(v):return json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()+b'\n'
def _blue_sha(v):return hashlib.sha256(v).hexdigest()
def _blue_hex64(v):return type(v) is str and re.fullmatch('[a-f0-9]{64}',v) is not None
def _blue_image(v):return type(v) is str and re.fullmatch('sha256:[a-f0-9]{64}',v) is not None
def _blue_tag(v):return type(v) is str and re.fullmatch('dawn-api-local:(?:[a-f0-9]{40}|[a-f0-9]{64}|patch-current|dev-blue|dev-green)',v) is not None
def _blue_next_tag(old):return 'dawn-api-local:dev-green' if old=='dawn-api-local:dev-blue' else 'dawn-api-local:dev-blue'
def _blue_exact_snapshot(value):
    keys={'revision','roles','standby','recovery_done_sha256','permanent_done_sha256','workers_config_sha256','authority_sha256','proxy_ok','healthy'}
    _blue_require(type(value) is dict and set(value)==keys and value['revision'] in (_blue_OLD,_blue_TARGET) and type(value['proxy_ok']) is bool and type(value['healthy']) is bool,
            'Invalid exact core snapshot')
    _blue_require(all(_blue_hex64(value[k]) for k in ('standby','recovery_done_sha256','permanent_done_sha256','workers_config_sha256','authority_sha256')),'Invalid historical core evidence')
    _blue_require(type(value['roles']) is dict and set(value['roles'])==set(_blue_ROLES),'Invalid core role set')
    for row in value['roles'].values():
        _blue_require(type(row) is dict and set(row)=={'id','image','tag','source_sha256','running','healthy'} and type(row['running']) is bool and type(row['healthy']) is bool and _blue_hex64(row['id']) and _blue_image(row['image']) and _blue_tag(row['tag']) and _blue_hex64(row['source_sha256']),'Invalid core role evidence')
    _blue_require(len({x['id'] for x in value['roles'].values()})==3,'Duplicate core role')
    return value
def _blue_source_digest(files):return _blue_sha(_blue_canon(files))
def _blue_history(v):return {k:v[k] for k in ('standby','recovery_done_sha256','permanent_done_sha256','workers_config_sha256','authority_sha256')}
def _blue_uniform(v,rev,img=None,expected_tag=None):
    v=_blue_exact_snapshot(v)
    must=_blue_source_digest(_blue_OLD_HASHES if rev==_blue_OLD else _blue_NEW_HASHES)
    _blue_require(v['revision']==rev and v['healthy'] is True and v['proxy_ok'] is True and all(x['running'] and x['healthy'] for x in v['roles'].values()) and len({x['image'] for x in v['roles'].values()})==1 and len({x['tag'] for x in v['roles'].values()})==1
            and all(x['source_sha256']==must for x in v['roles'].values()),'Mixed or unknown core runtime')
    pair=(v['roles']['broker']['image'],v['roles']['broker']['tag'])
    _blue_require((img is None or pair[0]==img) and (expected_tag is None or pair[1]==expected_tag),'Unexpected core image or tag')
    return pair
def _blue_valid_journal(a,j):
    _blue_require(type(a) is dict and type(j) is dict and set(j)=={'schema','attempt_sha256','old_tag','new_tag','history','old_role_ids'},
            'Invalid core source journal')
    _blue_require(set(a)=={'schema','predecessor','successor','old_image','new_image','recovery_done_sha256','permanent_done_sha256','deadline','started'}
        and a['schema']=='dawn-api-exact-source-transition-v1' and a['predecessor']==_blue_OLD and a['successor']==_blue_TARGET and _blue_image(a['old_image'])
        and _blue_image(a['new_image']) and a['old_image']!=a['new_image'] and a['deadline']==_blue_CUTOFF and type(a['started']) is int and 0<a['started']<_blue_CUTOFF,
        'Invalid core source attempt')
    _blue_require(j['schema']=='dawn-api-core-source-journal-v1' and j['attempt_sha256']==_blue_sha(_blue_canon(a))
        and _blue_tag(j['old_tag']) and j['new_tag']==_blue_next_tag(j['old_tag']) and j['new_tag']!=j['old_tag'],'Invalid core rollback anchor')
    _blue_require(type(j['history']) is dict and set(j['history'])=={'standby','recovery_done_sha256','permanent_done_sha256','workers_config_sha256','authority_sha256'}
            and all(_blue_hex64(x) for x in j['history'].values()) and j['history']['recovery_done_sha256']==a['recovery_done_sha256']
            and j['history']['permanent_done_sha256']==a['permanent_done_sha256'],'Invalid historical receipt binding')
    _blue_require(type(j['old_role_ids']) is dict and set(j['old_role_ids'])==set(_blue_ROLES) and all(_blue_hex64(x) for x in j['old_role_ids'].values())
            and len(set(j['old_role_ids'].values()))==3,'Invalid old role IDs')
def _blue_valid_terminal(a,j,d,r):
    _blue_valid_journal(a,j)
    if d is not None:
        _blue_require(r is None and type(d) is dict and type(d.get('verified')) is int and d==dict(a,verified=d['verified'])
            and a['started']<=d['verified']<_blue_CUTOFF,'Invalid committed source receipt')
    if r is not None:
        _blue_require(d is None and type(r) is dict and type(r.get('verified')) is int and r==dict(schema='dawn-api-core-source-rollback-v1',
             attempt_sha256=_blue_sha(_blue_canon(a)),journal_sha256=_blue_sha(_blue_canon(j)),verified=r['verified'])
             and a['started']<=r['verified'],'Invalid rollback receipt')
def _blue_known_mixed(v,a,j):
    v=_blue_exact_snapshot(v)
    _blue_require(_blue_history(v)==j['history'] and v['proxy_ok'] is True,'Historical standby, proxy or authority drift')
    for row in v['roles'].values():
        old=row['image']==a['old_image'] and row['tag']==j['old_tag'] and row['source_sha256']==_blue_source_digest(_blue_OLD_HASHES)
        new=row['image']==a['new_image'] and row['tag']==j['new_tag'] and row['source_sha256']==_blue_source_digest(_blue_NEW_HASHES)
        _blue_require(old or new,'Unknown image/source drift; do not restore blindly')
    return v
def _blue_restore_old(host,store,a,j,clock):
    # No forward activation from a pending receipt, even before expiry.
    _blue_valid_journal(a,j)
    _blue_require(host.tag_image(j['old_tag'])==a['old_image'],'Exact old rollback tag missing')
    v=_blue_known_mixed(host.snapshot(require_healthy=False),a,j)
    for role in reversed(_blue_ROLES):
        if v['roles'][role]['image']==a['new_image'] or not v['roles'][role]['running'] or not v['roles'][role]['healthy']:host.switch(role,j['old_tag'],a['old_image'])
    host.set_marker(_blue_OLD)
    v=host.snapshot();_blue_require(_blue_history(v)==j['history'],'Historical standby changed during rollback')
    _blue_uniform(v,_blue_OLD,a['old_image'],j['old_tag'])
    host.verify_health()
    when=int(clock());_blue_require(when>=a['started'],'Invalid rollback clock')
    store.put('rolled-back',dict(schema='dawn-api-core-source-rollback-v1',attempt_sha256=_blue_sha(_blue_canon(a)),journal_sha256=_blue_sha(_blue_canon(j)),verified=when))
    return 'rolled-back'
def _blue_transact(host,store,clock=time.time,authorized=False):
    a,j,d,r=(store.get(k) for k in ('attempt','journal','done','rolled-back'))
    if any(v is not None for v in (a,j,d,r)):
        _blue_require(a is not None and j is not None,'Incomplete source journal; hold')
        _blue_valid_terminal(a,j,d,r)
        if d is not None or r is not None:
            _blue_require((d or r)['verified']<=int(clock()),'Future terminal receipt')
            v=host.snapshot();_blue_require(_blue_history(v)==j['history'],'Historical standby drift')
            _blue_uniform(v,_blue_TARGET if d is not None else _blue_OLD,a['new_image'] if d is not None else a['old_image'],j['new_tag'] if d is not None else j['old_tag'])
            host.verify_health()
            return 'verified' if d is not None else 'rolled-back'
        return _blue_restore_old(host,store,a,j,clock)
    if not authorized:return 'disabled'
    now=int(clock());_blue_require(0<now<_blue_CUTOFF and host.authorized_predecessor() is True,'Original source authorization held')
    before=host.snapshot();old_img,old_tag=_blue_uniform(before,_blue_OLD)
    _blue_require(host.tag_image(old_tag)==old_img,'Rollback image not pinned')
    host.verify_health()
    new_tag=_blue_next_tag(old_tag);new_img=host.prepare(new_tag,old_img)
    _blue_require(_blue_image(new_img) and new_img!=old_img and host.tag_image(new_tag)==new_img,'Invalid immutable candidate')
    _blue_require(host.snapshot()==before and host.tag_image(old_tag)==old_img and host.authorized_predecessor() is True,'Source or authority drift before switch')
    started=int(clock());_blue_require(now<=started<_blue_CUTOFF,'Original deadline closed')
    a=dict(schema='dawn-api-exact-source-transition-v1',predecessor=_blue_OLD,successor=_blue_TARGET,old_image=old_img,new_image=new_img,
           recovery_done_sha256=before['recovery_done_sha256'],permanent_done_sha256=before['permanent_done_sha256'],deadline=_blue_CUTOFF,started=started)
    j=dict(schema='dawn-api-core-source-journal-v1',attempt_sha256=_blue_sha(_blue_canon(a)),old_tag=old_tag,new_tag=new_tag,history=_blue_history(before),
           old_role_ids={k:v['id'] for k,v in before['roles'].items()})
    _blue_valid_journal(a,j)
    # Journal before attempt: incomplete pre-mutation pair is a hold, never authority.
    store.put('journal',j);store.put('attempt',a)
    try:
        _blue_require(int(clock())<_blue_CUTOFF and host.snapshot()==before and host.tag_image(old_tag)==old_img and host.tag_image(new_tag)==new_img,'Pre-mutation drift')
        for role in _blue_ROLES:host.switch(role,new_tag,new_img)
        host.verify_health();host.set_marker(_blue_TARGET)
        after=host.snapshot();_blue_require(_blue_history(after)==_blue_history(before),'Historical standby changed during switch')
        _blue_uniform(after,_blue_TARGET,new_img,new_tag)
        verified=int(clock());_blue_require(started<=verified<_blue_CUTOFF,'Original deadline closed before commit')
        d=dict(a,verified=verified);store.put('done',d)
    except BaseException:
        # If durable completion exists, never guess whether to overwrite it.
        if store.get('done') is not None:raise _blue_Hold('Completion uncertain; inspect immutable receipt')
        _blue_restore_old(host,store,a,j,clock)
        raise
    return 'verified'

class _blue_FixedStore:
    """Root-owned exact local receipt files under existing DEV; no arbitrary path."""
    def __init__(self,g):
        self.g=g;self.root=g['core_dir'](g['DEV'])
    def path(self,k):
        _blue_require(k in ('attempt','journal','done','rolled-back'),'Unknown source receipt')
        return self.root/(_blue_PREFIX+'.'+k)
    def get(self,k):
        p=self.path(k)
        if not os.path.lexists(p):return None
        raw=self.g['core_fixed'](p,16384,0o600);v=json.loads(raw)
        _blue_require(_blue_canon(v)==raw,'Noncanonical source receipt')
        return v
    def put(self,k,v):
        p=self.path(k);raw=_blue_canon(v)
        fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,'wb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
        d=os.open(p.parent,os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(d)
        finally:os.close(d)
        _blue_require(self.get(k)==v,'Source receipt readback mismatch')

class _blue_FixedInstallerHost:
    """Only existing reviewed source-overlay methods and fixed service scope.

    This adapter must be embedded with exact post-#52 receiver, verifier, locks
    and independently reviewed host commissioning. It is not a generic executor.
    """
    def __init__(self,g):
        self.g=g;self.dev=g['DEV'];self.state=Path('/var/lib/dawn-api');self.conf=Path('/etc/dawn-api')
        api=g['API'];self.src=(api/'current').resolve(strict=True)
        _blue_require(self.src.parent==api/'releases' and (api/'.managed').is_file() and not (self.dev/'worker').exists(),'Managed API host required')
        os.environ.update(STATE=str(self.state),WEB_GID=(self.conf/'web-gid').read_text().strip(),
            GIT_SSH_COMMAND=f'ssh -F /dev/null -i {api}/deploy -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile={api}/known_hosts -o GlobalKnownHostsFile=/dev/null -o ConnectTimeout=10')
        self.git=('git','--no-replace-objects','-C',str(self.src))
        self.dc=('docker','compose','--env-file','/dev/null','-p','dawn-api','-f',str(self.src/'debian/compose.yaml'),'--profile','signed')
    def read(self,*args):return self.g['read'](*args)
    def run(self,*args):return self.g['run'](*args)
    def fixed(self,p,limit=65536,mode=None):return self.g['core_fixed'](p,limit,mode)
    def marker(self):return self.fixed(self.dev/'api-active',128,0o600).decode().strip()
    def tag_image(self,t):
        _blue_require(_blue_tag(t),'Unknown image tag')
        v=self.read('docker','image','inspect','-f','{{.Id}}',t);_blue_require(_blue_image(v),'Unknown image ID')
        return v
    def _no_pending(self):
        names=('api-failed','history-v1.attempt','policy-v1.attempt','mx.request','github-pilot-v1.attempt','github-pilot-v1.done')
        return not any(os.path.lexists(self.dev/n) for n in names) and not os.path.lexists(self.g['PATCH_PATH'].parent/'api.pending')
    def authorized_predecessor(self):
        self.g['core_root']()
        return (self._no_pending() and 'api' in self.g['core_local_roles']()
             and self.g['core_deadline']()==_blue_CUTOFF and self.fixed(self.dev/'release-window',32,0o600).strip()==str(_blue_CUTOFF).encode()
             and self.marker()==_blue_OLD and self.g['drone_recovery_status'](self.dev,self.state,self.conf,self.read)=='permanent_verified')
    def _role(self,role):
        _blue_require(role in _blue_ROLES,'Unexpected core role')
        cid=self.read(*self.dc,'ps','--all','-q',role);_blue_require(_blue_hex64(cid),'Expected one core service')
        fmt='{{.Id}}|{{.Image}}|{{.Config.Image}}|{{.State.Running}}|{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}|{{index .Config.Labels "com.docker.compose.project"}}|{{index .Config.Labels "com.docker.compose.service"}}'
        v=self.read('docker','inspect','--format',fmt,cid).split('|')
        _blue_require(len(v)==7 and v[0]==cid and _blue_image(v[1]) and _blue_tag(v[2]) and v[3] in ('true','false') and v[4] in ('healthy','unhealthy','starting','none') and v[5:]==['dawn-api',role],'Unknown core container')
        paths=['/app/'+p for p in _blue_OLD_HASHES]
        if v[3]=='true':lines=self.read('docker','exec',cid,'sha256sum',*paths).splitlines()
        else:
            # Stopped exact container: read only its immutable image in a
            # disposable isolated process; never infer a running service.
            lines=self.read('docker','run','--rm','--pull','never','--network','none','--read-only','--cap-drop','ALL',
                            '--security-opt','no-new-privileges','--entrypoint','/usr/bin/sha256sum',v[1],*paths).splitlines()
        _blue_require(len(lines)==len(paths),'Missing exact core source files')
        measured={}
        for p,line in zip(_blue_OLD_HASHES,lines):
            h,sep,path=line.partition('  ');_blue_require(_blue_hex64(h) and sep and path=='/app/'+p,'Unknown core source receipt');measured[p]=h
        return dict(id=cid,image=v[1],tag=v[2],source_sha256=_blue_source_digest(measured),running=v[3]=='true',healthy=v[4]=='healthy')
    def _proxy(self,broker):
        cid=broker['id']
        if (self.read('docker','inspect','--format',_blue_PROXY_MOUNT_FORMAT,cid)!='bind|/var/lib/dawn-api/proxy/broker|false' or
            self.read('docker','inspect','--format',_blue_PROXY_ENV_FORMAT,cid)!='DAWN_PROXY_TOKEN_FILE=/proxy-token'):return False
        if broker['running']:return self.read('docker','exec',cid,'python3','-I','-c',_blue_PROXY_CHECK)=='ok'
        # Old-only recovery if the known core stopped: no secret output or
        # hash. Inspect the same fixed host proof without following links.
        p=self.state/'proxy/broker'
        if p.resolve(strict=True)!=p:return False
        fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,'rb') as f:
            a=os.fstat(f.fileno())
            if not (stat.S_ISREG(a.st_mode) and a.st_uid in (0,32001) and a.st_nlink==1 and not a.st_mode&0o027 and 0<a.st_size<=4096):return False
            raw=f.read(4097);b=os.fstat(f.fileno())
        attrs=lambda st:(st.st_dev,st.st_ino,st.st_size,st.st_ctime_ns,st.st_mtime_ns,st.st_uid,st.st_mode)
        return bool(attrs(a)==attrs(b)==attrs(p.stat(follow_symlinks=False)) and len(raw)==a.st_size and raw.strip() and raw.strip().isascii())
    def _history(self):
        _blue_require(self._no_pending(),'Protected operation or independent patch held')
        base=self.state/'drone-standby'
        fp=self.fixed(base/'active',128).decode().strip();_blue_require(_blue_hex64(fp),'Unknown standby identity')
        order=base/'orders'/fp.upper()
        _blue_require(not any(os.path.lexists(order/n) for n in ('hold','held','retired')),'Standby veto')
        # Authority/fixed historical files are checked by the existing verifier
        # before mutation; compare exact same bytes thereafter. No identity,
        # policy, secret or raw receipt is emitted.
        read_owner=lambda p:self._read_authority(p)
        decision=read_owner(self.state/'decisions'/fp);_blue_require(decision.strip()==b'approve','Standby approval held')
        policy=read_owner(order/'policy') if os.path.lexists(order/'policy') else b'absent'
        old=self.fixed(base/'image',128).decode().strip();_blue_require(_blue_image(old),'Unknown standby image')
        cid=self.read('docker','ps','--no-trunc','-q','--filter','name=^/dawn-drone-standby$');_blue_require(_blue_hex64(cid),'Unknown standby service')
        status=self.read('docker','inspect','--format','{{.Image}} {{.State.Running}} {{.State.StartedAt}}',cid)
        _blue_require(re.fullmatch(re.escape(old)+' true [0-9T:Z.+-]+',status) is not None,'Standby image or state changed')
        fmt='{{range .Config.Env}}{{if eq (index (split . "=") 0) "DRONE_FP"}}{{println .}}{{end}}{{end}}'
        _blue_require(self.read('docker','inspect','--format',fmt,cid)=='DRONE_FP='+fp,'Standby identity changed')
        paths=tuple('/dawn-extension/'+n for n in ('standby.py','dawn_orders.py','release.json','prepare_order.py','github-prep.json','trigger_prepare.py','fleet_control.py','fleet_admin.py','permanent-prep.json','fleet-release-v2.json'))
        hashes=self.read('docker','exec',cid,'sha256sum',*paths).splitlines()
        _blue_require(len(hashes)==len(paths) and all(re.fullmatch('[a-f0-9]{64}  '+re.escape(p),h) for p,h in zip(paths,hashes)),'Unknown standby sources')
        origin=self.fixed(base/'original.inc');activated=self.fixed(base/'activated.inc');cfg=self.fixed(self.conf/'workers.inc')
        _blue_require(activated==cfg,'Standby ingress drift')
        recovery=self.fixed(self.dev/'drone-standby-v1.recovery.done',4096,0o600)
        permanent=self.fixed(self.dev/'drone-permanent-v3.done',4096,0o600)
        approval=self.fixed(self.dev/'migration-approval.json',65536,0o600)
        authority=_blue_sha(_blue_canon([_blue_sha(fp.encode()),_blue_sha(decision),_blue_sha(policy),_blue_sha(origin),_blue_sha(approval)]))
        return dict(standby=_blue_sha(_blue_canon([cid,status,hashes])),recovery_done_sha256=_blue_sha(recovery),
                    permanent_done_sha256=_blue_sha(permanent),workers_config_sha256=_blue_sha(cfg),authority_sha256=authority)
    def _read_authority(self,p):
        _blue_require(p.resolve(strict=True)==p,'Unsafe authority path')
        fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,'rb') as f:
            a=os.fstat(f.fileno());_blue_require(stat.S_ISREG(a.st_mode) and a.st_uid in (0,32001,32003) and a.st_nlink==1
                    and not a.st_mode&0o022 and 0<a.st_size<=16384,'Unsafe authority receipt')
            raw=f.read(16385);b=os.fstat(f.fileno())
        attrs=lambda st:(st.st_dev,st.st_ino,st.st_size,st.st_ctime_ns,st.st_mtime_ns,st.st_uid,st.st_mode)
        _blue_require(attrs(a)==attrs(b)==attrs(p.stat(follow_symlinks=False)) and len(raw)==a.st_size,'Authority receipt changed')
        return raw
    def snapshot(self,require_healthy=True):
        rev=self.marker();roles={k:self._role(k) for k in _blue_ROLES};h=self._history();p=self._proxy(roles['broker'])
        result=dict(revision=rev,roles=roles,proxy_ok=p,healthy=all(v['running'] and v['healthy'] for v in roles.values()),**h)
        if require_healthy:_blue_require(result['healthy'] and p,'Core/proxy health held')
        return _blue_exact_snapshot(result)
    def prepare(self,new_tag,old_img):
        _blue_require(_blue_tag(new_tag) and _blue_image(old_img),'Unexpected core build scope')
        remote='git@github.com:AngeliqueDawnbringer/dawnbringer-api.git'
        self.run(*self.git,'fetch','--quiet','--no-tags','--no-recurse-submodules',remote,'+'+_blue_REF+':refs/dawn/api-source-review')
        _blue_require(self.read(*self.git,'rev-parse','refs/dawn/api-source-review^{commit}')==_blue_TARGET and self.read(*self.git,'rev-parse',_blue_TARGET+'^{tree}')==_blue_TREE
             and self.read(*self.git,'rev-list','--parents','-n','1',_blue_TARGET)==_blue_TARGET+' '+_blue_OLD
             and self.read(*self.git,'diff','--name-status','--no-renames',_blue_OLD,_blue_TARGET)=='M\tbroker.py'
             and self.read(*self.git,'rev-parse',_blue_TARGET+':broker.py')==_blue_BROKER_BLOB,'Exact Blue source target changed')
        previous=self.snapshot();prior,base=_blue_uniform(previous,_blue_OLD,old_img)
        _blue_require(new_tag==_blue_next_tag(base) and self.tag_image(base)==prior,'Old source rollback tag changed')
        self.g['source_capacity'](prior);self.g['development_space']()
        with tempfile.TemporaryDirectory(dir=self.dev) as temp:
            path=Path(temp)
            for name,h in _blue_NEW_HASHES.items():
                data=sp.check_output([*self.git,'show',_blue_TARGET+':'+name],timeout=20)
                _blue_require(_blue_sha(data)==h,'Exact Blue four-file source mismatch');(path/name).write_bytes(data)
            dockerfile=path/'Dockerfile.dawn-source';dockerfile.write_text(self.g['source_dockerfile']('api',base))
            self.run('docker','build','--builder','default','--pull=false','--network=none','-t',new_tag,'-f',dockerfile,temp)
        self.g['development_space']();candidate=self.tag_image(new_tag)
        self.g['source_verify'](prior,candidate)
        self.run('docker','run','--rm','--pull','never','--network','none','--read-only','--cap-drop','ALL',candidate,'python3','-c',
                 'import basic,broker,observe,pgstore; assert callable(basic.application) and callable(broker.worker_api)')
        return candidate
    def switch(self,role,t,img):
        _blue_require(role in _blue_ROLES and _blue_tag(t) and self.tag_image(t)==img,'Unexpected source switch scope')
        os.environ['DAWN_REV']=t.partition(':')[2]
        self.run(*self.dc,'up','-d','--wait','--wait-timeout','100','--no-build','--no-deps','--force-recreate',role)
        v=self._role(role);_blue_require(v['image']==img and v['tag']==t and v['running'] and v['healthy'],'Wrong core service after switch')
    def set_marker(self,rev):
        _blue_require(rev in (_blue_OLD,_blue_TARGET),'Unknown source marker')
        self.g['core_write'](self.dev/'api-active',(rev+'\n').encode())
        _blue_require(self.marker()==rev,'Source marker readback')
    def verify_health(self):
        p=('curl','-qfsS','--max-time','10','--unix-socket',str(self.state/'sockets/public/http.sock'))
        _blue_require(json.loads(self.read(*p,'http://localhost/health'))['status']=='ok','API health held')
        _blue_require('online' in json.loads(self.read(*p,'http://localhost/v1/basic/amp/status'))['items'][0],'Worker status held')
        for role in ('broker','drone-standby'):
            code=self.read('curl','-qsS','--max-time','10','--unix-socket',str(self.state/'sockets'/role/'http.sock'),'-o','/dev/null','-w','%{http_code}','-d','{}','http://localhost/exchange')
            _blue_require(code=='403','Private deny path held')

def _blue_review_tick(g):
    """Fixed role entry under existing lock order; disabled in this review."""
    if not _blue_API_SOURCE_REVIEW_AUTHORIZED:return 'disabled'
    import contextlib
    with contextlib.ExitStack() as locks:
        locks.enter_context(g['core_lock'](g['DEV']/'agent.lock'))
        for name in ('dawn-patch','dawn-api-bootstrap','dawn-api-admin'):
            locks.enter_context(g['core_lock'](Path('/run')/(name+'.lock')))
        # Refuse executing a downloaded/uninstalled copy. The exact fourth
        # receipt binds the running script bytes to the immutable #52 chain.
        root=g['core_dir'](g['DEV']/'core-receiver')
        installed=g['core_fixed'](g['DEV']/'dev.py',262144,0o700)
        _blue_require(installed==g['core_fixed'](Path(g['__file__']).resolve(),262144) and _blue_sha(installed)!=_blue_PARENT_RECEIVER,
                'Exact installed Blue receiver required')
        g['core_fifth_receipt'](root,installed,_blue_CUTOFF)
        _blue_require('api' in g['core_local_roles'](),'Managed API role required')
        return _blue_transact(_blue_FixedInstallerHost(g),_blue_FixedStore(g),authorized=_blue_API_SOURCE_REVIEW_AUTHORIZED)


def _website_compose_compat_factory():
    """Exact observed CACHE_REV website historical Compose read-only compatibility.
    Source-only helper; no deploy or file write. Actual fixed labels independently
    observed and exact historical Git bytes checked before preparing this code.
    """
    import re
    from pathlib import Path
    # new.py's original database installation; later source and FPM/cache changes
    # intentionally did not recreate db-web.
    DB_ORIGINAL='922e1067474c0e9a7ca153755293b38cade5f82d'
    FPM_ORIGINAL='fd453edee6ad92dc6bfdaf00a56f3894842a5a5b'
    FPM='f01bcac289bb8c4f6815af16aace20814d292aa3'
    CACHE='e2f1b9ff49aa68e35e02166d7b13ba772eee4f4b'
    SAVE='before-fpm-1797970915106930475'
    PINS={DB_ORIGINAL:'a312910f5d83098615af6160765eb835ec5a87b07efed4f2bad1d264d9dfed98',FPM:'054c4acbb29ff4bf73e54d187eaa8bf01c5413a1b185c3dcd71fc5adf9e20e8f',CACHE:'054c4acbb29ff4bf73e54d187eaa8bf01c5413a1b185c3dcd71fc5adf9e20e8f'}
    DB_BINDS={'schema.sql':'5ff346e4c4ac81c898f163a9546148a79f152e4d9bd66ce435494ae7cbf8f8e9','init.sh':'780378494aa4e493e0d8c289f70847555f7900ffa252453e22da5ad16ea994b0'}
    OVERRIDE={'services':{'cache':{'image':'dawn-patch-cache:active'}}}
    IMAGE=re.compile(r'sha256:[a-f0-9]{64}\Z')
    def require(ok,message):
        if not ok:raise RuntimeError(message)
    def checked_website_compose(service,row,base,read_fixed,hashed,secure_dir,parse_json,base_root,patch_root):
        """Use only after core_container validated actual role/service/image.
        Caller provides trusted fixed root-only readers and exact CACHE baseline.
        There is no wildcard, label-derived file path, or alternate fallback.
        """
        require(base==base_root/CACHE/'stack/compose.yaml' and service in ('website','cache','publisher','db-web'),'Unexpected running Compose reference')
        paths={rev:base_root/rev/'stack/compose.yaml' for rev in PINS};save=base_root/SAVE
        choices={
            'website':(CACHE,[paths[CACHE]],('dawn-web-website','dawn-web-website:latest')),
            'cache':(CACHE,[paths[CACHE],patch_root/'cache.json'],('dawn-patch-cache:active',)),
            'publisher':(FPM,[paths[FPM],save/'cache.json'],('dawn-web-publisher','dawn-web-publisher:latest')),
            'db-web':(DB_ORIGINAL,[paths[DB_ORIGINAL]],('postgres:17-bookworm',)),
        }
        rev,files,tags=choices[service]
        require(row['config_files']==','.join(str(p) for p in files) and row['tag'] in tags and type(row['image']) is str and bool(IMAGE.fullmatch(row['image'])),'Unexpected running Compose reference')
        raw=read_fixed(files[0],1048576);require(hashed(raw)==PINS[rev],'Unexpected running Compose reference');result=[hashed(raw)]
        if service=='db-web':
            # Same exact DB service definition and initial schema/init bytes as
            # later reviewed FPM/CACHE revisions; no migration or runtime change.
            for name,pin in DB_BINDS.items():
                require(hashed(read_fixed(paths[rev].parent/name,1048576))==pin,'Unexpected running Compose reference')
        if service=='publisher':
            require(secure_dir(save)==save,'Unreviewed cache Compose override')
            require(read_fixed(save/'website-revision',128,0o600).decode().strip()==FPM_ORIGINAL,'Unreviewed cache Compose override')
            images=parse_json(read_fixed(save/'images.json',4096,0o600))
            require(type(images) is dict and set(images)=={'website','publisher','cache'} and all(type(v) is str and IMAGE.fullmatch(v) for v in images.values()),'Unreviewed cache Compose override')
        if len(files)==2:
            raw=read_fixed(files[1],4096,0o600)
            require(parse_json(raw)==OVERRIDE,'Unexpected cache override contents');result.append(hashed(raw))
        return result
    return checked_website_compose
_website_checked_compose=_website_compose_compat_factory()


def _core_capture_compat_factory():
    """Review-only read compatibility for exact #52 API/broker observations.
    No CLI, live host reads, secret output, baseline writes or activation.
    """
    import re,types
    from pathlib import Path
    API=Path('/opt/dawn-api')
    REVS=('3bb8a9226beb55c52ff53357c90213e8235a287385319982b678ad6af6a5b761',
          'faad57c278f20ec43b6c4d97c82221dac96d14a28d14c90cc769ebd6e5f72431',
          'd8a9da7f88b72ace6f9ea2b543e285b32262fa557913390a3a06ed5951a21c16')
    PINS={'compose.yaml':'3d7c9ca18caa7df7a68d231ff561ce4bfb3bcd9f304f2d32d5e1606dc6323d28',
          'postgres.yaml':'2216a38ce2deffa1b91d0d223323cda6ec50c4e3adca37b33dd381028d9f8155'}
    ROLES={'website':('website','cache','publisher','db-web'),'api':('public','observer','db-api'),'broker':('broker','intake','review','issuer','notify','db-api')}
    WEB_REVS=('922e1067474c0e9a7ca153755293b38cade5f82d','fd453edee6ad92dc6bfdaf00a56f3894842a5a5b','f01bcac289bb8c4f6815af16aace20814d292aa3','e2f1b9ff49aa68e35e02166d7b13ba772eee4f4b')
    REASON={'none','role-not-present','service-count','service-identity','image-unavailable','image-tag','compose-reference',
            'compose-override','runtime-version','config-digest','config-drift','storage-identity','staging-loopback','managed-marker',
            'revision','state-changed','deadline-closed','baseline-drift','clock-changed','unsafe-fixed-file','output-limit','node-identity',
            'observation-timeout','observation-command','lock-held','required-file-missing','permission-held','invalid-evidence','unknown'}
    def require(ok,msg):
        if not ok:raise RuntimeError(msg)
    def reference(base,files):
        """Fixed enum and optional managed checkout SHA only; never raw path."""
        if type(files) is not str:return {'kind':'unknown'}
        parts=files.split(',')
        if len(parts)!=1:return {'kind':'multiple' if len(parts)>1 else 'unknown'}
        path=parts[0]
        if path==str(base):return {'kind':'current'}
        m=re.fullmatch(r'/opt/dawn-api/releases/([a-f0-9]{40}|[a-f0-9]{64})/debian/(compose\.yaml|postgres\.yaml)',path)
        if m and m[2]==base.name:
            return {'kind':'pinned-history' if m[1] in REVS else 'unknown-managed-release','revision':m[1]}
        if path==str(API/'current/debian'/base.name):return {'kind':'unverified-current-alias'}
        return {'kind':'unknown'}
    def website_reference(base,files):
        """Classify known label grammar only, never approve bytes or show paths."""
        if type(files) is not str:return {'kind':'unknown','files':0,'override':'unknown'}
        parts=files.split(',');path=parts[0];count=len(parts)
        if path==str(base):kind='current'
        elif any(path=='/opt/dawn-web/'+rev+'/stack/compose.yaml' for rev in WEB_REVS):kind='known-history'
        else:kind='unknown'
        if count==1:override='none'
        elif count==2 and parts[1] in ('/opt/dawn-patch/cache.json','/opt/dawn-web/cache-v1-image.json'):override='known-cache-class'
        elif count==2 and re.fullmatch(r'/opt/dawn-web/before-fpm-[0-9]{1,24}/cache\.json',parts[1]):override='historical-fpm-class'
        else:override='unknown'
        return dict(kind=kind,files=count,override=override)
    def checked_api_compose(role,service,row,base,fixed,hash_bytes):
        require(role in ('api','broker') and service in ROLES[role],'Unknown fixed service selector')
        base=Path(base);file='postgres.yaml' if service=='db-api' else 'compose.yaml'
        require(base.name==file and base.parent.name=='debian' and base.parent.parent.parent==API/'releases'
             and re.fullmatch(r'[a-f0-9]{40}|[a-f0-9]{64}',base.parent.parent.name),'Unexpected managed Compose source')
        ref=reference(base,row.get('config_files'))
        require(ref['kind'] in ('current','pinned-history'),'Unexpected running Compose reference')
        target=base if ref['kind']=='current' else API/'releases'/ref['revision']/'debian'/file
        expected=fixed(base,1048576);observed=fixed(target,1048576)
        require(expected==observed and hash_bytes(expected)==PINS[file],'Unreviewed historical Compose bytes')
        # Existing core_fixed enforces exact resolved path, root owner, one link,
        # no writable group/world, bounded read and inode/mtime recheck.
        return [PINS[file]]
    def fixed_api_version(role,service,cid,observe):
        require(role in ('api','broker') and service in ROLES[role] and type(cid) is str and re.fullmatch('[a-f0-9]{64}',cid),'Unknown fixed version selector')
        args=('/usr/bin/docker','exec',cid)
        if service=='db-api':
            value=observe(*args,'/usr/lib/postgresql/17/bin/postgres','--version')
            require(re.fullmatch(r'postgres \(PostgreSQL\) 17\.[0-9]+(?: \([^\r\n]+\))?',value),'Unknown actual PostgreSQL')
        else:
            value=observe(*args,'/usr/bin/python3','--version')
            require(re.fullmatch(r'Python 3\.[0-9]+\.[0-9]+',value),'Unknown actual Python')
        return value
    def diagnostic(g,role):
        """Read-only exact existing observer, with private fixed service/phase enum.
        No raw paths except a syntactically valid managed repository revision.
        Does not create or refresh a baseline or treat failure as success.
        """
        require(role in ROLES,'Unknown fixed diagnostics role')
        state=dict(role=role,service='none',phase='role',reference={'kind':'unknown'})
        local=dict(g)
        def wrap(name,phase,service_index=None,config=False):
            original=g[name]
            def call(*args,**kwargs):
                state['phase']=phase
                if service_index is not None:
                    svc=args[service_index]
                    require(svc in ROLES[role],'Unknown diagnostic service')
                    state['service']=svc
                    if phase=='container':state['reference']={'kind':'unknown'}
                if config:
                    state['reference']=(website_reference if role=='website' else reference)(Path(args[3]),args[2].get('config_files'))
                return original(*args,**kwargs)
            local[name]=call
        wrap('core_container','container',1);wrap('core_config_list','compose',1,True)
        wrap('core_version','runtime',1);wrap('core_storage','storage');wrap('core_digest_exec','configuration')
        original=g['core_observe']
        observer=types.FunctionType(original.__code__,local,original.__name__,original.__defaults__,original.__closure__)
        def read(*args):
            if state['phase'] in ('container','container-list','container-inspect','image-inspect'):
                if args[:2]==('/usr/bin/docker','ps'):state['phase']='container-list'
                elif args[:2]==('/usr/bin/docker','inspect'):state['phase']='container-inspect'
                elif args[:3]==('/usr/bin/docker','image','inspect'):state['phase']='image-inspect'
            if args[:2]==('/usr/bin/docker','port'):state['phase']='loopback'
            return g['core_read'](*args)
        try:
            observer(role,observe=read)
        except Exception as error:
            reason=g['core_capture_reason'](error)
            return dict(state,status='held',reason=reason if reason in REASON else 'unknown',deployment=False)
        return dict(state,status='observed',reason='none',deployment=False)
    return checked_api_compose,fixed_api_version,diagnostic
_capture_checked_api_compose,_capture_fixed_api_version,_capture_diagnostic=_core_capture_compat_factory()

def core_api_capture_diagnostic():
    # Fixed local observation only; no baseline or authority receipt writes.
    import contextlib
    require('api' in core_local_roles(),'API role not present')
    with contextlib.ExitStack() as locks:
        for name in ('dawn-patch','dawn-api-bootstrap','dawn-api-admin'):
            locks.enter_context(core_lock(Path('/run')/(name+'.lock')))
        core_root()
        return [_capture_diagnostic(globals(),r) for r in ('api','broker')]

def core_all_capture_diagnostic():
    # Fixed local observations for existing roles only; never write baseline.
    import contextlib
    roles=core_local_roles()
    with contextlib.ExitStack() as locks:
        for name in ('dawn-patch',*(('dawn-new',) if 'website' in roles else ()),*(('dawn-api-bootstrap','dawn-api-admin') if 'api' in roles else ())):
            locks.enter_context(core_lock(Path('/run')/(name+'.lock')))
        core_root()
        require(core_local_roles()==roles,'Existing managed role changed')
        return [_capture_diagnostic(globals(),r) for r in roles]

def dispatch(args):
    global REV,SRC
    require(os.geteuid()==0,'Run with sudo')
    os.umask(0o077)
    os.environ.clear()
    os.environ.update(PATH='/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin',HOME='/root',LANG='C.UTF-8',GIT_TERMINAL_PROMPT='0')
    if args==['--migrate-fpm']:return switch_fpm()
    if args==['--enable-service-map']:return enable_service_map()
    marker=BASE/'website-revision'
    if marker.is_file() and marker.read_text().strip() in (FPM_REV,CACHE_REV):
        REV=marker.read_text().strip()
        SRC=BASE/REV
        if not args:
            check()
            return
    if args==['--arm-worker-window']:return arm_worker_window()
    if args==['--arm-window']:return arm_window()
    if len(args)==2 and args[0]=='--accept-window-release':
        require(window_deadline()==args[1] and (DEV/'release-window').read_text()==args[1],
                'Automatic updates disabled')
        require(not (DEV/'worker').exists(),'Core release is server-only; keep worker predecessor')
        return core_eighth_bootstrap(args[1])
    if args==['--bootstrap-core-receiver']:
        require(False,'Diagnostic successor requires the existing opted-in automatic release')
    if args==['--core-capture-status']:
        print(core_encode(core_capture_report()).decode());return
    if args==['--core-inspect-api-broker']:
        print(core_encode(core_api_capture_diagnostic()).decode());return
    if args==['--core-inspect-all']:
        print(core_encode(core_all_capture_diagnostic()).decode());return
    if len(args)==2 and args[0]=='--core-baseline' and args[1] in CORE_ROLES:
        r=core_record(args[1],replace=True);print('Private core baseline',args[1],r['state_sha256']);return
    if len(args)==2 and args[0]=='--core-stage' and args[1] in CORE_ROLES:
        print(core_stage(args[1]));return
    if args==['--core-discover-website-stage']:
        print(core_discover_website_stage());return
    if args==['--enable-migrations']:return enable_migrations()
    if args==['--agent-status']:return agent_status()
    if args==['--upgrade-agent']:return upgrade_agent()
    if not args: return main()
    if args==['--queue-mx']: return queue_mx()
    if len(args)==2 and args[0]=='--setup':return setup(args[1])
    if args==['--stop']: return stop()
    if len(args)==2 and args[0]=='--refresh-patcher':return refresh_patcher(args[1])
    if args==['--refresh-server']: return refresh_server()
    if args==['--worker-update']: return worker_update()
    if len(args)==2 and args[0]=='--dev':return install_dev(args[1])
    if len(args)==2 and args[0]=='--tick' and args[1] in ('site','api','worker'):
        if not active():
            # Only known rollback work can survive the original deadline.
            if args[1]=='api' and _blue_API_SOURCE_REVIEW_AUTHORIZED and any(os.path.lexists(DEV/(_blue_PREFIX+'.'+k)) for k in ('attempt','journal')) and not any(os.path.lexists(DEV/(_blue_PREFIX+'.'+k)) for k in ('done','rolled-back')):
                _blue_review_tick(globals())
            return stop()
        if args[1]=='site':return core_site_tick()
        if args[1]=='api':
            core_tick_capture('api')
            core_tick_capture('broker')
            return api_poll()
        require((DEV/'worker').is_file(),'Worker host required')
        run('systemctl','start','dawn-worker-update.service')
        return check_window_update()
    raise SystemExit('Use --dev server, --dev worker, or --stop')

if __name__=='__main__':dispatch(sys.argv[1:])
