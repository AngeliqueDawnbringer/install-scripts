#!/bin/bash
# Explicit owner-run repair for the 13 Edge certificate key lineages only.
set +x
set -euo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C.UTF-8
if (( EUID != 0 )); then echo 'HOLD: run as root with sudo.' >&2; exit 1; fi
if (( $# > 1 )) || { (( $# == 1 )) && [[ $1 != --check ]]; }; then
    echo 'Usage: sudo bash edge-key-permissions.sh [--check]' >&2; exit 1
fi
exec /usr/bin/python3 -I -B - "$@" <<'PYTHON'
import os
import re
import stat
import sys
from contextlib import ExitStack
from pathlib import Path

LINEAGES=(
    'api.dawnbringer.net','broker.dawnbringer.net','cdns.cloud',
    'dawn-family-jeanie.dawnbringer.net','dawn-family-tino.dawnbringer.net',
    'dawnbringer.net','new.dawnbringer.net','oceandns.nl',
    'respectmyprivacy.net','sedoexperts.nl','serveroffline.net',
    'techshift-ecdsa','techshift.eu',
)
KEY=re.compile(r'privkey[1-9][0-9]*[.]pem\Z')
KEY_LIKE=re.compile(r'privkey[0-9]+[.]pem\Z')
FORBIDDEN_XATTR=('system.posix_acl_access','system.posix_acl_default','security.capability')
DIR_FLAGS=os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW
FILE_FLAGS=os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK

def need(ok):
    if not ok: raise ValueError('certificate key scope could not be verified')

def identity(st):
    return st.st_dev,st.st_ino,st.st_uid,st.st_gid,st.st_mode,st.st_nlink,st.st_ctime_ns

def safe_dir(st,owner):
    need(stat.S_ISDIR(st.st_mode) and st.st_uid==owner and not st.st_mode&0o022)

def no_extended_access(path):
    need(not any(x in FORBIDDEN_XATTR for x in os.listxattr(path)))

def safe_file(st,owner):
    need(stat.S_ISREG(st.st_mode) and st.st_uid==owner and st.st_nlink==1 and not st.st_mode&0o7000)

def open_dir(stack,base,name,owner):
    fd=os.open(name,DIR_FLAGS,dir_fd=base)
    stack.callback(os.close,fd)
    safe_dir(os.fstat(fd),owner);no_extended_access(fd)
    return fd

def exact_link(fd,owner,domain,root):
    st=os.stat('privkey.pem',dir_fd=fd,follow_symlinks=False)
    need(stat.S_ISLNK(st.st_mode) and st.st_uid==owner and st.st_nlink==1)
    target=os.readlink('privkey.pem',dir_fd=fd)
    # Certbot may retain either the canonical relative or canonical absolute
    # symlink. Both must identify this exact lineage's archive leaf; never
    # resolve or follow an arbitrary target, normalise traversal, or change it.
    prefixes=('../../archive/'+domain+'/',str(Path(root)/'archive'/domain)+'/')
    matches=[target[len(prefix):] for prefix in prefixes
             if target.startswith(prefix) and KEY.fullmatch(target[len(prefix):])]
    need(len(matches)==1)
    return identity(st),matches[0]

def open_key(stack,fd,name,owner):
    before=os.stat(name,dir_fd=fd,follow_symlinks=False)
    safe_file(before,owner)
    key=os.open(name,FILE_FLAGS,dir_fd=fd)
    stack.callback(os.close,key)
    current=os.fstat(key)
    safe_file(current,owner)
    need(identity(before)==identity(current));no_extended_access(key)
    return key,identity(current)

def key_names(fd):
    names=os.listdir(fd)
    need(all(KEY.fullmatch(x) for x in names if KEY_LIKE.fullmatch(x)))
    return sorted(x for x in names if KEY.fullmatch(x))

def plan(root,owner,stack):
    # All directories are opened without following symlinks. In production the
    # caller is fixed to /etc/letsencrypt, never a path from CLI/environment.
    root=Path(root)
    need(root.is_absolute() and root.resolve(strict=True)==root)
    for ancestor in (root,*root.parents):
        safe_dir(ancestor.lstat(),owner);no_extended_access(ancestor)
    top=open_dir(stack,None,str(root),owner)
    live=open_dir(stack,top,'live',owner);archive=open_dir(stack,top,'archive',owner)
    rows=[]
    for domain in LINEAGES:
        l=open_dir(stack,live,domain,owner);a=open_dir(stack,archive,domain,owner)
        link_id,current=exact_link(l,owner,domain,root)
        names=key_names(a)
        need(current in names and 0<len(names)<=1024)
        keys=[]
        for name in names:
            key,ident=open_key(stack,a,name,owner)
            keys.append((name,key,ident))
        rows.append((domain,l,a,link_id,current,keys))
    return rows

def revalidate(rows,owner,root):
    for domain,l,a,link_id,current,keys in rows:
        need(exact_link(l,owner,domain,root)==(link_id,current))
        need(key_names(a)==[x[0] for x in keys])
        for name,key,ident in keys:
            need(identity(os.fstat(key))==ident and identity(os.stat(name,dir_fd=a,follow_symlinks=False))==ident)

def run(root,owner,gid,check):
    with ExitStack() as stack:
        rows=plan(root,owner,stack)
        # Revalidate every lineage and inode before the first permission change.
        revalidate(rows,owner,root)
        if not check:
            # Remove historical access first; never change historical ownership.
            for domain,l,a,link_id,current,keys in rows:
                for name,key,ident in keys:
                    if name!=current:
                        need(identity(os.fstat(key))==ident and identity(os.stat(name,dir_fd=a,follow_symlinks=False))==ident)
                        if stat.S_IMODE(os.fstat(key).st_mode)!=0o600:os.fchmod(key,0o600)
            for domain,l,a,link_id,current,keys in rows:
                need(exact_link(l,owner,domain,root)==(link_id,current))
                key,ident=next((key,ident) for name,key,ident in keys if name==current)
                st=os.fstat(key)
                need(identity(st)==ident and identity(os.stat(current,dir_fd=a,follow_symlinks=False))==ident)
                if st.st_gid!=gid:
                    # Narrow before changing group, then grant only the reviewed
                    # active group read bit. Historical owners/groups stay put.
                    os.fchmod(key,0o600);os.fchown(key,-1,gid);os.fchmod(key,0o640)
                elif stat.S_IMODE(st.st_mode)!=0o640:os.fchmod(key,0o640)
        for domain,l,a,link_id,current,keys in rows:
            need(exact_link(l,owner,domain,root)==(link_id,current))
            for name,key,ident in keys:
                st=os.fstat(key);pathst=os.stat(name,dir_fd=a,follow_symlinks=False)
                safe_file(st,owner)
                need(identity(st)==identity(pathst))
                if not check:
                    need(stat.S_IMODE(st.st_mode)==(0o640 if name==current else 0o600))
                    need(st.st_gid==(gid if name==current else ident[3]))
        if check:
            pending=sum(stat.S_IMODE(os.fstat(key).st_mode)!=(0o640 if name==current else 0o600)
                        or (name==current and os.fstat(key).st_gid!=gid)
                        for _,_,_,_,current,keys in rows for name,key,_ in keys)
            print(f'CHECK: inspected {len(rows)} exact lineages; {pending} key permission changes needed; no changes made.')
        else:
            print(f'PASS: repaired {len(rows)} exact key lineages; {sum(len(x[5])-1 for x in rows)} historical keys; no key contents read.')

if __name__=='__main__':
    try:
        need(os.geteuid()==0 and sys.argv[1:] in ([],['--check']))
        run('/etc/letsencrypt',0,33,sys.argv[1:]==['--check'])
    except (OSError,ValueError):
        print('HOLD: exact certificate-key permission operation incomplete or unsafe; no key contents read.',file=sys.stderr)
        raise SystemExit(1) from None
PYTHON
