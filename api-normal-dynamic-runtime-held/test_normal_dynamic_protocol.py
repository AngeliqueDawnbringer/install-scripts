"""Execute the exact held transaction functions with synthetic I/O boundaries.
No Docker, real source adoption, registry, route, host or production proof.
"""
import ast
import json
import re
import sys
import time
import types
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
from capacity_profile import canon, COMMANDS, MEMORY, verify_created
from test_normal_candidate_v5 import Fixture, sha
import normal_candidate_v5 as C
import normal_candidate_context as D

HERE=Path(__file__).parent
ROLES=tuple(COMMANDS)
def need(x,*_):
    if not x:raise ValueError("fixture HOLD")
def same(a,b):need(canon(a)==canon(b))
def module(**kwargs):return types.SimpleNamespace(**kwargs)
def extract(path,name,namespace,cls=None):
    tree=ast.parse((HERE/path).read_bytes())
    node=next(x for x in tree.body if isinstance(x,ast.ClassDef) and x.name==cls) if cls else tree
    fn=next(x for x in node.body if isinstance(x,ast.FunctionDef) and x.name==name)
    compiled=ast.Module(body=[fn],type_ignores=[]);exec(compile(compiled,str(HERE/path),'exec'),namespace)
    return namespace[name]
def old_target_forbidden(*args,**kwargs):raise AssertionError("historical/static target called for dynamic intent")
F=module(raw=canon,sha=D.sha,same=same,proof=lambda *_:None)
B=module(ROLES=ROLES,verify_mount_rows=lambda *_:None)
P=__import__('capacity_profile')
N=module(need=need,NORMAL='normal-upgrade-v1',normal_observation=lambda x:x['layout'],normal_stable=lambda x:x,normal_mounts=lambda x:x)
T=module(dynamic=lambda raw:json.loads(raw).get('schema')=='api-normal-candidate-v5',strict=json.loads,order=C.order,
         resolve=old_target_forbidden,evidence=old_target_forbidden)
HANDOFF='stage_recovery_handoff'

class Rig:
    def __init__(self):
        self.f=Fixture();self.c=self.f.capture();self.receipt=canon(self.c);self.target=D.target(self.c);self.release=self.target['release']
        self.source=sha(b'own source')
        self.obj={'source_sha256':self.source,'initial_state_sha256':sha(b'historical first source state')}
        self.package={};self.edge=('dynamic edge fixture',)
        self.layout={'fixture':'exact layout'}
        self.old={'slot':'blue','revision':sha(b'old release'),'roles':{r:{'container_id':sha(('old-'+r).encode())} for r in ROLES}}
        self.retained={'slot':'green','revision':sha(b'retained release'),'roles':{r:{'container_id':sha(('retained-'+r).encode())} for r in ROLES}}
        self.created={r:sha(('new-'+r).encode()) for r in ROLES}
        self.new={'slot':'green',**{k:self.release[k] for k in ('revision','carrier_ref','carrier_config','payload_sha256')},
                  'roles':{r:{'container_id':cid,'config':self.release['broker_config' if r=='broker' else 'api_config'],
                              'manifest':self.release['broker_manifest' if r=='broker' else 'api_manifest']} for r,cid in self.created.items()}}
        self.before={'active':'blue','previous':'green','order':[9,1],'hold':False,
                     'ids':{'blue':['old','old-b'],'green':['retained','retained-b']},'versions':{'blue':'old','green':'retained'}}
        self.initial={'state':deepcopy(self.before),'layout':self.layout,'active':self.old,'retained':self.retained}
        self.intent={'schema':'api-normal-inactive-stage-v1','slot':'green','control_order':[10,1],
                     'revision':self.release['revision'],'active_proof_sha256':D.sha(self.old),
                     'retained':deepcopy(self.retained),'mount_plan_sha256':D.sha(self.layout)}
        self.record=D.bind(self.c,self.before,self.intent,self.source,self.f.verify,self.f.now)
        self.state=deepcopy(self.before);self.cas_history=[];self.signed_calls=[]
        self.rows={r:dict(Id=cid,Image=self.new['roles'][r]['config'],Mounts=[],
                          HostConfig={'Memory':MEMORY[r]},Config={'Cmd':list(COMMANDS[r])}) for r,cid in self.created.items()}
        self.oldrows={r:dict(Mounts=[]) for r in ROLES}
        self.auth=module(inspect=self.f.inspect,signed=self.signed,health=lambda *_:None,
                         signed_observation=lambda *_:({'run':9},self.oldrows,(True,True),{'public':{},'broker':{}}),
                         broker_snapshot=lambda:self.layout)
        self.ops=module(read=lambda:deepcopy(self.state),checked=self.f.fence,authority=self.auth,
                        bound_source=(self.obj,self.package,self.edge),committed=lambda:(self.obj,self.package),
                        verify_normal_committed_source=lambda *_:True,observe_normal_pair=lambda:deepcopy(self.initial),
                        pair=lambda:({'api':'blue'},{}),
                        base=module(source_proof=lambda _:dict(manifest_sha256='m',marker_sha256='x',water_sha256='w')),
                        fresh=module(PACKAGE='fixture',fresh_edge_identity=lambda _:self.edge))
        self.builder=module(a=self.auth,ops=self.ops,legacy=module(snapshot=lambda:self.layout,options=lambda *a,**k:([],[])),
                            receipt=self.receipt,initial_order=None,normal_slot=None,bound=None,layout=None,dynamic_admission=None,
                            gate=lambda:None,note=lambda *_:None,
                            verify_normal_options=lambda *_:True,retained=lambda *a,**k:self.old,verify_active=lambda *_:None,
                            exact_normal_options=lambda *a:[],_named=lambda slot:{r:x['container_id'] for r,x in (self.old if slot=='blue' else self.new)['roles'].items()},
                            docker=lambda *_:b'',signed_proof=lambda *_:self.new,request=lambda old,new:dict(app='api',old=old,new=new,rollback=False))
        self.ops.builder=self.builder
        self.controller=module(pre_stage=lambda ops:deepcopy(self.before),read=lambda ops:deepcopy(self.state),
                               pair_fence=lambda ops:{'api':self.state['active']},cas=self.cas,compatible_pair=lambda *_:True)
        self.q=module(app='api')
        self.mod=types.ModuleType('normal_stage_recovery')
        self.mod.READY=True;self.mod.HANDOFF=HANDOFF
        self.mod.converge=lambda ops,receipt,progress=None:deepcopy(self.state)
        self.mod.journal=lambda state,intent:state['stage_recovery']
        self.mod.promote_recovery=self.promote
        self.mod.finish_recovery_handoff=self.finish
        self.mod.handoff_marker=extract('normal_stage_recovery.py','handoff_marker',{'deepcopy':deepcopy})
        self.static=types.ModuleType('normal_target')
        for k,v in vars(T).items():setattr(self.static,k,v)
        self.sign=types.ModuleType('signed_authority');self.sign.verify_key=lambda key,b,s:self.f.verify(b,s)
        self.policy=types.ModuleType('api_route_authority_v3');self.policy.API_POLICY={'key':'fixture pinned verifier'}
        self.patches={'normal_stage_recovery':self.mod,'normal_target':self.static,'signed_authority':self.sign,
                      'api_route_authority_v3':self.policy}
        self.ng={'N':N,'T':T,'F':F,'B':B,'P':P,'L':F,'C':self.controller,'R':module(READY=True,R=module(order=C.order),normal_pair_identity=lambda *_:b'pair'),
                 'deepcopy':deepcopy,'re':re,'time':time,'READY':True,'need':need,'Q':module(request_absent=lambda *_:None),
                 'request_absent':lambda *_:None,'validate_request':lambda *_:None,'POLICY':{},'no_enrollment':lambda *_:False,
                 'api_http':lambda *_:None,'verify_key':self.sign.verify_key,'API_POLICY':self.policy.API_POLICY,'ROLES':ROLES,
                 'NB':module(no_enrollment=lambda *_:None,normal_profile_from_observation=lambda *_:None),
                 'signed_retained':lambda *_:(None,None),'digest':lambda raw:sha(raw),
                 'handoff_scope':lambda state:(state[HANDOFF],state[HANDOFF]['request'],tuple(tuple(x) for x in state[HANDOFF]['orders'])),
                 'promote_recovery':self.promote,'finish_recovery_handoff':self.finish,'HANDOFF':HANDOFF}
        self.packet={'schema':'api-normal-stage-authority-v1','mode':N.NORMAL,'target':self.target,
                     'mount_plan_sha256':D.sha(self.layout),'initial_state_sha256':D.sha(self.before)}
        self.bind_builder()

    def bind_builder(self):
        for name in ('admitted_dynamic','verify_normal_release','verify_normal_stage'):
            fn=extract('normal_builder.py',name,self.ng,'NormalBuilder')
            setattr(self.builder,name,types.MethodType(fn,self.builder))

    def signed(self,proof,*,fresh=False):
        if proof==self.old:return ({'run':9,'attempt':1},self.oldrows,(True,True))
        need(proof==self.new)
        self.signed_calls.append(fresh)
        if fresh:need(self.f.now-self.f.d['time']<=7*86400)
        return ({'run':10,'attempt':1},self.rows,(False,False))

    def cas(self,ops,old,new):
        same(self.state,old);self.state=deepcopy(new);self.cas_history.append(deepcopy(new))

    def promote(self,ops,q,orders):
        self.state['active']='green';self.state['hold']=False;self.state['previous']='blue'
        return deepcopy(self.state)

    def finish(self,ops,state,q):
        self.state.pop(HANDOFF,None)
        return deepcopy(self.state)

    def admitted(self):
        self.state=deepcopy(self.before)
        self.state['previous']=None
        self.state['stage_intent']={**self.intent,'schema':'api-normal-inactive-stage-v2','admission':deepcopy(self.record)}
        self.state['stage_recovery']={'phase':'start-http','nonce':'fixture','roles':{r:{'new_id':v} for r,v in self.created.items()}}
        self.builder.dynamic_admission=deepcopy(self.record);self.builder.initial_order=(9,1)
        self.builder.normal_slot='green';self.builder.layout=self.layout;self.builder.bound=self.target

class Protocol(unittest.TestCase):
    def test_expiry_during_pre_cas_health_zero_cas(self):
        r=Rig()
        def health(_):r.f.now=r.f.d['time']+7*86400+0.25
        r.auth.health=health
        r.f.now=r.f.d['time']+7*86400-0.25
        fn=extract('normal_apply.py','stage_and_promote',r.ng)
        # Actual builder fresh initial admission is preserved; only role and
        # transport I/O are projected by this synthetic test fixture.
        r.builder.verify_normal_release=lambda *_:True
        with patch.dict(sys.modules,r.patches), patch('time.time',lambda:r.f.now):
            with self.assertRaises(ValueError):
                fn(r.packet,r.ops,r.builder,r.controller,verify_created,receipt=r.receipt)
        self.assertEqual(r.cas_history,[])

    def test_stage_recovery_prepare_historical_no_alias(self):
        r=Rig();r.admitted();r.f.now+=8*86400;r.f.raw.clear()
        fn=extract('normal_stage_recovery.py','_prepare',r.ng)
        with patch.dict(sys.modules,r.patches), patch('time.time',lambda:r.f.now):
            result=fn(r.ops,r.receipt)
        self.assertEqual(result[6],r.target)
        self.assertEqual(r.builder.dynamic_admission,r.record)
        self.assertEqual(r.cas_history,[])

    def test_finish_pre_post_cas_historical_and_ready_handoff(self):
        r=Rig();r.admitted();r.f.now+=8*86400;r.f.raw.clear()
        fn=extract('normal_apply.py','finish_stage_after_http',r.ng)
        with patch.dict(sys.modules,r.patches), patch('time.time',lambda:r.f.now):
            out=fn(r.packet,r.ops,r.builder,r.controller,verify_created,r.before,r.old,r.retained,'green',
                   r.release,deepcopy(r.state),r.created,layout=r.layout,recovery=True)
        self.assertEqual(out['active'],'green')
        self.assertEqual(r.cas_history[0][HANDOFF]['admission'],r.record)
        self.assertTrue(len(r.signed_calls)>=4 and not any(r.signed_calls))
        # Replay the exact ready marker created by the real finish function
        # with current alias absent; actual historical context admission.
        r.state=deepcopy(r.cas_history[0]);r.signed_calls.clear()
        fn=extract('normal_stage_recovery.py','resume_handoff',r.ng)
        with patch.dict(sys.modules,r.patches), patch('time.time',lambda:r.f.now):
            out=fn(r.ops,r.receipt)
        self.assertEqual(out['active'],'green')
        self.assertTrue(not any(r.signed_calls))

if __name__=='__main__':unittest.main()
