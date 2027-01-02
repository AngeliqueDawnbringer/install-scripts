"""Held normal-only read authority. No owner pin, custody or mutation methods."""
import hashlib
import os,stat,time
from pathlib import Path
from copy import deepcopy
import normal_plan as N

NAMESPACE_UIDS=(0,32001)
def namespace_absence(pid):
    # Exact readiness path from signed API60f36ac1 drone_bootstrap.py:
    # /drone-enroll/public/drone0-capability-ready-v1.json.
    # No vault path or file/key content is accessed. Caller has independently
    # proved the absence of reserved bind sources/destinations.
    proc=Path('/proc')/str(pid)
    def identity():
        text=(proc/'stat').read_text('ascii')
        tail=text.rsplit(')',1)[1].split()
        N.need(len(tail)>19 and tail[19].isdigit(),'BROKER_PROCESS')
        ns=(proc/'ns/mnt').stat()
        return (tail[19],ns.st_dev,ns.st_ino)
    def typed(st):
        N.need(stat.S_ISDIR(st.st_mode) and st.st_uid in NAMESPACE_UIDS and not st.st_mode&0o022,'READINESS_NAMESPACE_UNSAFE')
        return (st.st_dev,st.st_ino,st.st_uid,st.st_gid,st.st_mode)
    def absent(fd,name):
        try:os.stat(name,dir_fd=fd,follow_symlinks=False);N.need(False,'READINESS_NAMESPACE_PRESENT')
        except FileNotFoundError:pass
    before=identity();root=os.open(proc/'root',os.O_RDONLY|os.O_DIRECTORY);held=[];missing=None
    try:
        r=os.fstat(root);q=(proc/'root').stat()
        N.need((r.st_dev,r.st_ino)==(q.st_dev,q.st_ino),'BROKER_ROOT_DRIFT')
        parent=root
        for name in ('drone-enroll','public'):
            try:fd=os.open(name,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=parent)
            except FileNotFoundError:
                absent(parent,name);missing=(parent,name);break
            held.append((parent,name,fd,None))
            a=typed(os.fstat(fd));z=typed(os.stat(name,dir_fd=parent,follow_symlinks=False))
            N.need(a==z,'READINESS_NAMESPACE_DRIFT')
            held[-1]=(parent,name,fd,a);parent=fd
        if missing is None:
            marker='drone0-capability-ready-v1.json'
            absent(parent,marker);missing=(parent,marker)
        for parent,name,fd,a in reversed(held):
            N.need(a==typed(os.fstat(fd))==typed(os.stat(name,dir_fd=parent,follow_symlinks=False)),'READINESS_NAMESPACE_DRIFT')
        absent(*missing)
        q=(proc/'root').stat();z=os.fstat(root)
        N.need((r.st_dev,r.st_ino)==(q.st_dev,q.st_ino)==(z.st_dev,z.st_ino),'BROKER_ROOT_DRIFT')
        N.need(identity()==before,'BROKER_PROCESS_DRIFT')
        return ('marker-absent' if len(held)==2 else 'namespace-path-absent',before)
    finally:
        for _,_,fd,_ in reversed(held):os.close(fd)
        os.close(root)

# Exact fixed verifier messages only. Never return arbitrary exception text.
SIGNED_REASONS={
 'invalid verifier clock/flags':'SIGNED_CLOCK','API slot proof scope':'SIGNED_PROOF_SCOPE','carrier identity':'SIGNED_CARRIER_ID','immutable digest association':'SIGNED_DIGEST_ASSOCIATION','signed label bound':'SIGNED_LABEL_BOUND','payload identity':'SIGNED_PAYLOAD','signature failed':'SIGNED_SIGNATURE','invalid signed JSON constant':'SIGNED_JSON','signed API audience':'SIGNED_AUDIENCE','release clock':'SIGNED_CLOCK','signed image digests':'SIGNED_IMAGE_DIGESTS','API exact seven-role closure':'SIGNED_ROLE_CLOSURE','actual API image identity':'SIGNED_IMAGE_IDENTITY','API image source label':'SIGNED_IMAGE_SOURCE','API role process identity':'SIGNED_PROCESS_IDENTITY','API role command':'SIGNED_ROLE_COMMAND','API HTTP role command':'SIGNED_ROLE_COMMAND','API singleton role command':'SIGNED_ROLE_COMMAND','slot closure':'SIGNED_ROLE_CLOSURE','checkpoint singleton shape':'SIGNED_JOB_SHAPE','duplicate container':'SIGNED_DUPLICATE_CONTAINER','signed role proof':'SIGNED_PROOF_SCOPE','wrong owned role':'SIGNED_OWNED_ROLE','HTTP not healthy':'SIGNED_HTTP_HEALTH','singleton state':'SIGNED_SINGLETON_STATE','old HTTP process state ambiguous':'SIGNED_HTTP_HEALTH',
}
ROLE_NAMES=('PUBLIC','BROKER','INTAKE','REVIEW','NOTIFY','OBSERVER','ISSUER')
SIGNED_SAFE=set(SIGNED_REASONS.values())|{'SIGNED_ROLE_CLOSURE','SIGNED_JOBS_SHAPE','SIGNED_SOCKET_MOUNT','SIGNED_OTHER_REJECTED','SIGNED_CARRIER_INSPECT','RETAINED_SINGLETON_STATE','RETAINED_MATCHING_REJECTED'}|{prefix+role for prefix in ('SIGNED_CONTAINER_INSPECT_','SIGNED_IMAGE_INSPECT_','SIGNED_HTTP_HEALTH_','SIGNED_SOCKET_MOUNT_') for role in ROLE_NAMES}
def retained_reason(failure):
    if type(failure) is RuntimeError:
        msg=str(failure);name=msg.removeprefix('API_NORMAL_PLAN_')
        if msg.startswith('API_NORMAL_PLAN_') and name in SIGNED_SAFE:return name
    return SIGNED_REASONS.get(str(failure),'RETAINED_MATCHING_REJECTED')

def typed_signed(authority,incumbent_module,proof,*,fresh=False,capture_images=False,inactive=False):
    # Exact existing signed_authority.Authority.signed body, with no change
    # in verifier or read count. Only tag safe failures from the normal lane.
    import broker_mounts as B
    from api_route_contract import HTTP,JOBS
    rejected=(ValueError,TypeError,KeyError,IndexError,RuntimeError)
    N.need(type(inactive) is bool and (not inactive or fresh is False),'INACTIVE_VERIFY_MODE')
    authority.checked();roles=proof['roles'];N.need(set(roles)==set(B.ROLES),'SIGNED_ROLE_CLOSURE');rows={};images={}
    for r,x in roles.items():
        try:rows[r]=authority.inspect('container',x['container_id'])
        except rejected:N.need(False,'SIGNED_CONTAINER_INSPECT_'+r.upper())
    for r,x in roles.items():
        try:images[r]=authority.inspect('image',x['config'])
        except rejected:N.need(False,'SIGNED_IMAGE_INSPECT_'+r.upper())
    jobs=tuple(rows[r]['State']['Running'] for r in JOBS);N.need(all(type(x) is bool for x in jobs),'SIGNED_JOBS_SHAPE')
    try:carrier=authority.inspect('image',proof['carrier_ref'])
    except rejected:N.need(False,'SIGNED_CARRIER_INSPECT')
    try:
        # Existing verifier explicitly forbids allow_unhealthy_http together
        # with a checkpoint. Only exact inactive singleton-stopped proof
        # uses the existing abandoned-side process-state policy.
        if inactive:
            N.need(jobs==(False,False) and all(rows[r]['State'].get('Status')=='exited' for r in JOBS),'RETAINED_SINGLETON_STATE')
            v=incumbent_module.verify_api(proof,carrier,images,rows,incumbent_module.verify_key,int(time.time()),fresh=False,jobs_running=False,allow_unhealthy_http=True)
        else:v=incumbent_module.verify_api(proof,carrier,images,rows,incumbent_module.verify_key,int(time.time()),fresh=fresh,jobs_running=False,checkpoint_jobs=jobs)
    except rejected as failure:
        reason=retained_reason(failure)
        if reason=='SIGNED_HTTP_HEALTH':
            # Attribute only an exact fixed verifier health failure, from the
            # same already-read state rows. No new read or relaxed predicate.
            bad=[]
            for role in HTTP:
                state=rows[role]['State']
                if not (state.get('Running') is True and state.get('Restarting') is False and type(state.get('Pid')) is int and state['Pid']>0 and state.get('Health',{}).get('Status')=='healthy'):bad.append(role)
            if len(bad)==1:reason='SIGNED_HTTP_HEALTH_'+bad[0].upper()
        N.need(False,reason)
    for r in HTTP:
        hits=[x for x in rows[r]['Mounts'] if x.get('Destination')=='/socket'];N.need(len(hits)==1 and hits[0].get('Type')=='bind' and hits[0].get('Source')==B.API_ROOT+'/'+proof['slot']+'/'+r and hits[0].get('RW') is True,'SIGNED_SOCKET_MOUNT_'+r.upper())
    authority.checked();return (v,rows,jobs,images) if capture_images else (v,rows,jobs)

def build_authority(incumbent_module,fence,runner):
    # Reuse exact already-authenticated module's shared read methods only.
    # No inherited __init__, owner-pin field, private methods or broad adapter.
    common=incumbent_module.Authority
    class NormalAuthority:
        checked=common.checked
        docker=common.docker
        inspect=common.inspect
        def signed(self,proof,*,fresh=False):return typed_signed(self,incumbent_module,proof,fresh=fresh)
        def signed_observation(self,proof):return typed_signed(self,incumbent_module,proof,capture_images=True)
        def signed_inactive_observation(self,proof,state,selected,*,staged=False):
            N.inactive_scope(proof,state,selected,staged=staged)
            result=typed_signed(self,incumbent_module,proof,capture_images=True,inactive=True)
            doc=result[0];N.need(doc['version']==state['versions'][proof['slot']] and tuple((doc['run'],doc['attempt']))<=tuple(state['order']),'INACTIVE_SIGNED_ORDER')
            self.checked();return result
        jobs=common.jobs
        exact_job=common.exact_job
        health=common.health
        broker_stage_mounts=common.broker_stage_mounts
        broker_capability=common.broker_capability
        def __init__(self):
            self.fence=fence;self.runner=runner
        def broker_snapshot(self):
            self.checked()
            before=incumbent_module.read(incumbent_module.ROOT/'runtime.json')
            pin=incumbent_module.read(incumbent_module.ROOT/'runtime.sha256',128)
            N.need(hashlib.sha256(before).hexdigest().encode()==pin,'SNAPSHOT_SHA')
            obj=incumbent_module.strict(before);N.normal_mounts(obj)
            self.checked()
            N.need(incumbent_module.read(incumbent_module.ROOT/'runtime.json')==before and incumbent_module.read(incumbent_module.ROOT/'runtime.sha256',128)==pin,'SNAPSHOT_DRIFT')
            self.checked();return deepcopy(obj)
        def enrollment_observation(self,active,retained,active_signed,retained_signed):
            # Internal normal read-only observation. All seven role rows
            # and images already authenticated together at this same stage.
            # Only the broker namespace is volatile/feature-specific; repeat
            # its exact ID/config/mount/PID fences around nofollow absence.
            import broker_mounts as B
            from normal_builder import normal_profile_from_observation
            import json
            def broker_identity(row,proof,side):
                config=proof['roles']['broker']['config'];N.need(row['Id']==proof['roles']['broker']['container_id'] and row['Image']==config,'ENROLLMENT_'+side+'_BROKER_ID')
                state=row['State'];running=state['Running'];pid=state['Pid']
                N.need(type(running) is bool and type(pid) is int and (pid>0 if running else pid==0),'ENROLLMENT_'+side+'_BROKER_PROCESS')
                N.need(state.get('Restarting') is False,'ENROLLMENT_'+side+'_BROKER_RESTART')
                mounts=row['Mounts'];N.need(type(mounts) is list,'ENROLLMENT_'+side+'_BROKER_MOUNTS')
                by_dst={}
                for m in mounts:
                    N.need(type(m) is dict and B.path_ok(m.get('Destination')) and m['Destination'] not in by_dst,'ENROLLMENT_'+side+'_BROKER_MOUNTS')
                    try:encoded=json.dumps(m,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode('ascii')
                    except (ValueError,TypeError):N.need(False,'ENROLLMENT_'+side+'_BROKER_MOUNTS')
                    by_dst[m['Destination']]=encoded
                return (row['Id'],config,running,pid,by_dst)
            def one(proof,signed,side):
                self.checked()
                doc,rows,jobs,images=signed
                N.need(set(rows)==set(images)==set(proof['roles'])==set(B.ROLES),'SIGNED_ROLE_CLOSURE')
                for role,row in rows.items():
                    for m in row['Mounts']:
                        dst=m.get('Destination');src=m.get('Source')
                        N.need(B.path_ok(dst),'MOUNT_DESTINATION')
                        N.need(not any(B.overlap(dst,t) for t in B.wanted()),'RESERVED_DESTINATION')
                        if m.get('Type')=='bind':
                            N.need(B.path_ok(src) and not B.overlap(src,B.API_ROOT+'/drone0-vault'),'RESERVED_VAULT_SOURCE')
                            if role=='broker':N.need(not any(B.overlap(src,B.API_ROOT+'/'+n) for n in B.NAMES),'RESERVED_BROKER_SOURCE')
                config=proof['roles']['broker']['config'];x=images['broker']
                N.need(x['Id']==config and type(x['Config']['Labels']) is dict,'SIGNED_BROKER_LABEL')
                profile=normal_profile_from_observation(proof,doc,rows,images['public'],x)
                original=broker_identity(rows['broker'],proof,side)
                def current():
                    self.checked()
                    try:row=self.inspect('container',original[0])
                    except (ValueError,TypeError,KeyError,IndexError,RuntimeError):N.need(False,'SIGNED_CONTAINER_INSPECT_BROKER')
                    now=broker_identity(row,proof,side)
                    N.need(now[:2]==original[:2],'ENROLLMENT_'+side+'_BROKER_ID')
                    N.need(now[2:4]==original[2:4],'ENROLLMENT_'+side+'_BROKER_PROCESS')
                    N.need(now[4]==original[4],'ENROLLMENT_'+side+'_BROKER_MOUNTS')
                current()
                marker=namespace_absence(original[3]) if original[2] else 'stopped-no-namespace'
                current()
                again=namespace_absence(original[3]) if original[2] else 'stopped-no-namespace'
                N.need(type(marker) is type(again) and (marker[0]==again[0] if type(marker) is tuple else marker==again),'ENROLLMENT_'+side+'_NAMESPACE_CLASS')
                N.need(marker==again,'ENROLLMENT_'+side+'_PROCESS_IDENTITY');current();self.checked()
                return profile
            one(active,active_signed,'ACTIVE');one(retained,retained_signed,'RETAINED');self.checked()
            return dict(state='not-commissioned',active_marker=False,retained_marker=False)
        def enrollment_absent(self,active,retained):
            # Legacy or authenticated NORMAL signed incumbent. Code support is
            # not commissioning evidence; actual namespace absence remains required.
            def observe(proof):
                self.checked();_,rows,_=self.signed(proof)
                for role,row in rows.items():
                    for m in row['Mounts']:
                        dst=m.get('Destination');src=m.get('Source')
                        N.need(B.path_ok(dst),'MOUNT_DESTINATION')
                        N.need(not any(B.overlap(dst,t) for t in B.wanted()),'RESERVED_DESTINATION')
                        if m.get('Type')=='bind':
                            N.need(B.path_ok(src) and not B.overlap(src,B.API_ROOT+'/drone0-vault'),'RESERVED_VAULT_SOURCE')
                            if role=='broker':N.need(not any(B.overlap(src,B.API_ROOT+'/'+n) for n in B.NAMES),'RESERVED_BROKER_SOURCE')
                config=proof['roles']['broker']['config'];x=self.inspect('image',config)
                N.need(x['Id']==config and type(x['Config']['Labels']) is dict,'SIGNED_BROKER_LABEL')
                from normal_builder import normal_incumbent_profile
                profile=normal_incumbent_profile(self,proof)
                broker=rows['broker'];N.need(broker['Id']==proof['roles']['broker']['container_id'] and broker['Image']==config,'BROKER_ID')
                running=broker['State']['Running'];pid=broker['State']['Pid']
                N.need(type(running) is bool and type(pid) is int and (pid>0 if running else pid==0),'BROKER_PID')
                marker=namespace_absence(pid) if running else 'stopped-no-namespace'
                self.checked();return (broker['Id'],config,running,pid,marker,profile)
            import broker_mounts as B
            first=[observe(active),observe(retained)]
            again=[observe(active),observe(retained)]
            N.need(first==again,'ENROLLMENT_READBACK_DRIFT')
            self.checked()
            # False means the exact marker is absent in both proved signed
            # namespaces (or the authenticated stopped slot has none).
            return dict(state='not-commissioned',active_marker=False,retained_marker=False)
    return NormalAuthority()
