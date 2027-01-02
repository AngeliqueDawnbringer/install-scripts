"""Held pure layout planning only; no host or release authority.
Exact old #116 broker_mounts and first_target remain unmodified.
"""
from copy import deepcopy
import re
import broker_mounts as B
import normal_edge_current as X
import first_target as F
import receive_target as R
NORMAL='NORMAL_UPGRADE'
OPTIONAL='OPTIONAL_ENROLLMENT_ADOPTION'
READY=False

def need(ok,reason):
    if not ok: raise RuntimeError('API_NORMAL_PLAN_'+reason)

def normal_mounts(snapshot):
    need(type(snapshot) is dict and set(snapshot)==set(B.ROLES),'ROLE_SET')
    for role,original in snapshot.items():
        need(type(original) is dict and set(original)=={'Config','Mounts'} and type(original['Config']) is dict,'SNAPSHOT')
        mounts=B.rows(original['Mounts'])
        for dst,row in mounts.items():
            need(not any(B.overlap(dst,t) for t in B.wanted()),'RESERVED_DESTINATION')
            need(not B.overlap(row['Source'],B.API_ROOT+'/drone0-vault'),'RESERVED_VAULT_SOURCE')
            if role=='broker':
                need(not any(B.overlap(row['Source'],B.API_ROOT+'/'+n) for n in B.NAMES),'RESERVED_BROKER_SOURCE')
        if role=='broker':
            need(type(original['Config'].get('User')) is str and re.fullmatch('32001:[1-9][0-9]*',original['Config']['User']) is not None,'BROKER_UID')
    return deepcopy(snapshot)

def normal_stable(state):
    # The reviewed typed controller writes literal hold=False on successful
    # finalization. Optional first-target's legacy-only parser rejects the
    # *presence* of that key; ordinary subsequent updates must accept false
    # only, while preserving all other old stability and proof constraints.
    need(type(state) is dict and ('hold' not in state or state['hold'] is False),'STICKY_HOLD')
    need('singleton_checkpoint' not in state,'PENDING_SINGLETON_CHECKPOINT')
    sanitized=deepcopy(state);sanitized.pop('hold',None)
    F.stable(sanitized)
    return state

def inactive_scope(proof,state,selected,*,staged=False):
    # Not a healthy rollback anchor. Only exact previously signed, owned
    # nonselected slot may be considered for replacement. No blank/foreign
    # or partial stage is silently accepted as ordinary update.
    need(type(staged) is bool and type(state) is dict and selected in ('blue','green') and state.get('active')==selected and proof.get('slot') in ('blue','green') and proof['slot']!=selected,'INACTIVE_NOT_SELECTED')
    F.proof(proof,state)
    if not staged:
        normal_stable(state);need(state.get('previous')==proof['slot'],'INACTIVE_PREVIOUS')
    else:
        intent=state.get('stage_intent');need(type(intent) is dict and intent.get('schema') in ('api-normal-inactive-stage-v1','api-normal-inactive-stage-v2') and intent.get('slot')==proof['slot'] and F.raw(intent.get('retained'))==F.raw(proof) and state.get('previous') is None and not any(k in state for k in ('pending','route_handoff','retiring','singleton_checkpoint')) and state.get('hold',False) is False,'INACTIVE_STAGE_INTENT')
    return proof['slot']

def normal_observation(obs):
    # Actual trusted observation must be assembled under all original four
    # OFDs; this pure function has no ability to prove the host itself.
    fields={'state','active','retained','source','snapshot','active_mounts','retained_mounts','selected','active_jobs','retained_jobs','enrollment'}
    need(type(obs) is dict and set(obs)==fields,'OBSERVATION')
    enrollment=obs['enrollment']
    need(type(enrollment) is dict and set(enrollment)=={'state','active_marker','retained_marker'} and enrollment['state']=='not-commissioned' and enrollment['active_marker'] is False and enrollment['retained_marker'] is False,'ENROLLMENT_UNKNOWN_OR_ACTIVE')
    s=normal_stable(obs['state'])
    need(obs['selected']==s['active']==obs['active']['slot'] and s.get('previous') in ('blue','green') and s['previous']!=s['active'] and obs['retained']['slot']==s['previous'],'PAIR')
    need(type(obs['active_jobs']) is list and len(obs['active_jobs'])==2 and all(v is True for v in obs['active_jobs']) and type(obs['retained_jobs']) is list and len(obs['retained_jobs'])==2 and all(v is False for v in obs['retained_jobs']),'JOBS')
    F.proof(obs['active'],s);F.proof(obs['retained'],s);X.source_shape(obs['source'])
    a,b=obs['active'],obs['retained']
    need(a['carrier_ref']!=b['carrier_ref'] and a['carrier_config']!=b['carrier_config'] and not ({v['container_id'] for v in a['roles'].values()} & {v['container_id'] for v in b['roles'].values()}),'PAIR_ID')
    result=normal_mounts(obs['snapshot'])
    B.verify_mount_rows(result,s['active'],obs['active_mounts']);B.verify_mount_rows(result,s['previous'],obs['retained_mounts'])
    return result

def plan(mode,observe,fence,receipt=None,inspect=None,verify_key=None,clock=None):
    need(type(mode) is str and mode in (NORMAL,OPTIONAL),'MODE')
    if mode==OPTIONAL:
        # Unmodified dedicated owner-vault adoption contract, no normalization.
        return F.prepare(receipt,observe,inspect,verify_key,fence,clock)
    fence();a=deepcopy(observe());layout=normal_observation(a);fence()
    b=deepcopy(observe());F.same(a,b);F.same(normal_observation(b),layout);fence()
    # Existing signed 054.1 binds a four-binds Compose contract. It is not
    # a normal signed target. This planner deliberately cannot issue PASS
    # or receive authority until a distinct exact normal producer/receipt
    # and consumer are independently reviewed and actually proven.
    return {'schema':'api-normal-upgrade-planning-v1','mode':NORMAL,
            'status':'HOLD_SIGNED_NORMAL_CONTRACT_REQUIRED',
            'current_pair_verified_by_caller':True,'legacy_snapshot_sha256':F.sha(layout),
            'initial_state_sha256':F.sha(a['state']),'mount_plan_sha256':F.sha(layout),
            'existing_054_compose_blob':R.COMPOSE_BLOB,
            'enrollment_commissioned':False,'vault_custody_checked':False,
            'activation_authorized':False,'publication_authorized':False,'source_controller_applied':False}
