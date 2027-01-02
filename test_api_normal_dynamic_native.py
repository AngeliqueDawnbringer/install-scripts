"""Existing hosted API fixture only: actual Docker role effects, synthetic
signature/source and Edge transport. Never invokes installed production code."""
import copy,hashlib,json,os,re,secrets,subprocess,sys,tempfile
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parent
RECOVERY='9d5ec0b37603902043fb3871335926b944118fb3a404c288fcc5efe6527afe8a'
def need(ok):
    if not ok:raise RuntimeError('API_NATIVE_PARTIAL_RECOVERY_HOLD')
def sha(b):return hashlib.sha256(b).hexdigest()
def hosted():
    need(os.environ.get('GITHUB_ACTIONS')=='true' and os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted')
def native():
    hosted()
    from test_api_normal_controller import prepare
    from test_api_normal_dynamic_held import compose
    with prepare() as (root,env),tempfile.TemporaryDirectory() as td:
        pkg=compose(Path(td))
        env.update(GITHUB_ACTIONS='true',RUNNER_ENVIRONMENT='github-hosted',PYTHONPATH=str(pkg)+':'+str(ROOT/'api-normal-dynamic-runtime-held')+':'+env['PYTHONPATH'])
        subprocess.run(['/usr/bin/python3','-B',str(Path(__file__).resolve()),'--fixture'],env=env,cwd=root,check=True,timeout=300)
def fixture():
    hosted()
    import normal_stage_recovery as J,normal_apply as Q,normal_plan as N,first_target as F
    import normal_candidate_context as D,normal_candidate_v5 as V
    import normal_builder as NB
    from test_normal_candidate_v5 import Fixture,mfest
    from capacity_profile import canon
    import time
    import runtime_adapter as L,controller as C,broker_mounts as B,api_route_contract as AC
    from native_normal_lifecycle import NativeJournal,NativeBuilder,Journal,call,inspect,fetch_image,probe,SERVER,HTTP,digest
    need(J.READY is True and sha(Path(J.__file__).read_bytes())==RECOVERY)
    class LostAfterCreate(RuntimeError):pass
    class Host(NativeJournal):
        def __init__(self,root,image):
            Journal.__init__(self,root);self.image=image;self.owned=set();self.prefix='dawn-recovery-fixture-'+secrets.token_hex(8)
            self.selected='green';self.running={'blue':[False,False],'green':[True,True]};self.names={};self.created={};self.interrupt=True
            (root/'decisions').mkdir(mode=0o700)
            for role in AC.JOBS:
                self.model['snapshot'][role]['Mounts']=[m for m in self.model['snapshot'][role]['Mounts'] if m['Destination']!='/socket']
                for slot in ('blue','green'):self.mounts[slot][role]=[m for m in self.mounts[slot][role] if m['Destination']!='/socket']
            for slot in ('blue','green'):
                for role in B.ROLES:(root/slot/role).mkdir(parents=True,mode=0o700)
                proof=copy.deepcopy(self.proofs[slot])
                for role in B.ROLES:
                    cid=self.create(slot,role,None);proof['roles'][role].update(container_id=cid,config=image)
                    if slot=='blue':self.names[role]=cid
                self.proofs[slot]=proof
            s=self.read();s.update(active='green',previous='blue',ids={slot:[image,image] for slot in ('blue','green')});self.cas(self.read(),s)
            # Old inactive singleton exits are real. No duplicate job pair.
            for role in AC.JOBS:
                cid=self.names[role];call('start',cid);call('stop','-t','1',cid);need(inspect(cid)['State']['Status']=='exited')
            for role in B.ROLES:
                cid=self.proofs['green']['roles'][role]['container_id'];call('start',cid)
            for role in HTTP:call('start',self.names[role])
            self.active=copy.deepcopy(self.proofs['green']);self.retained=copy.deepcopy(self.proofs['blue'])
            self.health(self.active)
            self.before=self.read();self.layout=N.normal_mounts(self.model['snapshot'])
            # Existing disposable Docker image ID, exact synthetic signed
            # candidate context only. No real API release or peer transport.
            self.f=Fixture()
            for role in V.ROLES:
                oldref=V.PREFIX+role+'@'+self.f.rows[role];row=self.f.local.pop(oldref);self.f.raw.pop(oldref)
                raw=mfest(image);md='sha256:'+sha(raw);ref=V.PREFIX+role+'@'+md
                row.update(Id=image,RepoDigests=[ref]);self.f.rows[role]=md;self.f.raw[ref]=raw;self.f.local[ref]=row
            self.f.d['images']=[self.f.rows[x] for x in V.ROLES[:3]];self.f.d['runtimes']={x:self.f.rows[x] for x in V.ROLES[3:]};self.f.seal()
            self.f.old={k:self.active[k] for k in ('carrier_ref','carrier_config','payload_sha256','revision')};self.f.old['order']=self.before['order']
            self.candidate=self.f.capture();self.receipt=canon(self.candidate)
            self.target=D.target(self.candidate);self.release=self.target['release']
            self.source_sha=sha(b'fixture own source');self.bound_source=({'source_sha256':self.source_sha},{},None)
            self.packet=dict(mode=N.NORMAL,schema='api-normal-stage-authority-v1',mount_plan_sha256=F.sha(self.layout),initial_state_sha256=F.sha(self.before),target=self.target)
            self.original_intent=dict(schema='api-normal-inactive-stage-v1',slot='blue',control_order=self.release['order'],revision=self.release['revision'],active_proof_sha256=F.sha(self.active),retained=self.retained,mount_plan_sha256=F.sha(self.layout))
            self.record=D.bind(self.candidate,self.before,self.original_intent,self.source_sha,self.f.verify,self.f.now)
            self.intent=dict(self.original_intent,schema='api-normal-inactive-stage-v2',admission=self.record)
            state=copy.deepcopy(self.before);state.update(previous=None,stage_intent=self.intent);need(len(canon(state))<=262144);self.cas(self.before,state)
            self.f.now+=8*86400
            self.f.raw.clear() # no mutable alias or raw registry transport during recovery
            for role in ('public','broker'):
                cid=self.names.pop(role);self.retire(cid);need(call('ps','-a','--no-trunc','-q','--filter','id='+cid)==b'')
        def create(self,slot,role,nonce):
            name=self.prefix+'-'+slot+'-'+role+('-new' if nonce else '-old')
            labels=['--label','net.dawn.fixture='+self.prefix,'--label','net.dawn.slot=api-'+slot]
            if nonce:labels+=['--label',J.LABEL+'='+nonce]
            mounts=[] if role in AC.JOBS else ['--mount','type=bind,src='+str(self.root/slot/role)+',dst=/socket']
            if role=='issuer':mounts+=['--mount','type=bind,src='+str(self.root/'decisions')+',dst=/decisions']
            health=[] if role not in HTTP else ['--health-cmd',"/usr/bin/python3 -c 'import socket;s=socket.socket(socket.AF_UNIX);s.settimeout(1);s.connect(\"/socket/http.sock\");s.close()'",'--health-interval','1s','--health-timeout','2s','--health-retries','2']
            cid=call('create','--pull=never','--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--pids-limit','32','--memory','512m' if role in ('public','broker') else '128m','--restart','no' if role in AC.JOBS else 'unless-stopped','--user',str(os.getuid())+':'+str(os.getgid()),*labels,'--name',name,*mounts,*health,'--entrypoint','/usr/bin/python3',self.image,'-B','-c',SERVER,role).decode().strip()
            need(re.fullmatch('[a-f0-9]{64}',cid));self.owned.add(cid);return cid
        def checked_actual(self,cid):
            need(cid in self.owned);row=inspect(cid);labels=row['Config']['Labels']
            need(row['Image']==self.image and labels['net.dawn.fixture']==self.prefix and row['HostConfig']['NetworkMode']=='none' and row['HostConfig']['PortBindings'] in ({},None) and row['HostConfig']['ReadonlyRootfs'] is True and row['HostConfig']['CapDrop']==['ALL'])
            slot=labels['net.dawn.slot'].removeprefix('api-');role=row['Config']['Cmd'][-1];nonce=labels.get(J.LABEL)
            need(slot in ('blue','green') and role in B.ROLES and row['Name']=='/'+self.prefix+'-'+slot+'-'+role+('-new' if nonce else '-old') and row['Config']['Cmd']==['-B','-c',SERVER,role] and row['Config']['Entrypoint']==['/usr/bin/python3'] and row['Config']['User']==str(os.getuid())+':'+str(os.getgid()))
            return row,slot,role
        def projected(self,kind,cid):
            need(kind=='container');row,slot,role=self.checked_actual(cid)
            # Only fixture namespace/name, app command and user are projected;
            # Docker image, ID, nonce, mounts, caps, state, PID remain actual.
            uid=J.ROLE_UID[role];gid=33 if role in HTTP else uid
            row['Name']='/'+AC.container_name(slot,role);row['Config']['User']=f'{uid}:{gid}';row['Config']['Entrypoint']=[]
            row['Config']['Cmd']=['gunicorn','unix:/socket/http.sock',J.ROLE_APP[role]] if role in HTTP else ['python3','tasks.py',{'observer':'observe','issuer':'issue'}[role]]
            return row
        def retire(self,cid):
            row,slot,role=self.checked_actual(cid);need(slot=='blue')
            if row['State']['Running']:need(role in HTTP);call('stop','-t','1',cid)
            call('rm',cid);self.retired.add(cid)
        def preparation(self,receipt):
            need(receipt==self.receipt)
            candidate=D.validate(self.read()['stage_intent']['admission'],self.before,self.original_intent,self.source_sha,self.f.verify,self.f.now)
            D.reprove(candidate,self.f.inspect,self.f.verify,self.checked,lambda:self.f.now,fresh=False)
            need(D.target(candidate)==self.target);self.builder.dynamic_admission=copy.deepcopy(self.record)
            def guard(expected,*,full=False):
                need(L.raw(self.read())==L.raw(expected) and self.selected=='green' and self.proofs['green']==self.active)
                if full:
                    for role,r in self.active['roles'].items():
                        row,slot,actual=self.checked_actual(r['container_id']);need(slot=='green' and actual==role and row['State']['Running'] is True)
            render={role:([],[]) for role in B.ROLES}
            return self.read(),self.intent,self.before,self.active,self.retained,self.layout,self.target,self.packet,render,{r['container_id'] for r in self.active['roles'].values()},guard
    class Builder(NativeBuilder):
        def __init__(self,ops,target):
            super().__init__(ops,target)
            from types import SimpleNamespace
            self.legacy=SimpleNamespace(options=lambda *a,**k:([],[]));self.dynamic_admission=None
        admitted_dynamic=NB.NormalBuilder.admitted_dynamic
        def signed(self,proof,**kw):
            if proof['slot']=='blue':need(kw.get('fresh') is not True)
            return super().signed(proof,**kw)
        def exact_normal_options(self,*a):return [],[]
        def docker(self,*args,**kw):
            o=self.ops
            if args[0]=='ps':
                need(args[:5]==('ps','-a','--no-trunc','-q','--filter'))
                f=args[-1]
                if f.startswith('id='):need(f[3:] in o.owned);return call(*args)
                role=next(r for r in B.ROLES if f=='name=^/'+AC.container_name('blue',r)+'$')
                # Exact random fixture name only: no production container name queried.
                ids=[]
                for suffix in ('-old','-new'):
                    ids+=call('ps','-a','--no-trunc','-q','--filter','name=^/'+o.prefix+'-blue-'+role+suffix+'$').decode().splitlines()
                need(len(ids)<=1 and all(cid in o.owned for cid in ids));return (ids[0]+'\n').encode() if ids else b''
            if args[0] in ('stop','rm','start'):
                cid=args[-1];row,slot,role=o.checked_actual(cid);need(slot=='blue')
                result=call(*args)
                if args[0]=='rm':o.retired.add(cid)
                return result
            need(args[0]=='create' and '--pull=never' in args)
            role=next(r for r in B.ROLES if AC.container_name('blue',r)==args[args.index('--name')+1])
            nonce=next(x.split('=',1)[1] for x in args if x.startswith(J.LABEL+'='))
            need(re.fullmatch('[a-f0-9]{64}',nonce) and args[-1]==o.image and role not in o.created)
            cid=o.create('blue',role,nonce);o.created[role]=cid
            if o.interrupt:o.interrupt=False;raise LostAfterCreate()
            return cid.encode()
        def signed_proof(self,slot,release,created):
            need(slot=='blue' and created==self.ops.created)
            p=copy.deepcopy(self.ops.retained);p.update({k:release[k] for k in ('revision','carrier_ref','carrier_config','payload_sha256')})
            for role,x in p['roles'].items():x.update(container_id=created[role],config=self.ops.image,manifest=release['broker_manifest' if role=='broker' else 'api_manifest'])
            self.ops.proofs[slot]=p;return copy.deepcopy(p)
    with tempfile.TemporaryDirectory(prefix='dawn-native-partial-recovery-') as td:
        root=Path(td);image=fetch_image();ops=None;request=root/'route-handoff.json';state=root/'state.json'
        def read(p,cap=262144):
            value=Path(p).read_bytes();need(len(value)<=cap);return value
        try:
            with patch.object(B,'API_ROOT',str(root)),patch.object(L,'ROOT',root),patch.object(L,'STATE',state),patch.object(L,'REQUEST',request),patch.object(L,'read',side_effect=read),patch.object(L,'dircheck',side_effect=lambda p:need(p==root)),patch.object(C,'REQUEST',str(request)):
                ops=Host.__new__(Host);ops.owned=set();Host.__init__(ops,root,image);ops.builder=Builder(ops,ops.target)
                from types import SimpleNamespace
                def signed(proof,**kw):
                    _,rows,jobs=ops.builder.signed(proof,**kw)
                    return ({'run':ops.before['order'][0],'attempt':ops.before['order'][1]} if proof['slot']=='green' else {'run':ops.release['order'][0],'attempt':ops.release['order'][1]},rows,jobs)
                ops.authority=SimpleNamespace(inspect=lambda kind,ref:ops.f.inspect(kind,ref) if kind=='image' else ops.projected(kind,ref),signed=signed)
                def absence(pid):
                    ids=[cid for cid in ops.owned if call('ps','-a','--no-trunc','-q','--filter','id='+cid) and inspect(cid)['State']['Pid']==pid]
                    need(len(ids)==1);call('exec',ids[0],'/usr/bin/python3','-B','-c',"import os; assert not os.path.lexists('/drone-enroll/public/drone0-capability-ready-v1.json') and not os.path.lexists('/drone-vault')");need(inspect(ids[0])['State']['Pid']==pid)
                def capacity(profile,role,row):
                    h=row['HostConfig'];return h['Memory']==(512 if role in ('public','broker') else 128)*1024*1024 and h['PidsLimit']==32 and h['NetworkMode']=='none' and h['ReadonlyRootfs'] is True
                with patch.object(J,'_prepare',side_effect=lambda o,r:o.preparation(r)),patch.object(J.A,'namespace_absence',side_effect=absence),patch.object(J.P,'verify_created',side_effect=capacity):
                    try:J.converge(ops,ops.receipt)
                    except LostAfterCreate:pass
                    else:raise RuntimeError('RECOVERY_EXPECTED_POST_CREATE_INTERRUPTION')
                    s=ops.read();j=J.journal(s,ops.intent);need(len(ops.created)==1);role,cid=next(iter(ops.created.items()))
                    need(j['roles'][role]['phase']=='create-intent' and j['roles'][role]['new_id'] is None and inspect(cid)['Config']['Labels'][J.LABEL]==j['nonce'])
                    ops.fail='before-commit'
                    try:J.converge(ops,ops.receipt)
                    except RuntimeError as err:need(str(err)=='injected commit failure')
                    else:raise RuntimeError('RECOVERY_EXPECTED_ROUTE_FAILURE')
                    need(ops.created[role]==cid and len(ops.created)==7 and ops.selected=='green')
                    pending=ops.read();q=pending['route_handoff'];need(pending[J.HANDOFF]['phase']=='started')
                    need(pending[J.HANDOFF]['schema']=='api-normal-stage-recovery-handoff-v2' and pending[J.HANDOFF]['admission']==ops.record and len(canon(pending))<=262144)
                    with patch.object(J,'verify_key',side_effect=lambda key,b,s:ops.f.verify(b,s)),patch.object(J.time,'time',side_effect=lambda:ops.f.now):
                        result=J.resume_handoff(ops,ops.receipt)
                    need(result['active']=='green' and result['hold'] is True and J.HANDOFF not in result and not request.exists())
                    ops.refresh_jobs();need(ops.running=={'blue':[False,False],'green':[True,True]});ops.health(ops.active)
                    for role,row in ops.retained['roles'].items():need(call('ps','-a','--no-trunc','-q','--filter','id='+row['container_id'])==b'')
                    for role,cid in ops.created.items():need(ops.checked_actual(cid)[0]['Config']['Labels'][J.LABEL]==j['nonce'])
                    print('API_NORMAL_DYNAMIC_RECOVERY_NATIVE two missing inactive roles; real exact Docker removal/create/nonce restart and persisted v2 admission, historical immutable reproof with no alias, typed simulated Edge rollback; Green roles retained PASS')
        finally:
            if ops is not None:ops.cleanup()
if __name__=='__main__':
    need(sys.argv[1:]==['--fixture']);fixture()
