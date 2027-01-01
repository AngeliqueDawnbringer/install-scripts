import unittest,json,copy
from types import SimpleNamespace
from unittest.mock import patch,Mock
from pathlib import Path
import normal_target as T,normal_builder as V,capacity_profile as P,broker_mounts as B
class Tests(unittest.TestCase):
 def setUp(self):
  self.raw=Path('baseline/receipt.json').read_bytes();self.r=json.loads(self.raw);self.now=self.r['observed_at']+1
  self.t=[self.r['carrier'],self.r['roles'][0],self.r['roles'][1]]
  self.rev=self.r['revision'];self.profile=dict(schema='api-runtime-profile-v1',revision=self.rev,compose_blob=T.COMPOSE_BLOB,roles={k:dict(memory_bytes=P.MEMORY[k],command=list(P.COMMANDS[k])) for k in P.ROLES})
  self.labels={'org.opencontainers.image.revision':self.rev,'net.dawn.broker-capability':'drone0-private-bootstrap-code-support-v1',P.LABEL:P.canon(self.profile).decode()}
  self.img={self.t[0]['name']+'@'+self.t[0]['digest']:dict(Id=self.t[0]['config_id'],RepoDigests=[self.t[0]['name']+'@'+self.t[0]['digest']],Config=dict(Labels={'net.dawn.release':self.r['release_payload'],'net.dawn.signature':self.r['release_signature']})),self.t[1]['config_id']:dict(Id=self.t[1]['config_id'],RepoDigests=[x['name']+'@'+x['digest'] for x in self.t[1:]],Config=dict(Labels=self.labels))}
  self.layout={r:dict(Config={'User':'32001:33'},Mounts=[dict(Type='bind',Source=B.API_ROOT+'/pg-socket',Destination='/pg',RW=False)]) for r in B.ROLES}
 def pins(self):
  return patch.multiple(T,READY=True,RECEIPT_SHA=T.sha(self.raw),ARTIFACT_SHA='1'*64,REVISION=self.rev,CARRIER=self.t[0]['digest'],CARRIER_CONFIG=self.t[0]['config_id'],CONTROL_ORDER=(self.r['run'],self.r['attempt']))
 def resolve(self):return T.resolve(self.raw,[1,1],lambda k,r:self.img[r],lambda *_:True,lambda:None,lambda:self.now)
 def test_held(self):
  with self.assertRaises((ValueError,TypeError)):self.resolve()
 def test_normal_pinned_resolver(self):
  with self.pins():
   result=self.resolve();self.assertEqual(result['compose_blob'],T.COMPOSE_BLOB);self.assertFalse(result['activation_authorized'])
   self.labels['net.dawn.broker-capability']='drone0-private-bootstrap-ready-v1'
   with self.assertRaises(ValueError):self.resolve()
 def test_wrong_compose_and_pin(self):
  with self.pins():
   self.profile['compose_blob']='a'*64;self.labels[P.LABEL]=P.canon(self.profile).decode()
   with self.assertRaises(ValueError):self.resolve()
  with self.pins(),patch.object(T,'REVISION','b'*64),self.assertRaises(ValueError):self.resolve()
 def test_options_and_command(self):
  opts=['--memory','192m','--mount','type=bind,src=/var/lib/dawn-api/pg-socket,dst=/pg,readonly']
  out,cmd=V.render_normal('public',opts,self.layout,'green',self.profile)
  self.assertEqual(out[1],'512m');self.assertEqual(cmd,list(P.COMMANDS['public']))
  with self.assertRaises(RuntimeError):V.render_normal('broker',opts+['--mount','type=bind,src=/var/lib/dawn-api/drone0-vault,dst=/drone-vault'],self.layout,'green',self.profile)
  for extra in (['-v','/var/lib/dawn-api/drone0-vault:/drone-vault'],['--volume','/x:/drone-vault'],['--volumes-from','other'],['--volume=/x:/drone-vault'],['-v/x:/drone-vault'],['--vol','/x:/drone-vault'],['--mount=type=bind,src=/x,dst=/drone-vault'],['--tmpfs','/drone-vault:rw']):
   with self.subTest(extra=extra),self.assertRaises(RuntimeError):V.render_normal('broker',opts+extra,self.layout,'green',self.profile)
 def test_normal_incumbent(self):
  with self.pins():rel=self.resolve()['release']
  proof={'revision':self.rev,'roles':{r:dict(manifest=rel['broker_manifest' if r=='broker' else 'api_manifest'],config=rel['broker_config' if r=='broker' else 'api_config']) for r in B.ROLES}}
  doc=dict(sha=self.rev,run=self.r['run'],attempt=self.r['attempt'])
  rows={r:dict(HostConfig={'Memory':P.MEMORY[r]},Config={'Cmd':list(P.COMMANDS[r])}) for r in B.ROLES}
  authority=SimpleNamespace(signed=lambda p:(doc,rows,(True,True)),inspect=lambda _,r:self.img[r])
  self.assertEqual(V.normal_incumbent_profile(authority,proof),P.sha(P.canon(self.profile)))
  rows['broker']['HostConfig']['Memory']=1
  with self.assertRaises(ValueError):V.normal_incumbent_profile(authority,proof)
  self.labels.pop('net.dawn.broker-capability')
  self.assertEqual(V.normal_incumbent_profile(authority,proof),'legacy')
 def create_fixture(self):
  with self.pins():target=self.resolve()
  release=target['release'];slot='green';layout=self.layout;opts=['--memory','192m','--mount','type=bind,src=/var/lib/dawn-api/pg-socket,dst=/pg,readonly']
  retained={'slot':slot,'roles':{r:dict(container_id=format(i+1,'064x'),config=release['broker_config' if r=='broker' else 'api_config']) for i,r in enumerate(B.ROLES)}}
  old={r:x['container_id'] for r,x in retained['roles'].items()}
  rows={r:dict(Id=cid,Image=retained['roles'][r]['config'],Name='/fixture-'+r,Config=dict(Labels={}),Mounts=layout[r]['Mounts'],State=dict(Running=False,Pid=0,Restarting=False,Status='exited')) for r,cid in old.items()}
  ops=SimpleNamespace(checked=lambda:None,read=lambda:{},pair=lambda:({'api':'blue'},None,None))
  auth=SimpleNamespace(signed_inactive_observation=lambda *a,**kw:({},rows,(False,False),{}),inspect=lambda _,id:next(x for x in rows.values() if x['Id']==id))
  leg=SimpleNamespace(options=lambda *a,**kw:(opts,['old-command']),snapshot=lambda:layout)
  obj=V.NormalBuilder(ops,auth,leg,self.raw,None);obj.normal_slot=slot;obj.bound=target;obj.layout=layout;obj._named=lambda _:old
  obj.gate=lambda:None;obj.verify_normal_release=lambda v:True;obj.normal_created_rows=lambda *a:{}
  calls=[]
  def docker(*args,**kw):
   calls.append(args)
   if args[0]=='create':return (format(100+len(calls),'064x')+'\n').encode()
   return b''
  obj.docker=docker
  invoke=lambda:obj.create_stopped(slot,release,retained,lambda r,o:obj.exact_normal_options(r,o,layout,target))
  return obj,auth,rows,calls,invoke
 def test_actual_create_uses_signed_both_opts_and_cmd(self):
  obj,auth,rows,calls,invoke=self.create_fixture();result=invoke()
  self.assertEqual(len(result),7)
  for role,args in zip(B.ROLES,[a for a in calls if a[0]=='create']):
   self.assertEqual(args[-len(P.COMMANDS[role]):],P.COMMANDS[role]);self.assertEqual(args[args.index('--memory')+1],str(P.MEMORY[role]//1048576)+'m')
  self.assertFalse(any('old-command' in a for a in calls))
 def test_late_singleton_status_drift_never_deletes_that_role(self):
  for role in V.JOBS:
   for status in ('created','removing','dead','nonsense',None):
    for drift_read in (1,2):
     with self.subTest(role=role,status=status,drift_read=drift_read):
      obj,auth,rows,calls,invoke=self.create_fixture();cid=rows[role]['Id'];original=auth.inspect;reads=0
      def inspect(kind,ident):
       nonlocal reads
       row=copy.deepcopy(original(kind,ident))
       if ident==cid:
        reads+=1
        if reads==drift_read:row['State']['Status']=status
       return row
      auth.inspect=inspect
      with self.assertRaisesRegex(RuntimeError,'INACTIVE_PROCESS_STATE|RETAINED_STOP'):invoke()
      self.assertNotIn(('rm',cid),calls);self.assertFalse(any(a[0]=='create' for a in calls))
 def test_builder_hard_off(self):
  obj=V.NormalBuilder(None,None,None,b'',None)
  with self.assertRaises(RuntimeError):obj.gate()
if __name__=='__main__':unittest.main()
