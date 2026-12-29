"""Simulate deployment without using the host Docker daemon or network."""
from pathlib import Path
import tempfile,unittest,os,tarfile,json
from unittest.mock import patch,Mock
import runpy
poll=runpy.run_path(str(Path(__file__).with_name('site.py')))['poll']
g=poll.__globals__

from test_permanent_activation import AutoPermanent
from test_github_prepare_auto import AutoGitHubPrepare
from test_github_admin_auto import AutoGitHubAdmin
from test_github_recovery_pilot_auto import AutoRecoveryPilot
from test_github_form_auto import AutoGitHubForm

class Stage(unittest.TestCase):
    def test_supply_ci_metadata_is_not_a_runtime_path(self):
        allowed=g['allowed']
        self.assertTrue(allowed('.github/workflows/supply.yml\0tests/supply/lock.json\0views/published-field.php\0'))
        for path in ('.github/workflows/other.yml','.github/workflows/supply.yml.bak','.github/actions/build/action.yml',
                     'stack/compose.yaml','stack/Dockerfile','stack/feed.sql','install.sh','deploy/host.conf'):
            self.assertFalse(allowed('.github/workflows/supply.yml\0views/home.php\0'+path+'\0'),path)

    def simulate(self,scenario):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d)
            rev=g['REV']
            target=rev if scenario=='unchanged' else '1'*40
            for key in ['deploy','ready','.managed']: (base/key).touch()
            (base/'website-revision').write_text(rev)
            (base/rev).mkdir()
            def cmd(*args,**kw):
                if 'diff' in args and scenario in ('docs','metadata') and 'public' in args:return ''
                if 'diff' in args:return ('stack/compose.yaml' if scenario=='blocked' else '.github/workflows/supply.yml\0tests/supply/lock.json' if scenario=='metadata' else '.github/workflows/supply.yml\0tests/supply/lock.json\0views/home.php')+'\0'
                if 'archive' in args:
                    with tarfile.open(Path(args[5].split('=',1)[1]),'w'):pass
            old,new='sha256:'+'1'*64,'sha256:'+'2'*64
            sequence=[target,'web','cache','127.0.0.1:18081','dawn-web-website',old,old,new,
                      '8.4.10','8.4.9' if scenario=='downgrade' else '8.4.11','',
                      'other' if scenario=='drift' else 'web',old,old,'running',
                      old if scenario=='wrong' else new,'restored',old]
            calls=Mock(side_effect=cmd)
            checks=Mock(side_effect=[RuntimeError('test'),None] if scenario=='failure' else None)
            with patch.dict(os.environ), patch.dict(g,SOURCE_REVIEW_AUTHORIZED=False,active=lambda:scenario!="expiry",development_space=Mock(),BASE=base,SRC=base/rev,KEY=base/'deploy',checkout=Mock(),
                read=Mock(side_effect=sequence),
                source_capacity=Mock(),source_verify=Mock(side_effect=RuntimeError('runtime changed') if scenario=='runtime' else None),
                run=calls,check=checks),patch('os.geteuid',return_value=0),patch('subprocess.run') as build,patch('builtins.open',side_effect=lambda path,*a:Path(base/'lock' if str(path).startswith('/run/') else path).open(*a)):
                if scenario in ('blocked','failure','downgrade','drift','wrong','expiry','runtime'):
                    with self.assertRaises(RuntimeError):poll()
                else:poll()
                self.assertEqual(build.call_count,int(scenario not in ('blocked','docs','metadata','unchanged')))
                self.assertEqual(checks.call_count,dict(success=1,failure=2,wrong=1).get(scenario,0))
                self.assertEqual((base/'staging-active').exists(),scenario=='success')
                self.assertEqual((base/'staging-failed').exists(),scenario in ('failure','wrong','downgrade','runtime'))
                self.assertTrue(all(c.args[-1]=='website' for c in calls.call_args_list if 'up' in c.args))
                for c in calls.call_args_list:
                    if 'archive' in c.args:
                        self.assertNotIn('.github',c.args)
                        self.assertNotIn('tests',c.args)
                        self.assertEqual(c.args[-3:],('app','views','public'))
                if scenario in ('failure','wrong'):calls.assert_any_call('docker','tag',old,'dawn-web-website')
                if scenario not in ('success','failure','wrong'):
                    self.assertFalse(any('tag' in c.args or 'up' in c.args for c in calls.call_args_list))
    def test_scenarios(self):
        for case in ('unchanged','blocked','docs','metadata','success','failure','downgrade','drift','wrong','expiry','runtime'):
            with self.subTest(case=case):self.simulate(case)

    def test_source_only_build(self):
        create=g['source_dockerfile']
        web=create('website','dawn-web-website')
        api=create('api','dawn-api-local:dev-blue')
        self.assertIn('FROM dawn-web-website\n',web)
        self.assertIn('rm -rf /srv/web/app /srv/web/views /srv/web/public',web)
        self.assertIn('FROM dawn-api-local:dev-blue\n',api)
        for recipe in (web,api):
            self.assertEqual(recipe.count('\nRUN '),1)
            self.assertNotIn('apt-get',recipe)
            self.assertNotIn('curl',recipe)
            self.assertIn('type=bind,target=/source,readonly',recipe)
        for kind,base in [('website','php:latest'),('api','debian:latest'),('api','dawn-api-local:latest'),
                          ('api','dawn-api-local:dev-blue\nRUN anything'),('mail','dawn-api-local:dev-green')]:
            with self.assertRaises(RuntimeError):create(kind,base)
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'context.tar'
            with tarfile.open(path,'w'):pass
            packed=Path(g['source_archive'](path,'dawn-web-website'))
            self.assertEqual(packed.read_bytes()[:2],b'\x1f\x8b')
            with tarfile.open(packed,'r:gz') as a:
                self.assertEqual(a.getnames(),['Dockerfile'])
                self.assertEqual(a.extractfile('Dockerfile').read(),web.encode())
            with self.assertRaises(RuntimeError):g['source_archive'](path,'dawn-web-website')

    def test_source_layer_and_configuration_proof(self):
        old,new='sha256:'+'1'*64,'sha256:'+'2'*64
        layers=['sha256:'+'3'*64]
        config={'User':'www-data','Healthcheck':{'Test':['CMD','probe']},'Entrypoint':['web']}
        def image(id,root,cfg):
            return json.dumps([{'Id':id,'RootFS':{'Layers':root},'Config':cfg}])
        for root,cfg,ok in [(layers+[new],config,True),(layers,config,True),([new],config,False),
                            (layers+[new,new],config,False),(layers+[new],dict(config,User='root'),False),
                            (layers+[new],dict(config,Healthcheck=None),False)]:
            with self.subTest(root=root,cfg=cfg),patch.dict(g,read=Mock(side_effect=[image(old,layers,config),image(new,root,cfg)])):
                if ok:g['source_verify'](old,new)
                else:
                    with self.assertRaises(RuntimeError):g['source_verify'](old,new)
        with patch.dict(g,read=Mock(return_value=image(old,layers*90,config))):
            with self.assertRaisesRegex(RuntimeError,'layer budget'):g['source_capacity'](old)

    def test_website_isolation(self):
        old='sha256:'+'1'*64
        new='sha256:'+'2'*64
        for before,after in [('8.4.3','8.4.4'),('8.4.3','8.4.3'),('8.4.3','9.0.0'),('8.3.9','8.4.3')]:
            read=Mock(side_effect=[before,after,''])
            with patch.dict(g,read=read):
                if before.startswith('8.4.') and after.startswith('8.4.'):
                    g['website_preflight'](old,new)
                    self.assertIn('php -l',read.call_args.args[-1])
                else:
                    with self.assertRaises(RuntimeError):g['website_preflight'](old,new)
                for c in read.call_args_list:
                    self.assertEqual(c.args[:10],('docker','run','--rm','--pull','never','--network','none','--read-only','--cap-drop','ALL'))
                    self.assertNotIn('-v',c.args)
                    self.assertNotIn('--mount',c.args)
                    self.assertNotIn('-e',c.args)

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
                g['pinned'].assert_called_once_with('patch.py',g['PATCH_SHA'],g['PATCH_REV'])
                self.assertEqual(g['PATCH_SHA'],g['hashlib'].sha256(Path('patch.py').read_bytes()).hexdigest())
                self.assertNotEqual(g['PATCH_REV'],g['REVIEWED'])
                queue.assert_not_called()
                self.assertEqual(run.call_args.args[0][-2:],['install','worker'])
                (base/'until').write_text('9999999999')
                run.side_effect=RuntimeError('build failed')
                with self.assertRaises(RuntimeError):g['setup']('server')
                queue.assert_not_called()
                run.side_effect=None
                g['setup']('server')
                queue.assert_called_once()
                g['pinned'].assert_called_with('patch.py',g['PATCH_SHA'],g['PATCH_REV'])
                self.assertEqual(run.call_args.args[0][-2:],['install','server'])
        with patch('subprocess.check_output',return_value=b'bad'):
            with self.assertRaisesRegex(RuntimeError,'checksum'):g['pinned']('mx.sh',g['MX_SHA'])

    def test_reviewed_refresh_sources(self):
        import hashlib,runpy
        accepted=g['refresh_predecessors']()
        self.assertIn('3995451d9a99964098f3e6dcbc65acd7018f200c2203d50e261b85523a510fa6',accepted)
        self.assertNotIn('3995451d9a99964098f3e6dcbc65acd7018f200c2203d50e261b85523a510fa',accepted)
        self.assertIn('320697f668a7c446a76248b2fcd765bbbaaace6ed94ea975448edd5e613e1628',accepted)
        self.assertEqual(g['SINGLE_SLOT_PATCH'],'38953085ac68c152b9f0879b58f9d4051a1280effdf35c6d20aeb87a7c59b774')
        for pin in ('1e19797af514a937c9faa20c8ef68cada9857010ce2f101aadc6c990f7c920e1', '2a6715836125838def66a12d466caf0cc09c39afeeb2989d21669bde8efef8ff', '0a4a617be42a15b87d38ca6178919d6c8efb45595cbb78341e940f590ea80f5a'):
            self.assertIn(pin,accepted)
            self.assertNotIn(pin[:-1],accepted)
        self.assertNotIn('0'*64,accepted)
        self.assertEqual(runpy.run_path('monitor.py')['DEV_SHA'],
                         hashlib.sha256(Path('site.py').read_bytes()).hexdigest())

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
                self.assertEqual(script.read_bytes(),b'old')
                self.assertFalse((base/'dev.previous').exists())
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

    def test_enable_service_map_is_fixed_scoped_and_read_back(self):
        for scenario in ('revision','dev-blue','dev-green','patch-current','mixed','stopped','tag-drift','wrong-local','wrong-public'):
            with self.subTest(scenario=scenario):self.service_map_activation(scenario)

    def service_map_activation(self,scenario):
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ):
            root=Path(d)
            src=root/'api/releases/v1'
            src.mkdir(parents=True)
            (root/'api/current').symlink_to(src)
            (root/'api/.managed').touch()
            (root/'dev').mkdir()
            (root/'dev/api-active').write_text(g['SERVICE_MAP_API_REV'])
            (root/'web-gid').write_text('33')
            image='sha256:'+'1'*64
            observed='{"addresses":"192.0.2.1","nameservers":"ns.example","tlsa":"present","registrar":"Example Registrar","expires":"2027-01-01","dnssec":"signed"}'
            status='{"source_id":"'+g['SERVICE_MAP_SOURCE']+'","items":[{"online":1,"available":1}]}'
            proof='{"items":[{"fields":[{"label":"Web addresses","latest":"192.0.2.1"},{"label":"Nameservers","latest":"ns.example"},{"label":"TLSA","latest":"present"},{"label":"Registrar","latest":"Example Registrar"},{"label":"Expiry","latest":"2027-01-01"},{"label":"DNSSEC","latest":"signed"}]}]}'
            tag=scenario if scenario in ('dev-blue','dev-green','patch-current') else g['SERVICE_MAP_API_REV']
            name='dawn-api-local:'+tag
            wrong='sha256:'+'2'*64
            rows=[]
            for idx in range(3):
                rows+=['a'*12,name+' '+(wrong if scenario=='mixed' and idx==2 else image)+' '+('false' if scenario=='stopped' and idx==2 else 'true')]
            wrong_status=status.replace(g['SERVICE_MAP_SOURCE'],'0'*20)
            rows += [wrong if scenario=='tag-drift' else image,
                     wrong_status if scenario=='wrong-local' else status,
                     wrong_status if scenario=='wrong-public' else status,observed,proof]
            reads=Mock(side_effect=rows)
            calls=Mock()
            real=Path.read_text
            def read_file(path,*args,**kwargs):
                if str(path)=='/etc/dawn-api/web-gid':return '33'
                return real(path,*args,**kwargs)
            def locked(path,*args):
                if str(path).startswith('/run/dawn-api-'):return (root/Path(path).name).open(*args)
                return Path(path).open(*args)
            with patch.dict(g,DEV=root/'dev',API=root/'api',PATCH_PATH=root/'patch/patch.py',
                            active=Mock(return_value=True),read=reads,run=calls),\
                 patch.object(Path,'read_text',read_file),patch('builtins.open',side_effect=locked):
                if scenario in ('mixed','stopped','tag-drift','wrong-local','wrong-public'):
                    with self.assertRaises(RuntimeError):g['enable_service_map']()
                    calls.assert_not_called()
                    self.assertFalse((root/'dev/service-map-active').exists())
                    return
                g['enable_service_map']()
            observer=['docker','compose','--env-file','/dev/null','-p','dawn-api','-f',
                      src/'debian/compose.yaml','--profile','signed','exec','-T','observer',
                      'python3','-I','observe.py']
            calls.assert_any_call(*observer,'extend','dawnbringer.net','addresses,dnssec,nameservers,rdap,tlsa')
            self.assertTrue(any(c.args[-2:]==('run','dawnbringer.net') for c in reads.call_args_list))
            self.assertFalse(any('up' in c.args or 'systemctl' in c.args for c in calls.call_args_list))
            marker=g['json'].loads((root/'dev/service-map-active').read_text())
            self.assertEqual((marker['api'],marker['source']),(g['SERVICE_MAP_API_REV'],g['SERVICE_MAP_SOURCE']))
            self.assertEqual(marker['image'],image)

    def test_api(self):
        for scenario in ('success','switch-failure','source-failure'):
            failure=scenario!='success'
            with self.subTest(scenario=scenario),tempfile.TemporaryDirectory() as d,patch.dict(os.environ):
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
                responses=[target,old,'','basic.py']+['id','dawn-api-local:'+old+' '+before]*3+[before,after,before]+['id','dawn-api-local:'+old+' '+before]*3
                ok=['{"status":"ok"}','{"items":[{"online":1}]}','403']
                responses+=ok+['id',after]*3+(['{"status":"bad"}']+['id',before]*3+ok if failure else ok)
                real=Path.read_text
                def read_file(path,*a,**kw):
                    return '33' if path.name=='web-gid' else real(path,*a,**kw)
                with patch.dict(g,active=Mock(return_value=True),development_space=Mock(),source_capacity=Mock(),
                                source_verify=Mock(side_effect=RuntimeError('runtime changed') if scenario=='source-failure' else None),
                                DEV=p,API=p,run=calls,read=Mock(side_effect=responses)),patch('subprocess.check_output',return_value=b''),patch.object(Path,'read_text',read_file):
                    if failure:
                        with self.assertRaises(RuntimeError):g['api_release']()
                    else:g['api_release']()
                self.assertEqual((p/'api-active').exists(),not failure)
                self.assertEqual((p/'api-failed').exists(),failure)
                self.assertEqual([x.args[-1] for x in calls.call_args_list if 'up' in x.args],
                    [] if scenario=='source-failure' else ['public','broker','observer']+(['observer','broker','public'] if failure else []))
                build=[x.args for x in calls.call_args_list if x.args[:2]==('docker','build')]
                self.assertEqual(len(build),1)
                self.assertIn('--pull=false',build[0])
                self.assertIn('--network=none',build[0])

class PatcherRefresh(unittest.TestCase):
    def setUp(self):
        import hashlib
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.live=self.root/'patch.py'
        self.backup=self.root/'patch.before-slots'
        self.old=b'single slot fixture'
        self.live.write_bytes(self.old)
        self.live.chmod(0o700)
        self.states={'is-active':'active','is-enabled':'enabled','show':'inactive'}
        def query(tool,action,unit,*options):
            self.assertEqual(tool,'systemctl')
            self.assertIn(action,self.states)
            self.assertIn(unit,{'dawn-patch@'+role+'.'+suffix for role in ('server','worker')
                                for suffix in ('timer','service')})
            return self.states[action]
        self.read=Mock(side_effect=query)
        self.run=Mock()
        overrides=patch.dict(g,PATCH_PATH=self.live,PATCH_LOCK=self.root/'test.lock',
                             SINGLE_SLOT_PATCH=hashlib.sha256(self.old).hexdigest(),read=self.read,
                             sp=Mock(run=self.run),queue_mx=Mock(side_effect=AssertionError))
        overrides.start()
        self.addCleanup(overrides.stop)

    def test_existing_timer_rehearses_without_enable_or_switch(self):
        for role in ('server','worker'):
            self.live.write_bytes(self.old)
            def check(cmd,check):
                self.assertTrue(check)
                self.assertEqual(cmd[:2],['/usr/bin/python3','-I'])
                self.assertEqual(cmd[-2:],['check',role])
                self.assertEqual(Path(cmd[2]).read_bytes(),Path('patch.py').read_bytes())
            self.run.side_effect=check
            g['refresh_patcher'](role)
            self.assertEqual(self.backup.read_bytes(),self.old)
            self.assertEqual(self.live.read_bytes(),Path('patch.py').read_bytes())
            self.assertEqual(self.live.stat().st_mode&0o777,0o700)
            g['refresh_patcher'](role)
            self.run.assert_called_once()
            self.run.reset_mock()

    def test_refuses_unknown_inputs_or_busy_service(self):
        for key,bad in [('is-active','inactive'),('is-enabled','disabled'),('show','activating'),('show','failed')]:
            with patch.dict(self.states,{key:bad}),self.assertRaises(RuntimeError):g['refresh_patcher']('server')
        with patch.dict(g,PATCH_SHA='0'*64),self.assertRaises(RuntimeError):g['refresh_patcher']('worker')
        with self.assertRaises(RuntimeError):g['refresh_patcher']('web')
        self.live.chmod(0o755)
        with self.assertRaises(RuntimeError):g['refresh_patcher']('worker')
        self.live.chmod(0o700)
        self.live.write_bytes(b'unknown')
        with self.assertRaises(RuntimeError):g['refresh_patcher']('worker')
        self.run.assert_not_called()
        self.assertFalse(self.backup.exists())

    def test_failed_checks_and_concurrent_recovery_leave_installed_bytes(self):
        self.run.side_effect=RuntimeError('candidate failed')
        with self.assertRaises(RuntimeError):g['refresh_patcher']('server')
        self.run.side_effect=lambda *a,**kw:(self.root/'web.pending').touch()
        with self.assertRaises(RuntimeError):g['refresh_patcher']('server')
        self.run.reset_mock()
        with self.assertRaises(RuntimeError):g['refresh_patcher']('server')
        self.run.assert_not_called()
        self.assertFalse(self.backup.exists())
        self.assertEqual(self.live.read_bytes(),self.old)

    def test_lock_or_replacement_during_checks(self):
        import fcntl
        with g['PATCH_LOCK'].open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            with self.assertRaises(BlockingIOError):g['refresh_patcher']('server')
        self.run.assert_not_called()
        self.run.side_effect=lambda *a,**kw:self.live.write_bytes(b'new release')
        with self.assertRaises(RuntimeError):g['refresh_patcher']('worker')
        self.assertEqual(self.live.read_bytes(),b'new release')
        self.assertFalse(self.backup.exists())

class Agent(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d=d=Path(tmp.name)
        for k in ('site','api'):(d/k).touch()
        (d/'dev.py').write_bytes(b'old')
        (d/'until').write_text('1900000000')
        (d/'api-active').write_text(g['POLICY_REV'])
        digest=g['hashlib'].sha256
        ctx=patch.dict(g,DEV=d,API=d,PATCH_PATH=d/'unused',pinned=Mock(return_value=b'fixture'),
            POLICY_SHA=digest(b'fixture').hexdigest(),ORIGINAL_DEV=digest(b'old').hexdigest(),
            read=Mock(return_value=''),run=Mock())
        ctx.start()
        self.addCleanup(ctx.stop)
        clock=patch('time.time',return_value=1800000000)
        clock.start()
        self.addCleanup(clock.stop)
        g['upgrade_agent']()
        self.assertEqual((d/'until').read_text(),'1900000000')
        self.assertEqual((d/'dev.previous').read_bytes(),b'old')
        g['run'].assert_not_called()

    def test_once(self):
        g['policy_tick']()
        g['upgrade_agent']()
        g['policy_tick']()
        self.assertEqual(g['run'].call_count,2)
        g['run'].assert_called_with('/bin/bash',str(self.d/'policy-v1.sh'),'guarded','1900000000')
        self.assertTrue((self.d/'policy-v1.done').exists())

    def test_failure_hold(self):
        g['run'].side_effect=[None,RuntimeError('restore')]
        with self.assertRaisesRegex(RuntimeError,'restore'):g['policy_tick']()
        g['policy_tick']()
        self.assertFalse((self.d/'policy-v1.done').exists())
        self.assertEqual(g['run'].call_count,2)

    def test_expiry_and_replay(self):
        with patch('time.time',return_value=1900000000):g['policy_tick']()
        (self.d/'until').write_text('1900000001')
        g['policy_tick']()
        g['run'].assert_not_called()

    def test_reject_changes(self):
        g['read'].return_value='basic.py'
        with self.assertRaisesRegex(RuntimeError,'baseline'):g['policy_tick']()
        g['read'].return_value=''
        (self.d/'policy-v1.sh').write_bytes(b'other')
        with self.assertRaisesRegex(RuntimeError,'checksum'):g['policy_tick']()
        self.assertFalse((self.d/'policy-v1.attempt').exists())

    def test_private_draft(self):
        g['read'].return_value='present'
        image=b'RIFFxxxxWEBPfixture'
        data=dict(id=1113,expected=1,title='Title',markdown='Text',image_sha256=g['hashlib'].sha256(image).hexdigest())
        raw=g['json'].dumps(data).encode()
        with patch.dict(g,draft_bytes=Mock(side_effect=[raw,b'invalid',raw,image])):
            with self.assertRaisesRegex(RuntimeError,'image'):g['draft_tick']()
            g['draft_tick']()
            g['draft_tick']()
        dest,=(self.d/'review').iterdir()
        self.assertEqual((dest/'cover.webp').read_bytes(),image)
        self.assertEqual(g['json'].loads((dest/'draft.json').read_text())['state'],'needs-review')
        g['run'].assert_not_called()

class TransportShell(unittest.TestCase):
    def test_transport_uses_matching_release_and_runtime(self):
        import subprocess
        source=Path('transport.sh').read_text()
        checks=source[source.index('expected_source(){'):source.index('current=$(state sql)')]
        fixture='''
set -eu -o pipefail
STATE=/fixture
marker=$1
fingerprint=$2
online=$3
cat(){ [[ $1 = /opt/dawn-dev/api-active ]] && echo "$marker"; }
curl(){
    case "${!#}" in
      */exchange) echo 403 ;;
      */status) printf '{"source_id":"%s","items":[{"online":%s}]}' "$fingerprint" "$online" ;;
      */reports/*) echo '{"items":[{"transport":{"mta_sts":{},"tls_rpt":{}}}]}' ;;
      *) exit 1 ;;
    esac
}
'''
        versions=[('97504bbe60a020722da585a369cb915c22dc331bb08e1ae43cba0ed96b9cc54a','207db55d8c3797ad1df1'),
                  ('67e111401dfc41c0c58bfb3e42f4716dace7e64daabefb06810057b960f5a6e6','f22685aae8bd6b37edb3'),
                  ('c77abee78bccf6f290c37e019a1d084b64f5ab4b2cc52bb0bc18acb98a92ca84','498fc34e8dd1b2f4b2c6'),
                  ('ffa4ebd6a26b6e6b2a83f68ff0978d02b69c49f9db7855135bb8eaaf2c8ea21b','d779b745e61754142a61')]
        for marker,expected in versions:
            for _,fingerprint in versions:
                for online in ('0','1'):
                    result=subprocess.run(['bash','-c',fixture+checks+'healthy','test',marker,fingerprint,online],
                                          capture_output=True,text=True)
                    self.assertEqual(result.returncode==0,expected==fingerprint and online=='1',result.stderr)
            for bad in ('',marker[:12],'f'*64):
                self.assertNotEqual(subprocess.run(['bash','-c',fixture+checks+'healthy','test',bad,expected,'1'],
                                    capture_output=True).returncode,0)

    def test_isolated_restore_only(self):
        import subprocess
        source=Path('transport.sh').read_text()
        subprocess.run(['bash','-n','transport.sh'],check=True)
        self.assertIn('--pull never --network none',source)
        self.assertIn("scratch=''; die 'Isolation failed'",source)
        self.assertEqual(source.count('pg_restore'),1)
        self.assertIn('docker exec -i "$scratch" pg_restore',source)
        self.assertIn('$(date +%s) -lt 1798250217',source)
        self.assertLess(source.index('verify_copy "$cid"'),source.index('sql <"$folder/step.sql"'))

    def test_switch(self):
        import subprocess
        source=Path('transport.sh').read_text()
        select=source[source.index("rollback=''"):source.index('preflight(){')]
        tail=source[source.index('[[ $action != rehearse &&'):]
        with tempfile.TemporaryDirectory() as tmp:
            for name in ('step','rollback'):(Path(tmp)/(name+'.sql')).write_text(name+'\n')
            fixture="""
set -eu
folder=$1
scenario=$2
current=$3
action=$4
status=$current
if [[ $scenario = changed ]]; then status=inspect; fi
window(){ [[ $scenario != expired ]]; }
sql(){ read -r op; echo "$op"; status=$expected; if [[ $op = rollback ]]; then status=$fallback; fi; }
state(){ echo "$status"; }
healthy(){ [[ $scenario != offline && ( $scenario != failure || $status != "$expected" ) ]]; }
preflight(){ healthy || exit 1; }
sleep(){ :; }
die(){ exit 1; }
"""
            def run(current,action,case,expected,rc):
                result=subprocess.run(['bash','-c',fixture+select+tail,'test',tmp,case,current,action],capture_output=True,text=True)
                self.assertEqual(result.returncode,rc,(case,current,action,result.stderr))
                self.assertEqual([x for x in result.stdout.splitlines() if x in ('step','rollback')],expected,case)
            for before,action,trial in [('ready','enable','rehearse'),('legacy','upgrade','rehearse-upgrade')]:
                for case,expected,rc in [('expired',[],1),('success',['step'],0),('failure',['step','rollback'],1),
                                         ('changed',[],1),('offline',[],1)]:
                    run(before,action,case,expected,rc)
                run(before,trial,'success',[],0)
            for before in ('enabled','legacy','upgraded','reverted'):
                run(before,'disable','success',['step'],0)
            run('upgraded','revert','success',['step'],0)
            for before in ('ready','enabled','disabled','upgraded','reverted','inspect'):
                run(before,'upgrade','success',[],1)
            for before in ('ready','legacy','disabled','enabled','reverted','inspect'):
                run(before,'revert','success',[],1)

class PolicyShell(unittest.TestCase):
    def test_guarded_switch(self):
        import subprocess
        source=Path('policies.sh').read_text()
        self.assertEqual(g['hashlib'].sha256(source.encode()).hexdigest(),g['POLICY_SHA'])
        tail=source[source.index('window\nsql <'):source.index('[[ $(state) = "$expected"')]
        with tempfile.TemporaryDirectory() as tmp:
            for name in ('step','rollback'):(Path(tmp)/(name+'.sql')).write_text(name+'\n')
            for case,expected,rc in [('expired',[],1),('success',['step'],0),('failure',['step','rollback'],1)]:
                fixture="""
set -eu
folder=$1
guarded=yes
window(){ [[ $scenario != expired ]]; }
sql(){ cat; }
state(){ if [[ $scenario = failure && -f $folder/failed ]]; then echo disabled; else echo enabled; fi; }
healthy(){ if [[ $scenario = failure ]]; then touch "$folder/failed"; fi; [[ $scenario = success ]]; }
sleep(){ :; }
die(){ exit 1; }
"""+'scenario=$2\n'
                result=subprocess.run(['bash','-c',fixture+tail,'test',tmp,case],capture_output=True,text=True)
                self.assertEqual(result.returncode,rc,result.stderr)
                self.assertEqual([x for x in result.stdout.splitlines() if x in ('step','rollback')],expected)

if __name__=='__main__':unittest.main()

class PublicReadiness(unittest.TestCase):
    def test_map_markup(self):
        import verify_release as v
        overview=''.join(f'<amp-list src="{v.API}{k}/dawnbringer.net{suffix}"></amp-list>'
                         for k in v.CHECKS for suffix in ('','?follow=1','?follow=1&amp;round=2'))
        overview+='<amp-list src="'+v.API+'reports/dawnbringer.net"></amp-list>'
        page='<amp-list src="'+v.API+v.MAP.replace('&','&amp;')+'"></amp-list><span class="comparison-ready"></span>'
        for first,second,valid in [(overview,page,True),
                (overview.replace('&amp;round=2','',1),page,False),
                (overview.replace('?follow=1&amp;round=2','?round=2',1),page,False),
                (overview+'<amp-list src="unexpected"></amp-list>',page,False),(overview,page+overview,False),
                (overview.replace('spf/','mx/'),page,False),(overview,page.replace('transport=1','transport=0'),False),
                (overview+'<amp-list src="'+v.API+'status"></amp-list>',page,False)]:
            fetch=Mock(side_effect=[first,second])
            if valid:v.verify_tools(fetch)
            else:
                with self.assertRaises(ValueError):v.verify_tools(fetch)
            self.assertTrue(all(call.args[0].startswith('/tools/') for call in fetch.call_args_list))

    def test_saved_api(self):
        import verify_release as v,json
        summary={'summary':'No cached result'}
        row={'empty':True,'mailPolicy':dict(spf=summary,dmarc=summary),'transport':dict(tls_rpt=summary,mta_sts=summary)}
        for source,online,available,data,valid in [('a',1,0,row,True),('b',1,1,row,False),
                ('a',0,0,row,False),('a',1,2,row,False),('a',1,True,row,False),('a',1,1,{},False)]:
            fetch=Mock(side_effect=[json.dumps(dict(source_id=source*20,items=[dict(online=online,available=available)])),
                                    json.dumps(dict(items=[data]))])
            if valid:v.verify_api('a'*20,fetch)
            else:
                with self.assertRaises(ValueError):v.verify_api('a'*20,fetch)
            self.assertTrue(all(c.args in [('status',v.API),(v.MAP,v.API)] for c in fetch.call_args_list))

    def test_saved_projection_evidence(self):
        import verify_release as v,json
        stamp='2026-12-22 07:30:45 UTC'
        current=dict(summary='p=reject',checked=stamp,stale=False)
        prior=dict(summary='No matching record',checked=stamp,stale=True)
        row={'mailPolicy':dict(spf=prior,dmarc=current),'transport':dict(
            mta_sts=dict(summary='Published',checked='11:22:33 UTC'),tls_rpt={'summary':'Check disabled'})}
        def verify():
            feed={'status':dict(source_id='a'*20,items=[dict(online=1,available=0)]),v.MAP:dict(items=[row])}
            v.verify_api('a'*20,lambda path,origin:json.dumps(feed[path]))
        verify()
        for item,broken in [(row,dict(snapshotUnavailable=True)),(row,dict(transport=None)),
                (current,dict(checked='2026-02-30 20:10:54 UTC')),(current,dict(stale='false')),
                (prior,dict(checked='11:22:33 UTC')),(prior,dict(summary='No saved result')),
                (row['transport']['mta_sts'],dict(checked='25:00:00 UTC'))]:
            with patch.dict(item,broken),self.assertRaises(ValueError):verify()

    def test_archive_roundtrip(self):
        import verify_release as v,json
        for total in (50,51,100,101,131,150,151):
            with self.subTest(total=total),patch.object(v,'verify_tools'):
                cards=[dict(url=f'/blog/{i}/example/',postId=i) for i in range(1,total+1)]
                all_posts=dict(cards=cards,total=total,toggle='/blog/?size=50#archive',range=f'1–{total} of {total}')
                feeds={'/api/articles/page/1?size=all':all_posts}
                last=(total+49)//50
                for n in range(1,last+1):
                    start=50*(n-1)
                    item=dict(cards=cards[start:start+50],total=total,toggle='/blog/?size=all#archive',
                              range=f'{start+1}–{min(start+50,total)} of {total}')
                    if last>1:
                        item['pages']=[dict(label=k,current=k==n,href=f'/blog/?page={k}#archive') for k in range(1,last+1)]
                    if n>1:item['previous']=f'/blog/?page={n-1}#archive'
                    if n<last:item['next']=f'/blog/?page={n+1}#archive'
                    feeds[f'/api/articles/page/{n}?size=50']=item
                def read(path):
                    if path=='/blog/':return '/api/articles/page/1?size=50'
                    return json.dumps(dict(items=[feeds[path]]))
                self.assertEqual(v.verify(read),cards)
                for key,broken in [('pages',[{}]),('toggle','/blog/'),('range','invalid'),
                                   ('previous','/blog/'),('next','/blog/'),('pastEnd',True)]:
                    with patch.dict(item,{key:broken}),self.assertRaises(ValueError):v.verify(read)
                for bad in [True,'1',2,None]:
                    with patch.dict(cards[0],postId=bad),self.assertRaises(ValueError):v.verify(read)
                for broken in [dict(next='/blog/'),dict(pages=[{}]),dict(pastEnd=True)]:
                    with patch.dict(all_posts,broken),self.assertRaises(ValueError):v.verify(read)

    def test_feed_recovery_markup(self):
        import verify_release as v
        pages={}
        for path,key,src in v.RETRY_PATHS:
            pages[path]=(f'<amp-list id="{key}" src="{src.replace("&","&amp;")}">'
                         f'<div fallback><button type="button" on="tap:{key}.refresh">Try again</button></div></amp-list>')
        v.verify_retry(pages.__getitem__)
        for path,body in pages.items():
            for old,new in [('fallback','placeholder'),('.refresh','.hide'),('src="','src="/other'),
                            ('type="button"','type="submit"'),('id="','id="other')]:
                with patch.dict(pages,{path:body.replace(old,new)}),self.assertRaises(ValueError):
                    v.verify_retry(pages.__getitem__)

    def test_saved_records_are_passive(self):
        import verify_release as v
        root='/tools/services/?domain=dawnbringer.net'
        labels=['routes','mailPolicy.spf','mailPolicy.dmarc','transport.mta_sts','transport.tls_rpt']
        pages={root:''.join(f'<a href="{root}&amp;saved={k}">Detail</a>' for k in v.CHECKS)}
        for k,section in zip(v.CHECKS,labels):
            pages[root+'&saved='+k]=('<amp-list src="'+v.API+v.MAP.replace('&','&amp;')+'">'
                +'<div fallback>Temporarily unavailable</div><template type="amp-mustache">'
                +'{{#snapshotUnavailable}}Unavailable{{/snapshotUnavailable}}{{^snapshotUnavailable}}'
                +'{{#'+section+'}}{{summary}}{{#checked}}{{checked}}{{/checked}}'
                +'{{^checked}}<span class="saved-empty">Missing</span>{{/checked}}{{/'+section+'}}'
                +'{{^'+section+'}}<span class="saved-empty">Missing</span>{{/'+section+'}}'
                +'{{/snapshotUnavailable}}</template></amp-list>'
                +'<a href="/tools/?domain=dawnbringer.net&amp;record='+k+'">Live</a>')
        v.verify_saved(pages.__getitem__)
        path=root+'&saved=tls_rpt'
        for broken in [pages[path]+'<amp-list src="lookup"></amp-list>',pages[path].replace('tls_rpt','spf'),
                       pages[path].replace('transport.tls_rpt','transport.mta_sts'),
                       pages[path].replace('fallback','placeholder'),pages[path].replace('saved-empty',''),
                       pages[path].replace('{{^checked}}','<!--{{^checked}}-->'),
                       pages[path].replace('{{#snapshotUnavailable}}','')]:
            with patch.dict(pages,{path:broken}),self.assertRaises(ValueError):
                v.verify_saved(pages.__getitem__)

class Experience(unittest.TestCase):
    def test_bookmarks(self):
        import verify_release as v
        path='/about/angelique/experience/'
        link=f'<a href="{path}">Experience</a>'
        content=f'<link rel="canonical" href="{v.SITE}{path}"><a href="/about/">About</a>Networks and infrastructure'+link
        pages={'/':link,'/about/':link,'/experience/':content,'/about/experience/':content,path:content,
               '/sitemap.xml':f'<urlset xmlns="urn:map"><url><loc>{v.SITE}{path}</loc></url></urlset>'}
        v.verify_experience(pages.__getitem__)
        for key in pages:
            broken=pages[key].replace(path,'/about/experience/',1)
            with self.subTest(key=key),patch.dict(pages,{key:broken}),self.assertRaises(ValueError):
                v.verify_experience(pages.__getitem__)

class RecordNavigation(unittest.TestCase):
    def test_scoped_detail_pages(self):
        import verify_release as v
        live='/tools/?domain=dawnbringer.net&record='
        root='/tools/services/?domain=dawnbringer.net'
        saved=root+'&saved='
        pages={}
        for path in [root]+[p+k for p in (saved,live) for k in v.CHECKS]:
            prefix=live if path.startswith(live) else saved
            nav='<nav class="saved-switch">'
            for k in v.CHECKS:
                active=' aria-current="page"' if path==prefix+k else ''
                nav+=f'<a href="{prefix}{k}"{active}>{k}</a>'
            nav+='</nav>'
            if prefix==live:
                name=path[len(prefix):]
                base=v.API+name+'/dawnbringer.net'
                nav+=f'<a href="{saved}{name}">Saved</a>'
                reads=[base,base+'?follow=1',base+'?follow=1&round=2',v.API+'reports/dawnbringer.net']
            else:reads=[v.API+v.MAP]
            pages[path]=(nav+''.join(f'<amp-list src="{url}"></amp-list>' for url in reads)).replace('&','&amp;')
        v.verify_details(pages.__getitem__)
        for path,bad in [(root,'<template>'+pages[root]+'</template>'),
                         (live+'mx',pages[live+'mx'].replace('dawnbringer.net&amp;record=spf','wrong.example&amp;record=spf')),
                         (live+'spf',pages[live+'spf'].replace('round=2','round=3')),
                         (saved+'tls_rpt',pages[saved+'tls_rpt'].replace('aria-current="page"','')),
                         (saved+'mx',pages[saved+'mx']+'<amp-list src="extra"></amp-list>'),
                         (live+'dmarc',pages[live+'dmarc'].replace('saved=dmarc','saved=mx'))]:
            with self.subTest(path=path),patch.dict(pages,{path:bad}),self.assertRaises(ValueError):
                v.verify_details(pages.__getitem__)

class FeedParity(unittest.TestCase):
    def test_archive_illustration_mapping_and_homepage_order(self):
        import verify_release as v,json
        cards=[dict(url=f'/blog/{i}/post/',published='2020-04-04',title='Title',
                    cover=f'/covers/{i}-v1.webp',thumb=f'/covers/{i}-v1.webp',illustrated=True)
               for i in range(1,11)]
        cards[1].update(cover='/media/graphic/v2.webp',thumb='/media/graphic/v2-thumb.webp')
        home=dict(cards=cards[:5],additional=cards[5:9],more=True)
        def read(path):
            self.assertEqual(path,'/api/articles/latest')
            return json.dumps(dict(items=[home]))
        v.verify_covers(cards,read)
        for obj,broken in [(home,dict(additional=[])),(home,dict(additional=cards[6:10])),
                           (home,dict(more=False)),(cards[9],dict(cover='/covers/3-v1.webp')),
                           (cards[9],dict(cover='/covers/45-v1.webp',thumb='/covers/45-v1.webp')),
                           (cards[9],dict(cover='https://invalid.example/3.webp')),
                           (cards[2],dict(illustrated=False)),(cards[1],dict(thumb='/media/graphic/v1-thumb.webp'))]:
            with self.subTest(broken=broken),patch.dict(obj,broken),self.assertRaises(ValueError):
                v.verify_covers(cards,read)

    def test_http_failure_reports_the_requested_path_only(self):
        import verify_release as v
        path='/api/articles/latest'
        http=Mock()
        http.open.side_effect=v.HTTPError('https://invalid.example/',503,'untrusted response',{},None)
        with patch.object(v,'build_opener',return_value=http),self.assertRaises(ValueError) as error:
            v.get(path)
        self.assertEqual(str(error.exception),'HTTP 503 [other response] reading '+v.SITE+path)
        http.open.assert_called_once()

    def test_application_error_format(self):
        import verify_release as v,io
        for origin,kind,data in [(v.SITE,'text/plain',b'Site temporarily unavailable.'),(v.API,'application/json',b'{}')]:
            http=Mock()
            http.open.side_effect=v.HTTPError(origin,503,'failure',{'Content-Type':kind},io.BytesIO(data))
            with patch.object(v,'build_opener',return_value=http),self.assertRaises(ValueError) as error:
                v.get('/known',origin)
            self.assertEqual(str(error.exception),f'HTTP 503 ({kind}) [application format] reading {origin}/known')


class ResultGuidance(unittest.TestCase):
    def test_domain_and_fictional_reports_are_separate(self):
        import verify_release as v
        docs={}
        for name,path,sample in v.report_paths():
            docs[path]=('<h1>dawnbringer.net</h1><h3>'+v.REPORTS[name]+'</h3>'
                '<amp-list id="scope-report" src="'+v.API+'reports/dawnbringer.net">'
                '<div fallback></div>{{#empty}}</amp-list><a href="'+sample.replace('&','&amp;')+'">Demo</a>'
                '<a href="/tools/services/?domain=dawnbringer.net&amp;report=published">Report</a>')
            docs[sample]='Saved example · Fictional data<h1>northlight.example</h1><a href="'+path+'">Return</a>'
        self.assertEqual(len(docs),6)
        v.verify_reports(docs.__getitem__)
        for name,path,sample in v.report_paths():
            for route,old,new in [(path,'reports/','mx/'),(path,'fallback','placeholder'),
                    (path,'{{#empty}}',''),(path,'&amp;example=1',''),(path,'<h3>','<!--<h3>'),
                    (sample,path,'/tools/'),(sample,'Fictional data',''),(sample,'</a>','</a><amp-list src="/job"></amp-list>')]:
                with self.subTest(route=route,old=old),self.assertRaises(ValueError):
                    v.verify_reports({**docs,route:docs[route].replace(old,new)}.__getitem__)

    def test_passive_sender_snapshot(self):
        import verify_release as v
        docs={}
        for name,path,sample in v.report_paths():
            details='' if name!='reputation' else ('{{#mailPolicy}}{{#snapshotUnavailable}}{{#stale}}'+
                ''.join('<a href="/tools/services/?domain=dawnbringer.net&amp;saved='+key+'">Details</a>' for key in ('spf','dmarc')))
            source=v.MAP if name=='reputation' else 'reports/dawnbringer.net'
            docs[path]=('<h1>dawnbringer.net</h1><h3>'+v.REPORTS[name]+'</h3>'
                '<amp-list id="scope-report" src="'+v.API+source.replace('&','&amp;')+'">'
                '<div fallback></div>{{#empty}}'+details+'</amp-list><a href="'+sample.replace('&','&amp;')+'">Demo</a>'
                '<a href="/tools/services/?domain=dawnbringer.net&amp;report=published">Report</a>')
            docs[sample]='Saved example · Fictional data<h1>northlight.example</h1><a href="'+path+'">Return</a>'
        v.verify_reports(docs.__getitem__)
        route='/tools/reputation/?domain=dawnbringer.net'
        for token in ('policies=1','saved=spf','saved=dmarc','{{#snapshotUnavailable}}','{{#stale}}','{{#mailPolicy}}'):
            with self.subTest(token=token),self.assertRaises(ValueError):
                v.verify_reports({**docs,route:docs[route].replace(token,'')}.__getitem__)

    def test_result_guide(self):
        import verify_release as v
        path='/tools/services/?domain=dawnbringer.net'
        guide='<b class="still-pending"></b><aside class="result-guide"><a href="'+path+'">Map</a>'+''.join(
            '<p class="'+k+'"></p>' for k in ('null-route','no-answer','not-ready','restricted'))+'</aside>'
        saved='{{^snapshotUnavailable}}'+''.join('<section class="branch '+k+'"></section>'
              for k in ('route-tree','mail-tree','transport-tree'))+'{{/snapshotUnavailable}}<p class="map-key"></p>'
        pages={path:saved,'/tools/':guide,**{'/tools/?domain=dawnbringer.net&record='+k:guide for k in v.CHECKS}}
        v.verify_result_states(pages.__getitem__)
        for key,bad in [(path,saved.replace('transport-tree','mail-tree')),(path,'<!--'+saved+'-->'),
                        ('/tools/',guide.replace(path,'/tools/')),('/tools/',guide.replace('no-answer',''))]:
            with self.assertRaises(ValueError):v.verify_result_states({**pages,key:bad}.__getitem__)


class YearNavigation(unittest.TestCase):
    def test_numeric_targets_order_and_counts(self):
        import json,verify_release as v
        cards=[dict(postId=k,url=f'/blog/{k}/post/',published=('2026' if k>=10 else '2019')+'-02-01')
               for k in range(13,0,-1)]
        index=[dict(year='2026',target='#post-13',count=4),dict(year='2019',target='#post-9',count=9)]
        html='src="/api/articles/page/1?size=all" href="{{target}}" aria-label="Jump to {{year}}" '+2*'id="post-{{postId}}" '
        def verify(rows=cards,years=index,markup=html):
            responses={'/blog/?size=all':markup,'/api/articles/page/1?size=all':json.dumps(
                {'items':[dict(cards=rows,yearIndex=dict(years=years))]})}
            v.verify_years(rows,responses.__getitem__)
        verify()
        verify(cards[2:],[])
        for bad in [index[::-1],index[:1],[],[index[0],dict(index[1],target='https://invalid.example/')],
                    [dict(index[0],count=3),index[1]]]:
            with self.assertRaises(ValueError):verify(years=bad)
        with self.assertRaises(ValueError):verify(markup=html[:-5])
        with self.assertRaises(ValueError):verify([dict(cards[0],postId=22)]+cards[1:])

class ArchiveSearch(unittest.TestCase):
    def test_scoped_navigation(self):
        import json,verify_release as v
        docs={}
        cards=[{'url':f'/blog/{i}/sample/'} for i in range(500,560)]
        for n,(path,feed) in enumerate(v.SEARCH_CASES):
            html='<amp-list src="'+feed.replace('&','&amp;')+'"></amp-list>'
            item=dict(cards=[])
            if n<2:
                suffix='' if n else '&size=all'
                html+='<a href="/blog/?topic=cloud'+suffix+'#archive">Clear search</a>'
                html+='<a href="/blog/?q=Linux'+suffix+'#archive">Remove Cloud filter</a>'
                item.update(cards=cards[:50] if n else cards,total=len(cards),
                            toggle='/blog/?size='+('all' if n else '50')+'&topic=cloud&q=Linux#archive')
            elif n<4:
                html+='<a href="/blog/#archive">'+('Browse all articles' if n==2 else 'Return to the first page')+'</a>'
                item.update(total=0 if n==2 else len(cards),pastEnd=n==3,range='')
            else:
                html+='<input value="TLS &amp; DNS">'
                item.update(toggle='/blog/?size=all&q=TLS+%26+DNS#archive')
            docs[path]=html
            docs[feed]=json.dumps(dict(items=[item]))
        v.verify_search(cards,docs.__getitem__)
        for n,is_feed,old,new in [(0,0,'size=all','size=50'),(0,1,'/blog/559/','/blog/500/'),
                (1,1,'/blog/501/','/blog/558/'),(1,0,'Clear search','Missing'),
                (2,1,'false','true'),(3,0,'/blog/#archive','/blog/?page=99'),(3,1,'true','false'),
                (4,0,'TLS &amp; DNS','TLS'),(4,1,'%26','&')]:
            key=v.SEARCH_CASES[n][is_feed]
            with self.subTest(key=key,old=old),self.assertRaises(ValueError):
                v.verify_search(cards,{**docs,key:docs[key].replace(old,new)}.__getitem__)

class StandardsReadiness(unittest.TestCase):
    def setUp(self):
        import verify_release as v
        self.v=v
        self.page=f'''<amp-list src="{v.API}{v.STANDARDS_API}">
        <button on="tap:standards-report.refresh">Try again</button>
        <template><a href="/tools/services/?domain=dawnbringer.net&amp;{{{{link}}}}">Evidence</a>
        '''+'{{^standards}}{{#standards}}{{#sections}}{{#checks}}{{checked}}{{#stale}}</template></amp-list>'
        self.rows={}
        groups=[]
        for label,keys in v.STANDARDS_GROUPS.items():
            group=dict(name=label,checks=[])
            groups.append(group)
            for key in keys:
                row=dict(key=key,label=key,result='Not tested',tone='unknown',detail='Explanation')
                group['checks'].append(row)
                self.rows[key]=row
        self.rows['ipv6'].update(result='IPv6 published',tone='observed',link='field=Web%20addresses',
                                 checked='2026-12-22 23:59:59 UTC',stale=False)
        self.rows['spf'].update(result='Check duplicates',tone='review',link='saved=spf',
                                checked='2026-12-20 23:59:59 UTC',stale=True)
        self.rows['mx'].update(result='No MX record',tone='absent',link='saved=mx',checked='00:00:00 UTC',stale=False)
        self.profile=dict(version=1,sections=groups,total=16,known=3,review=1,historical=1)
        self.api=dict(items=[dict(standards=self.profile)])

    def verify(self):
        v=self.v
        def fetch(path,origin=v.SITE):
            if (origin,path)==(v.SITE,v.STANDARDS_PAGE):return self.page
            self.assertEqual((origin,path),(v.API,v.STANDARDS_API))
            return json.dumps(self.api)
        return v.verify_standards(fetch)

    def test_scoped_report_counts(self):
        self.assertEqual(self.verify(),dict(total=16,known=3,review=1,historical=1))

    def test_bad_evidence_never_followed(self):
        for key,field,value in [
            ('ipv6','link','field=DNSSEC'),('spf','link','saved=spf&follow=1'),
            ('spf','link','https://invalid.example/'),('spf','checked','23:59:59 UTC'),
            ('mx','checked','25:02:09 UTC'),('mx','stale',True),('mx','stale',0),
            ('ipv6','checked','2026-02-29 12:00:00 UTC'),('spf','result','Unavailable'),
            ('certificate','result','Trusted'),('smtp','tone','observed'),('spf','raw','private')]:
            with self.subTest(key=key,field=field,value=value),patch.dict(self.rows[key],{field:value}):
                with self.assertRaises(ValueError):self.verify()

    def test_wrong_version_totals_and_order(self):
        for item,bad in [('version',True),('total',15),('known',2),('review',True),('historical',0),
                         ('grade','A'),('sections',self.profile['sections'][::-1])]:
            with self.subTest(item=item),patch.dict(self.profile,{item:bad}):
                with self.assertRaises(ValueError):self.verify()
        self.api={'items':[{'empty':True}]}
        with self.assertRaises(ValueError):self.verify()

    def test_old_website_or_duplicate_read(self):
        original=self.page
        for self.page in (original*2,original.replace('standards=1','routes=mx'),
                          original.replace('{{link}}',''),original.replace('tap:standards-report.refresh','')):
            with self.assertRaises(ValueError):self.verify()

class PooledReadiness(unittest.TestCase):
    def simulate(self,total=131,fault=None,standards=False):
        import json,verify_release as v
        args=Mock(standards=standards,feed_retry=True,search=True,reports=True,years=True,experience=True,covers=True,comparison=True,article_links=True,details=True,saved_details=True,api_source='a'*20)
        calls=[]
        def curl(cmd,**opts):
            self.assertEqual(cmd[:2],['curl','-qfsS'])
            self.assertNotIn('--location',cmd)
            self.assertNotIn('--retry',cmd)
            urls=[]
            codes=[]
            for i,arg in enumerate(cmd):
                if arg!='--output':continue
                dest,url=cmd[i+1:i+3]
                urls.append(url)
                body='text'
                if url.endswith('/api/articles/page/1?size=all'):body=json.dumps({'items':[{'cards':[{}]*total}]})
                if fault=='oversize' and len(urls)==1:body='a'*2000001
                Path(dest).write_text(body)
                bad=fault in ('302','503') and len(urls)==1
                codes.append(fault if bad else '200')
            calls.append(urls)
            if fault=='short':codes.pop()
            return Mock(stdout='\n'.join(codes),returncode=int(fault=='transport'))
        with patch('subprocess.run',side_effect=curl):
            captured=v.pooled(args)
        return calls,captured

    def test_pooled_standards(self):
        import verify_release as v
        for enabled in (False,True):
            calls,read=self.simulate(standards=enabled)
            for path in (v.SITE+v.STANDARDS_PAGE,v.API+v.STANDARDS_API):
                self.assertEqual(calls[0].count(path),int(enabled))

    def test_scoped_batches(self):
        import verify_release as v
        for total in (50,51,131):
            calls,read=self.simulate(total)
            self.assertEqual(len(calls),2)
            self.assertEqual(len(set(calls[0])),len(calls[0]))
            self.assertEqual([url for url in calls[0] if not url.startswith(v.SITE+'/')],[v.API+'status',v.API+v.MAP])
            self.assertEqual(calls[1],[v.SITE+f'/api/articles/page/{n}?size=50' for n in range(1,(total+49)//50+1)])
            with self.assertRaises(KeyError):read('mx/dawnbringer.net',v.API)
            for path,_,_ in v.RETRY_PATHS:self.assertEqual(read(path),"text")
            for path,feed in v.SEARCH_CASES:self.assertEqual((read(path),read(feed)),('text','text'))
            for _,route,sample in v.report_paths():self.assertEqual((read(route),read(sample)),('text','text'))
            self.assertEqual(read('status',v.API),'text')
            self.assertEqual(read('/tools/services/?domain=dawnbringer.net&report=published'),'text')

    def test_reject_incomplete_or_unexpected_results(self):
        for fault in ('302','503','oversize','short','transport'):
            with self.subTest(fault=fault),self.assertRaises(ValueError):self.simulate(fault=fault)
        for total in (49,1001):
            with self.subTest(total=total),self.assertRaises(ValueError):self.simulate(total)

class ArticleLinks(unittest.TestCase):
    def test_scoped_sample(self):
        import verify_release as v
        docs={}
        cards=[]
        for path in v.ARTICLE_PATHS:
            cover='/covers/'+path.split('/')[2]+'-v1.webp'
            docs[path]=(f'<link rel="canonical" href="{v.SITE}{path}"><link rel="preload" as="image" href="{cover}">'
                f'<meta property="og:url" content="{v.SITE}{path}"><meta property="og:image" content="{v.SITE}{cover}">'
                f'<h2 id="body-topic">Topic<a class="permalink" href="{path}#body-topic">#</a></h2>')
            cards.append(dict(url=path,cover=cover))
        cards.append(dict(url='https://invalid.example/',cover=''))
        v.verify_article_links(cards,docs.__getitem__)
        for bad in (docs[path].replace('#body-topic','#body-other'),docs[path].replace('og:image','image'),
                    docs[path].replace(path+'#','/#'),docs[path]+'<h2 id="body-topic">Other</h2>'):
            with self.assertRaises(ValueError):
                v.verify_article_links(cards,{**docs,path:bad}.__getitem__)
        with self.assertRaises(ValueError):v.verify_article_links(cards[1:],docs.__getitem__)


class ProfileAndCrossOrigin(unittest.TestCase):
    def test_recent_writing(self):
        import verify_release as v
        cards=[dict(url=f'/blog/{i}/sample/',thumb=f'/covers/{i}-v1.webp',published='2020-01-01') for i in range(1,5)]
        def profile(path):
            self.assertEqual(path,'/about/')
            return '<a href="/blog/">Archive</a><div class="utilities recent-writing">'+''.join(
                f'<a href="/blog/{i}/sample/"><amp-img src="/covers/{i}-v1.webp"></amp-img><span><time datetime="2020-01-01">Jan</time>Sample</span></a>'
                for i in range(1,4))+'</div><a href="/about/">About</a>'
        v.verify_writing(cards,profile)
        with self.assertRaises(ValueError):v.verify_writing(cards[::-1],profile)
        for key in ('url','thumb','published'):
            with patch.dict(cards[0],{key:'unexpected'}),self.assertRaises(ValueError):v.verify_writing(cards,profile)
        with self.assertRaises(ValueError):v.verify_writing(cards,lambda _:profile('/about/').replace('recent-writing',''))

    def test_access(self):
        import verify_release as v
        from email.message import Message
        from unittest.mock import MagicMock
        base=v.API+v.MAP+'&__amp_source_origin=https%3A%2F%2Fnew.dawnbringer.net'
        for fault in ('ok','wrong-origin','duplicate','missing-source','hidden','text','redirect','missing','oversize','malformed'):
            with self.subTest(fault=fault),patch.object(v,'build_opener') as build:
                reply=MagicMock()
                reply.status=200
                reply.geturl.return_value=base if fault!='redirect' else v.SITE
                reply.headers=Message()
                reply.headers['Content-Type']='application/json; charset=utf-8' if fault!='text' else 'text/plain'
                reply.headers['Access-Control-Allow-Origin']='*' if fault=='wrong-origin' else v.SITE
                if fault=='duplicate':reply.headers['Access-Control-Allow-Origin']=v.SITE
                if fault!='missing-source':reply.headers['AMP-Access-Control-Allow-Source-Origin']=v.SITE
                if fault!='hidden':reply.headers['Access-Control-Expose-Headers']='X-Test, amp-access-control-allow-source-origin'
                reply.read.return_value={'malformed':b'invalid','missing':b'{}','oversize':b' '*2000001}.get(
                    fault,b'{"items":[{"mailPolicy":{},"transport":{}}]}')
                build.return_value.open.return_value.__enter__.return_value=reply
                if fault=='ok':v.verify_amp_access()
                else:
                    with self.assertRaises(ValueError):v.verify_amp_access()
                self.assertIs(build.call_args.args[0],v.NoRedirect)
                req=build.return_value.open.call_args.args[0]
                self.assertEqual(req.full_url,base)
                self.assertEqual(req.get_header('Origin'),v.SITE)
                self.assertEqual(req.get_method(),'GET')

class PolicyDetails(unittest.TestCase):
    def test_scoped_policy_interpretation(self):
        import verify_release as v,json
        root='/tools/services/?domain=dawnbringer.net&saved='
        common='<amp-list src="'+v.API+v.MAP+'">{{detail.meaning}}</amp-list>'
        pages={root+'spf':common+'{{#detail.rules}}',root+'dmarc':common}
        rule=dict(term='-all',meaning='Fail')
        data=dict(spf=dict(id='test',detail=dict(rules=[rule])),dmarc=dict(id='test',detail=dict(meaning='Policy')))
        def fetch(path,origin=v.SITE):
            if origin==v.SITE:return pages[path]
            self.assertEqual((origin,path),(v.API,v.MAP))
            return json.dumps(dict(items=[dict(mailPolicy=data)]))
        v.verify_saved_policies(fetch)
        for value in (dict(rules=[rule]*9),dict(meaning='Test',private='invalid'),dict(rules=[dict(term='-all')]),None):
            data['spf']['detail']=value
            with self.assertRaises(ValueError):v.verify_saved_policies(fetch)
        data['spf']={'summary':'No saved result'}
        v.verify_saved_policies(fetch)
        pages[root+'spf']=common
        with self.assertRaises(ValueError):v.verify_saved_policies(fetch)

class PublishedComparison(unittest.TestCase):
    def test_scoped_report(self):
        import verify_release as v
        root='/tools/services/?domain=dawnbringer.net'
        path=root+'&report=published'
        link='<a href="'+root+'&amp;report=published">Compare</a>'
        html=('<a href="'+root+'">Back</a><input name="report" value="published">'
              '<amp-list id="comparison" src="'+v.API+'reports/dawnbringer.net">'
              '{{#empty}}{{^compared}}{{#changed}} has-change{{previous}}</amp-list>')
        v.verify_comparison({root:link,path:html}.__getitem__)
        for bad in [html.replace('reports/','spf/'),html.replace('reports/dawnbringer.net','reports'),
                    html.replace('previous','latest'),html.replace(root,'/tools/'),html+html]:
            with self.assertRaises(ValueError):
                v.verify_comparison({root:link,path:bad}.__getitem__)
        with self.assertRaises(ValueError):
            v.verify_comparison({root:link.replace('published','missing')}.__getitem__)

class ImageAudit(unittest.TestCase):
    def test_scoped_webp_files(self):
        import verify_release as v
        cards=[dict(cover=f'/covers/{i}-v1.webp',thumb=f'/covers/{i}-v1.webp') for i in range(1,34)]
        cards.append(dict(cover='/media/dawn/v2.webp',thumb='/media/dawn/v2-thumb.webp'))
        def curl(cmd,**opts):
            self.assertIn('--fail-early',cmd)
            self.assertNotIn('--location',cmd)
            codes=[]
            for i,arg in enumerate(cmd):
                if arg!='--output':continue
                dest,url=cmd[i+1:i+3]
                self.assertTrue(url.startswith(v.SITE+'/'))
                data=b'WEBPVP8L'+(b'same' if fault=='duplicate' else url.encode())
                raw=b'RIFF'+len(data).to_bytes(4,'little')+data
                Path(dest).write_bytes(raw[:-2] if fault=='truncated' else raw)
                codes.append('302 text/html' if fault=='redirect' else '200 image/webp')
            return Mock(stdout='\n'.join(codes),returncode=int(fault=='transfer'))
        fault=None
        with patch('subprocess.run',side_effect=curl) as run:
            v.verify_images(cards)
            self.assertEqual(len(run.call_args_list),2)
            self.assertEqual(sum(call.args[0].count('--output') for call in run.call_args_list),35)
            for fault in ('duplicate','truncated','redirect','transfer'):
                with self.subTest(fault=fault),self.assertRaises(ValueError):v.verify_images(cards)
            run.reset_mock()
            for thumb in ('https://invalid.example/test.webp','/media/../v1.webp','/covers/7-v1.webp?job=1','/tools/'):
                with patch.dict(cards[-1],thumb=thumb),self.assertRaises(ValueError):v.verify_images(cards)
            with self.assertRaises(ValueError):
                v.verify_images([dict(cover=f'/covers/{i}-v1.webp',thumb=f'/covers/{i}-v1.webp') for i in range(1,202)])
            run.assert_not_called()

class FpmSwitch(unittest.TestCase):
    def test_switch_and_restore(self):
        for fail in (True,False):
            with self.subTest(fail=fail),tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp)
                baseline=g['REV']
                (root/baseline).mkdir()
                for name in ('.managed','ready','.initialized','deploy'):
                    (root/name).touch()
                marker=root/'website-revision'
                marker.write_text(baseline)
                deadline=root/'until'
                deadline.write_text('12345')
                def read(*args):
                    if 'port' in args:return '127.0.0.1:18081'
                    if 'ps' in args:return 'a'*12
                    if 'curl' in args:return '401'
                    return 'sha256:'+'1'*64
                checks=Mock(side_effect=[None,RuntimeError('bad response'),None] if fail else [None,None])
                calls=Mock()
                with patch.dict(g,BASE=root,STATE=root,DEV=root,KEY=root/'deploy',SRC=root/baseline,
                       PATCH_PATH=root/'patch.py',development_space=Mock(),checkout=Mock(),
                       website_preflight=Mock(),run=calls,read=read,check=checks,
                       open=lambda name,mode:(root/Path(name).name).open(mode)),patch.dict(os.environ,{}):
                    if fail:
                        with self.assertRaisesRegex(RuntimeError,'bad response'):g['switch_fpm']()
                    else:g['switch_fpm']()
                    self.assertEqual(marker.read_text().strip(),baseline if fail else g['FPM_REV'])
                    self.assertEqual(deadline.read_text(),'12345')
                    self.assertEqual((root/'staging-active').exists(),not fail)
                    starts=[c for c in calls.call_args_list if 'up' in c.args]
                    self.assertEqual(len(starts),2 if fail else 1)
                    for c in starts:
                        self.assertIn('--no-deps',c.args)
                        self.assertNotIn('db-web',c.args)
                        self.assertIn('--wait',c.args)

    def test_patcher_history(self):
        verify=g['verify_installed_patcher']
        historical='e4b1eb588911d2ccaa9e19fc26c5df3933b9d4545ab1959ec6d1ff4ade285a56'
        for digest in (historical,g['OLD_PATCH'],g['SINGLE_SLOT_PATCH'],g['PATCH_SHA']):
            verify(digest)
        for digest in ('',historical[:-1],historical[:-1]+'0','0'*64):
            with self.assertRaisesRegex(RuntimeError,'Review installed patcher'):
                verify(digest)


class WorkerRefresh(unittest.TestCase):
    def setUp(self):
        import worker_refresh as worker
        self.worker = worker
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        app = root/'worker-app'
        (app/'worker').mkdir(parents=True)
        (app/'worker'/'compose.yaml').write_text('fixture')
        self.original = b'# old\necho refs/heads/main refs/heads/main\n'
        self.candidate = self.original.replace(b'old', b'new')
        self.live = app/'update.sh'
        self.backup = app/'update.sh.before-source-refresh'
        self.live.write_bytes(self.original)
        self.live.chmod(0o755)
        self.deadline = root/'until'
        self.deadline.write_text('1798250217')
        settings = patch.multiple(worker, APP=app, LOCK=root/'lock',
                                  PENDING=(root/'manager.pending',root/'worker.pending'),
                                  ORIGINAL=worker.digest(self.original), REVIEWED=worker.digest(self.candidate))
        settings.start()
        self.addCleanup(settings.stop)

    def test_roundtrip(self):
        refresh = self.worker.refresh
        self.assertEqual(refresh('check',self.candidate),'Ready to install')
        self.assertFalse(self.backup.exists())
        self.assertEqual(refresh('install',self.candidate),'Installed')
        self.assertEqual(self.backup.read_bytes(),self.original)
        self.assertEqual(self.backup.stat().st_mode & 0o777,0o600)
        self.assertEqual(self.live.read_bytes(),self.candidate)
        self.assertEqual(refresh('install',self.candidate),'Already installed')
        self.assertEqual(refresh('check',self.candidate),'Installed')
        self.assertEqual(refresh('rollback'),'Restored original')
        self.assertEqual(self.live.read_bytes(),self.original)
        self.assertEqual(self.live.stat().st_mode & 0o777,0o755)
        self.assertEqual(self.deadline.read_text(),'1798250217')
        self.assertEqual(refresh('install',self.candidate),'Installed')

    def test_locked_or_pending(self):
        import fcntl
        w = self.worker
        with w.LOCK.open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            with self.assertRaises(BlockingIOError):
                w.refresh('install',self.candidate)
        for marker in (*w.PENDING,w.APP/'.refresh-base'):
            marker.touch()
            with self.assertRaisesRegex(RuntimeError,'pending'):
                w.refresh('install',self.candidate)
            marker.unlink()
        self.assertFalse(self.backup.exists())
        self.assertEqual(self.live.read_bytes(),self.original)

    def test_fingerprints_and_modes(self):
        w = self.worker
        with self.assertRaisesRegex(RuntimeError,'checksum'):
            w.refresh('install',self.candidate+b' ')
        self.live.chmod(0o777)
        with self.assertRaisesRegex(RuntimeError,'Unsafe'):
            w.refresh('install',self.candidate)
        self.live.chmod(0o755)
        self.live.write_bytes(b'local edits')
        with self.assertRaisesRegex(RuntimeError,'Unrecognized'):
            w.refresh('install',self.candidate)
        self.assertEqual(self.live.read_bytes(),b'local edits')
        self.assertFalse(self.backup.exists())

    def test_symlinks(self):
        for path in (self.live,self.backup):
            if path==self.live:
                path.unlink()
            path.symlink_to(self.deadline)
            with self.assertRaisesRegex(RuntimeError,'Unsafe'):
                self.worker.refresh('install',self.candidate)
            path.unlink()
            self.live.write_bytes(self.original)
            self.live.chmod(0o755)
        self.assertEqual(self.deadline.read_text(),'1798250217')

    def test_access_time_can_advance_on_read(self):
        # Force relatime mounts to update atime on the installer's first read.
        stamp=self.live.stat()
        os.utime(self.live,ns=(1000000000,stamp.st_mtime_ns))
        self.assertEqual(self.worker.refresh('install',self.candidate),'Installed')
        self.assertEqual(self.backup.read_bytes(),self.original)

    def test_same_bytes_replacement_and_permission_drift(self):
        w=self.worker
        original=w.atomic
        for change in ('replace','permissions'):
            def mutate(path,data,mode):
                original(path,data,mode)
                if path==self.backup:
                    if change=='replace':
                        original(self.live,self.original,0o755)
                    else:
                        self.live.chmod(0o700)
            with self.subTest(change=change),patch.object(w,'atomic',side_effect=mutate):
                with self.assertRaisesRegex(RuntimeError,'changed during refresh'):
                    w.refresh('install',self.candidate)
                self.assertEqual(self.live.read_bytes(),self.original)
                self.assertEqual(self.backup.read_bytes(),self.original)
                self.backup.unlink()

    def test_backup_drift(self):
        w = self.worker
        w.refresh('install',self.candidate)
        self.backup.write_bytes(b'changed')
        with self.assertRaisesRegex(RuntimeError,'checksum'):
            w.refresh('rollback')
        self.backup.unlink()
        with self.assertRaisesRegex(RuntimeError,'missing'):
            w.refresh('rollback')
        self.assertEqual(self.live.read_bytes(),self.candidate)

    def test_failed_replace_and_retry(self):
        w = self.worker
        replace = os.replace
        def fail_live(src,dest):
            if dest==self.live:
                raise OSError('simulated replacement failure')
            replace(src,dest)
        with patch.object(os,'replace',side_effect=fail_live):
            with self.assertRaises(OSError):
                w.refresh('install',self.candidate)
        self.assertEqual(self.live.read_bytes(),self.original)
        self.assertEqual(self.backup.read_bytes(),self.original)
        self.assertFalse(list(w.APP.glob('.worker-refresh-*')))
        self.assertEqual(w.refresh('install',self.candidate),'Installed')

    def test_incompatible_wrapper(self):
        data = b'echo refs/heads/main\n'
        with patch.object(self.worker,'REVIEWED',self.worker.digest(data)):
            with self.assertRaisesRegex(RuntimeError,'Incompatible'):
                self.worker.refresh('check',data)

class MigrationAgent(unittest.TestCase):
    def setUp(self):
        import hashlib
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d=self.d=Path(tmp.name)
        for k in ('site','api'):(d/k).touch()
        (d/'dev.py').write_bytes(Path(g['__file__']).read_bytes())
        (d/'until').write_text('1798250200')
        (d/'api-active').write_text('b'*64)
        self.blob=b'local fixture'
        self.request=b'history-v1\n'
        self.changes=''
        def read(*args):
            if 'ls-tree' in args:return 'blob'
            if 'cat-file' in args:return str(len(self.request))
            if 'diff' in args:return self.changes
            raise AssertionError(args)
        def output(args):
            return self.request if args[-1].endswith(('agent-request.txt','drone-request.txt')) else self.blob
        self.calls=[]
        def execute(*args):
            if args[0]=='/bin/bash':
                self.assertEqual(Path(args[1]).read_bytes(),b'local fixture')
                self.calls.append(args[2:])
                if self.fail:raise RuntimeError('restore failed')
        self.fail=False
        for ctx in (patch.dict(g,DEV=d,API=d,PATCH_PATH=d/'unused',read=read,run=execute,
                        MIGRATIONS={'history-v1':('a'*64,'migrations/history.sh',hashlib.sha256(self.blob).hexdigest())}),
                    patch('time.time',return_value=1798250000),patch('subprocess.check_output',side_effect=output)):
            ctx.start()
            self.addCleanup(ctx.stop)
        g['migration_tick']()
        self.assertFalse(self.calls)
        g['enable_migrations']()

    def test_standby_catalog_isolation(self):
        name='drone-standby-v1'
        request=g['DRONE_REQUEST']
        g['MIGRATIONS'][name]=g['MIGRATIONS']['history-v1']
        g['enable_migrations']()
        self.request=(name+'\n').encode()
        with self.assertRaisesRegex(RuntimeError,'outside'):g['migration_tick']()
        g['migration_tick'](request)
        opt=self.d/'release-window'
        opt.write_text('1798250201')
        g['migration_tick'](request)
        opt.write_text('1798250200')
        for hold in ('history-v1.attempt','worker','api-failed','api.pending'):
            (self.d/hold).touch()
            g['migration_tick'](request)
            (self.d/hold).unlink()
        self.assertFalse(self.calls)
        g['migration_tick'](request)
        g['migration_tick'](request)
        self.assertEqual(len(self.calls),1)
        self.assertTrue((self.d/(name+'.done')).is_file())
        self.assertFalse((self.d/'history-v1.done').exists())

    def test_standby_requires_recent_receipts(self):
        check=g['standby_online']
        (self.d/'active').write_text('b'*64)
        root=self.d/'orders'/('B'*64)
        root.mkdir(parents=True)
        for k in ('last-node','last-site','last-unlock','last-bundle','receipt'):
            self.assertFalse(check(self.d))
            (root/k).write_text(json.dumps(dict(status='ok')))
            os.utime(root/k,(1798250000,1798250000))
        self.assertTrue(check(self.d))
        with patch('time.time',return_value=1798250046):self.assertFalse(check(self.d))
        (root/'hold').touch()
        self.assertFalse(check(self.d))

    def test_receipt_prevents_replay(self):
        g['migration_tick']()
        g['enable_migrations']()
        g['migration_tick']()
        self.assertEqual(self.calls,[('enable','1798250200','b'*64)])
        self.assertEqual(json.loads((self.d/'history-v1.done').read_text())['verified'],1798250000)
        self.assertEqual((self.d/'until').read_text(),'1798250200')

    def test_held_on_failure(self):
        self.fail=True
        with self.assertRaisesRegex(RuntimeError,'restore failed'):g['migration_tick']()
        g['migration_tick']()
        self.assertEqual(len(self.calls),1)
        self.assertTrue((self.d/'history-v1.attempt').exists())
        self.assertFalse((self.d/'history-v1.done').exists())

    def test_catalogue_expiry_is_bounded_even_for_manual_approval(self):
        (self.d/'until').write_text(str(g['WINDOW_END']+1))
        with self.assertRaisesRegex(RuntimeError,'window'):
            g['enable_migrations']()
        with self.assertRaisesRegex(RuntimeError,'window'):
            g['migration_tick']()
        self.assertFalse(self.calls)

    def test_previous_history_receipt_only_suppresses_replay(self):
        done=self.d/'history-v1.done'
        receipt=dict(release='history-v1',sha256='625dbba40a2eb860e1dc03d29c5a84caf58869dd741d4a1d2d76e44bffdcb3da')
        done.write_text(json.dumps(receipt))
        with self.assertRaisesRegex(RuntimeError,'receipt'):g['migration_tick']()
        receipt['verified']=1798250000
        done.write_text(json.dumps(receipt))
        g['migration_tick']()
        self.assertFalse(self.calls)
        self.assertEqual(json.loads(done.read_text()),receipt)
        receipt['sha256']='0'*64
        done.write_text(json.dumps(receipt))
        with self.assertRaisesRegex(RuntimeError,'receipt'):g['migration_tick']()

    def test_changed_catalogue_needs_matching_approval(self):
        _,helper,digest=g['MIGRATIONS']['history-v1']
        with patch.dict(g['MIGRATIONS'],{'history-v1':('c'*64,helper,digest)}):
            g['migration_tick']()
            self.assertFalse(self.calls)
            g['enable_migrations']()
            g['migration_tick']()
            self.assertEqual(len(self.calls),1)

    def test_pins(self):
        for req in (b'../outside\n',b'history-v1\nenable',b'x'*65,b'history-v2\n'):
            self.request=req
            with self.assertRaises(RuntimeError):g['migration_tick']()
        self.request=b'history-v1\n'
        for self.changes in (*g['API_FILES'],'debian/README.md','migrations/history.sh'):
            with self.assertRaisesRegex(RuntimeError,'runtime'):g['migration_tick']()
        self.changes=''
        self.blob=b'changed'
        with self.assertRaisesRegex(RuntimeError,'checksum'):g['migration_tick']()
        self.assertFalse(self.calls)

    def test_window_and_holds(self):
        for key in ('api-failed','api.pending','mx.request','policy-v1.attempt'):
            (self.d/key).touch()
            g['migration_tick']()
            (self.d/key).unlink()
        with patch('time.time',return_value=1900000001):g['migration_tick']()
        (self.d/'until').write_text('1798250201')
        g['migration_tick']()
        self.assertFalse(self.calls)

class TemporaryAgent(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d=self.d=Path(tmp.name)
        self.end=str(g['WINDOW_END'])
        for key in ('until','release-window'):(d/key).write_text(self.end)
        self.old=Path(g['__file__']).read_bytes()
        (d/'dev.py').write_bytes(self.old)
        self.new=self.old+b'\n# test update\n'
        sha=lambda b:g['hashlib'].sha256(b).hexdigest()
        self.runinfo=dict(status='completed',conclusion='success',event='push',workflow_id=462593177,
            path='.github/workflows/dawn.yml',actor=dict(id=7858578),repository=dict(id=1505700211),
            head_repository=dict(id=1505700211),head_branch='main',head_sha='a'*64,run_number=166)
        self.files={'agent-release.json':json.dumps({'from':sha(self.old),'to':sha(self.new),'until':int(self.end)}).encode(),
            'dawn.yml':Path('.github/workflows/dawn.yml').read_bytes(),
            'site.py':self.new,'SHA256SUMS':(sha(self.new)+'  site.py\n').encode()}
        def fetch(url):
            if 'api.github.com' in url:return json.dumps({'workflow_runs':[self.runinfo]}).encode()
            return self.files[url.split('/')[-1]]
        def activate(*args):
            self.assertEqual(args[-2:],('--accept-window-release',self.end))
            (d/'dev.py').write_bytes(Path(args[2]).read_bytes())
        self.fetch=Mock(side_effect=fetch)
        self.run=Mock(side_effect=activate)
        for ctx in (patch.dict(g,DEV=d,PATCH_PATH=d/'unused',release_fetch=self.fetch,run=self.run),
                    patch('time.time',return_value=int(self.end)-100)):
            ctx.start()
            self.addCleanup(ctx.stop)

    def test_once(self):
        g['window_update']()
        self.assertEqual((self.d/'dev.py').read_bytes(),self.new)
        self.assertEqual((self.d/'until').read_text(),self.end)
        self.assertEqual((self.d/'release-number').read_text(),'166')
        self.run.assert_called_once()

    def test_no_extension(self):
        with patch('time.time',return_value=int(self.end)):g['window_update']()
        (self.d/'until').write_text(str(int(self.end)+1))
        with self.assertRaises(RuntimeError):g['window_update']()
        (self.d/'until').write_text(str(int(self.end)-1))
        g['window_update']()
        self.fetch.assert_not_called()
        self.run.assert_not_called()

    def test_invalid(self):
        self.runinfo['conclusion']='failure'
        g['window_update']()
        self.runinfo['conclusion']='success'
        self.runinfo['head_branch']='topic'
        with self.assertRaises(RuntimeError):g['window_update']()
        self.runinfo['head_branch']='main'
        for key in ('dawn.yml','site.py','SHA256SUMS'):
            old=self.files[key]
            self.files[key]=b'changed'
            with self.assertRaises(RuntimeError):g['window_update']()
            self.files[key]=old
        self.run.assert_not_called()

    def test_expired_during_fetch(self):
        fn=self.fetch.side_effect
        def expire(url):
            if url.endswith('SHA256SUMS'):(self.d/'until').unlink()
            return fn(url)
        self.fetch.side_effect=expire
        g['check_window_update']()
        self.run.assert_not_called()

class WorkerAgentWindow(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d=self.d=Path(tmp.name)
        (d/'worker').touch()
        (d/'dev.py').write_bytes(b'previous')
        (d/'update.sh').write_bytes(b'worker')
        (d/'override').write_text('[Service]\nExecStart=\nExecStart=/usr/bin/python3 -I /opt/dawn-dev/dev.py --worker-update\n')
        (d/'until').write_text(str(g['WINDOW_END']-60))
        sha=lambda s:g['hashlib'].sha256(s).hexdigest()
        self.commands=Mock()
        for ctx in (patch.dict(g,DEV=d,WORKER=d,DROP=d/'override',PATCH_PATH=d/'patch.py',
                WORKER_PENDING=d/'manager.pending',WORKER_UPDATERS=(sha(b'worker'),),
                ORIGINAL_DEV=sha(b'previous'),read=Mock(return_value='active'),run=self.commands),
                patch('time.time',return_value=g['WINDOW_END']-300)):
            ctx.start()
            self.addCleanup(ctx.stop)

    def test_worker_only(self):
        d=self.d
        g['arm_worker_window']()
        self.commands.assert_called_once_with('systemctl','start','--no-block','dawn-dev@worker.service')
        self.assertEqual((d/'dev.previous').read_bytes(),b'previous')
        self.assertEqual((d/'update.sh').read_bytes(),b'worker')
        self.assertEqual((d/'release-window').read_text(),str(g['WINDOW_END']-60))
        self.assertEqual((d/'until').read_text(),str(g['WINDOW_END']-60))
        self.assertFalse((d/'migration-approval.json').exists())
        with self.assertRaises(RuntimeError):g['enable_migrations']()
        g['arm_worker_window'](str(g['WINDOW_END']-60))
        self.assertEqual(self.commands.call_count,1)
        with patch('time.time',return_value=g['WINDOW_END']-60):
            self.assertFalse(g['active']())
            with self.assertRaises(RuntimeError):g['arm_worker_window']()
        g['stop']()
        for key in ('until','override','release-window'):self.assertFalse((d/key).exists())

    def test_later_worker_clock_is_capped(self):
        (self.d/'until').write_text(str(g['WINDOW_END']+200))
        g['arm_worker_window']()
        self.assertEqual((self.d/'release-window').read_text(),str(g['WINDOW_END']))
        with patch('time.time',return_value=g['WINDOW_END']):
            self.assertFalse(g['active']())
            with patch('os.execv',side_effect=SystemExit) as execute:
                with self.assertRaises(SystemExit):g['worker_update']()
                execute.assert_called_once_with('/bin/bash',['bash',str(self.d/'update.sh')])

    def test_holds(self):
        for name in ('api','site','worker.pending','manager.pending','.refresh-base'):
            (self.d/name).touch()
            with self.assertRaises(RuntimeError):g['arm_worker_window']()
            (self.d/name).unlink()
        (self.d/'update.sh').write_bytes(b'other')
        with self.assertRaises(RuntimeError):g['arm_worker_window']()
        self.assertEqual((self.d/'dev.py').read_bytes(),b'previous')
        self.commands.assert_not_called()

class CacheBaseline(unittest.TestCase):
    def test_only_reviewed_stacks(self):
        for changes,expected in [(['views/home.php','stack/compose.yaml'],True),
                (['stack/cache.conf','stack/feed.sql'],False),(['stack/cache.conf','docs/test.md'],True)]:
            with patch.dict(g,REV=g['CACHE_REV'],run=Mock(side_effect=changes)):
                self.assertEqual(g['source_allowed'](['git'],'candidate'),expected)

    def test_skip(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            with patch.dict(g,REV=g['FPM_REV'],BASE=d,DEV=d,run=Mock(),window_deadline=lambda:'123'):
                g['cache_upgrade']([],None)
                (d/'release-window').write_text('999')
                g['cache_upgrade']([],None)
                (d/'release-window').write_text('123')
                (d/'staging-active').touch()
                (d/'cache-v1.attempt').touch()
                g['cache_upgrade']([],None)
                g['run'].assert_not_called()

    def test_switch(self):
        for case in ('ok','patch','expired','hash','rollback','drift','preflight'):
            with self.subTest(case=case),tempfile.TemporaryDirectory() as tmp:
                d=Path(tmp)
                marker=d/'website-revision'
                marker.write_text(g['FPM_REV'])
                (d/'release-window').write_text('123')
                candidate=d/'new'
                (candidate/'stack').mkdir(parents=True)
                (candidate/'stack/cache.conf').write_bytes(b'test')
                ident='sha256:'+'1'*64
                def read(*a):
                    if 'ps' in a:return 'id'
                    if 'port' in a:return '127.0.0.1:18081'
                    if '{{.Config.Image}}' in a:return 'dawn-patch-cache:active' if case=='patch' else 'nginx:1.28-alpine'
                    if 'inspect' in a:return 'other' if case=='drift' and 'image' in a else ident
                    return 'missing' if case=='rollback' else 'X-Dawn-Cache-Policy: get-only-v1'
                run=Mock(side_effect=RuntimeError if case=='preflight' else None)
                with patch.dict(g,BASE=d,DEV=d,check=Mock(),run=run,read=read,
                        window_deadline=lambda:'124' if case=='expired' else '123',
                        CACHE_HASH='' if case=='hash' else g['hashlib'].sha256(b'test').hexdigest()):
                    ok=case in ('ok','patch')
                    if ok:g['cache_switch'](candidate,d/'old')
                    else:
                        with self.assertRaises(RuntimeError):g['cache_switch'](candidate,d/'old')
                    self.assertEqual(marker.read_text().strip(),g['CACHE_REV' if ok else 'FPM_REV'])
                    switches=[c.args for c in run.call_args_list if 'up' in c.args]
                    self.assertEqual(len(switches),1 if ok else 2 if case=='rollback' else 0)
                    self.assertTrue(all(a[-1]=='cache' and '--no-deps' in a for a in switches))
                    if case=='rollback':self.assertIn(d/'old/stack/compose.yaml',switches[-1])
                    if case=='patch':self.assertIn(d/'cache-v1-image.json',switches[0])

class InertCoreReceiver(unittest.TestCase):
    def setUp(self):
        import contextlib
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.d=Path(self.tmp.name)
        self.old=b'known predecessor';self.new=b'# inert verified successor fixture\n'
        self.now=g['WINDOW_END']-3600;self.deadline=g['WINDOW_END']
        self.runinfo=dict(status='completed',conclusion='success',event='push',workflow_id=462593177,
            path='.github/workflows/dawn.yml',actor=dict(id=7858578),repository=dict(id=1505700211),
            head_repository=dict(id=1505700211),head_branch='main',head_sha='a'*64,run_number=212)
        h=g['core_hash'];self.files={'agent-release.json':g['core_encode'](dict(from_dummy=0)),
              'dawn.yml':Path('.github/workflows/dawn.yml').read_bytes(),'site.py':self.new,
              'SHA256SUMS':(h(self.new)+'  site.py\n').encode()}
        self.files['agent-release.json']=g['core_encode']({'from':h(self.old),'to':h(self.new),'until':self.deadline})
        self.calls=[]
        def fetch(url):
            self.calls.append(url)
            if 'api.github.com' in url:return json.dumps({'workflow_runs':[self.runinfo]}).encode()
            return self.files[url.split('/')[-1]]
        self.fetch=fetch
        p=patch.dict(g,DEV=self.d,CORE_PREVIOUS=h(self.old));p.start();self.addCleanup(p.stop)
        t=patch('time.time',return_value=self.now);t.start();self.addCleanup(t.stop)
    def test_exact_bootstrap_run_feed_and_reject_wrong_predecessor(self):
        f=g['core_bootstrap_feed'];r=f(self.new,self.old,self.deadline,self.fetch,211)
        self.assertEqual(r['receiver_sha256'],g['core_hash'](self.new));self.assertEqual(r['deadline'],self.deadline)
        for previous,number,deadline in ((b'other',211,self.deadline),(self.old,212,self.deadline),(self.old,211,self.deadline+1)):
            with self.assertRaises(RuntimeError):f(self.new,previous,deadline,self.fetch,number)
        for key,bad in (('head_branch','topic'),('conclusion','failure'),('event','pull_request'),('actor',{'id':1}),('head_repository',{'id':2})):
            prior=self.runinfo[key];self.runinfo[key]=bad
            with self.assertRaises(RuntimeError):f(self.new,self.old,self.deadline,self.fetch,211)
            self.runinfo[key]=prior
        for path in ('dawn.yml','site.py','SHA256SUMS'):
            old=self.files[path];self.files[path]=b'changed'
            with self.assertRaises(RuntimeError):f(self.new,self.old,self.deadline,self.fetch,211)
            self.files[path]=old
    def test_website_only_bootstrap_no_api_or_timer_or_expiry_write(self):
        import contextlib
        d=self.d;candidate=d/'candidate.py';candidate.write_bytes(self.new)
        (d/'dev.py').write_bytes(self.old);(d/'site').write_text('enabled')
        (d/'until').write_text(str(self.deadline));(d/'release-window').write_text(str(self.deadline))
        (d/'release-number').write_text('211')
        before={x:(d/x).read_bytes() for x in ('site','until','release-window')}
        @contextlib.contextmanager
        def lock(_):yield
        def cdir(path,mode=0o700,create=False):
            if create:path.mkdir(exist_ok=True)
            assert path.is_dir()
            return path
        with patch.dict(g,__file__=str(candidate),core_fixed=lambda p,*_:p.read_bytes(),
                        core_dir=cdir,core_lock=lock,PATCH_PATH=d/'patch.py'),patch('os.geteuid',return_value=0):
            p=g['core_bootstrap'](manual=True,fetch=self.fetch)
            self.assertEqual((d/'dev.py').read_bytes(),self.new)
            self.assertEqual((d/'core-receiver'/'bootstrap.previous').read_bytes(),self.old)
            self.assertEqual(json.loads((d/'core-receiver'/'bootstrap.json').read_text()),p)
            self.assertEqual((d/'release-number').read_text(),'212')
            self.assertFalse((d/'core-receiver'/'bootstrap.pending').exists())
            self.assertEqual({x:(d/x).read_bytes() for x in before},before)
            self.assertFalse((d/'api').exists());self.assertFalse((d/'migration-approval.json').exists())
            count=len(self.calls);self.assertEqual(g['core_bootstrap'](manual=True,fetch=self.fetch),p)
            self.assertEqual(len(self.calls),count)
    def test_bootstrap_no_auto_without_previous_opt_and_worker_denied(self):
        import contextlib
        d=self.d;candidate=d/'candidate.py';candidate.write_bytes(self.new)
        (d/'dev.py').write_bytes(self.old);(d/'site').write_text('enabled');(d/'until').write_text(str(self.deadline))
        def cdir(path,mode=0o700,create=False):return path
        with patch.dict(g,__file__=str(candidate),core_fixed=lambda p,*_:p.read_bytes(),core_dir=cdir),patch('os.geteuid',return_value=0):
            with self.assertRaises((RuntimeError,FileNotFoundError)):g['core_bootstrap'](str(self.deadline),fetch=self.fetch)
            self.assertFalse(self.calls);self.assertEqual((d/'dev.py').read_bytes(),self.old)
            (d/'worker').touch()
            with self.assertRaises(RuntimeError):g['core_bootstrap'](manual=True,fetch=self.fetch)
            self.assertFalse(self.calls)
    def test_exact_separate_signed_manifest_and_database_exclusion(self):
        import subprocess,base64
        d=self.d;k=d/'fixture-key.pem';pub=d/'fixture-pub.der';raw=d/'fixture-manifest';sig=d/'fixture-signature'
        subprocess.run(['/usr/bin/openssl','genpkey','-algorithm','ED25519','-out',str(k)],check=True,capture_output=True)
        subprocess.run(['/usr/bin/openssl','pkey','-in',str(k),'-pubout','-outform','DER','-out',str(pub)],check=True,capture_output=True)
        pk=pub.read_bytes();h=g['core_hash'];enc=g['core_encode']
        state={'role':'website','services':{'cache':{'image':'sha256:'+'1'*64}}}
        b=dict(schema='dawn-core-baseline-v1',role='website',node_sha256='a'*64,checked=self.now-10,
               state=state,state_sha256=h(enc(state)),deployment=False)
        m=dict(schema=g['CORE_SCHEMA'],role='website',purpose='container-release-review',repository=g['REPO'],
               source_revision='b'*40,sequence=1,node_sha256=b['node_sha256'],baseline_sha256=b['state_sha256'],
               images={'cache':'sha256:'+'2'*64},contract_sha256='c'*64,created=self.now-5,expires=self.now+500)
        def package(manifest):
            raw.write_bytes(enc(manifest))
            subprocess.run(['/usr/bin/openssl','pkeyutl','-sign','-inkey',str(k),'-rawin','-in',str(raw),'-out',str(sig)],check=True,capture_output=True)
            o=dict(manifest=base64.b64encode(raw.read_bytes()).decode(),signature=base64.b64encode(sig.read_bytes()).decode())
            c=dict(schema='dawn-core-owner-consent-v1',role='website',node_sha256=b['node_sha256'],
                 manifest_sha256=h(raw.read_bytes()),baseline_sha256=b['state_sha256'],key_sha256=h(pk),
                 sequence=1,expires=self.now+600,stage_only=True,deploy=False)
            return o,c
        f=g['core_verify_offer'];o,c=package(m)
        self.assertEqual(f('website',o,c,pk,b,self.now,self.deadline)[0],m)
        for key,value in (('role','broker'),('purpose','remote-shell'),('images',{'db-web':'sha256:'+'2'*64}),
             ('images',{'broker':'sha256:'+'2'*64}),('expires',self.deadline+1),('source_revision','main')):
            invalid=dict(m,**{key:value});bad,owner=package(invalid)
            with self.subTest(key=key),self.assertRaises(RuntimeError):f('website',bad,owner,pk,b,self.now,self.deadline)
        for k2,v in (('deploy',True),('key_sha256','e'*64),('manifest_sha256','e'*64),('role','api'),('expires',self.now)):
            with self.assertRaises(RuntimeError):f('website',o,dict(c,**{k2:v}),pk,b,self.now,self.deadline)
        with self.assertRaises(RuntimeError):f('website',o,c,pk,dict(b,checked=self.now-3601),self.now,self.deadline)
        with self.assertRaises(subprocess.CalledProcessError):f('website',dict(o,signature=base64.b64encode(b'0'*64).decode()),c,pk,b,self.now,self.deadline)
    def test_readonly_exact_selector_and_no_unknown_runtime_path(self):
        cid='1'*64;img='sha256:'+'2'*64;cfg='3'*64;started='2026-12-24T05:30:01.123456Z'
        base=Path('/opt/dawn-web/'+'b'*40+'/stack/compose.yaml')
        def read(*a):
            if a[1]=='ps':self.assertIn('label=com.docker.compose.service=cache',a);return cid
            if a[1]=='inspect':return '|'.join((cid,img,'nginx:1.28-alpine','true',started,'dawn-web','cache',cfg,str(base),'healthy'))
            if a[1]=='image':return img
            raise AssertionError(a)
        r=g['core_container']('website','cache','dawn-web',read)
        with patch.dict(g,core_fixed=lambda path,*_:('fixture:'+str(path)).encode()):
            self.assertEqual(g['core_config_list']('website','cache',r,base),[g['core_hash'](('fixture:'+str(base)).encode())])
            with self.assertRaises(RuntimeError):g['core_config_list']('website','cache',dict(r,config_files='/etc/shadow'),base)
        with self.assertRaises(RuntimeError):g['core_container']('website','broker','dawn-api',read)
        with self.assertRaises(RuntimeError):g['core_container']('api','broker','dawn-api',read)
        self.assertFalse(g['CORE_DEPLOY_ALLOWED'])

class IndependentWebsiteDiscovery(unittest.TestCase):
    def setUp(self):
        import contextlib
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.now=g['WINDOW_END']-7200
        self.roles=('website',)
        self.state={'role':'website','services':{'cache':{'image':'sha256:'+'1'*64}}}
        self.calls=[]
        self.node='a'*64
        @contextlib.contextmanager
        def lock(path):
            self.calls.append(('lock',str(path)));yield
        def read(role):
            self.calls.append(('observe',role));return json.loads(json.dumps(self.state))
        self.observe=read
        for ctx in (patch.dict(g,DEV=self.root,core_root=lambda:self.root,core_local_roles=lambda:self.roles,
                         core_node=lambda:self.node,core_lock=lock,core_deadline=lambda:g['WINDOW_END'],
                         core_fixed=lambda p,*_:p.read_bytes()),
                    patch('time.time',side_effect=lambda:self.now)):
            ctx.start();self.addCleanup(ctx.stop)
    def record(self,**kw):
        return g['core_record']('website',observe=self.observe,**kw)
    def test_exact_same_state_refresh_only_checked(self):
        first=self.record();self.now+=3700
        second=self.record(refresh_same=True)
        self.assertEqual(second['checked'],self.now)
        self.assertEqual({k:v for k,v in first.items() if k!='checked'},
                         {k:v for k,v in second.items() if k!='checked'})
        self.assertEqual(json.loads((self.root/'website.baseline.json').read_text()),second)
        self.assertEqual(self.calls.count(('observe','website')),4)
    def test_changed_state_node_and_corrupt_baseline_not_refreshed(self):
        first=self.record();p=self.root/'website.baseline.json';original=p.read_bytes()
        self.now+=60
        self.state['services']['cache']['image']='sha256:'+'2'*64
        with self.assertRaisesRegex(RuntimeError,'drift'):self.record(refresh_same=True)
        self.assertEqual(p.read_bytes(),original)
        self.state=first['state'];self.node='b'*64
        with self.assertRaisesRegex(RuntimeError,'drift'):self.record(refresh_same=True)
        self.assertEqual(p.read_bytes(),original)
        self.node='a'*64
        bad=dict(first,state={'corrupt':True});p.write_bytes(g['core_encode'](bad))
        with self.assertRaisesRegex(RuntimeError,'drift'):self.record(refresh_same=True)
        self.assertEqual(json.loads(p.read_bytes()),bad)
    def test_backwards_clock_holds_without_rewrite(self):
        self.record();p=self.root/'website.baseline.json';original=p.read_bytes()
        self.now-=1
        with self.assertRaisesRegex(RuntimeError,'clock'):self.record(refresh_same=True)
        self.assertEqual(p.read_bytes(),original)
    def test_website_only_local_inbox_no_api_or_external_fetch(self):
        f=g['core_discover_website_stage'];seen=[]
        with patch.dict(g,core_stage=lambda role,**kw:seen.append((role,kw)) or 'staged-inert',
                        run=Mock(side_effect=AssertionError('No host operation')),
                        release_fetch=Mock(side_effect=AssertionError('No fetch'))):
            self.assertEqual(f(),'held-no-local-website-offer')
            for name in ('website.offer.json','website.consent.json','website.release.der'):
                (self.root/name).write_bytes(b'fixture')
            self.assertEqual(f(),'staged-inert')
            self.assertEqual(seen,[('website',{'refresh_same':True})])
            self.roles=('api','broker')
            with self.assertRaisesRegex(RuntimeError,'Website role'):f()
    def test_staged_exact_replay_is_idempotent_and_drift_held(self):
        for name,value in (('website.offer.json',b'{}'),('website.consent.json',b'{}'),('website.release.der',b'fixture')):
            (self.root/name).write_bytes(value)
        baseline=self.record();m=dict(sequence=1,baseline_sha256=baseline['state_sha256'],
                        images={'cache':'sha256:'+'2'*64},expires=self.now+600)
        path=self.root/'website.staged.json';h='c'*64
        calls=[]
        actual_write=g['core_write']
        def write(p,v,*args):calls.append(p);return actual_write(p,v,*args)
        with patch.dict(g,core_record=lambda role,**kw:baseline,core_verify_offer=lambda *a:(m,h),core_write=write):
            self.assertEqual(g['core_stage']('website',refresh_same=True),'staged-inert')
            prior=path.read_bytes();self.assertEqual(calls,[path])
            self.assertEqual(g['core_stage']('website',refresh_same=True),'staged-inert')
            self.assertEqual(calls,[path]);self.assertEqual(path.read_bytes(),prior)
            drift=json.loads(prior);drift['deployment']=True;path.write_bytes(g['core_encode'](drift))
            with self.assertRaisesRegex(RuntimeError,'receipt drift'):g['core_stage']('website',refresh_same=True)
            self.assertEqual(calls,[path]);self.assertEqual(json.loads(path.read_bytes()),drift)
    def test_broker_signed_targets_exclude_enrollment_siblings(self):
        # Actual role-specific signature test. Public key fixture stays in temp.
        import subprocess,base64
        k=self.root/'fixture-key.pem';pub=self.root/'fixture-pub.der';raw=self.root/'fixture-manifest';sig=self.root/'fixture-signature'
        subprocess.run(['/usr/bin/openssl','genpkey','-algorithm','ED25519','-out',str(k)],check=True,capture_output=True)
        subprocess.run(['/usr/bin/openssl','pkey','-in',str(k),'-pubout','-outform','DER','-out',str(pub)],check=True,capture_output=True)
        pk=pub.read_bytes();h=g['core_hash'];enc=g['core_encode']
        state={'role':'broker','services':{'broker':{'image':'sha256:'+'1'*64}}}
        b=dict(schema='dawn-core-baseline-v1',role='broker',node_sha256=self.node,checked=self.now-10,
               state=state,state_sha256=h(enc(state)),deployment=False)
        m=dict(schema=g['CORE_SCHEMA'],role='broker',purpose='container-release-review',
               repository='AngeliqueDawnbringer/dawnbringer-api',source_revision='b'*64,sequence=1,
               node_sha256=self.node,baseline_sha256=b['state_sha256'],images={'broker':'sha256:'+'2'*64},
               contract_sha256='c'*64,created=self.now-5,expires=self.now+500)
        def package(manifest):
            raw.write_bytes(enc(manifest))
            subprocess.run(['/usr/bin/openssl','pkeyutl','-sign','-inkey',str(k),'-rawin','-in',str(raw),'-out',str(sig)],check=True,capture_output=True)
            o=dict(manifest=base64.b64encode(raw.read_bytes()).decode(),signature=base64.b64encode(sig.read_bytes()).decode())
            c=dict(schema='dawn-core-owner-consent-v1',role='broker',node_sha256=self.node,
                 manifest_sha256=h(raw.read_bytes()),baseline_sha256=b['state_sha256'],key_sha256=h(pk),
                 sequence=1,expires=self.now+600,stage_only=True,deploy=False)
            return o,c
        f=g['core_verify_offer'];o,c=package(m)
        self.assertEqual(f('broker',o,c,pk,b,self.now,g['WINDOW_END'])[0],m)
        for target in ('intake','review','issuer','notify','db-api','public','observer','website'):
            bad,owner=package(dict(m,images={'broker':'sha256:'+'2'*64,target:'sha256:'+'3'*64}))
            with self.subTest(target=target),self.assertRaises(RuntimeError):f('broker',bad,owner,pk,b,self.now,g['WINDOW_END'])
        self.assertEqual(g['CORE_RELEASE_TARGETS']['broker'],frozenset(('broker',)))
        self.assertFalse(g['CORE_DEPLOY_ALLOWED'])

class CoreCaptureDiagnostics(unittest.TestCase):
    def setUp(self):
        import contextlib
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.now=g['WINDOW_END']-3600
        @contextlib.contextmanager
        def lock(_):yield
        for ctx in (patch.dict(g,core_root=lambda:self.root,core_lock=lock),patch('time.time',return_value=self.now)):
            ctx.start();self.addCleanup(ctx.stop)
    def capture(self,role='website'):
        g['core_tick_capture'](role)
        return json.loads((self.root/(role+'.capture-status.json')).read_text())
    def test_baseline_success_refreshes_only_through_observer(self):
        seen=[]
        with patch.dict(g,core_record=lambda role,**kw:seen.append((role,kw))):
            v=self.capture()
        self.assertEqual(seen,[('website',{'refresh_same':True})]);self.assertEqual(v,dict(schema='dawn-core-capture-status-v1',role='website',checked=self.now,status='verified',reason='none',deployment=False))
        self.assertEqual((self.root/'website.capture-status.json').stat().st_mode&0o777,0o600)
    def test_hold_enum_only_no_secret_or_state_change(self):
        import subprocess
        path=self.root/'website.baseline.json';path.write_text('prior immutable baseline')
        for error,reason in ((RuntimeError('Actual FPM configuration differs'),'config-drift'),(RuntimeError('some secret path'),'unknown'),(subprocess.CalledProcessError(1,['secret'],output=b'secret'),'observation-command'),(FileNotFoundError('secret'),'required-file-missing')):
            def hold(*a,**kw):raise error
            with patch.dict(g,core_record=hold):v=self.capture()
            self.assertEqual((v['status'],v['reason']),('held',reason));self.assertNotIn('secret',json.dumps(v));self.assertEqual(path.read_text(),'prior immutable baseline')
    def test_untrusted_receiver_or_unknown_role_no_receipt(self):
        with patch.dict(g,core_root=lambda:(_ for _ in ()).throw(RuntimeError('guard failed')),core_record=lambda *a,**kw:self.fail('unexpected observation')):
            g['core_tick_capture']('website');g['core_tick_capture']('arbitrary')
        self.assertEqual(list(self.root.iterdir()),[])

class DiagnosticReceiverTransition(unittest.TestCase):
    def setUp(self):
        import contextlib
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.d=Path(self.tmp.name)
        self.root=self.d/'core-receiver';self.root.mkdir();self.old=b'first predecessor';self.previous=b'inert receipt receiver';self.candidate=b'# diagnostic successor fixture\n';self.file=self.d/'candidate.py';self.file.write_bytes(self.candidate)
        self.deadline=g['WINDOW_END'];self.now=self.deadline-1800;h=g['core_hash'];enc=g['core_encode']
        self.origin=dict(revision='a'*64,run_number=218,predecessor_sha256=h(self.old),receiver_sha256=h(self.previous),deadline=self.deadline)
        (self.root/'bootstrap.json').write_bytes(enc(self.origin)+b'\n');(self.root/'bootstrap.previous').write_bytes(self.old)
        (self.d/'dev.py').write_bytes(self.previous);(self.d/'until').write_text(str(self.deadline));(self.d/'release-window').write_text(str(self.deadline));(self.d/'release-number').write_text('218');(self.d/'api').write_text('enabled')
        self.files={'agent-release.json':enc({'from':h(self.previous),'to':h(self.candidate),'until':self.deadline}), 'dawn.yml':Path('.github/workflows/dawn.yml').read_bytes(),'site.py':self.candidate,'SHA256SUMS':(h(self.candidate)+'  site.py\n').encode()}
        self.runinfo=dict(status='completed',conclusion='success',event='push',workflow_id=462593177,path='.github/workflows/dawn.yml',actor=dict(id=7858578),repository=dict(id=1505700211),head_repository=dict(id=1505700211),head_branch='main',head_sha='b'*64,run_number=219)
        self.calls=[]
        def fetch(url):
            self.calls.append(url)
            if 'api.github.com' in url:return json.dumps({'workflow_runs':[self.runinfo]}).encode()
            return self.files[url.split('/')[-1]]
        self.fetch=fetch
        @contextlib.contextmanager
        def lock(_):yield
        for ctx in (patch.dict(g,DEV=self.d,__file__=str(self.file),CORE_PREVIOUS=h(self.old),CORE_DIAGNOSTIC_PREVIOUS=h(self.previous),CORE_SOURCE_PREVIOUS=h(self.candidate),core_dir=lambda p,*a,**kw:p,core_fixed=lambda p,*_:p.read_bytes(),core_lock=lock,PATCH_PATH=self.d/'patch.py'),patch('time.time',return_value=self.now),patch('os.geteuid',return_value=0)):
            ctx.start();self.addCleanup(ctx.stop)
    def accept(self):return g['core_diagnostic_bootstrap'](str(self.deadline),self.fetch)
    def test_exact_chain_preserves_original_and_no_runtime_or_cutoff_change(self):
        immutable={p:p.read_bytes() for p in (self.root/'bootstrap.json',self.root/'bootstrap.previous',self.d/'until',self.d/'release-window',self.d/'release-number',self.d/'api')}
        result=self.accept();self.assertEqual((self.d/'dev.py').read_bytes(),self.candidate)
        self.assertEqual((self.root/'diagnostics.previous').read_bytes(),self.previous);self.assertEqual(json.loads((self.root/'diagnostics.json').read_text()),result)
        self.assertEqual({p:p.read_bytes() for p in immutable},immutable);self.assertEqual(g['core_root'](),self.root)
        n=len(self.calls);self.assertEqual(self.accept(),result);self.assertEqual(len(self.calls),n)
    def test_interrupted_swap_recovers_without_claiming_old_receiver_is_new(self):
        write=g['core_write']
        def fail(path,*args):
            if path==self.d/'dev.py':raise RuntimeError('simulated crash before swap')
            return write(path,*args)
        with patch.dict(g,core_write=fail):
            with self.assertRaises(RuntimeError):self.accept()
        self.assertEqual((self.d/'dev.py').read_bytes(),self.previous);self.assertTrue((self.root/'diagnostics.json').exists())
        with self.assertRaises((RuntimeError,FileNotFoundError)):g['core_root']()
        p=self.accept();self.assertEqual(g['core_diagnostic_receipt'](self.root,self.candidate,self.deadline),p)
    def test_origin_drift_wrong_run_no_opt_and_worker_denied(self):
        origin=self.root/'bootstrap.json';raw=origin.read_bytes();origin.write_text('{}')
        with self.assertRaises(RuntimeError):self.accept()
        origin.write_bytes(raw);self.runinfo['run_number']=218
        with self.assertRaises(RuntimeError):self.accept()
        self.runinfo['run_number']=219;opt=self.d/'release-window';opt.unlink()
        with self.assertRaises(FileNotFoundError):self.accept()
        opt.write_text(str(self.deadline));(self.d/'worker').touch()
        with self.assertRaises(RuntimeError):self.accept()
        self.assertEqual((self.d/'dev.py').read_bytes(),self.previous);self.assertFalse((self.root/'diagnostics.json').exists())
    def test_post_swap_original_or_chain_tamper_fails_closed(self):
        self.accept();p=self.root/'bootstrap.previous';p.write_bytes(b'changed')
        with self.assertRaises(RuntimeError):g['core_root']()
        p.write_bytes(self.old);p=self.root/'diagnostics.previous';p.write_bytes(b'changed')
        with self.assertRaises(RuntimeError):g['core_root']()

class CoreCaptureReadback(unittest.TestCase):
    def test_only_fixed_scope_enum_and_age(self):
        with tempfile.TemporaryDirectory() as td:
            d=Path(td);now=g['WINDOW_END']-3600
            with patch.dict(g,core_root=lambda:d,core_local_roles=lambda:('website','api','broker'),core_fixed=lambda p,*_:p.read_bytes()),patch('time.time',return_value=now):
                g['core_capture_status'](d,'website','held','image-tag')
                g['core_capture_status'](d,'api','verified','none')
                p=d/'api.capture-status.json';x=json.loads(p.read_bytes());x['checked']=now-301;p.write_bytes(g['core_encode'](x))
                a,b,c=g['core_capture_report']();self.assertEqual((a['status'],a['reason']),('held','image-tag'));self.assertEqual(b['status'],'overdue');self.assertEqual(c['status'],'unknown')
                x['reason']='secret';p.write_bytes(g['core_encode'](x));self.assertEqual(g['core_capture_report']()[1]['status'],'unknown');self.assertNotIn('secret',json.dumps(g['core_capture_report']()))

class ExactWebsiteSourceReview(unittest.TestCase):
    def setUp(self):
        self.target=g['SOURCE_REVIEW_TARGET'];self.paths=g['SOURCE_REVIEW_PROTECTED'];self.tree=g['SOURCE_REVIEW_TREE'];self.runtime=['100644 blob '+'a'*40+'\tviews/path'+str(i)+'.php' for i in range(194)]
        self.diffs=[x for p in self.paths for x in ('A',p)]+['M','views/backlog.php']
        def read(*a):
            if 'rev-parse' in a:return self.tree
            if 'ls-tree' in a:
                p=a[-1];return '' if g['CACHE_REV'] in a else '100644 blob '+self.paths[p]+'\t'+p
            raise AssertionError(a)
        def run(*a,**kw):
            if 'diff' in a:return '\0'.join(self.diffs+[''])
            if 'ls-tree' in a:return '\0'.join(self.runtime+[''])
            raise AssertionError(a)
        self.read=read;self.run=run
        p=patch.dict(g,REV=g['CACHE_REV'],read=read,run=run);p.start();self.addCleanup(p.stop)
    def test_exact_frozen_tree_and_diff(self):
        check=g['source_review_inventory'];self.assertTrue(check(['git'],self.target))
        self.assertFalse(g['allowed']('ops/status-export.php\0')) # unchanged general guard
        with self.assertRaises(RuntimeError):check(['git'],'b'*40)
        self.tree='a'*40
        with self.assertRaises(RuntimeError):check(['git'],self.target)
    def test_no_other_protected_path_or_symlink(self):
        check=g['source_review_inventory'];self.diffs+=['A','ops/unreviewed.sh']
        with self.assertRaises(RuntimeError):check(['git'],self.target)
        self.diffs=self.diffs[:-2];self.runtime[0]=self.runtime[0].replace('100644','120000')
        with self.assertRaises(RuntimeError):check(['git'],self.target)
    def test_default_no_exception_and_exact_missing_baseline_denied(self):
        self.assertIs(g['SOURCE_REVIEW_AUTHORIZED'],True)
        with patch.dict(g,SOURCE_REVIEW_AUTHORIZED=False,deploy_source_target=Mock()) as _:
            g['deploy_promoted']();g['deploy_source_target'].assert_called_once_with(exact=False)
        with patch.dict(g,SOURCE_REVIEW_AUTHORIZED=False):
            with self.assertRaises(RuntimeError):g['source_review_precondition']('a'*40)
        with self.assertRaises(RuntimeError):g['source_review_precondition']('invalid')
    def test_bridge_check_local_only_and_exact_location(self):
        seen=[]
        def read(*a):
            seen.append(a)
            if '-D' in a:return 'HTTP/1.1 302 Found\r\nLocation: https://angel-observatory.dawnbringer.chatgpt.site/\r\n'
            return '<a href="/status/bridge">Angel Observatory →</a>'
        with patch.dict(g,read=read):g['source_review_bridge_check']()
        self.assertEqual(len(seen),3);self.assertTrue(all(a[-1].startswith('http://127.0.0.1:18081/') and '-L' not in a for a in seen))
        with patch.dict(g,read=lambda *a:'HTTP/1.1 302 Found\nLocation: https://example.invalid/' if '-D' in a else '<a href="/status/bridge">Angel Observatory →</a>'):
            with self.assertRaises(RuntimeError):g['source_review_bridge_check']()

class WebsiteSourceActualBinding(unittest.TestCase):
    def setUp(self):
        import contextlib
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.d=Path(self.tmp.name)
        self.root=self.d/'core-receiver';self.root.mkdir();self.now=g['WINDOW_END']-3600;self.prior='c'*40
        self.state=dict(role='website',reviewed_stack=g['CACHE_REV'],source_revision=self.prior,services={'website':{'image':'sha256:'+'1'*64}})
        self.node='a'*64;self.baseline=dict(schema='dawn-core-baseline-v1',role='website',node_sha256=self.node,checked=self.now,state=self.state,state_sha256=g['core_hash'](g['core_encode'](self.state)),deployment=False)
        self.file=self.root/'website.baseline.json';self.file.write_bytes(g['core_encode'](self.baseline));(self.d/'staging-active').write_text(self.prior);(self.d/'release-window').write_text(str(g['WINDOW_END']));(self.d/'dev.py').write_bytes(b'current fixture')
        @contextlib.contextmanager
        def lock(_):yield
        for ctx in (patch.dict(g,DEV=self.d,BASE=self.d,REV=g['CACHE_REV'],PATCH_PATH=self.d/'patch.py',core_fixed=lambda p,*_:p.read_bytes(),core_root=lambda:self.root,core_sixth_receipt=lambda *a:{},core_local_roles=lambda:('website',),core_node=lambda:self.node,core_observe=lambda _:json.loads(json.dumps(self.state)),core_deadline=lambda:g['WINDOW_END'],core_lock=lock),patch('time.time',side_effect=lambda:self.now)):
            ctx.start();self.addCleanup(ctx.stop)
    def test_exact_fresh_local_state_then_same_after_long_build(self):
        root,binding=g['source_review_precondition'](self.prior)
        self.assertEqual(root,self.root);self.assertEqual(binding,(self.prior,self.baseline['state_sha256'],g['core_hash'](self.file.read_bytes())))
        self.now+=181
        self.assertEqual(g['source_review_precondition'](self.prior,expected=binding),(root,binding))
        with self.assertRaises(RuntimeError):g['source_review_precondition'](self.prior)
        self.state['services']['website']['image']='sha256:'+'2'*64
        with self.assertRaises(RuntimeError):g['source_review_precondition'](self.prior,expected=binding)
    def test_wrong_local_marker_or_unknown_baseline_no_activation(self):
        self.file.unlink()
        with self.assertRaises(FileNotFoundError):g['source_review_precondition'](self.prior)
        self.file.write_bytes(g['core_encode'](self.baseline));(self.d/'staging-active').write_text('b'*40)
        with self.assertRaises(RuntimeError):g['source_review_precondition'](self.prior)
    def test_exact_pending_attempt_prevents_any_fetch(self):
        for p in ('.managed','ready','deploy'):(self.d/p).touch()
        (self.d/'website-revision').write_text(g['CACHE_REV']);(self.d/g['CACHE_REV']).mkdir();(self.root/'website-source-review.attempt').touch()
        with patch.dict(g,KEY=self.d/'deploy',SRC=self.d/g['CACHE_REV'],checkout=Mock(),run=Mock()):
            with self.assertRaisesRegex(RuntimeError,'Interrupted exact'):g['deploy_promoted']()
            g['run'].assert_not_called()

class WebsiteSourceReceiverTransition(unittest.TestCase):
    def setUp(self):
        import contextlib
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.d=Path(self.tmp.name);self.root=self.d/'core-receiver';self.root.mkdir()
        self.first=b'original updater';self.second=b'first inert';self.third=b'diagnostics receiver';self.next=b'# exact source reviewer\n';self.file=self.d/'candidate.py';self.file.write_bytes(self.next);h=g['core_hash'];enc=g['core_encode'];self.deadline=g['WINDOW_END'];self.now=self.deadline-1000
        self.origin=dict(revision='a'*64,run_number=218,predecessor_sha256=h(self.first),receiver_sha256=h(self.second),deadline=self.deadline)
        self.origin_bytes=enc(self.origin)+b'\n';self.diag=dict(revision='b'*64,run_number=220,predecessor_sha256=h(self.second),receiver_sha256=h(self.third),deadline=self.deadline,origin_sha256=h(self.origin_bytes));self.diag_bytes=enc(self.diag)+b'\n'
        for p,v in ((self.root/'bootstrap.previous',self.first),(self.root/'bootstrap.json',self.origin_bytes),(self.root/'diagnostics.previous',self.second),(self.root/'diagnostics.json',self.diag_bytes),(self.d/'dev.py',self.third)):
            p.write_bytes(v)
        for name,value in [('until',str(self.deadline)),('release-window',str(self.deadline)),('release-number','220'),('site','enabled')]: (self.d/name).write_text(value)
        self.runinfo=dict(status='completed',conclusion='success',event='push',workflow_id=462593177,path='.github/workflows/dawn.yml',actor=dict(id=7858578),repository=dict(id=1505700211),head_repository=dict(id=1505700211),head_branch='main',head_sha='c'*64,run_number=221)
        self.files={'agent-release.json':enc({'from':h(self.third),'to':h(self.next),'until':self.deadline}), 'dawn.yml':Path('.github/workflows/dawn.yml').read_bytes(),'site.py':self.next,'SHA256SUMS':(h(self.next)+'  site.py\n').encode()}
        def fetch(url):
            if 'api.github.com' in url:return json.dumps({'workflow_runs':[self.runinfo]}).encode()
            return self.files[url.split('/')[-1]]
        self.fetch=fetch
        self.web=self.d/'web';self.web.mkdir();self.state=self.d/'state';self.state.mkdir();self.api=self.d/'api-home';self.api.mkdir();(self.web/'.managed').touch();(self.web/'ready').touch();(self.state/'.initialized').touch();(self.web/'website-revision').write_text(g['CACHE_REV']);self.locks=[]
        @contextlib.contextmanager
        def lock(path):self.locks.append(path.name);yield
        for ctx in (patch.dict(g,DEV=self.d,BASE=self.web,STATE=self.state,API=self.api,__file__=str(self.file),CORE_PREVIOUS=h(self.first),CORE_DIAGNOSTIC_PREVIOUS=h(self.second),CORE_SOURCE_PREVIOUS=h(self.third),CORE_BLUE_PREVIOUS=h(self.next),core_dir=lambda p,*a,**kw:p,core_fixed=lambda p,*_:p.read_bytes(),core_lock=lock,PATCH_PATH=self.d/'patch.py'),patch('time.time',return_value=self.now),patch('os.geteuid',return_value=0)):
            ctx.start();self.addCleanup(ctx.stop)
    def accept(self):return g['core_source_bootstrap'](str(self.deadline),self.fetch)
    def test_preserve_both_origin_chains_and_exact_swap(self):
        receipt=self.accept();self.assertEqual((self.d/'dev.py').read_bytes(),self.next)
        self.assertEqual((self.root/'bootstrap.json').read_bytes(),self.origin_bytes);self.assertEqual((self.root/'diagnostics.json').read_bytes(),self.diag_bytes);self.assertEqual((self.root/'source-review.previous').read_bytes(),self.third);self.assertEqual(g['core_root'](),self.root)
        self.assertEqual(self.accept(),receipt)
    def test_interrupted_preswap_no_claim_and_exact_retry(self):
        actual=g['core_write']
        def write(p,*a):
            if p==self.d/'dev.py':raise RuntimeError('interrupted')
            return actual(p,*a)
        with patch.dict(g,core_write=write):
            with self.assertRaises(RuntimeError):self.accept()
        self.assertEqual((self.d/'dev.py').read_bytes(),self.third)
        with self.assertRaises(RuntimeError):g['core_source_receipt'](self.root,self.third,self.deadline)
        self.assertEqual(self.accept()['receiver_sha256'],g['core_hash'](self.next))
    def test_wrong_role_old_run_and_tampered_origin_denied(self):
        self.runinfo['run_number']=220
        with self.assertRaises(RuntimeError):self.accept()
        self.runinfo['run_number']=221;(self.root/'diagnostics.previous').write_bytes(b'wrong')
        with self.assertRaises(RuntimeError):self.accept()
        (self.root/'diagnostics.previous').write_bytes(self.second);(self.d/'site').unlink();(self.d/'api').write_text('enabled')
        with self.assertRaises(RuntimeError):self.accept()

    def api_only(self):
        (self.d/'site').unlink();(self.d/'api').write_text('enabled');(self.api/'.managed').touch();r=self.api/'releases'/('d'*64);r.mkdir(parents=True);(self.api/'current').symlink_to(r);(self.d/'api-active').write_text('e'*64)
    def test_api_only_inert_successor_and_no_website_access(self):
        self.api_only();before={p:p.read_bytes() for p in (self.d/'api',self.d/'api-active',self.d/'until',self.d/'release-window',self.web/'website-revision')}
        p=self.accept();self.assertEqual((self.d/'dev.py').read_bytes(),self.next);self.assertEqual(g['core_source_receipt'](self.root,self.next,self.deadline),p)
        self.assertIn('dawn-api-bootstrap.lock',self.locks);self.assertIn('dawn-api-admin.lock',self.locks);self.assertNotIn('dawn-new.lock',self.locks)
        self.assertEqual({q:q.read_bytes() for q in before},before)
        with patch.dict(g,checkout=Mock(),run=Mock()):
            with self.assertRaises(RuntimeError):g['deploy_promoted']()
            with self.assertRaises(RuntimeError):g['deploy_source_target'](exact=True)
            g['checkout'].assert_not_called();g['run'].assert_not_called()
    def test_api_role_baseline_drift_holds_successor(self):
        self.api_only();old=self.fetch
        def fetch(url):
            result=old(url)
            if url.endswith('/site.py'):(self.d/'api-active').write_text('f'*64)
            return result
        self.fetch=fetch
        with self.assertRaises(RuntimeError):self.accept()
        self.assertEqual((self.d/'dev.py').read_bytes(),self.third)

class WebsiteSourcePostflight(unittest.TestCase):
    def test_exact_new_website_only_and_preserved_prior_baseline(self):
        with tempfile.TemporaryDirectory() as td:
            d=Path(td);before=dict(role='website',repository=g['REPO'],reviewed_stack=g['CACHE_REV'],source_revision='a'*40,services={'website':{'image':'sha256:'+'1'*64,'container_sha256':'1'*64,'started':'old','health':'healthy'},'cache':{'image':'sha256:'+'2'*64}})
            raw=g['core_encode']({'state':before});(d/'website.baseline.json').write_bytes(raw);binding=(before['source_revision'],g['core_hash'](g['core_encode'](before)),g['core_hash'](raw));a=json.loads(json.dumps(before));a['source_revision']=g['SOURCE_REVIEW_TARGET'];a['services']['website'].update(image='sha256:'+'3'*64,container_sha256='3'*64,started='new')
            (d/'dev.py').write_bytes(b'current fourth fixture')
            with patch.dict(g,DEV=d,core_root=lambda:d,core_sixth_receipt=lambda *a:{},core_fixed=lambda p,*_:p.read_bytes(),core_observe=lambda _:a,core_deadline=lambda:g['WINDOW_END']),patch('time.time',return_value=g['WINDOW_END']-50):
                a['services']['cache']['image']='sha256:'+'4'*64
                with self.assertRaises(RuntimeError):g['source_review_postflight'](d,binding,'sha256:'+'3'*64)
                self.assertFalse((d/'website-source-review.post.json').exists());a['services']['cache']['image']='sha256:'+'2'*64
                q=g['source_review_postflight'](d,binding,'sha256:'+'3'*64);self.assertTrue(q['source_deployed']);self.assertFalse(q['release_authority']);self.assertEqual((d/'website.baseline.json').read_bytes(),raw)
                with self.assertRaises(RuntimeError):g['source_review_postflight'](d,binding,'sha256:'+'3'*64)

class WebsiteExactSourceActivation(unittest.TestCase):
    def test_exact_ref_and_only_website_switch_or_rollback(self):
        import contextlib
        for failed in (False,True):
            with self.subTest(failed=failed),tempfile.TemporaryDirectory() as td:
                base=Path(td);rev=g['CACHE_REV'];prior='a'*40;target=g['SOURCE_REVIEW_TARGET'];root=base/'core-receiver';root.mkdir();(base/rev).mkdir()
                for name in ('deploy','.managed','ready'):(base/name).touch()
                (base/'website-revision').write_text(rev);(base/'staging-active').write_text(prior)
                old,new='sha256:'+'1'*64,'sha256:'+'2'*64;binding=(prior,'b'*64,'c'*64);calls=[]
                def run(*a,**kw):
                    calls.append(a)
                    if 'archive' in a:
                        with tarfile.open(Path(a[5].split('=',1)[1]),'w'):pass
                    if 'diff' in a:return 'views/backlog.php\0'
                    return ''
                def read(*a):
                    if 'rev-parse' in a:return target
                    if 'port' in a:return '127.0.0.1:18081'
                    if 'inspect' in a and '{{.Config.Image}}' in a:return 'dawn-web-website'
                    if 'inspect' in a and a[-1]=='dawn-web-website:candidate':return new
                    if 'inspect' in a:
                        tags=[x for x in calls if x[:2]==('docker','tag') and x[-1]=='dawn-web-website'];return tags[-1][2] if tags else old
                    if 'ps' in a:return 'cache' if a[-1]=='cache' else 'website'
                    raise AssertionError(a)
                @contextlib.contextmanager
                def lock(_):yield
                with patch.dict(g,BASE=base,SRC=base/rev,REV=rev,KEY=base/'deploy',PATCH_PATH=base/'patch.py',checkout=Mock(),core_root=lambda:root,core_lock=lock,
                                core_local_roles=lambda:('website',),source_review_precondition=Mock(return_value=(root,binding)),source_review_inventory=Mock(return_value=True),source_review_bridge_check=Mock(side_effect=RuntimeError('bridge check failed') if failed else None),source_review_postflight=Mock(),source_capacity=Mock(),source_verify=Mock(),website_preflight=Mock(),development_space=Mock(),active=lambda:True,core_deadline=lambda:g['WINDOW_END'],check=Mock(),run=run,read=read),patch('subprocess.run') as build:
                    if failed:
                        with self.assertRaises(RuntimeError):g['deploy_promoted']()
                    else:g['deploy_promoted']()
                    self.assertEqual((base/'staging-active').read_text().strip(),prior if failed else target)
                    self.assertEqual((root/'website-source-review.attempt').exists(),failed);self.assertEqual((root/'website-source-review.done').exists(),not failed)
                    fetch=[c for c in calls if 'fetch' in c];self.assertEqual(len(fetch),1);self.assertEqual(fetch[0][-1],'+'+g['SOURCE_REVIEW_REF']+':refs/dawn/website-source-review')
                    archive=[c for c in calls if 'archive' in c];self.assertEqual(len(archive),1);self.assertEqual(archive[0][-4:],(target,'app','views','public'))
                    self.assertTrue(all(c[-1]=='website' for c in calls if 'up' in c));self.assertIn('--network=none',build.call_args.args[0]);self.assertEqual(g['source_review_postflight'].call_count,0 if failed else 1)
                    if failed:self.assertIn(('docker','tag',old,'dawn-web-website'),calls)

class IndependentWebsiteTick(unittest.TestCase):
    def test_site_checks_own_successor_after_poll_lock_release(self):
        for held in (False,True):
            seen=[];owns=[False]
            def poll():
                owns[0]=True;seen.append('poll')
                try:
                    if held:raise RuntimeError('website held')
                    return 'done'
                finally:owns[0]=False
            def update():self.assertFalse(owns[0]);seen.append('update')
            with patch.dict(g,core_local_roles=lambda:('website',),core_tick_capture=lambda role:seen.append(role),poll=poll,check_window_update=update):
                if held:
                    with self.assertRaises(RuntimeError):g['core_site_tick']()
                else:self.assertEqual(g['core_site_tick'](),'done')
            self.assertEqual(seen,['website','poll','update'])
    def test_api_only_cannot_enter_site_tick(self):
        with patch.dict(g,core_local_roles=lambda:('api','broker'),core_tick_capture=Mock(),poll=Mock(),check_window_update=Mock()):
            with self.assertRaises(RuntimeError):g['core_site_tick']()
            for k in ('core_tick_capture','poll','check_window_update'):g[k].assert_not_called()


class InstalledCacheVersionProbe(unittest.TestCase):
    def test_exact_installed_only_query_both_supported_apk_output_formats(self):
        cid='1'*64;calls=[]
        for version in ('nginx-1.28.3-r1','nginx-1.30.9-r1'):
            def read(*a):
                calls.append(a);self.assertEqual(a,('/usr/bin/docker','exec',cid,'apk','info','-e','-v','nginx'));return version
            self.assertEqual(g['core_version']('website','cache',cid,read),version)
        self.assertEqual(len(calls),2)
    def test_installed_only_rejects_malformed_provider_or_other_info(self):
        for bad in ('nginx description:\nSmall web server','nginx','nginx-1.30.9','nginx-1.30.9-r1\nnginx-1.28.3-r1','nginx-extra-1.30.9-r1',''):
            with self.subTest(bad=bad),self.assertRaises(RuntimeError):g['core_version']('website','cache','1'*64,lambda *a:bad)
    def test_website_php_postgres_unchanged(self):
        for service,version in (('website','8.4.17'),('publisher','8.4.17'),('db-web','postgres (PostgreSQL) 17.12')):
            self.assertEqual(g['core_version']('website',service,'1'*64,lambda *a:version),version)
            with self.assertRaises(RuntimeError):g['core_version']('website',service,'1'*64,lambda *a:'unexpected')
class ApiCaptureCompatibility(unittest.TestCase):
    def test_exact_pinned_historical_and_current_compose(self):
        p=Path('/opt/dawn-api/releases/3bb8a9226beb55c52ff53357c90213e8235a287385319982b678ad6af6a5b761/debian/compose.yaml')
        h=Path('/opt/dawn-api/releases/faad57c278f20ec43b6c4d97c82221dac96d14a28d14c90cc769ebd6e5f72431/debian/compose.yaml')
        pinned='3d7c9ca18caa7df7a68d231ff561ce4bfb3bcd9f304f2d32d5e1606dc6323d28'
        with patch.dict(g,core_fixed=lambda path,*_:(self.assertIn(path,(p,h)),b'exact')[1],core_hash=lambda _:pinned):
            for r in (p,h):self.assertEqual(g['core_config_list']('broker','issuer',{'config_files':str(r)},p),[pinned])
        with patch.dict(g,core_fixed=Mock(side_effect=AssertionError('unexpected path read'))):
            for raw in ('/private/secret',str(h)+','+str(p),'/opt/dawn-api/current/debian/compose.yaml',
                        '/opt/dawn-api/releases/'+'a'*64+'/debian/compose.yaml'):
                with self.assertRaises(RuntimeError):g['core_config_list']('broker','issuer',{'config_files':raw},p)
            g['core_fixed'].assert_not_called()
        with patch.dict(g,core_fixed=lambda path,*_:str(path).encode(),core_hash=lambda _:pinned):
            with self.assertRaises(RuntimeError):g['core_config_list']('api','observer',{'config_files':str(h)},p)
        with patch.dict(g,core_fixed=lambda *_:b'drift',core_hash=lambda _:'0'*64):
            with self.assertRaises(RuntimeError):g['core_config_list']('broker','issuer',{'config_files':str(h)},p)
    def test_exact_absolute_runtime_probe(self):
        cid='1'*64
        for role,svc,path,version in (('api','public','/usr/bin/python3','Python 3.13.5'),
             ('broker','issuer','/usr/bin/python3','Python 3.13.5'),
             ('api','db-api','/usr/lib/postgresql/17/bin/postgres','postgres (PostgreSQL) 17.12 (Debian 17.12-1)')):
            def read(*a):
                self.assertEqual(a,('/usr/bin/docker','exec',cid,path,'--version'));return version
            self.assertEqual(g['core_version'](role,svc,cid,read),version)
            with self.assertRaises(RuntimeError):g['core_version'](role,svc,cid,lambda *a:'unexpected')
        with self.assertRaises(RuntimeError):g['core_version']('api','issuer',cid,lambda *a:self.fail('Unexpected role selector'))
    def test_readonly_diagnostic_fixed_role_own_locks(self):
        import contextlib
        calls=[]
        @contextlib.contextmanager
        def lock(path):calls.append(path.name);yield
        with patch.dict(g,core_local_roles=lambda:('api','broker'),core_root=Mock(),core_lock=lock,
                        _capture_diagnostic=lambda ns,r:dict(role=r,status='held',reason='observation-command',deployment=False)):
            self.assertEqual(g['core_api_capture_diagnostic'](),[dict(role=r,status='held',reason='observation-command',deployment=False) for r in ('api','broker')])
            self.assertEqual(calls,['dawn-patch.lock','dawn-api-bootstrap.lock','dawn-api-admin.lock']);g['core_root'].assert_called_once()
        with patch.dict(g,core_local_roles=lambda:('website',),core_root=Mock(),core_lock=Mock(),_capture_diagnostic=Mock()):
            with self.assertRaises(RuntimeError):g['core_api_capture_diagnostic']()
            g['core_root'].assert_not_called();g['core_lock'].assert_not_called();g['_capture_diagnostic'].assert_not_called()

"""Synthetic fourth receiver chain tests. No real filesystem/network/host."""
import contextlib,hashlib,json,pathlib,runpy,unittest
from unittest.mock import patch
BLUE_CHAIN_ROOT=pathlib.Path(__file__).parent
class BlueReceiverChain(unittest.TestCase):
    def setUp(self):
        module=runpy.run_path(str(BLUE_CHAIN_ROOT/'site.py'))
        self.g=module['core_blue_receipt'].__globals__
        self.dev=pathlib.Path('/synthetic-dev');self.root=self.dev/'core-receiver'
        self.live=self.dev/'dev.py';self.candidate=pathlib.Path('/synthetic-candidate.py')
        self.old=b'old exact review receiver';self.new=b'new exact Blue receiver';self.deadline=1798250217
        self.orig=dict(revision='a'*64,run_number=222,predecessor_sha256='b'*64,receiver_sha256=self.h(self.old),deadline=self.deadline,origin_sha256='c'*64)
        self.files={self.live:self.old,self.candidate:self.new,self.dev/'release-window':str(self.deadline).encode(),self.root/'source-review.json':self.enc(self.orig)}
        self.roles=('api','broker');self.fail_swap=False
        @contextlib.contextmanager
        def lock(_):yield
        def fixed(path,*_):return self.files[path]
        def write(path,data,*_):
            if path==self.live and self.fail_swap:raise RuntimeError('synthetic pre-swap outage')
            self.files[path]=data
        def source(root,installed,deadline):
            if root!=self.root or installed!=self.old or deadline!=self.deadline:raise RuntimeError('old source receipt mismatch')
            return self.orig
        def feed(candidate,installed,deadline,fetch,number,predecessor):
            self.assertEqual((candidate,installed,deadline,number,predecessor),(self.new,self.old,self.deadline,222,self.h(self.old)))
            return dict(revision='d'*64,run_number=223,predecessor_sha256=predecessor,receiver_sha256=self.h(candidate),deadline=deadline)
        overrides=dict(DEV=self.dev,PATCH_PATH=self.dev/'patch.py',__file__=str(self.candidate),
            CORE_BLUE_PREVIOUS=self.h(self.old),core_fixed=fixed,core_write=write,core_source_receipt=source,
            core_bootstrap_feed=feed,core_lock=lock,core_dir=lambda p:p,core_local_roles=lambda:self.roles,
            core_deadline=lambda:self.deadline,core_source_installed_roles=lambda roles:roles)
        for ctx in (patch.dict(self.g,overrides),patch('os.geteuid',return_value=0),patch('os.path.lexists',side_effect=lambda p:p in self.files),patch('pathlib.Path.exists',lambda p:p in self.files)):
            ctx.start();self.addCleanup(ctx.stop)
    def h(self,v):return hashlib.sha256(v).hexdigest()
    def enc(self,v):return json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()+b'\n'
    def activate(self):return self.g['core_blue_bootstrap'](str(self.deadline))
    def test_api_only_fourth_chain_preserves_previous(self):
        v=self.activate();self.assertEqual(self.files[self.live],self.new)
        self.assertEqual(self.files[self.root/'source-review.json'],self.enc(self.orig))
        self.assertEqual(self.files[self.root/'blue-api.previous'],self.old)
        self.assertEqual(v['origin_sha256'],self.h(self.enc(self.orig)))
        self.assertEqual(self.activate(),v)
    def test_website_only_inert_install_does_not_assign_api(self):
        self.roles=('website',);self.activate();self.assertEqual(self.roles,('website',))
        self.assertEqual(set(self.files),{self.live,self.candidate,self.dev/'release-window',self.root/'source-review.json',self.root/'blue-api.previous',self.root/'blue-api.json'})
    def test_interrupted_swap_cannot_claim_new_installed(self):
        self.fail_swap=True
        with self.assertRaises(RuntimeError):self.activate()
        self.assertEqual(self.files[self.live],self.old)
        with self.assertRaises(RuntimeError):self.g['core_blue_receipt'](self.root,self.old,self.deadline)
        self.fail_swap=False;self.activate();self.assertEqual(self.files[self.live],self.new)
    def test_origin_drift_held(self):
        self.activate();self.files[self.root/'source-review.json']+=b' '
        with self.assertRaises(RuntimeError):self.g['core_blue_receipt'](self.root,self.new,self.deadline)
    def test_wrong_predecessor_held(self):
        self.files[self.live]=b'unrelated'
        with self.assertRaises(RuntimeError):self.activate()
        self.assertNotIn(self.root/'blue-api.json',self.files)



"""Synthetic fixed-role transaction tests; no Docker, host or filesystem."""
import copy,unittest
import types as _blue_test_types
_blue_test_api=_blue_test_types.SimpleNamespace(**{n:g['_blue_'+n] for n in ["API_SOURCE_REVIEW_AUTHORIZED","BROKER_BLOB","CUTOFF","FixedInstallerHost","FixedStore","Hold","NEW_HASHES","OLD","OLD_HASHES","PARENT_RECEIVER","PREFIX","PROXY_CHECK","PROXY_ENV_FORMAT","PROXY_MOUNT_FORMAT","REF","ROLES","TARGET","TREE","canon","exact_snapshot","hex64","history","image","known_mixed","next_tag","require","restore_old","review_tick","sha","source_digest","tag","transact","uniform","valid_journal","valid_terminal"]})
_BLUE_TEST_NOW=_blue_test_api.CUTOFF-1000
_BLUE_TEST_OLD_IMAGE='sha256:'+'1'*64;_BLUE_TEST_NEW_IMAGE='sha256:'+'2'*64
_BLUE_TEST_OLD_TAG='dawn-api-local:dev-blue';_BLUE_TEST_NEW_TAG='dawn-api-local:dev-green'
def _blue_test_row(i,new=False,running=True,healthy=True):
    return dict(id=str(i)*64,image=_BLUE_TEST_NEW_IMAGE if new else _BLUE_TEST_OLD_IMAGE,tag=_BLUE_TEST_NEW_TAG if new else _BLUE_TEST_OLD_TAG,
                source_sha256=_blue_test_api.source_digest(_blue_test_api.NEW_HASHES if new else _blue_test_api.OLD_HASHES),running=running,healthy=healthy)
class _BlueTestStore:
    def __init__(self):self.d={};self.fail_done=False
    def get(self,k):return copy.deepcopy(self.d.get(k))
    def put(self,k,v):
        assert k not in self.d;self.d[k]=copy.deepcopy(v)
        if k=='done' and self.fail_done:raise OSError('synthetic completion after durable write')
class _BlueTestHost:
    def __init__(self):
        self.rows={k:_blue_test_row(i+3) for i,k in enumerate(_blue_test_api.ROLES)};self.marker=_blue_test_api.OLD
        self.hist=dict(standby='a'*64,recovery_done_sha256='b'*64,permanent_done_sha256='c'*64,
                       workers_config_sha256='d'*64,authority_sha256='e'*64)
        self.tags={_BLUE_TEST_OLD_TAG:_BLUE_TEST_OLD_IMAGE};self.switches=[];self.marker_updates=[];self.prepare_count=0;self.auth=True
        self.proxy=True;self.fail_role=None;self.fail_health=False;self.fail_rollback=False;self.drift_on_prepare=False
    def authorized_predecessor(self):return self.auth
    def snapshot(self,require_healthy=True):
        v=dict(revision=self.marker,roles=copy.deepcopy(self.rows),proxy_ok=self.proxy,
               healthy=all(x['running'] and x['healthy'] for x in self.rows.values()),**self.hist)
        if require_healthy:_blue_test_api.require(v['healthy'] and self.proxy,'synthetic unavailable')
        return v
    def tag_image(self,k):return self.tags.get(k)
    def prepare(self,t,img):
        assert t==_BLUE_TEST_NEW_TAG and img==_BLUE_TEST_OLD_IMAGE;self.prepare_count+=1;self.tags[t]=_BLUE_TEST_NEW_IMAGE
        if self.drift_on_prepare:self.hist['authority_sha256']='f'*64
        return _BLUE_TEST_NEW_IMAGE
    def switch(self,role,tag,img):
        assert role in _blue_test_api.ROLES and self.tags[tag]==img
        self.switches.append((role,tag,img));new=tag==_BLUE_TEST_NEW_TAG
        if not new and self.fail_rollback:raise OSError('synthetic restore failure')
        self.rows[role]=_blue_test_row(_blue_test_api.ROLES.index(role)+6,new)
        if new and role==self.fail_role:
            self.rows[role]['running']=False;self.rows[role]['healthy']=False
            raise OSError('synthetic stopped candidate')
    def set_marker(self,v):self.marker_updates.append(v);self.marker=v
    def verify_health(self):
        if self.fail_health and all(v['image']==_BLUE_TEST_NEW_IMAGE for v in self.rows.values()):raise OSError('synthetic health failure')
        assert all(v['running'] and v['healthy'] for v in self.rows.values())
class BlueIntegratedTransaction(unittest.TestCase):
    def setUp(self):self.h=_BlueTestHost();self.s=_BlueTestStore()
    def call(self,authorized=True,now=_BLUE_TEST_NOW):return _blue_test_api.transact(self.h,self.s,lambda:now,authorized)
    def test_disabled_no_mutation(self):
        self.assertEqual(self.call(False),'disabled');self.assertEqual(self.h.prepare_count,0);self.assertEqual(self.h.switches,[])
    def test_exact_commit_core_only(self):
        old=copy.deepcopy(self.h.hist);self.assertEqual(self.call(),'verified')
        self.assertEqual(self.h.switches,[(k,_BLUE_TEST_NEW_TAG,_BLUE_TEST_NEW_IMAGE) for k in _blue_test_api.ROLES]);self.assertEqual(self.h.hist,old)
        self.assertEqual(self.h.marker,_blue_test_api.TARGET);self.assertEqual(set(self.s.d),{'attempt','journal','done'})
        self.assertEqual(self.call(False),'verified');self.assertEqual(len(self.h.switches),3)
    def test_predecessor_or_proxy_held(self):
        self.h.auth=False
        with self.assertRaises(_blue_test_api.Hold):self.call()
        self.assertEqual(self.h.prepare_count,0);self.h.auth=True;self.h.proxy=False
        with self.assertRaises(_blue_test_api.Hold):self.call()
        self.assertEqual(self.h.switches,[])
    def test_build_drift_before_journal_held(self):
        self.h.drift_on_prepare=True
        with self.assertRaises(_blue_test_api.Hold):self.call()
        self.assertEqual(self.s.d,{});self.assertEqual(self.h.switches,[])
    def test_stopped_candidate_reversed_old_only(self):
        self.h.fail_role='broker';old=copy.deepcopy(self.h.hist)
        with self.assertRaises(OSError):self.call()
        self.assertEqual([x[:2] for x in self.h.switches],[('public',_BLUE_TEST_NEW_TAG),('broker',_BLUE_TEST_NEW_TAG),('broker',_BLUE_TEST_OLD_TAG),('public',_BLUE_TEST_OLD_TAG)])
        self.assertEqual(self.h.marker,_blue_test_api.OLD);self.assertEqual(self.h.hist,old)
        self.assertEqual(self.call(False),'rolled-back')
    def test_all_new_failed_health_rolls_old(self):
        self.h.fail_health=True
        with self.assertRaises(OSError):self.call()
        self.assertEqual([x[0] for x in self.h.switches],list(_blue_test_api.ROLES)+list(reversed(_blue_test_api.ROLES)))
        self.assertEqual(self.h.marker,_blue_test_api.OLD);self.assertIn('rolled-back',self.s.d)
    def test_interrupted_rollback_recovery_after_cutoff_never_forward(self):
        self.h.fail_role='broker';self.h.fail_rollback=True
        with self.assertRaises(OSError):self.call()
        self.assertNotIn('rolled-back',self.s.d);self.h.fail_rollback=False;self.h.auth=False
        n=len(self.h.switches);self.assertEqual(self.call(False,_blue_test_api.CUTOFF+1),'rolled-back')
        self.assertTrue(all(x[1]==_BLUE_TEST_OLD_TAG for x in self.h.switches[n:]))
    def test_unknown_image_or_tag_held_without_new_switch(self):
        self.h.fail_role='broker';self.h.fail_rollback=True
        with self.assertRaises(OSError):self.call()
        self.h.fail_rollback=False;self.h.rows['broker']['image']='sha256:'+'9'*64
        n=len(self.h.switches)
        with self.assertRaises(_blue_test_api.Hold):self.call(False)
        self.assertEqual(len(self.h.switches),n);self.assertNotIn('rolled-back',self.s.d)
    def test_old_rollback_tag_changed_hold(self):
        self.h.fail_role='broker';self.h.fail_rollback=True
        with self.assertRaises(OSError):self.call()
        self.h.fail_rollback=False;self.h.tags[_BLUE_TEST_OLD_TAG]='sha256:'+'9'*64;n=len(self.h.switches)
        with self.assertRaises(_blue_test_api.Hold):self.call(False)
        self.assertEqual(len(self.h.switches),n)
    def test_authority_drift_pending_hold(self):
        self.h.fail_role='broker';self.h.fail_rollback=True
        with self.assertRaises(OSError):self.call()
        self.h.fail_rollback=False;self.h.hist['authority_sha256']='f'*64;n=len(self.h.switches)
        with self.assertRaises(_blue_test_api.Hold):self.call(False)
        self.assertEqual(len(self.h.switches),n)
    def test_incomplete_or_tampered_pair_never_activates(self):
        self.s.d['journal']={}
        with self.assertRaises(_blue_test_api.Hold):self.call()
        self.assertEqual(self.h.prepare_count,0);self.assertEqual(self.h.switches,[])
    def test_completion_uncertain_never_rollback(self):
        self.s.fail_done=True
        with self.assertRaises(_blue_test_api.Hold):self.call()
        self.assertEqual(len(self.h.switches),3);self.assertEqual(self.h.marker,_blue_test_api.TARGET)
        self.assertEqual(self.call(False),'verified')
    def test_expired_before_build_held(self):
        with self.assertRaises(_blue_test_api.Hold):self.call(now=_blue_test_api.CUTOFF)
        self.assertEqual(self.h.prepare_count,0)
    def test_committed_receipt_drift_held(self):
        self.call();self.h.hist['standby']='f'*64
        with self.assertRaises(_blue_test_api.Hold):self.call(False)
        self.assertEqual(len(self.h.switches),3)



class SixthWebsiteSourceChain(unittest.TestCase):
    def setUp(self):
        self.dev=Path('/synthetic-fourth-dev');self.root=self.dev/'core-receiver';self.base=Path('/synthetic-fourth-web')
        self.prior='a'*40;self.node='b'*64;self.deadline=g['WINDOW_END'];self.now=self.deadline-1000
        self.original=b'first updater';self.first=b'first inert';self.second=b'diagnostic receiver';self.third=b'source receiver';self.fourth=b'fourth receiver';self.fifth=b'fifth receiver';self.sixth=b'sixth receiver'
        h=g['core_hash'];enc=g['core_encode'];self.files={self.dev/'dev.py':self.sixth,self.dev/'release-window':str(self.deadline).encode(),self.base/'staging-active':self.prior.encode()}
        parent=None
        for name,old,new,number,revision in (('bootstrap',self.original,self.first,218,'1'*64),
                ('diagnostics',self.first,self.second,220,'2'*64),('source-review',self.second,self.third,223,'3'*64),
                ('blue-api',self.third,self.fourth,224,'4'*64),('capture-next',self.fourth,self.fifth,225,'5'*64),('capture-api-next',self.fifth,self.sixth,226,'6'*64)):
            record=dict(revision=revision,run_number=number,predecessor_sha256=h(old),receiver_sha256=h(new),deadline=self.deadline)
            if parent is not None:record['origin_sha256']=h(parent)
            raw=enc(record)+b'\n';self.files[self.root/(name+'.previous')]=old;self.files[self.root/(name+'.json')]=raw;parent=raw
        self.state=dict(role='website',repository=g['REPO'],reviewed_stack=g['CACHE_REV'],source_revision=self.prior,
                        services={'website':{'image':'sha256:'+'1'*64,'container_sha256':'1'*64,'started':'old','health':'healthy'},
                                  'cache':{'image':'sha256:'+'2'*64}})
        baseline=dict(schema='dawn-core-baseline-v1',role='website',node_sha256=self.node,checked=self.now,
                      state=self.state,state_sha256=h(enc(self.state)),deployment=False)
        self.files[self.root/'website.baseline.json']=enc(baseline)+b'\n'
        def fixed(path,*_):return self.files[path]
        def write(path,raw,*_):self.files[path]=raw
        for ctx in (patch.dict(g,DEV=self.dev,BASE=self.base,REV=g['CACHE_REV'],PATCH_PATH=self.dev/'patch.py',
                  CORE_PREVIOUS=h(self.original),CORE_DIAGNOSTIC_PREVIOUS=h(self.first),CORE_SOURCE_PREVIOUS=h(self.second),CORE_BLUE_PREVIOUS=h(self.third),CORE_FIFTH_PREVIOUS=h(self.fourth),CORE_SIXTH_PREVIOUS=h(self.fifth),CORE_SEVENTH_PREVIOUS=h(self.sixth),
                  core_dir=lambda p,*a,**kw:p,core_fixed=fixed,core_write=write,core_local_roles=lambda:('website',),
                  core_deadline=lambda:self.deadline,core_node=lambda:self.node,core_observe=lambda _:json.loads(json.dumps(self.state))),
                  patch('os.path.lexists',side_effect=lambda p:p in self.files),patch('time.time',return_value=self.now)):
            ctx.start();self.addCleanup(ctx.stop)
    def switched(self):
        self.state['source_revision']=g['SOURCE_REVIEW_TARGET'];self.state['services']['website'].update(
            image='sha256:'+'3'*64,container_sha256='3'*64,started='new')
        self.files[self.base/'staging-active']=g['SOURCE_REVIEW_TARGET'].encode()
    def test_exact_sixth_chain_website_precondition_and_source_only_postflight(self):
        original=self.files[self.root/'website.baseline.json']
        root,binding=g['source_review_precondition'](self.prior)
        self.assertEqual(root,self.root);self.assertEqual(g['source_review_precondition'](self.prior,expected=binding),(root,binding))
        self.switched();out=g['source_review_postflight'](root,binding,'sha256:'+'3'*64)
        self.assertTrue(out['source_deployed']);self.assertFalse(out['release_authority']);self.assertEqual(self.files[self.root/'website.baseline.json'],original)
    def test_tampered_original_chain_blocks_precondition_and_postflight(self):
        root,binding=g['source_review_precondition'](self.prior)
        self.files[self.root/'bootstrap.previous']=b'tampered original'
        with self.assertRaises(RuntimeError):g['source_review_precondition'](self.prior,expected=binding)
        self.switched()
        with self.assertRaises(RuntimeError):g['source_review_postflight'](root,binding,'sha256:'+'3'*64)
        self.assertNotIn(root/'website-source-review.post.json',self.files)
    def test_fifth_receiver_not_sixth_denied(self):
        self.files[self.dev/'dev.py']=self.fifth
        with self.assertRaises(RuntimeError):g['source_review_precondition'](self.prior)

"""Synthetic fourth receiver chain tests. No real filesystem/network/host."""
import contextlib,hashlib,json,pathlib,runpy,unittest
from unittest.mock import patch
FIFTH_CHAIN_ROOT=pathlib.Path(__file__).parent
class FifthReceiverChain(unittest.TestCase):
    def setUp(self):
        module=runpy.run_path(str(FIFTH_CHAIN_ROOT/'site.py'))
        self.g=module['core_fifth_receipt'].__globals__
        self.dev=pathlib.Path('/synthetic-dev');self.root=self.dev/'core-receiver'
        self.live=self.dev/'dev.py';self.candidate=pathlib.Path('/synthetic-candidate.py')
        self.old=b'old exact review receiver';self.new=b'new exact Blue receiver';self.deadline=1798250217
        self.orig=dict(revision='a'*64,run_number=222,predecessor_sha256='b'*64,receiver_sha256=self.h(self.old),deadline=self.deadline,origin_sha256='c'*64)
        self.files={self.live:self.old,self.candidate:self.new,self.dev/'release-window':str(self.deadline).encode(),self.root/'blue-api.json':self.enc(self.orig)}
        self.roles=('api','broker');self.fail_swap=False
        @contextlib.contextmanager
        def lock(_):yield
        def fixed(path,*_):return self.files[path]
        def write(path,data,*_):
            if path==self.live and self.fail_swap:raise RuntimeError('synthetic pre-swap outage')
            self.files[path]=data
        def source(root,installed,deadline):
            if root!=self.root or installed!=self.old or deadline!=self.deadline:raise RuntimeError('old source receipt mismatch')
            return self.orig
        def feed(candidate,installed,deadline,fetch,number,predecessor):
            self.assertEqual((candidate,installed,deadline,number,predecessor),(self.new,self.old,self.deadline,222,self.h(self.old)))
            return dict(revision='d'*64,run_number=223,predecessor_sha256=predecessor,receiver_sha256=self.h(candidate),deadline=deadline)
        overrides=dict(DEV=self.dev,PATCH_PATH=self.dev/'patch.py',__file__=str(self.candidate),
            CORE_FIFTH_PREVIOUS=self.h(self.old),core_fixed=fixed,core_write=write,core_blue_receipt=source,
            core_bootstrap_feed=feed,core_lock=lock,core_dir=lambda p:p,core_local_roles=lambda:self.roles,
            core_deadline=lambda:self.deadline,core_source_installed_roles=lambda roles:roles)
        for ctx in (patch.dict(self.g,overrides),patch('os.geteuid',return_value=0),patch('os.path.lexists',side_effect=lambda p:p in self.files),patch('pathlib.Path.exists',lambda p:p in self.files)):
            ctx.start();self.addCleanup(ctx.stop)
    def h(self,v):return hashlib.sha256(v).hexdigest()
    def enc(self,v):return json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()+b'\n'
    def activate(self):return self.g['core_fifth_bootstrap'](str(self.deadline))
    def test_api_only_fifth_chain_preserves_previous(self):
        v=self.activate();self.assertEqual(self.files[self.live],self.new)
        self.assertEqual(self.files[self.root/'blue-api.json'],self.enc(self.orig))
        self.assertEqual(self.files[self.root/'capture-next.previous'],self.old)
        self.assertEqual(v['origin_sha256'],self.h(self.enc(self.orig)))
        self.assertEqual(self.activate(),v)
    def test_website_only_inert_install_does_not_assign_api(self):
        self.roles=('website',);self.activate();self.assertEqual(self.roles,('website',))
        self.assertEqual(set(self.files),{self.live,self.candidate,self.dev/'release-window',self.root/'capture-next.json',self.root/'blue-api.json',self.root/'capture-next.previous',self.root/'capture-next.json'})
    def test_interrupted_swap_cannot_claim_new_installed(self):
        self.fail_swap=True
        with self.assertRaises(RuntimeError):self.activate()
        self.assertEqual(self.files[self.live],self.old)
        with self.assertRaises(RuntimeError):self.g['core_fifth_receipt'](self.root,self.old,self.deadline)
        self.fail_swap=False;self.activate();self.assertEqual(self.files[self.live],self.new)
    def test_origin_drift_held(self):
        self.activate();self.files[self.root/'blue-api.json']+=b' '
        with self.assertRaises(RuntimeError):self.g['core_fifth_receipt'](self.root,self.new,self.deadline)
    def test_wrong_predecessor_held(self):
        self.files[self.live]=b'unrelated'
        with self.assertRaises(RuntimeError):self.activate()
        self.assertNotIn(self.root/'capture-next.json',self.files)


class AllRoleCaptureDiagnostic(unittest.TestCase):
    def test_exact_cohost_role_lock_order_and_no_baseline_write(self):
        import contextlib
        calls=[]
        @contextlib.contextmanager
        def lock(path):calls.append(path.name);yield
        for roles,expected in ((('website','api','broker'),['dawn-patch.lock','dawn-new.lock','dawn-api-bootstrap.lock','dawn-api-admin.lock']),
                               (('website',),['dawn-patch.lock','dawn-new.lock']),
                               (('api','broker'),['dawn-patch.lock','dawn-api-bootstrap.lock','dawn-api-admin.lock'])):
            calls.clear()
            with patch.dict(g,core_local_roles=lambda:roles,core_root=Mock(),core_lock=lock,
                            _capture_diagnostic=lambda ns,r:dict(role=r,status='held',reason='compose-reference',deployment=False),
                            core_write=Mock()):
                self.assertEqual(g['core_all_capture_diagnostic'](),[dict(role=r,status='held',reason='compose-reference',deployment=False) for r in roles])
                self.assertEqual(calls,expected);g['core_root'].assert_called_once();g['core_write'].assert_not_called()
    def test_website_label_class_only_not_compatibility(self):
        import types
        base=Path('/opt/dawn-web/'+g['CACHE_REV']+'/stack/compose.yaml')
        historic='/opt/dawn-web/'+g['FPM_REV']+'/stack/compose.yaml'
        # Actual original observer functions are cloned; synthetic fixed selector
        # only fails at Compose reference, neither paths nor error text leave.
        mocked=dict(core_container=lambda *a:{'config_files':historic+',/opt/dawn-web/before-fpm-1797970915106930475/cache.json'},
                    core_config_list=lambda *a:(_ for _ in ()).throw(RuntimeError('unreviewed secret path')),
                    core_version=lambda *a:None,core_storage=lambda *a:None,core_digest_exec=lambda *a:None,
                    core_read=lambda *a:None,core_capture_reason=lambda e:'compose-reference')
        exec("def core_observe(role,observe=None):\n r=core_container(role,'publisher','dawn-web',observe)\n core_config_list(role,'publisher',r,BASE)",dict(mocked,BASE=base),mocked)
        mocked['BASE']=base
        v=g['_capture_diagnostic'](mocked,'website')
        self.assertEqual((v['service'],v['phase'],v['reason'],v['deployment']),('publisher','compose','compose-reference',False))
        self.assertEqual(v['reference'],dict(kind='known-history',files=2,override='historical-fpm-class'))
        self.assertNotIn('/opt/',str(v));self.assertNotIn('secret',str(v))

class ObservedWebsiteComposeCompatibility(unittest.TestCase):
    def setUp(self):
        self.base=Path('/opt/dawn-web');self.patch=Path('/opt/dawn-patch');self.db='922e1067474c0e9a7ca153755293b38cade5f82d'
        self.fpm=g['FPM_REV'];self.cache=g['CACHE_REV'];self.save=self.base/'before-fpm-1797970915106930475';self.root=self.base/self.cache/'stack/compose.yaml'
        self.files={self.base/self.db/'stack/compose.yaml':b'exact original db',self.base/self.fpm/'stack/compose.yaml':b'exact fpm/cache',
                    self.root:b'exact fpm/cache',self.base/self.db/'stack/schema.sql':b'exact schema',self.base/self.db/'stack/init.sh':b'exact init',
                    self.save/'website-revision':b'fd453edee6ad92dc6bfdaf00a56f3894842a5a5b\n',
                    self.save/'images.json':json.dumps({s:'sha256:'+'1'*64 for s in ('website','publisher','cache')}).encode(),
                    self.save/'cache.json':b'{"services":{"cache":{"image":"dawn-patch-cache:active"}}}',self.patch/'cache.json':b'{"services":{"cache":{"image":"dawn-patch-cache:active"}}}'}
        self.pins={b'exact original db':'a312910f5d83098615af6160765eb835ec5a87b07efed4f2bad1d264d9dfed98',
                   b'exact fpm/cache':'054c4acbb29ff4bf73e54d187eaa8bf01c5413a1b185c3dcd71fc5adf9e20e8f',
                   b'exact schema':'5ff346e4c4ac81c898f163a9546148a79f152e4d9bd66ce435494ae7cbf8f8e9',
                   b'exact init':'780378494aa4e493e0d8c289f70847555f7900ffa252453e22da5ad16ea994b0'}
        self.reads=[];h=g['core_hash']
        def fixed(path,*_):self.reads.append(path);return self.files[path]
        def hashed(raw):return self.pins.get(raw,h(raw))
        ctx=patch.dict(g,BASE=self.base,PATCH_PATH=self.patch/'patch.py',core_fixed=fixed,core_hash=hashed,core_dir=lambda p:p if p==self.save else None)
        ctx.start();self.addCleanup(ctx.stop)
    def check(self,service,rev,extra=None,tag=None):
        row=dict(config_files=str(self.base/rev/'stack/compose.yaml')+((','+str(extra)) if extra else ''),
                 tag=tag or ('postgres:17-bookworm' if service=='db-web' else 'dawn-patch-cache:active' if service=='cache' else 'dawn-web-'+service),image='sha256:'+'2'*64)
        return g['core_config_list']('website',service,row,self.root)
    def test_exact_four_observed_website_refs(self):
        self.assertEqual(self.check('website',self.cache),[self.pins[b'exact fpm/cache']])
        self.assertEqual(self.check('cache',self.cache,self.patch/'cache.json')[0],self.pins[b'exact fpm/cache'])
        self.assertEqual(self.check('publisher',self.fpm,self.save/'cache.json')[0],self.pins[b'exact fpm/cache'])
        self.assertEqual(self.check('db-web',self.db),[self.pins[b'exact original db']])
        self.assertIn(self.base/self.db/'stack/schema.sql',self.reads);self.assertIn(self.base/self.db/'stack/init.sh',self.reads)
    def test_unknown_role_path_and_override_held(self):
        for service,rev,extra in (('publisher',self.fpm,Path('/private/secret')),('db-web',self.fpm,None),('publisher',self.db,None),
                                   ('cache',self.cache,self.save/'cache.json'),('website',self.cache,self.save/'cache.json')):
            with self.assertRaises(RuntimeError):self.check(service,rev,extra)
        self.assertEqual(self.reads,[])
    def test_historical_root_and_db_pin_drift_held(self):
        self.files[self.save/'website-revision']=b'wrong'
        with self.assertRaises(RuntimeError):self.check('publisher',self.fpm,self.save/'cache.json')
        self.files[self.base/self.db/'stack/schema.sql']=b'wrong'
        with self.assertRaises(RuntimeError):self.check('db-web',self.db)
        self.files[self.root]=b'drift'
        with self.assertRaises(RuntimeError):self.check('website',self.cache)
    def test_cache_override_and_tag_held(self):
        self.files[self.patch/'cache.json']=b'{"services":{"website":{"image":"evil"}}}'
        with self.assertRaises(RuntimeError):self.check('cache',self.cache,self.patch/'cache.json')
        with self.assertRaises(RuntimeError):self.check('cache',self.cache,self.patch/'cache.json',tag='nginx:1.28-alpine')


class SixthReceiverChain(unittest.TestCase):
    def setUp(self):
        module=runpy.run_path(str(FIFTH_CHAIN_ROOT/'site.py'))
        self.g=module['core_sixth_receipt'].__globals__
        self.dev=pathlib.Path('/synthetic-dev');self.root=self.dev/'core-receiver'
        self.live=self.dev/'dev.py';self.candidate=pathlib.Path('/synthetic-candidate.py')
        self.old=b'old exact review receiver';self.new=b'new exact Blue receiver';self.deadline=1798250217
        self.orig=dict(revision='a'*64,run_number=222,predecessor_sha256='b'*64,receiver_sha256=self.h(self.old),deadline=self.deadline,origin_sha256='c'*64)
        self.files={self.live:self.old,self.candidate:self.new,self.dev/'release-window':str(self.deadline).encode(),self.root/'capture-next.json':self.enc(self.orig)}
        self.roles=('api','broker');self.fail_swap=False
        @contextlib.contextmanager
        def lock(_):yield
        def fixed(path,*_):return self.files[path]
        def write(path,data,*_):
            if path==self.live and self.fail_swap:raise RuntimeError('synthetic pre-swap outage')
            self.files[path]=data
        def source(root,installed,deadline):
            if root!=self.root or installed!=self.old or deadline!=self.deadline:raise RuntimeError('old source receipt mismatch')
            return self.orig
        def feed(candidate,installed,deadline,fetch,number,predecessor):
            self.assertEqual((candidate,installed,deadline,number,predecessor),(self.new,self.old,self.deadline,222,self.h(self.old)))
            return dict(revision='d'*64,run_number=223,predecessor_sha256=predecessor,receiver_sha256=self.h(candidate),deadline=deadline)
        overrides=dict(DEV=self.dev,PATCH_PATH=self.dev/'patch.py',__file__=str(self.candidate),
            CORE_SIXTH_PREVIOUS=self.h(self.old),core_fixed=fixed,core_write=write,core_fifth_receipt=source,
            core_bootstrap_feed=feed,core_lock=lock,core_dir=lambda p:p,core_local_roles=lambda:self.roles,
            core_deadline=lambda:self.deadline,core_source_installed_roles=lambda roles:roles)
        for ctx in (patch.dict(self.g,overrides),patch('os.geteuid',return_value=0),patch('os.path.lexists',side_effect=lambda p:p in self.files),patch('pathlib.Path.exists',lambda p:p in self.files)):
            ctx.start();self.addCleanup(ctx.stop)
    def h(self,v):return hashlib.sha256(v).hexdigest()
    def enc(self,v):return json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()+b'\n'
    def activate(self):return self.g['core_sixth_bootstrap'](str(self.deadline))
    def test_api_only_sixth_chain_preserves_previous(self):
        v=self.activate();self.assertEqual(self.files[self.live],self.new)
        self.assertEqual(self.files[self.root/'capture-next.json'],self.enc(self.orig))
        self.assertEqual(self.files[self.root/'capture-api-next.previous'],self.old)
        self.assertEqual(v['origin_sha256'],self.h(self.enc(self.orig)))
        self.assertEqual(self.activate(),v)
    def test_website_only_inert_install_does_not_assign_api(self):
        self.roles=('website',);self.activate();self.assertEqual(self.roles,('website',))
        self.assertEqual(set(self.files),{self.live,self.candidate,self.dev/'release-window',self.root/'capture-api-next.json',self.root/'capture-next.json',self.root/'capture-api-next.previous',self.root/'capture-api-next.json'})
    def test_interrupted_swap_cannot_claim_new_installed(self):
        self.fail_swap=True
        with self.assertRaises(RuntimeError):self.activate()
        self.assertEqual(self.files[self.live],self.old)
        with self.assertRaises(RuntimeError):self.g['core_sixth_receipt'](self.root,self.old,self.deadline)
        self.fail_swap=False;self.activate();self.assertEqual(self.files[self.live],self.new)
    def test_origin_drift_held(self):
        self.activate();self.files[self.root/'capture-next.json']+=b' '
        with self.assertRaises(RuntimeError):self.g['core_sixth_receipt'](self.root,self.new,self.deadline)
    def test_wrong_predecessor_held(self):
        self.files[self.live]=b'unrelated'
        with self.assertRaises(RuntimeError):self.activate()
        self.assertNotIn(self.root/'capture-api-next.json',self.files)


import copy,json,hashlib,unittest,contextlib,tempfile,os,types
from pathlib import Path
from unittest.mock import patch
m=types.SimpleNamespace(**runpy.run_path(str(Path(__file__).with_name("site.py"))))
# Patch the actual embedded function globals, not a separate source copy.
sha=lambda x:hashlib.sha256(x).hexdigest();enc=lambda x:json.dumps(x,sort_keys=True,separators=(',',':')).encode();DEADLINE=1798250217;NOW=DEADLINE-1000
def req(ok,msg):
 if not ok:raise RuntimeError(msg)
class SixthWebsiteReobservation(unittest.TestCase):
 def setUp(self):
    self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.dev=Path(self.tmp.name);self.root=self.dev/'core-receiver';self.root.mkdir()
    self.installed=b'sixth';self.fifth=b'fifth';self.previous=sha(self.fifth);self.p=patch.dict(m.website_reobserve_once.__globals__,WEB_REOBSERVE_PRIOR=self.previous);self.p.start();self.addCleanup(self.p.stop)
    self.old=dict(role='website',repository='AngeliqueDawnbringer/dawnbringer.net',reviewed_stack='e2f1b9ff49aa68e35e02166d7b13ba772eee4f4b',source_revision='a'*40,services={k:dict(image='sha256:'+'1'*64,container_sha256='2'*64,started='old',version='v') for k in ('website','cache','publisher','db-web')})
    self.new=copy.deepcopy(self.old);self.new['source_revision']=m.WEB_REOBSERVE_TARGET;self.new['services']['website'].update(image='sha256:'+'3'*64,container_sha256='4'*64,started='new')
    self.baseline=dict(schema='dawn-core-baseline-v1',role='website',node_sha256='a'*64,checked=NOW-30,state=self.old,state_sha256=sha(enc(self.old)),deployment=False)
    self.before=enc(self.baseline)+b'\n';self.source=dict(target=m.WEB_REOBSERVE_TARGET,prior=self.old['source_revision'],baseline_sha256=self.baseline['state_sha256'],baseline_receipt_sha256=sha(self.before),old_image=self.old['services']['website']['image'],candidate_image=self.new['services']['website']['image'],deadline=DEADLINE)
    self.post=dict(target=m.WEB_REOBSERVE_TARGET,role='website',prior_binding_sha256=self.baseline['state_sha256'],state_sha256=sha(enc(self.new)),checked=NOW-10,state=self.new,source_deployed=True,release_authority=False)
    for path,raw in ((self.dev/'dev.py',self.installed),(self.dev/'release-window',str(DEADLINE).encode()),(self.root/'capture-api-next.previous',self.fifth),(self.root/'website.baseline.json',self.before),(self.root/'website-source-review.done',enc(self.source)+b'\n'),(self.root/'website-source-review.post.json',enc(self.post)+b'\n')):path.write_bytes(raw)
    self.writes=[]
    self.g=dict(require=req,core_fixed=lambda p,*x:p.read_bytes(),core_json=json.loads,core_hash=sha,core_encode=enc,core_write=self.write,DEV=self.dev,Path=Path,__file__=str(self.dev/'dev.py'),time=types.SimpleNamespace(time=lambda:NOW),os=os,WINDOW_END=DEADLINE,CORE_SIXTH_PREVIOUS=self.previous,core_lock=lambda path:contextlib.nullcontext(),core_deadline=lambda:DEADLINE,core_local_roles=lambda:('website','api','broker'),core_sixth_receipt=lambda *a:dict(predecessor_sha256=self.previous,receiver_sha256=sha(self.installed),deadline=DEADLINE),core_fifth_receipt=lambda *a:dict(revision='9117b86d4c586a83863755489b552486f611a035de005728649efb0705ff5bd1',run_number=227),PATCH_PATH=self.dev/'patch.py',CACHE_REV=self.old['reviewed_stack'],REPO=self.old['repository'],core_node=lambda:'a'*64,core_observe=lambda role:self.new)
 def write(self,path,raw):self.writes.append(path.name);path.write_bytes(raw)
 def call(self):return m.website_reobserve_once(self.g)
 def test_exact_once(self):
    self.assertEqual(self.call(),'reobserved-website-only');self.assertEqual(self.writes,['website-source-review.baseline.previous','website-source-reobserve.pending','website.baseline.json']);self.assertEqual((self.root/'website-source-review.baseline.previous').read_bytes(),self.before);self.assertEqual(json.loads((self.root/'website.baseline.json').read_bytes())['state'],self.new)
    self.assertEqual(self.call(),'already-reobserved');self.assertEqual(len(self.writes),3)
 def test_unrelated_drift(self):
    self.new['services']['cache']['version']='bad'
    with self.assertRaises(RuntimeError):self.call()
    self.assertEqual(self.writes,[])
 def test_unauthorized_or_missing(self):
    with patch.dict(m.website_reobserve_once.__globals__,WEB_REOBSERVE_AUTHORIZED=False):self.assertEqual(self.call(),'held-not-authorized')
    (self.root/'website-source-review.post.json').unlink();self.assertEqual(self.call(),'held-no-exact-source-postflight');self.assertEqual(self.writes,[])
 def test_wrong_immutable_binding(self):
    p=self.root/'website-source-review.done';d=json.loads(p.read_bytes());d['baseline_receipt_sha256']='f'*64;p.write_bytes(enc(d)+b'\n')
    with self.assertRaises(RuntimeError):self.call()
    self.assertEqual(self.writes,[])
 def test_crash_after_baseline_then_exact_recovery(self):
    original=self.g['core_observe'];n=[0]
    def fail_after(role):
     n[0]+=1
     if n[0]==5:raise RuntimeError('synthetic interrupted readback')
     return self.new
    self.g['core_observe']=fail_after
    with self.assertRaises(RuntimeError):self.call()
    self.assertTrue((self.root/'website-source-reobserve.pending').exists());self.assertEqual(json.loads((self.root/'website.baseline.json').read_bytes())['state'],self.new)
    self.g['core_observe']=original;self.assertEqual(self.call(),'reobserved-website-only');self.assertEqual(len(self.writes),3)



class SixthApiObservation(unittest.TestCase):
    def test_exact_broker_historical_revision_and_no_broad_matching(self):
        module=runpy.run_path(str(Path(__file__).with_name('site.py')));check=module['_capture_checked_api_compose'];base=Path('/opt/dawn-api/releases/faad57c278f20ec43b6c4d97c82221dac96d14a28d14c90cc769ebd6e5f72431/debian/compose.yaml');actual=Path('/opt/dawn-api/releases/d8a9da7f88b72ace6f9ea2b543e285b32262fa557913390a3a06ed5951a21c16/debian/compose.yaml');pin='3d7c9ca18caa7df7a68d231ff561ce4bfb3bcd9f304f2d32d5e1606dc6323d28';seen=[]
        def read(p,*a):seen.append(p);return b'exact byte fixture'
        self.assertEqual(check('broker','intake',{'config_files':str(actual)},base,read,lambda _:pin),[pin]);self.assertEqual(seen,[base,actual])
        for path,read in ((actual,lambda p,*a:b'other' if p==actual else b'correct'),(actual,lambda *a:b'wrong')):
            with self.assertRaises(RuntimeError):check('broker','intake',{'config_files':str(path)},base,read,lambda _:'0'*64)
        with self.assertRaises(RuntimeError):check('broker','intake',{'config_files':str(Path('/opt/dawn-api/releases')/('f'*64)/'debian/compose.yaml')},base,read,lambda _:pin)
    def test_precise_observer_phase_no_private_command_output(self):
        import subprocess
        module=runpy.run_path(str(Path(__file__).with_name('site.py')));diagnose=module['_capture_diagnostic']
        scope_code={}
        exec("def core_observe(role,observe): return core_container(role,'observer','dawn-api',observe)",scope_code)
        core_observe=scope_code['core_observe']
        def core_container(role,service,project,observe):
            c=observe('/usr/bin/docker','ps');observe('/usr/bin/docker','inspect','--type','container',c);observe('/usr/bin/docker','image','inspect','--format','{{.Id}}','sha256:'+'1'*64)
        def ignored(*a):raise AssertionError('unexpected command')
        for phase in ('container-list','container-inspect','image-inspect'):
            def read(*a):
                p='container-list' if a[1]=='ps' else 'container-inspect' if a[1]=='inspect' else 'image-inspect'
                if p==phase:raise subprocess.CalledProcessError(1,a,output='PRIVATE STDOUT',stderr='PRIVATE STDERR')
                return 'a'*64
            scope=dict(core_observe=core_observe,core_container=core_container,core_read=read,core_capture_reason=lambda e:'observation-command',core_config_list=ignored,core_version=ignored,core_storage=ignored,core_digest_exec=ignored)
            result=diagnose(scope,'api');self.assertEqual(result['phase'],phase);self.assertEqual(result['status'],'held');self.assertEqual(result['reason'],'observation-command');self.assertFalse(result['deployment']);self.assertNotIn('PRIVATE',str(result))
    def test_site_timer_keeps_completed_package_inert_before_capture(self):
        module=runpy.run_path(str(Path(__file__).with_name('site.py')));gg=module['core_site_tick'].__globals__;seen=[]
        with patch.dict(gg,core_local_roles=lambda:('website','api','broker'),p0_private_stage_once=lambda _:self.fail('seventh source staging repeated'),website_reobserve_once=lambda _:self.fail('sixth re-observation repeated'),core_tick_capture=lambda role:seen.append(role),poll=lambda:seen.append('poll'),check_window_update=lambda:seen.append('update')):gg['core_site_tick']()
        self.assertEqual(seen,['website','poll','update'])


class SeventhReceiverChain(unittest.TestCase):
    def setUp(self):
        module=runpy.run_path(str(FIFTH_CHAIN_ROOT/'site.py'))
        self.g=module['core_seventh_receipt'].__globals__
        self.dev=pathlib.Path('/synthetic-dev');self.root=self.dev/'core-receiver'
        self.live=self.dev/'dev.py';self.candidate=pathlib.Path('/synthetic-candidate.py')
        self.old=b'old exact review receiver';self.new=b'new exact Blue receiver';self.deadline=1798250217
        self.orig=dict(revision='a'*64,run_number=222,predecessor_sha256='b'*64,receiver_sha256=self.h(self.old),deadline=self.deadline,origin_sha256='c'*64)
        self.files={self.live:self.old,self.candidate:self.new,self.dev/'release-window':str(self.deadline).encode(),self.root/'capture-api-next.json':self.enc(self.orig)}
        self.roles=('api','broker');self.fail_swap=False
        @contextlib.contextmanager
        def lock(_):yield
        def fixed(path,*_):return self.files[path]
        def write(path,data,*_):
            if path==self.live and self.fail_swap:raise RuntimeError('synthetic pre-swap outage')
            self.files[path]=data
        def source(root,installed,deadline):
            if root!=self.root or installed!=self.old or deadline!=self.deadline:raise RuntimeError('old source receipt mismatch')
            return self.orig
        def feed(candidate,installed,deadline,fetch,number,predecessor):
            self.assertEqual((candidate,installed,deadline,number,predecessor),(self.new,self.old,self.deadline,222,self.h(self.old)))
            return dict(revision='d'*64,run_number=223,predecessor_sha256=predecessor,receiver_sha256=self.h(candidate),deadline=deadline)
        overrides=dict(DEV=self.dev,PATCH_PATH=self.dev/'patch.py',__file__=str(self.candidate),
            CORE_SEVENTH_PREVIOUS=self.h(self.old),core_fixed=fixed,core_write=write,core_sixth_receipt=source,
            core_bootstrap_feed=feed,core_lock=lock,core_dir=lambda p:p,core_local_roles=lambda:self.roles,
            core_deadline=lambda:self.deadline,core_source_installed_roles=lambda roles:roles)
        for ctx in (patch.dict(self.g,overrides),patch('os.geteuid',return_value=0),patch('os.path.lexists',side_effect=lambda p:p in self.files),patch('pathlib.Path.exists',lambda p:p in self.files)):
            ctx.start();self.addCleanup(ctx.stop)
    def h(self,v):return hashlib.sha256(v).hexdigest()
    def enc(self,v):return json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()+b'\n'
    def activate(self):return self.g['core_seventh_bootstrap'](str(self.deadline))
    def test_api_only_seventh_chain_preserves_previous(self):
        v=self.activate();self.assertEqual(self.files[self.live],self.new)
        self.assertEqual(self.files[self.root/'capture-api-next.json'],self.enc(self.orig))
        self.assertEqual(self.files[self.root/'private-stage-next.previous'],self.old)
        self.assertEqual(v['origin_sha256'],self.h(self.enc(self.orig)))
        self.assertEqual(self.activate(),v)
    def test_website_only_inert_install_does_not_assign_api(self):
        self.roles=('website',);self.activate();self.assertEqual(self.roles,('website',))
        self.assertEqual(set(self.files),{self.live,self.candidate,self.dev/'release-window',self.root/'private-stage-next.json',self.root/'capture-api-next.json',self.root/'private-stage-next.previous',self.root/'private-stage-next.json'})
    def test_interrupted_swap_cannot_claim_new_installed(self):
        self.fail_swap=True
        with self.assertRaises(RuntimeError):self.activate()
        self.assertEqual(self.files[self.live],self.old)
        with self.assertRaises(RuntimeError):self.g['core_seventh_receipt'](self.root,self.old,self.deadline)
        self.fail_swap=False;self.activate();self.assertEqual(self.files[self.live],self.new)
    def test_origin_drift_held(self):
        self.activate();self.files[self.root/'capture-api-next.json']+=b' '
        with self.assertRaises(RuntimeError):self.g['core_seventh_receipt'](self.root,self.new,self.deadline)
    def test_wrong_predecessor_held(self):
        self.files[self.live]=b'unrelated'
        with self.assertRaises(RuntimeError):self.activate()
        self.assertNotIn(self.root/'private-stage-next.json',self.files)

class EighthReceiverChain(unittest.TestCase):
    def setUp(self):
        module=runpy.run_path(str(FIFTH_CHAIN_ROOT/'site.py'))
        self.g=module['core_eighth_receipt'].__globals__
        self.dev=pathlib.Path('/synthetic-dev');self.root=self.dev/'core-receiver'
        self.live=self.dev/'dev.py';self.candidate=pathlib.Path('/synthetic-candidate.py')
        self.old=b'old exact review receiver';self.new=b'new exact Blue receiver';self.deadline=1798250217
        self.orig=dict(revision='7af09b11963eddc3dbc06b7f00976cb842165ef3e7466ec730cacaddc9136a24',run_number=231,predecessor_sha256='b'*64,receiver_sha256=self.h(self.old),deadline=self.deadline,origin_sha256='c'*64)
        self.files={self.live:self.old,self.candidate:self.new,self.dev/'release-window':str(self.deadline).encode(),self.root/'private-stage-next.json':self.enc(self.orig)}
        self.roles=('api','broker');self.fail_swap=False
        @contextlib.contextmanager
        def lock(_):yield
        def fixed(path,*_):return self.files[path]
        def write(path,data,*_):
            if path==self.live and self.fail_swap:raise RuntimeError('synthetic pre-swap outage')
            self.files[path]=data
        def source(root,installed,deadline):
            if root!=self.root or installed!=self.old or deadline!=self.deadline:raise RuntimeError('old source receipt mismatch')
            return self.orig
        def feed(candidate,installed,deadline,fetch,number,predecessor):
            self.assertEqual((candidate,installed,deadline,number,predecessor),(self.new,self.old,self.deadline,231,self.h(self.old)))
            return dict(revision='d'*64,run_number=232,predecessor_sha256=predecessor,receiver_sha256=self.h(candidate),deadline=deadline)
        overrides=dict(DEV=self.dev,PATCH_PATH=self.dev/'patch.py',__file__=str(self.candidate),
            CORE_EIGHTH_PREVIOUS=self.h(self.old),core_fixed=fixed,core_write=write,core_seventh_receipt=source,
            core_bootstrap_feed=feed,core_lock=lock,core_dir=lambda p:p,core_local_roles=lambda:self.roles,
            core_deadline=lambda:self.deadline,core_source_installed_roles=lambda roles:roles)
        for ctx in (patch.dict(self.g,overrides),patch('os.geteuid',return_value=0),patch('os.path.lexists',side_effect=lambda p:p in self.files),patch('pathlib.Path.exists',lambda p:p in self.files)):
            ctx.start();self.addCleanup(ctx.stop)
    def h(self,v):return hashlib.sha256(v).hexdigest()
    def enc(self,v):return json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()+b'\n'
    def activate(self):return self.g['core_eighth_bootstrap'](str(self.deadline))
    def test_api_only_eighth_chain_preserves_previous(self):
        v=self.activate();self.assertEqual(self.files[self.live],self.new)
        self.assertEqual(self.files[self.root/'private-stage-next.json'],self.enc(self.orig))
        self.assertEqual(self.files[self.root/'health-next.previous'],self.old)
        self.assertEqual(v['origin_sha256'],self.h(self.enc(self.orig)))
        self.assertEqual(self.activate(),v)
    def test_website_only_inert_install_does_not_assign_api(self):
        self.roles=('website',);self.activate();self.assertEqual(self.roles,('website',))
        self.assertEqual(set(self.files),{self.live,self.candidate,self.dev/'release-window',self.root/'health-next.json',self.root/'private-stage-next.json',self.root/'health-next.previous',self.root/'health-next.json'})
    def test_interrupted_swap_cannot_claim_new_installed(self):
        self.fail_swap=True
        with self.assertRaises(RuntimeError):self.activate()
        self.assertEqual(self.files[self.live],self.old)
        with self.assertRaises(RuntimeError):self.g['core_eighth_receipt'](self.root,self.old,self.deadline)
        self.fail_swap=False;self.activate();self.assertEqual(self.files[self.live],self.new)
    def test_origin_drift_held(self):
        self.activate();self.files[self.root/'private-stage-next.json']+=b' '
        with self.assertRaises(RuntimeError):self.g['core_eighth_receipt'](self.root,self.new,self.deadline)
    def test_wrong_predecessor_held(self):
        self.files[self.live]=b'unrelated'
        with self.assertRaises(RuntimeError):self.activate()
        self.assertNotIn(self.root/'health-next.json',self.files)

    def test_completed_stage_and_baseline_immutable(self):
        stage=self.root/'private-p0-source-stage.done';baseline=self.root/'website.baseline.json'
        self.files[stage]=b'preserved inert seventh completion';self.files[baseline]=b'preserved verified baseline'
        self.activate()
        self.assertEqual(self.files[stage],b'preserved inert seventh completion')
        self.assertEqual(self.files[baseline],b'preserved verified baseline')
    def test_exact_seventh_main_mandatory(self):
        self.orig['revision']='e'*64
        with self.assertRaises(RuntimeError):self.activate()
        self.assertNotIn(self.root/'health-next.json',self.files)

class EighthOptionalHealth(unittest.TestCase):
    def test_only_exact_optional_roles_use_null_safe_health(self):
        g=runpy.run_path(str(Path(__file__).with_name('site.py')))
        template='{{$h := index .State "Health"}}{{if eq $h nil}}none{{else}}{{if eq $h.Status "healthy"}}healthy{{else}}invalid{{end}}{{end}}'
        for role,service,optional in (('api','observer',True),('broker','issuer',True),('api','public',False),('broker','intake',False),('website','cache',False)):
            cid='1'*64;image='sha256:'+'2'*64;project=g['CORE_PROJECTS'][role];tag='nginx:1.28-alpine' if service=='cache' else 'dawn-api-local:'+'3'*64
            for status,accepted in (('none',True),('healthy',True),('invalid',False),('unhealthy',False),('starting',False),('',False)):
                def read(*args):
                    if args[1]=='ps':return cid
                    if args[1]=='inspect':
                        f=args[args.index('--format')+1]
                        self.assertEqual(template in f,optional)
                        self.assertEqual('{{if .State.Health}}' in f,not optional)
                        return '|'.join((cid,image,tag,'true','2026-12-24T20:00:00Z',project,service,'4'*64,'/fixture/compose.yaml',status))
                    if args[1:3]==('image','inspect'):return image
                    raise AssertionError(args)
                if accepted:self.assertEqual(g['core_container'](role,service,project,read)['health'],status)
                else:
                    with self.assertRaises(RuntimeError):g['core_container'](role,service,project,read)

class SeventhPrivateSourceDelivery(unittest.TestCase):
    """Use only synthetic bytes in public CI; real private package stays private."""
    def setUp(self):
        import contextlib,types
        self.module=types.SimpleNamespace(**runpy.run_path(str(Path(__file__).with_name('site.py'))));m=self.module
        self.assertEqual(m.P0_DELIVERY_COMMIT,'c44df3d1cc9d15d126bff2a6891f3f79839334c8');self.assertTrue(m.P0_DELIVERY_AUTHORIZED)
        self.assertEqual(len(m.P0_DELIVERY_FILES),12)
        self.h=lambda v:hashlib.sha256(v).hexdigest();self.enc=lambda x:json.dumps(x,sort_keys=True,separators=(',',':')).encode();self.blob=lambda v:hashlib.sha1(b'blob '+str(len(v)).encode()+b'\0'+v).hexdigest();self.deadline=m.P0_DELIVERY_CUTOFF
        file=b'inert synthetic private source fixture only\n';path='review/fixture.txt';self.inventory=((path,len(file),self.h(file),self.blob(file)),)
        manifest=self.enc(dict(schema='dawn-private-p0-source-stage-v1',repository=m.P0_DELIVERY_REPO,prefix=m.P0_DELIVERY_PREFIX,purpose='one-time-private-source-staging-only',expires=self.deadline,deployment_authority=False,files=[dict(path=path,size=len(file),sha256=self.h(file),git_blob_sha1=self.blob(file))]));self.blobs={'MANIFEST.json':manifest,path:file}
        self.tree=b''.join(f'100644 blob {b}\t{m.P0_DELIVERY_PREFIX}/{n}\0'.encode() for n,b in [('MANIFEST.json',self.blob(manifest)),(path,self.blob(file))])
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.dev=Path(t.name);self.root=self.dev/'core-receiver';self.root.mkdir(mode=0o700);self.installed=b'seventh';self.sixth=b'sixth';self.previous=self.h(self.sixth);self.commit='a'*40
        for p,v in ((self.dev/'dev.py',self.installed),(self.dev/'release-window',str(self.deadline).encode()),(self.root/'private-stage-next.previous',self.sixth),(self.root/'website.baseline.json',b'completed sixth baseline fixture')):p.write_bytes(v);p.chmod(0o600)
        self.writes=[];self.fetches=[]
        def write(p,v):self.writes.append(p.name);p.write_bytes(v);p.chmod(0o600)
        def need(ok,msg):
            if not ok:raise RuntimeError(msg)
        self.g=dict(require=need,core_fixed=lambda p,*x:p.read_bytes(),core_write=write,core_encode=self.enc,core_hash=self.h,DEV=self.dev,core_dir=lambda p:p,core_deadline=lambda:self.deadline,core_local_roles=lambda:('website','api','broker'),time=types.SimpleNamespace(time=lambda:self.deadline-1000),__file__=str(self.dev/'dev.py'),CORE_SEVENTH_PREVIOUS=self.previous,core_seventh_receipt=lambda *a:dict(predecessor_sha256=self.previous,receiver_sha256=self.h(self.installed),deadline=self.deadline),core_sixth_receipt=lambda *a:dict(revision=m.P0_DELIVERY_SIXTH_REV,run_number=229),PATCH_PATH=self.dev/'patch.py',core_node=lambda:'b'*64,core_lock=lambda p:contextlib.nullcontext())
        self.mod=m.p0_private_stage_once.__globals__;ctx=patch.dict(self.mod,P0_DELIVERY_AUTHORIZED=True,P0_DELIVERY_COMMIT=self.commit,P0_DELIVERY_PREDECESSOR=self.previous,P0_DELIVERY_FILES=self.inventory,P0_DELIVERY_MANIFEST_SIZE=len(manifest),P0_DELIVERY_MANIFEST_SHA=self.h(manifest),P0_DELIVERY_MANIFEST_BLOB=self.blob(manifest));ctx.start();self.addCleanup(ctx.stop)
    def fetch(self,*args):self.fetches.append(args[-1]);return self.blobs
    def call(self):return self.module.p0_private_stage_once(self.g,self.fetch)
    def test_exact_synthetic_inventory_and_no_extra_file(self):
        m=self.module;m.p0_stage_manifest(self.blobs['MANIFEST.json']);m.p0_stage_tree(self.tree)
        for p,v in self.blobs.items():m.p0_stage_blob(p,v)
        with self.assertRaises(ValueError):m.p0_stage_tree(self.tree.replace(b'100644',b'100755',1))
        with self.assertRaises(ValueError):m.p0_stage_blob('review/fixture.txt',b'bad')
    def test_once_inert_and_preserve_completed_website_baseline(self):
        self.assertEqual(self.call(),'staged-private-source-only');self.assertEqual(self.call(),'already-staged-private-source-only');self.assertEqual(self.fetches,[self.commit]);self.assertEqual(len(self.writes),3)
        staged=self.root/'private-p0-source-stage';self.assertTrue(all(not p.stat().st_mode&0o111 for p in staged.rglob('*') if p.is_file()));self.assertFalse(json.loads((self.root/'private-p0-source-stage.done').read_bytes())['deployment_authority']);self.assertEqual((self.root/'website.baseline.json').read_bytes(),b'completed sixth baseline fixture')
    def test_wrong_role_or_disabled_never_fetches(self):
        self.g['core_local_roles']=lambda:('website',)
        with self.assertRaises(RuntimeError):self.call()
        with patch.dict(self.mod,P0_DELIVERY_AUTHORIZED=False):self.assertEqual(self.call(),'held-private-source-pin-required')
        self.assertEqual(self.fetches,[]);self.assertEqual(self.writes,[])
    def test_tamper_no_stage_or_completion_and_retry_exact(self):
        f='review/fixture.txt';v=self.blobs[f];self.blobs[f]=v+b'!'
        with self.assertRaises(ValueError):self.call()
        self.assertFalse((self.root/'private-p0-source-stage.done').exists());self.assertFalse((self.root/'private-p0-source-stage').exists());self.assertTrue((self.root/'private-p0-source-stage.pending').exists());self.blobs[f]=v;self.assertEqual(self.call(),'staged-private-source-only')
    def test_unapproved_preexisting_stage_held(self):
        (self.root/'private-p0-source-stage').mkdir()
        with self.assertRaises(RuntimeError):self.call()
        self.assertEqual(self.fetches,[])
