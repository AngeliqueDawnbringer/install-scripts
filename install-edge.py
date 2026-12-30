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
