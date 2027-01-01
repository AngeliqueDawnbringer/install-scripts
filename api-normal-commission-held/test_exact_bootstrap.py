"""Disposable current wrapper unpack, no main call or production host."""
import hashlib,os,pathlib,subprocess,tempfile,types,unittest
ROOT=pathlib.Path(__file__).resolve().parent
WRAPPER_SHA='c31019c550a9d345d9095b7a80a45e5635313d6d13b10002921128c2ac06b03f'
def sha(b):return hashlib.sha256(b).hexdigest()
class Tests(unittest.TestCase):
 def test_exact_v16_protected_legacy_outer_pins(self):
    # Test-only explicit source; hash must match approved V16 bytes before shell execution.
    path=pathlib.Path(os.environ.get('DAWN_TEST_INSTALLER_PATH',str(ROOT.parent/'install-app-route.sh')))
    source=path.read_bytes();self.assertEqual(sha(source),WRAPPER_SHA)
    self.assertTrue(source.endswith(b'main "$@"\n'))
    p=ROOT/'normal-entry.py';entry=types.ModuleType('fixture_commission_entry');entry.__file__=str(p);exec(compile(p.read_bytes(),str(p),'exec'),entry.__dict__)
    with tempfile.TemporaryDirectory() as td,tempfile.TemporaryDirectory() as wd:
        root=pathlib.Path(td);script=pathlib.Path(wd)/'fixture.sh'
        script.write_bytes(source.rsplit(b'main "$@"\n',1)[0]+b'unpack_api "$1"\nunpack_api_receive_held "$1"\nunpack_api_fresh_receive "$1"\n')
        p=subprocess.run(['/bin/bash',str(script),td],env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},capture_output=True,timeout=30)
        self.assertEqual(p.returncode,0,p.stderr)
        pkg=ROOT/'normal-controller-v1'
        for old,new in [('candidate-roll.py','legacy-loader.py'),('api-receive-check.py','legacy-receive-base.py'),('fresh-receive/check.py','legacy-receive-fresh.py')]:
            self.assertEqual((root/old).read_bytes(),(pkg/new).read_bytes())
        for n,h in entry.MEMBERS.items():self.assertEqual(sha((root/'fresh-receive'/n).read_bytes()),h)
        for n in ('capacity_profile.py','receive_target.py','first_target.py'):
            self.assertEqual((root/'fresh-receive'/n).read_bytes(),(pkg/n).read_bytes())
