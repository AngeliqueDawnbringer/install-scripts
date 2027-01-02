"""Inert header proof projection for already authenticated own-role observations.
No signature verification, discovery, network, Docker, mount or execution here.
The future fixed V4/V5 or family adapter must first independently authenticate the
signed release, retained state, raw image manifest/config and exact container IDs
under its existing custody. This helper cannot admit a target or select a route.
"""
import hashlib,json,math,re
READY=False
PREFIX='ghcr.io/angeliquedawnbringer/dawn-'
OWNER='AngeliqueDawnbringer/'
ROLES={'api':('dawnbringer-api','api','public','net.dawn.build-identity','1'),
       'jeanie':('jeanie.dawnbringer.net','jeanie','web','net.dawn.family-slot-header','v1'),
       'tino':('tino.dawnbringer.net','tino','web','net.dawn.family-slot-header','v1')}
RESERVED={'DAWN_BUILD_REVISION','DAWN_BUILD_SLOT','DAWN_DEPLOYMENT_SLOT'}
MANIFEST={'application/vnd.oci.image.manifest.v1+json','application/vnd.docker.distribution.manifest.v2+json'}
CONFIG={'application/vnd.oci.image.config.v1+json','application/vnd.docker.container.image.v1+json'}

def need(ok,reason):
    if not ok: raise RuntimeError(reason)

def revision(s):return type(s) is str and re.fullmatch(r'[a-f0-9]{40}|[a-f0-9]{64}',s) is not None and any(x!='0' for x in s)
def digest(s):return type(s) is str and s.startswith('sha256:') and len(s)==71 and revision(s[7:])
def raw_digest(b):return 'sha256:'+hashlib.sha256(b).hexdigest()
def strict(b):
    need(type(b) is bytes and 0<len(b)<=1048576,'RAW_BOUND')
    def pairs(xs):
        d={}
        for k,v in xs:need(k not in d,'DUPLICATE_JSON');d[k]=v
        return d
    def finite(value):
        result=float(value);need(math.isfinite(result),'NONFINITE_JSON');return result
    try:return json.loads(b,object_pairs_hook=pairs,parse_constant=lambda _:need(False,'NONFINITE_JSON'),parse_float=finite)
    except (ValueError,UnicodeError,RecursionError):raise RuntimeError('RAW_JSON') from None

def project(component,item,slot,verified_release,version,manifest_raw,config_raw,image):
    """Projection only. verified_release is an existing trusted verifier result,
    never an API request or arbitrary caller authority. Version is retained slot
    version, not current mutable alias. Raw config binds the code-support label.
    No result for private roles; missing support yields UNKNOWN, not slot proof.
    """
    need(component in ROLES and slot in ('blue','green'),'ROLE_SLOT')
    repo,role,public,label,cap=ROLES[component]
    if item!=public:return None
    d=verified_release
    need(type(d) is dict and d.get('repo')==OWNER+repo and d.get('component')==role
         and d.get('environment')=='production' and d.get('branch')=='staging'
         and d.get('version')==version and type(version) is str and revision(d.get('sha')),'SIGNED_SCOPE')
    names=['dawn-api','dawn-broker','dawn-worker'] if component=='api' else ['dawn-'+role]
    need(d.get('names')==names and type(d.get('images')) is list and len(d['images'])==len(names)
         and all(digest(x) for x in d['images']),'SIGNED_ROLES')
    m=strict(manifest_raw);c=strict(config_raw)
    need(raw_digest(manifest_raw)==d['images'][0] and type(m) is dict and type(m.get('schemaVersion')) is int and m['schemaVersion']==2
         and m.get('mediaType') in MANIFEST and type(m.get('layers')) is list and bool(m['layers']),'MANIFEST')
    desc=m.get('config');need(type(desc) is dict and set(desc)=={'mediaType','digest','size'} and desc['mediaType'] in CONFIG
         and type(desc['size']) is int and desc['size']==len(config_raw) and digest(desc['digest'])
         and desc['digest']==raw_digest(config_raw),'CONFIG_DESCRIPTOR')
    need(type(c) is dict and c.get('os')=='linux' and c.get('architecture')=='amd64' and type(c.get('config')) is dict,'CONFIG_PLATFORM')
    cfg=c['config'];labels=cfg.get('Labels');need(type(labels) is dict and labels.get('org.opencontainers.image.source')=='https://github.com/'+OWNER+repo
         and labels.get('org.opencontainers.image.revision')==d['sha'],'SIGNED_PROVENANCE')
    ref=PREFIX+role+'@'+d['images'][0]
    need(type(image) is dict and image.get('Id')==desc['digest'] and type(image.get('RepoDigests')) is list
         and all(type(x) is str for x in image['RepoDigests']) and len(set(image['RepoDigests']))==len(image['RepoDigests'])
         and ref in image['RepoDigests'] and image.get('Os')=='linux' and image.get('Architecture')=='amd64'
         and type(image.get('Config')) is dict and image['Config'].get('Labels')==labels
         and image['Config'].get('Env')==cfg.get('Env'),'LOCAL_IMAGE')
    env=cfg.get('Env');need(type(env) is list and all(type(x) is str and '=' in x and '\x00' not in x for x in env),'IMAGE_ENV')
    need(not any(x.split('=',1)[0] in RESERVED for x in env),'IMAGE_RESERVED_ENV')
    if label not in labels:return None
    need(labels[label]==cap,'UNKNOWN_CAPABILITY')
    additions=({'DAWN_BUILD_REVISION':d['sha'],'DAWN_BUILD_SLOT':slot} if component=='api' else {'DAWN_DEPLOYMENT_SLOT':slot})
    return {'component':component,'item':item,'slot':slot,'revision':d['sha'],'config':desc['digest'],'ref':ref,'env':additions}

def options(proof):
    if proof is None:return []
    return [v for k,x in proof['env'].items() for v in ('-e',k+'='+x)]

def created(proof,row,container_id):
    need(proof is not None,'CAPABILITY_UNKNOWN')
    comp=proof['component'];slot=proof['slot'];name=('/dawn-api-public-' if comp=='api' else '/dawn-'+comp+'-')+slot
    need(type(container_id) is str and len(container_id)==64 and revision(container_id) and type(row) is dict
         and row.get('Id')==container_id and row.get('Name')==name and row.get('Image')==proof['config'],'CONTAINER_ID')
    cfg=row.get('Config');need(type(cfg) is dict and type(cfg.get('Labels')) is dict and cfg['Labels'].get('net.dawn.slot')==comp+'-'+slot,'CONTAINER_OWNER')
    env=cfg.get('Env');need(type(env) is list and all(type(x) is str and '=' in x and '\x00' not in x for x in env),'CONTAINER_ENV')
    found=[x for x in env if x.split('=',1)[0] in RESERVED]
    need(sorted(found)==sorted(k+'='+v for k,v in proof['env'].items()),'CONTAINER_RESERVED_ENV')
    return True

def identity_headers(raw,proof):
    """One 2xx header block; exact case-insensitive reserved values, no trailers."""
    need(proof is not None,'CAPABILITY_UNKNOWN')
    need(type(raw) is str and len(raw)<=32768 and '\x00' not in raw,'HEADER_BOUND')
    normalized=raw.replace('\r\n','\n')
    need(normalized.endswith('\n\n'),'HEADER_INCOMPLETE')
    lines=normalized.split('\n')
    need(bool(re.fullmatch(r'HTTP/(?:1\.[01]|2|3) 2[0-9]{2}(?: [^\r\n]*)?',lines[0])),'HEADER_STATUS')
    values={'x-dawn-build':[],'x-dawn-slot':[]};terminated=False
    for line in lines[1:]:
        if not line:terminated=True;continue
        need(not terminated and not line[0].isspace() and ':' in line and not line.startswith('HTTP/'),'HEADER_BLOCK')
        k,v=line.split(':',1)
        need(bool(re.fullmatch(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+",k)) and not any(ord(x)<32 and x!='\t' or ord(x)==127 for x in v),'HEADER_FIELD')
        if k.lower() in values:values[k.lower()].append(v.strip(' \t'))
    need(values=={'x-dawn-build':[proof['revision']],'x-dawn-slot':[proof['slot']]},'HEADER_IDENTITY')
    return True

def observed(proof,responses,*,selected_slot=None):
    """Fixed trusted adapter captures normal and spoofed requests independently
    after successful complete transport, never partial stdout after a failure.
    Direct origin always required. Selected route only with already authenticated
    independent own route selection; this does not authenticate that selection.
    """
    need(proof is not None,'CAPABILITY_UNKNOWN')
    need(selected_slot is None or selected_slot==proof['slot'],'SELECTED_SLOT')
    paths=('/health','/v1/basic/amp/status') if proof['component']=='api' else ('/',)
    origins=('direct',) if selected_slot is None else ('direct','selected')
    expected={(o,p,k) for o in origins for p in paths for k in ('normal','spoofed')}
    need(type(responses) is dict and set(responses)==expected,'RESPONSE_SCOPE')
    for key in sorted(expected):identity_headers(responses[key],proof)
    return 'DIRECT_AND_SELECTED_HEADERS' if selected_slot is not None else 'DIRECT_HEADERS_ONLY'

def execute(*args,**kwargs):raise RuntimeError('BUILD_IDENTITY_HELD')
