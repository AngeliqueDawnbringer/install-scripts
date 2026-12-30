#!/bin/bash
# Standard Edge installation from the signed private release.
set +x
set -euo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C.UTF-8
die() { echo "HOLD: $*" >&2 || :; exit 1; }
progress() { printf '%s\n' "$1" >&2 || :; }
# Independently owner-commissioned public key; not a secret. The normal
# download needs no argument or interactive fingerprint confirmation.
key_der='MCowBQYDK2VwAyEApMCKPpEhQM7SFZ+wxlTrwH6hypyg339sgYPSTo496H0='
carrier_digest='sha256:5112ee4875e6d65fb93a5967a7e92a95adb18c104731023758b64f57ffe80fcb'
[[ $carrier_digest =~ ^sha256:[a-f0-9]{64}$ && $carrier_digest != sha256:$(printf '%064d' 0) ]] || die 'Invalid exact reviewed immutable Edge carrier.'
pin='8a3417af13bb6e6d01f14580b33cb519d2dbf39247d030d7d77365174555d793'
[[ $pin =~ ^[a-f0-9]{64}$ && $pin != $(printf '%064d' 0) ]] || die 'Invalid exact reviewed immutable Edge installer archive.'
mode_selector=()
mode_seen=false;level_seen=false
usage='Use sudo bash edge.sh [--normal|--strict] [--verbose|--debug].'
case "$#" in
  0) ;;
  1|2) for selected in "$@"; do
      case "$selected" in
        --normal|--strict) [[ $mode_seen == false ]] || die "$usage"; mode_seen=true ;;
        --verbose|--debug) [[ $level_seen == false ]] || die "$usage"; level_seen=true ;;
        *) die "$usage" ;;
      esac
      mode_selector+=("$selected")
    done ;;
  *) die "$usage" ;;
esac
# Exact independently reviewed signed mode-aware successor.
mode_selector_commissioned=true
if (( ${#mode_selector[@]} )); then
  [[ $mode_selector_commissioned == true ]] || die 'Signed mode-aware successor not commissioned.'
fi
if (( EUID != 0 )); then exec sudo -- /bin/bash "$0" "$@"; fi
progress 'Verify local Docker, OpenSSL and Python prerequisites before fetching signed package.'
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
carrier="$prefix@$carrier_digest"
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
    "edge/sites.py","edge/transaction.py","install_integration.py","update.py","update_contract.py",
    "dawn-edge-production.service","dawn-edge-production.timer"))
V2_ROUTE_ARCHIVE_PIN='519aadf6944b0e5494393e9b865cad824caeed758df05aef034310d7a314c854'
ROUTE_ARCHIVE_PIN='8a3417af13bb6e6d01f14580b33cb519d2dbf39247d030d7d77365174555d793'
ROUTE_FILES=FILES|frozenset(('route_authority.py','route_handoff.py','route_runtime.py','route_store.py','route-nginx.conf','route_local.py'))
API_ROUTE_FILES=ROUTE_FILES|frozenset(('api_adoption_gate.py','api_route_authority_v3.py','api_route_contract.py','fifth_scope.py','route-scope.json','route_core_v3.py','route_generation_v3.py','route_local_v3.py','route_mount_contract_v3.py','route_scope_migration.py'))
MANIFEST="SHA256SUMS"
MAX_ARCHIVE=4*1024*1024
MAX_MEMBER=1024*1024
MAX_TOTAL=2*1024*1024
MAX_TAR=3*1024*1024
ORDER=('install-edge.py',*sorted(FILES-{'install-edge.py'}))
HEX=re.compile(r"(?!0+$)[a-f0-9]{64}")
ENV={"PATH":"/usr/bin:/bin:/usr/sbin:/sbin","HOME":"/root","LANG":"C.UTF-8"}
# Held until the exact signed private mode-aware successor is published.
MODE_SELECTOR_COMMISSIONED=True

class Hold(ValueError):
    pass

def need(ok,msg):
    if not ok:raise Hold(msg)

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def verified_bundle(raw,pin):
    need(type(raw) is bytes and 0<len(raw)<=MAX_ARCHIVE and type(pin) is str and HEX.fullmatch(pin) and sha(raw)==pin,
         "Private archive SHA256 differs from the independently supplied pin")
    files=API_ROUTE_FILES if pin==ROUTE_ARCHIVE_PIN else ROUTE_FILES if pin==V2_ROUTE_ARCHIVE_PIN else FILES
    order=('install-edge.py',*sorted(files-{'install-edge.py'}))
    try:
        # Bounded decompression before parsing any member; no filesystem use.
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
            tar=stream.read(MAX_TAR+1)
        need(0<len(tar)<=MAX_TAR and len(tar)%512==0,"Invalid or oversized private tar")
        with tarfile.open(fileobj=io.BytesIO(tar),mode="r:") as t:
            infos=t.getmembers()
            names=[x.name for x in infos]
            need(len(names)==len(files)+1 and set(names)==files|{MANIFEST},"Unexpected or duplicate private archive members")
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
    expected=b"".join((sha(contents[name])+"  "+name+"\n").encode("ascii") for name in order)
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

def extract(folder,contents):
    # New root-private temporary directory; paths are fixed and have already
    # been validated. Never use TarFile.extract/extractall.
    need(set(contents) in (FILES,ROUTE_FILES,API_ROUTE_FILES),"Unexpected installer contents")
    (folder/"edge").mkdir(mode=0o700)
    for name in sorted(contents):
        dest=folder/name
        with os.fdopen(os.open(dest,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),"wb") as f:
            f.write(contents[name])
        need(sha(dest.read_bytes())==sha(contents[name]),"Extracted installer bytes differ")

def main(argv=None,*,uid=os.geteuid,runner=subprocess.run,temp_root="/run"):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument("bundle",type=Path)
    parser.add_argument("sha256",help="Independent exact private archive SHA256, not taken from the archive")
    parser.add_argument("carrier")
    args=list(sys.argv[1:] if argv is None else argv)
    # Exact suffix only; argparse option abbreviation or repeated flags
    # must not silently become a mode selection. No caller mode from env.
    selector=args[3:]
    modes=("--normal","--strict");levels=("--verbose","--debug")
    if len(args) not in (3,4,5) or any(x not in modes+levels for x in selector) or sum(x in modes for x in selector)>1 or sum(x in levels for x in selector)>1:
        parser.error("Use bundle SHA256 immutable-carrier [--normal|--strict] [--verbose|--debug]")
    a=parser.parse_args(args[:3])
    try:
        need(not selector or (MODE_SELECTOR_COMMISSIONED is True and a.sha256 in (ROUTE_ARCHIVE_PIN,V2_ROUTE_ARCHIVE_PIN)),"Require the exact signed mode-aware successor")
        need(not any(x in levels for x in selector) or a.sha256==ROUTE_ARCHIVE_PIN,"Require the exact signed diagnostic-aware successor")
        need(uid()==0,"Use sudo with the verified installer")
        contents=verified_bundle(read_bundle(a.bundle),a.sha256)
        need(re.fullmatch(r"ghcr[.]io/angeliquedawnbringer/dawn-edge-release@sha256:(?!0{64}$)[a-f0-9]{64}",a.carrier) is not None,"Require exact immutable carrier")
        os.umask(0o077)
        with tempfile.TemporaryDirectory(prefix="dawn-edge-installer-",dir=temp_root) as tmp:
            root=Path(tmp);extract(root,contents)
            # Direct exact source execution; no normal import/cache, no shell,
            # no caller environment. The private reviewed adapter re-verifies
            # its source pins, carrier, image and all host inputs.
            result=runner(["/usr/bin/python3","-I","-B",str(root/"install-edge.py"),a.carrier,*selector],env=ENV,cwd=str(root),check=False)
            need(type(result.returncode) is int and result.returncode==0,"Private installer held; see fixed phase above")
        return 0
    except (Hold,OSError) as exc:
        # Never print raw provider output or private paths/content.
        if isinstance(exc,Hold):print("HOLD: "+str(exc),file=sys.stderr)
        else:print("HOLD: local installer prerequisite unavailable",file=sys.stderr)
        return 1

if __name__=="__main__":
    raise SystemExit(main())
EDGE_PUBLIC_HELPER
echo "0be08359111103785883e586827672e6dd6d2335b61b1de0916502839a3f6563  install-edge.py" | sha256sum --strict -c -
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
ARCHIVE_PIN='8a3417af13bb6e6d01f14580b33cb519d2dbf39247d030d7d77365174555d793'
KEY_PIN='f860bf9f6f34b414cbc72fd846b01d993233e9125cf14d210f4ea82f366c2e36'
HELPER_PIN='0be08359111103785883e586827672e6dd6d2335b61b1de0916502839a3f6563'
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
ORIGINAL_TARGET='425ad623cf6ce0016f25bae32568493d472e9d7f5a1051317efea0219545b27e'
ORIGINAL_ASSURANCE_ID=18110619016
ORIGINAL_ASSURANCE_SHA='6c5f0edbd78ae563632160baf127e2d8b05f0d742e99baadb3621e6791a57153'
PREVIOUS_STAGE='4faad3e20cf1c19c928a892a9060a24d0fc61c8de0ccf8c039e172e4ba3d8f63'
PREVIOUS_RUN=52628419226
PREVIOUS_JOB=162860414922
PREVIOUS_ARTIFACT_ID=18190575803
PREVIOUS_ARTIFACT_SIZE=5274
PREVIOUS_ARTIFACT_SHA='4eca5f5fff4174b9b77bbeb2818b84a3b8d9daed18e1953c70704bdf5c9e1738'
PREVIOUS_CARRIER='sha256:4ae4ebd633b6eba146673062d48fd8cb763d891684f1d7884c90c47a2c33a58c'
PREVIOUS_CARRIER_SHA='e39642337477e50a893ac5d44367a3a6790b9ae55bec4cc882c4d72b2b9e913d'
PREVIOUS_RICH_SHA='94e60fe0c84cef6c809805fd63f1e011f55b663f1e84ada7cdd959b2a5d52e07'
PREVIOUS_INSTALLER_SHA='519aadf6944b0e5494393e9b865cad824caeed758df05aef034310d7a314c854'
PEM_SHA='f860bf9f6f34b414cbc72fd846b01d993233e9125cf14d210f4ea82f366c2e36'
DER_SHA='c2887d24f24c4f56416b7a9ea09024af52f4bdc4ba4d029ecf986c054090c94e'
RISK_EXPIRY=1799110882
# Exact prior signed carrier update; reconstruct its actual canonical rich bytes.
PREVIOUS_UPDATE={'control_revision': '4faad3e20cf1c19c928a892a9060a24d0fc61c8de0ccf8c039e172e4ba3d8f63', 'control_run': 52628419226, 'expires_at': 1799110882, 'installer_native_artifact_id': 18190636190, 'installer_native_artifact_sha256': '93d998bddf54494094e86ecf3f0dca5e59e08b474c72c9282fc2936ca3577f1c', 'installer_review_sha256': '99dd172adf9d83c6ead4c4a47f4140308a7727275d4a6f2f1f3d5237056f5275', 'original_assurance_artifact_id': 18110619016, 'original_assurance_sha256': '6c5f0edbd78ae563632160baf127e2d8b05f0d742e99baadb3621e6791a57153', 'previous_carrier': 'sha256:3078223857cc4a2830fb2d0f04571a91e1e3d5e41bf95a134c5b8e66ac86bb26', 'previous_carrier_sha256': '278c69c70e93b1b111f0861dd642618ca402197d01463c8b97fe9615d68e9217', 'previous_installer_sha256': '45c24f930a0adb4d4e5ab2b8d80957d0e91628aeb70357fd4847fdf038039d6c', 'previous_rich_sha256': '7380870908d9d2df390970baa5f68836df3a35a69b71127d16ae29f5f978d352', 'previous_signed_artifact_id': 18158272418, 'previous_signed_artifact_sha256': 'f7085f6372abc73a7ed1045b80654e35d70b8921850d7513854e406e3c38a7de', 'reviewed_at': 1798583560, 'role_rebuild': False, 'role_rescan': False, 'schema': 'edge-installer-only-update-v1'}
PREVIOUS_PUBLISHED_AT=1798583765
def validate_installer_update(rich,now,fresh=True):
    ext=rich.get('installer_update')
    def require(ok):
        if not ok: raise Hold('Exact installer-only association unproved')
    require(type(ext) is dict and set(ext)=={'previous_signed_artifact_id', 'role_rescan', 'role_rebuild', 'installer_native_artifact_sha256', 'control_run', 'expires_at', 'previous_signed_artifact_sha256', 'installer_review_sha256', 'original_assurance_artifact_id', 'previous_installer_sha256', 'previous_carrier_sha256', 'previous_rich_sha256', 'original_assurance_sha256', 'previous_carrier', 'control_revision', 'installer_native_artifact_id', 'reviewed_at', 'schema'})
    require(ext['schema']=='edge-installer-only-update-v1' and ext['previous_carrier']==PREVIOUS_CARRIER and ext['previous_rich_sha256']==PREVIOUS_RICH_SHA and ext['previous_carrier_sha256']==PREVIOUS_CARRIER_SHA and ext['previous_signed_artifact_id']==PREVIOUS_ARTIFACT_ID and ext['previous_signed_artifact_sha256']==PREVIOUS_ARTIFACT_SHA and ext['original_assurance_artifact_id']==ORIGINAL_ASSURANCE_ID and ext['original_assurance_sha256']==ORIGINAL_ASSURANCE_SHA and ext['previous_installer_sha256']==PREVIOUS_INSTALLER_SHA)
    require(all(type(ext[k]) is str and re.fullmatch(r'(?!0+$)[a-f0-9]{64}',ext[k]) for k in ('installer_review_sha256','installer_native_artifact_sha256','control_revision')) and all(type(ext[k]) is int and ext[k]>0 for k in ('installer_native_artifact_id','control_run','reviewed_at','expires_at')))
    # The immediate prior #24 review was valid when signed;
    # its immutable historical expiry is not a new review's ceiling.
    require(PREVIOUS_UPDATE['reviewed_at']<=PREVIOUS_PUBLISHED_AT<PREVIOUS_UPDATE['expires_at']<=RISK_EXPIRY)
    require(PREVIOUS_PUBLISHED_AT<ext['reviewed_at']<=now+300 and ext['reviewed_at']<ext['expires_at']<=RISK_EXPIRY and (not fresh or now<ext['expires_at']) and ext['role_rebuild'] is False and ext['role_rescan'] is False)
    evidence=rich.get('evidence')
    require(type(evidence) is dict and type(evidence.get('installer_archive_sha256')) is str and re.fullmatch(r'(?!0+$)[a-f0-9]{64}',evidence['installer_archive_sha256']) and evidence['installer_archive_sha256']!=PREVIOUS_INSTALLER_SHA and evidence.get('risk_expires_at')==RISK_EXPIRY)
    old=dict(rich);old['installer_update']=PREVIOUS_UPDATE;old['evidence']=dict(evidence,installer_archive_sha256=PREVIOUS_INSTALLER_SHA)
    require(sha(json.dumps(old,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode())==PREVIOUS_RICH_SHA)

def verify_carrier(obj,requested,key,now,verify,bundle_check):
    need(type(obj) is list and len(obj)==1 and type(obj[0]) is dict)
    row=obj[0];refs=row.get('RepoDigests')
    need(type(refs) is list and all(type(x) is str for x in refs) and len(set(refs))==len(refs))
    own=[x for x in refs if x.startswith(PREFIX+'@')]
    need(len(own)==1 and digest(own[0].split('@',1)[1]) and requested==own[0])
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
    validate_installer_update(rich,now)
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
    need(ref==requested)
    Path('private.tar.gz').write_bytes(archive)
    print('Verified signed Edge release '+v['version'])
if __name__=='__main__':
    try:
        if sys.argv[1:]==['prepare-local']:raise SystemExit(prepare_local())
        main(*sys.argv[1:])
    except Exception:raise SystemExit('HOLD: exact signed release, private archive or local prerequisite failed') from None
PY
# Reuse the exact existing dedicated Edge credential, or only the explicitly
# owner-authorized inline GHCR entry from the protected root Docker config.
# No other registry credentials, helpers or settings are copied.
progress 'Check existing approved registry credentials; reuse when available.'
if /usr/bin/python3 -I -B bootstrap.py prepare-local; then :
else
    status=$?
    [[ $status == 3 ]] || die 'Existing Edge credential receipt is invalid.'
    read -r -s -p 'GHCR read:packages token: ' pat </dev/tty
    echo
    [[ -n $pat && $pat != github_pat_* ]] || die 'Use a classic package pull token.'
    printf '%s\n' "$pat" | docker login ghcr.io -u AngeliqueDawnbringer --password-stdin
    unset pat
fi
progress 'Fetch exact immutable signed installer carrier; no role rebuild.'
docker pull "$carrier" || die 'No signed Edge production carrier available; nothing installed.'
docker image inspect "$carrier" > carrier.json
progress 'Authenticate release signature and verify exact private installer archive.'
/usr/bin/python3 -I -B bootstrap.py "$carrier"
# Independently reviewed archive pin, also bound by signed carrier.

printf '%s  %s\n' "$pin" private.tar.gz | sha256sum --strict -c -
progress 'Run authenticated private source installation; existing rollback and runtime gates remain.'
/usr/bin/python3 -I -B install-edge.py "$work/private.tar.gz" "$pin" "$carrier" "${mode_selector[@]}"
