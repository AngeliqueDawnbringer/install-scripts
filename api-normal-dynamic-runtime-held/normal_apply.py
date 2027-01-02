"""Held ordinary inactive stage transaction; no active feature or source commit."""
from copy import deepcopy
import os,re,stat
import runtime_adapter as L
from route_core_v3 import request as validate_request
from api_route_authority_v3 import POLICY
from normal_builder import no_enrollment
import normal_plan as N
import normal_receive as R
import broker_mounts as B
import first_target as F
READY=True

def request_absent(ops):
    # Existing fixed journal only. No raw request content, no unlink,
    # no generic operator-supplied path, no cleanup by the staging path.
    ops.checked()
    root=L.ROOT;path=L.REQUEST
    N.need(path==root/'route-handoff.json','REQUEST_PATH')
    L.dircheck(root)
    fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        initial=os.fstat(fd)
        N.need(stat.S_ISDIR(initial.st_mode) and L.identity(initial)==L.identity(root.lstat()),'REQUEST_PARENT')
        def absent():
            try:os.stat(path.name,dir_fd=fd,follow_symlinks=False)
            except FileNotFoundError:return
            raise RuntimeError('REQUEST_JOURNAL_PRESENT')
        absent();ops.checked();L.dircheck(root)
        N.need(L.identity(initial)==L.identity(os.fstat(fd))==L.identity(root.lstat()),'REQUEST_PARENT_DRIFT')
        absent();ops.checked()
        N.need(L.identity(initial)==L.identity(os.fstat(fd))==L.identity(root.lstat()),'REQUEST_PARENT_DRIFT')
    finally:os.close(fd)


def stage_and_promote(packet,ops,builder,controller,profile_verify,*,receipt,progress=lambda *_:None):
    # Source-adoption commit/boot proof, independent exact normal signed
    # target and actual native test must exist before a future reviewed enable.
    progress('STAGE_ADMISSION')
    from normal_stage_recovery import READY as recovery_ready,converge
    N.need(READY is True and R.READY is True and recovery_ready is True,'APPLY_NOT_COMMISSIONED')
    N.need(type(packet) is dict and packet.get('mode')==N.NORMAL and packet.get('schema')=='api-normal-stage-authority-v1','MODE_BOUND_PACKET')
    # No generic packet authority: verify exact normal source transaction and
    # target receipt before any mutation through the existing authenticated adapter.
    N.need(ops.verify_normal_committed_source(packet) is True,'SOURCE_COMMIT')
    request_absent(ops)
    initial=ops.observe_normal_pair();layout=N.normal_observation(initial)
    N.need(F.sha(layout)==packet['mount_plan_sha256'] and F.sha(initial['state'])==packet['initial_state_sha256'],'INITIAL_PLAN')
    before=controller.pre_stage(ops);F.same(before,initial['state'])
    N.need(not before.get('stage_intent') and not before.get('hold'),'PREEXISTING_HOLD')
    old=initial['active'];retained=initial['retained'];target=retained['slot'];release=packet['target']['release']
    N.need(builder.verify_normal_release(packet['target']) is True and R.R.order(release['order'])>R.R.order(before['order']),'SIGNED_TARGET')
    N.need(builder.verify_normal_options(layout,packet['target']) is True,'NORMAL_OPTIONS')
    F.same(initial,ops.observe_normal_pair())
    intent=deepcopy(before);intent['stage_intent']={'schema':'api-normal-inactive-stage-v1','slot':target,'control_order':list(release['order']),'revision':release['revision'],'active_proof_sha256':F.sha(old),'retained':deepcopy(retained),'mount_plan_sha256':F.sha(layout)}
    if packet['target']['schema']=='api-normal-receive-target-v2':
        import normal_candidate_context as D
        import normal_target as T
        from signed_authority import verify_key
        from api_route_authority_v3 import API_POLICY
        import time
        N.need(T.dynamic(receipt),'DYNAMIC_TARGET_RECEIPT')
        candidate=T.strict(receipt)
        N.need(D.target(candidate)==packet['target'],'DYNAMIC_TARGET_BIND')
        import math
        previous_clock=[]
        def clock():
            n=time.time()
            N.need(type(n) in (int,float) and math.isfinite(n) and 0<n<=2**53-1 and (not previous_clock or n>=previous_clock[-1]),'DYNAMIC_ADMISSION_CLOCK')
            previous_clock.append(n);return n
        clock()

    if intent.get('previous')==target:intent['previous']=None
    # The current active signed healthy slot, not the rejected target,
    # is the rollback anchor. Check existing direct/front proof before
    # irreversible inactive replacement.
    builder.a.health(old)
    N.need(controller.pair_fence(ops)['api']==old['slot'] and F.raw(controller.read(ops))==F.raw(before),'ACTIVE_ANCHOR_DRIFT')
    progress('PERSIST_STAGE_INTENT')
    request_absent(ops)
    if packet['target']['schema']=='api-normal-receive-target-v2':
        vf=lambda b,s:verify_key(API_POLICY['key'],b,s)
        D.reprove(candidate,builder.a.inspect,vf,ops.checked,clock,fresh=True)
        request_absent(ops)
        scoped=D.bind(candidate,before,intent['stage_intent'],ops.bound_source[0]['source_sha256'],vf,clock())
        intent['stage_intent']['schema']='api-normal-inactive-stage-v2';intent['stage_intent']['admission']=scoped
        N.need(len(F.raw(intent))<=262144,'DYNAMIC_STATE_CAP')
    controller.cas(ops,before,intent)
    request_absent(ops)
    # New ordinary admission and interrupted v1 admission share one
    # restartable per-role ownership journal. No inactive effect before
    # that journal is durably admitted by the same convergence engine.
    return converge(ops,receipt,progress=progress)

def finish_stage_after_http(packet,ops,builder,controller,profile_verify,before,old,retained,target,release,intent,created,*,layout,progress=lambda *_:None,recovery):
    N.need(recovery is True,'RECOVERY_MODE')
    N.need(type(layout) is dict and F.sha(layout)==packet['mount_plan_sha256'],'FINAL_LAYOUT')
    N.need(type(created) is dict and set(created)==set(B.ROLES),'CREATED_ROLES')
    old_ids={r['container_id'] for r in old['roles'].values()}
    retained_ids={r['container_id'] for r in retained['roles'].values()}
    N.need(len(old_ids)==len(retained_ids)==len(B.ROLES) and not old_ids&retained_ids,'PREVIOUS_IDS')
    N.need(all(type(cid) is str and re.fullmatch('[a-f0-9]{64}',cid) for cid in created.values()) and len(set(created.values()))==len(B.ROLES) and not set(created.values())&(old_ids|retained_ids),'CREATED_ID_REUSE')
    def retained_absent():
        for cid in sorted(retained_ids):
            N.need(builder.docker('ps','-a','--no-trunc','-q','--filter','id='+cid)==b'','RETAINED_ID_NOT_ABSENT')
    def verify_rows(actual):
        N.need(type(actual) is dict and set(actual)==set(B.ROLES),'ROLE_ROWS')
        for role,row in actual.items():
            N.need(row['Id']==created[role] and row['Image']==release['broker_config' if role=='broker' else 'api_config'],'ROLE_ID_CONFIG')
        B.verify_mount_rows(layout,target,{role:x['Mounts'] for role,x in actual.items()})
        for role,row in actual.items():N.need(profile_verify(packet['target']['profile'],role,row) is True,'CAPACITY')
    new=builder.signed_proof(target,release,created)
    progress('VERIFY_INACTIVE_HEALTH')
    builder.verify_normal_stage(new,old,layout,packet['target'])
    N.need(new['slot']==target and new['revision']==release['revision'] and {role:v['container_id'] for role,v in new['roles'].items()}==created,'SIGNED_STAGE')
    # Fresh signed container identity/mount/capacity readback after all stage callbacks.
    _,rows,jobs=builder.a.signed(new,fresh=not (packet['target']['schema']=='api-normal-receive-target-v2' and builder.admitted_dynamic()));N.need(jobs==(False,False),'SINGLETONS');verify_rows(rows)
    retained_absent()
    N.need(controller.pair_fence(ops)['api']==old['slot'] and F.raw(controller.read(ops))==F.raw(intent),'FINAL_STAGE_FENCE')
    # Request is pure creation/validation before consuming order. Persist hold
    # in the staged CAS itself: abrupt death after that CAS cannot leave an
    # apparently unheld advanced order. Existing typed promotion clears hold
    # only on its proved forward finish, or retains exact route recovery.
    progress('PREPARE_HANDOFF')
    q=builder.request(old,new);validate_request(q,'prepare',POLICY)
    N.need(q['app']=='api' and q['old']==old and q['new']==new and q['rollback'] is False,'REQUEST')
    _,oldrows,oldjobs=builder.a.signed(old);N.need(oldjobs==(True,True),'OLD_SINGLETONS')
    B.verify_mount_rows(layout,old['slot'],{role:x['Mounts'] for role,x in oldrows.items()});no_enrollment(oldrows)
    _,lastrows,lastjobs=builder.a.signed(new,fresh=not (packet['target']['schema']=='api-normal-receive-target-v2' and builder.admitted_dynamic()));N.need(lastjobs==(False,False),'NEW_SINGLETONS');verify_rows(lastrows);no_enrollment(lastrows)
    retained_absent();request_absent(ops)
    N.need(controller.pair_fence(ops)['api']==old['slot'] and F.raw(controller.read(ops))==F.raw(intent),'PRE_CAS_FENCE')
    staged=deepcopy(intent);staged.pop('stage_intent');
    from normal_stage_recovery import journal
    j=journal(intent,intent['stage_intent']);N.need(j['phase']=='start-http' and {r:x['new_id'] for r,x in j['roles'].items()}==created,'RECOVERY_FINAL_JOURNAL');staged.pop('stage_recovery')
    from normal_stage_recovery import handoff_marker,HANDOFF
    N.need(HANDOFF not in staged,'RECOVERY_HANDOFF_UNEXPECTED');staged[HANDOFF]=handoff_marker(q,(tuple(before['order']),tuple(release['order'])),j['nonce'],intent['stage_intent'].get('admission'))
    staged['ids'][target]=[new['roles']['public']['config'],new['roles']['broker']['config']];staged['versions'][target]=release['version'];staged['order']=list(release['order'])
    staged['hold']=True
    N.need(len(F.raw(staged))<=262144,'STAGED_STATE_CAP')
    try:
        progress('PERSIST_STAGED_HOLD')
        controller.cas(ops,intent,staged)
        N.need(F.raw(controller.read(ops))==F.raw(staged),'STAGED_READBACK')
        # CAS/readback callbacks are themselves an observation boundary;
        # repeat every relevant actual signed role/layout fence afterwards.
        _,oldrows,oldjobs=builder.a.signed(old);N.need(oldjobs==(True,True),'POST_CAS_OLD_SINGLETONS')
        B.verify_mount_rows(layout,old['slot'],{role:x['Mounts'] for role,x in oldrows.items()});no_enrollment(oldrows)
        _,lastrows,lastjobs=builder.a.signed(new,fresh=not (packet['target']['schema']=='api-normal-receive-target-v2' and builder.admitted_dynamic()));N.need(lastjobs==(False,False),'POST_CAS_NEW_SINGLETONS');verify_rows(lastrows);no_enrollment(lastrows)
        retained_absent();request_absent(ops)
        N.need(controller.pair_fence(ops)['api']==old['slot'] and F.raw(controller.read(ops))==F.raw(staged),'POST_CAS_FINAL_FENCE')
        progress('ROUTE_HANDOFF')
        from normal_stage_recovery import promote_recovery
        result=promote_recovery(ops,q,(tuple(before['order']),tuple(release['order'])))
        progress('FINALIZE_ROLLBACK_ANCHOR')
        N.need(result['active']==target and result['order']==list(release['order']) and result.get('hold') is False and F.raw(controller.read(ops))==F.raw(result),'FINALIZED')
        from normal_stage_recovery import finish_recovery_handoff
        result=finish_recovery_handoff(ops,result,q)
        progress('FINAL_PROOF')
        request_absent(ops)
        N.need(F.raw(controller.read(ops))==F.raw(result),'FINAL_READBACK')
        return result
    except Exception:
        # Intent, prepromotion sticky hold or exact typed route journal is
        # preserved. Never overwrite unknown/committed state, nor replay.
        raise
