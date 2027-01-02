"""Held normal-only read authority. No owner pin, custody or mutation methods."""
import hashlib
import os,stat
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

def build_authority(incumbent_module,fence,runner):
    # Reuse exact already-authenticated module's shared read methods only.
    # No inherited __init__, owner-pin field, private methods or broad adapter.
    common=incumbent_module.Authority
    class NormalAuthority:
        checked=common.checked
        docker=common.docker
        inspect=common.inspect
        signed=common.signed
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
