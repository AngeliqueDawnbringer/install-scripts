#!/usr/bin/python3
"""Read only existing signed API release envelopes. No pull, DB or deployment."""
import base64,contextlib,fcntl,hashlib,json,os,re,stat,subprocess,sys,time
from pathlib import Path
ROLL=Path('/var/lib/dawn-rollout/api/roll.py')
STATE=Path('/var/lib/dawn-rollout/api/state.json')
KEY=Path('/var/lib/dawn-rollout/api/public.pem')
# Public reviewed production-services controller source, not a local trust key.
ROLL_SHA='f5d471547835ac4b566f55cd1b45c123dd4a6fcb7eaaa9deaca3eb246269f5eb'
LOCKS=('dawn-patch','dawn-new','dawn-api-bootstrap','dawn-api-admin')
ROOT='ghcr.io/angeliquedawnbringer/'
REPO=ROOT+'dawn-api-release'
ENV={'PATH':'/usr/sbin:/usr/bin:/sbin:/bin','HOME':'/root','LANG':'C.UTF-8'}
DIGEST=re.compile(r'sha256:[0-9a-f]{64}')
PHASES=frozenset(('ROOT_ARGS','LOCK_METADATA','LOCK_ACQUIRE','CONTROLLER_FILE','STATE_FILE','PUBLIC_KEY_FILE',
 'CONTROLLER_PIN','LOCAL_RELEASE_LIST','LOCAL_RELEASE_ROWS','STATE_PAIR','RELEASE_REF_INSPECT',
 'RELEASE_LABEL_SELECT','SIGNATURE_FORMAT','SIGNATURE_MEMFD','SIGNATURE_VERIFY','SIGNED_SCOPE',
 'RELEASE_PAIR','SIGNED_ORDER','STATE_IMAGE_IDS','LOCAL_API_IMAGE','LOCAL_BROKER_IMAGE',
 'IMAGE_MATCH','FINAL_FILES','FINAL_LOCK','DONE'))
_phase='ROOT_ARGS'
def phase(name):
    global _phase
    need(name in PHASES);_phase=name
def need(ok):
    if not ok:raise RuntimeError('Readback held')
def sha(raw):return hashlib.sha256(raw).hexdigest()
def identity(s):return (s.st_dev,s.st_ino,s.st_mode,s.st_uid,s.st_gid,s.st_nlink,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
def safe(path,limit,private=False):
    st=path.lstat()
    need(path.resolve()==path and stat.S_ISREG(st.st_mode) and st.st_uid==0 and st.st_nlink==1 and not st.st_mode&0o022 and (not private or not st.st_mode&0o077) and st.st_size<=limit)
    with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW),'rb') as f:
        need(identity(os.fstat(f.fileno()))==identity(st))
        raw=f.read(limit+1)
        need(len(raw)==st.st_size and identity(os.fstat(f.fileno()))==identity(st))
    need(identity(path.lstat())==identity(st))
    return raw
@contextlib.contextmanager
def shared_locks():
    with contextlib.ExitStack() as stack:
        held=[]
        for name in LOCKS:
            phase('LOCK_METADATA')
            path=Path('/run')/(name+'.lock')
            st=path.lstat()
            need(path.resolve()==path and stat.S_ISREG(st.st_mode) and st.st_uid==0 and st.st_nlink==1 and not st.st_mode&0o022)
            fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
            stack.callback(os.close,fd)
            need(identity(os.fstat(fd))==identity(st))
            phase('LOCK_ACQUIRE')
            fcntl.flock(fd,fcntl.LOCK_SH|fcntl.LOCK_NB)
            need(identity(path.lstat())==identity(st))
            held.append((path,st))
        yield
        phase('FINAL_LOCK')
        for path,st in held:need(identity(path.lstat())==identity(st))
def docker(*args):
    # Fixed local inspections only. Do not fetch, tag or modify anything.
    need(args[:2] in (('image','ls'),('image','inspect')))
    return subprocess.check_output(['docker','--host','unix:///var/run/docker.sock',*args],env=ENV,stderr=subprocess.DEVNULL,timeout=30,text=True)
def inspect(ref):
    # Request only the exact fields required, never image environment or full metadata.
    keys=('net.dawn.release','net.dawn.signature') if ref.startswith(REPO+'@') else ('org.opencontainers.image.revision',)
    need(ref.startswith(REPO+'@') or ref.startswith(ROOT+'dawn-api@') or ref.startswith(ROOT+'dawn-broker@'))
    fmt='{{json .Id}}\t{{json .RepoDigests}}'+''.join('\t{{json (index .Config.Labels "'+k+'")}}' for k in keys)
    rows=docker('image','inspect','--format',fmt,ref).splitlines()
    need(len(rows)==1)
    fields=rows[0].split('\t');need(len(fields)==2+len(keys))
    values=[json.loads(field) for field in fields]
    return dict(Id=values[0],RepoDigests=values[1],Config={'Labels':dict(zip(keys,values[2:]))})
def local_refs():
    refs={}
    phase('LOCAL_RELEASE_LIST')
    lines=docker('image','ls','--all','--digests','--no-trunc','--format','{{.Repository}}\t{{.Digest}}\t{{.ID}}').splitlines()
    phase('LOCAL_RELEASE_ROWS')
    for line in lines:
        fields=line.split('\t')
        if len(fields)!=3 or fields[0]!=REPO or not DIGEST.fullmatch(fields[1]):continue
        need(DIGEST.fullmatch(fields[2]))
        ref=REPO+'@'+fields[1]
        need(ref not in refs or refs[ref]==fields[2])
        refs[ref]=fields[2]
    need(0<len(refs)<=100)
    return refs
def version_hint(labels):
    if type(labels) is not dict:return None
    data=labels.get('net.dawn.release')
    if type(data) is not str or len(data)>22000:return None
    try:
        raw=base64.b64decode(data,validate=True)
        v=json.loads(raw)
    except (ValueError,TypeError):return None
    return v.get('version') if type(v) is dict else None
@contextlib.contextmanager
def sealed_memfd(label,raw):
    need(sys.platform=='linux')
    fd=os.memfd_create(label,os.MFD_CLOEXEC|os.MFD_ALLOW_SEALING)
    try:
        remaining=memoryview(raw)
        while remaining:
            n=os.write(fd,remaining);need(n>0);remaining=remaining[n:]
        os.lseek(fd,0,os.SEEK_SET)
        # Linux UAPI constants from linux/fcntl.h; some Python builds omit them.
        add=getattr(fcntl,'F_ADD_SEALS',1033);get=getattr(fcntl,'F_GET_SEALS',1034)
        mask=getattr(fcntl,'F_SEAL_WRITE',8)|getattr(fcntl,'F_SEAL_GROW',4)|getattr(fcntl,'F_SEAL_SHRINK',2)|getattr(fcntl,'F_SEAL_SEAL',1)
        fcntl.fcntl(fd,add,mask);need(fcntl.fcntl(fd,get)&mask==mask)
        yield fd
    finally:os.close(fd)
def unique(pairs):
    out={}
    for k,v in pairs:
        need(k not in out);out[k]=v
    return out
def verify_labels(labels,key):
    # Same exact scope as the pinned public controller, but verify protected
    # bytes in anonymous sealed memory; no temporary files or key reopening.
    phase('SIGNATURE_FORMAT')
    data,sig=[base64.b64decode(labels['net.dawn.'+k],validate=True) for k in ('release','signature')]
    need(0<len(data)<=16384 and len(sig)==64 and 0<len(key)<=8192)
    phase('SIGNATURE_MEMFD')
    with sealed_memfd('dawn-release-public',key) as k, sealed_memfd('dawn-release-data',data) as d, sealed_memfd('dawn-release-signature',sig) as sg:
        files=[f'/proc/self/fd/{fd}' for fd in (k,d,sg)]
        phase('SIGNATURE_VERIFY')
        subprocess.run(['openssl','pkeyutl','-verify','-rawin','-pubin','-inkey',files[0],'-in',files[1],'-sigfile',files[2]],
                       pass_fds=(k,d,sg),env=ENV,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=15)
    phase('SIGNED_SCOPE')
    v=json.loads(data,object_pairs_hook=unique)
    need(type(v) is dict and v['environment']=='production' and v['branch']=='staging' and
         v['repo']=='AngeliqueDawnbringer/dawnbringer-api' and v['component']=='api' and v['names']==['dawn-api','dawn-broker','dawn-worker'])
    need(re.fullmatch('[a-f0-9]{40}|[a-f0-9]{64}',v['sha']) and re.fullmatch(r'20[0-9]{2}\.[0-9]{2}\.[0-9]{2}-[0-9]{3,}\.[0-9]+',v['version']))
    need(all(type(v[k]) is int and v[k]>0 for k in ('time','run','attempt')) and v['time']<time.time()+300)
    need(type(v['images']) is list and len(v['images'])==3 and all(type(d) is str and DIGEST.fullmatch(d) for d in v['images']))
    return v
def readback(state,refs,image_inspect,verify):
    phase('STATE_PAIR')
    need(type(state) is dict and {state.get('active'),state.get('previous')}=={'blue','green'} and 'pending' not in state and 'retiring' not in state and not state.get('retry'))
    slots=(state['active'],state['previous'])
    versions={slot:state['versions'][slot] for slot in slots}
    need(len(set(versions.values()))==2)
    found={}
    for ref,expected_id in refs.items():
        phase('RELEASE_REF_INSPECT')
        need(ref.startswith(REPO+'@') and DIGEST.fullmatch(ref.split('@',1)[1]) and DIGEST.fullmatch(expected_id))
        envelope=image_inspect(ref)
        need(envelope.get('Id')==expected_id and ref in (envelope.get('RepoDigests') or []))
        phase('RELEASE_LABEL_SELECT')
        labels=envelope.get('Config',{}).get('Labels')
        hint=version_hint(labels)
        if hint not in versions.values():continue
        # The hint is untrusted selection only; exact installed verifier must pass.
        need(hint not in found and type(labels.get('net.dawn.signature')) is str and len(labels['net.dawn.signature'])<=256)
        signed=verify({'net.dawn.release':labels['net.dawn.release'],'net.dawn.signature':labels['net.dawn.signature']})
        need(signed['version']==hint)
        found[hint]=(ref,signed)
    phase('RELEASE_PAIR')
    need(set(found)==set(versions.values()))
    phase('SIGNED_ORDER')
    order=state.get('order')
    need(type(order) is list and len(order)==2 and all(type(v) is int and v>0 for v in order))
    active_signed=found[versions[slots[0]]][1];previous_signed=found[versions[slots[1]]][1]
    active_order=[active_signed['run'],active_signed['attempt']];previous_order=[previous_signed['run'],previous_signed['attempt']]
    need(all(type(v) is int and v>0 for v in active_order+previous_order) and active_order==order and previous_order<active_order)
    out=[]
    for slot in slots:
        version=versions[slot];ref,signed=found[version]
        phase('STATE_IMAGE_IDS')
        ids=state['ids'][slot]
        need(type(ids) is list and len(ids)==2 and all(type(i) is str and DIGEST.fullmatch(i) for i in ids))
        need(signed['names']==['dawn-api','dawn-broker','dawn-worker'] and len(signed['images'])==3)
        for i,name in enumerate(signed['names'][:2]):
            phase('LOCAL_API_IMAGE' if i==0 else 'LOCAL_BROKER_IMAGE')
            image_ref=ROOT+name+'@'+signed['images'][i]
            image=image_inspect(image_ref)
            phase('IMAGE_MATCH')
            need(image.get('Id')==ids[i] and image_ref in (image.get('RepoDigests') or []) and
                 image.get('Config',{}).get('Labels',{}).get('org.opencontainers.image.revision')==signed['sha'])
        out.append(dict(slot=slot,version=version,pointer_binding_sha256=sha(ref.encode()),
                        revision_binding_sha256=sha(signed['sha'].encode()),signature_verified=True,local_api_broker_image_matches_state=True))
    return dict(active=slots[0],previous=slots[1],signed_order_verified=True,slots=out)
def main():
    phase('ROOT_ARGS')
    need(os.geteuid()==0 and sys.argv[1:]==[])
    with shared_locks():
        phase('CONTROLLER_FILE');roll=safe(ROLL,65536)
        phase('STATE_FILE');state_raw=safe(STATE,65536,True)
        phase('PUBLIC_KEY_FILE');key=safe(KEY,8192)
        phase('CONTROLLER_PIN')
        need(sha(roll)==ROLL_SHA)
        phase('STATE_PAIR');state=json.loads(state_raw)
        result=readback(state,local_refs(),inspect,lambda labels:verify_labels(labels,key))
        phase('FINAL_FILES')
        need(safe(ROLL,65536)==roll and safe(STATE,65536,True)==state_raw and safe(KEY,8192)==key)
    phase('DONE')
    print(json.dumps(dict(schema='dns-signed-release-readback-v1',**result,controller_sha256=ROLL_SHA,
         public_key_sha256=sha(key),database_accessed=False,runtime_container_rechecked=False,host_changed=False),sort_keys=True))
if __name__=='__main__':
    try:main()
    except Exception:
        print('HOLD phase='+(_phase if _phase in PHASES else 'ROOT_ARGS')+'; no database or deployment action.',file=sys.stderr)
        sys.exit(1)
