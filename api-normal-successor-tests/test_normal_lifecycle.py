"""Actual normal apply + inherited controller route lifecycle on disposable
journal files and synthetic exact role/Edge effects. No Docker or host calls."""
import copy,json,os,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from test_normal_plan import fixture,digest
import normal_apply as Q
import normal_stage_recovery as J
import normal_plan as N
import first_target as F
import runtime_adapter as L
import controller as C
import route_core_v3 as RC
import api_route_contract as AC
import broker_mounts as B
class Journal(L.LocalOps):
 def __init__(self,root):
    self.root=root;self.model=fixture();self.proofs={p['slot']:p for p in (self.model['active'],self.model['retained'])};self.mounts={'blue':self.model['active_mounts'],'green':self.model['retained_mounts']}
    self.phase='absent';self.selected='blue';self.running={'blue':[True,True],'green':[False,False]};self.retired=set();self.effects=[];self.fail=None
    (root/'state.json').write_bytes(L.raw(self.model['state']))
 def checked(self):pass
 def fence(self,paths):assert tuple(paths)==C.APP_LOCKS
 def pair(self):
    vector=dict(web='blue',techshift='blue',jeanie='green',tino='green',api=self.selected)
    actual=[dict(Type='bind',Source=p,Destination=p,RW=False,Propagation='rprivate') for p in AC.paths()]
    metadata={p:dict(host_dev=1,host_inode=i+10,bound_dev=1,bound_inode=i+10,uid=uid,gid=33,mode=0o750,resolved=p,acl_free=True,members=['http.sock'],stable=True) for i,(p,uid) in enumerate(AC.paths().items())}
    def gen(c,n):return dict(carrier=digest(c),container_id=c*64,vector=vector,signed_mounts=AC.mount_contract(),actual_mounts=actual,mount_metadata=metadata,route_scope=list(C.compatible_pair.__globals__['APPS']),generation_sha256=n*64)
    return vector,gen('d','e'),gen('f','e')
 def verify_normal_committed_source(self,p):return True # independently tested actual marker adapter
 def observe_normal_pair(self):
    s=self.read();a=s['active'];b=s['previous']
    return dict(state=s,active=copy.deepcopy(self.proofs[a]),retained=copy.deepcopy(self.proofs[b]),source=self.model['source'],snapshot=self.model['snapshot'],active_mounts=self.mounts[a],retained_mounts=self.mounts[b],selected=self.selected,active_jobs=list(self.running[a]),retained_jobs=list(self.running[b]),enrollment=dict(state='not-commissioned',active_marker=False,retained_marker=False))
 def jobs(self,a,b):return tuple(self.running[a['slot']]),tuple(self.running[b['slot']])
 def job(self,verb,proof,role):
    slot=proof['slot'];i=AC.JOBS.index(role);self.effects.append((verb,slot,role));self.running[slot][i]=verb=='start'
    self.assert_no_duplicate()
    if self.fail=='after-first-stop':self.fail=None;raise RuntimeError('injected stop interruption')
 def assert_no_duplicate(self):
    assert not (any(self.running['blue']) and any(self.running['green']))
 def health(self,proof):assert self.selected==proof['slot']
 def call(self,action,q):
    # Actual typed receipt construction and caller validation; fixture Edge
    # affects only selected API vector, never peers or any real route.
    self.effects.append(('route',action))
    assert L.read(L.REQUEST)==L.raw(q)
    if action=='prepare':self.phase='prepared'
    elif action=='commit':
      if self.fail=='before-commit':self.fail=None;raise RuntimeError('injected commit failure')
      self.phase='committed';self.selected=q['new']['slot']
    elif action=='rollback':self.phase='rolled-back';self.selected=q['old']['slot']
    elif action=='finalize':
      if self.phase!='rolled-back':self.phase='finalized'
    elif action!='status':raise AssertionError(action)
    return RC.receipt(q,self.phase,self.pair()[0])
 def checkpoint_authority(self,q,stored):
    assert self.phase=='committed' and self.selected==q['new']['slot'];return RC.receipt(q,'committed',self.pair()[0])
 def finish_request(self,q):return super().finish_request(q)

class Builder:
 def __init__(self,ops,target):
    self.ops=ops;self.target=target;self.a=SimpleNamespace(signed=self.signed,health=self.ops.health)
 def verify_normal_release(self,*a):return True
 def verify_normal_options(self,*a):return True
 def create_stopped(self,slot,release,retained,options):
    self.ops.retired.update(x['container_id'] for x in retained['roles'].values())
    c=release['revision'][0];created={r:format(int(release['order'][0])*100+i,'064x') for i,r in enumerate(B.ROLES)}
    roles={r:dict(container_id=cid,config=release['broker_config' if r=='broker' else 'api_config'],manifest=digest(c)) for r,cid in created.items()}
    self.ops.proofs[slot]=dict(slot=slot,revision=release['revision'],carrier_ref='ghcr.io/angeliquedawnbringer/dawn-api-release@'+digest(c),carrier_config=digest(c),payload_sha256=c*64,roles=roles)
    return created
 def docker(self,*args):assert args[:5]==('ps','-a','--no-trunc','-q','--filter');assert args[5][3:] in self.ops.retired;return b''
 def signed(self,proof,**kw):
    slot=proof['slot'];actual=self.ops.proofs[slot];assert actual==proof
    rows={r:dict(Id=v['container_id'],Image=v['config'],Mounts=self.ops.mounts[slot][r],State=dict(Running=False,Pid=0),HostConfig={'Memory':128},Config={'Cmd':['synthetic']}) for r,v in proof['roles'].items()}
    return {},rows,tuple(self.ops.running[slot])
 def normal_created_rows(self,slot,release,created):return self.signed(self.ops.proofs[slot])[1]
 def start_http(self,*a):pass
 def signed_proof(self,slot,*a):return copy.deepcopy(self.ops.proofs[slot])
 def verify_normal_stage(self,*a):return True
 def request(self,old,new):return dict(schema='dawn-edge-route-request-v1',app='api',nonce='a'*64,old=old,new=new,rollback=False)
 def exact_normal_options(self,*a):raise AssertionError('not part of fixture Docker effect')

def fixture_effects(ops,builder,packet,progress):
    # Synthetic Docker boundary only; separate tests run actual converge.
    intent=ops.read();old=copy.deepcopy(ops.proofs[intent['active']]);retained=intent['stage_intent']['retained'];slot=retained['slot'];release=packet['target']['release']
    before=copy.deepcopy(intent);before.pop('stage_intent');before['previous']=slot
    created=builder.create_stopped(slot,release,retained,None)
    staged=copy.deepcopy(intent);staged['stage_recovery']={'schema':'api-normal-stage-recovery-v1','intent_sha256':F.sha(intent['stage_intent']),'nonce':'f'*64,'phase':'start-http','roles':{r:{'old_id':retained['roles'][r]['container_id'],'phase':'created','new_id':cid} for r,cid in created.items()}}
    C.cas(ops,intent,staged)
    return Q.finish_stage_after_http(packet,ops,builder,C,lambda *a:True,before,old,retained,slot,release,staged,created,layout=N.normal_mounts(ops.model['snapshot']),progress=progress,recovery=True)

class Tests(unittest.TestCase):
 def run_lifecycle(self,fail=None):
    with tempfile.TemporaryDirectory() as td:
      root=Path(td);ops=Journal(root);request=root/'route-handoff.json';state=root/'state.json'
      # Actual existing durable atomic/fsync/rename and request finish run on
      # isolated files; only root ownership/ancestor trust substituted.
      def read(p,cap=262144):
        b=Path(p).read_bytes();self.assertLessEqual(len(b),cap);return b
      def parent(p):self.assertEqual(p,root)
      def stage(order,c):
        initial=ops.observe_normal_pair();layout=N.normal_observation(initial)
        release=dict(order=[order,1],revision=c*64,version='v'+str(order),api_config=digest(c),broker_config=digest(c))
        packet=dict(mode=N.NORMAL,schema='api-normal-stage-authority-v1',mount_plan_sha256=F.sha(layout),initial_state_sha256=F.sha(initial['state']),target=dict(release=release,profile={}))
        builder=Builder(ops,packet['target'])
        with patch.object(J,'READY',True),patch.object(J,'converge',side_effect=lambda o,r,progress:fixture_effects(o,builder,packet,progress)):
            return Q.stage_and_promote(packet,ops,builder,C,lambda *a:True,receipt=b'fixture')
      with patch.object(L,'ROOT',root),patch.object(L,'STATE',state),patch.object(L,'REQUEST',request),patch.object(L,'read',side_effect=read),patch.object(L,'dircheck',side_effect=parent),patch.object(C,'REQUEST',str(request)),patch.object(Q,'READY',True),patch.object(Q.R,'READY',True):
        s=stage(2,'c');self.assertEqual(s['active'],'green');self.assertEqual(s['previous'],'blue');self.assertFalse(s['hold']);self.assertFalse(request.exists());self.assertEqual(ops.running,{'blue':[False,False],'green':[True,True]})
        ops.fail=fail
        if not fail:
            s=stage(3,'d');self.assertEqual(s['active'],'blue');self.assertFalse(s['hold']);self.assertFalse(request.exists());self.assertEqual(ops.running,{'blue':[True,True],'green':[False,False]})
        else:
            with self.assertRaises(RuntimeError):stage(3,'d')
            pending=ops.read();self.assertTrue(pending['hold']);self.assertIn('route_handoff',pending);self.assertTrue(request.exists());q=pending['route_handoff']
            result=C.recover(ops,((2,1),(3,1)));result=J.finish_recovery_handoff(ops,result,q);self.assertFalse(request.exists())
            if fail=='before-commit':
                self.assertEqual(result['active'],'green');self.assertTrue(result['hold']);self.assertEqual(ops.running,{'blue':[False,False],'green':[True,True]})
            else:
                self.assertEqual(result['active'],'blue');self.assertFalse(result['hold']);self.assertEqual(ops.running,{'blue':[True,True],'green':[False,False]})
        ops.assert_no_duplicate()
 def test_successful_first_and_second_actual_controller(self):self.run_lifecycle()
 def test_failed_second_commit_exact_rollback(self):self.run_lifecycle('before-commit')
 def test_interrupted_singleton_checkpoint_resumes_exactly(self):self.run_lifecycle('after-first-stop')
