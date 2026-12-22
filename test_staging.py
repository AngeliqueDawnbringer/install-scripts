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
            with patch.dict(os.environ), patch.dict(g,development_space=Mock(),BASE=base,SRC=base/rev,KEY=base/'deploy',checkout=Mock(),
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

    def test_slots(self):
        refs=['a'*64]*3
        for expected in ['dev-blue','dev-green']*10:
            candidate=g['next_slot'](refs)
            self.assertEqual(candidate,expected)
            self.assertNotIn(candidate,refs)
            refs=[candidate]*3
        for bad in [['latest']*3,['dev-blue','dev-green','dev-green']]:
            with self.assertRaises(RuntimeError):g['next_slot'](bad)

    def test_scoped_migration(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d)
            for name in ('api','site'):(base/name).touch()
            (base/'until').write_text('5000')
            (base/'dev.py').write_bytes(Path(g['__file__']).read_bytes())
            with patch.dict(g,DEV=base,PATCH_PATH=base/'unused',pinned=Mock(return_value=b'fixture'),
                            MX_SHA=g['hashlib'].sha256(b'fixture').hexdigest()),patch('time.time',return_value=1000),patch('subprocess.run') as run:
                g['queue_mx']()
                run.assert_not_called()
                with patch('time.time',return_value=5001):g['mx_tick']()
                (base/'until').write_text('6000')
                g['mx_tick']()
                run.assert_not_called()
                (base/'until').write_text('5000')
                (base/'mx.sh').write_bytes(b'other')
                with self.assertRaisesRegex(RuntimeError,'checksum'):g['mx_tick']()
                run.assert_not_called()
                g['queue_mx']()
                run.side_effect=RuntimeError('snapshot missing')
                with self.assertRaisesRegex(RuntimeError,'snapshot'):g['mx_tick']()
                g['mx_tick']()
                self.assertEqual(run.call_count,1)
                run.side_effect=None
                with patch('time.time',return_value=3000):
                    g['mx_tick']()
                    g['queue_mx']()
                    g['mx_tick']()
                self.assertEqual(run.call_count,2)
                self.assertEqual(run.call_args.args[0],['/bin/bash',str(base/'mx.sh'),'guarded'])
                self.assertEqual((base/'until').read_text(),'5000')
                self.assertFalse((base/'mx.request').exists())

    def test_setup_roles(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d)
            for name in ('api','site','update.sh'):(base/name).touch()
            queue=Mock()
            with patch.dict(g,DEV=base,WORKER=base,queue_mx=queue,pinned=Mock(return_value=b'fixture')),patch('subprocess.run') as run:
                with self.assertRaises(RuntimeError):g['setup']('server')
                run.assert_not_called()
                g['setup']('worker')
                queue.assert_not_called()
                self.assertEqual(run.call_args.args[0][-2:],['install','worker'])
                (base/'until').write_text('9999999999')
                run.side_effect=RuntimeError('build failed')
                with self.assertRaises(RuntimeError):g['setup']('server')
                queue.assert_not_called()
                run.side_effect=None
                g['setup']('server')
                queue.assert_called_once()
                self.assertEqual(run.call_args.args[0][-2:],['install','server'])
        with patch('subprocess.check_output',return_value=b'bad'):
            with self.assertRaisesRegex(RuntimeError,'checksum'):g['pinned']('mx.sh',g['MX_SHA'])

    def test_refresh(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d)
            for role in ['site','api']:(base/role).touch()
            until=base/'until'
            until.write_text('1001')
            script=base/'dev.py'
            script.write_bytes(b'old')
            run=Mock()
            with patch.dict(g,DEV=base,PATCH_PATH=base/'patch.py',run=run),patch('time.time',return_value=1000):
                with self.assertRaisesRegex(RuntimeError,'Unrecognised'):g['refresh_server']()
                with patch.dict(g,ORIGINAL_DEV=g['hashlib'].sha256(b'old').hexdigest()):
                    (base/'patch.py').touch()
                    with self.assertRaisesRegex(RuntimeError,'Update patch'):g['refresh_server']()
                    (base/'patch.py').unlink()
                    g['refresh_server']()
                    self.assertEqual(script.read_bytes(),Path(g['__file__']).read_bytes())
                    self.assertEqual(until.read_text(),'1001')
                    with patch('time.time',return_value=1002):
                        with self.assertRaisesRegex(RuntimeError,'closed'):g['refresh_server']()
            run.assert_not_called()

    def test_incomplete_patch_blocks_development(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for group in ('web','api'):(root/(group+'.pending')).touch()
            with patch.dict(g,PATCH_PATH=root/'patch.py'):
                for name in ('api_release','deploy_promoted'):
                    with self.assertRaisesRegex(RuntimeError,'patch recovery'):g[name]()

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
                before='sha256:'+old
                after='sha256:'+target
                responses=[target,old,'','basic.py']+['id','dawn-api-local:'+old+' '+before]*3+[before,after]
                ok=['{"status":"ok"}','{"items":[{"online":1}]}','403']
                responses+=ok+['id',after]*3+(['{"status":"bad"}']+['id',before]*3+ok if failure else ok)
                real=Path.read_text
                def read_file(path,*a,**kw):
                    return '33' if path.name=='web-gid' else real(path,*a,**kw)
                with patch.dict(g,development_space=Mock(),DEV=p,API=p,run=calls,read=Mock(side_effect=responses)),patch('subprocess.check_output',return_value=b''),patch('shutil.copyfile'),patch.object(Path,'read_text',read_file):
                    if failure:
                        with self.assertRaises(RuntimeError):g['api_release']()
                    else:g['api_release']()
                self.assertEqual((p/'api-active').exists(),not failure)
                self.assertEqual((p/'api-failed').exists(),failure)
                self.assertEqual([x.args[-1] for x in calls.call_args_list if 'up' in x.args],
                    ['public','broker','observer']+(['observer','broker','public'] if failure else []))

if __name__=='__main__':unittest.main()
