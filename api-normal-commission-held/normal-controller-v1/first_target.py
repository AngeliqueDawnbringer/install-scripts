"""Pure first-target binding to unchanged historical mount review.
No source/host write, authority grant, pointer, role creation or entrypoint.
Trusted adapter supplies repeated actual authenticated evidence under four OFDs.
"""
from copy import deepcopy
import hashlib,json
import broker_mounts as B
import release_anchor as A
import receive_target as R
import capacity_profile as P
READY=False
EDGE_MANIFEST='dd1091f5aa37da2d75746cba9d79e5fe659d8793dea293e5932f9bf2fdc164b3'
KEYS=('review_head','review_base','review_tree','compose_blob')
MOUNT_SCOPE={k:A.scope()[k] for k in KEYS}
def need(ok):
 if not ok:raise ValueError('API_FIRST_TARGET_SCOPE_HOLD')
def raw(v):return P.canon(v)
def sha(v):return hashlib.sha256(raw(v)).hexdigest()
def same(a,b):need(raw(a)==raw(b))
def stable(s):
 need(type(s) is dict and s.get('active') in ('blue','green') and not any(k in s for k in ('stage_intent','route_handoff','pending','retiring','hold','retry')))
 need(type(s.get('ids')) is dict and type(s.get('versions')) is dict)
 R.order(s['order']);return s
def scope(mount,target):
 same(mount,A.scope())
 need(type(target) is dict and target['schema']=='api-first-receive-target-v1' and target['receipt_sha256']==R.RECEIPT_SHA and target['artifact_sha256']==R.ARTIFACT_SHA)
 need(all(target[k] is False for k in ('activation_authorized','publication_authorized','both_slots_adopted')))
 v=target['release'];need(target['profile_sha256']==sha(P.validate(target['profile'],v['revision'])) and target['profile']['compose_blob']==R.COMPOSE_BLOB)
 return dict(MOUNT_SCOPE,release_revision=v['revision'],signed_broker_manifest=v['broker_manifest'],signed_broker_config=v['broker_config'])
def proof(p,s,release=None):
 need(type(p) is dict and set(p)=={'slot','revision','carrier_ref','carrier_config','payload_sha256','roles'} and p['slot'] in ('blue','green') and P.hx(p['revision']) and P.digest(p['carrier_config']) and P.hx(p['payload_sha256']) and type(p['carrier_ref']) is str and p['carrier_ref'].startswith(R.G+'api-release@') and P.digest(p['carrier_ref'].split('@',1)[1]))
 roles=p['roles'];need(type(roles) is dict and set(roles)==set(B.ROLES));ids=[]
 for k,r in roles.items():
  need(type(r) is dict and set(r)=={'manifest','config','container_id'} and P.digest(r['manifest']) and P.digest(r['config']) and P.hx(r['container_id']));ids.append(r['container_id'])
  if release:
   prefix='broker' if k=='broker' else 'api'
   need(r['manifest']==release[prefix+'_manifest'] and r['config']==release[prefix+'_config'])
 need(len(set(ids))==7 and all(roles[k]['config']==roles['public']['config'] for k in roles if k!='broker'))
 same(s['ids'][p['slot']],[roles['public']['config'],roles['broker']['config']])
 if release:
  need(all(p[k]==release[k] for k in ('revision','carrier_ref','carrier_config','payload_sha256')) and s['versions'][p['slot']]==release['version'])
def source(v):
 need(type(v) is dict and set(v)=={'manifest_sha256','marker_sha256','water_sha256','pair_sha256','package_sha256'} and all(P.hx(x) for x in v.values()) and v['manifest_sha256']==EDGE_MANIFEST)
 return v
def observe_initial(obs):
 # Caller must actually authenticate both API roles and both Edge V3
 # generations, source marker and vault metadata. This pure adapter never
 # accepts an external user request as the trusted observation.
 need(type(obs) is dict and set(obs)=={'state','active','retained','source','custody','snapshot','active_mounts','retained_mounts','selected','active_jobs','active_capability'})
 s=stable(obs['state']);need(obs['selected']==s['active'] and obs['active']['slot']==s['active'] and obs['active_jobs']==[True,True] and all(x is True for x in obs['active_jobs']) and obs['active_capability'] is False)
 need(s.get('previous') in ('blue','green') and s['previous']!=s['active'] and obs['retained']['slot']==s['previous'])
 proof(obs['active'],s);proof(obs['retained'],s)
 need(obs['active']['carrier_ref']!=obs['retained']['carrier_ref'] and obs['active']['carrier_config']!=obs['retained']['carrier_config'] and not ({r['container_id'] for r in obs['active']['roles'].values()} & {r['container_id'] for r in obs['retained']['roles'].values()}))
 source(obs['source']);B.validate_custody(obs['custody']);snap=obs['snapshot'];plan=B.plan(snap)
 need(not set(B.wanted())&set(B.rows(snap['broker']['Mounts'])))
 B.verify_mount_rows(snap,s['active'],obs['active_mounts']);B.verify_mount_rows(snap,s['previous'],obs['retained_mounts'])
 return plan
def prepare(receipt,observe,inspect,verify_key,fence,clock):
 fence();initial=deepcopy(observe());plan=observe_initial(initial);s=initial['state']
 target=R.resolve(receipt,s['order'],inspect,verify_key,fence,clock)
 old=initial['active'];need(target['release']['carrier_ref']!=old['carrier_ref'] and target['release']['carrier_config']!=old['carrier_config'])
 scoped=scope(A.scope(),target);fence();again=deepcopy(observe());same(initial,again);same(observe_initial(again),plan);fence()
 return {'schema':'api-first-target-binding-v1','mount_review':deepcopy(MOUNT_SCOPE),'target_scope':scoped,'target':target,'initial_state_sha256':sha(s),'old_order':list(R.order(s['order'])),'old_proof_sha256':sha(old),'removed_retained_sha256':sha(initial['retained']),'source':deepcopy(initial['source']),'vault_sha256':sha(initial['custody']),'legacy_snapshot_sha256':sha(initial['snapshot']),'mount_plan_sha256':sha(plan),'activation_authorized':False,'publication_authorized':False}
def commit_binding(base,packet):
 # New source transaction v3 must durably bind complete packet hash before
 # source CAS; existing v2 parser/marker is untouched, not reinterpreted.
 fields={'schema','old_sha256','new_sha256','package_sha256','approval_sha256','initial_state_sha256','receive_receipt_sha256','lock_identities','boot_id','boot_attestation_sha256','receive_proof_sha256','edge_source_manifest_sha256','edge_source_marker_sha256','edge_source_water_sha256','edge_pair_sha256'}
 need(type(base) is dict and set(base)==fields and base['schema']=='api-controller-source-committed-v2' and all(P.hx(base[k]) for k in fields-{'schema','lock_identities','boot_id'}))
 need(base['old_sha256']=='f5d471547835ac4b566f55cd1b45c123dd4a6fcb7eaaa9deaca3eb246269f5eb')
 need(type(base['lock_identities']) is list and len(base['lock_identities'])==4 and all(type(z) is list and len(z)==6 and all(type(v) is int for v in z) for z in base['lock_identities']))
 import re
 need(type(base['boot_id']) is str and re.fullmatch(r'[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}',base['boot_id']))
 need(base.get('initial_state_sha256')==packet['initial_state_sha256'] and base.get('edge_source_manifest_sha256')==packet['source']['manifest_sha256'] and base.get('edge_source_marker_sha256')==packet['source']['marker_sha256'] and base.get('edge_source_water_sha256')==packet['source']['water_sha256'] and base.get('edge_pair_sha256')==packet['source']['pair_sha256'] and base.get('package_sha256')==packet['source']['package_sha256'])
 return dict(deepcopy(base),schema='api-controller-source-committed-v3',first_target_sha256=sha(packet))
def check_first(packet,receipt,initial,observe_stage,committed,inspect,verify_key,fence,clock,read_docker):
 # No route call or mutation. Real adapter must independently authenticate
 # root-owned committed v3 marker, old/new role reads and owner vault each time.
 need(packet.get('schema')=='api-first-target-binding-v1');need(packet['activation_authorized'] is False and packet['publication_authorized'] is False)
 plan=observe_initial(initial);s=initial['state'];same(packet['mount_review'],MOUNT_SCOPE)
 for key,value in (('initial_state_sha256',sha(s)),('old_proof_sha256',sha(initial['active'])),('removed_retained_sha256',sha(initial['retained'])),('vault_sha256',sha(initial['custody'])),('legacy_snapshot_sha256',sha(initial['snapshot'])),('mount_plan_sha256',sha(plan))):need(packet[key]==value)
 same(packet['old_order'],s['order']);same(packet['source'],initial['source'])
 fence();started=clock();marker=deepcopy(committed());need(marker.get('schema')=='api-controller-source-committed-v3' and marker.get('first_target_sha256')==sha(packet))
 base=dict(marker);base.pop('first_target_sha256');base['schema']='api-controller-source-committed-v2';same(commit_binding(base,packet),marker)
 target=R.resolve(receipt,s['order'],inspect,verify_key,fence,clock);same(target,packet['target']);same(scope(A.scope(),target),packet['target_scope'])
 v=target['release'];old=initial['active'];dst='green' if old['slot']=='blue' else 'blue'
 retired=tuple(sorted(r['container_id'] for r in initial['retained']['roles'].values()))
 need(len(retired)==7 and len(set(retired))==7 and all(P.hx(cid) for cid in retired))
 def retired_absent():
  # Exact existing Builder.docker read-only command: successful empty listing
  # only, not a missing inspect or caller asserted absence. Errors propagate.
  for cid in retired:
   fence();out=read_docker('ps','-a','--no-trunc','-q','--filter','id='+cid)
   need(type(out) is bytes and out==b'');fence()
 def read_stage():
  fence();x=deepcopy(observe_stage())
  need(type(x) is dict and set(x)=={'state','old','new','source','custody','snapshot','old_mounts','new_mounts','new_bound','selected','old_jobs','new_jobs','old_capability','new_capability','new_containers'})
  st=stable(x['state']);need(st['active']==x['selected']==old['slot'] and st.get('previous') is None and x['old_jobs']==[True,True] and all(y is True for y in x['old_jobs']) and x['new_jobs']==[False,False] and all(y is False for y in x['new_jobs']) and x['old_capability'] is False and x['new_capability'] is True)
  expected=deepcopy(s);expected['previous']=None;expected['ids'][dst]=[v['api_config'],v['broker_config']];expected['versions'][dst]=v['version'];expected['order']=v['order'];same(st,expected)
  same(x['old'],old);need(x['new']['slot']==dst);proof(x['new'],st,v)
  need(not (({r['container_id'] for r in old['roles'].values()}|set(retired)) & {r['container_id'] for r in x['new']['roles'].values()}));retired_absent()
  same(x['source'],packet['source']);same(x['snapshot'],initial['snapshot']);B.custody_fence(initial['custody'],x['custody'])
  B.first_adoption_pair(initial['snapshot'],plan,dst,x['new_mounts'],old['slot'],x['old_mounts'],initial['custody'],x['new_bound'])
  need(type(x['new_containers']) is dict and set(x['new_containers'])==set(B.ROLES))
  for k,c in x['new_containers'].items():
   need(c['Id']==x['new']['roles'][k]['container_id'] and c['Image']==x['new']['roles'][k]['config'] and P.verify_created(target['profile'],k,c) is True)
  fence();same(committed(),marker);return x
 a=read_stage();b=read_stage();same(a,b);same(R.resolve(receipt,s['order'],inspect,verify_key,fence,clock),target);same(read_stage(),a);fence();same(committed(),marker);retired_absent();fence();last=clock();need(type(last) is int and last>=started);rr=R.strict(receipt);R.fresh(R.strict(R.b64(rr['release_payload'])),rr,last)
 return {'schema':'api-first-stage-proof-v1','packet_sha256':sha(packet),'new_proof_sha256':sha(a['new']),'legacy_rollback_mounts_verified':True,'new_mounts_verified':True,'both_slots_adopted':False,'activation_authorized':False,'publication_authorized':False,'drone0_activation_authorized':False}
