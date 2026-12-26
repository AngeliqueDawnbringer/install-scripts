#!/usr/bin/env python3
"""One-use wrapper for the already-reviewed admin-only retirement continuation."""
import fcntl,hashlib,os,stat,sys
from pathlib import Path
ADMIN='d248928a80ac7b44da3f857bd014c3fb86f744101e6932324e209670987f87ee'
BASE='176c5a8c6e161ebc16a47134a8e6e64201f749c42f0417ed621d10f8684f8197'
def need(ok,msg):
    if not ok: raise RuntimeError(msg)
def sha(raw):return hashlib.sha256(raw).hexdigest()
def exact(directory,name,size,digest):
    fd=os.open(name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=directory)
    with os.fdopen(fd,'rb') as f:
        a=os.fstat(f.fileno())
        need(stat.S_ISREG(a.st_mode) and a.st_nlink==1 and not a.st_mode&0o022 and a.st_size==size,'Unsafe or changed downloaded '+name)
        raw=f.read(size+1);b=os.fstat(f.fileno())
        c=os.stat(name,dir_fd=directory,follow_symlinks=False)
        fields=lambda t:(t.st_dev,t.st_ino,t.st_size,t.st_mtime_ns,t.st_ctime_ns,t.st_mode,t.st_uid,t.st_nlink)
        need(fields(a)==fields(b)==fields(c) and len(raw)==size and sha(raw)==digest,'Checksum mismatch '+name)
    return raw
def load_verified(admin_raw,base_raw,here):
    need(len(admin_raw)==45977 and sha(admin_raw)==ADMIN and len(base_raw)==59850 and sha(base_raw)==BASE,'Downloaded script hash mismatch')
    admin={'__name__':'adminnext_verified','__file__':str(here/'adminfix.py')}
    exec(compile(admin_raw,admin['__file__'],'exec'),admin)
    # The unchanged load_base reads and hashes exact bytes itself. Supply a
    # sealed, process-local memory file instead of reopening the download.
    fd=os.memfd_create('dawn-fix-reviewed',os.MFD_CLOEXEC|os.MFD_ALLOW_SEALING)
    try:
        remaining=memoryview(base_raw)
        while remaining:
            n=os.write(fd,remaining)
            need(n>0,'Protected source copy failed')
            remaining=remaining[n:]
        # Linux UAPI constants in linux/fcntl.h; some Python builds omit them.
        add=getattr(fcntl,'F_ADD_SEALS',1033);get=getattr(fcntl,'F_GET_SEALS',1034)
        seals=0x0001|0x0002|0x0004|0x0008
        fcntl.fcntl(fd,add,seals)
        need(fcntl.fcntl(fd,get)&seals==seals,'Protected source seal failed')
        base=admin['load_base'](Path('/proc/self/fd')/str(fd))
    finally:os.close(fd)
    return admin,base
def main():
    need(os.geteuid()==0,'Run using sudo')
    need(len(sys.argv)==1,'No arguments accepted')
    os.umask(0o077)
    os.environ.clear()
    os.environ.update(PATH='/usr/sbin:/usr/bin:/sbin:/bin',HOME='/root',LANG='C.UTF-8')
    here=Path(__file__).resolve().parent
    directory=os.open(here,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        admin_raw=exact(directory,'adminfix.py',45977,ADMIN)
        base_raw=exact(directory,'dawn-fix.py',59850,BASE)
    finally:os.close(directory)
    admin,base=load_verified(admin_raw,base_raw,here)
    # This is the existing exact approved function, not adminfix.main().
    # No standby check or additional mutation logic.
    admin['install_continuation'](base)
if __name__=='__main__':
    try:main()
    except Exception as e:
        print('HOLD admin continuation: '+(str(e) if isinstance(e,RuntimeError) else type(e).__name__),file=sys.stderr)
        raise SystemExit(1)
