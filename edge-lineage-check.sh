#!/bin/bash
# Read-only metadata diagnostic for the 13 reviewed Edge Certbot lineages.
set +x
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C.UTF-8
if (( EUID != 0 || $# != 0 )); then echo 'HOLD: run sudo bash edge-lineage-check.sh with no arguments.' >&2; exit 1; fi
exec /usr/bin/python3 -I -B - <<'PYTHON'
import os
import re
import stat
from pathlib import Path

LINEAGES=(
    'api.dawnbringer.net','broker.dawnbringer.net','cdns.cloud',
    'dawn-family-jeanie.dawnbringer.net','dawn-family-tino.dawnbringer.net',
    'dawnbringer.net','new.dawnbringer.net','oceandns.nl',
    'respectmyprivacy.net','sedoexperts.nl','serveroffline.net',
    'techshift-ecdsa','techshift.eu',
)
LEAVES=('cert','chain','fullchain','privkey')
REQUIRED={x+'.pem' for x in LEAVES}
ARCHIVE_NAME=re.compile(r'(?:cert|chain|fullchain|privkey)[1-9][0-9]*[.]pem\Z')
ACL=('system.posix_acl_access','system.posix_acl_default')
XATTR=(*ACL,'security.capability')

def flags(p,directory,owner):
    """Match the signed installer's safe() metadata predicates, no file open."""
    found=set()
    try:
        s=p.lstat()
        if not (p.is_absolute() and p.resolve(strict=True)==p and not stat.S_ISLNK(s.st_mode)):found.add('PATH')
        if not (stat.S_ISDIR(s.st_mode) if directory else stat.S_ISREG(s.st_mode)):found.add('TYPE')
        if s.st_uid!=owner:found.add('OWNER')
        if s.st_mode&0o022:found.add('WRITE_MODE')
        if any(x in XATTR for x in os.listxattr(p,follow_symlinks=False)):found.add('ACL_CAP')
        for q in p.parents:
            ps=q.lstat()
            if not stat.S_ISDIR(ps.st_mode) or stat.S_ISLNK(ps.st_mode):found.add('PARENT_TYPE')
            if ps.st_uid!=owner:found.add('PARENT_OWNER')
            if ps.st_mode&0o022:found.add('PARENT_MODE')
            if any(x in ACL for x in os.listxattr(q,follow_symlinks=False)):found.add('PARENT_ACL')
        if not directory:
            if s.st_nlink!=1:found.add('NLINK')
            if not 0<s.st_size<=2097152:found.add('SIZE')
        return s,found
    except (OSError,RuntimeError,ValueError):
        found.add('METADATA')
        return None,found

def observe(p,owner,recipient=False,private=False):
    s,found=flags(p,False,owner)
    if s is not None:
        mode=stat.S_IMODE(s.st_mode)
        if recipient and not ((s.st_gid==33 and mode&0o040) or mode&0o004):found.add('RECIPIENT_READ')
        if private and mode&0o007:found.add('KEY_WORLD')
    return found

def leaf(path,archive,kind,owner):
    p=path/(kind+'.pem')
    found=set()
    try:
        s=p.lstat()
        if not stat.S_ISLNK(s.st_mode):return {'LINK_TYPE'}
        if s.st_uid!=owner:found.add('LINK_OWNER')
        # The signed installer resolves this exact link and then requires the
        # exact same lineage archive plus canonical numbered leaf name. No
        # contents read, no raw target or metadata value is printed.
        target=p.resolve(strict=True)
        if target.parent!=archive or not re.fullmatch(kind+r'[1-9][0-9]*[.]pem',target.name):
            found.add('LINK_TARGET')
            return found
        found.update(observe(target,owner,True,kind=='privkey'))
    except (OSError,RuntimeError,ValueError):
        found.add('LINK_METADATA')
    return found

def inspect(root,owner):
    root=Path(root);results={}
    for domain in LINEAGES:
        live=root/'live'/domain;archive=root/'archive'/domain;row={}
        row['LIVE_DIR']=flags(live,True,owner)[1]
        row['ARCHIVE_DIR']=flags(archive,True,owner)[1]
        try:
            if row['LIVE_DIR']:raise ValueError('unsafe live directory')
            names={x.name for x in live.iterdir()}
            row['LIVE_NAMES']=set() if REQUIRED<=names<=REQUIRED|{'README'} else {'FILE_SET'}
            if 'README' in names:row['README']=observe(live/'README',owner)
        except (OSError,RuntimeError,ValueError):row['LIVE_NAMES']={'METADATA'}
        for kind in LEAVES:row[kind.upper()]=({'DIRECTORY_HOLD'} if row['LIVE_DIR'] or row['ARCHIVE_DIR'] else leaf(live,archive,kind,owner))
        row['ARCHIVE_NAMES']=set();row['ARCHIVE_CERT']=set();row['ARCHIVE_CHAIN']=set();row['ARCHIVE_FULLCHAIN']=set();row['ARCHIVE_PRIVKEY']=set()
        try:
            if row['ARCHIVE_DIR']:raise ValueError('unsafe archive directory')
            for p in archive.iterdir():
                if not ARCHIVE_NAME.fullmatch(p.name):
                    row['ARCHIVE_NAMES'].add('FILE_SET');continue
                kind=re.match(r'^[a-z]+',p.name).group()
                row['ARCHIVE_'+kind.upper()].update(observe(p,owner,False,kind=='privkey'))
        except (OSError,RuntimeError,ValueError):row['ARCHIVE_NAMES'].add('METADATA')
        results[domain]=row
    return results

def runtime_metadata(root,owner):
    # The signed installer names staged roots runtime-<64 hex> under the fixed
    # /etc/dawn-edge parent. Do not read state or receipt files to guess the
    # current root, and never output a root hash or inspect any runtime file.
    root=Path(root);row={'ROOT':flags(root,True,owner)[1],'CANDIDATE_DIR':set(),
                         'PUBLIC_DIR':set(),'PRIVATE_DIR':set()}
    if row['ROOT']:return 0,row
    count=0
    try:
        for path in root.iterdir():
            if not re.fullmatch(r'runtime-[a-f0-9]{64}',path.name):continue
            count+=1
            if count>128:
                row['CANDIDATE_DIR'].add('LIMIT');break
            candidate=flags(path,True,owner)[1];row['CANDIDATE_DIR'].update(candidate)
            if candidate:continue
            row['PUBLIC_DIR'].update(flags(path/'public-candidate',True,owner)[1])
            row['PRIVATE_DIR'].update(flags(path/'runtime-private',True,owner)[1])
    except (OSError,RuntimeError,ValueError):
        row['ROOT'].add('METADATA')
    return count,row

if __name__=='__main__':
    results=inspect('/etc/letsencrypt',0)
    failures=0
    for domain,row in results.items():
        bad=[predicate+':'+','.join(sorted(codes)) for predicate,codes in row.items() if codes]
        failures+=bool(bad)
        print(domain+' '+('HOLD '+' '.join(bad) if bad else 'PASS metadata'))
    count,runtime=runtime_metadata('/etc/dawn-edge',0)
    runtime_bad=[predicate+':'+','.join(sorted(codes)) for predicate,codes in runtime.items() if codes]
    print('RUNTIME_DIRS aggregate '+str(count)+' candidate(s); current root not inferred; '+('HOLD '+' '.join(runtime_bad) if runtime_bad else 'PASS metadata' if count else 'NOT_OBSERVED'))
    print(f'CHECK: {len(results)} lineages inspected; {failures} metadata holds. No files opened or key contents read; no changes made.')
    raise SystemExit(1 if failures or runtime_bad else 0)
PYTHON
