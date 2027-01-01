import contextlib,importlib.util,tempfile,unittest,sys
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
ROOT=Path(__file__).parent
sys.path.insert(0,str(ROOT/'normal-controller-v1'))
spec=importlib.util.spec_from_file_location('fixture_adoption',ROOT/'normal-adopt.py');A=importlib.util.module_from_spec(spec);spec.loader.exec_module(A)
import normal_runtime as U
class Tests(unittest.TestCase):
 def test_different_valid_post_prefetch_state_or_edge_no_mutation(self):
    data={p.name:p.read_bytes() for p in (ROOT/'normal-controller-v1').iterdir()}
    new=(ROOT/'normal-roll.py').read_bytes();old=b'legacy source'
    expected=dict(schema='api-normal-stage-authority-v1',mode='NORMAL_UPGRADE',initial_state_sha256='a'*64,source={'manifest_sha256':'b'*64},mount_plan_sha256='c'*64,target={'receipt_sha256':A.NORMAL_RECEIPT_SHA},activation_authorized=False,publication_authorized=False,source_controller_applied=False)
    for variant in ('state','edge'):
      with self.subTest(variant=variant),tempfile.TemporaryDirectory() as td:
        root=Path(td);source=root/'roll.py';state=root/'state.json';source.write_bytes(old);state.write_bytes(b'current state')
        actual=dict(expected,**({'initial_state_sha256':'d'*64} if variant=='state' else {'source':{'manifest_sha256':'e'*64}}))
        local=SimpleNamespace(read=lambda p:p.read_bytes(),exists=lambda p:p.exists())
        @contextlib.contextmanager
        def locks():yield (1,2,3,4),lambda x:None
        adapter=SimpleNamespace(held_app_locks=locks,LOCKS=('a','b','c','d'))
        adopter=SimpleNamespace(STATE=state,CURRENT=source,OLD=A.sha(old),paused=lambda l:None,stage_locked=lambda *a:(_ for _ in ()).throw(AssertionError('source mutation')))
        def prove(*args):args[-1]();return actual
        with patch.object(A,'READY',True),patch.object(U,'READY',True),patch.object(U,'SOURCE_INTENT',root/'normal-intent'),patch.object(U,'SOURCE_COMMITTED',root/'normal-complete'),patch.object(U,'OPTIONAL_INTENT',root/'optional-intent'),patch.object(U,'OPTIONAL_COMMITTED',root/'optional-complete'),patch.object(A.R,'normal_check_locked',side_effect=prove):
          with self.assertRaisesRegex(RuntimeError,'PREFETCH_REPROOF_DRIFT'):A.commission(None,None,None,None,adapter,None,None,root,local,adopter,None,None,lambda:None,data['normal-target-receipt.json'],new,data,expected)
        self.assertEqual(source.read_bytes(),old);self.assertEqual({p.name for p in root.iterdir()},{'roll.py','state.json'})
