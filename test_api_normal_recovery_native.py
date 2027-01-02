"""Existing hosted API fixture only: actual Docker role effects, synthetic
signature/source and Edge transport. Never invokes installed production code."""
import copy,hashlib,json,os,re,secrets,subprocess,sys,tempfile
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parent
INNER='250048301473c7accf8544336d6c491c0490602e23da6bff2585568052f45de8'
RECOVERY='a52abecff5da78fad75eb0277e61f2492c1a9c9b6ef3ce5e5210d8e44f7e3ede'
def need(ok):
    if not ok:raise RuntimeError('API_NATIVE_PARTIAL_RECOVERY_HOLD')
def sha(b):return hashlib.sha256(b).hexdigest()
def hosted():
    need(os.environ.get('GITHUB_ACTIONS')=='true' and os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted')
def native():
    hosted()
    from test_api_normal_controller import prepare
    with prepare() as (root,env),tempfile.TemporaryDirectory() as td:
        script=Path(td)/'extract.sh';raw=(ROOT/'install-app-route.sh').read_text()
        need(raw.endswith('main "$@"\n'))
        script.write_text(raw.rsplit('main "$@"\n',1)[0]+'unpack_api_normal_successor "$1"\n')
        subprocess.run(['/bin/bash',str(script),str(root)],env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},capture_output=True,check=True,timeout=30)
        pkg=root/'normal-successor/normal-controller-v2'
        manifest=(pkg/'SHA256SUMS').read_bytes();need(sha(manifest)==INNER)
        pins={}
        for line in manifest.decode('ascii').splitlines():
            pin,name=line.split('  ',1);need(re.fullmatch('[a-f0-9]{64}',pin) and re.fullmatch('[A-Za-z0-9_-]+[.](?:py|json)',name) and name not in pins);pins[name]=pin
        need(set(pins)|{'SHA256SUMS'}=={p.name for p in pkg.iterdir()} and all(sha((pkg/n).read_bytes())==v for n,v in pins.items()) and pins['normal_stage_recovery.py']==RECOVERY)
        env.update(GITHUB_ACTIONS='true',RUNNER_ENVIRONMENT='github-hosted',PYTHONPATH=str(pkg)+':'+env['PYTHONPATH'])
        subprocess.run(['/usr/bin/python3','-B',str(Path(__file__).resolve()),'--fixture'],env=env,cwd=root,check=True,timeout=300)
def fixture():
    hosted()
    import normal_stage_recovery as J,normal_apply as Q,normal_plan as N,first_target as F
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
            self.release=dict(order=[2,1],revision='c'*64,version='v2',api_config=image,broker_config=image)
            self.target=dict(release=self.release,profile={})
            self.packet=dict(mode=N.NORMAL,schema='api-normal-stage-authority-v1',mount_plan_sha256=F.sha(self.layout),initial_state_sha256=F.sha(self.before),target=self.target)
            self.intent=dict(schema='api-normal-inactive-stage-v1',slot='blue',control_order=[2,1],revision=self.release['revision'],active_proof_sha256=F.sha(self.active),retained=self.retained,mount_plan_sha256=F.sha(self.layout))
            state=copy.deepcopy(self.before);state.update(previous=None,stage_intent=self.intent);self.cas(self.before,state)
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
            self.legacy=SimpleNamespace(options=lambda *a,**k:([],[]))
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
            p=copy.deepcopy(self.ops.retained);p.update(revision='c'*64,carrier_ref='ghcr.io/angeliquedawnbringer/dawn-api-release@'+digest('c'),carrier_config=digest('c'),payload_sha256='c'*64)
            for role,x in p['roles'].items():x.update(container_id=created[role],config=self.ops.image,manifest=digest('c'))
            self.ops.proofs[slot]=p;return copy.deepcopy(p)
    with tempfile.TemporaryDirectory(prefix='dawn-native-partial-recovery-') as td:
        root=Path(td);image=fetch_image();ops=None;request=root/'route-handoff.json';state=root/'state.json'
        try:
            with patch.object(B,'API_ROOT',str(root)),patch.object(L,'ROOT',root),patch.object(L,'STATE',state),patch.object(L,'REQUEST',request),patch.object(L,'read',side_effect=lambda p,*a:Path(p).read_bytes()),patch.object(L,'dircheck',side_effect=lambda p:need(p==root)),patch.object(C,'REQUEST',str(request)):
                ops=Host.__new__(Host);ops.owned=set();Host.__init__(ops,root,image);ops.builder=Builder(ops,ops.target)
                from types import SimpleNamespace
                ops.authority=SimpleNamespace(inspect=ops.projected)
                def absence(pid):
                    ids=[cid for cid in ops.owned if call('ps','-a','--no-trunc','-q','--filter','id='+cid) and inspect(cid)['State']['Pid']==pid]
                    need(len(ids)==1);call('exec',ids[0],'/usr/bin/python3','-B','-c',"import os; assert not os.path.lexists('/drone-enroll/public/drone0-capability-ready-v1.json') and not os.path.lexists('/drone-vault')");need(inspect(ids[0])['State']['Pid']==pid)
                def capacity(profile,role,row):
                    h=row['HostConfig'];return h['Memory']==(512 if role in ('public','broker') else 128)*1024*1024 and h['PidsLimit']==32 and h['NetworkMode']=='none' and h['ReadonlyRootfs'] is True
                with patch.object(J,'_prepare',side_effect=lambda o,r:o.preparation(r)),patch.object(J.A,'namespace_absence',side_effect=absence),patch.object(J.P,'verify_created',side_effect=capacity):
                    try:J.converge(ops,b'fixture')
                    except LostAfterCreate:pass
                    else:raise RuntimeError('RECOVERY_EXPECTED_POST_CREATE_INTERRUPTION')
                    s=ops.read();j=J.journal(s,ops.intent);need(len(ops.created)==1);role,cid=next(iter(ops.created.items()))
                    need(j['roles'][role]['phase']=='create-intent' and j['roles'][role]['new_id'] is None and inspect(cid)['Config']['Labels'][J.LABEL]==j['nonce'])
                    ops.fail='before-commit'
                    try:J.converge(ops,b'fixture')
                    except RuntimeError as err:need(str(err)=='injected commit failure')
                    else:raise RuntimeError('RECOVERY_EXPECTED_ROUTE_FAILURE')
                    need(ops.created[role]==cid and len(ops.created)==7 and ops.selected=='green')
                    pending=ops.read();q=pending['route_handoff'];need(pending[J.HANDOFF]['phase']=='started')
                    result=C.recover(ops,((1,1),(2,1)));result=J.finish_recovery_handoff(ops,result,q)
                    need(result['active']=='green' and result['hold'] is True and J.HANDOFF not in result and not request.exists())
                    ops.refresh_jobs();need(ops.running=={'blue':[False,False],'green':[True,True]});ops.health(ops.active)
                    for role,row in ops.retained['roles'].items():need(call('ps','-a','--no-trunc','-q','--filter','id='+row['container_id'])==b'')
                    for role,cid in ops.created.items():need(ops.checked_actual(cid)[0]['Config']['Labels'][J.LABEL]==j['nonce'])
                    print('API_NORMAL_RECOVERY_NATIVE two missing inactive roles; real exact Docker removal/create/nonce restart and typed simulated Edge rollback; Green roles retained PASS')
        finally:
            if ops is not None:ops.cleanup()
if __name__=='__main__':
    need(sys.argv[1:]==['--fixture']);fixture()
