import sys,types,unittest,io,contextlib,hashlib,json
from unittest.mock import patch
import normal_edge_current as X
def raw(v):return json.dumps(v,sort_keys=True,separators=(',',':')).encode()
def h(v):return hashlib.sha256(v).hexdigest()
M=raw(dict(archive_sha256='1'*64,source_carrier='sha256:'+'2'*64))
C=raw(dict(manifest_sha256=h(M),carrier='sha256:'+'2'*64,source_order=[1,1]))
W=raw(dict(order=[1,1]))
P=dict(manifest_sha256=h(M),archive_sha256='1'*64,marker_sha256=h(C),water_sha256=h(W))
PATH='/var/lib/dawn-rollout/api/typed-controller-v1/edge-reader.py'
READER="""import pathlib,hashlib,json,sys
PKG=pathlib.Path('/var/lib/dawn-rollout/api/typed-controller-v1')
DATA=pathlib.Path('/private-projection')
from actual_test_seam import M,C,W,events,drift
def raw(v):return json.dumps(v,sort_keys=True,separators=(',',':')).encode()
def strict(b):return json.loads(b)
def sha(b):return hashlib.sha256(b).hexdigest()
def need(x):
 if not x:raise RuntimeError('HOLD')
def order(v):return tuple(v)
def read(p,n):
 if p.name=='normal-source-current.json':return C
 if p.name=='normal-source-water.json':return raw(dict(order=[2,1])) if drift and 'effect' in events else W
 raise RuntimeError('FOREIGN')
def verify_source(fence):fence();events.append('verified');return ('root',M,{})
def main():
 fence=lambda:None
 verify_source(fence)
 if sys.argv[1]!='pair':events.append('effect')
 verify_source(fence)
 print(raw([{'api':'blue'},{},{}]).decode())
"""
class Case(unittest.TestCase):
 def execute(self,mode,expected=P,drift=False):
  seam=types.ModuleType('actual_test_seam');seam.M=M;seam.C=C;seam.W=W;seam.events=[];seam.drift=drift;self.events=seam.events
  out=io.StringIO();inp=types.SimpleNamespace(buffer=io.BytesIO(READER.encode()))
  args=['-c',PATH,h(READER.encode())]
  if mode=='action':args+=[raw(expected).decode(),'route-commit','--request','/fixture']
  with patch.dict(sys.modules,{'actual_test_seam':seam}),patch.object(sys,'argv',args),patch.object(sys,'stdin',inp),contextlib.redirect_stdout(out):
   exec(X.ACTION_LOADER if mode=='action' else X.PAIR_LOADER,{})
  return json.loads(out.getvalue())
 def test_pair_and_action(self):
  self.assertEqual(self.execute('pair')['source_proof'],P);self.assertEqual(self.events,['verified','verified'])
  self.execute('action');self.assertEqual(self.events,['verified','effect','verified'])
 def test_wrong_parent_before_effect(self):
  with self.assertRaises(RuntimeError):self.execute('action',dict(P,marker_sha256='9'*64))
  self.assertEqual(self.events,['verified'])
 def test_after_effect_mismatch_holds(self):
  with self.assertRaises(RuntimeError):self.execute('action',drift=True)
  self.assertEqual(self.events,['verified','effect','verified'])
if __name__=='__main__':unittest.main()
