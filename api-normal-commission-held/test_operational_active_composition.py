
import ast,base64,contextlib,copy,hashlib,io,json,subprocess,sys,tempfile,types
from pathlib import Path
from unittest.mock import patch
import normal_receive as R,normal_authority as A,stage_builder as SB,signed_authority as SA
import api_route_authority_v3 as V,api_route_contract as AC,broker_mounts as B
root=Path(__file__).parent;members=root/'normal-controller-v1'
receipt=json.loads((members/'normal-target-receipt.json').read_bytes());doc=json.loads(base64.b64decode(receipt['release_payload']))
car=receipt['carrier'];ref=car['name']+'@'+car['digest'];roles=tuple(AC.HTTP)+AC.JOBS
entry=types.ModuleType('fixture_outer');entry.__file__=str(root/'normal-entry.py');exec(compile(Path(entry.__file__).read_bytes(),entry.__file__,'exec'),entry.__dict__)
def need(ok):
 if not ok:raise RuntimeError('FIXTURE_ASSERTION')
raw=lambda v:json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
tree=ast.parse((members/'normal_receive.py').read_text())
observe=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=='observe')
def scenario(active,variant):
 other='green' if active=='blue' else 'blue';version=doc['version'];ids={};containers={}
 ari,bri=receipt['roles'][:2];config=ari['config_id']
 need(config==bri['config_id'])
 image={'Id':config,'RepoDigests':[x['name']+'@'+x['digest'] for x in (ari,bri)],'Config':{'Labels':{'org.opencontainers.image.revision':doc['sha'],'org.opencontainers.image.source':'https://github.com/'+doc['repo']}}}
 carrier={'Id':car['config_id'],'RepoDigests':[ref],'Config':{'Labels':{'net.dawn.release':receipt['release_payload'],'net.dawn.signature':receipt['release_signature']}}}
 for slot in ('blue','green'):
  ids[slot]={}
  for i,role in enumerate(roles):
   cid=hashlib.sha256((slot+role).encode()).hexdigest();ids[slot][role]=cid
   run=role in AC.HTTP or slot==active;uid=V.ROLE_UID[role];gid=33 if role in AC.HTTP else uid
   command=['gunicorn','unix:/socket/http.sock',V.ROLE_APP[role]] if role in AC.HTTP else ['python3','tasks.py',{'observer':'observe','issuer':'issue'}[role]]
   containers[cid]={'Id':cid,'Image':config,'Name':'/'+AC.container_name(slot,role),'Config':{'Labels':{'net.dawn.slot':'api-'+slot},'User':f'{uid}:{gid}','Entrypoint':[],'Cmd':command},'State':{'Running':run,'Restarting':False,'Pid':100+i if run else 0,'Health':{'Status':'healthy'} if role in AC.HTTP else {},'Status':'running' if run else 'exited'},'Mounts':[{'Type':'bind','Source':B.API_ROOT+'/'+slot+'/'+role,'Destination':'/socket','RW':True}] if role in AC.HTTP else []}
 state={'active':active,'previous':other,'order':[doc['run'],doc['attempt']],'versions':{active:version,other:version},'ids':{active:[config,config],other:[config,config]}}
 if variant=='active_public_stopped':containers[ids[active]['public']]['State'].update(Running=False,Pid=0,Status='exited',Health={'Status':'unhealthy'})
 elif variant=='active_observer_stopped':containers[ids[active]['observer']]['State'].update(Running=False,Pid=0,Status='exited')
 elif variant=='active_broker_foreign_image':containers[ids[active]['broker']]['Image']='sha256:'+'1'*64
 elif variant=='active_broker_socket':containers[ids[active]['broker']]['Mounts'][0]['Source']='/foreign'
 elif variant=='active_no_version':state['versions'][active]='2027.01.01-001.1'
 elif variant=='active_signature':carrier['Config']['Labels']['net.dawn.signature']=base64.b64encode(b'0'*64).decode()
 elif variant in ('retained_review_stopped','retained_review_ambiguous'):containers[ids[other]['review']]['State'].update(Running=False,Pid=0,Status='exited',Health={'Status':'unhealthy'})
 if variant=='retained_review_ambiguous':containers[ids[other]['review']]['State']['Pid']=999
 elif variant=='retained_issuer_running':containers[ids[other]['issuer']]['State'].update(Running=True,Pid=123,Status='running')
 events=[]
 def runner(args,**kw):
  need(args[0]=='docker')
  a=args[1:];events.append(tuple(a))
  if a[0]=='ps':
   name=a[-1].removeprefix('name=^/').removesuffix('$');hits=[cid for cid,row in containers.items() if row['Name']=='/'+name]
   out=('\n'.join(hits)+'\n').encode()
  elif a[:2]==['image','ls']:out=raw({'Repository':car['name'],'Digest':car['digest']})+b'\n'
  elif a[:2]==['container','inspect']:out=raw([containers[a[-1]]])
  elif a[:2]==['image','inspect']:out=raw([carrier if a[-1]==ref else image])
  else:raise RuntimeError('unexpected fixture operation')
  return types.SimpleNamespace(stdout=out,returncode=0)
 def verify(key,body,sig):
  need(key==V.API_POLICY['key'])
  with tempfile.TemporaryDirectory() as td:
   t=Path(td);(t/'der').write_bytes(base64.b64decode(receipt['signer_public_der']));(t/'body').write_bytes(body);(t/'sig').write_bytes(sig)
   p=subprocess.run(['/usr/bin/openssl','pkeyutl','-verify','-rawin','-pubin','-keyform','DER','-inkey',str(t/'der'),'-in',str(t/'body'),'-sigfile',str(t/'sig')],env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},capture_output=True,timeout=10)
   return p.returncode==0
 ops=types.SimpleNamespace(checked=lambda:None,read=lambda:copy.deepcopy(state),pair=lambda:[{'api':other if variant=='selected_drift' else active}],broker_snapshot=lambda:{})
 auth=A.build_authority(SA,lambda _:None,runner)
 builder=SB.Builder(ops,auth,None,runner=runner)
 # The only nonproof boundaries are synthetic source/Edge/vault namespace
 # and snapshot callbacks. Actual packed candidate search, typed signed,
 # role verifier, Ed25519 verification, IDs, mounts and jobs are real code.
 def stage(name):R.stage(name)
 env=vars(R).copy();env.update(stage=stage,source_stable=lambda:None,fresh=types.SimpleNamespace(fresh_edge_identity=lambda a:'edge',PACKAGE='pkg'),edge='edge',adapter=types.SimpleNamespace(raw=raw,strict=json.loads),before=raw(state),ops=ops,builder=builder,authority=auth,expected={k:'a'*64 for k in ('manifest_sha256','marker_sha256','water_sha256')},expected_pair=[b'pair'],lock=lambda:None)
 exec(compile(ast.Module(body=[observe],type_ignores=[]),'exact-packed-observe','exec'),env)
 with patch.object(SA,'verify_key',side_effect=verify),patch.object(A.time,'time',return_value=doc['time']+1),patch.object(auth,'enrollment_observation',return_value={'state':'not-commissioned'}):
  if variant in ('good','retained_review_stopped'):
   with contextlib.redirect_stdout(io.StringIO()):result=env['observe']()
   need(result['active']['slot']==active and result['retained']['slot']==other and result['active_jobs']==[True,True] and result['retained_jobs']==[False,False])
   need(len([a for a in events if a[:2]==('image','ls')])==2)
  else:
   expected={'active_public_stopped':('OBSERVE_ACTIVE_PROOF','SIGNED_HTTP_HEALTH_PUBLIC'),'active_observer_stopped':('OBSERVE_ACTIVE_PROOF','ACTIVE_SINGLETON_STATE'),'active_broker_foreign_image':('OBSERVE_ACTIVE_PROOF','SIGNED_IMAGE_IDENTITY'),'active_broker_socket':('OBSERVE_ACTIVE_PROOF','SIGNED_SOCKET_MOUNT_BROKER'),'active_no_version':('OBSERVE_ACTIVE_PROOF','ACTIVE_NO_VERSION_MATCH'),'active_signature':('OBSERVE_ACTIVE_PROOF','SIGNED_SIGNATURE'),'retained_review_ambiguous':('OBSERVE_RETAINED_PROOF','SIGNED_HTTP_HEALTH_REVIEW'),'selected_drift':('OBSERVE_EDGE_VECTOR','ROUTE'),'retained_issuer_running':('OBSERVE_RETAINED_PROOF','RETAINED_SINGLETON_STATE')}[variant]
   def main(args):
    entry.CURRENT_STAGE='VERIFIED_LOCAL_SOURCE_AND_TARGET';entry.sys.argv=['candidate-roll.py','api','status'];env['observe']()
   with patch.dict(sys.modules,{'normal_receive':R}),patch.object(entry,'main',side_effect=main),patch.object(sys,'argv',[entry.__file__,'--check','--debug']),contextlib.redirect_stdout(io.StringIO()) as out:
    try:entry.entrypoint()
    except SystemExit as exc:
     msg=str(exc);need('stage='+expected[0]+'; reason='+expected[1] in msg and 'no apply, role, pointer or timer action; no pull' in msg and 'PASS' not in msg and 'PRIVATE' not in msg)
    else:raise RuntimeError('unexpected proof')
   need('DEBUG API_NORMAL_RECEIVE RuntimeError' in out.getvalue() and 'PASS_API_NORMAL_READ_ONLY_RECEIVE' not in out.getvalue())
import unittest
class ActiveComposition(unittest.TestCase):
 def test_both_slots(self):
  for active in ('blue','green'):
   for v in ('good','active_public_stopped','active_observer_stopped','active_broker_foreign_image','active_broker_socket','active_no_version','active_signature','retained_review_stopped','retained_review_ambiguous','retained_issuer_running','selected_drift'):
    with self.subTest(active=active,variant=v):scenario(active,v)

 def test_actual_entry_invocation_capture_and_commission_hold(self):
  before=entry.CURRENT_STAGE
  try:
   entry.CURRENT_STAGE='OBSERVE_ACTIVE_PROOF'
   def fail(args):
    entry.sys.argv=['candidate-roll.py','api','status']
    raise RuntimeError('API_NORMAL_PLAN_ACTIVE_NO_VERSION_MATCH')
   for command,last in (('--check','; no pull'),('--commission','; immutable cache may have been fetched')):
    with patch.object(entry,'main',side_effect=fail),patch.object(sys,'argv',[entry.__file__,command,'--debug']),contextlib.redirect_stdout(io.StringIO()) as out,self.assertRaises(SystemExit) as exc:entry.entrypoint()
    self.assertTrue(str(exc.exception).endswith(last));self.assertIn('reason=ACTIVE_NO_VERSION_MATCH',str(exc.exception));self.assertEqual(out.getvalue(),'DEBUG API_NORMAL_RECEIVE RuntimeError\n')
   entry.SELF_RAW=Path(entry.__file__).read_bytes();entry.SELF_SHA=hashlib.sha256(entry.SELF_RAW).hexdigest()
   with patch.object(entry.os,'geteuid',return_value=0),patch.object(sys,'argv',[entry.__file__,'--commission','--debug']),patch.object(entry,'run_verified',side_effect=AssertionError('unexpected host read')),self.assertRaisesRegex(SystemExit,'SOURCE_COMMISSION_NOT_AUTHORIZED'):entry.entrypoint()
  finally:entry.CURRENT_STAGE=before
