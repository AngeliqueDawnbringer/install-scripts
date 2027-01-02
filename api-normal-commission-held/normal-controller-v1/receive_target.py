"""Held read-only first target resolver, no pointer, Docker pulls or activation.
Trusted existing Authority.inspect/verify_key and retained OFD fence only.
The pin is the separately reviewed immutable provider receipt, never user input.
"""
import base64,datetime,hashlib,json,re
from capacity_profile import consume,canon,digest,hx,need
READY=False
RECEIPT_SHA='7a47d52e704716c397eb03098c9ec407e2442dec8fd0fa1dfd72eb7e88c16e1c'
ARTIFACT_SHA='b15248680c7362d525630580950d62a13a78d539167acb1921e0300d2ee1101b'
KEY_DER_SHA='71f1e4b38943570e3b75f833b7c8a0234c3103c9381f6a0fdad09b6af797b0da'
COMPOSE_BLOB='ce790e937e0b7c9037e99729bdebe7175c56c6e951b32b9cf48088b9b7d1962f'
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
 need(type(raw) is bytes and 0<len(raw)<=65536 and sha(raw)==RECEIPT_SHA)
 r=strict(raw);need(type(r) is dict and set(r)=={'schema','repository','revision','run','attempt','version','observed_at','roles','carrier','production_pointer','release_payload','release_signature','signer_public_der','scope'})
 need(r['schema']=='dawn-api-immutable-readback-v1' and r['repository']==REPO and r['production_pointer'] is None and r['scope']=='same-run immutable registry readback only; production pointer not advanced; actual host not observed')
 body=b64(r['release_payload']);sig=b64(r['release_signature']);der=b64(r['signer_public_der'])
 # Receipt DER is compared for provenance, NEVER passed as verification key.
 need(0<len(body)<=65536 and len(sig)==64 and sha(der)==KEY_DER_SHA and verify_key(body,sig) is True)
 d=strict(body);need(type(d) is dict and set(d)=={'bases','environment','version','names','component','branch','repo','sha','run','attempt','time','images','runtimes'})
 need(d['repo']==REPO and d['environment']=='production' and d['branch']=='staging' and d['component']=='api' and d['names']==['dawn-api','dawn-broker','dawn-worker'] and hx(d['sha']) and r['revision']==d['sha'] and r['version']==d['version'] and order([r['run'],r['attempt']])==order([d['run'],d['attempt']]))
 fresh(d,r,now)
 need(type(d['bases']) is list and len(d['bases'])==4 and all(type(x) is str and '@sha256:' in x and digest('sha256:'+x.rsplit('@sha256:',1)[1]) for x in d['bases']))
 need(type(r['roles']) is list and len(r['roles'])==7 and type(d['images']) is list and len(d['images'])==3 and type(d['runtimes']) is dict and set(d['runtimes'])==set(ROLES[3:]))
 rows={}
 for role,row in zip(ROLES,r['roles']):
  need(type(row) is dict and set(row)=={'role','name','digest','config_id'} and row['role']==role and row['name']==G+role and digest(row['digest']) and digest(row['config_id']))
  rows[role]=row
 need(d['images']==[rows[x]['digest'] for x in ROLES[:3]] and d['runtimes']=={x:rows[x]['digest'] for x in ROLES[3:]})
 c=r['carrier'];need(type(c) is dict and set(c)=={'name','digest','config_id'} and c['name']==G+'api-release' and digest(c['digest']) and digest(c['config_id']))
 v=dict(carrier_ref=c['name']+'@'+c['digest'],carrier_config=c['config_id'],payload_sha256=sha(body),revision=d['sha'],version=d['version'],order=[d['run'],d['attempt']])
 for role in ROLES[:2]:v[role+'_manifest']=rows[role]['digest'];v[role+'_config']=rows[role]['config_id']
 return r,d,v
def resolve(raw,incumbent_order,inspect,verify_key,fence,clock):
 """Pure read-only seam. Integration must use actual signed incumbent and
 retained source/route/vault fences, never a caller-asserted order or key."""
 old=order(incumbent_order);fence();first=clock();r,d,v=evidence(raw,verify_key,first);need(order(v['order'])>old)
 def observe():
  fence();carrier=inspect('image',v['carrier_ref']);need(type(carrier) is dict and carrier['Id']==v['carrier_config'] and type(carrier['RepoDigests']) is list and len(set(carrier['RepoDigests']))==len(carrier['RepoDigests']) and v['carrier_ref'] in carrier['RepoDigests'])
  labels=carrier['Config']['Labels'];need(type(labels) is dict and labels['net.dawn.release']==r['release_payload'] and labels['net.dawn.signature']==r['release_signature'])
  a,b=(inspect('image',v[x+'_config']) for x in ROLES[:2])
  for x in (a,b):need(x['Config']['Labels'].get('net.dawn.broker-capability')=='drone0-private-bootstrap-ready-v1')
  profile=consume(v,a,b,lambda target,expected:(need(canon(target)==canon(v) and order(expected)==order(v['order'])),evidence(raw,verify_key,clock())[1])[1])
  need(profile['compose_blob']==COMPOSE_BLOB)
  fence();return canon([v,profile,carrier['Id'],carrier['RepoDigests'],labels,a['Id'],a['RepoDigests'],a['Config']['Labels'],b['Id'],b['RepoDigests'],b['Config']['Labels']]),profile
 p,profile=observe();q,again=observe();need(p==q and canon(profile)==canon(again));fence();last=clock();need(type(last) is int and last>=first);fresh(d,r,last)
 return {'schema':'api-first-receive-target-v1','receipt_sha256':RECEIPT_SHA,'artifact_sha256':ARTIFACT_SHA,'release':v,'profile_sha256':sha(canon(profile)),'profile':profile,'activation_authorized':False,'publication_authorized':False,'both_slots_adopted':False}
