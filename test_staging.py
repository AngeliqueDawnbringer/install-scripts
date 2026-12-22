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

    def test_expiry(self):
        for role in ('worker','server'):
            with self.subTest(role=role),tempfile.TemporaryDirectory() as d:
                p=Path(d)
                (p/'update.sh').write_text('refs/heads/main refs/heads/main')
                for name in ('deploy','.managed'): (p/name).touch()
                (p/'website-revision').write_text(g['REV'])
                calls=Mock()
                with patch.dict(g,DEV=p/'state',UNITS=p,WORKER=p,BASE=p,API=p,DROP=p/'drop.conf',
                                run=calls,check=Mock()),patch('time.time',return_value=1000) as ts:
                    g['install_dev'](role)
                    self.assertTrue(g['active']())
                    if role=='worker':
                        g['worker_update']()
                        self.assertEqual(calls.call_args.args[-1],'refs/heads/staging refs/heads/staging')
                    ts.return_value=1000+96*3600
                    self.assertFalse(g['active']())
                    g['stop']()
                    self.assertFalse((p/'drop.conf').exists())
                    self.assertFalse((p/'state/until').exists())
                    g['install_dev'](role)
                    self.assertTrue(g['active']())
                    g['stop']()
                    self.assertFalse(g['active']())

    def test_api(self):
        for failure in (False,True):
            with self.subTest(failure=failure),tempfile.TemporaryDirectory() as d,patch.dict(os.environ):
                p=Path(d)
                src=p/'releases/v1'
                src.mkdir(parents=True)
                (p/'current').symlink_to(src)
                (p/'.managed').touch()
                target='a'*64
                old='b'*64
                calls=Mock()
                responses=[target,old,'','basic.py']+['id','dawn-api-local:'+old]*3
                ok=['{"status":"ok"}','{"items":[{"online":1}]}','403']
                responses+=ok+(['{"status":"bad"}']+ok if failure else ok)
                real=Path.read_text
                def read_file(path,*a,**kw):
                    return '33' if path.name=='web-gid' else real(path,*a,**kw)
                with patch.dict(g,DEV=p,API=p,run=calls,read=Mock(side_effect=responses)),patch('subprocess.check_output',return_value=b''),patch('shutil.copyfile'),patch.object(Path,'read_text',read_file):
                    if failure:
                        with self.assertRaises(RuntimeError):g['api_release']()
                    else:g['api_release']()
                self.assertEqual((p/'api-active').exists(),not failure)
                self.assertEqual((p/'api-failed').exists(),failure)
                self.assertEqual([x.args[-1] for x in calls.call_args_list if 'up' in x.args],
                    ['public','broker','observer']+(['observer','broker','public'] if failure else []))

if __name__=='__main__':unittest.main()
