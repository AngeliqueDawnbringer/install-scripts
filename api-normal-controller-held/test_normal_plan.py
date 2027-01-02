import copy,sys,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'baseline'))
import normal_plan as N
import broker_mounts as B
import first_target as F
def digest(c):return 'sha256:'+c*64
def fixture():
    snap={}
    for role in B.ROLES:
        snap[role]={'Config':{'User':'32001:32001'},'Mounts':[{'Type':'bind','Source':B.API_ROOT+'/sockets/'+role,'Destination':'/socket','RW':True}]}
    # existing issuer's legitimate shared enrollment public/decision paths are
    # not reclassified or removed by the broker-specific optional feature.
    snap['issuer']['Mounts'].append({'Type':'bind','Source':B.API_ROOT+'/decisions','Destination':'/decisions','RW':True})
    def mounts(slot):
        result={}
        for role,s in snap.items():
            rows=copy.deepcopy(s['Mounts'])
            for row in rows:
                if row['Destination']=='/socket':row['Source']=B.API_ROOT+'/'+slot+'/'+role
            result[role]=rows
        return result
    def proof(slot,idx,c):
        rows={}
        for i,k in enumerate(B.ROLES):
            rows[k]={'manifest':digest(c),'config':digest(c),'container_id':format(idx+i,'064x')}
        return {'slot':slot,'revision':c*64,'carrier_ref':'ghcr.io/angeliquedawnbringer/dawn-api-release@'+digest(c),'carrier_config':digest(c),'payload_sha256':c*64,'roles':rows}
    a,b=proof('blue',1,'a'),proof('green',20,'b')
    state={'active':'blue','previous':'green','order':[1,1],'ids':{'blue':[digest('a'),digest('a')],'green':[digest('b'),digest('b')]},'versions':{'blue':'v1','green':'v0'}}
    return dict(state=state,active=a,retained=b,source=dict(manifest_sha256=F.EDGE_MANIFEST,marker_sha256='a'*64,water_sha256='a'*64,pair_sha256='a'*64,package_sha256='a'*64),snapshot=snap,active_mounts=mounts('blue'),retained_mounts=mounts('green'),selected='blue',active_jobs=[True,True],retained_jobs=[False,False],enrollment=dict(state='not-commissioned',active_marker=False,retained_marker=False))
class Tests(unittest.TestCase):
 def test_normal_no_vault_or_target_access(self):
    a=fixture();fences=[]
    with patch.object(B,'observe',side_effect=AssertionError('vault accessed')),patch.object(B,'plan',side_effect=AssertionError('adoption accessed')),patch.object(N.R,'resolve',side_effect=AssertionError('target receive accessed')):
        out=N.plan(N.NORMAL,lambda:copy.deepcopy(a),lambda:fences.append(True))
    self.assertEqual(len(fences),3);self.assertEqual(out['status'],'HOLD_SIGNED_NORMAL_CONTRACT_REQUIRED');self.assertFalse(out['vault_custody_checked']);self.assertFalse(out['activation_authorized'])
    self.assertEqual(N.normal_mounts(a['snapshot']),a['snapshot'])
 def test_reserved_mounts_and_sources(self):
    for role,source,dst in [('broker','decisions','/drone-enroll/decisions'),('broker','public','/masked'),('broker','drone0-vault','/masked'),('public','drone0-vault','/masked'),('public','pg-socket','/drone-enroll'),('broker','pg-socket','/drone-vault/child')]:
        x=fixture();x['snapshot'][role]['Mounts'].append(dict(Type='bind',Source=B.API_ROOT+'/'+source,Destination=dst,RW=False))
        with self.subTest(role=role,dst=dst),self.assertRaises(RuntimeError):N.normal_observation(x)
 def test_unknown_partial_marker_and_pair_holds(self):
    for k,v in [('state','unknown'),('active_marker',True),('retained_marker',None)]:
        x=fixture();x['enrollment'][k]=v
        with self.assertRaises(RuntimeError):N.normal_observation(x)
    for k,v in [('retained_jobs',[True,False]),('active_jobs',[True,1]),('selected','green')]:
        x=fixture();x[k]=v
        with self.assertRaises(RuntimeError):N.normal_observation(x)
 def test_drift_and_missing_mode_hold(self):
    a=fixture();b=copy.deepcopy(a);b['source']['pair_sha256']='b'*64
    items=iter((a,b))
    with self.assertRaises(ValueError):N.plan(N.NORMAL,lambda:next(items),lambda:None)
    with self.assertRaises(RuntimeError):N.plan(None,lambda:None,lambda:None)
    a=fixture();a['retained_mounts']['broker'][0]['Source']=B.API_ROOT+'/blue/broker'
    with self.assertRaises(RuntimeError):N.normal_observation(a)
 def test_optional_does_not_change_existing_adoption(self):
    fn=lambda:None
    with patch.object(F,'prepare',return_value={'activation_authorized':False}) as old:
        N.plan(N.OPTIONAL,fn,fn,b'proof',fn,fn,fn)
        old.assert_called_once_with(b'proof',fn,fn,fn,fn,fn)
 def test_clean_separate_successor_second_and_failed_rollback(self):
    # This is a source contract fixture, not a clean-install deployment.
    # A blank host has no authenticated incumbent; ordinary upgrade does
    # not mint one or enter optional enrollment. First-install remains its
    # separately commissioned signed/local configuration entry.
    with self.assertRaises(RuntimeError):N.normal_observation({})
    a=fixture();self.assertEqual(N.normal_observation(a),a['snapshot'])
    # Model actual successful controller finalization: active flips,
    # previous old, exact signed identities, hold=False. Second inspection
    # must accept the ordinary successor under same no-vault contract.
    b=copy.deepcopy(a);b['active'],b['retained']=b['retained'],b['active'];b['active_mounts'],b['retained_mounts']=b['retained_mounts'],b['active_mounts']
    b['selected']='green';b['state'].update(active='green',previous='blue',order=[2,1],hold=False)
    self.assertEqual(N.normal_observation(b),a['snapshot'])
    # Existing typed rollback failure/hold and foreign coercion do not
    # reopen normal stage. Pending journal likewise remains held.
    for value in (True,0,1,None,'false'):
        x=copy.deepcopy(b);x['state']['hold']=value
        with self.subTest(value=value),self.assertRaises(RuntimeError):N.normal_observation(x)
    for k in ('pending','route_handoff','stage_intent','retry','singleton_checkpoint'):
        x=copy.deepcopy(b);x['state'][k]=None
        with self.subTest(key=k),self.assertRaises((RuntimeError,ValueError)):N.normal_observation(x)
if __name__=='__main__':unittest.main()
