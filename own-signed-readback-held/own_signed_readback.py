"""Held read-only report of independently authenticated own API slot evidence.

No host capture, key-file access, Docker, registry, route, or controller invocation.
An eventual fixed V4 adapter must authenticate committed source/marker/witness/boot,
own settled state, signed local roles and custody under existing retained OFDs, and
repeat the observation. This projection independently checks public signatures and
returns redacted bindings only. It never authenticates the collector itself.
"""
from contextlib import contextmanager
import datetime, fcntl, hashlib, json, os, re, subprocess, sys

READY=False
DER_SHA='71f1e4b38943570e3b75f833b7c8a0234c3103c9381f6a0fdad09b6af797b0da'
SOURCE_SHA='f7f1495f1e62f7edfd6903509fbd15f45908d5371d27ce5fc3fe5b5e265f1096'
PACKAGE_SHA='2aa064a40df1182853944b17489fa785969b6cd768c1ac34b33560b52a5dec01'
REPO='AngeliqueDawnbringer/dawnbringer-api'
CARRIER='ghcr.io/angeliquedawnbringer/dawn-api-release@'
ROLES=('public','broker','intake','review','notify','issuer','observer')
CLOSE_FIELDS={'schema','source_sha256','package_sha256','marker_sha256','witness_sha256','state_sha256','boot_id','observed_at','active','previous','order','versions','ids','slots','active_jobs','retained_jobs','optional_absent','settled','route_asserted'}
MAX_CLOCK=2**53-1

def need(ok):
    if not ok: raise ValueError('OWN_SIGNED_READBACK_HOLD')
def sha(b):return hashlib.sha256(b).hexdigest()
def hx(v):return type(v) is str and re.fullmatch(r'(?!0+$)[0-9a-f]{64}',v) is not None
def dg(v):return type(v) is str and v.startswith('sha256:') and hx(v[7:])
def pos(v):return type(v) is int and 0<v<=MAX_CLOCK
def order(v):
    need(type(v) is list and len(v)==2 and all(pos(x) for x in v));return tuple(v)
def canon(v):return json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode()
def decode(raw,cap=65536):
    need(type(raw) is bytes and 0<len(raw)<=cap)
    def unique(rows):
        result=dict(rows);need(len(result)==len(rows));return result
    def reject(_):raise ValueError('OWN_SIGNED_READBACK_HOLD')
    return json.loads(raw.decode('utf-8'),object_pairs_hook=unique,parse_constant=reject,parse_float=reject)

@contextmanager
def sealed_memfd(label,raw):
    need(sys.platform=='linux' and type(raw) is bytes and 0<len(raw)<=65536)
    fd=os.memfd_create(label,os.MFD_CLOEXEC|os.MFD_ALLOW_SEALING)
    try:
        remaining=memoryview(raw)
        while remaining:
            n=os.write(fd,remaining);need(n>0);remaining=remaining[n:]
        os.lseek(fd,0,os.SEEK_SET)
        add=getattr(fcntl,'F_ADD_SEALS',1033);get=getattr(fcntl,'F_GET_SEALS',1034)
        mask=getattr(fcntl,'F_SEAL_WRITE',8)|getattr(fcntl,'F_SEAL_GROW',4)|getattr(fcntl,'F_SEAL_SHRINK',2)|getattr(fcntl,'F_SEAL_SEAL',1)
        fcntl.fcntl(fd,add,mask);need(fcntl.fcntl(fd,get)&mask==mask)
        yield fd
    finally:os.close(fd)

def verify_payload(der,body,sig,observed):
    need(type(der) is bytes and len(der)==44 and der[:12]==bytes.fromhex('302a300506032b6570032100') and sha(der)==DER_SHA)
    need(type(body) is bytes and 0<len(body)<=65536 and type(sig) is bytes and len(sig)==64 and pos(observed))
    with sealed_memfd('dawn-public-key',der) as k,sealed_memfd('dawn-release-body',body) as d,sealed_memfd('dawn-release-sig',sig) as sg:
        p=subprocess.run(['/usr/bin/openssl','pkeyutl','-verify','-rawin','-pubin','-keyform','DER','-inkey',f'/proc/self/fd/{k}','-in',f'/proc/self/fd/{d}','-sigfile',f'/proc/self/fd/{sg}'],
             pass_fds=(k,d,sg),env={'PATH':'/usr/bin:/bin','LANG':'C','HOME':'/nonexistent'},stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=15,check=False)
        need(p.returncode==0)
    v=decode(body)
    need(type(v) is dict and set(v)=={'attempt','bases','branch','component','environment','images','names','repo','run','runtimes','sha','time','version'})
    need(json.dumps(v,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()==body)
    need(v['branch']=='staging' and v['environment']=='production' and v['component']=='api' and v['repo']==REPO and hx(v['sha']))
    need(all(pos(v[k]) for k in ('run','attempt','time')) and v['time']<=observed)
    m=re.fullmatch(r'(20[0-9]{2}\.[0-9]{2}\.[0-9]{2})-([0-9]{3,8})\.([1-9][0-9]{0,15})',v['version']) if type(v['version']) is str else None
    need(m is not None and int(m[2])>0 and str(int(m[2])).zfill(3)==m[2] and int(m[3])==v['attempt'])
    stamp=datetime.datetime.fromtimestamp(v['time'],datetime.timezone.utc)
    day=datetime.datetime.strptime(m[1],'%Y.%m.%d').date()
    need(day==stamp.date() or (day==stamp.date()-datetime.timedelta(days=1) and stamp.hour==0 and stamp.minute<20))
    bases=v['bases'];need(type(bases) is list and len(bases)==4)
    # The existing API base resolver obtains one digest per official library
    # tag and emits complete references in LC_ALL=C order. Verify that contract,
    # not a hardcoded current PHP/Python/Debian version or a mutable registry.
    tags=[]
    for ref in bases:
        need(type(ref) is str and 0<len(ref)<=326 and ref.count('@')==1)
        tag,digest=ref.split('@')
        need(re.fullmatch(r'[a-z0-9]+(?:[._-]+[a-z0-9]+)*:[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}',tag) is not None and len(tag.split(':')[0])<=128 and dg(digest))
        tags.append(tag)
    need(len(set(tags))==4 and bases==sorted(bases))
    need(v['names']==['dawn-api','dawn-broker','dawn-worker'] and type(v['images']) is list and len(v['images'])==3 and all(dg(x) for x in v['images']))
    need(type(v['runtimes']) is dict and set(v['runtimes'])=={'github-admin','drone-standby','php-worker','php-reports'} and all(dg(x) for x in v['runtimes'].values()))
    return v

def report(*,before,after,expected_sha,observed_at,checked_at,der,envelopes):
    """Only trusted fixed own-controller capture input, not a public request.

    Capture is a minimal projection of two independently authenticated, equal
    own settled observations. Exact raw carrier labels are separately captured
    from their selected immutable local carrier under retained custody. No
    mutable alias or peer source is an input. An absent actual capture is unknown.
    """
    try:
        need(type(before) is bytes and before==after and type(after) is bytes and hx(expected_sha) and sha(before)==expected_sha)
        need(pos(observed_at) and pos(checked_at) and 0<=checked_at-observed_at<=30)
        v=decode(before);need(canon(v)==before and type(v) is dict and set(v)==CLOSE_FIELDS and v['schema']=='api-own-signed-capture-v1')
        need(v['source_sha256']==SOURCE_SHA and v['package_sha256']==PACKAGE_SHA and all(hx(v[k]) for k in ('marker_sha256','witness_sha256','state_sha256')))
        need(type(v['boot_id']) is str and re.fullmatch(r'[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}',v['boot_id']) is not None and v['boot_id']!='00000000-0000-0000-0000-000000000000')
        need(type(v['observed_at']) is int and v['observed_at']==observed_at and v['settled'] is True and v['route_asserted'] is False and v['optional_absent'] is True)
        a,b=v['active'],v['previous'];need({a,b}=={'blue','green'})
        need(v['active_jobs']==[True,True] and all(type(x) is bool for x in v['active_jobs']) and v['retained_jobs']==[False,False] and all(type(x) is bool for x in v['retained_jobs']))
        active_order=order(v['order'])
        need(all(type(v[k]) is dict and set(v[k])=={a,b} for k in ('ids','versions','slots')) and type(envelopes) is dict and set(envelopes)=={a,b})
        result=[];all_ids=set();carriers=set();configs=set();orders={};manifest_configs={}
        for slot in (a,b):
            p=v['slots'][slot];need(type(p) is dict and set(p)=={'slot','revision','carrier_ref','carrier_config','payload_sha256','roles'} and p['slot']==slot and hx(p['revision']) and dg(p['carrier_config']) and hx(p['payload_sha256']))
            ref=p['carrier_ref'];need(type(ref) is str and ref.startswith(CARRIER) and dg(ref[len(CARRIER):]) and ref not in carriers and p['carrier_config'] not in configs)
            carriers.add(ref);configs.add(p['carrier_config'])
            e=envelopes[slot];need(type(e) is dict and set(e)=={'carrier_ref','carrier_config','payload','signature'} and e['carrier_ref']==ref and e['carrier_config']==p['carrier_config'])
            body=e['payload'];sig=e['signature'];need(type(body) is bytes and sha(body)==p['payload_sha256'])
            doc=verify_payload(der,body,sig,observed_at)
            need(doc['sha']==p['revision'] and doc['version']==v['versions'][slot]);orders[slot]=order([doc['run'],doc['attempt']])
            roles=p['roles'];need(type(roles) is dict and set(roles)==set(ROLES))
            state_ids=v['ids'][slot];need(type(state_ids) is list and len(state_ids)==2 and all(dg(i) for i in state_ids))
            for role in ROLES:
                row=roles[role];need(type(row) is dict and set(row)=={'manifest','config','container_id'} and dg(row['manifest']) and dg(row['config']) and hx(row['container_id']) and row['container_id'] not in all_ids)
                all_ids.add(row['container_id']);idx=1 if role=='broker' else 0
                need(row['manifest']==doc['images'][idx] and row['config']==state_ids[idx])
                need(manifest_configs.setdefault(row['manifest'],row['config'])==row['config'])
            result.append({'slot':slot,'version':doc['version'],'carrier_binding_sha256':sha(ref.encode()),'revision_binding_sha256':sha(doc['sha'].encode()),'signature_verified':True,'local_roles_match':True})
        need(v['versions'][a]!=v['versions'][b] and orders[a]==active_order and orders[b]<active_order)
        return {'schema':'api-own-signed-readback-held-v1','status':'matched-offline','active':a,'previous':b,'slots':result,'signed_order_verified':True,'route_selection_asserted':False,'collection_authorized':False}
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError,OSError,RecursionError,subprocess.SubprocessError):
        return {'schema':'api-own-signed-readback-held-v1','status':'unknown','route_selection_asserted':False,'collection_authorized':False}

def execute(*args,**kwargs):raise RuntimeError('OWN_SIGNED_READBACK_NOT_COMMISSIONED')
