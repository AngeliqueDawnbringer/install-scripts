"""Held exact normal v1 partial inactive-stage recovery, no active-role mutation.
A preexisting v1 intent owns only old IDs. Establish new durable nonce and
per-role journal BEFORE any recovery effect; never infer ownership from name.
"""
import base64,hashlib,json,re,secrets,time
from copy import deepcopy
import broker_mounts as B
import normal_plan as N
import normal_target as T
import normal_authority as A
import normal_builder as NB
import normal_apply as Q
import normal_receive as R
import first_target as F
import capacity_profile as P
import runtime_adapter as L
import controller as C
from api_route_authority_v3 import API_POLICY,ROLE_APP,ROLE_UID
from api_route_contract import HTTP,JOBS,container_name
from route_authority import G,refs,unique
from signed_authority import verify_key
READY=True
LABEL='net.dawn.api.stage-recovery'
ROLES=tuple(B.ROLES)
def need(x,reason):N.need(x,reason)
def identity(value):return type(value) is str and re.fullmatch('(?!0+$)[a-f0-9]{64}',value) is not None
def digest(b):return hashlib.sha256(b).hexdigest()
def named(builder,slot):
    out={}
    for role in ROLES:
        name=container_name(slot,role)
        raw=builder.docker('ps','-a','--no-trunc','-q','--filter','name=^/'+name+'$')
        ids=raw.decode('ascii').splitlines();need(len(ids)<=1 and all(identity(x) for x in ids),'RECOVERY_NAMED_SCOPE')
        if ids:out[role]=ids[0]
    need(len(set(out.values()))==len(out),'RECOVERY_DUPLICATE_ID');return out
def absent_id(builder,cid):
    need(identity(cid) and builder.docker('ps','-a','--no-trunc','-q','--filter','id='+cid)==b'','RECOVERY_OLD_ID_PRESENT')
def role_mounts(layout,slot,role,actual):
    # Same exact existing B.verify_mount_rows per-role predicate, never
    # fabricate missing rows to call its complete-set verifier.
    want=deepcopy(B.rows(layout[role]['Mounts']))
    if '/socket' in want:
        need(role in HTTP and want['/socket']['Source']==B.API_ROOT+'/sockets/'+role,'RECOVERY_SOCKET_BASE')
        want['/socket']['Source']=B.API_ROOT+'/'+slot+'/'+role
    obs={}
    for m in actual:
        need(type(m) is dict,'RECOVERY_MOUNT_SHAPE')
        if m.get('Type')=='tmpfs' and m.get('Destination')=='/tmp':continue
        row={k:m.get(k) for k in ('Type','Source','Destination','RW')};dest=row['Destination']
        need(dest not in obs and B.path_ok(dest) and not any(B.overlap(dest,x) for x in B.wanted()),'RECOVERY_MOUNT_SCOPE')
        if row['Type']=='bind':
            source=row['Source'];need(B.path_ok(source) and not B.overlap(source,B.API_ROOT+'/drone0-vault') and (role!='broker' or not any(B.overlap(source,B.API_ROOT+'/'+x) for x in B.NAMES)),'RECOVERY_MOUNT_SCOPE')
        obs[dest]=row
    need(B.rows(list(obs.values()))==want,'RECOVERY_MOUNT_MISMATCH')
def process(row,role,*,created=False):
    st=row['State'];running=st.get('Running');pid=st.get('Pid');status=st.get('Status');health=st.get('Health',{}).get('Status')
    need(type(running) is bool and type(pid) is int and st.get('Restarting') is False,'RECOVERY_PROCESS')
    if role in JOBS:need(not running and pid==0 and status==('created' if created else 'exited'),'RECOVERY_SINGLETON')
    elif created:need((not running and pid==0 and status=='created') or (running and pid>0 and status=='running' and health in ('healthy','unhealthy','starting')),'RECOVERY_PROCESS')
    else:need((running and pid>0 and status=='running' and health in ('healthy','unhealthy','starting')) or (not running and pid==0 and status in ('exited','dead') and health in (None,'healthy','unhealthy','starting')),'RECOVERY_PROCESS')
def signed_retained(ops,proof,prior):
    # Exact carrier payload and all seven old immutable image references.
    # No missing container fabricated. Present roles verified separately.
    F.proof(proof,prior);a=ops.authority;carrier=a.inspect('image',proof['carrier_ref'])
    need(carrier.get('Id')==proof['carrier_config'],'RECOVERY_OLD_CARRIER');refs(carrier,proof['carrier_ref'])
    labels=carrier['Config']['Labels'];encoded=labels['net.dawn.release'];encoded_sig=labels['net.dawn.signature']
    need(type(encoded) is str and 0<len(encoded)<=87384 and type(encoded_sig) is str and len(encoded_sig)==88,'RECOVERY_OLD_SIGNATURE')
    body,sig=(base64.b64decode(x,validate=True) for x in (encoded,encoded_sig))
    need(0<len(body)<=65536 and len(sig)==64 and base64.b64encode(body).decode()==encoded and base64.b64encode(sig).decode()==encoded_sig and digest(body)==proof['payload_sha256'] and verify_key(API_POLICY['key'],body,sig) is True,'RECOVERY_OLD_SIGNATURE')
    doc=json.loads(body,object_pairs_hook=unique,parse_constant=lambda _:need(False,'RECOVERY_OLD_SIGNED_JSON'))
    need(type(doc) is dict and doc['repo']=='AngeliqueDawnbringer/'+API_POLICY['repo'] and doc['branch']=='staging' and doc['environment']=='production' and doc['sha']==proof['revision'] and doc['names']==API_POLICY['names'] and doc['component']=='api','RECOVERY_OLD_AUDIENCE')
    need(type(doc['version']) is str and re.fullmatch(r'20[0-9]{2}\.[0-9]{2}\.[0-9]{2}-[0-9]{3,}\.[1-9][0-9]*',doc['version']) is not None and doc['version']==prior['versions'][proof['slot']] and all(type(doc[k]) is int and doc[k]>0 for k in ('time','run','attempt')) and doc['time']<=int(time.time())+300 and T.order([doc['run'],doc['attempt']])<=T.order(prior['order']),'RECOVERY_OLD_ORDER')
    need(type(doc['images']) is list and len(doc['images'])==3 and all(T.digest(x) for x in doc['images']),'RECOVERY_OLD_IMAGES')
    images={}
    for role,r in proof['roles'].items():
        idx=int(role=='broker');image=a.inspect('image',r['config'])
        need(r['manifest']==doc['images'][idx] and image['Id']==r['config'] and image['Config']['Labels']['org.opencontainers.image.revision']==proof['revision'] and image['Config']['Labels'].get('org.opencontainers.image.source')=='https://github.com/AngeliqueDawnbringer/'+API_POLICY['repo'],'RECOVERY_OLD_IMAGE')
        refs(image,G+API_POLICY['names'][idx]+'@'+r['manifest']);images[role]=image
    ops.checked();return doc,images
def retained_row(ops,proof,role,cid,layout):
    old=proof['roles'][role];need(cid==old['container_id'],'RECOVERY_FOREIGN_OLD')
    row=ops.authority.inspect('container',cid);cfg=row['Config'];slot=proof['slot'];uid=ROLE_UID[role];gid=33 if role in HTTP else uid
    need(row['Id']==cid and row['Image']==old['config'] and row['Name']=='/'+container_name(slot,role) and cfg['Labels'].get('net.dawn.slot')=='api-'+slot and cfg.get('User')==f'{uid}:{gid}' and cfg.get('Entrypoint') in (None,[]),'RECOVERY_FOREIGN_OLD')
    cmd=cfg.get('Cmd');need(type(cmd) is list and all(type(x) is str for x in cmd),'RECOVERY_OLD_COMMAND')
    if role in HTTP:need(len(cmd)>2 and cmd[0]=='gunicorn' and 'unix:/socket/http.sock' in cmd and cmd[-1]==ROLE_APP[role],'RECOVERY_OLD_COMMAND')
    else:need(cmd==['python3','tasks.py',{'observer':'observe','issuer':'issue'}[role]],'RECOVERY_OLD_COMMAND')
    process(row,role);role_mounts(layout,slot,role,row['Mounts'])
    if role=='broker' and row['State']['Running']:A.namespace_absence(row['State']['Pid'])
    ops.checked();return row
def candidate_row(ops,slot,role,cid,target,nonce,layout):
    row=ops.authority.inspect('container',cid);release=target['release'];config=release['broker_config' if role=='broker' else 'api_config'];labels=row['Config']['Labels']
    need(identity(cid) and row['Id']==cid and row['Image']==config and row['Name']=='/'+container_name(slot,role) and labels.get('net.dawn.slot')=='api-'+slot and labels.get(LABEL)==nonce,'RECOVERY_FOREIGN_NEW')
    # Exact signed profile verifies command/capacity. Name+nonce are not
    # sole authority: exact pinned image, mounts, process and options too.
    uid=ROLE_UID[role];gid=33 if role in HTTP else uid;cfg=row['Config'];host=row['HostConfig']
    need(cfg.get('User')==f'{uid}:{gid}' and cfg.get('Entrypoint') in (None,[]) and host.get('ReadonlyRootfs') is True and host.get('CapDrop')==['ALL'] and host.get('SecurityOpt') in (['no-new-privileges'],['no-new-privileges:true']) and host.get('RestartPolicy',{}).get('Name')==('no' if role in JOBS else 'unless-stopped'),'RECOVERY_NEW_PROCESS_POLICY')
    need(P.verify_created(target['profile'],role,row) is True,'RECOVERY_NEW_PROFILE')
    process(row,role,created=True);role_mounts(layout,slot,role,row['Mounts'])
    if role=='broker' and row['State']['Running']:A.namespace_absence(row['State']['Pid'])
    ops.checked();return row
def journal(state,intent):
    j=state.get('stage_recovery')
    need(type(j) is dict and set(j)=={'schema','intent_sha256','nonce','phase','roles'} and j['schema']=='api-normal-stage-recovery-v1' and j['intent_sha256']==F.sha(intent) and identity(j['nonce']) and j['phase'] in ('replace','start-http') and type(j['roles']) is dict and set(j['roles'])==set(ROLES),'RECOVERY_JOURNAL')
    ids=[]
    for role,x in j['roles'].items():
        need(type(x) is dict and set(x)=={'old_id','phase','new_id'} and x['old_id']==intent['retained']['roles'][role]['container_id'] and x['phase'] in ('old','remove-intent','absent','create-intent','created'),'RECOVERY_JOURNAL_ROLE')
        need((x['phase']=='created' and identity(x['new_id'])) or (x['phase']!='created' and x['new_id'] is None),'RECOVERY_JOURNAL_ID')
        if x['new_id'] is not None:ids.append(x['new_id'])
    need(len(ids)==len(set(ids)) and not set(ids)&{r['container_id'] for r in intent['retained']['roles'].values()} and (j['phase']=='replace' or all(x['phase']=='created' for x in j['roles'].values())),'RECOVERY_JOURNAL_ID')
    return j
def _prepare(ops,receipt,binding=None,source_guard=None):
    # Read-only exact original source/intent/target and current active proof.
    # Trusted successor adapter may supply its independently authenticated
    # old binding under its own sticky custody guard, never a runtime grant.
    need((binding is None and source_guard is None) or (type(binding) is tuple and len(binding)==3 and callable(source_guard)),'RECOVERY_SOURCE_BINDING')
    def committed():
        if source_guard is None:return ops.committed()
        source_guard();return binding[:2]
    builder=ops.builder;obj,package,edge=ops.bound_source if binding is None else binding
    need(committed()==(obj,package),'RECOVERY_SOURCE_BINDING')
    state=ops.read();intent=state.get('stage_intent')
    fields={'schema','slot','control_order','revision','active_proof_sha256','retained','mount_plan_sha256'}
    dynamic=type(intent) is dict and intent.get('schema')=='api-normal-inactive-stage-v2'
    need(type(intent) is dict and set(intent)==(fields|{'admission'} if dynamic else fields) and intent['schema'] in ('api-normal-inactive-stage-v1','api-normal-inactive-stage-v2') and state.get('previous') is None and state.get('active') in ('blue','green') and intent['slot'] in ('blue','green') and intent['slot']!=state['active'] and not any(k in state for k in ('pending','route_handoff','retiring','singleton_checkpoint')) and ('hold' not in state or state['hold'] is False),'RECOVERY_INTENT')
    before=deepcopy(state);before.pop('stage_intent');before.pop('stage_recovery',None);before['previous']=intent['slot'];N.normal_stable(before)
    if dynamic:
        import normal_candidate_context as D
        need(source_guard is None,'DYNAMIC_RECOVERY_SOURCE_ONLY')
        original={k:v for k,v in intent.items() if k!='admission'};original['schema']='api-normal-inactive-stage-v1'
        candidate=D.validate(intent['admission'],before,original,obj['source_sha256'],lambda b,s:verify_key(API_POLICY['key'],b,s),time.time())
        need(P.canon(candidate)==receipt,'DYNAMIC_RECOVERY_RECEIPT')
    else:need(F.sha(before)==obj['initial_state_sha256'],'RECOVERY_INITIAL_STATE')
    slot=intent['slot'];retained=intent['retained'];F.proof(retained,before);need(retained['slot']==slot,'RECOVERY_RETAINED')
    # Current signed immutable target with actual fresh timestamp, not old
    # issuance replay or adoption using historical evidence.
    if dynamic:
        D.reprove(candidate,ops.authority.inspect,lambda b,s:verify_key(API_POLICY['key'],b,s),ops.checked,time.time,fresh=False)
        target=D.target(candidate)
        builder.dynamic_admission=deepcopy(intent['admission'])
    else:
        target=T.resolve(receipt,T.order(before['order']),ops.authority.inspect,lambda b,s:verify_key(API_POLICY['key'],b,s),ops.checked,lambda:int(time.time()))
    release=target['release'];need(intent['revision']==release['revision'] and T.order(intent['control_order'])==T.order(release['order']),'RECOVERY_TARGET')
    initial_pair=ops.pair();selected=initial_pair[0]['api'];need(C.compatible_pair(*initial_pair) and selected==before['active'],'RECOVERY_ROUTE')
    active=builder.retained(selected,before,active=True);need(active is not None and F.sha(active)==intent['active_proof_sha256'],'RECOVERY_ACTIVE');builder.verify_active(active)
    a=ops.authority.signed_observation(active);need(a[2]==(True,True),'RECOVERY_ACTIVE_JOBS');NB.no_enrollment(a[1]);NB.normal_profile_from_observation(active,a[0],a[1],a[3]['public'],a[3]['broker'])
    _,_=signed_retained(ops,retained,before)
    layout=N.normal_mounts(ops.authority.broker_snapshot());need(F.sha(layout)==intent['mount_plan_sha256'],'RECOVERY_MOUNTS');B.verify_mount_rows(layout,selected,{r:x['Mounts'] for r,x in a[1].items()})
    pairid=R.normal_pair_identity(ops.base,L,initial_pair)
    source=ops.base.source_proof(edge)
    packet={'schema':'api-normal-stage-authority-v1','mode':N.NORMAL,'target':target,'mount_plan_sha256':F.sha(layout),'initial_state_sha256':F.sha(before),'source':dict(manifest_sha256=source['manifest_sha256'],marker_sha256=source['marker_sha256'],water_sha256=source['water_sha256'],pair_sha256=digest(pairid),package_sha256=ops.fresh.PACKAGE),'activation_authorized':False,'publication_authorized':False,'source_controller_applied':False}
    if source_guard is None:need(ops.verify_normal_committed_source(packet) is True,'RECOVERY_SOURCE_PACKET')
    else:
        source_guard();need(F.sha(packet)==obj['initial_packet_sha256'] and packet['initial_state_sha256']==obj['initial_state_sha256'],'RECOVERY_SOURCE_PACKET')
    builder.initial_order=T.order(before['order']);builder.normal_slot=slot;builder.layout=deepcopy(layout);builder.bound=deepcopy(target)
    rendered={}
    for role in ROLES:
        opts,_=builder.legacy.options(role,slot,validate=True);rendered[role]=builder.exact_normal_options(role,opts,layout,target)
    active_ids={x['container_id'] for x in active['roles'].values()}
    def guard(expected,*,full=False):
        ops.checked();Q.request_absent(ops)
        need(L.raw(ops.read())==L.raw(expected) and committed()==(obj,package) and ops.fresh.fresh_edge_identity(L)==edge,'RECOVERY_DRIFT')
        need(P.canon(builder.legacy.snapshot())==P.canon(layout) and P.canon(ops.authority.broker_snapshot())==P.canon(layout),'RECOVERY_LAYOUT_DRIFT')
        # Four original OFDs exclude ordinary API/Edge route writers. Fast
        # exact journal/source/custody before CAS/readback; actual selected
        # pair and direct signed active roles before every container effect.
        if full:
            need(R.normal_pair_identity(ops.base,L,ops.pair())==pairid and builder._named(selected)=={r:x['container_id'] for r,x in active['roles'].items()},'RECOVERY_ACTIVE_DRIFT')
            act=ops.authority.signed_observation(active);need(act[2]==(True,True),'RECOVERY_ACTIVE_JOBS');B.verify_mount_rows(layout,selected,{r:x['Mounts'] for r,x in act[1].items()});NB.no_enrollment(act[1])
            need(L.raw(ops.read())==L.raw(expected) and ops.fresh.fresh_edge_identity(L)==edge,'RECOVERY_DRIFT')
        ops.checked()
    guard(state,full=True)
    return state,intent,before,active,retained,layout,target,packet,rendered,active_ids,guard
def unchanged_inventory(ops,state,intent,retained,layout,active_ids,guard):
    builder=ops.builder;slot=intent['slot'];names=named(builder,slot);rows={}
    for role in ROLES:
        old=retained['roles'][role]['container_id'];cid=names.get(role)
        if cid is None:absent_id(builder,old)
        else:need(cid not in active_ids and cid==old,'RECOVERY_FOREIGN_OLD');retained_row(ops,retained,role,cid,layout)
        rows[role]={'old_id':old,'phase':'old' if cid else 'absent','new_id':None}
    need(named(builder,slot)==names,'RECOVERY_NAMED_DRIFT');guard(state,full=True);return rows
def _observe_partial_intent(ops,receipt,binding=None,source_guard=None):
    # Source successor admission only: actual old v1 intent and exact
    # absent/retained original roles twice. No new journal, role or CAS.
    state,intent,before,active,retained,layout,target,packet,rendered,active_ids,guard=_prepare(ops,receipt,binding,source_guard)
    need('stage_recovery' not in state,'RECOVERY_ALREADY_JOURNALED')
    rows=unchanged_inventory(ops,state,intent,retained,layout,active_ids,guard)
    need(unchanged_inventory(ops,state,intent,retained,layout,active_ids,guard)==rows,'RECOVERY_INVENTORY_DRIFT')
    return {'schema':'api-normal-partial-intent-readback-v1','state_sha256':F.sha(state),'intent_sha256':F.sha(intent),'initial_state_sha256':F.sha(before),'active_proof_sha256':F.sha(active),'mount_plan_sha256':F.sha(layout),'roles':{r:x['phase'] for r,x in rows.items()},'target_receipt_sha256':target['receipt_sha256'],'source_controller_applied':False,'activation_authorized':False,'publication_authorized':False}
def observe_partial_intent(ops,receipt):
    return _observe_partial_intent(ops,receipt)
def observe_partial_intent_for_successor(ops,receipt,binding,source_guard):
    # No mutation or runtime admission. Only the exact independently
    # authenticated source successor transaction may use this helper.
    return _observe_partial_intent(ops,receipt,binding,source_guard)
def converge(ops,receipt,progress=lambda *_:None):
    # Held until independently reviewed normal source successor/native.
    need(READY is True,'RECOVERY_NOT_COMMISSIONED')
    state,intent,before,active,retained,layout,target,packet,rendered,active_ids,guard_state=_prepare(ops,receipt)
    builder=ops.builder;slot=intent['slot'];release=target['release']
    def guard(full=False):guard_state(state,full=full)
    def commit(new):
        nonlocal state
        guard();C.cas(ops,state,new);state=new;guard()
    guard()
    if 'stage_recovery' not in state:
        rows=unchanged_inventory(ops,state,intent,retained,layout,active_ids,guard_state)
        need(unchanged_inventory(ops,state,intent,retained,layout,active_ids,guard_state)==rows,'RECOVERY_INVENTORY_DRIFT')
        new=deepcopy(state);new['stage_recovery']={'schema':'api-normal-stage-recovery-v1','intent_sha256':F.sha(intent),'nonce':secrets.token_hex(32),'phase':'replace','roles':rows};progress('STAGE_RECOVERY_CAS');commit(new)
    def advance(role,phase,new_id=None):
        new=deepcopy(state);new['stage_recovery']['roles'][role].update(phase=phase,new_id=new_id);commit(new)
    def shape():
        j=journal(state,intent);names=named(builder,slot);nonce=j['nonce']
        for role,row in j['roles'].items():
            cid=names.get(role);phase=row['phase'];old=row['old_id']
            if phase=='old':need(cid==old,'RECOVERY_OLD_DRIFT');retained_row(ops,retained,role,cid,layout)
            elif phase=='remove-intent':
                if cid is None:absent_id(builder,old)
                else:need(cid==old,'RECOVERY_FOREIGN_OLD');retained_row(ops,retained,role,cid,layout)
            elif phase=='absent':need(cid is None,'RECOVERY_FOREIGN_ABSENT');absent_id(builder,old)
            elif phase=='create-intent':
                absent_id(builder,old)
                if cid is not None:need(cid not in active_ids and cid not in {x['container_id'] for x in retained['roles'].values()},'RECOVERY_ID_REUSE');candidate_row(ops,slot,role,cid,target,nonce,layout)
            elif phase=='created':
                need(cid==row['new_id'] and cid not in active_ids,'RECOVERY_NEW_DRIFT');absent_id(builder,old);candidate_row(ops,slot,role,cid,target,nonce,layout)
        guard();return j,names
    for role in ROLES:
        j,names=shape();r=j['roles'][role];cid=names.get(role)
        if r['phase']=='old':advance(role,'remove-intent')
        j,names=shape();r=j['roles'][role];cid=names.get(role)
        if r['phase']=='remove-intent':
            if cid is not None:
                row=retained_row(ops,retained,role,cid,layout)
                if row['State']['Running']:
                    need(role in HTTP,'RECOVERY_SINGLETON');guard(True);progress('REMOVE_OWNED_INACTIVE_ROLE',role);builder.docker('stop','-t','30',cid)
                row=retained_row(ops,retained,role,cid,layout);need(row['State']['Running'] is False and row['State']['Pid']==0,'RECOVERY_STOP_UNPROVEN')
                guard(True);builder.docker('rm',cid)
            need(named(builder,slot).get(role) is None,'RECOVERY_REMOVE_UNPROVEN');absent_id(builder,r['old_id']);advance(role,'absent')
    for role in ROLES:
        j,names=shape();r=j['roles'][role]
        if r['phase']=='absent':advance(role,'create-intent')
        j,names=shape();r=j['roles'][role];cid=names.get(role)
        if r['phase']=='create-intent':
            if cid is None:
                opts,_=builder.legacy.options(role,slot,validate=True);pair=builder.exact_normal_options(role,opts,layout,target);need(pair==rendered[role],'RECOVERY_OPTION_DRIFT')
                opts,cmd=pair;config=release['broker_config' if role=='broker' else 'api_config'];name=container_name(slot,role)
                guard(True);progress('CREATE_INACTIVE_ROLE',role)
                cid=builder.docker('create','--pull=never','--restart','no' if role in JOBS else 'unless-stopped','--name',name,'--label','net.dawn.slot=api-'+slot,'--label',LABEL+'='+j['nonce'],'--read-only','--cap-drop','ALL','--security-opt','no-new-privileges',*opts,config,*cmd,timeout=120).decode('ascii').strip()
            need(identity(cid) and named(builder,slot).get(role)==cid and cid not in active_ids and cid not in {x['container_id'] for x in retained['roles'].values()},'RECOVERY_CREATED_ID')
            row=candidate_row(ops,slot,role,cid,target,j['nonce'],layout);need(row['State']['Running'] is False and row['State']['Status']=='created','RECOVERY_EARLY_START');advance(role,'created',cid)
    j,names=shape();need(all(x['phase']=='created' for x in j['roles'].values()),'RECOVERY_CREATED_CLOSURE')
    if j['phase']=='replace':
        new=deepcopy(state);new['stage_recovery']['phase']='start-http';commit(new)
    for role in HTTP:
        j,names=shape();cid=names[role];row=candidate_row(ops,slot,role,cid,target,j['nonce'],layout)
        if not row['State']['Running']:
            guard(True);progress('START_INACTIVE_HTTP');builder.docker('start',cid)
        need(candidate_row(ops,slot,role,cid,target,j['nonce'],layout)['State']['Running'] is True,'RECOVERY_START_UNPROVEN')
    guard(True);j,names=shape();created={r:x['new_id'] for r,x in j['roles'].items()};need(created==names,'RECOVERY_CREATED_CLOSURE')
    # Existing stage finalization, exact signed target/rollback/capacity and
    # typed route handoff. Recovery journal removed only in staged hold CAS.
    return Q.finish_stage_after_http(packet,ops,builder,C,P.verify_created,before,active,retained,slot,release,state,created,layout=layout,progress=progress,recovery=True)

HANDOFF='stage_recovery_handoff'
def handoff_marker(q,orders,nonce,admission=None):
    result={'schema':'api-normal-stage-recovery-handoff-v1','phase':'ready','nonce':nonce,'request':deepcopy(q),'orders':[list(x) for x in orders]}
    if admission is not None:
        result['schema']='api-normal-stage-recovery-handoff-v2';result['admission']=deepcopy(admission)
    return result
def handoff_scope(state):
    from route_core_v3 import request as validate
    from api_route_authority_v3 import POLICY
    m=state.get(HANDOFF);dynamic=type(m) is dict and m.get('schema')=='api-normal-stage-recovery-handoff-v2'
    need(type(m) is dict and set(m)==({'schema','phase','nonce','request','orders','admission'} if dynamic else {'schema','phase','nonce','request','orders'}) and m['schema'] in ('api-normal-stage-recovery-handoff-v1','api-normal-stage-recovery-handoff-v2') and m['phase'] in ('ready','started') and identity(m['nonce']),'RECOVERY_HANDOFF_MARKER')
    q=m['request'];validate(q,'prepare',POLICY)
    need(q['app']=='api' and q['rollback'] is False and type(m['orders']) is list and len(m['orders'])==2,'RECOVERY_HANDOFF_SCOPE')
    orders=tuple(T.order(x) for x in m['orders']);need(orders[1]>orders[0] and T.order(state['order'])==orders[1],'RECOVERY_HANDOFF_ORDER')
    C.bind(state,q,orders)
    if m['phase']=='ready':
        need(state.get('hold') is True and state['active']==q['old']['slot'] and state.get('previous') is None and not any(k in state for k in ('pending','route_handoff','singleton_checkpoint','stage_intent','stage_recovery','retiring')),'RECOVERY_HANDOFF_READY')
    return m,q,orders
def promote_recovery(ops,q,orders):
    # Existing controller.promote sequence, exact one added marker change in
    # the SAME durable pending CAS. Thus ready never means a route attempt.
    s=C.pre_stage(ops);m,stored,expected=handoff_scope(s)
    need(m['phase']=='ready' and stored==q and expected==orders and s['active']==q['old']['slot'],'RECOVERY_HANDOFF_READY')
    need(C.jobs(ops,q)==((True,True),(False,False)),'RECOVERY_HANDOFF_JOBS')
    x=deepcopy(s);x['pending']=q['new']['slot'];x['route_handoff']=deepcopy(q);x[HANDOFF]['phase']='started';C.cas(ops,s,x)
    C.call(ops,q,'prepare',{'prepared'})
    receipt=C.call(ops,q,'commit',{'committed'})
    x=C.checkpoint(ops,x,q,receipt);x=C.progress(ops,x,q)
    ops.health(q['new']);x=C.progress(ops,x,q)
    return C.finish(ops,x,q,True)
def finish_recovery_handoff(ops,state,q):
    # Exact terminal ordinary state/actual signed roles and selected route.
    # No ambiguous retry or claimed rollback solely from current state.
    m,stored,orders=handoff_scope(state)
    need(m['phase']=='started' and stored==q and not any(k in state for k in ('pending','route_handoff','singleton_checkpoint','stage_intent','stage_recovery')),'RECOVERY_HANDOFF_TERMINAL')
    forward=state['active']==q['new']['slot'];need(forward or state['active']==q['old']['slot'],'RECOVERY_HANDOFF_SELECTED')
    need(state.get('hold') is (not forward) and C.pair_fence(ops)['api']==state['active'] and C.jobs(ops,q)==(((False,False),(True,True)) if forward else ((True,True),(False,False))),'RECOVERY_HANDOFF_STATE')
    ops.health(q['new'] if forward else q['old'])
    # Read-only authoritative Edge status, exact request only. If request
    # was already removed after finalization, safely recreate this same
    # authenticated request solely for terminal readback then clean it.
    ops.request(str(L.REQUEST),L.raw(q))
    observed=ops.call('status',q);C.exact_receipt(q,observed,{'finalized'} if forward else {'rolled-back'})
    ops.checked();need(L.raw(ops.read())==L.raw(state) and C.pair_fence(ops)['api']==state['active'],'RECOVERY_HANDOFF_DRIFT')
    ops.finish_request(q);Q.request_absent(ops)
    cleared=deepcopy(state);cleared.pop(HANDOFF);C.cas(ops,state,cleared);return cleared
def resume_handoff(ops,receipt):
    state=ops.read();m,q,orders=handoff_scope(state)
    # Exact current signed roles; historical target merely authenticates
    # already-started recovery. Freshness mandatory for never-started ready.
    if m['schema']=='api-normal-stage-recovery-handoff-v2':
        import normal_candidate_context as D
        vf=lambda b,s:verify_key(API_POLICY['key'],b,s)
        candidate=D.handoff_candidate(m['admission'],q,orders,ops.bound_source[0]['source_sha256'],vf,time.time())
        need(P.canon(candidate)==receipt,'DYNAMIC_HANDOFF_RECEIPT')
        D.reprove(candidate,ops.authority.inspect,vf,ops.checked,time.time,fresh=False)
        v=candidate['release']
    else:
        _,_,v=T.evidence(receipt,lambda b,s:verify_key(API_POLICY['key'],b,s),int(time.time()) if m['phase']=='ready' else T.strict(receipt)['observed_at'])
    new=q['new'];need(all(new[k]==v[k] for k in ('carrier_ref','carrier_config','payload_sha256','revision')) and orders[1]==T.order(v['order']),'RECOVERY_HANDOFF_TARGET')
    for role,row in new['roles'].items():
        prefix='broker' if role=='broker' else 'api';need(row['manifest']==v[prefix+'_manifest'] and row['config']==v[prefix+'_config'],'RECOVERY_HANDOFF_ROLE')
    a=ops.authority.signed(q['old'])[0];b=ops.authority.signed(q['new'])[0]
    need(T.order([a['run'],a['attempt']])==orders[0] and T.order([b['run'],b['attempt']])==orders[1],'RECOVERY_HANDOFF_SIGNED_ORDER')
    if m['phase']=='ready':
        Q.request_absent(ops);state=promote_recovery(ops,q,orders)
    elif 'route_handoff' in state:
        need(state['route_handoff']==q,'RECOVERY_HANDOFF_REQUEST')
        try:raw=L.read(L.REQUEST)
        except FileNotFoundError:ops.request(str(L.REQUEST),L.raw(q));raw=L.read(L.REQUEST)
        need(L.raw(L.strict(raw))==L.raw(q),'RECOVERY_HANDOFF_REQUEST')
        state=C.recover(ops,orders)
    return finish_recovery_handoff(ops,state,q)
