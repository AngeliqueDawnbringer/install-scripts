#!/usr/bin/env python3
"""Fixed service-sandbox increment for the observed Dawnbringer updater versions.

Preflight by default. Apply only explicitly. No timer stops, application restarts,
new daemon, generic unit targets, Docker action, signer or network credentials.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import tempfile

CONTROLLERS = {
    "dawn-web-production.service": (
        "/etc/dawn-web-production/update.py",
        "0336dbf58e012d19ecdce6a94b23e4d8cf06aa6c373a2cb9ee62dd5f62393773"),
    **{"dawn-production@"+r+".service": (
        "/var/lib/dawn-rollout/"+r+"/roll.py",
        "f5d471547835ac4b566f55cd1b45c123dd4a6fcb7eaaa9deaca3eb246269f5eb")
       for r in ("api","jeanie","tino")},
    "dawn-production@sbom.service": (
        "/var/lib/dawn-rollout/sbom/roll.py",
        "d2bcc8a841f57d4f33df6f9652e23cf69a646f2b0eb0ad9a3f3139f3ac45ec38"),
}
PROPERTIES = {
    "NoNewPrivileges":"yes",
    "PrivateTmp":"yes",
    "ProtectKernelTunables":"yes",
    "ProtectKernelModules":"yes",
    "ProtectControlGroups":"yes",
    "RestrictRealtime":"yes",
    "LockPersonality":"yes",
    "RestrictSUIDSGID":"yes",
}
DROPIN = ("[Service]\n"+"".join(k+"="+v+"\n" for k,v in PROPERTIES.items())).encode()
UNIT_ROOT = Path("/etc/systemd/system")
NAME = "70-dawn-updater-hardening.conf"
ENV = {"PATH":"/usr/sbin:/usr/bin:/sbin:/bin", "LANG":"C.UTF-8", "HOME":"/root"}


def require(ok, msg):
    if not ok:
        raise RuntimeError(msg)


def run(args):
    p=subprocess.run(args,env=ENV,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                     text=True,check=True,timeout=30)
    return p.stdout


def properties(unit):
    keys=("LoadState","ActiveState","Type","ExecStart","FragmentPath",*PROPERTIES)
    raw=run(["systemctl","show",unit,*("--property="+k for k in keys)])
    return dict(line.split("=",1) for line in raw.splitlines() if "=" in line)


def protected_file(path):
    p=Path(path)
    st=p.lstat()
    require(stat.S_ISREG(st.st_mode) and st.st_uid==0 and not st.st_mode&0o022
            and st.st_nlink==1 and p.resolve()==p and 0<st.st_size<=1048576,
            "unsafe controller or drop-in")
    return p.read_bytes()


def safe_directory(p):
    require(p.resolve()==p,"unexpected drop-in directory")
    if p.exists():
        st=p.lstat()
        require(stat.S_ISDIR(st.st_mode) and st.st_uid==0 and not st.st_mode&0o022,
                "unsafe drop-in directory")
    else:
        require(not p.is_symlink(),"unexpected drop-in symlink")


def preflight():
    plans=[]
    for unit,(path,wanted_hash) in CONTROLLERS.items():
        raw=protected_file(path)
        require(hashlib.sha256(raw).hexdigest()==wanted_hash,
                "installed controller changed: "+unit)
        props=properties(unit)
        require(props.get("LoadState")=="loaded" and props.get("Type")=="oneshot"
                and props.get("ActiveState")=="inactive"
                and path in props.get("ExecStart",""), "updater busy or changed: "+unit)
        # Match the protected service owner, never set hardening on arbitrary unit.
        require(props.get("FragmentPath") in (str(UNIT_ROOT/unit),
                str(UNIT_ROOT/"dawn-production@.service")), "unit ownership changed")
        directory=UNIT_ROOT/(unit+".d")
        safe_directory(directory)
        target=directory/NAME
        exists=target.exists() or target.is_symlink()
        if exists:
            require(protected_file(target)==DROPIN,"existing hardening drop-in differs: "+unit)
        plans.append((unit,directory,target,exists,{k:props.get(k) for k in PROPERTIES}))
    return plans


def install(target):
    # Exclusive publication: refuse to overwrite any existing file.
    fd,tmp=tempfile.mkstemp(prefix=".hardening-",dir=target.parent)
    try:
        with os.fdopen(fd,"wb") as stream:
            os.fchmod(stream.fileno(),0o644)
            stream.write(DROPIN)
            stream.flush()
            os.fsync(stream.fileno())
        os.link(tmp,target)
    finally:
        os.unlink(tmp)


def apply(plans):
    created=[]
    try:
        for unit,directory,target,exists,_ in plans:
            if exists:
                continue
            directory.mkdir(mode=0o755,exist_ok=True)
            safe_directory(directory)
            install(target)
            created.append(target)
        # Daemon-reload does not restart running services. Subsequent scheduled
        # oneshots receive these restrictions. Application health is unchanged
        # by this operation itself and remains the normal updater's check.
        run(["systemctl","daemon-reload"])
        for unit,_,_,_,_ in plans:
            props=properties(unit)
            require(all(props.get(k)==v for k,v in PROPERTIES.items()),
                    "effective setting mismatch: "+unit)
    except Exception:
        for target in reversed(created):
            if protected_file(target)==DROPIN:
                target.unlink()
        run(["systemctl","daemon-reload"])
        raise


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("action",choices=("preflight","apply"),default="preflight",nargs="?")
    args=parser.parse_args()
    require(os.geteuid()==0,"run on the intended main production host with sudo")
    plans=preflight()
    if args.action=="apply":
        apply(plans)
    print(json.dumps({"schema":"dawn-updater-unit-hardening-v1","action":args.action,
        "units":[{"unit":unit,"already_present":exists,"capacities":props}
                 for unit,directory,target,exists,props in plans],
        "effective_settings_verified":args.action=="apply","application_restarts":0,
        "actual_next_updater_run_verified":False},
        separators=(",",":"),sort_keys=True))


if __name__=="__main__":
    try:
        main()
    except Exception as exc:
        # Fixed messages are safe; do not dump subprocess environment or errors.
        print("HOLD",str(exc) if isinstance(exc,RuntimeError) else type(exc).__name__)
        raise SystemExit(1)
