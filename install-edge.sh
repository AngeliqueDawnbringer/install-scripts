#!/bin/bash
# First Edge installation, signed private release, owner-managed handover.
set +x
set -euo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C.UTF-8
die() { echo "HOLD: $*" >&2; exit 1; }
if (( EUID != 0 )); then exec sudo -- /bin/bash "$0" "$@"; fi
# Independently owner-commissioned public key; not a secret. The normal
# download needs no argument or interactive fingerprint confirmation.
key_der='MCowBQYDK2VwAyEApMCKPpEhQM7SFZ+wxlTrwH6hypyg339sgYPSTo496H0='
carrier_digest=''
if (( $# )); then
    [[ $# == 2 ]] || die 'Use sudo bash edge.sh (or --carrier sha256:<reviewed digest>).'
    case "$1" in
      --der) [[ $2 == "$key_der" ]] || die 'Edge public key differs from the reviewed pin.' ;;
      --carrier) [[ $2 =~ ^sha256:[a-f0-9]{64}$ && $2 != sha256:0000000000000000000000000000000000000000000000000000000000000000 ]] || die 'Expected exact reviewed immutable carrier digest.'; carrier_digest=$2 ;;
      *) die 'Use sudo bash edge.sh (or --carrier sha256:<reviewed digest>).' ;;
    esac
fi
for tool in docker openssl python3 flock; do command -v "$tool" >/dev/null || die "Missing $tool"; done
[[ $(uname -m) == x86_64 && -e /etc/debian_version ]] || die 'Requires amd64 Debian.'
unset DOCKER_CONTEXT DOCKER_TLS_VERIFY DOCKER_CERT_PATH DOCKER_AUTH_CONFIG
unset HTTP_PROXY HTTPS_PROXY ALL_PROXY NO_PROXY http_proxy https_proxy all_proxy no_proxy SSLKEYLOGFILE CURL_CA_BUNDLE SSL_CERT_FILE SSL_CERT_DIR OPENSSL_CONF OPENSSL_MODULES
work=$(mktemp -d /run/dawn-edge-bootstrap.XXXXXXXX)
trap 'rm -rf -- "$work"' EXIT
cd "$work"
export DOCKER_CONFIG="$work" DOCKER_HOST=unix:///var/run/docker.sock
docker compose version
v=$(docker version -f '{{.Server.Version}}')
[[ $v =~ ^[0-9]+\. && ${v%%.*} -ge 26 ]] || die 'Requires Docker Engine 26+.'
printf '%s' "$key_der" | base64 -d > public.der
echo 'c2887d24f24c4f56416b7a9ea09024af52f4bdc4ba4d029ecf986c054090c94e  public.der' | sha256sum --strict -c -
openssl pkey -pubin -inform DER -in public.der -out public.pem
echo 'f860bf9f6f34b414cbc72fd846b01d993233e9125cf14d210f4ea82f366c2e36  public.pem' | sha256sum --strict -c -
prefix=ghcr.io/angeliquedawnbringer/dawn-edge-release
carrier="$prefix:production"
[[ -z $carrier_digest ]] || carrier="$prefix@$carrier_digest"
# Exact reviewed public extractor, embedded so the normal installer is one
# downloadable file. This contains no private package or route content.
cat > install-edge.py <<'EDGE_PUBLIC_HELPER'
#!/usr/bin/env python3
"""Run the independently reviewed private Edge installer from an exact archive.

Only a local, externally pinned private bundle is admitted. No GitHub key,
route data, certificate or host configuration is embedded in this launcher.
The private installer authenticates the signed release and owns deployment.
"""
import argparse
import hashlib
import gzip
import io
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import tarfile

FILES=frozenset(("install-edge.py","edge/controller.py","edge/decisions.json",
    "edge/ownership.json","edge/release.py","edge/retired.json","edge/runtime.py",
    "edge/sites.py","edge/transaction.py"))
MANIFEST="SHA256SUMS"
MAX_ARCHIVE=4*1024*1024
MAX_MEMBER=1024*1024
MAX_TOTAL=2*1024*1024
MAX_TAR=3*1024*1024
ORDER=('install-edge.py',*sorted(FILES-{'install-edge.py'}))
HEX=re.compile(r"(?!0+$)[a-f0-9]{64}")
ENV={"PATH":"/usr/bin:/bin:/usr/sbin:/sbin","HOME":"/root","LANG":"C.UTF-8"}

class Hold(ValueError):
    pass

def need(ok,msg):
    if not ok:raise Hold(msg)

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def verified_bundle(raw,pin):
    need(type(raw) is bytes and 0<len(raw)<=MAX_ARCHIVE and type(pin) is str and HEX.fullmatch(pin) and sha(raw)==pin,
         "Private archive SHA256 differs from the independently supplied pin")
    try:
        # Bounded decompression before parsing any member; no filesystem use.
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
            tar=stream.read(MAX_TAR+1)
        need(0<len(tar)<=MAX_TAR and len(tar)%512==0,"Invalid or oversized private tar")
        with tarfile.open(fileobj=io.BytesIO(tar),mode="r:") as t:
            infos=t.getmembers()
            names=[x.name for x in infos]
            need(len(names)==len(FILES)+1 and set(names)==FILES|{MANIFEST},"Unexpected or duplicate private archive members")
            need(sum(x.size for x in infos)<=MAX_TOTAL,"Private archive too large")
            need(len(tar)-t.offset>=1024 and not any(tar[t.offset:]),"Unexpected private tar trailer")
            contents={}
            for info in infos:
                need(info.type in (tarfile.REGTYPE,tarfile.AREGTYPE) and info.isfile() and not info.linkname and
                     not info.pax_headers and not info.sparse and not info.mode&0o7000 and 0<info.size<=MAX_MEMBER,
                     "Unsafe private archive member")
                with t.extractfile(info) as f:
                    data=f.read(MAX_MEMBER+1)
                    need(len(data)==info.size and not f.read(1),"Private archive member size mismatch")
                contents[info.name]=data
    except (tarfile.TarError,gzip.BadGzipFile,EOFError,OSError) as e:
        raise Hold("Malformed private archive") from e
    manifest=contents.pop(MANIFEST)
    expected=b"".join((sha(contents[name])+"  "+name+"\n").encode("ascii") for name in ORDER)
    need(manifest==expected,"Private installer manifest not exact")
    return contents

def file_identity(st):
    return (st.st_dev,st.st_ino,st.st_mode,st.st_uid,st.st_gid,st.st_size,st.st_mtime_ns,st.st_ctime_ns,st.st_nlink)

def read_bundle(path):
    # User may download the private archive to their own home. Exact content
    # hash, not the download location, establishes trust; never extract first.
    path=Path(path).absolute()
    need(path.resolve(strict=True)==path and not path.is_symlink(),"Private archive path contains a symlink")
    before=path.lstat()
    need(stat.S_ISREG(before.st_mode) and before.st_nlink==1 and 0<before.st_size<=MAX_ARCHIVE,"Invalid private archive file")
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
    with os.fdopen(fd,"rb") as f:
        opened=os.fstat(f.fileno());raw=f.read(MAX_ARCHIVE+1);after=os.fstat(f.fileno())
    need(file_identity(before)==file_identity(opened)==file_identity(after)==file_identity(path.lstat()) and len(raw)==before.st_size,
         "Private archive changed while reading")
    return raw

def commission_path(path):
    p=Path(path).absolute()
    need(p.resolve(strict=True)==p and not p.is_symlink(),"Commissioning path contains a symlink")
    st=p.lstat()
    need(stat.S_ISREG(st.st_mode) and st.st_uid==0 and st.st_nlink==1 and not stat.S_IMODE(st.st_mode)&0o077 and 0<st.st_size<=262144,
         "Commissioning file must already be root-private")
    for parent in p.parents:
        st=parent.lstat()
        need(stat.S_ISDIR(st.st_mode) and st.st_uid==0 and not stat.S_IMODE(st.st_mode)&0o022,"Unsafe commissioning parent")
    return p

def extract(folder,contents):
    # New root-private temporary directory; paths are fixed and have already
    # been validated. Never use TarFile.extract/extractall.
    need(set(contents)==FILES,"Unexpected installer contents")
    (folder/"edge").mkdir(mode=0o700)
    for name in sorted(FILES):
        dest=folder/name
        with os.fdopen(os.open(dest,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),"wb") as f:
            f.write(contents[name])
        need(sha(dest.read_bytes())==sha(contents[name]),"Extracted installer bytes differ")

def main(argv=None,*,uid=os.geteuid,runner=subprocess.run,commission_check=commission_path,temp_root="/run"):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("check","install"))
    parser.add_argument("bundle",type=Path)
    parser.add_argument("sha256",help="Independent exact private archive SHA256, not taken from the archive")
    parser.add_argument("commission",type=Path)
    a=parser.parse_args(argv)
    try:
        need(uid()==0,"Use sudo with the verified installer")
        contents=verified_bundle(read_bundle(a.bundle),a.sha256)
        commission=commission_check(a.commission)
        os.umask(0o077)
        with tempfile.TemporaryDirectory(prefix="dawn-edge-installer-",dir=temp_root) as tmp:
            root=Path(tmp);extract(root,contents)
            # Direct exact source execution; no normal import/cache, no shell,
            # no caller environment. The private reviewed adapter re-verifies
            # its source pins, commission, carrier, image and all host inputs.
            result=runner(["/usr/bin/python3","-I","-B",str(root/"install-edge.py"),a.action,str(commission)],env=ENV,cwd=str(root),check=False)
            need(type(result.returncode) is int and result.returncode==0,"Private installer held; inspect its local diagnostic")
        return 0
    except (Hold,OSError) as exc:
        # Never print raw provider output or private paths/content.
        if isinstance(exc,Hold):print("HOLD: "+str(exc),file=sys.stderr)
        else:print("HOLD: local installer prerequisite unavailable",file=sys.stderr)
        return 1

if __name__=="__main__":
    raise SystemExit(main())
EDGE_PUBLIC_HELPER
echo "beb0556a82e8e838203f89c78b1cf6ee4784a7afb2f59dbad41813978da532f3  install-edge.py" | sha256sum --strict -c -
# The embedded verifier is public-safe: no route data, keys or private package.
cat > bootstrap.py <<'PY'
import base64,datetime,hashlib,json,os,re,stat,subprocess,sys,time
from pathlib import Path
PREFIX='ghcr.io/angeliquedawnbringer/dawn-edge-release'
REPO='AngeliqueDawnbringer/dawnbringer-edge'
BASE='docker.io/library/debian:trixie-slim@sha256:faa19aad47c2bab02ff384beff2e98af8a452d6a089015a639b502e123d48979'
NAMES=['dawn-edge','dawn-edge-acme']
HOLDS=['production-cutover','certificate-handoff','admin-retirement','openvas-retirement','blocking-mode']
FIELDS={'evidence','bases','environment','version','names','site','branch','repo','sha','run','attempt','time','images','image_ids','scope','action_holds'}
SCOPE='signed-detection-only-artifact'
ETC=Path('/etc/dawn-edge')
ROOT_DOCKER=Path('/root/.docker/config.json')
# Independent reviewed private byte identity. Update only by ordinary reviewed
# public source change; a signed but unreviewed archive is not executable.
ARCHIVE_PIN='e1ca5f7ef6b1208949b2767be1d33a053d580566b073c30806482165f8b7dfc0'
KEY_PIN='f860bf9f6f34b414cbc72fd846b01d993233e9125cf14d210f4ea82f366c2e36'
HELPER_PIN='beb0556a82e8e838203f89c78b1cf6ee4784a7afb2f59dbad41813978da532f3'
ENV={'PATH':'/usr/bin:/bin:/usr/sbin:/sbin','HOME':'/root','LANG':'C.UTF-8'}
class Hold(ValueError): pass
def need(ok):
    if not ok: raise Hold('Exact signed release, package or local approval prerequisite failed')
def sha(b):return hashlib.sha256(b).hexdigest()
def hexid(v,n=64):return type(v) is str and bool(re.fullmatch('[a-f0-9]{%s}'%n,v)) and bool(v.strip('0'))
def digest(v):return type(v) is str and v.startswith('sha256:') and hexid(v[7:])
def strict(raw):
    def pairs(items):
        need(len(dict(items))==len(items));return dict(items)
    def invalid(_):raise Hold('Invalid JSON number')
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=invalid)
def canonical(v):return json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode()
def decode(labels,name,maximum):
    value=labels.get(name);need(type(value) is str and 0<len(value)<=4*((maximum+2)//3))
    raw=base64.b64decode(value,validate=True)
    need(0<len(raw)<=maximum and base64.b64encode(raw).decode()==value);return raw
def validate_carrier(raw,now):
    v=strict(raw)
    need(type(v) is dict and set(v)==FIELDS and canonical(v)==raw and
         (v['repo'],v['site'],v['branch'],v['environment'],v['scope'],v['action_holds'],v['names'],v['bases'])==
         (REPO,'dawnbringer-edge','staging','production',SCOPE,HOLDS,NAMES,[BASE,BASE]))
    need(hexid(v['sha'],40) or hexid(v['sha']))
    need(hexid(v['evidence']) and all(type(v[k]) is int and v[k]>0 for k in ('run','attempt','time')) and -300<=now-v['time']<=604800)
    need(type(v['version']) is str and re.fullmatch(r'[0-9]{4}\.[0-9]{2}\.[0-9]{2}-[0-9]{3,}\.[1-9][0-9]*',v['version']))
    day,serial=v['version'].split('-');number,attempt=serial.split('.')
    need(int(number)>0 and int(attempt)==v['attempt'] and day==datetime.datetime.fromtimestamp(v['time'],datetime.timezone.utc).strftime('%Y.%m.%d'))
    for k in ('images','image_ids'):
        need(type(v[k]) is list and len(v[k])==2 and all(digest(x) for x in v[k]) and len(set(v[k]))==2)
    return v
def verify_carrier(obj,requested,key,now,verify,bundle_check):
    need(type(obj) is list and len(obj)==1 and type(obj[0]) is dict)
    row=obj[0];refs=row.get('RepoDigests')
    need(type(refs) is list and all(type(x) is str for x in refs) and len(set(refs))==len(refs))
    own=[x for x in refs if x.startswith(PREFIX+'@')]
    need(len(own)==1 and digest(own[0].split('@',1)[1]) and (requested==PREFIX+':production' or requested==own[0]))
    labels=row['Config']['Labels'];need(type(labels) is dict)
    raw=decode(labels,'net.dawn.release',65536);sig=decode(labels,'net.dawn.signature',64);need(len(sig)==64)
    need(verify(raw,sig,key) is True) # before any archive decode or extraction
    v=validate_carrier(raw,now)
    richraw=decode(labels,'net.dawn.evidence',262144)
    need(sha(richraw)==v['evidence'])
    rich=strict(richraw);need(type(rich) is dict and canonical(rich)==richraw)
    need(all(rich.get(k)==v[k] for k in ('repo','branch','environment','version','sha','run','attempt','time','scope')) and rich.get('holds')==HOLDS)
    roles=rich.get('roles');need(type(roles) is dict and set(roles)=={'gateway','acme'})
    for i,role in enumerate(('gateway','acme')):
        r=roles[role];need(type(r) is dict and r.get('package')==NAMES[i] and r.get('manifest_digest')==v['images'][i] and r.get('config_id')==v['image_ids'][i])
    evidence=rich.get('evidence');need(type(evidence) is dict and evidence.get('installer_archive_sha256')==ARCHIVE_PIN)
    # Exact current signed risk scope: never infer a fresh seven-day window
    # from carrier creation. This reviewed cutoff cannot be extended by a
    # later signed carrier without another reviewed source decision.
    expires=evidence.get('risk_expires_at')
    need(type(expires) is int and v['time']<expires<=1799110882 and now<expires)
    archive=decode(labels,'net.dawn.installer',4*1024*1024)
    need(sha(archive)==ARCHIVE_PIN);bundle_check(archive,ARCHIVE_PIN)
    return own[0],v,archive
def approved_path(path,dir=False):
    st=path.lstat();need(path.is_absolute() and path.resolve(strict=True)==path and st.st_uid==0 and not st.st_mode&0o077 and (stat.S_ISDIR(st.st_mode) if dir else stat.S_ISREG(st.st_mode) and st.st_nlink==1))
    for p in (path,*path.parents):
        s=p.lstat();need(s.st_uid==0 and not s.st_mode&0o022 and not p.is_symlink() and (p==path or stat.S_ISDIR(s.st_mode)) and not any(x in ('system.posix_acl_access','system.posix_acl_default','security.capability') for x in os.listxattr(p,follow_symlinks=False)))
    return st
def private_read(path,limit):
    st=approved_path(path);need(0<st.st_size<=limit)
    with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW),'rb') as f:
        opened=os.fstat(f.fileno());raw=f.read(limit+1);closed=os.fstat(f.fileno())
    identity=lambda s:(s.st_ino,s.st_dev,s.st_mode,s.st_uid,s.st_gid,s.st_size,s.st_mtime_ns,s.st_ctime_ns,s.st_nlink)
    need(identity(st)==identity(opened)==identity(closed)==identity(path.lstat()) and len(raw)==st.st_size);return raw
def put_same(path,raw):
    if path.exists() or path.is_symlink():need(private_read(path,len(raw))==raw);return
    with os.fdopen(os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),'wb') as f:
        f.write(raw);f.flush();os.fsync(f.fileno())
    need(private_read(path,len(raw))==raw)
def auth(raw):
    cfg=strict(raw);need(type(cfg) is dict and set(cfg)=={'auths'} and type(cfg['auths']) is dict and set(cfg['auths'])=={'ghcr.io'})
    a=cfg['auths']['ghcr.io'];need(type(a) is dict and set(a)=={'auth'} and type(a['auth']) is str and bool(a['auth']))
def seed(carrier,v,key):
    # The final reviewed private adapter alone derives and rechecks the
    # exact owner-authorized managed source proof. No public seed supplies
    # private content, arbitrary paths or a self-measured approval hash.
    return {'schema':'edge-commission-seed-v3','carrier':carrier,'public_key':str(ETC/'public.pem'),'public_key_sha256':sha(key),'bases':v['bases'],'revision':v['sha'],'evidence_sha256':v['evidence'],'private_inputs':None,'private_inputs_sha256':None,'allow_start':True}
def root_ghcr(raw):
    # Owner explicitly authorizes reuse of the existing root-local GHCR
    # read package credential. Copy ONLY an inline GHCR auth value. Never
    # execute credential helpers or propagate another registry/config.
    cfg=strict(raw);need(type(cfg) is dict)
    helpers=cfg.get('credHelpers',{})
    need(type(helpers) is dict)
    if cfg.get('credsStore') or 'ghcr.io' in helpers:return None
    auths=cfg.get('auths',{});need(type(auths) is dict)
    a=auths.get('ghcr.io')
    if a is None:return None
    if type(a) is not dict or set(a)!={'auth'} or type(a['auth']) is not str or not a['auth']:return None
    out=canonical({'auths':{'ghcr.io':{'auth':a['auth']}}})
    auth(out);return out
def local_credentials():
    p=ETC/'config.json'
    if p.exists() or p.is_symlink():
        approved_path(ETC,True)
        raw=private_read(p,65536);auth(raw)
    elif ROOT_DOCKER.exists() or ROOT_DOCKER.is_symlink():
        raw=root_ghcr(private_read(ROOT_DOCKER,262144))
        if raw is None:return False
    else:return False
    Path('config.json').write_bytes(raw)
    return True
def prepare_local():
    return 0 if local_credentials() else 3
def main(requested):
    helper=Path('install-edge.py').read_bytes();need(sha(helper)==HELPER_PIN)
    namespace={'__name__':'edge_public_bundle_verifier'};exec(compile(helper,'install-edge.py','exec'),namespace)
    key=Path('public.pem').read_bytes();need(0<len(key)<=4096 and sha(key)==KEY_PIN)
    def verify(raw,sig,key):
        Path('message').write_bytes(raw);Path('signature').write_bytes(sig)
        return subprocess.run(['/usr/bin/openssl','pkeyutl','-verify','-rawin','-pubin','-inkey','public.pem','-in','message','-sigfile','signature'],env=ENV,timeout=10,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode==0
    data=Path('carrier.json').read_bytes();need(0<len(data)<=8*1024*1024)
    ref,v,archive=verify_carrier(strict(data),requested,key,int(time.time()),verify,namespace['verified_bundle'])
    config=Path('config.json').read_bytes();need(0<len(config)<=65536);auth(config)
    # No persistent files before full signed and private-package byte verification.
    if not ETC.exists(): ETC.mkdir(mode=0o700)
    approved_path(ETC,True)
    for name in ('cli-plugins','config.json.bak'):
        need(not (ETC/name).exists() and not (ETC/name).is_symlink())
    put_same(ETC/'public.pem',key);put_same(ETC/'config.json',config)
    content=canonical(seed(ref,v,key))+b'\n'
    seedpath=ETC/('seed-'+sha(content)+'.json');put_same(seedpath,content)
    Path('private.tar.gz').write_bytes(archive);Path('seed-path').write_text(str(seedpath))
    print('Verified signed Edge release '+v['version'])
if __name__=='__main__':
    try:
        if sys.argv[1:]==['prepare-local']:raise SystemExit(prepare_local())
        main(*sys.argv[1:])
    except Exception:raise SystemExit('HOLD: exact signed release, private archive or commissioning prerequisite failed') from None
PY
# Reuse the exact existing dedicated Edge credential, or only the explicitly
# owner-authorized inline GHCR entry from the protected root Docker config.
# No other registry credentials, helpers or settings are copied.
if /usr/bin/python3 -I -B bootstrap.py prepare-local; then :
else
    status=$?
    [[ $status == 3 ]] || die 'Existing Edge commissioning or credential receipt is invalid.'
    read -r -s -p 'GHCR read:packages token: ' pat </dev/tty
    echo
    [[ -n $pat && $pat != github_pat_* ]] || die 'Use a classic package pull token.'
    printf '%s\n' "$pat" | docker login ghcr.io -u AngeliqueDawnbringer --password-stdin
    unset pat
fi
docker pull "$carrier" || die 'No signed Edge production carrier available; nothing installed.'
docker image inspect "$carrier" > carrier.json
/usr/bin/python3 -I -B bootstrap.py "$carrier"
seed=$(cat seed-path)
pin=$(sha256sum private.tar.gz);pin=${pin%% *}
# Check first; the exact private adapter derives only the owner-approved
# managed inputs and rechecks them. Missing or incompatible evidence holds.
if ! /usr/bin/python3 -I -B install-edge.py check "$work/private.tar.gz" "$pin" "$seed"; then
    die 'Preflight held. Do not stop or change the incumbent service.'
fi
echo 'Preflight passed. If you choose to proceed, manually stop the incumbent now in another terminal. This installer never stops it.'
read -r -p 'Existing owner-approved fresh Edge start, ports free? Type START: ' answer </dev/tty
[[ $answer == START ]] || die 'Cancelled; no Edge start.'
# Recheck the exact same signed release against the current clock immediately
# before entering the private installer. Never start under expired admission.
# Any hold after the owner's manual stop requires their manual rollback.
/usr/bin/python3 -I -B bootstrap.py "$carrier"
[[ $(cat seed-path) == "$seed" ]] || die 'Exact checked seed changed.'
/usr/bin/python3 -I -B install-edge.py install "$work/private.tar.gz" "$pin" "$seed"
