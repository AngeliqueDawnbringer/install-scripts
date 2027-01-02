"""Held dynamic ordinary API candidate admission. No networking, signing or mutation.
The sole future caller is the reviewed fixed registry reader/cache adapter under
the installed controller's local source/role/rollback custody. No receipt URL,
caller-provided version, optional feature or peer source is an input.
"""
import base64
import datetime
import hashlib
import json
import math
import re
from capacity_profile import consume, canon, digest, hx, need

READY = False
REPO = "AngeliqueDawnbringer/dawnbringer-api"
PREFIX = "ghcr.io/angeliquedawnbringer/dawn-"
CARRIER = PREFIX + "api-release"
CHANNEL = CARRIER + ":normal-candidate-v1"
COMPOSE = "688ad30b5f10ac5c61e8ee32315b179fc65e5f781fd0bc2533f7a4308e2f77a9"
ROLES = ("api","broker","worker","github-admin","drone-standby","php-worker","php-reports")
MANIFEST_TYPES = {"application/vnd.oci.image.manifest.v1+json",
                  "application/vnd.docker.distribution.manifest.v2+json"}
LAYER_TYPES = {'application/vnd.oci.image.layer.v1.tar','application/vnd.oci.image.layer.v1.tar+gzip','application/vnd.oci.image.layer.v1.tar+zstd','application/vnd.docker.image.rootfs.diff.tar.gzip'}
CONFIG_BY_MEDIA = {'application/vnd.oci.image.manifest.v1+json':'application/vnd.oci.image.config.v1+json',
                   'application/vnd.docker.distribution.manifest.v2+json':'application/vnd.docker.container.image.v1+json'}
LAYERS_BY_MEDIA = {'application/vnd.oci.image.manifest.v1+json':{x for x in LAYER_TYPES if x.startswith('application/vnd.oci.')},
                   'application/vnd.docker.distribution.manifest.v2+json':{'application/vnd.docker.image.rootfs.diff.tar.gzip'}}

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def strict(raw, cap):
    need(type(raw) is bytes and 0 < len(raw) <= cap)
    def unique(rows):
        value = {}
        for k,v in rows:
            need(k not in value)
            value[k] = v
        return value
    return json.loads(raw, object_pairs_hook=unique, parse_constant=lambda _: need(False))

def decode(value, cap):
    need(type(value) is str and 0 < len(value) <= (cap+2)//3*4)
    raw = base64.b64decode(value, validate=True)
    need(0 < len(raw) <= cap and base64.b64encode(raw).decode() == value)
    return raw

def order(value):
    need(type(value) in (tuple,list) and len(value)==2 and
         all(type(x) is int and 0<x<=2**53-1 for x in value))
    return tuple(value)

def payload(body, signature, verify_key, now, fresh):
    need(len(signature)==64 and verify_key(body,signature) is True)
    d = strict(body,65536)
    need(type(d) is dict and set(d)=={'bases','environment','version','names','component','branch','repo','sha','run','attempt','time','images','runtimes'})
    need(d['repo']==REPO and d['environment']=='production' and d['branch']=='staging' and d['component']=='api'
         and d['names']==['dawn-api','dawn-broker','dawn-worker'] and hx(d['sha']))
    order((d['run'], d['attempt']))
    need(type(now) in (int,float) and math.isfinite(now) and type(d['time']) is int and 0<d['time']<=now<=2**53-1)
    if fresh:
        need(now-d['time']<=7*86400)
    date = datetime.datetime.fromtimestamp(d['time'],datetime.timezone.utc)
    m = re.fullmatch(r'([0-9]{4}\.[0-9]{2}\.[0-9]{2})-([0-9]{3,})\.([1-9][0-9]*)',d['version']) if type(d['version']) is str else None
    need(m is not None and len(m[2])<=8 and len(m[3])<=16)
    day = datetime.datetime.strptime(m[1],'%Y.%m.%d').date()
    need(day==date.date() or (day==date.date()-datetime.timedelta(days=1) and date.hour==0 and date.minute<20))
    build=int(m[2]);need(0<build and m[2]==str(build).zfill(3) and int(m[3])==d['attempt'])
    need(type(d['bases']) is list and len(d['bases'])==4 and all(type(x) is str and '@sha256:' in x and digest('sha256:'+x.rsplit('@sha256:',1)[1]) for x in d['bases']))
    need(type(d['images']) is list and len(d['images'])==3 and type(d['runtimes']) is dict and set(d['runtimes'])==set(ROLES[3:]))
    values=dict(zip(ROLES[:3],d['images'])) | d['runtimes']
    need(all(digest(v) for v in values.values()))
    return d, values

def manifest(raw, expected=None, *, zero=False):
    """Authenticated raw OCI/Docker schema2 bytes, never a manifest-list guess."""
    m=strict(raw,1048576)
    identity="sha256:"+sha(raw)
    need(expected is None or identity==expected)
    need(type(m) is dict and m.get('schemaVersion')==2 and type(m['schemaVersion']) is int
         and m.get('mediaType') in MANIFEST_TYPES and type(m.get('layers')) is list
         and set(m)=={'schemaVersion','mediaType','config','layers'})
    c=m.get('config')
    need(type(c) is dict and set(c)=={'mediaType','digest','size'} and c.get('mediaType')==CONFIG_BY_MEDIA[m['mediaType']] and digest(c.get('digest'))
         and type(c.get('size')) is int and 0<c['size']<=1048576)
    need((m['layers']==[]) if zero else (0<len(m['layers'])<=128))
    for layer in m['layers']:
        need(type(layer) is dict and set(layer)=={'mediaType','digest','size'} and layer['mediaType'] in LAYERS_BY_MEDIA[m['mediaType']]
             and digest(layer['digest']) and type(layer['size']) is int and 0<layer['size']<=2**53-1)
    return identity,c['digest']

def inspect_exact(inspect, ref, config, *, revision=None):
    v=inspect("image",ref)
    need(type(v) is dict and v.get('Id')==config and type(v.get('RepoDigests')) is list
         and len(set(v['RepoDigests']))==len(v['RepoDigests']) and ref in v['RepoDigests'])
    labels=v['Config']['Labels']
    need(type(labels) is dict and labels.get('org.opencontainers.image.source')=="https://github.com/"+REPO)
    if revision is not None:
        need(v.get('Os')=='linux' and v.get('Architecture')=='amd64' and labels.get('org.opencontainers.image.revision')==revision)
    return v,labels

def capture(read_manifest, inspect, verify_key, fence, clock, incumbent):
    """Read-only contract. read_manifest MUST be fixed authenticated GHCR
    raw manifest getter (no input URI from caller), with local immutable cache
    acquisition complete beforehand. incumbent is independently verified own
    current signed active/rollback state, not a passed arbitrary floor.
    """
    need(type(incumbent) is dict and set(incumbent)=={'order','carrier_ref','carrier_config','payload_sha256','revision'}
         and type(incumbent['carrier_ref']) is str and incumbent['carrier_ref'].startswith(CARRIER+"@")
         and digest(incumbent['carrier_ref'].split('@',1)[1]) and digest(incumbent['carrier_config']) and hx(incumbent['payload_sha256']) and hx(incumbent['revision']))
    prior=order(incumbent['order'])
    times=[]
    def now():
        n=clock()
        need(type(n) in (int,float) and math.isfinite(n) and 0<n<=2**53-1 and (not times or n>=times[-1]))
        times.append(n)
        return n
    def observe():
        fence()
        ca,cc=manifest(read_manifest(CHANNEL),zero=True)
        cref=CARRIER+"@"+ca
        need(manifest(read_manifest(cref),ca,zero=True)==(ca,cc))
        carrier,labels=inspect_exact(inspect,cref,cc)
        body=decode(labels.get('net.dawn.release'),65536)
        sig=decode(labels.get('net.dawn.signature'),64)
        d,values=payload(body,sig,verify_key,now(),True)
        current=order((d['run'],d['attempt']))
        need(current>=prior)
        v={'carrier_ref':cref,'carrier_config':cc,'payload_sha256':sha(body),'revision':d['sha'],'version':d['version'],'order':list(current)}
        rows={};imgs={};proof={}
        for role in ROLES:
            ref=PREFIX+role+"@"+values[role]
            md,conf=manifest(read_manifest(ref),values[role])
            img,ls=inspect_exact(inspect,ref,conf,revision=d['sha'])
            rows[role]={'role':role,'name':PREFIX+role,'digest':md,'config_id':conf}
            imgs[role]=img
            proof[role]=[img['Id'],img['RepoDigests'],ls]
        for role in ('api','broker'):
            v[role+'_manifest']=rows[role]['digest']
            v[role+'_config']=rows[role]['config_id']
        prof=consume(v,imgs['api'],imgs['broker'],
                     lambda target,expected:(need(canon(target)==canon(v) and order(expected)==current),d)[1])
        need(prof['compose_blob']==COMPOSE)
        if current==prior:
            need(all(v[k]==incumbent[k] for k in ('carrier_ref','carrier_config','payload_sha256','revision')))
        result={'schema':'api-normal-candidate-v5','channel':CHANNEL,'release':v,'roles':rows,
                'profile':prof,'profile_sha256':sha(canon(prof)),
                'signed_payload':base64.b64encode(body).decode(),
                'signature':base64.b64encode(sig).decode(),
                'no_change':current==prior,'activation_authorized':False,'publication_authorized':False}
        fence()
        return result,canon([carrier['Id'],carrier['RepoDigests'],labels,proof])
    a,ap=observe()
    b,bp=observe()
    need(canon(a)==canon(b) and ap==bp)
    fence()
    d,_=payload(decode(a['signed_payload'],65536),decode(a['signature'],64),verify_key,now(),True)
    # The channel must still be exactly the admitted manifest after the last
    # role inspection and signature verification, not only before them.
    v=a['release']
    need(manifest(read_manifest(CHANNEL),zero=True)==(v['carrier_ref'].split('@',1)[1],v['carrier_config']))
    fence()
    need(now()-d['time']<=7*86400)
    fence()
    return a

def resolve(*args, **kwargs):
    need(READY is True)
    return capture(*args, **kwargs)
