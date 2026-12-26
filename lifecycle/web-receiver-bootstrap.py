#!/usr/bin/env python3
"""Install exactly the reviewed web receiver from a locally supplied file.

Owner-local one-time upgrade, no new signing keys, no timer/container changes.
Default preflight is read-only. Only the exact old and new receiver hashes work.
"""
import argparse, fcntl, hashlib, json, os, stat, subprocess, tempfile
from pathlib import Path
OLD="0336dbf58e012d19ecdce6a94b23e4d8cf06aa6c373a2cb9ee62dd5f62393773"
NEW="ba4bf22980b239a8347e4957d3e4862b7d26652a0ff4bb3e4a6f1bb44147d3c1"
DEST=Path("/etc/dawn-web-production/update.py")
BACKUP=DEST.with_name("update.py.before-hardening-v1")
STATE=Path("/var/lib/dawn-web-production/state.json")
ENV={"PATH":"/usr/sbin:/usr/bin:/sbin:/bin","LANG":"C.UTF-8","HOME":"/root"}

def need(ok,msg):
    if not ok: raise RuntimeError(msg)

def digest(b):return hashlib.sha256(b).hexdigest()

def read(p,privileged=True):
    st=p.lstat()
    need(stat.S_ISREG(st.st_mode) and not p.is_symlink() and st.st_nlink==1 and
         0<st.st_size<=1048576,"unexpected file")
    if privileged:
        need(st.st_uid==0 and not st.st_mode&0o022 and p.resolve()==p,"unsafe installed file")
    return p.read_bytes()

def atomic(p,data,replace=False):
    with tempfile.NamedTemporaryFile(dir=p.parent,prefix=".receiver-",delete=False) as f:
        tmp=Path(f.name);f.write(data);os.fchmod(f.fileno(),0o700);f.flush();os.fsync(f.fileno())
    try:
        if replace:os.replace(tmp,p)
        else:os.link(tmp,p)
    finally:
        if tmp.exists():tmp.unlink()
    fd=os.open(p.parent,os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)

def journal():
    st=json.loads(read(STATE))
    need("pending" not in st and not st.get("retiring") and st.get("active") in ("blue","green"),
         "deployment journal not stable")
    return st

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("candidate")
    parser.add_argument("action",choices=("preflight","apply"),default="preflight",nargs="?")
    a=parser.parse_args()
    need(os.geteuid()==0,"main production host sudo required")
    ready=read(Path(a.candidate),False)
    need(digest(ready)==NEW,"candidate hash mismatch")
    compile(ready,"reviewed-web-receiver","exec")
    old=read(DEST)
    need(digest(old)==OLD,"installed receiver changed; review current version")
    need(not BACKUP.exists() and not BACKUP.is_symlink(),"backup already exists; preserve evidence")
    journal()
    # Existing receiver preflight takes the same local locks and checks actual
    # active website health/routing without performing a deployment.
    subprocess.run(["python3","-I",str(DEST),"preflight"],env=ENV,check=True,timeout=60)
    if a.action=="preflight":
        print(json.dumps({"preflight":True,"receiver_replaced":False,
                          "new_authority":False,"application_restarts":0},separators=(",",":")))
        return
    handles=[]
    try:
        for name in ("dawn-patch","dawn-new"):
            p=Path("/run")/(name+".lock")
            need(not p.is_symlink() and p.resolve()==p,"unsafe lock")
            f=p.open("a")
            handles.append(f)
            fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        need(digest(read(DEST))==OLD,"installed receiver changed")
        journal()
        atomic(BACKUP,old)
        try:
            atomic(DEST,ready,replace=True)
            need(digest(read(DEST))==NEW,"receiver readback mismatch")
        except Exception:
            atomic(DEST,old,replace=True)
            raise
    finally:
        for f in reversed(handles):f.close()
    print(json.dumps({"preflight":True,"receiver_replaced":True,
                      "prior_receiver_preserved":True,"application_restarts":0,
                      "new_authority":False,"next_real_updater_run_verified":False},
                      separators=(",",":")))

if __name__=="__main__":
    try:main()
    except Exception as e:
        print("HOLD",str(e) if isinstance(e,RuntimeError) else type(e).__name__)
        raise SystemExit(1)
