import hashlib,os,subprocess,tempfile,unittest
from pathlib import Path
class NormalReceiveHeld(unittest.TestCase):
    def test_exact_readonly_package(self):
        path=Path(__file__).with_name('install-app-route.sh')
        source=path.read_text()
        expected={'normal_receive.py': '1a19079384d0327a977da887bc7162fe9787555db9fb2306cfb8423910ebbd84', 'normal_plan.py': '38a6dc891d4d569f78ec59e505055935f3777e31993c4d2cdf08719694a20223', 'normal_authority.py': 'f52355942c215ff310e68e87fc62787f82db691e2c284bb0b6e3611ce422dc81', 'normal_apply.py': 'e1fb9f317fc3cddf4ed6ddd5b9594a7abeb9cd14c023f6253d49fe6d6fab8a94', 'normal_builder.py': '4a7502f6ab5889433eec10e1aa702b2c9138f0b49ab83ce71b67004180e0dc9e', 'normal_target.py': 'd8a8e8616bc62b1060811f51ba412cb7b03dd3589ad48743a0cac629b7d4f3dc', 'normal-entry.py': '10180ff803f2fdc44b272a2d45523aa3b95737e99313567eef95323ecd8b7a98'}
        with tempfile.TemporaryDirectory() as td,tempfile.TemporaryDirectory() as wd:
            script=Path(wd)/'fixture.sh'
            script.write_text(source.rsplit('main "$@"\n',1)[0]+'unpack_api_normal_held "$1"\n')
            run=subprocess.run(['/bin/bash',str(script),td],env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},capture_output=True,timeout=30)
            self.assertEqual(run.returncode,0,run.stderr)
            members=Path(td)/'normal-receive'
            self.assertEqual({p.name for p in members.iterdir()},set(expected))
            for n,h in expected.items(): self.assertEqual(hashlib.sha256((members/n).read_bytes()).hexdigest(),h)
            self.assertIn('normal_apply.py',expected)
            self.assertNotIn(b"load('normal_apply'",(members/'normal-entry.py').read_bytes())
            r=subprocess.run(['/usr/bin/python3','-I','-B',str(members/'normal-entry.py')],capture_output=True,timeout=10)
            self.assertEqual(r.returncode,1)
            self.assertEqual(r.stderr,b'HOLD_API_NORMAL_SIGNED_CONTRACT_REQUIRED\n')
    def test_selectors_hard_off(self):
        path=Path(__file__).with_name('install-app-route.sh')
        for action,msg in [('--receive-check-normal',b'HOLD_API_NORMAL_SIGNED_CONTRACT_REQUIRED'),('--apply-normal',b'HOLD_API_NORMAL_APPLY_NOT_COMMISSIONED')]:
            for args in [[],['--debug'],['--verbose']]:
                with self.subTest(action=action,args=args):
                    r=subprocess.run(['/bin/bash',str(path),'api',action,*args],env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},capture_output=True,timeout=10)
                    self.assertEqual(r.returncode,1);self.assertEqual(r.stdout,b'');self.assertIn(msg,r.stderr)
        for args in [['--invalid'],['--debug','--verbose']]:
            r=subprocess.run(['/bin/bash',str(path),'api','--receive-check-normal',*args],capture_output=True,timeout=10)
            self.assertEqual(r.returncode,2)
if __name__=='__main__':unittest.main()
