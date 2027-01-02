"""Held explicit NORMAL target resolver, no pointer, Docker pulls or activation.
Trusted existing Authority.inspect/verify_key and retained OFD fence only.
The pin is the separately reviewed immutable provider receipt, never user input.
"""
import base64,datetime,hashlib,json,re
from capacity_profile import consume,canon,digest,hx,need
READY=True
RECEIPT_SHA='7615df949ace65934c73ebd04540d360097bbc02fc525ab60de8b4611557d760'
ARTIFACT_SHA='963943ab8c285d0a0b3e96784141a1fb263d7757c16e2361bc31e953ba47bd1a'
REVISION='dc5ba3db02c772ac649ffa6eabba26c70f185bc03a21c76ed31e0bc2cc819917'
CARRIER='sha256:862c9e8f9dd2fcf9055f5caa89474d365f8ac19f39d13e37647c7d5e23f310b8'
CARRIER_CONFIG='sha256:3970323ea60bc7b159e96bb8f28c137d4c094e31f7b150270806281909806c52'
CONTROL_ORDER=(53176195260, 1)
KEY_DER_SHA='71f1e4b38943570e3b75f833b7c8a0234c3103c9381f6a0fdad09b6af797b0da'
COMPOSE_BLOB='688ad30b5f10ac5c61e8ee32315b179fc65e5f781fd0bc2533f7a4308e2f77a9'
G='ghcr.io/angeliquedawnbringer/dawn-'
REPO='AngeliqueDawnbringer/dawnbringer-api'
ROLES=('api','broker','worker','github-admin','drone-standby','php-worker','php-reports')
def sha(b):return hashlib.sha256(b).hexdigest()
def strict(b):
 def pairs(rows):
  d={}
  for k,v in rows:need(k not in d);d[k]=v
  return d
 return json.loads(b,object_pairs_hook=pairs,parse_constant=lambda _:need(False))
def b64(s):
 need(type(s) is str and 0<len(s)<=87384)
 b=base64.b64decode(s,validate=True);need(base64.b64encode(b).decode()==s);return b
def order(v):
 need(type(v) in (tuple,list) and len(v)==2 and all(type(x) is int and 0<x<=2**53-1 for x in v));return tuple(v)
def fresh(doc,receipt,now):
 need(type(now) is int and 0<now<=2**53-1 and type(doc['time']) is int and 0<doc['time']<=now and now-doc['time']<=7*86400)
 need(type(receipt['observed_at']) is int and doc['time']<=receipt['observed_at']<=now)
 day=datetime.datetime.fromtimestamp(doc['time'],datetime.timezone.utc).strftime('%Y.%m.%d')
 need(type(doc['version']) is str and re.fullmatch(re.escape(day)+r'-[0-9]{3,}\.'+str(doc['attempt']),doc['version']))
def evidence(raw,verify_key,now):
 need(READY is True and hx(RECEIPT_SHA) and hx(ARTIFACT_SHA) and hx(REVISION) and digest(CARRIER) and digest(CARRIER_CONFIG) and order(CONTROL_ORDER))
 need(type(raw) is bytes and 0<len(raw)<=65536 and sha(raw)==RECEIPT_SHA)
 r=strict(raw);need(type(r) is dict and set(r)=={'schema','repository','revision','run','attempt','version','observed_at','roles','carrier','production_pointer','release_payload','release_signature','signer_public_der','scope'})
 need(r['schema']=='dawn-api-immutable-readback-v1' and r['repository']==REPO and r['production_pointer'] is None and r['scope']=='same-run immutable registry readback only; production pointer not advanced; actual host not observed')
 body=b64(r['release_payload']);sig=b64(r['release_signature']);der=b64(r['signer_public_der'])
 # Receipt DER is compared for provenance, NEVER passed as verification key.
 need(0<len(body)<=65536 and len(sig)==64 and sha(der)==KEY_DER_SHA and verify_key(body,sig) is True)
 d=strict(body);need(type(d) is dict and set(d)=={'bases','environment','version','names','component','branch','repo','sha','run','attempt','time','images','runtimes'})
 need(d['repo']==REPO and d['environment']=='production' and d['branch']=='staging' and d['component']=='api' and d['names']==['dawn-api','dawn-broker','dawn-worker'] and hx(d['sha']) and r['revision']==d['sha'] and r['version']==d['version'] and order([r['run'],r['attempt']])==order([d['run'],d['attempt']]))
 fresh(d,r,now);need(d['sha']==REVISION and order([d['run'],d['attempt']])==order(CONTROL_ORDER))
 need(type(d['bases']) is list and len(d['bases'])==4 and all(type(x) is str and '@sha256:' in x and digest('sha256:'+x.rsplit('@sha256:',1)[1]) for x in d['bases']))
 need(type(r['roles']) is list and len(r['roles'])==7 and type(d['images']) is list and len(d['images'])==3 and type(d['runtimes']) is dict and set(d['runtimes'])==set(ROLES[3:]))
 rows={}
 for role,row in zip(ROLES,r['roles']):
  need(type(row) is dict and set(row)=={'role','name','digest','config_id'} and row['role']==role and row['name']==G+role and digest(row['digest']) and digest(row['config_id']))
  rows[role]=row
 need(d['images']==[rows[x]['digest'] for x in ROLES[:3]] and d['runtimes']=={x:rows[x]['digest'] for x in ROLES[3:]})
 c=r['carrier'];need(type(c) is dict and set(c)=={'name','digest','config_id'} and c['name']==G+'api-release' and digest(c['digest']) and digest(c['config_id']) and c['digest']==CARRIER and c['config_id']==CARRIER_CONFIG)
 v=dict(carrier_ref=c['name']+'@'+c['digest'],carrier_config=c['config_id'],payload_sha256=sha(body),revision=d['sha'],version=d['version'],order=[d['run'],d['attempt']])
 for role in ROLES[:2]:v[role+'_manifest']=rows[role]['digest'];v[role+'_config']=rows[role]['config_id']
 return r,d,v
def resolve(raw,incumbent_order,inspect,verify_key,fence,clock):
 """Pure read-only seam. Integration must use actual signed incumbent and
 retained source/route/vault fences, never a caller-asserted order or key."""
 prior=[0]
 def now():
  n=clock();need(type(n) is int and 0<n<=2**53-1 and n>=prior[0]);prior[0]=n;return n
 old=order(incumbent_order);fence();first=now();r,d,v=evidence(raw,verify_key,first);need(order(v['order'])>old)
 def observe():
  fence();carrier=inspect('image',v['carrier_ref']);need(type(carrier) is dict and carrier['Id']==v['carrier_config'] and type(carrier['RepoDigests']) is list and len(set(carrier['RepoDigests']))==len(carrier['RepoDigests']) and v['carrier_ref'] in carrier['RepoDigests'])
  labels=carrier['Config']['Labels'];need(type(labels) is dict and labels['net.dawn.release']==r['release_payload'] and labels['net.dawn.signature']==r['release_signature'])
  a,b=(inspect('image',v[x+'_config']) for x in ROLES[:2])
  for x in (a,b):need(x['Config']['Labels'].get('net.dawn.broker-capability')=='drone0-private-bootstrap-code-support-v1')
  profile=consume(v,a,b,lambda target,expected:(need(canon(target)==canon(v) and order(expected)==order(v['order'])),evidence(raw,verify_key,now())[1])[1])
  need(profile['compose_blob']==COMPOSE_BLOB)
  fence();return canon([v,profile,carrier['Id'],carrier['RepoDigests'],labels,a['Id'],a['RepoDigests'],a['Config']['Labels'],b['Id'],b['RepoDigests'],b['Config']['Labels']]),profile
 p,profile=observe();q,again=observe();need(p==q and canon(profile)==canon(again));fence();last=now();need(type(last) is int and last>=first);fresh(d,r,last)
 return {'schema':'api-normal-receive-target-v1','mode':'normal-upgrade-v1','compose_blob':COMPOSE_BLOB,'receipt_sha256':RECEIPT_SHA,'artifact_sha256':ARTIFACT_SHA,'release':v,'profile_sha256':sha(canon(profile)),'profile':profile,'activation_authorized':False,'publication_authorized':False,'both_slots_adopted':False}


# Held dynamic admission; old historical exact 057.1 path preserved.
_legacy_evidence=evidence
_legacy_resolve=resolve

def dynamic(raw):
    obj=strict(raw)
    return type(obj) is dict and obj.get('schema')=='api-normal-candidate-v5'

def evidence(raw,verify_key,now):
    if not dynamic(raw):return _legacy_evidence(raw,verify_key,now)
    import normal_candidate_context as D
    candidate=strict(raw);need(canon(candidate)==raw)
    doc,v=D.validate_candidate(candidate,verify_key,now,fresh=False)
    return candidate,doc,v

def resolve(raw,incumbent_order,inspect,verify_key,fence,clock):
    if not dynamic(raw):return _legacy_resolve(raw,incumbent_order,inspect,verify_key,fence,clock)
    import normal_candidate_context as D
    candidate=strict(raw);need(canon(candidate)==raw and order(candidate['release']['order'])>order(incumbent_order))
    # Forward stage/path remains subject to freshly verified signed target;
    # already-started typed route recovery uses the historical evidence path.
    D.reprove(candidate,inspect,verify_key,fence,clock,fresh=True)
    return D.target(candidate)
