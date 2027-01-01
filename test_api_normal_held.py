import hashlib,os,subprocess,tempfile,unittest
from pathlib import Path
class NormalReceiveHeld(unittest.TestCase):
    def test_exact_readonly_package(self):
        path=Path(__file__).with_name('install-app-route.sh')
        source=path.read_text()
        expected={'normal_plan.py': '7c729080ec7fa87a22a833098d05829df27e3cac09b82ed5b371762c654bae10', 'normal_authority.py': '0599d462491ca94ba98a7c1c37f0ceeadd9dd906b91a55b9bdb8f831bf648a82', 'normal_receive.py': '0cdc308dcbebc1d7d94ea6c42e846441805f9e1d417a40dc72788363c8ef5f88', 'normal-entry.py': 'f37955ac81ed86a394223616d9873a165c7ba340ecfb17c6c4a7dc41019c6a68'}
        with tempfile.TemporaryDirectory() as td,tempfile.TemporaryDirectory() as wd:
            script=Path(wd)/'fixture.sh'
            script.write_text(source.rsplit('main "$@"\n',1)[0]+'unpack_api_normal_held "$1"\n')
            run=subprocess.run(['/bin/bash',str(script),td],env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},capture_output=True,timeout=30)
            self.assertEqual(run.returncode,0,run.stderr)
            members=Path(td)/'normal-receive'
            self.assertEqual({p.name for p in members.iterdir()},set(expected))
            for n,h in expected.items(): self.assertEqual(hashlib.sha256((members/n).read_bytes()).hexdigest(),h)
            self.assertNotIn('normal_apply.py',expected)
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
