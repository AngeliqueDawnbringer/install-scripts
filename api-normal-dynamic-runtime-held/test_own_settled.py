import sys,types,unittest,copy
from pathlib import Path
from unittest.mock import patch
import normal_plan as N, normal_target as T, broker_mounts as B
import normal_successor as S
def h(i):return '%064x'%i
def d(i):return 'sha256:'+h(i)
class Case(unittest.TestCase):
 def make(self,slot):
  other='green' if slot=='blue' else 'blue'
  def p(s,i,rev):
   return dict(slot=s,revision=rev,carrier_ref='ghcr.io/angeliquedawnbringer/dawn-api-release@'+d(i),carrier_config=d(i+1),payload_sha256=h(i+2),roles={r:dict(manifest=d(i+3+(r=='broker')),config=d(i+5+(r=='broker')),container_id=h(i+10+j)) for j,r in enumerate(B.ROLES)})
  a,r=p(slot,100,h(901)),p(other,200,h(300))
  state={'active':slot,'previous':other,'order':[60000000000,3],'ids':{q['slot']:[q['roles'][x]['config'] for x in ('public','broker')] for q in (a,r)},'versions':{slot:'057.1',other:'036.1'}}
  def row(s,role):return dict(Type='bind',Source=B.API_ROOT+'/'+s+'/'+role,Destination='/socket',RW=True)
  snap={r:{'Config':{'User':'32001:33'},'Mounts':[row('sockets',r)]} for r in B.ROLES}
  def signed(s,j,proof,order):return ({'run':order[0],'attempt':order[1],'sha':proof['revision'],'version':state['versions'][s]}, {r:{'Mounts':[row(s,r)]} for r in B.ROLES},tuple(j),{})
  act,ina=signed(slot,[True,True],a,state['order']),signed(other,[False,False],r,[59000000000,1])
  en={'state':'not-commissioned','active_marker':False,'retained_marker':False}
  def forbidden(*a,**k):raise AssertionError('EDGE_OR_FOREIGN_CALL')
  def active(s,st,*,active):self.assertEqual((s,st,active),(slot,state,True));return a
  def retained(b,s,st,sel):self.assertIs(b,builder);self.assertEqual((s,st,sel),(other,state,slot));return r
  def health(q):self.assertIs(q,a);return True
  builder=types.SimpleNamespace(retained=active,verify_active=health)
  authority=types.SimpleNamespace(signed_observation=lambda q:act,signed_inactive_observation=lambda q,st,s:ina,broker_snapshot=lambda:snap,enrollment_observation=lambda *q:en)
  ops=types.SimpleNamespace(read=lambda:copy.deepcopy(state),checked=lambda:None,builder=builder,authority=authority,pair=forbidden,verify_normal_committed_source=forbidden,fresh=types.SimpleNamespace(fresh_edge_identity=forbidden))
  return ops,state,a,r,act,ina,en,snap,retained
 def test_both_local_colors_absent_edge(self):
  for slot in ('blue','green'):
   ops,state,a,r,act,ina,en,snap,retained=self.make(slot)
   R=types.ModuleType('normal_receive');R.retained_diagnostic=retained
   with patch.dict(sys.modules,{'normal_receive':R}):
    out=S.settled_probe(ops,lambda:None,N,T)
   self.assertEqual(out['local_active_slot'],slot);self.assertIs(out['edge_pair_verified'],False);self.assertIs(out['route_selection_asserted'],False)
 def test_own_negative(self):
  for case in ('pending','id','mount','enrollment','job','health','active_revision','retained_order','retained_version'):
   with self.subTest(case=case):
    ops,state,a,r,act,ina,en,snap,retained=self.make('blue')
    R=types.ModuleType('normal_receive');R.retained_diagnostic=retained
    if case=='pending':state['pending']={}
    if case=='id':r['roles']['public']['container_id']=a['roles']['public']['container_id']
    if case=='mount':ina[1]['broker']['Mounts'][0]['RW']=False
    if case=='enrollment':en['active_marker']=True
    if case=='job':ops.authority.signed_observation=lambda q:(act[0],act[1],(1,1),{})
    if case=='active_revision':act[0]['sha']=h(999)
    if case=='retained_order':ina[0]['run']=state['order'][0];ina[0]['attempt']=state['order'][1]
    if case=='retained_version':ina[0]['version']='foreign'
    if case=='health':ops.builder.verify_active=lambda q: (_ for _ in ()).throw(RuntimeError('HEALTH'))
    with patch.dict(sys.modules,{'normal_receive':R}),self.assertRaises(RuntimeError):S.settled_probe(ops,lambda:None,N,T)
if __name__=='__main__':unittest.main()
