import importlib.util,json,subprocess,sys,types,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).parent
sys.path.insert(0,str(ROOT/'normal-controller-v1'))
spec=importlib.util.spec_from_file_location('fixture_prefetch',ROOT/'normal-prefetch.py');M=importlib.util.module_from_spec(spec);spec.loader.exec_module(M)
import normal_target as T
import capacity_profile as P
class Tests(unittest.TestCase):
 def setUp(self):
    self.raw=(ROOT/'normal-controller-v1/normal-target-receipt.json').read_bytes();self.r=json.loads(self.raw);self.calls=[]
    c=self.r['carrier'];roles=self.r['roles'];self.refs=[c['name']+'@'+c['digest'],*[x['name']+'@'+x['digest'] for x in roles[:2]]]
    p=dict(schema='api-runtime-profile-v1',revision=self.r['revision'],compose_blob=T.COMPOSE_BLOB,roles={k:dict(memory_bytes=P.MEMORY[k],command=list(P.COMMANDS[k])) for k in P.ROLES})
    labels={'org.opencontainers.image.revision':self.r['revision'],'net.dawn.broker-capability':'drone0-private-bootstrap-code-support-v1',P.LABEL:P.canon(p).decode()}
    carrier=dict(Id=c['config_id'],RepoDigests=[self.refs[0]],Config=dict(Labels={'net.dawn.release':self.r['release_payload'],'net.dawn.signature':self.r['release_signature']}))
    image=dict(Id=roles[0]['config_id'],RepoDigests=self.refs[1:],Config=dict(Labels=labels))
    self.images={self.refs[0]:carrier,self.refs[1]:image,self.refs[2]:image,roles[0]['config_id']:image};self.missing=set();self.inspect_failure=False;self.list_failure=False
    self.first=dict(schema='api-normal-cache-preflight-v1',mode='NORMAL_UPGRADE',initial_state_sha256='a'*64,incumbent_order=[1,1],mount_plan_sha256='b'*64,source={'manifest_sha256':'c'*64},activation_authorized=False,publication_authorized=False)
    self.result=dict(schema='api-normal-stage-authority-v1',mode='NORMAL_UPGRADE',initial_state_sha256='a'*64,mount_plan_sha256='b'*64,source=self.first['source'],target={'receipt_sha256':T.RECEIPT_SHA},activation_authorized=False,publication_authorized=False,source_controller_applied=False)
 def runner(self,args,**kw):
    self.calls.append(args);self.assertEqual(args[0],'/usr/bin/docker');self.assertEqual(kw['env'],M.L.ENV)
    if args[1:3]==['image','ls']:
      if self.list_failure:raise subprocess.CalledProcessError(1,args,stderr=b'permission denied')
      repo=args[-1];items=[]
      for ref in self.refs:
        if ref.startswith(repo+'@') and ref not in self.missing:items.append(dict(Repository=repo,Digest=ref.rsplit('@',1)[1],ID=self.images[ref]['Id']))
      return types.SimpleNamespace(stdout=b'\n'.join(json.dumps(x).encode() for x in items))
    if args[1]=='pull':
      self.assertIn(args[2],self.refs);self.missing.discard(args[2]);return types.SimpleNamespace(stdout=b'')
    if self.inspect_failure:raise subprocess.CalledProcessError(1,args,stderr=b'permission denied')
    if args[3] in self.missing:raise subprocess.CalledProcessError(1,args)
    return types.SimpleNamespace(stdout=json.dumps([self.images[args[3]]]).encode())
 def prepare(self,full=None):
    return M.prepare(self.raw,lambda:self.first,lambda a:self.assertEqual(a,self.first),full or (lambda:self.result),self.runner,lambda:self.r['observed_at'])
 def test_held_no_docker(self):
    with self.assertRaises(RuntimeError):self.prepare()
    self.assertFalse(self.calls)
 def test_automatic_missing_only_and_full_reproof(self):
    self.missing={self.refs[0],self.refs[2]};seen=[]
    with patch.object(M,'READY',True),patch.object(M,'verify_key',return_value=True):
      r,c=self.prepare(lambda:(seen.append(True),self.result)[1])
    self.assertEqual([x[2] for x in self.calls if x[1]=='pull'],[self.refs[0],self.refs[2]])
    self.assertEqual(seen,[True]);self.assertEqual(r,self.result);self.assertFalse(c['activation_authorized'])
 def test_cached_no_pull_and_drift_hold(self):
    with patch.object(M,'READY',True),patch.object(M,'verify_key',return_value=True):
      with self.assertRaises(RuntimeError):self.prepare(lambda:dict(self.result,initial_state_sha256='f'*64))
    self.assertFalse([x for x in self.calls if x[1]=='pull'])
 def test_foreign_returned_config_no_pull(self):
    self.images[self.refs[0]]['Id']='sha256:'+'f'*64
    with patch.object(M,'READY',True),patch.object(M,'verify_key',return_value=True),self.assertRaises(RuntimeError):self.prepare()
    self.assertFalse([x for x in self.calls if x[1]=='pull'])

 def test_arbitrary_cli_error_never_pulls(self):
    for kind in ('inspect_failure','list_failure'):
      self.calls=[];setattr(self,kind,True)
      with self.subTest(kind=kind),patch.object(M,'READY',True),patch.object(M,'verify_key',return_value=True),self.assertRaises(subprocess.CalledProcessError):self.prepare()
      self.assertFalse([x for x in self.calls if x[1]=='pull']);setattr(self,kind,False)
