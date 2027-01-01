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
READY=False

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


def stage_and_promote(packet,ops,builder,controller,profile_verify):
    # Source-adoption commit/boot proof, independent exact normal signed
    # target and actual native test must exist before a future reviewed enable.
    N.need(READY is True and R.READY is True,'APPLY_NOT_COMMISSIONED')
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
    if intent.get('previous')==target:intent['previous']=None
    # The current active signed healthy slot, not the rejected target,
    # is the rollback anchor. Check existing direct/front proof before
    # irreversible inactive replacement.
    builder.a.health(old)
    N.need(controller.pair_fence(ops)['api']==old['slot'] and F.raw(controller.read(ops))==F.raw(before),'ACTIVE_ANCHOR_DRIFT')
    request_absent(ops);controller.cas(ops,before,intent)
    request_absent(ops)
    # Exact legacy mounts; never append broker_mounts.mount_options().
    created=builder.create_stopped(target,release,retained,lambda role,existing:builder.exact_normal_options(role,existing,layout,packet['target']))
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
    retained_absent()
    verify_rows(builder.normal_created_rows(target,release,created))
    retained_absent()
    verify_rows(builder.normal_created_rows(target,release,created))
    N.need(controller.pair_fence(ops)['api']==old['slot'] and F.raw(controller.read(ops))==F.raw(intent),'ACTIVE_FENCE')
    builder.start_http(target,created)
    new=builder.signed_proof(target,release,created)
    builder.verify_normal_stage(new,old,layout,packet['target'])
    N.need(new['slot']==target and new['revision']==release['revision'] and {role:v['container_id'] for role,v in new['roles'].items()}==created,'SIGNED_STAGE')
    # Fresh signed container identity/mount/capacity readback after all stage callbacks.
    _,rows,jobs=builder.a.signed(new,fresh=True);N.need(jobs==(False,False),'SINGLETONS');verify_rows(rows)
    retained_absent()
    N.need(controller.pair_fence(ops)['api']==old['slot'] and F.raw(controller.read(ops))==F.raw(intent),'FINAL_STAGE_FENCE')
    # Request is pure creation/validation before consuming order. Persist hold
    # in the staged CAS itself: abrupt death after that CAS cannot leave an
    # apparently unheld advanced order. Existing typed promotion clears hold
    # only on its proved forward finish, or retains exact route recovery.
    q=builder.request(old,new);validate_request(q,'prepare',POLICY)
    N.need(q['app']=='api' and q['old']==old and q['new']==new and q['rollback'] is False,'REQUEST')
    _,oldrows,oldjobs=builder.a.signed(old);N.need(oldjobs==(True,True),'OLD_SINGLETONS')
    B.verify_mount_rows(layout,old['slot'],{role:x['Mounts'] for role,x in oldrows.items()});no_enrollment(oldrows)
    _,lastrows,lastjobs=builder.a.signed(new,fresh=True);N.need(lastjobs==(False,False),'NEW_SINGLETONS');verify_rows(lastrows);no_enrollment(lastrows)
    retained_absent();request_absent(ops)
    N.need(controller.pair_fence(ops)['api']==old['slot'] and F.raw(controller.read(ops))==F.raw(intent),'PRE_CAS_FENCE')
    staged=deepcopy(intent);staged.pop('stage_intent');staged['ids'][target]=[new['roles']['public']['config'],new['roles']['broker']['config']];staged['versions'][target]=release['version'];staged['order']=list(release['order'])
    staged['hold']=True
    try:
        controller.cas(ops,intent,staged)
        N.need(F.raw(controller.read(ops))==F.raw(staged),'STAGED_READBACK')
        # CAS/readback callbacks are themselves an observation boundary;
        # repeat every relevant actual signed role/layout fence afterwards.
        _,oldrows,oldjobs=builder.a.signed(old);N.need(oldjobs==(True,True),'POST_CAS_OLD_SINGLETONS')
        B.verify_mount_rows(layout,old['slot'],{role:x['Mounts'] for role,x in oldrows.items()});no_enrollment(oldrows)
        _,lastrows,lastjobs=builder.a.signed(new,fresh=True);N.need(lastjobs==(False,False),'POST_CAS_NEW_SINGLETONS');verify_rows(lastrows);no_enrollment(lastrows)
        retained_absent();request_absent(ops)
        N.need(controller.pair_fence(ops)['api']==old['slot'] and F.raw(controller.read(ops))==F.raw(staged),'POST_CAS_FINAL_FENCE')
        result=controller.promote(ops,q,(tuple(before['order']),tuple(release['order'])))
        N.need(result['active']==target and result['order']==list(release['order']) and result.get('hold') is False and F.raw(controller.read(ops))==F.raw(result),'FINALIZED')
        ops.finish_request(q)
        request_absent(ops)
        N.need(F.raw(controller.read(ops))==F.raw(result),'FINAL_READBACK')
        return result
    except Exception:
        # Intent, prepromotion sticky hold or exact typed route journal is
        # preserved. Never overwrite unknown/committed state, nor replay.
        raise
