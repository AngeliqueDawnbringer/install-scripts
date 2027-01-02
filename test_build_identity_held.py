"""Register the held build-identity projection in the existing offline checks."""
import hashlib,re,subprocess,sys,unittest
from pathlib import Path

class BuildIdentityHeld(unittest.TestCase):
    def test_exact_held_projection_normal_and_optimized(self):
        root=Path(__file__).resolve().parent/'build-identity-held'
        self.assertEqual(hashlib.sha256((root/'build_identity.py').read_bytes()).hexdigest(),'82accbee1cf90264e5ad92eb69ee899a8901f652d97e690ba2125f1f2fdaf774')
        self.assertEqual(hashlib.sha256((root/'test_build_identity.py').read_bytes()).hexdigest(),'b01b50096d8b1db761788815e05cbe84ba1dca2056ccb525a51f5b3bc6d81605')
        self.assertEqual(hashlib.sha256((root/'README.md').read_bytes()).hexdigest(),'92e3130a10ec0f225a61931cb47027d444c377be121b5fdf5d8a4f07363f4d0c')
        code="import sys,runpy; p=sys.argv.pop(1); sys.path.insert(0,p); runpy.run_path(p+'/test_build_identity.py',run_name='__main__')"
        for flags in (['-I','-B'],['-I','-OB']):
            with self.subTest(flags=flags):
                result=subprocess.run([sys.executable,*flags,'-c',code,str(root)],cwd=root,capture_output=True,text=True,timeout=30)
                self.assertEqual(result.returncode,0)
                self.assertIsNotNone(re.search(r'^Ran 15 tests? in [0-9.]+s$',result.stderr,re.M))
                self.assertTrue(result.stderr.rstrip().endswith('OK'))
                self.assertEqual(result.stdout,'')
