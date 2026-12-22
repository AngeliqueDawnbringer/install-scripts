"""Simulate deployment without using the host Docker daemon or network."""
from pathlib import Path
import tempfile,unittest,os
from unittest.mock import patch,Mock
import runpy
poll=runpy.run_path(str(Path(__file__).with_name('site.py')))['poll']
g=poll.__globals__

class Stage(unittest.TestCase):
    def simulate(self,scenario):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d)
            rev=g['REV']
            target=rev if scenario=='unchanged' else '1'*40
            for key in ['deploy','ready','.managed']: (base/key).touch()
            (base/'website-revision').write_text(rev)
            (base/rev).mkdir()
            def cmd(*args,**kw):
                if 'diff' in args:return ('stack/compose.yaml' if scenario=='blocked' else 'views/home.php')+'\0'
                if 'archive' in args:(Path(args[5].split('=',1)[1])).touch()
            calls=Mock(side_effect=cmd)
            checks=Mock(side_effect=[RuntimeError('test'),None] if scenario=='failure' else None)
            with patch.dict(os.environ), patch.dict(g,BASE=base,SRC=base/rev,KEY=base/'deploy',checkout=Mock(),
                read=Mock(side_effect=[target,'web','cache','127.0.0.1:18081','dawn-web-website','sha256:old']),
                run=calls,check=checks),patch('os.geteuid',return_value=0),patch('subprocess.run') as build,patch('builtins.open',side_effect=lambda path,*a:Path(base/'lock' if str(path).startswith('/run/') else path).open(*a)):
                if scenario in ('blocked','failure'):
                    with self.assertRaises(RuntimeError):poll()
                else:poll()
                self.assertEqual(build.call_count,int(scenario in ('failure','success')))
                self.assertEqual(checks.call_count,dict(success=1,failure=2).get(scenario,0))
                self.assertEqual((base/'staging-active').exists(),scenario=='success')
                self.assertEqual((base/'staging-failed').exists(),scenario=='failure')
                self.assertTrue(all(c.args[-1]=='website' for c in calls.call_args_list if 'up' in c.args))
                if scenario=='failure':calls.assert_any_call('docker','tag','sha256:old','dawn-web-website')
    def test_scenarios(self):
        for case in ('unchanged','blocked','success','failure'):
            with self.subTest(case=case):self.simulate(case)

if __name__=='__main__':unittest.main()
