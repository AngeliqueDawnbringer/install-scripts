import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch,Mock
import patch as p

A='sha256:'+'1'*64
B='sha256:'+'2'*64

class InstallScopes(unittest.TestCase):
    """Use disposable files and a recorded systemctl boundary. Never touch the host."""
    def invoke(self,role,failed=None):
        import os
        from unittest.mock import call
        with tempfile.TemporaryDirectory() as work:
            folder=Path(work)
            root=folder/'patch'
            units=folder/'units'
            units.mkdir()
            existing=units/'dawn-dev@.timer'
            existing.write_text('leave unchanged')
            previous=units/'dawn-patch@.service'
            previous.write_text('previous')
            fake=Mock(wraps=os,O_DIRECTORY=os.O_DIRECTORY,environ={},geteuid=Mock(return_value=0),umask=Mock())
            stat=Path.stat
            def metadata(path,*args,**kwargs):
                value=stat(path,*args,**kwargs)
                return Mock(st_uid=0,st_mode=value.st_mode) if path==root else value
            events=[]
            def run(group,activate):
                events.append((group,activate))
                self.assertEqual(previous.read_text(),'previous')
                self.assertFalse((root/'patch.py').exists())
                if group==failed:raise RuntimeError('Fixture build rejected')
            with patch.object(p,'os',fake),patch.object(p,'ROOT',root),patch.object(p,'UNITS',units), \
                    patch.object(Path,'stat',metadata),patch.object(p,'execute',side_effect=run), \
                    patch.object(p,'cmd',return_value='active') as command:
                if failed:
                    with self.assertRaisesRegex(RuntimeError,'Unsuccessful groups: '+failed):
                        p.main('install',role)
                else:p.main('install',role)
            self.assertEqual(events,[('web',False),('api',False)] if role=='server' else [('worker',False)])
            self.assertEqual(existing.read_text(),'leave unchanged')
            timer=units/'dawn-patch@.timer'
            file=root/'patch.py'
            if failed:
                command.assert_not_called()
                self.assertEqual(previous.read_text(),'previous')
                self.assertFalse(timer.exists() or file.exists())
                return
            self.assertEqual(file.read_bytes(),Path(p.__file__).read_bytes())
            self.assertEqual(file.stat().st_mode & 0o777,0o700)
            for path,text in [(previous,p.SERVICE),(timer,p.TIMER)]:
                self.assertEqual(path.read_text(),text)
                self.assertEqual(path.stat().st_mode & 0o777,0o644)
            self.assertIn('ExecStart=/usr/bin/python3 -I /opt/dawn-patch/patch.py run %i',p.SERVICE)
            self.assertIn('OnCalendar=*-*-* 06:20:00 UTC',p.TIMER)
            unit='dawn-patch@'+role+'.timer'
            self.assertEqual(command.call_args_list,[
                call('systemctl','daemon-reload'),call('systemctl','enable','--now',unit),
                call('systemctl','is-active',unit)])

    def test_separate_daily_timers(self):
        for role in ('worker','server'):
            with self.subTest(role=role):self.invoke(role)

    def test_failed_checks_preserve_installed_service(self):
        for group in ('worker','web','api'):
            with self.subTest(group=group):self.invoke('worker' if group=='worker' else 'server',group)

class Patches(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.cfg=self.root/'compose.yaml'
        self.cfg.touch()
        self.old=dict.fromkeys(p.GROUPS['web'],A)
        self.new=dict.fromkeys(self.old,B)
        for key,value in dict(ROOT=self.root,dc=Mock(return_value=''),current=Mock(return_value=self.old),health=Mock(),docker=Mock(side_effect=lambda *a: '/' if a[0]=='info' else A if a[0]=='image' else None),
                              build=Mock(return_value=B),apply=Mock()).items():
            pair=patch.object(p,key,value)
            pair.start()
            self.addCleanup(pair.stop)
        disk=patch('shutil.disk_usage',return_value=Mock(total=20*1024**3,free=10*1024**3))
        self.disk=disk.start()
        self.addCleanup(disk.stop)

    def test_failed_next_patch_preserves_prior_rollback(self):
        for group in ('web','api','worker'):
            with self.subTest(group=group):
                self.exercise_previous(group)

    def exercise_previous(self,group):
        c='sha256:'+'3'*64
        service_names=p.GROUPS[group]
        running=dict.fromkeys(service_names,A)
        tags={}
        def docker(*args):
            if args[0]=='tag':tags[args[2]]=args[1]
            elif args[:2]==('image','inspect'):return tags.get(args[-1],args[-1])
            elif args[0]=='info':return '/'
            else:self.fail(args)
        def apply(scope,config,images,changed):
            self.assertEqual(scope,group)
            running.update(images)
            if c in images.values():raise RuntimeError('candidate failed')
        p.docker.side_effect=docker
        p.apply.side_effect=apply
        p.current.side_effect=lambda *_:running.copy()
        p.build.return_value=B
        p.patch(group,self.cfg,True)
        receipt=self.root/(group+'.last')
        previous=receipt.read_bytes()
        p.build.return_value=c
        with self.assertRaisesRegex(RuntimeError,'candidate failed'):p.patch(group,self.cfg,True)
        self.assertEqual(receipt.read_bytes(),previous)
        self.assertEqual(set(running.values()),{B})
        p.rollback(group,self.cfg)
        self.assertEqual(set(running.values()),{A})

    def test_alternate_rollback_slot_and_legacy_receipt(self):
        self.completed()
        receipt=self.root/'web.last'
        plan=json.loads(receipt.read_text())
        plan.pop('rollback_slot',None)
        receipt.write_text(json.dumps(plan))
        p.build.return_value='sha256:'+'3'*64
        p.docker.side_effect=lambda *a:'/' if a[0]=='info' else B
        p.patch('web',self.cfg,True)
        self.assertEqual(json.loads(receipt.read_text())['rollback_slot'],'previous-alt')
        p.docker.side_effect=lambda *a:'/' if a[0]=='info' else B if a[-1].endswith(':previous-alt') else A
        p.current.return_value=dict.fromkeys(self.old,'sha256:'+'3'*64)
        p.rollback('web',self.cfg)
        self.assertEqual(p.apply.call_args.args[2],self.new)

    def test_invalid_prior_slot_cannot_select_an_image_tag(self):
        self.completed()
        receipt=self.root/'web.last'
        plan=json.loads(receipt.read_text())
        receipt.write_text(json.dumps(dict(plan,rollback_slot='other')))
        p.build.return_value='sha256:'+'3'*64
        p.docker.reset_mock()
        with self.assertRaisesRegex(RuntimeError,'slot'):p.patch('web',self.cfg,True)
        with self.assertRaisesRegex(RuntimeError,'slot'):p.rollback('web',self.cfg)
        p.apply.assert_not_called()
        self.assertFalse(any(c.args[0]=='tag' for c in p.docker.call_args_list))

    def test_wrong_rollback_tag_stops_before_switch(self):
        p.docker.side_effect=lambda *a:'/' if a[0]=='info' else B
        with self.assertRaisesRegex(RuntimeError,'tag verification'):p.patch('web',self.cfg,True)
        p.apply.assert_not_called()
        self.assertFalse((self.root/'web.pending').exists())

    def test_build_only(self):
        p.patch('web',self.cfg,False)
        self.assertEqual(p.build.call_count,3)
        p.apply.assert_not_called()
        self.assertFalse((self.root/'web.pending').exists())

    def test_unchanged(self):
        p.build.return_value=A
        p.patch('web',self.cfg,True)
        p.apply.assert_not_called()

    def test_compose_changed_while_building(self):
        def changed(*args):
            self.cfg.write_text('different')
            return B
        p.build.side_effect=changed
        with self.assertRaisesRegex(RuntimeError,'Compose changed during build'):
            p.patch('web',self.cfg,True)
        p.apply.assert_not_called()
        self.assertFalse((self.root/'web.pending').exists())

    def test_recovery_rechecks_journal_before_retagging(self):
        self.completed()
        plan=json.loads((self.root/'web.last').read_text())
        record=self.root/'web.pending'
        for change in (dict(compose_sha256='0'*64),dict(changed=['cache']),
                       dict(new=dict(self.new,postgres=B)),dict(old=dict(self.old,cache='wrong')),
                       dict(changed=list(self.old)+['website'])):
            record.write_text(json.dumps(dict(plan,**change)))
            with self.subTest(keys=list(change)),self.assertRaises(RuntimeError):p.recover('web',self.cfg,record)
            self.assertTrue(record.exists())
        record.write_text(json.dumps(plan))
        p.docker.side_effect=None
        p.docker.return_value=B
        with self.assertRaisesRegex(RuntimeError,'image unavailable'):p.recover('web',self.cfg,record)
        self.cfg.write_text('different')
        with self.assertRaisesRegex(RuntimeError,'Compose changed'):p.recover('web',self.cfg,record)
        p.apply.assert_not_called()
        self.assertTrue(record.exists())

    def test_recover(self):
        p.apply.side_effect=[RuntimeError('candidate unhealthy'),None]
        with self.assertRaises(RuntimeError):p.patch('web',self.cfg,True)
        self.assertEqual([x.args[2] for x in p.apply.call_args_list],[self.new,self.old])
        self.assertFalse((self.root/'web.pending').exists())

    def test_interrupted(self):
        p.apply.side_effect=RuntimeError('unavailable')
        with self.assertRaises(RuntimeError):p.patch('web',self.cfg,True)
        self.assertTrue((self.root/'web.pending').exists())
        p.apply.side_effect=None
        p.patch('web',self.cfg,True)
        self.assertEqual(p.apply.call_args.args[2],self.old)
        self.assertFalse((self.root/'web.pending').exists())

    def test_newer_release_blocks_recovery(self):
        p.apply.side_effect=RuntimeError('candidate unhealthy')
        p.dc.return_value='active'
        p.docker.side_effect=lambda *a: '/' if a[0]=='info' else A if a[0]=='image' else 'sha256:'+'3'*64
        with self.assertRaisesRegex(RuntimeError,'another deployment'):p.patch('web',self.cfg,True)
        self.assertEqual(p.apply.call_count,1)
        self.assertTrue((self.root/'web.pending').exists())

    def test_success(self):
        p.patch('web',self.cfg,True)
        self.assertEqual(json.loads((self.root/'web.last').read_text())['new'],self.new)
        p.apply.assert_called_once_with('web',self.cfg,self.new,list(self.old))

    def completed(self):
        p.patch('web',self.cfg,True)
        p.apply.reset_mock()
        p.current.return_value=self.new
        p.docker.side_effect=lambda *args: '/' if args[0]=='info' else args[-1] if args[-1] in (A,B) else A

    def test_undo(self):
        self.completed()
        p.rollback('web',self.cfg)
        p.apply.assert_called_once_with('web',self.cfg,self.old,list(self.old))
        self.assertTrue((self.root/'web.undone').exists())
        with self.assertRaises(RuntimeError):p.rollback('web',self.cfg)

    def test_undo_guards(self):
        self.completed()
        p.current.return_value=self.old
        with self.assertRaisesRegex(RuntimeError,'newer'):p.rollback('web',self.cfg)
        p.current.return_value=self.new
        p.docker.side_effect=lambda *args: '/' if args[0]=='info' else B
        with self.assertRaisesRegex(RuntimeError,'superseded'):p.rollback('web',self.cfg)
        self.cfg.write_text('different')
        with self.assertRaisesRegex(RuntimeError,'Compose changed'):p.rollback('web',self.cfg)
        (self.root/'web.pending').touch()
        with self.assertRaisesRegex(RuntimeError,'recovery'):p.rollback('web',self.cfg)
        p.apply.assert_not_called()

    def test_undo_unhealthy(self):
        self.completed()
        p.apply.side_effect=[RuntimeError('bad health'),None]
        with self.assertRaisesRegex(RuntimeError,'bad health'):p.rollback('web',self.cfg)
        self.assertEqual([x.args[2] for x in p.apply.call_args_list],[self.old,self.new])
        self.assertTrue((self.root/'web.last').exists())
        self.assertFalse((self.root/'web.pending').exists())

    def test_race(self):
        p.current.side_effect=[self.old,self.new]
        with self.assertRaises(RuntimeError):p.patch('web',self.cfg,True)
        p.apply.assert_not_called()

    def test_low_disk(self):
        self.disk.return_value.free=0
        with self.assertRaises(RuntimeError):p.patch('web',self.cfg,True)
        p.build.assert_not_called()

    def test_disk_drops_during_build(self):
        plenty=self.disk.return_value
        low=Mock(total=20*1024**3,free=2*1024**3)
        self.disk.side_effect=[plenty,low]
        with self.assertRaisesRegex(RuntimeError,'Insufficient'):
            p.patch('web',self.cfg,True)
        self.assertEqual(p.build.call_count,1)
        p.apply.assert_not_called()
        self.assertFalse((self.root/'web.pending').exists())

    def test_disk_drops_before_switch(self):
        plenty=self.disk.return_value
        self.disk.side_effect=[plenty]*4+[Mock(total=100*1024**3,free=8*1024**3)]
        with self.assertRaisesRegex(RuntimeError,'Insufficient'):
            p.patch('web',self.cfg,True)
        self.assertEqual(p.build.call_count,3)
        p.apply.assert_not_called()

    def test_runtime_guard(self):
        base=['debian 12','8.4.3','old','files']
        for ix,value in [(0,'debian 13'),(1,'8.5.0'),(1,'8.4.2'),(3,'different')]:
            new=base.copy()
            new[ix]=value
            with self.assertRaises(RuntimeError):p.validate('website',base,new)
        self.assertTrue(p.validate('website',base,['debian 12','8.4.4','new','files']))
        self.assertFalse(p.validate('website',base,base))

    def test_alpine_patch_series(self):
        old=['alpine 3.23.3','nginx version: nginx/1.28.0','packages']
        self.assertTrue(p.validate('cache',old,['alpine 3.23.8',*old[1:]]))
        for bad in ['alpine 3.23.2','alpine 3.24.0','alpine 4.0.0','debian 13']:
            with self.assertRaises(RuntimeError):p.validate('cache',old,[bad,*old[1:]])

    def test_scope(self):
        self.assertEqual({s for services in p.GROUPS.values() for s in services},
                         {'website','cache','publisher','broker','observer','public','mail'})
        for k in p.BASE:
            self.assertNotIn('latest',p.runtime(k))
            if k!='cache':
                self.assertIn('COPY --from=deployed',p.overlay(k))
                self.assertNotIn('secrets',p.overlay(k))
        self.assertNotIn('dawn-dev',p.TIMER+p.SERVICE)
        self.assertNotIn('reboot',p.TIMER+p.SERVICE)

"""Simulate guarded activation with no host services, roots, credentials or network."""
import pathlib,subprocess,unittest
from unittest.mock import patch
import json,time,datetime

class SwitchRecovery(unittest.TestCase):
    """Run patch, apply and journal recovery with an isolated Compose recorder."""
    def test_second_probe_failure_rolls_back_only_changed_services(self):
        for group,targets in [('web',['website','publisher','cache']),('web',['cache']),
                              ('api',['public','broker','observer']),('worker',['mail'])]:
            with self.subTest(group=group,targets=targets),tempfile.TemporaryDirectory() as work:
                self.exercise(Path(work),group,targets)

    def exercise(self,root,group,targets):
        cfg=root/'compose.yaml'
        cfg.write_text('fixture')
        receipt=root/(group+'.last')
        receipt.write_bytes(b'{"rollback_slot":"previous"}')
        journal=root/(group+'.pending')
        before=dict.fromkeys(p.GROUPS[group],A)
        running=before.copy()
        changed={p.kind(service) for service in targets}
        switches=[]
        probes=[]
        tags={}
        def build(kind,old,compose):
            return B if kind in changed else old
        def docker(*args):
            if args[0]=='tag':
                tags[args[2]]=args[1]
            elif args[:2]==('image','inspect'):
                if args[-1] in tags:return tags[args[-1]]
                self.assertEqual(args[-1],A)
                return A
            elif args[0]=='inspect':return running[args[-1]]
            else:self.fail(args)
        def compose(scope,path,*args):
            self.assertEqual((scope,path),(group,cfg))
            if args[0]=='ps':return args[-1]
            service=args[-1]
            self.assertIn(service,targets)
            self.assertEqual(args[args.index('up'):],('up','-d','--wait','--wait-timeout','90',
                '--pull','never','--no-build','--no-deps','--force-recreate',service))
            self.assertEqual(json.loads(journal.read_text())['changed'],targets)
            tag={'cache':'dawn-patch-cache:active','api':'dawn-api-local:patch-current'}.get(
                p.kind(service),p.PROJECT[group]+'-'+service)
            running[service]=tags[tag]
            switches.append((service,running[service]))
        def health(*args):
            probes.append(running.copy())
            if B in running.values() and len(probes)%2==0:
                raise RuntimeError('unstable candidate')
        with patch.multiple(p,ROOT=root,capacity=Mock(),build=build,docker=docker,dc=compose,
                            current=lambda *_:running.copy(),health=health),patch.object(p.time,'sleep'):
            with self.assertRaisesRegex(RuntimeError,'unstable candidate'):
                p.patch(group,cfg,True)
        self.assertEqual(switches,[(s,image) for image in (B,A) for s in targets])
        self.assertEqual(probes[:2],[before,before])
        self.assertEqual(probes[2:-2],[dict(before,**dict.fromkeys(targets,B))]*30)
        self.assertEqual(probes[-2:],[before,before])
        self.assertEqual(running,before)
        self.assertEqual(receipt.read_bytes(),b'{"rollback_slot":"previous"}')
        self.assertFalse(journal.exists())


class Evidence(unittest.TestCase):
    def setUp(self):
        src=pathlib.Path('mx.sh').read_text()
        self.body=src.split("<<'PYTHON'\n",1)[1].split('\nPYTHON',1)[0]
        self.snapshot=dict(time=datetime.datetime.now(datetime.timezone.utc).isoformat(),tags=['dawn-api'])
        self.event=dict(MESSAGE='dawn-api restore verification passed',__REALTIME_TIMESTAMP=int(time.time()*1e6))

    def guard(self):
        with patch.object(subprocess,'check_output',side_effect=[json.dumps([self.snapshot]),json.dumps(self.event)]):
            exec(self.body,{})

    def test_allowed(self):
        self.guard()

    def test_stale_restore(self):
        self.event['__REALTIME_TIMESTAMP']=0
        with self.assertRaises(SystemExit):self.guard()

    def test_missing_or_unrelated(self):
        self.snapshot['tags']=['dawn-web']
        with self.assertRaises(SystemExit):self.guard()
        with patch.object(subprocess,'check_output',return_value='[]'):
            with self.assertRaises(SystemExit):exec(self.body,{})

    def test_future_or_expired(self):
        for hours in [-10,2]:
            self.snapshot['time']=(datetime.datetime.now(datetime.timezone.utc)+datetime.timedelta(hours=hours)).isoformat()
            with self.assertRaises(SystemExit):self.guard()

if __name__=='__main__':unittest.main()

class FpmRuntime(unittest.TestCase):
    def test_patch_preserves_runtime(self):
        with tempfile.TemporaryDirectory() as folder:
            cfg=Path(folder)/'compose.yaml'
            self.assertFalse(p.fpm_stack('website',cfg))
            (cfg.parent/'fpm.conf').touch()
            self.assertFalse(p.fpm_stack('api',cfg))
            for k in ('website','publisher'):
                self.assertTrue(p.fpm_stack(k,cfg))
                image=p.runtime(k,True)+p.overlay(k,True)
                self.assertIn('FROM php:8.4-fpm-bookworm',image)
                self.assertNotIn('apache2',image)
                self.assertIn('/usr/local/etc/dawn-fpm.conf',image)
                self.assertIn('apache2',p.overlay(k))
                self.assertIn('/srv/start.sh' if k=='publisher' else 'HEALTHCHECK',image)

class RuntimeReadiness(unittest.TestCase):
    """Exercise the real health function with only its process boundary mocked."""
    def test_api_needs_public_and_broker(self):
        for health,fleet,exchange,reason in (
            ('ok', {'online':1,'available':0},'403',None),
            ('down', {'online':1},'403','API unavailable'),
            ('ok', {},'403','Fleet unavailable'),
            ('ok', {'online':1},'200','Broker authorization failed')):
            calls=[]
            def run(*args):
                self.assertIn('--unix-socket',args)
                socket=args[args.index('--unix-socket')+1]
                target=args[-1]
                calls.append(target)
                if target=='http://localhost/exchange':
                    self.assertEqual(socket.parent.name,'broker')
                    self.assertEqual(args[args.index('-d')+1],'{}')
                    return exchange
                self.assertEqual(socket.parent.name,'public')
                self.assertIn('-f',args)
                return {'http://localhost/health':json.dumps({'status':health}),
                        'http://localhost/v1/basic/amp/status':json.dumps({'items':[fleet]})}[target]
            with self.subTest(reason=reason),patch.object(p,'cmd',side_effect=run):
                if reason:
                    with self.assertRaisesRegex(RuntimeError,reason):p.health('api',None)
                else:
                    p.health('api',None)
                    self.assertEqual(len(calls),3)

    def test_web_needs_archive_and_private_publisher(self):
        for cards,status,reason in (([{'postId':1}],'401',None),([],'401','Empty article feed'),
                                    ([{'postId':1}],'200','Publisher authorization failed')):
            def run(*args):
                self.assertEqual(args[args.index('--noproxy')+1],'*')
                return {'http://127.0.0.1:18081/':'DNS record inspector',
                        'http://127.0.0.1:18081/api/articles/latest':json.dumps({'items':[{'cards':cards}]}),
                        'http://127.0.0.1:18081/blog/?page=1':'Article archive'}[args[-1]]
            with self.subTest(reason=reason),patch.object(p,'cmd',side_effect=run),patch.object(p,'dc',return_value=status) as dc:
                if reason:
                    with self.assertRaisesRegex(RuntimeError,reason):p.health('web',None)
                else:
                    p.health('web',None)
                    self.assertEqual(dc.call_args.args[2:5],('exec','-T','publisher'))
                    self.assertEqual(dc.call_args.args[-1],'http://127.0.0.1:8080/v1/settings')

    def test_worker_stale_heartbeat_stops_rehearsal(self):
        with patch.object(p,'dc',side_effect=RuntimeError('stale')) as dc,patch.object(p,'cmd') as host:
            with self.assertRaisesRegex(RuntimeError,'stale'):p.health('worker',None)
            self.assertEqual(dc.call_args.args[2:5],('exec','-T','mail'))
            self.assertIn('/tmp/heartbeat',dc.call_args.args[-1])
            host.assert_not_called()
