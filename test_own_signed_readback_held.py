"""Register held own signed readback projection in existing offline checks."""
import hashlib,re,subprocess,sys,unittest
from pathlib import Path

class OwnSignedReadbackHeld(unittest.TestCase):
    def test_exact_held_own_signed_readback_normal_and_optimized(self):
        root=Path(__file__).resolve().parent/'own-signed-readback-held'
        self.assertEqual(hashlib.sha256((root/'own_signed_readback.py').read_bytes()).hexdigest(),'93c198b25d691a5698a569dec2d96e069036b0cbee077352afe36a10344113d6')
        self.assertEqual(hashlib.sha256((root/'test_own_signed_readback.py').read_bytes()).hexdigest(),'c40ec8b82d4dfae4e36dfb7d320ea0e7b753d7463345b475eb2bc48fe7038b86')
        self.assertEqual(hashlib.sha256((root/'README.md').read_bytes()).hexdigest(),'2ec6e3b0bc3b0d5fbeb981200fa285ecaf0d82d67bf6c0811403307ed6ee2e80')
        code="import sys,runpy; p=sys.argv.pop(1); sys.path.insert(0,p); runpy.run_path(p+'/test_own_signed_readback.py',run_name='__main__')"
        for flags in (['-I','-B'],['-I','-OB']):
            with self.subTest(flags=flags):
                result=subprocess.run([sys.executable,*flags,'-c',code,str(root)],cwd=root,capture_output=True,text=True,timeout=60)
                self.assertEqual(result.returncode,0,result.stderr[-2000:])
                self.assertIsNotNone(re.search(r'^Ran 12 tests? in [0-9.]+s$',result.stderr,re.M))
                self.assertTrue(result.stderr.rstrip().endswith('OK'))
                self.assertEqual(result.stdout,'')
