import types,copy,unittest,sys,subprocess
from pathlib import Path
import normal_target as T,first_target as F
M=types.ModuleType('successor');p=Path(__file__).with_name('normal-successor.py');M.__file__=str(p);exec(compile(p.read_bytes(),str(p),'exec'),M.__dict__)
def p(slot,c):
 roles={r:dict(manifest='sha256:'+c*64,config='sha256:'+c*64,container_id=('%064x'%(int(c)*10+i+1))) for i,r in enumerate(F.B.ROLES)}
 return dict(slot=slot,revision=c*64,carrier_ref=F.R.G+'api-release@sha256:'+c*64,carrier_config='sha256:'+c*64,payload_sha256=c*64,roles=roles)
class Cases(unittest.TestCase):
 def setUp(self):
  self.a=p('green','1');self.r=p('blue','2')
  old=dict(active='green',previous='blue',order=[1,1],ids={s:[p['roles']['public']['config'],p['roles']['broker']['config']] for s,p in [('green',self.a),('blue',self.r)]},versions={'green':'g','blue':'b'})
  self.marker={'initial_state_sha256':F.sha(old)}
  self.s=copy.deepcopy(old);self.s['previous']=None;self.s['stage_intent']=dict(schema='api-normal-inactive-stage-v1',slot='blue',control_order=M.TARGET_ORDER,revision=M.TARGET_REVISION,active_proof_sha256=F.sha(self.a),retained=self.r,mount_plan_sha256='a'*64)
 def check(self):return M.stage_binding(self.s,self.marker,self.a,'a'*64,F,T)
 def test_valid(self):self.assertEqual(self.check(),self.s['stage_intent'])
 def test_wrong_state(self):
  for key,val in [('previous','blue'),('pending',{}),('hold',0)]:
   before=copy.deepcopy(self.s);self.s[key]=val
   with self.assertRaises(RuntimeError):self.check()
   self.s=before
 def test_wrong_target_active_layout(self):
  for key,val in [('revision','b'*64),('control_order',[53176195260,True]),('active_proof_sha256','b'*64),('mount_plan_sha256','b'*64)]:
   before=copy.deepcopy(self.s);self.s['stage_intent'][key]=val
   with self.assertRaises(RuntimeError):self.check()
   self.s=before
 def test_probe_schema_and_binding(self):
  i=self.s['stage_intent'];v=dict(schema='api-normal-partial-intent-readback-v1',state_sha256=F.sha(self.s),intent_sha256=F.sha(i),initial_state_sha256=self.marker['initial_state_sha256'],active_proof_sha256=i['active_proof_sha256'],mount_plan_sha256=i['mount_plan_sha256'],roles={r:('absent' if r in ('public','broker') else 'old') for r in F.B.ROLES},target_receipt_sha256=M.RECEIPT_SHA,source_controller_applied=False,activation_authorized=False,publication_authorized=False)
  self.assertEqual(M.validate_probe(v,self.s,self.marker,F),v)
  for key,val in [('state_sha256','b'*64),('activation_authorized',0),('roles',{r:'old' for r in F.B.ROLES})]:
   bad=dict(v);bad[key]=val
   with self.assertRaises(RuntimeError):M.validate_probe(bad,self.s,self.marker,F)
 def test_readonly_id_scope(self):
  class Base:
   def read_runner(self,run,env):
    def original(args,**kw):raise RuntimeError('existing exact guard')
    return original
  calls=[];env={'fixture':'exact'}
  run=lambda args,**kw:(calls.append((args,kw)) or types.SimpleNamespace(stdout=b''))
  read=M.successor_read_runner(Base(),run,env,self.s,F)
  args=['docker','ps','-a','--no-trunc','-q','--filter','id='+self.r['roles']['public']['container_id']]
  kw=dict(env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True,timeout=60)
  self.assertEqual(read(args,**kw).stdout,b'');self.assertEqual(calls[0][0][0],'/usr/bin/docker')
  for bad in (args[:-1]+['id='+'f'*64],['docker','rm','x']):
   with self.assertRaises(RuntimeError):read(bad,**kw)
  with self.assertRaises(RuntimeError):read(args,**dict(kw,timeout=61))
  self.assertEqual(len(calls),1)
 def test_held(self):
  self.assertIs(M.READY,True)
  prev=M.READY;M.READY=False
  try:
   with self.assertRaisesRegex(RuntimeError,'NOT_COMMISSIONED'):M.commission(*[None]*10)
  finally:M.READY=prev
if __name__=='__main__':unittest.main()
