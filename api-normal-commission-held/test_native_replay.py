import os,pathlib,shutil,tempfile,unittest
from unittest.mock import patch
import native_replay as R
class Tests(unittest.TestCase):
 def test_exact_native_source_assembly_no_docker(self):
    wrapper=pathlib.Path(os.environ['DAWN_TEST_INSTALLER_PATH'])
    fixture=pathlib.Path(os.environ['DAWN_TEST_NATIVE_FIXTURE_DIR'])
    with tempfile.TemporaryDirectory() as td:
        root=pathlib.Path(td);shutil.copyfile(wrapper,root/'install-app-route.sh')
        d=root/'api-normal-controller-held';d.mkdir()
        for name in R.FIXTURE_PINS:shutil.copyfile(fixture/name,d/name)
        with R.prepare(root) as (work,env):
            self.assertEqual(R.sha((work/'candidate/normal-target-receipt.json').read_bytes()),'7615df949ace65934c73ebd04540d360097bbc02fc525ab60de8b4611557d760')
            self.assertEqual(R.sha((work/'candidate/native_normal_lifecycle.py').read_bytes()),R.FIXTURE_PINS['native_normal_lifecycle.py'])
            self.assertIn(str(work/'candidate'),env['PYTHONPATH'])
        (d/'native_normal_lifecycle.py').write_bytes(b'foreign')
        with self.assertRaises(RuntimeError):
            with R.prepare(root):self.fail('unverified fixture imported')
 def test_nonhosted_refuses_before_unpack(self):
    with patch.dict(os.environ,{},clear=True),patch.object(R,'prepare',side_effect=AssertionError('unexpected unpack')):
        with self.assertRaises(RuntimeError):R.native(pathlib.Path('/not-used'))
