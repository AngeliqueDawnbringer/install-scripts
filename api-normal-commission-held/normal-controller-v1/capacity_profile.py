"""Held ordinary release-selected capacity profile; signed image config binds label.
The ordinary publisher must produce canonical label from reviewed compose and
native validated capacity. No host/registry or activation interface here.
"""
import hashlib,json,re
READY=False
LABEL='net.dawn.api.runtime-profile-v1'
ROLES=('public','broker','observer','intake','review','issuer','notify')
COMMANDS={'public':('gunicorn','--bind','unix:/socket/http.sock','--umask','7','--workers','4','--threads','6','--timeout','20','basic:application'), 'broker':('gunicorn','--bind','unix:/socket/http.sock','--umask','7','--workers','2','broker:worker_api'), 'observer':('python3','tasks.py','observe'), 'intake':('gunicorn','--bind','unix:/socket/http.sock','--umask','7','--workers','1','server:intake'), 'review':('gunicorn','--bind','unix:/socket/http.sock','--umask','7','--workers','1','server:review'), 'issuer':('python3','tasks.py','issue'), 'notify':('gunicorn','--bind','unix:/socket/http.sock','--umask','7','--workers','1','relay:application')}
MEMORY={r:512*1024*1024 if r in ('public','broker') else 128*1024*1024 for r in ROLES}
def need(ok):
 if not ok:raise ValueError('API_RUNTIME_PROFILE_HOLD')
def sha(b):return hashlib.sha256(b).hexdigest()
def canon(x):return json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode()
def hx(s):return type(s) is str and bool(re.fullmatch(r'(?!0+$)[0-9a-f]{64}',s))
def revision(s):return type(s) is str and bool(re.fullmatch(r'(?!0+$)(?:[0-9a-f]{40}|[0-9a-f]{64})',s))
def digest(s):return type(s) is str and s.startswith('sha256:') and hx(s[7:])
def strict(raw):
 def pairs(rows):
  out={}
  for k,v in rows:need(k not in out);out[k]=v
  return out
 v=json.loads(raw,object_pairs_hook=pairs,parse_constant=lambda _:need(False));need(canon(v)==raw);return v
def validate(v,rev):
 need(type(v) is dict and set(v)=={'schema','revision','compose_blob','roles'} and v['schema']=='api-runtime-profile-v1' and revision(rev) and v['revision']==rev and hx(v['compose_blob']) and type(v['roles']) is dict and set(v['roles'])==set(ROLES))
 for role,row in v['roles'].items():
  need(type(row) is dict and set(row)=={'memory_bytes','command'} and type(row['memory_bytes']) is int and row['memory_bytes']==MEMORY[role] and type(row['command']) is list and all(type(x) is str for x in row['command']) and tuple(row['command'])==COMMANDS[role])
 return v
def produce(compose,rev,model):
 # Input is the existing ordinary build's authenticated exact compose bytes
 # and Docker Compose normalized service model. Native producer wiring must
 # prove model from that exact protected checkout and actual capacity test.
 need(type(compose) is bytes and 0<len(compose)<=262144 and type(model) is dict and set(model)==set(ROLES))
 values={}
 for role,row in model.items():
  need(type(row) is dict and type(row.get('command')) is list);limit=row.get('mem_limit')
  need(type(limit) is int or type(limit) is str and bool(re.fullmatch(r'[1-9][0-9]{0,9}',limit)))
  values[role]={'memory_bytes':int(limit),'command':row['command']}
 v={'schema':'api-runtime-profile-v1','revision':rev,'compose_blob':sha(b'blob '+str(len(compose)).encode()+b'\0'+compose),'roles':values};return canon(validate(v,rev)).decode()
def consume(release,api,broker,verify_release):
 # The callback MUST be existing builder.verify_release with exact signed
 # carrier/key/role config and revision verification. No untrusted tag.
 need(type(release) is dict and revision(release.get('revision')) and callable(verify_release));doc=verify_release(release,tuple(release['order']));need(type(doc) is dict and doc.get('sha')==release['revision'])
 labels=[]
 for role,obj in (('api',api),('broker',broker)):
  ref='ghcr.io/angeliquedawnbringer/dawn-'+role+'@'+release[role+'_manifest'];need(digest(release[role+'_config']) and digest(release[role+'_manifest']) and type(obj) is dict and obj.get('Id')==release[role+'_config'] and type(obj.get('RepoDigests')) is list and len(set(obj['RepoDigests']))==len(obj['RepoDigests']) and ref in obj['RepoDigests'])
  c=obj['Config']['Labels'];need(type(c) is dict and c.get('org.opencontainers.image.revision')==release['revision']);label=c.get(LABEL);need(type(label) is str and 0<len(label)<=16384);labels.append(label)
 need(labels[0]==labels[1]);return validate(strict(labels[0].encode()),release['revision'])
def render(v,role,existing_options):
 validate(v,v['revision']);need(role in ROLES and type(existing_options) is list and all(type(x) is str for x in existing_options));opts=list(existing_options);hits=[i for i,x in enumerate(opts) if x=='--memory'];need(len(hits)==1 and hits[0]+1<len(opts) and opts[hits[0]+1]=='192m' and not any(x.startswith(('-m','--memory=','--memory-swap','--memory-reservation','--memory-swappiness')) for x in opts))
 row=v['roles'][role];opts[hits[0]+1]=str(row['memory_bytes']//(1024*1024))+'m';return opts,list(row['command'])
def verify_created(v,role,container):
 validate(v,v['revision']);need(role in ROLES and type(container) is dict and type(container['HostConfig']['Memory']) is int and container['HostConfig']['Memory']==v['roles'][role]['memory_bytes'] and canon(container['Config']['Cmd'])==canon(v['roles'][role]['command']));return True
