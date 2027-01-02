"""Actual recovery engine + durable fixture journal, synthetic Docker effects.
No real daemon, host/source or network actions; original typed lifecycle fixture reused.
"""
import base64,copy,hashlib,io,json,os,subprocess,tempfile,time,types,unittest
from pathlib import Path
from unittest.mock import patch
from test_normal_lifecycle import Journal,Builder
from test_normal_plan import fixture,digest
import normal_stage_recovery as J,normal_apply as Q,normal_plan as N,first_target as F
import runtime_adapter as L,controller as C,api_route_contract as AC,broker_mounts as B
class Crash(RuntimeError):pass
class Host(Journal):
 def __init__(self,root):
    super().__init__(root)
    # Exact current case is active green, inactive blue. Five old inactive
    # roles retained, public and broker missing, no target IDs.
    self.model=fixture()
    a,b=self.model['active'],self.model['retained'];a['slot']='green';b['slot']='blue'
    self.model['state'].update(active='green',previous='blue',ids={'green':[digest('a'),digest('a')],'blue':[digest('b'),digest('b')]},versions={'green':'v1','blue':'v0'})
    self.proofs={'green':a,'blue':b};self.selected='green';self.running={'green':[True,True],'blue':[False,False]}
    layout=self.model['snapshot']
    # Real singleton processes have no HTTP socket.
    for role in AC.JOBS:layout[role]['Mounts']=[m for m in layout[role]['Mounts'] if m['Destination']!='/socket']
    self.mounts={}
    for slot in ('blue','green'):
      self.mounts[slot]={}
      for r,v in layout.items():
       rows=copy.deepcopy(v['Mounts'])
       for m in rows:
        if m['Destination']=='/socket':m['Source']=B.API_ROOT+'/'+slot+'/'+r
       self.mounts[slot][r]=rows
    self.before=copy.deepcopy(self.model['state']);self.layout=layout;self.active=a;self.retained=b
    self.release=dict(order=[2,1],revision='c'*64,version='v2',api_config=digest('c'),broker_config=digest('c'))
    self.target=dict(release=self.release,profile={})
    self.packet=dict(mode=N.NORMAL,schema='api-normal-stage-authority-v1',mount_plan_sha256=F.sha(layout),initial_state_sha256=F.sha(self.before),target=self.target)
    self.intent=dict(schema='api-normal-inactive-stage-v1',slot='blue',control_order=[2,1],revision='c'*64,active_proof_sha256=F.sha(a),retained=b,mount_plan_sha256=F.sha(layout))
    state=copy.deepcopy(self.before);state['previous']=None;state['stage_intent']=self.intent;(root/'state.json').write_bytes(L.raw(state))
    self.rows={};self.names={};self.count=0;self.crash_at=None;self.crash_kind=None;self.active_before=copy.deepcopy(self.proofs['green'])
    self.builder=RecoveryBuilder(self,self.target)
    self.authority=types.SimpleNamespace(inspect=lambda kind,cid:self.rows[cid])
    for role,row in b['roles'].items():
      if role in ('public','broker'):continue
      cid=row['container_id'];self.names[role]=cid
      self.rows[cid]=self.row(role,cid,row['config'],None,role in AC.HTTP,False)
 def row(self,role,cid,config,nonce,running,new):
    uid=J.ROLE_UID[role];gid=33 if role in AC.HTTP else uid
    cmd=['gunicorn','unix:/socket/http.sock',J.ROLE_APP[role]] if role in AC.HTTP else ['python3','tasks.py',{'observer':'observe','issuer':'issue'}[role]]
    labels={'net.dawn.slot':'api-blue'}
    if nonce:labels[J.LABEL]=nonce
    return dict(Id=cid,Image=config,Name='/'+AC.container_name('blue',role),Config=dict(User=f'{uid}:{gid}',Entrypoint=[],Cmd=cmd,Labels=labels),HostConfig=dict(ReadonlyRootfs=True,CapDrop=['ALL'],SecurityOpt=['no-new-privileges'],RestartPolicy={'Name':'no' if role in AC.JOBS else 'unless-stopped'}),Mounts=copy.deepcopy(self.mounts['blue'][role]),State=dict(Running=running,Pid=100 if running else 0,Restarting=False,Status='running' if running else 'created' if new else 'exited',Health={'Status':'healthy'} if role in AC.HTTP else {}))
 def tick(self,kind):
    self.count+=1
    if self.crash_at==self.count:self.crash_at=None;self.crash_kind=kind;raise Crash(kind)
 def cas(self,old,new):
    super().cas(old,new);self.tick('CAS')
 def prep(self,receipt):
    state=self.read();before=self.before
    def guard(expected,*,full=False):
      assert self.read()==expected and self.selected=='green' and self.proofs['green']==self.active_before and self.running['green']==[True,True]
    render={r:(['x'],['y']) for r in B.ROLES}
    return state,self.intent,before,self.active,self.retained,self.layout,self.target,self.packet,render,{r['container_id'] for r in self.active['roles'].values()},guard
class RecoveryBuilder(Builder):
 def __init__(self,ops,target):
    super().__init__(ops,target);self.legacy=types.SimpleNamespace(options=lambda *a,**k:(['x'],['y']))
 def exact_normal_options(self,*a):return (['x'],['y'])
 def docker(self,*args,**kw):
    o=self.ops
    if args[0]=='ps':
      f=args[-1]
      if f.startswith('id='):cid=f[3:];return (cid+'\n').encode() if cid in o.rows else b''
      matches=[cid for role,cid in o.names.items() if f=='name=^/'+AC.container_name('blue',role)+'$'];assert len(matches)<=1
      return (matches[0]+'\n').encode() if matches else b''
    if args[0]=='stop':
      cid=args[-1];assert cid in o.names.values() and cid not in {x['container_id'] for x in o.active['roles'].values()}
      o.rows[cid]['State'].update(Running=False,Pid=0,Status='exited');o.tick('stop');return b''
    if args[0]=='rm':
      cid=args[-1];role=next(r for r,x in o.names.items() if x==cid);assert o.rows[cid]['State']['Running'] is False
      del o.rows[cid];del o.names[role];o.retired.add(cid);o.tick('rm');return b''
    if args[0]=='create':
      name=args[args.index('--name')+1];role=next(r for r in B.ROLES if AC.container_name('blue',r)==name);assert role not in o.names;nonce=next(x.split('=',1)[1] for x in args if x.startswith(J.LABEL+'='))
      cid=format(100+list(B.ROLES).index(role),'064x');o.names[role]=cid;o.rows[cid]=o.row(role,cid,digest('c'),nonce,False,True);o.tick('create');return cid.encode()
    if args[0]=='start':
      cid=args[-1];assert cid in o.names.values() and o.rows[cid]['State']['Status']=='created';o.rows[cid]['State'].update(Running=True,Pid=100,Status='running');o.tick('start');return b''
    raise AssertionError(args)
 def signed_proof(self,slot,release,created):
    self.ops.proofs[slot]=dict(slot=slot,revision='c'*64,carrier_ref='ghcr.io/angeliquedawnbringer/dawn-api-release@'+digest('c'),carrier_config=digest('c'),payload_sha256='c'*64,roles={r:dict(container_id=cid,config=digest('c'),manifest=digest('c')) for r,cid in created.items()})
    return copy.deepcopy(self.ops.proofs[slot])
 def signed(self,proof,**kw):
    if proof['slot']=='blue':
      rows={r:self.ops.rows[x['container_id']] for r,x in proof['roles'].items()};return {},rows,tuple(self.ops.running['blue'])
    return super().signed(proof,**kw)
class Tests(unittest.TestCase):
 def run_case(self,crash=None,foreign=False,observe=False,ordinary=False,disabled=False):
    with tempfile.TemporaryDirectory() as td:
      root=Path(td);ops=Host(root);request=root/'route-handoff.json';state=root/'state.json'
      if ordinary:
       for role in ('public','broker'):
        cid=ops.retained['roles'][role]['container_id'];ops.names[role]=cid;ops.rows[cid]=ops.row(role,cid,digest('b'),None,True,False)
       state.write_bytes(L.raw(ops.before));ops.retained['slot']='blue'
       ops.health=lambda proof:self.assertEqual(proof['slot'],'green')
       ops.builder.a.health=ops.health;ops.builder.create_stopped=lambda *a:(_ for _ in ()).throw(AssertionError('old direct path'))
      def read(p,cap=262144):return Path(p).read_bytes()
      def parent(p):assert p==root
      def tail(packet,ops,builder,controller,profile_verify,before,old,retained,target,release,intent,created,*,layout,progress,recovery):
       # Exact entry into actual shared handoff is separately executed by
       # the original typed lifecycle fixture. No fake live completion.
       self.assertIs(recovery,True);self.assertEqual(created,ops.names);self.assertEqual(ops.running['green'],[True,True]);self.assertEqual(ops.selected,'green')
       self.assertTrue(all(ops.rows[created[r]]['State']['Running'] for r in AC.HTTP));self.assertTrue(all(not ops.rows[created[r]]['State']['Running'] for r in AC.JOBS));return {'fixture_staged':True}
      with patch.object(L,'ROOT',root),patch.object(L,'STATE',state),patch.object(L,'REQUEST',request),patch.object(L,'read',side_effect=read),patch.object(L,'dircheck',side_effect=parent),patch.object(C,'REQUEST',str(request)),patch.object(J,'READY',True),patch.object(J,'_prepare',side_effect=lambda o,r,*a:ops.prep(r)),patch.object(J.P,'verify_created',return_value=True),patch.object(J.A,'namespace_absence',return_value=None),patch.object(Q,'finish_stage_after_http',side_effect=tail):
       if foreign:
        role='intake';cid='e'*64;ops.names[role]=cid;ops.rows[cid]=ops.row(role,cid,digest('b'),None,True,False)
        with self.assertRaises(RuntimeError):J.converge(ops,b'fixture')
        self.assertNotIn('stage_recovery',ops.read());self.assertEqual(ops.count,0);return 0
       if observe:
        ops.target['receipt_sha256']='a'*64;out=J.observe_partial_intent(ops,b'fixture');self.assertEqual(out['roles']['public'],'absent');self.assertEqual(out['roles']['broker'],'absent');self.assertEqual(ops.count,0);return 0
       if disabled:
        with patch.object(J,'READY',False),self.assertRaisesRegex(RuntimeError,'APPLY_NOT_COMMISSIONED'):Q.stage_and_promote(ops.packet,ops,ops.builder,C,lambda *a:True,receipt=b'fixture')
        self.assertEqual(ops.count,0);self.assertNotIn('stage_intent',ops.read());return 0
       ops.crash_at=crash
       try:
        if ordinary:result=Q.stage_and_promote(ops.packet,ops,ops.builder,C,lambda *a:True,receipt=b'fixture')
        else:result=J.converge(ops,b'fixture')
       except Crash:
        self.assertIn('stage_intent',ops.read());self.assertEqual(ops.selected,'green');self.assertEqual(ops.running['green'],[True,True]);result=J.converge(ops,b'fixture')
       self.assertEqual(result,{'fixture_staged':True})
       j=J.journal(ops.read(),ops.intent);self.assertEqual(j['phase'],'start-http');self.assertTrue(all(x['phase']=='created' for x in j['roles'].values()))
       return ops.count
 def test_partial_two_missing_and_every_effect_or_cas_interruption(self):
    n=self.run_case();self.assertGreater(n,25)
    for i in range(1,n+1):
     with self.subTest(interruption=i):self.run_case(i)
 def test_actual_readonly_prepare_and_successor_guard_not_runtime_authority(self):
    import normal_receive as R,normal_builder as NB
    with tempfile.TemporaryDirectory() as td:
      root=Path(td);ops=Host(root);request=root/'route-handoff.json';state=root/'state.json'
      active=ops.active;layout=ops.layout
      rows={r:dict(Id=x['container_id'],Image=x['config'],Mounts=ops.mounts['green'][r],State=dict(Running=True,Pid=100)) for r,x in active['roles'].items()}
      images={r:{'Config':{'Labels':{}}} for r in active['roles']}
      ops.authority.signed_observation=lambda proof:({'run':1,'attempt':1},rows,(True,True),images)
      ops.authority.broker_snapshot=lambda:copy.deepcopy(layout);ops.builder._named=lambda slot:{r:x['container_id'] for r,x in active['roles'].items()} if slot=='green' else ops.names
      ops.builder.retained=lambda *a,**kw:copy.deepcopy(active);ops.builder.verify_active=lambda p:True
      ops.builder.legacy.snapshot=lambda:copy.deepcopy(layout)
      edge='fixture edge';source=dict(manifest_sha256=F.EDGE_MANIFEST,marker_sha256='a'*64,water_sha256='b'*64)
      ops.base=types.SimpleNamespace(pair_identity=lambda pair,raw:raw(pair),source_proof=lambda value:source)
      ops.fresh=types.SimpleNamespace(fresh_edge_identity=lambda adapter:edge,PACKAGE='c'*64)
      pairid=R.normal_pair_identity(ops.base,L,ops.pair())
      target=ops.target|{'receipt_sha256':'d'*64}
      packet=dict(schema='api-normal-stage-authority-v1',mode=N.NORMAL,target=target,mount_plan_sha256=F.sha(layout),initial_state_sha256=F.sha(ops.before),source=dict(**source,pair_sha256=hashlib.sha256(pairid).hexdigest(),package_sha256=ops.fresh.PACKAGE),activation_authorized=False,publication_authorized=False,source_controller_applied=False)
      obj={'initial_state_sha256':F.sha(ops.before),'initial_packet_sha256':F.sha(packet)};binding=(obj,{'fixture':'exact'},edge);ops.bound_source=binding
      guards=[];calls=[]
      ops.committed=lambda:binding[:2]
      def strict_packet(p):calls.append(p);return p==packet
      ops.verify_normal_committed_source=strict_packet
      with patch.object(L,'ROOT',root),patch.object(L,'STATE',state),patch.object(L,'REQUEST',request),patch.object(L,'read',side_effect=lambda p,*a:Path(p).read_bytes()),patch.object(L,'dircheck',side_effect=lambda p:None),patch.object(C,'REQUEST',str(request)),patch.object(J.T,'resolve',return_value=target),patch.object(J,'signed_retained',return_value=({},{})),patch.object(J.NB,'no_enrollment',return_value=True),patch.object(J.P,'verify_created',return_value=True):
       out=J.observe_partial_intent(ops,b'fixture');self.assertEqual(out['roles']['public'],'absent');self.assertEqual(calls,[packet]);self.assertEqual(ops.count,0)
       # Runtime committed cannot be faked by successor path. Its separate
       # read-only helper rechecks authenticated original packet and guards.
       ops.committed=lambda:(_ for _ in ()).throw(RuntimeError('old source replaced'))
       with self.assertRaises(RuntimeError):J.observe_partial_intent(ops,b'fixture')
       out2=J.observe_partial_intent_for_successor(ops,b'fixture',binding,lambda:guards.append(True));self.assertEqual(out2,out);self.assertGreater(len(guards),3);self.assertEqual(ops.count,0)
       with self.assertRaises(RuntimeError):J.observe_partial_intent_for_successor(ops,b'fixture',binding,lambda:(_ for _ in ()).throw(RuntimeError('custody lost')))
       self.assertEqual(ops.count,0)
 def test_actual_retained_carrier_signature_and_partial_image_proof(self):
    # The exact authenticated archived 057.1 payload is reused as fixture
    # historical retained evidence; no claim it is the actual old live 035.1.
    receipt=json.loads((Path(__file__).resolve().parents[1]/'candidate/normal-controller-v1/normal-target-receipt.json').read_bytes())
    role=receipt['roles'];carrier=receipt['carrier'];body=base64.b64decode(receipt['release_payload']);slot='blue'
    proof=dict(slot=slot,revision=receipt['revision'],carrier_ref=carrier['name']+'@'+carrier['digest'],carrier_config=carrier['config_id'],payload_sha256=hashlib.sha256(body).hexdigest(),roles={r:dict(manifest=role[int(r=='broker')]['digest'],config=role[int(r=='broker')]['config_id'],container_id=format(i+10,'064x')) for i,r in enumerate(B.ROLES)})
    prior=dict(ids={slot:[role[0]['config_id'],role[1]['config_id']]},versions={slot:receipt['version']},order=[receipt['run']+1,1])
    c=dict(Id=carrier['config_id'],RepoDigests=[proof['carrier_ref']],Config=dict(Labels={'net.dawn.release':receipt['release_payload'],'net.dawn.signature':receipt['release_signature']}))
    image=dict(Id=role[0]['config_id'],RepoDigests=[x['name']+'@'+x['digest'] for x in role[:2]],Config=dict(Labels={'org.opencontainers.image.revision':receipt['revision'],'org.opencontainers.image.source':'https://github.com/AngeliqueDawnbringer/dawnbringer-api'}))
    self.assertEqual(role[0]['config_id'],role[1]['config_id'])
    def inspect(kind,cid):self.assertEqual(kind,'image');return c if cid==proof['carrier_ref'] else image
    ops=types.SimpleNamespace(authority=types.SimpleNamespace(inspect=inspect),checked=lambda:None)
    def verify(key,b,sig):
     self.assertEqual(key,J.API_POLICY['key'])
     with tempfile.TemporaryDirectory() as td:
      root=Path(td);der=base64.b64decode(receipt['signer_public_der']);self.assertEqual(hashlib.sha256(der).hexdigest(),J.T.KEY_DER_SHA);(root/'key').write_bytes(der);(root/'body').write_bytes(b);(root/'sig').write_bytes(sig)
      x=subprocess.run(['/usr/bin/openssl','pkeyutl','-verify','-rawin','-pubin','-keyform','DER','-inkey',str(root/'key'),'-in',str(root/'body'),'-sigfile',str(root/'sig')],capture_output=True,timeout=10)
      return x.returncode==0
    with patch.object(J,'verify_key',side_effect=verify),patch.object(J.time,'time',return_value=receipt['observed_at']):
     doc,images=J.signed_retained(ops,proof,prior);self.assertEqual(doc['version'],receipt['version']);self.assertEqual(set(images),set(B.ROLES))
     c['Config']['Labels']['net.dawn.signature']=base64.b64encode(b'0'*64).decode()
     with self.assertRaisesRegex(RuntimeError,'RECOVERY_OLD_SIGNATURE'):J.signed_retained(ops,proof,prior)
     c['Config']['Labels']['net.dawn.signature']=receipt['release_signature'];image['RepoDigests']=[]
     with self.assertRaises((RuntimeError,ValueError)):J.signed_retained(ops,proof,prior)
 def test_foreign_role_before_claim_holds(self):self.run_case(foreign=True)
 def test_readonly_successor_proof_partial_no_mutation(self):self.run_case(observe=True)
 def run_handoff(self,interruption=None,invalid_ready=None):
    with tempfile.TemporaryDirectory() as td:
      root=Path(td);ops=Host(root);request=root/'route-handoff.json';state=root/'state.json'
      active=ops.active;new=copy.deepcopy(ops.retained);new.update(revision='c'*64,carrier_ref='ghcr.io/angeliquedawnbringer/dawn-api-release@'+digest('c'),carrier_config=digest('c'),payload_sha256='c'*64)
      for role,r in new['roles'].items():r.update(config=digest('c'),manifest=digest('c'),container_id=format(100+list(B.ROLES).index(role),'064x'))
      ops.proofs['blue']=new;ops.rows={};ops.names={}
      for role,r in new['roles'].items():ops.names[role]=r['container_id'];ops.rows[r['container_id']]=ops.row(role,r['container_id'],r['config'],'d'*64,role in AC.HTTP,True)
      q=dict(schema='dawn-edge-route-request-v1',app='api',nonce='e'*64,old=active,new=new,rollback=False)
      orders=((1,1),(2,1));staged=copy.deepcopy(ops.before);staged.update(previous=None,hold=True,order=[2,1]);staged['ids']['blue']=[digest('c'),digest('c')];staged['versions']['blue']='v2';staged[J.HANDOFF]=J.handoff_marker(q,orders,'d'*64);state.write_bytes(L.raw(staged))
      if invalid_ready is not None:
       if invalid_ready=='absent':staged.pop('hold')
       elif invalid_ready=='false':staged['hold']=False
       elif invalid_ready=='pending':staged['pending']='blue'
       elif invalid_ready=='handoff':staged['route_handoff']=q
       elif invalid_ready=='selected':staged['active']='blue'
       else:raise AssertionError(invalid_ready)
       state.write_bytes(L.raw(staged))
       with self.assertRaises(RuntimeError):J.handoff_scope(staged)
       self.assertEqual(ops.count,0);self.assertEqual(ops.effects,[]);return 0
      v={k:new[k] for k in ('carrier_ref','carrier_config','payload_sha256','revision')};v.update(order=[2,1],api_manifest=digest('c'),api_config=digest('c'),broker_manifest=digest('c'),broker_config=digest('c'))
      ops.authority=types.SimpleNamespace(signed=lambda p:({'run':2 if p==new else 1,'attempt':1},{},()))
      oldcall=ops.call;oldjob=ops.job;oldfinish=ops.finish_request
      def call(action,request):
       result=oldcall(action,request)
       if action!='status':ops.tick('route-'+action)
       return result
      def job(*args):oldjob(*args);ops.tick('singleton')
      def finish(*args):oldfinish(*args);ops.tick('request-unlink')
      ops.call=call;ops.job=job;ops.finish_request=finish
      ops.crash_at=interruption
      with patch.object(L,'ROOT',root),patch.object(L,'STATE',state),patch.object(L,'REQUEST',request),patch.object(L,'read',side_effect=lambda p,*a:Path(p).read_bytes()),patch.object(L,'dircheck',side_effect=lambda p:None),patch.object(C,'REQUEST',str(request)),patch.object(J.T,'evidence',return_value=({}, {}, v)),patch.object(J.T,'strict',return_value={'observed_at':1}):
       try:result=J.resume_handoff(ops,b'fixture')
       except Crash:
        if J.HANDOFF in ops.read():result=J.resume_handoff(ops,b'fixture')
        else:result=ops.read()
       self.assertNotIn(J.HANDOFF,result);self.assertNotIn('route_handoff',result);self.assertFalse(request.exists());ops.assert_no_duplicate()
       if result['active']=='blue':self.assertFalse(result['hold']);self.assertEqual(ops.running['blue'],[True,True])
       else:self.assertTrue(result['hold']);self.assertEqual(ops.running['green'],[True,True])
       return ops.count
 def test_handoff_ready_pending_and_terminal_crash_boundaries(self):
    n=self.run_handoff();self.assertGreater(n,10)
    for i in range(1,n+1):
     with self.subTest(interruption=i):self.run_handoff(i)
 def test_ready_marker_requires_literal_hold_and_no_pending(self):
    for value in ('absent','false','pending','handoff','selected'):
     with self.subTest(value=value):self.run_handoff(invalid_ready=value)
 def test_disabled_ordinary_no_intent_or_effect(self):self.run_case(ordinary=True,disabled=True)
 def test_ordinary_entry_same_journal_every_effect_or_cas_interruption(self):
    n=self.run_case(ordinary=True);self.assertGreater(n,25)
    for i in range(1,n+1):
     with self.subTest(interruption=i):self.run_case(i,ordinary=True)
if __name__=='__main__':unittest.main()
