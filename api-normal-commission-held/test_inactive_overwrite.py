"""Actual signed target bytes + actual production role verifier; no Docker or host."""
import base64,copy,hashlib,json,subprocess,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import normal_authority as A
import normal_plan as N
import api_route_authority_v3 as V
from api_route_contract import HTTP,JOBS,container_name
import broker_mounts as B
class Tests(unittest.TestCase):
 def setUp(self):
  raw=(Path(__file__).parent/'normal-controller-v1'/'normal-target-receipt.json').read_bytes();self.assertEqual(hashlib.sha256(raw).hexdigest(),'7615df949ace65934c73ebd04540d360097bbc02fc525ab60de8b4611557d760')
  r=json.loads(raw);body=base64.b64decode(r['release_payload']);sig=base64.b64decode(r['release_signature']);key=base64.b64decode(r['signer_public_der'])
  self.assertEqual(hashlib.sha256(key).hexdigest(),'71f1e4b38943570e3b75f833b7c8a0234c3103c9381f6a0fdad09b6af797b0da')
  def verify(k,b,s):
   self.assertEqual(k,V.API_POLICY['key'])
   with tempfile.TemporaryDirectory() as td:
    p=Path(td)
    for n,v in [('key',key),('body',b),('sig',s)]:(p/n).write_bytes(v)
    return subprocess.run(['/usr/bin/openssl','pkeyutl','-verify','-rawin','-pubin','-keyform','DER','-inkey',str(p/'key'),'-in',str(p/'body'),'-sigfile',str(p/'sig')],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=10).returncode==0
  self.verify=verify;self.doc=json.loads(body);self.images={};self.rows={};self.proof=dict(slot='green',revision=r['revision'],carrier_ref=r['carrier']['name']+'@'+r['carrier']['digest'],carrier_config=r['carrier']['config_id'],payload_sha256=hashlib.sha256(body).hexdigest(),roles={})
  self.carrier=dict(Id=r['carrier']['config_id'],RepoDigests=[self.proof['carrier_ref']],Config=dict(Labels={'net.dawn.release':r['release_payload'],'net.dawn.signature':r['release_signature']}))
  allrefs=[x['name']+'@'+x['digest'] for x in r['roles'][:2]]
  for i,role in enumerate(B.ROLES):
   x=r['roles'][int(role=='broker')];cid=f'{i+1:064x}';self.proof['roles'][role]=dict(manifest=x['digest'],config=x['config_id'],container_id=cid)
   self.images[role]=dict(Id=x['config_id'],RepoDigests=allrefs,Config=dict(Labels={'org.opencontainers.image.revision':r['revision'],'org.opencontainers.image.source':'https://github.com/'+r['repository']}))
   uid=V.ROLE_UID[role];gid=33 if role in HTTP else uid
   command=['gunicorn','--bind','unix:/socket/http.sock',V.ROLE_APP[role]] if role in HTTP else ['python3','tasks.py',{'observer':'observe','issuer':'issue'}[role]]
   run=role in HTTP and role!='review';health=('unhealthy' if role=='broker' else 'healthy') if role in HTTP else None
   self.rows[role]=dict(Id=cid,Image=x['config_id'],Name='/'+container_name('green',role),Config=dict(User=f'{uid}:{gid}',Entrypoint=None,Cmd=command,Labels={'net.dawn.slot':'api-green'}),State=dict(Running=run,Restarting=False,Pid=i+1 if run else 0,Status='running' if run else 'exited',Health=dict(Status=health)),Mounts=[dict(Type='bind',Destination='/socket',Source=B.API_ROOT+'/green/'+role,RW=True)] if role in HTTP else [])
  self.state=dict(active='blue',previous='green',ids={'green':[r['roles'][0]['config_id'],r['roles'][1]['config_id']]},versions={'green':r['version']},order=[r['run'],r['attempt']])
  self.module=SimpleNamespace(verify_api=V.verify_api,verify_key=self.verify)
  self.auth=SimpleNamespace(checked=lambda:None,inspect=self.inspect)
 def inspect(self,kind,ref):
  if kind=='container':return next(x for x in self.rows.values() if x['Id']==ref)
  if ref==self.proof['carrier_ref']:return self.carrier
  return next(x for x in self.images.values() if x['Id']==ref)
 def test_actual_signature_and_inactive_process_exception_only(self):
  N.inactive_scope(self.proof,self.state,'blue')
  with patch.object(A.time,'time',return_value=self.doc['time']+1):
   out=A.typed_signed(self.auth,self.module,self.proof,capture_images=True,inactive=True);self.assertEqual(out[2],(False,False))
   with self.assertRaises(RuntimeError):A.typed_signed(self.auth,self.module,self.proof)
   for field,val in [('Restarting',True),('Pid',43),('Status','created')]:
    with self.subTest(field=field),patch.dict(self.rows['review']['State'],{field:val}),self.assertRaises(RuntimeError):A.typed_signed(self.auth,self.module,self.proof,capture_images=True,inactive=True)
   for role in JOBS:
    for status in ('created','removing','dead','paused','nonsense',None):
     with self.subTest(role=role,status=status),patch.dict(self.rows[role]['State'],{'Status':status}),self.assertRaisesRegex(RuntimeError,'RETAINED_SINGLETON_STATE'):
      A.typed_signed(self.auth,self.module,self.proof,capture_images=True,inactive=True)
   with patch.dict(self.rows['observer']['State'],{'Running':True,'Pid':123,'Status':'running'}),self.assertRaises(RuntimeError):A.typed_signed(self.auth,self.module,self.proof,capture_images=True,inactive=True)
   with patch.dict(self.rows['broker'],{'Name':'/foreign'}),self.assertRaises(RuntimeError):A.typed_signed(self.auth,self.module,self.proof,capture_images=True,inactive=True)
   with patch.dict(self.rows['review'],{'Mounts':[]}),self.assertRaises(RuntimeError):A.typed_signed(self.auth,self.module,self.proof,capture_images=True,inactive=True)
 def test_selected_or_foreign_stage_never_relaxed(self):
  for change,selected in [({'active':'green'},'green'),({'previous':None},'blue'),({'pending':'green'},'blue'),({'hold':True},'blue'),({},'green')]:
   with self.subTest(change=change,selected=selected),self.assertRaises((RuntimeError,ValueError)):N.inactive_scope(self.proof,dict(self.state,**change),selected)
  intent=dict(schema='api-normal-inactive-stage-v1',slot='green',retained=self.proof);s=dict(self.state,previous=None,stage_intent=intent)
  self.assertEqual(N.inactive_scope(self.proof,s,'blue',staged=True),'green')
  with self.assertRaises(RuntimeError):N.inactive_scope(self.proof,dict(s,stage_intent=dict(intent,retained={})), 'blue',staged=True)
