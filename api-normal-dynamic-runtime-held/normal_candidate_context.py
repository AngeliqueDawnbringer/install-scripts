"""Held exact per-target admission record for the existing API state CAS.
This is NOT a second journal, mutable alias read on recovery, or deployment
authority. The existing stage_intent and handoff marker must carry this exact
record through their ordinary atomic state transitions.
"""
import base64
import hashlib
from capacity_profile import canon, digest, hx, need, consume
import normal_candidate_v5 as C

READY=False
SCHEMA='api-normal-target-admission-v1'
CANDIDATE_SCHEMA='api-normal-candidate-v5'

def sha(value):
    return hashlib.sha256(canon(value)).hexdigest()

def validate_candidate(candidate,verify_key,now,*,fresh):
    fields={'schema','channel','release','roles','profile','profile_sha256','signed_payload','signature',
            'no_change','activation_authorized','publication_authorized'}
    need(type(candidate) is dict and set(candidate)==fields and candidate['schema']==CANDIDATE_SCHEMA
         and candidate['channel']==C.CHANNEL and candidate['no_change'] is False
         and candidate['activation_authorized'] is False and candidate['publication_authorized'] is False)
    body=C.decode(candidate['signed_payload'],65536);sig=C.decode(candidate['signature'],64)
    doc,values=C.payload(body,sig,verify_key,now,fresh)
    v=candidate['release'];profiles=candidate['profile'];rows=candidate['roles']
    need(type(v) is dict and set(v)=={'carrier_ref','carrier_config','payload_sha256','revision','version','order',
                                     'api_manifest','api_config','broker_manifest','broker_config'}
         and type(v['carrier_ref']) is str and v['carrier_ref'].startswith(C.CARRIER+'@')
         and digest(v['carrier_ref'].split('@',1)[1]) and digest(v['carrier_config'])
         and v['payload_sha256']==C.sha(body) and v['revision']==doc['sha'] and v['version']==doc['version']
         and C.order(v['order'])==C.order((doc['run'],doc['attempt'])))
    need(type(rows) is dict and set(rows)==set(C.ROLES))
    for role,row in rows.items():
        need(type(row) is dict and set(row)=={'role','name','digest','config_id'} and row['role']==role
             and row['name']==C.PREFIX+role and row['digest']==values[role] and digest(row['config_id']))
    for role in ('api','broker'):
        need(v[role+'_manifest']==rows[role]['digest'] and v[role+'_config']==rows[role]['config_id'])
    from capacity_profile import validate
    need(validate(profiles,v['revision'])['compose_blob']==C.COMPOSE and sha(profiles)==candidate['profile_sha256'])
    return doc,v

def bind(candidate,before,intent,source_sha,verify_key,now):
    """Call only after actual own active/retained/rollback, profile and layout proof;
    then include returned record in the SAME state CAS as v2 stage_intent.
    Historical source marker SHA is own source custody, not target authority.
    """
    _,v=validate_candidate(candidate,verify_key,now,fresh=True)
    need(type(before) is dict and C.order(before['order'])<C.order(v['order'])
         and before.get('hold',False) is False and not any(k in before for k in ('stage_intent','stage_recovery','stage_recovery_handoff','route_handoff','pending','retiring','singleton_checkpoint')))
    need(type(intent) is dict and intent.get('schema')=='api-normal-inactive-stage-v1'
         and set(intent)=={'schema','slot','control_order','revision','active_proof_sha256','retained','mount_plan_sha256'}
         and intent['slot']==before.get('previous') and intent['slot']!=before.get('active')
         and C.order(intent['control_order'])==C.order(v['order']) and intent['revision']==v['revision']
         and hx(intent['active_proof_sha256']) and hx(intent['mount_plan_sha256']) and hx(source_sha))
    record={'schema':SCHEMA,'candidate':candidate,'candidate_sha256':sha(candidate),'before_state_sha256':sha(before),
            'intent_sha256':sha(intent),'active_proof_sha256':intent['active_proof_sha256'],'prior_order':list(C.order(before['order'])),
            'source_sha256':source_sha,'admitted_at':now,'activation_authorized':False,'publication_authorized':False}
    need(len(canon(record))<=32768)
    return record

def validate(record,before,intent,source_sha,verify_key,now):
    """Read-only replay of exact v2 intent context. No fresh alias or historical
    first adoption packet dependence. A late recovery is not a new admission.
    """
    need(type(record) is dict and len(canon(record))<=32768 and set(record)=={
        'schema','candidate','candidate_sha256','before_state_sha256','intent_sha256','active_proof_sha256','prior_order','source_sha256',
        'admitted_at','activation_authorized','publication_authorized'} and record['schema']==SCHEMA
         and record['activation_authorized'] is False and record['publication_authorized'] is False
         and record['source_sha256']==source_sha and hx(source_sha)
         and record['candidate_sha256']==sha(record['candidate']) and record['before_state_sha256']==sha(before)
         and record['intent_sha256']==sha(intent) and record['active_proof_sha256']==intent['active_proof_sha256'] and C.order(record['prior_order'])==C.order(before['order'])
         and type(now) in (int,float) and type(record['admitted_at']) in (int,float) and 0<record['admitted_at']<=now)
    # Historical admission time proves it was fresh then, even if recovery
    # resumes later. The signed target and real role health still get rechecked.
    rebuilt=bind(record['candidate'],before,intent,source_sha,verify_key,record['admitted_at'])
    need(canon(rebuilt)==canon(record))
    return record['candidate']

def reprove(candidate,inspect,verify_key,fence,clock,*,fresh):
    """No alias or latest lookup. Exact cached immutable carrier+all roles
    are reverified, and signature/profile/identity repeated under an actual
    retained OFD fence. This cannot authorize a different target.
    """
    import math
    previous=[]
    def now():
        value=clock();need(type(value) in (int,float) and math.isfinite(value) and 0<value<=2**53-1 and (not previous or value>=previous[-1]));previous.append(value);return value
    def once():
        fence();doc,v=validate_candidate(candidate,verify_key,now(),fresh=fresh)
        _,labels=C.inspect_exact(inspect,v['carrier_ref'],v['carrier_config'])
        need(labels.get('net.dawn.release')==candidate['signed_payload'] and labels.get('net.dawn.signature')==candidate['signature'])
        imgs={}
        for role,row in candidate['roles'].items():
            imgs[role],_=C.inspect_exact(inspect,row['name']+'@'+row['digest'],row['config_id'],revision=v['revision'])
        prof=consume(v,imgs['api'],imgs['broker'],
                     lambda target,order:(need(canon(target)==canon(v) and C.order(order)==C.order(v['order'])),doc)[1])
        need(canon(prof)==canon(candidate['profile']))
        fence()
        return canon([labels,{r:[x['Id'],x['RepoDigests'],x['Config']['Labels']] for r,x in imgs.items()}])
    need(once()==once())
    fence();validate_candidate(candidate,verify_key,now(),fresh=fresh);fence()
    return candidate

def handoff_candidate(record,request,orders,source_sha,verify_key,now):
    """The stage intent was atomically replaced by this exact request marker.
    The old stable snapshot is no longer the current state; its hash remains
    historical, and actual signed old/new roles and typed route state govern.
    """
    need(type(record) is dict and len(canon(record))<=32768 and set(record)=={
        'schema','candidate','candidate_sha256','before_state_sha256','intent_sha256','active_proof_sha256',
        'prior_order','source_sha256','admitted_at','activation_authorized','publication_authorized'}
         and record['schema']==SCHEMA and record['activation_authorized'] is False
         and record['publication_authorized'] is False and record['source_sha256']==source_sha
         and all(hx(record[k]) for k in ('before_state_sha256','intent_sha256','active_proof_sha256','source_sha256'))
         and record['candidate_sha256']==sha(record['candidate'])
         and C.order(record['prior_order'])==C.order(orders[0])
         and type(record['admitted_at']) in (int,float) and 0<record['admitted_at']<=now and sha(request['old'])==record['active_proof_sha256'])
    _,v=validate_candidate(record['candidate'],verify_key,record['admitted_at'],fresh=True)
    need(C.order(v['order'])==C.order(orders[1]) and all(request['new'][k]==v[k] for k in
         ('carrier_ref','carrier_config','payload_sha256','revision')))
    return record['candidate']

def target(candidate):
    """Existing builder shape, no invented provider artifact receipt."""
    return dict(schema='api-normal-receive-target-v2',mode='normal-upgrade-v1',
                compose_blob=C.COMPOSE,receipt_sha256=sha(candidate),release=candidate['release'],
                profile_sha256=candidate['profile_sha256'],profile=candidate['profile'],
                activation_authorized=False,publication_authorized=False,both_slots_adopted=False)
