import contextlib,io,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import monitor as m

from test_drone_recovery import Recovery

class BrokerBuild(unittest.TestCase):
    def simulate(self,change=None):
        inspections=0
        def fake(*args):
            nonlocal inspections
            if args[1]=='ps':
                if 'name=^/dawn-drone-standby$' in args and change!='extension':return ''
                return 'a'*64 if change!='duplicate' else 'a'*64+'\n'+'b'*64
            if args[1]=='inspect':
                inspections+=1
                stamp=2 if change=='restart' and inspections>1 else 1
                return 'sha256:'+'1'*64+' true 2026-12-24T00:00:0'+str(stamp)+'Z'
            if args[1]=='exec':
                if change=='bad':return 'private error text'
                return '\n'.join('2'*64+'  '+p for p in args[4:])
            raise AssertionError(args)
        with tempfile.TemporaryDirectory() as folder,patch.object(m,'command',fake):
            d=Path(folder)
            (d/'api-active').write_text('f'*64)
            (d/'drone-standby-v1.done').touch()
            return m.broker_status(d)
    def test_build(self):
        import hashlib
        r=self.simulate()
        self.assertEqual(r['broker']['source_id'],hashlib.sha256(bytes.fromhex('2'*256)).hexdigest()[:20])
        self.assertEqual(r['broker']['files']['/app/broker.py'],'2'*64)
        self.assertEqual(r['standby_receipt'],'recorded')
        self.assertIsNone(r['standby'])
    def test_extension(self):
        r=self.simulate('extension')
        self.assertEqual(len(r['standby']['files']),3)
        self.assertNotEqual(r['standby']['source_id'],r['broker']['source_id'])
    def test_unavailable(self):
        for case in ('duplicate','restart','bad'):
            r=self.simulate(case)
            self.assertIsNone(r['broker'])
            self.assertNotIn('private error',json.dumps(r))

class Evidence(unittest.TestCase):
    def test_map_activation_receipt(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            marker=root/'service-map-active'
            self.assertEqual('No activation receipt recorded',m.map_activation(root,200))
            value=dict(api='1'*64,source='2'*20,image='sha256:'+'3'*64,checked=100)
            marker.write_text(json.dumps(value))
            self.assertIn('earlier or unconfirmed',m.map_activation(root,200))
            (root/'api-active').write_text(value['api'])
            self.assertIn('recorded API revision matches',m.map_activation(root,200))
            self.assertNotIn(value['source'],m.map_activation(root,200))
            for changed in [dict(checked=True),dict(checked=201),dict(api='private'),dict(image='sha256:private'),dict(extra='private')]:
                marker.write_text(json.dumps(value|changed))
                self.assertEqual('UNKNOWN activation receipt',m.map_activation(root,200))
            marker.unlink()
            marker.symlink_to(root/'api-active')
            self.assertEqual('UNKNOWN activation receipt',m.map_activation(root,200))

    def test_map_publication_coverage(self):
        item=dict(domain='dawnbringer.net',latest='2026-12-22T00:00:00+00:00',
                  fields=[dict(label=name,latest='private-value') for name in m.MAP_FIELDS])
        encode=lambda row:json.dumps({'items':[row]})
        now=1797897600 # 22 December 2026 UTC, 00:00
        full=m.map_coverage(encode(item),now)
        self.assertIn('6/6 published',full)
        self.assertNotIn('private-value',full)
        self.assertIn('REVIEW exceeds',m.map_coverage(encode(item),now+31*86400))
        item['fields'].pop()
        item['fields'][0]['latest']='unknown'
        coverage=m.map_coverage(encode(item),now)
        self.assertIn('5/6 published',coverage)
        self.assertIn('missing: DNSSEC',coverage)
        self.assertIn('inconclusive: Web addresses',coverage)
        self.assertEqual('No published report',m.map_coverage(encode({'empty':True}),now))
        for case in [dict(item,domain='private.example'),dict(item,latest='private'),
                     dict(item,latest='2026-12-22T00:00:00'),dict(item,latest='2026-12-23T00:00:00+00:00'),
                     dict(item,fields=item['fields']+[item['fields'][0]]),dict(item,fields=[{'label':'TLSA','latest':None}])]:
            self.assertEqual('UNKNOWN report format',m.map_coverage(encode(case),now))
        self.assertEqual('UNKNOWN report unavailable',m.map_coverage('x'*131073,now))
        self.assertEqual('UNKNOWN report format',m.map_coverage('private',now))

    @patch('monitor.command')
    def test_map_only_reads_fixed_report(self,run):
        run.side_effect=['{"items":[{"empty":true}]}','']
        out=io.StringIO()
        with patch.object(m,'map_activation',return_value='No activation receipt recorded'),contextlib.redirect_stdout(out):
            m.map_evidence()
        self.assertIn('Service Map local No published report',out.getvalue())
        self.assertIn('Service Map public (cached) UNKNOWN report unavailable',out.getvalue())
        self.assertEqual([call.args[-1] for call in run.call_args_list],
                         ['http://localhost'+m.MAP_REPORT,'https://api.dawnbringer.net'+m.MAP_REPORT])
        for call in run.call_args_list:
            self.assertIn('--max-filesize',call.args)
            self.assertNotIn('-X',call.args)

    def test_exact_recorded_revisions(self):
        site='1'*40
        api='2'*64
        watch,expected=m.options(['--expect-site',site,'--watch','--expect-api',api])
        self.assertTrue(watch)
        self.assertEqual(expected,{'site':site,'api':api})
        self.assertEqual(m.options([]),(False,{}))
        for observed,ok,label in [(site,True,'MATCH'),(site[:-1]+'0',False,'MISMATCH'),
                                  ('private',False,'UNKNOWN'),('',False,'UNKNOWN')]:
            output=io.StringIO()
            with patch.object(m,'read',side_effect=[observed,api]) as read,contextlib.redirect_stdout(output):
                self.assertEqual(m.compare_markers(expected),ok)
                self.assertIn('site recorded revision '+label+' ',output.getvalue())
                self.assertIn('api recorded revision MATCH ',output.getvalue())
                self.assertNotIn('private',output.getvalue())
                self.assertEqual([x.args[0] for x in read.call_args_list],[m.MARKERS['site'],m.MARKERS['api']])
        for flags in [['--expect-site',api],['--expect-worker',site[:12]],['--expect-api','x'*64],
                      ['--expect-site',site,'--expect-site',site],['--expect-site'],['worker',api],['--watch','--watch']]:
            with self.assertRaises(SystemExit):m.options(flags)
        self.assertEqual(m.options(['--expect-worker',api]),(False,{'worker':api}))
        self.assertEqual(m.options(['--expect-worker',site]),(False,{'worker':site}))
        self.assertIn('views/report-scope.php',m.WEB_FILES)


    @patch('monitor.command')
    def test_publisher_readiness(self,run):
        ids=['a'*64,'b'*64,'c'*64]
        flags='data loopback staging token writer'
        normal=ids+[flags,'true','public','public','401']+ids
        run.side_effect=normal
        self.assertIn('anonymous HTTP 401',m.publisher_check())
        self.assertEqual(len([c for c in run.call_args_list if c.args[:2]==('docker','exec')]),1)
        self.assertIn('http://127.0.0.1:8080/v1/settings',run.call_args_list[7].args)
        for i,bad,expected in [(0,'','UNKNOWN'),(0,ids[0]+'\n'+ids[1],'UNKNOWN'),
                (3,'','UNKNOWN'),(3,flags+' published','REVIEW'),(3,flags.replace('token',''),'REVIEW'),
                (4,'false','REVIEW'),(4,'','UNKNOWN'),(5,'public unexpected','REVIEW'),
                (6,'','UNKNOWN'),(7,'200','REVIEW'),(7,'302','REVIEW'),(7,'private-value','UNKNOWN'),
                (8,'d'*64,'UNKNOWN')]:
            with self.subTest(field=i,bad=bad):
                run.reset_mock()
                altered=normal.copy()
                altered[i]=bad
                run.side_effect=altered
                result=m.publisher_check()
                self.assertIn(expected,result)
                self.assertNotIn('private-value',result)
                if i<7:self.assertFalse(any(c.args[:2]==('docker','exec') for c in run.call_args_list))

    def test_age(self):
        self.assertIn('recent',m.freshness(10,8,28810))
        self.assertIn('STALE',m.freshness(10,8,28811))
        self.assertIn('UNKNOWN',m.freshness(None,8,10))
        self.assertIn('UNKNOWN',m.freshness(11,8,10))

    @patch('monitor.command')
    def test_snapshot(self,run):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp)
            env=base/'api.env'
            env.write_text('RESTIC_REPOSITORY=remote\n')
            self.assertIsNone(m.snapshot('api',base))
            run.assert_not_called()
            env.write_text('RESTIC_REPOSITORY=/var/backups/dawn-api\nRESTIC_PASSWORD_FILE='+tmp+'/api.key\n')
            run.return_value=json.dumps([{'tags':['dawn-api'],'time':'2026-12-22T01:00:00+01:00'},
                                         {'tags':['dawn-web'],'time':'2026-12-23T00:00:00Z'}])
            self.assertEqual(m.snapshot('api',base),m.dt.datetime(2026,12,22,tzinfo=m.dt.timezone.utc).timestamp())
            self.assertIn('--no-lock',run.call_args.args)
            for value in ('','[]','bad','[{}]','[{"tags":["dawn-api"],"time":"2026-12-22"}]'):
                run.return_value=value
                self.assertIsNone(m.snapshot('api',base))

    @patch('monitor.command')
    def test_verify(self,run):
        run.return_value=json.dumps({'MESSAGE':'dawn-web restore verification passed','__REALTIME_TIMESTAMP':'321000000'})
        self.assertEqual(m.restore_evidence('web'),321)
        self.assertIn('_SYSTEMD_UNIT=dawn-web-verify.service',run.call_args.args)
        self.assertIsNone(m.restore_evidence('api'))
        run.return_value='-- No entries --'
        self.assertIsNone(m.restore_evidence('web'))

    @patch('monitor.command')
    def test_retention(self,run):
        lines=['dawn-api-local:'+str(i)*64+' sha256:'+str(i)*64 for i in range(6)]
        lines+=['dawn-api-local:dev-green sha256:'+'5'*64,'dawn-mail-worker-previous:latest sha256:'+'1'*64,'unrelated:private sha256:'+'a'*64]
        run.return_value='\n'.join(lines)
        output=io.StringIO()
        with contextlib.redirect_stdout(output):m.retention()
        self.assertIn('dev-green '+'5'*12,output.getvalue())
        self.assertIn('6 REVIEW',output.getvalue())
        self.assertIn('dawn-mail-worker-previous:latest',output.getvalue())
        self.assertNotIn('private',output.getvalue())
        self.assertEqual(run.call_count,1)
        self.assertEqual(run.call_args.args[:3],('docker','image','ls'))

    @patch('monitor.time.time',return_value=1767225600)
    @patch('monitor.command')
    def test_certificates(self,run,clock):
        for end,state in [('Jan  2 00:00:00 2026 GMT','DUE'),('Dec  1 00:00:00 2025 GMT','EXPIRED'),
                          ('Jan 25 00:00:00 2026 GMT','expires'),('malformed','UNKNOWN')]:
            run.return_value='notAfter='+end
            out=io.StringIO()
            with contextlib.redirect_stdout(out):m.certificate('worker',Path(__file__))
            self.assertIn(state,out.getvalue())

    def test_request_lifecycle(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            status=lambda:m.mx_status(root,1700000000)
            for name in ('until','mx.request'):(root/name).write_text('1700010000')
            self.assertEqual(status(),'queued')
            for stamp,expected in [('1700000001','HELD retry after'),('1699999999','retry due'),('1700010000','outside'),('private','invalid')]:
                (root/'mx.retry').write_text(stamp)
                self.assertIn(expected,status())
                self.assertNotIn('private',status())
            (root/'mx.request').rename(root/'mx.completed')
            self.assertEqual(status(),'completion recorded')
            (root/'until').unlink()
            self.assertIn('previous',status())

    @patch('monitor.command')
    def test_api_service_files_and_drift(self,run):
        ids=['a'*64,'b'*64,'c'*64]
        expected=[str(k)*64 for k in range(4)]
        rows='\n'.join(digest+'  /app/'+path for path,digest in zip(m.API_FILES,expected))
        good=ids+[rows]*3+ids
        run.side_effect=good
        self.assertIn('observer files match',m.api_runtime(expected))
        self.assertEqual([c.args[2] for c in run.call_args_list if c.args[1]=='exec'],ids)
        for index,value,word in [(0,'','UNKNOWN'),(1,ids[0],'UNKNOWN'),(1,ids[1]+'\n'+ids[0],'UNKNOWN'),
                (3,'private','UNKNOWN'),(4,rows.replace('1'*64,'f'*64),'MISMATCH broker /app/broker.py'),
                (5,rows.replace('observe.py','private'),'UNKNOWN'),(8,'e'*64,'changed during inspection')]:
            case=good.copy()
            case[index]=value
            run.side_effect=case
            result=m.api_runtime(expected)
            self.assertIn(word,result)
            self.assertNotIn('private',result)

    def test_running_source(self):
        import hashlib
        code=[b'1',b'2',b'3',b'4']
        digest=hashlib.sha256(b''.join(hashlib.sha256(x).digest() for x in code)).hexdigest()[:20]
        with patch.object(m,'read',return_value='a'*64),patch.object(m,'command') as status,patch.object(m.sp,'check_output') as git:
            status.return_value=json.dumps(dict(source_id=digest))
            git.side_effect=code
            self.assertIn('matches',m.api_source())
            git.side_effect=code[::-1]
            self.assertIn('MISMATCH',m.api_source())
            git.side_effect=OSError()
            self.assertIn('unavailable',m.api_source())
            git.side_effect=code
            with patch.object(m,'read',side_effect=['a'*64,'b'*64]):
                self.assertIn('changed during inspection',m.api_source())
            status.return_value='{"source_id":"private"}'
            self.assertEqual(m.api_source(),'UNKNOWN')

class PatchInventory(unittest.TestCase):
    def test_compose_inventory_is_scoped_and_matches_disk(self):
        import hashlib
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve()
            rev='a'*40
            web=base/'dawn-web'
            api=base/'dawn-api'
            (api/'releases'/rev).mkdir(parents=True)
            (api/'current').symlink_to(api/'releases'/rev)
            web.mkdir()
            (web/'website-revision').write_text(rev+'\n')
            for root in [web,api]:(root/'.managed').touch()
            for group,folder in [('web',web/rev/'stack'),('api',api/'releases'/rev/'debian'),
                                 ('worker',base/'dawn-worker/worker')]:
                folder.mkdir(parents=True)
                cfg=folder/'compose.yaml'
                cfg.write_bytes(b'fixture')
                cfg.chmod(0o600)
                plan={'config':str(cfg),'compose_sha256':hashlib.sha256(b'fixture').hexdigest()}
                def check():
                    return m.compose_evidence(group,plan,base,base/'pending',base.stat().st_uid)
                self.assertEqual(check(),'')
                plan['config']=str(base/'other')
                self.assertIn('SUPERSEDED',check())
                plan['config']=str(cfg)
                cfg.write_bytes(b'changed')
                self.assertIn('SUPERSEDED',check())
                cfg.chmod(0o666)
                self.assertIn('UNKNOWN',check())
                cfg.unlink()
                cfg.symlink_to(web/'website-revision')
                self.assertIn('UNKNOWN',check())
                cfg.unlink()
                self.assertIn('UNKNOWN',check())
            (base/'pending').touch()
            self.assertIn('HELD',check())

    def test_mixed_api_patch_is_not_a_rollback_candidate(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            services=m.PATCH_SCOPES['api'][1]
            for side in ('old','new'):
                plan=dict(old=dict.fromkeys(services,'sha256:'+'1'*64),
                          new=dict.fromkeys(services,'sha256:'+'2'*64),
                          changed=list(services),compose_sha256='0'*64)
                plan[side]['observer']='sha256:'+'3'*64
                (root/'api.last').write_text(json.dumps(plan))
                with patch.object(m,'command') as cmd:
                    self.assertIn('mixed API',m.rollback_images('api',root))
                    cmd.assert_not_called()

    @patch('monitor.compose_evidence',return_value='')
    def test_scoped_inspection(self,compose):
        old='sha256:'+'1'*64
        new='sha256:'+'2'*64
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            for group,(project,services) in m.PATCH_SCOPES.items():
                plan=dict(old=dict.fromkeys(services,old),new=dict.fromkeys(services,new),
                          changed=list(services),compose_sha256='0'*64)
                last=root/(group+'.last')
                last.write_text(json.dumps(plan))
                def fake(*args):
                    self.assertEqual(args[0],'docker')
                    if args[1]=='ps':
                        self.assertIn('label=com.docker.compose.project='+project,args)
                        return 'c'*64
                    if args[1]=='inspect':return new
                    self.assertEqual(args[1:3],('image','inspect'))
                    return old
                with patch.object(m,'command',side_effect=fake):
                    self.assertIn('IDs match',m.rollback_images(group,root))
                with patch.object(m,'command',side_effect=['c'*64,old]):
                    self.assertIn('SUPERSEDED',m.rollback_images(group,root))
                with patch.object(m,'command',side_effect=['c'*64,new]*len(services)+['']):
                    self.assertIn('missing',m.rollback_images(group,root))
                with patch.object(m,'command',return_value='c'*64+'\n'+'b'*64):
                    self.assertIn('UNKNOWN',m.rollback_images(group,root))
                last.write_text('{"old":{"other":"private"}}')
                with patch.object(m,'command') as cmd:
                    self.assertEqual('UNKNOWN patch record',m.rollback_images(group,root))
                    (root/(group+'.pending')).touch()
                    self.assertIn('HELD',m.rollback_images(group,root))
                    cmd.assert_not_called()

    def test_policy_evidence(self):
        with tempfile.TemporaryDirectory() as d,patch.object(m.time,'time',return_value=1800000000):
            root=Path(d)
            doc=json.dumps(dict(until='1900000000'))
            (root/'agent.json').write_text(doc)
            self.assertIn('HELD',m.policy_status(root))
            (root/'until').write_text('1900000000')
            self.assertIn('Awaiting',m.policy_status(root))
            (root/'policy-v1.done').write_text('other')
            self.assertIn('Different',m.policy_status(root))
            (root/'policy-v1.done').write_text(doc)
            self.assertEqual('Activation recorded',m.policy_status(root))
            (root/'policy-v1.attempt').touch()
            self.assertIn('HELD',m.policy_status(root))

    @patch('monitor.command')
    def test_deadline_handover(self,run):
        def show(*args):
            self.assertEqual(args[:2],('systemctl','show'))
            if args[2]=='dawn-worker-update.service':
                return 'LoadState=loaded\nDropInPaths=/etc/systemd/system/dawn-worker-update.service.d/96-dawn-dev.conf'
            if args[2]=='dawn-dev@api.timer':return 'LoadState=loaded\nActiveState=inactive\nUnitFileState=disabled'
            return 'LoadState=loaded\nActiveState=active\nUnitFileState=enabled'
        run.side_effect=show
        for end in ('','bad','100','99'):
            with contextlib.redirect_stdout(io.StringIO()) as out:
                m.handover({'api','worker'},end,100)
            result=out.getvalue()
            self.assertIn('dawn-dev@api.timer expected stopped | observed stopped and disabled',result)
            self.assertIn('dawn-dev@worker.timer expected stopped | observed REVIEW',result)
            self.assertIn('Worker development override loaded REVIEW',result)
            self.assertIn('dawn-patch@worker.timer expected running | observed active and enabled',result)
            self.assertIn('dawn-patch@server.timer expected running | observed active and enabled',result)
            self.assertNotIn('/etc/',result)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            m.handover({'worker'},'101',100)
        self.assertNotIn('REVIEW',out.getvalue())
        self.assertNotIn('server',out.getvalue())
        run.side_effect=None
        run.return_value=''
        self.assertIn('UNKNOWN',m.timer_state('dawn-dev@worker.timer',False))

    @patch('monitor.command')
    def test_development_poll(self,run):
        def probe(deadline='200',state='inactive',result='success',status='0',stamp='100000000',uptime=400):
            run.return_value=(f'LoadState=loaded\nActiveState={state}\nResult={result}\n'
                              f'ExecMainStatus={status}\nExecMainExitTimestampMonotonic={stamp}')
            return m.poll_execution('api',deadline,now=100,uptime=uptime)
        self.assertIn('recent poll completed 300 s',probe())
        self.assertIn('STALE',probe(uptime=401))
        self.assertIn('UNKNOWN',probe(uptime=99))
        for bad in ('0','-1','abc','9'*21,''):
            self.assertIn('UNKNOWN',probe(stamp=bad))
        self.assertIn('FAILED',probe(status='1'))
        self.assertIn('FAILED',probe(result='timeout'))
        self.assertIn('FAILED',probe(deadline='',state='failed'))
        self.assertIn('awaiting',probe(state='activating'))
        for expired in ('','100','99','malformed'):
            self.assertIn('outside confirmed window',probe(expired))
            self.assertIn('REVIEW',probe(expired,state='activating'))
        self.assertIn('REVIEW',m.poll_execution('site',str(m.SPRINT_END+86400),now=m.SPRINT_END))
        run.return_value=''
        self.assertIn('UNKNOWN',m.poll_execution('worker','200',now=100))
        self.assertTrue(all(c.args[:2]==('systemctl','show') for c in run.call_args_list))

    @patch('monitor.command')
    def test_patch_execution(self,run):
        def check(state='inactive',result='success',status='0',stamp='3600000000'):
            run.return_value=(f'LoadState=loaded\nActiveState={state}\nResult={result}\n'
                              f'ExecMainStatus={status}\nExecMainExitTimestampMonotonic={stamp}')
            return m.patch_execution('server',now=7200)
        self.assertIn('recent 1.0 h ago',check())
        self.assertIn('FAILED',check('failed','exit-code','1'))
        self.assertIn('FAILED',check(result='timeout'))
        self.assertIn('FAILED',check(status='1'))
        self.assertIn('running',check('activating'))
        for value in ('0','','na','7300000000','-100'):
            self.assertIn('UNKNOWN',check(stamp=value))
        check()
        self.assertIn('STALE',m.patch_execution('worker',now=32*3600))
        self.assertEqual(run.call_args.args[:3],('systemctl','show','dawn-patch@worker.service'))
        run.return_value=''
        self.assertIn('UNKNOWN',m.patch_execution('worker'))

    def test_patcher_fingerprint(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'patch.py'
            self.assertIn('UNKNOWN',m.patch_version(p))
            p.write_bytes(Path('patch.py').read_bytes())
            self.assertIn('matches',m.patch_version(p))
            p.write_text('fixture')
            self.assertIn('REVIEW',m.patch_version(p))
            self.assertNotIn('fixture',m.patch_version(p))

    @patch('monitor.command',return_value='LoadState=loaded\nActiveState=active\nUnitFileState=enabled')
    def test_extended_deadline_warning(self,run):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            m.handover({'api'},'1798250218',1798250217)
        self.assertIn('REVIEW',out.getvalue())
        self.assertIn('expected stopped',out.getvalue())

class RuntimeEvidence(unittest.TestCase):
    @patch('monitor.command')
    def test_candidate_requires_exact_running_id(self,run):
        for kind,before,after,role in [
            ('api','debian 13','Python 3.13.5','server'),
            ('mail','debian 13','Python 3.12.8','worker'),
            ('website','debian 12','8.4.4','server'),
            ('publisher','debian 12','8.4.6','server'),
            ('cache','alpine 3.23.1','nginx version: nginx/1.28.1','server')]:
            image='sha256:'+'1'*64
            line=f'{kind} {[before,after]} -> {[before,after]} {image} changed'
            run.return_value=json.dumps(dict(MESSAGE=line,__REALTIME_TIMESTAMP='1000000'))
            self.assertIn('matches running image',m.runtime_check(kind,{image},now=2))
            self.assertIn('_SYSTEMD_UNIT=dawn-patch@'+role+'.service',run.call_args.args)
            for ids in [set(),{image[:19]},{image,'sha256:'+'2'*64}]:
                self.assertIn('unconfirmed',m.runtime_check(kind,ids,now=2))
            run.return_value=json.dumps(dict(MESSAGE=line+' private',__REALTIME_TIMESTAMP='1000000'))
            self.assertEqual('UNKNOWN',m.runtime_check(kind,{image}))
        for raw in ['','{}','[]','bad',json.dumps(dict(MESSAGE=['private']))]:
            run.return_value=raw
            self.assertEqual('UNKNOWN',m.runtime_check('api',set()))

    def test_api_needs_all_services(self):
        image='sha256:'+'1'*64
        def fake(*args):
            if args[:2]==('docker','ps') and args[-1].endswith('=dawn-api'):
                return 'public\nbroker\nobserver'
            if args[:2]==('docker','inspect') and '.State.Running' in args[-2]:
                return args[-1]+' '+image+' '+('true' if args[-1]!='observer' or ready else 'false')
            return ''
        for ready in (True,False):
            with patch.object(m,'command',side_effect=fake),patch.object(m,'runtime_check') as check, \
                 patch.object(m,'readiness'),patch.object(m,'api_source'),patch.object(m,'handover'), \
                 patch.object(m,'policy_status'),patch.object(m,'mx_status'),patch.object(m,'read',return_value=''), \
                 patch.object(m.Path,'exists',return_value=False),contextlib.redirect_stdout(io.StringIO()):
                m.report()
                check.assert_called_once_with('api',{image} if ready else set())

class WebsiteCode(unittest.TestCase):
    def test_selected_files(self):
        import hashlib
        rev='1'*40
        cid='2'*64
        names=['/srv/web/'+path for path in m.WEB_FILES]
        rows='\n'.join(hashlib.sha256(path.encode()).hexdigest()+'  '+name for path,name in zip(m.WEB_FILES,names))
        def blob(args,**kw):
            self.assertIn('--no-replace-objects',args)
            self.assertTrue(args[-1].startswith(rev+':'))
            return args[-1].split(':')[1].encode()
        with patch.object(m,'read',return_value=rev),patch.object(m,'command') as run,patch.object(m.sp,'check_output',side_effect=blob) as git:
            run.side_effect=[cid,rows,cid]
            self.assertIn('selected files match',m.website_source())
            self.assertEqual(run.call_args_list[1].args,('docker','exec',cid,'/usr/bin/sha256sum',*names))
            self.assertEqual(git.call_count,len(names))
            run.side_effect=[cid,'0'*64+rows[64:],cid]
            self.assertEqual(m.website_source(),'MISMATCH '+rev[:12]+' public/index.php')
            for seq in ([cid,rows,'3'*64],[cid+'\n'+cid],[cid,'private'],[cid,rows.replace(names[0],'private')]):
                run.side_effect=seq
                self.assertTrue(m.website_source().startswith('UNKNOWN'))
            git.side_effect=OSError()
            run.side_effect=[cid,rows]
            self.assertIn('UNKNOWN',m.website_source())

class ReadinessEvidence(unittest.TestCase):
    def test_source_layer_budget_no_mutations(self):
        image='sha256:'+'1'*64
        layers=['sha256:'+'2'*64]
        for n,state in ((1,'within'),(79,'within'),(80,'REVIEW'),(89,'REVIEW'),(90,'HOLD'),(120,'HOLD')):
            with self.subTest(n=n),patch.object(m,'command',return_value=json.dumps(layers*n)) as run:
                self.assertIn(state,m.source_depth({image}))
                self.assertIn(str(n)+'/90 layers',m.source_depth({image}))
                self.assertEqual(run.call_args.args,('docker','image','inspect','--format','{{json .RootFS.Layers}}',image))
        with patch.object(m,'command') as run:
            self.assertIn('UNKNOWN',m.source_depth(set()))
            self.assertIn('UNKNOWN',m.source_depth({image,'sha256:'+'3'*64}))
            self.assertIn('UNKNOWN',m.source_depth({'unmanaged'}))
            run.assert_not_called()
        for invalid in ('','[]','{}','[null]','["private"]'):
            with patch.object(m,'command',return_value=invalid):
                self.assertIn('UNKNOWN',m.source_depth({image}))
    def test_dev_version_fingerprint_only(self):
        import hashlib
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/'dev.py'
            self.assertEqual(m.dev_version(path),'UNKNOWN installer')
            data=b'private synthetic updater content'
            path.write_bytes(data)
            digest=hashlib.sha256(data).hexdigest()
            self.assertEqual(m.dev_version(path),digest+' REVIEW different updater')
            with patch.object(m,'DEV_SHA',digest):
                self.assertEqual(m.dev_version(path),digest+' matches reviewed server source poller')
            link=Path(root)/'link'
            link.symlink_to(path)
            self.assertEqual(m.dev_version(link),'UNKNOWN installer')

    def test_backup_age_never_hides_failure(self):
        for fault in ('ok','absent','stale','verify-failed','save-disabled','running','missing'):
            def show(*args):
                self.assertEqual(args[:2],('systemctl','show'))
                unit=args[2]
                if fault=='missing':return ''
                if unit.endswith('.timer'):
                    if fault=='save-disabled' and '-save.' in unit:return 'LoadState=loaded\nActiveState=inactive\nUnitFileState=disabled'
                    return 'LoadState=loaded\nActiveState=active\nUnitFileState=enabled'
                if fault=='verify-failed' and '-verify.' in unit:return 'LoadState=loaded\nActiveState=failed\nResult=exit-code'
                if fault=='running':return 'LoadState=loaded\nActiveState=activating'
                return 'LoadState=loaded\nActiveState=inactive\nResult=success\nExecMainStatus=0'
            with patch.object(m,'command',side_effect=show),patch.object(m,'snapshot',return_value=None if fault=='absent' else 999999),patch.object(m,'restore_evidence',return_value=1 if fault=='stale' else 999900),contextlib.redirect_stdout(io.StringIO()) as out:
                result=m.backup_evidence('api',1000000)
            self.assertEqual(result.startswith('REVIEW'),fault!='ok')
            if fault=='verify-failed':self.assertIn('FAILED',out.getvalue())
            if fault=='save-disabled':self.assertEqual(result,'REVIEW save')
            if fault=='stale':self.assertEqual(result,'REVIEW verify')

    def test_capacity_inodes_and_absent_mounts(self):
        from types import SimpleNamespace
        with patch.object(m.shutil,'disk_usage',return_value=(100*2**30,0,50*2**30)),patch.object(m.os,'statvfs',return_value=SimpleNamespace(f_files=100,f_favail=2)),contextlib.redirect_stdout(io.StringIO()) as out:
            m.capacity('/test')
        self.assertIn('LOW free inodes',out.getvalue())
        self.assertNotIn('LOW free space',out.getvalue())
        with patch.object(m.shutil,'disk_usage',side_effect=OSError()),contextlib.redirect_stdout(io.StringIO()) as out:
            m.capacity('/missing')
        self.assertIn('Capacity UNKNOWN',out.getvalue())

class WorkerEvidence(unittest.TestCase):
    def test_worker_revision_files_and_heartbeat(self):
        import hashlib
        cid='7'*64
        def docker(*args):
            if args[:2]==('docker','ps'):
                self.assertIn('label=com.docker.compose.project=dawn-mail-worker',args)
                self.assertIn('label=com.docker.compose.service=mail',args)
                return cid
            self.assertEqual(args[:3],('docker','exec',cid))
            if args[3]=='stat':
                self.assertEqual(args[-1],'/tmp/heartbeat')
                return stamp
            self.assertEqual(args[3:],('sha256sum','/app/observe.py','/app/client.py'))
            return '\n'.join(hashlib.sha256(payload).hexdigest()+'  '+name for payload,name in
                             [(b'first','/app/observe.py'),(second,'/app/client.py')])
        def source(cmd,**kwargs):
            self.assertIn('--git-dir=/opt/dawn-worker/upstream-'+algorithm+'.git',cmd)
            self.assertEqual(cmd[-3:-1],['cat-file','blob'])
            self.assertIn(cmd[-1],(rev+':observe.py',rev+':worker/client.py'))
            return b'first' if cmd[-1].endswith('observe.py') else b'second'
        for algorithm,size in [('sha1',40),('sha256',64)]:
            rev='a'*size
            with patch.object(m,'read',return_value=rev),patch.object(m,'command',side_effect=docker),patch.object(m.sp,'check_output',side_effect=source):
                for stamp,expected in [('941','recent'),('940','STALE'),('1001','UNKNOWN'),('','UNKNOWN')]:
                    second=b'second'
                    result=m.worker_source(1000)
                    self.assertIn('both files match '+rev[:12],result)
                    self.assertIn(expected+' broker heartbeat',result)
                second=b'unexpected'
                self.assertIn('MISMATCH worker/client.py',m.worker_source(1000))
                with patch.object(m.sp,'check_output',side_effect=OSError()):
                    self.assertIn('UNKNOWN recorded worker source',m.worker_source(1000))
                with patch.object(m,'read',side_effect=[rev,'b'*size]):
                    self.assertIn('changed during inspection',m.worker_source(1000))
        with patch.object(m,'command',return_value=cid+'\n'+cid) as run:
            self.assertIn('UNKNOWN',m.worker_source())
            self.assertEqual(run.call_count,1)

    def test_worker_local_repository_formats(self):
        import subprocess,hashlib
        for algorithm in ('sha1','sha256'):
            with self.subTest(algorithm=algorithm),tempfile.TemporaryDirectory() as directory:
                base=Path(directory)
                source=base/'source'
                repo=base/('upstream-'+algorithm+'.git')
                def git(*args):
                    return subprocess.check_output(['git',*args],cwd=base,stderr=subprocess.DEVNULL,text=True).strip()
                git('init','-q','--object-format='+algorithm,'source')
                (source/'worker').mkdir()
                (source/'observe.py').write_bytes(b'observation')
                (source/'worker/client.py').write_bytes(b'worker')
                git('-C','source','add','observe.py','worker/client.py')
                git('-C','source','-c','user.name=Fixture','-c','user.email=test@example.invalid',
                    'commit','--no-gpg-sign','-qm','worker fixture')
                git('clone','-q','--bare','source',repo.name)
                rev=git('-C','source','rev-parse','HEAD')
                (base/'revision').write_text(rev+'\n')
                def docker(*args):
                    if 'ps' in args:return 'a'*64
                    if 'stat' in args:return '900'
                    return hashlib.sha256(b'observation').hexdigest()+'  /app/observe.py\n'+hashlib.sha256(b'worker').hexdigest()+'  /app/client.py'
                with patch.object(m,'command',side_effect=docker):
                    self.assertIn('both files match '+rev[:12]+' | recent broker heartbeat 3 s ago',m.worker_source(903,base))


class InstalledUpdaters(unittest.TestCase):
    def setUp(self):
        import os
        root=tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.base=Path(root.name).resolve()
        self.uid=os.geteuid()
        for folder in ('dawn-patch','dawn-dev','dawn-worker'):
            (self.base/folder).mkdir(mode=0o700)
        self.patch=self.base/'dawn-patch/patch.py'
        self.dev=self.base/'dawn-dev/dev.py'
        self.worker=self.base/'dawn-worker/update.sh'
        self.backup=self.worker.with_name('update.sh.before-source-refresh')
        for path,filename in [(self.patch,'patch.py'),(self.dev,'site.py')]:
            path.write_bytes(Path(__file__).with_name(filename).read_bytes())
            path.chmod(0o700)

    def report(self,role):
        capture=io.StringIO()
        with contextlib.redirect_stdout(capture),patch.object(m,'command',side_effect=AssertionError):
            result=m.updater_report(role,self.base,self.uid)
        return result,capture.getvalue()

    def test_server_pins_and_private_bytes(self):
        success,output=self.report('server')
        self.assertTrue(success)
        self.assertIn(m.DEV_SHA,output)
        self.assertIn(m.PATCH_SHA,output)
        self.assertNotIn('update.sh',output)
        self.dev.write_text('private synthetic marker')
        success,output=self.report('server')
        self.assertFalse(success)
        self.assertIn('dev.py DIFFERENT',output)
        self.assertNotIn('private synthetic marker',output)

    def test_worker_must_keep_original(self):
        import hashlib,worker_refresh
        self.assertEqual((m.WORKER_SHA,m.ORIGINAL_WORKER_SHA),(worker_refresh.REVIEWED,worker_refresh.ORIGINAL))
        digest=lambda data:hashlib.sha256(data).hexdigest()
        with patch.object(m,'WORKER_SHA',digest(b'candidate')),patch.object(m,'ORIGINAL_WORKER_SHA',digest(b'old')):
            self.worker.write_bytes(b'old')
            self.worker.chmod(0o755)
            success,output=self.report('worker')
            self.assertFalse(success)
            self.assertIn('update.sh ORIGINAL',output)
            self.assertNotIn('dev.py',output)
            self.worker.write_bytes(b'candidate')
            self.assertFalse(self.report('worker')[0])
            self.backup.write_bytes(b'old')
            self.backup.chmod(0o600)
            self.assertTrue(self.report('worker')[0])
            self.backup.write_bytes(b'other')
            self.assertFalse(self.report('worker')[0])

    def test_unknown_for_unsafe_or_missing_files(self):
        self.dev.chmod(0o777)
        self.assertIn('dev.py UNKNOWN',self.report('server')[1])
        self.dev.unlink()
        self.dev.symlink_to(self.patch)
        self.assertIn('dev.py UNKNOWN',self.report('server')[1])
        self.dev.unlink()
        self.dev.write_bytes(b'x'*131073)
        self.dev.chmod(0o700)
        self.assertIn('dev.py UNKNOWN',self.report('server')[1])
        self.patch.unlink()
        self.assertIn('patch.py UNKNOWN',self.report('server')[1])
        with self.assertRaises(ValueError):self.report('other')

class HistoryStatus(unittest.TestCase):
    def test_schema_states_and_redaction(self):
        cid='a'*64
        for row,expected in [
            ('17|t|t|t|t|t|t|t|t|f','MATCH'),
            ('17|t|t|t|t|f|f|f|f|f','HOLD history active'),
            ('17|t|f|f|t|t|t|t|t|f','HOLD history missing'),
            ('17|t|t|t|t|t|t|f|t|f','HOLD inconsistent'),
            ('17|t|t|t|f|t|t|t|f|f','HOLD legacy'),
            ('17|t|t|t|t|t|t|t|t|t','REVIEW'),
            ('19|t|t|t|t|t|t|t|t|f','UNKNOWN'),
            ('private.domain.example','UNKNOWN')]:
            with self.subTest(row=row),patch.object(m,'command',side_effect=[cid,row,cid]) as run:
                result=m.history_schema()
                self.assertTrue(result.startswith(expected),result)
                self.assertNotIn('private.domain',result)
                self.assertTrue(run.call_args_list[1].args[-1].startswith('BEGIN READ ONLY;'))
        with patch.object(m,'command',side_effect=[cid,'17|t|t|t|t|t|t|t|t|f','b'*64]):
            self.assertIn('changed',m.history_schema())

    def test_receipt_holds_and_ancestry(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(m,'updater_digest',return_value=m.DEV_SHA), \
             patch.object(m,'api_source',return_value=m.HISTORY_SOURCE+' matches recorded API code '+'a'*12+' | public, broker and observer files match'), \
             patch.object(m,'history_schema',return_value='MATCH'),patch.object(m.sp,'run') as git, \
             contextlib.redirect_stdout(io.StringIO()) as out,patch.object(m.time,'time',return_value=1798250000):
            root=Path(tmp)
            base=root/'dawn-dev'
            base.mkdir()
            (base/'until').write_text(str(m.SPRINT_END))
            (base/'api-active').write_text('a'*64)
            receipt=dict(release='history-v1',revision='b'*64,sha256=m.HISTORY_HELPER,
                         started=1798240000,verified=1798240300,until=str(m.SPRINT_END))
            p=base/'history-v1.done'
            for bad in (None,dict(receipt,verified=True),dict(receipt,started=1798250100),
                        dict(receipt,sha256='private'),dict(receipt,until='1999999999'),
                        dict(receipt,revision='private')):
                p.write_text(json.dumps(bad))
                self.assertFalse(m.history_report(root))
            git.assert_not_called()
            p.write_text(json.dumps(receipt))
            self.assertTrue(m.history_report(root))
            self.assertEqual(git.call_count,2)
            for name in ('history-v1.attempt','api-failed','policy-v1.attempt','mx.request'):
                (base/name).touch()
                self.assertFalse(m.history_report(root))
                (base/name).unlink()
            git.side_effect=m.sp.CalledProcessError(1,'private')
            self.assertFalse(m.history_report(root))
            self.assertNotIn('private',out.getvalue())

class SiteRolloutEvidence(unittest.TestCase):
    def setUp(self):
        import os
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.owner=os.getuid()
        self.web=self.root/'dawn-web'; self.web.mkdir(mode=0o700)
        self.dev=self.root/'dawn-dev'; self.dev.mkdir(mode=0o700)
        for file,value in ((self.web/'website-revision','a'*40),(self.web/'staging-active','b'*40),
                           (self.dev/'until',str(m.SPRINT_END)),(self.dev/'release-window',str(m.SPRINT_END)),
                           (self.dev/'dev.py','reviewed fixture')):
            file.write_text(value+'\n')
            file.chmod(0o700 if file.name=='dev.py' else 0o600)
        self.cid='c'*64
        self.image='sha256:'+'d'*64
        self.digest='e'*64
        self.inspect_calls=0
        self.query_calls=0
        self.stat_calls=0

    def fake(self,*args,change=None):
        if args[:2]==('docker','ps'):
            self.query_calls+=1
            if change=='duplicate':return self.cid+'\n'+'f'*64
            return ('f'*64 if change=='switch' and self.query_calls>1 else self.cid)
        if args[:2]==('docker','inspect'):
            self.inspect_calls+=1
            start='2026-12-24T06:00:0'+('2' if change=='restart' and self.inspect_calls>1 else '1')+'Z'
            return self.image+' true '+start+' dawn-web '+('publisher' if change=='wrong-service' else 'website')
        if args[:2]==('docker','exec'):
            assert args[2:5]==('--user','33:33',self.cid)
            assert args[-1]==m.SITE_CACHE
            if '/usr/bin/stat' in args:
                self.stat_calls+=1
                mode='a1ff' if change=='symlink' else '81a4'
                size='800001' if change=='oversize' else '1000'
                modified='2' if change=='changed' and self.stat_calls>1 else '1'
                return f'{mode} {size} 123 {modified} 1'
            if '/usr/bin/sha256sum' in args:
                return ('private spill' if change=='bad-hash' else self.digest+'  '+m.SITE_CACHE)
        if args[:2]==('systemctl','show'):
            if args[2].endswith('.timer'):
                return 'LoadState=loaded\nActiveState=active\nUnitFileState=enabled' if change!='bad-timer' else 'LoadState=loaded\nActiveState=private'
            return 'LoadState=loaded\nActiveState=failed\nResult=exit-code'
        raise AssertionError(args)

    def test_digest_identity_and_races(self):
        for case in (None,'duplicate','switch','restart','wrong-service','symlink','oversize','changed','bad-hash'):
            with self.subTest(case=case):
                self.inspect_calls=self.query_calls=self.stat_calls=0
                with patch.object(m,'command',side_effect=lambda *a:self.fake(*a,change=case)):
                    self.assertEqual(m.site_cache_digest(),self.digest if case is None else 'UNKNOWN')

    def test_marker_bounds_and_no_follow(self):
        path=self.web/'staging-active'
        self.assertEqual(m.site_marker(path,'[a-f0-9]{40}',self.owner),'b'*40)
        path.write_text('private\n')
        self.assertEqual(m.site_marker(path,'[a-f0-9]{40}',self.owner),'UNKNOWN')
        path.write_text('a'*129)
        self.assertEqual(m.site_marker(path,'[a-f0-9]{40}',self.owner),'UNKNOWN')
        path.unlink();path.symlink_to(self.dev/'dev.py')
        self.assertEqual(m.site_marker(path,'[a-f0-9]{40}',self.owner),'UNKNOWN')
        path.unlink()
        self.assertEqual(m.site_marker(path,'[a-f0-9]{40}',self.owner),'ABSENT')

    def test_journal_only_fixed_reasons(self):
        reason=next(iter(m.SITE_JOURNAL_REASONS))
        result=m.sp.CompletedProcess([],0,'RuntimeError: '+reason+'\n'+reason+'\n','private stderr')
        with patch.object(m.sp,'run',return_value=result) as run:
            self.assertEqual(m.site_journal()['infrastructure_hold'],2)
            args=run.call_args.args[0]
            self.assertIn('--unit=dawn-dev@site.service',args)
            self.assertIn('--lines=40',args)
            self.assertIn('--since=24 hours ago',args)
            self.assertTrue(any(v.startswith('--grep=') for v in args))
        for output in ('user private log',reason+'\nprivate spill','\n'.join([reason]*41),'x'*8193):
            with patch.object(m.sp,'run',return_value=m.sp.CompletedProcess([],0,output,'')):
                self.assertEqual(m.site_journal(),'UNKNOWN')
        with patch.object(m.sp,'run',return_value=m.sp.CompletedProcess([],1,'','private stderr')):
            self.assertEqual(m.site_journal(),'UNKNOWN')

    def collect(self,change=None):
        result=io.StringIO()
        with contextlib.redirect_stdout(result),patch.object(m,'command',side_effect=lambda *a:self.fake(*a,change=change)),patch.object(m,'site_journal',return_value={'infrastructure_hold':2}):
            ok=m.site_status(self.root,self.owner,m.SPRINT_END-100)
        text=result.getvalue()
        self.assertNotIn(self.cid,text)
        self.assertNotIn(self.image,text)
        self.assertNotIn('private',text)
        self.assertNotIn('reviewed fixture',text)
        return ok,json.loads(text.splitlines()[0])

    def test_compact_receipt_and_timer(self):
        ok,result=self.collect()
        self.assertTrue(ok)
        self.assertEqual(result['staging_active'],'b'*40)
        self.assertEqual(result['staging_failed'],'ABSENT')
        self.assertEqual(result['cache_sha256'],self.digest)
        self.assertEqual(result['window'],'active')
        self.assertEqual(result['updater_match'],'DIFFERENT')
        self.assertEqual(result['timer']['UnitFileState'],'enabled')
        self.assertEqual(result['service']['Result'],'exit-code')
        self.assertEqual(result['journal_reason_counts_last_24h_max_40']['infrastructure_hold'],2)
        (self.dev/'release-window').write_text(str(m.SPRINT_END+1))
        ok,result=self.collect('bad-timer')
        self.assertFalse(ok)
        self.assertEqual(result['window'],'REVIEW exceeds original cutoff')

    def test_changed_marker_during_read(self):
        def changed():
            (self.web/'staging-active').write_text('0'*40)
            return self.digest
        out=io.StringIO()
        with patch.object(m,'site_cache_digest',side_effect=changed),patch.object(m,'site_unit',return_value={}),patch.object(m,'site_journal',return_value={}),contextlib.redirect_stdout(out):
            self.assertFalse(m.site_status(self.root,self.owner,m.SPRINT_END-100))
        result=json.loads(out.getvalue().splitlines()[0])
        self.assertFalse(result['stable_markers'])
        self.assertEqual(result['staging_active'],'UNKNOWN')
        self.assertEqual(result['cache_sha256'],'UNKNOWN')

    def test_explicit_cli_dispatch_never_runs_full_monitor(self):
        import ast,os,sys,types
        from unittest.mock import Mock
        source=Path(m.__file__).read_text()
        block=ast.parse(source).body[-1]
        narrow=Mock(return_value=True)
        full=Mock(side_effect=AssertionError('full report forbidden'))
        env=types.SimpleNamespace(environ={},geteuid=lambda:0)
        cli=types.SimpleNamespace(argv=['monitor.py','--site-status'],exit=sys.exit)
        with self.assertRaises(SystemExit) as exc:
            exec(compile(ast.Module(body=[block],type_ignores=[]),'monitor.py','exec'),
                 {'__name__':'__main__','os':env,'sys':cli,'site_status':narrow,'report':full,'len':len})
        self.assertEqual(exc.exception.code,0)
        narrow.assert_called_once_with()
        full.assert_not_called()


class DroneCIStatus(unittest.TestCase):
    def setUp(self):
        self.ids=dict(zip(m.DRONE_RUNNERS,'abc'))
        self.ids={name:char*64 for name,char in self.ids.items()}
        self.ids['gateway']='d'*64
        self.network='e'*64
        self.calls=[]
        self.listings={}
        self.states={}
        self.arrays={}
        self.unit='LoadState=loaded\nActiveState=active\nResult=success'
        self.net_state='true'

    def fake(self,*args,**kwargs):
        self.calls.append(args)
        if args[:4]==('docker','container','ls','--all'):
            self.assertEqual(args[4:6],('--no-trunc','--quiet'))
            if len(args)==8:
                name=args[-1].removeprefix('name=^/').removesuffix('$')
                self.assertIn(name,m.DRONE_RUNNERS)
                self.assertEqual(args[-2:],('--filter','name=^/'+name+'$'))
            else:
                self.assertEqual(args[6:],('--filter','label=com.docker.compose.project=dawn-ci',
                                          '--filter','label=com.docker.compose.service=gateway'))
                name='gateway'
            values=self.arrays.get(name)
            if values is not None:return values.pop(0)
            return self.listings.get(name,self.ids[name])
        if args[:5]==('docker','inspect','--type','container','--format'):
            cid=args[-1]
            name=next(name for name,value in self.ids.items() if value==cid)
            self.assertNotIn('.Config.Env',args[-2])
            self.assertNotIn('.Args',args[-2])
            self.assertNotIn('.Mounts',args[-2])
            self.assertIn('.State.OOMKilled',args[-2])
            self.assertIn('.NetworkSettings.Networks "dawn-ci_sandbox"',args[-2])
            labels=('dawn-ci gateway' if name=='gateway' else 'github-persistent '+m.DRONE_RUNNERS[name])
            state=self.states.get(name,['running','true','false','0','0','unless-stopped'])
            return ' '.join([cid,'/'+name,*state,'2026-12-24T05:30:00Z','true',labels])
        if args[:3]==('docker','network','ls'):
            self.assertEqual(args[3:],('--no-trunc','--quiet','--filter','name=^dawn-ci_sandbox$'))
            return self.network
        if args[:3]==('docker','network','inspect'):
            self.assertEqual(args[-1],self.network)
            self.assertIn('.Internal',args[-2])
            return self.network+' dawn-ci_sandbox '+self.net_state+' bridge'
        if args[:2]==('systemctl','show'):
            self.assertIn(args[2],m.DRONE_UNITS)
            self.assertEqual(args[3:],('-p','LoadState,ActiveState,Result'))
            return self.unit
        raise AssertionError(args)

    def collect(self):
        output=io.StringIO()
        with patch.object(m,'ci_read',side_effect=self.fake),contextlib.redirect_stdout(output):
            ok=m.drone_ci_status()
        text=output.getvalue()
        for value in self.ids.values():self.assertNotIn(value,text)
        self.assertNotIn(self.network,text)
        self.assertNotIn('private token',text)
        self.assertNotIn('2026-12-24T05:30:00Z',text)
        return ok,json.loads(text.splitlines()[0])

    def test_running_and_stopped_are_distinct(self):
        self.states['dawn-ci-job-api']=['exited','false','true','137','2','no']
        ok,d=self.collect()
        self.assertTrue(ok)
        self.assertEqual(d['observed_runner_count'],3)
        self.assertEqual(d['unknown_runner_count'],0)
        self.assertTrue(d['runners']['dawn-ci-job']['running'])
        self.assertEqual(d['runners']['dawn-ci-job-api'],
                         dict(state='exited',running=False,oom_killed=True,exit_code=137,
                              restart_count=2,restart_policy='no',sandbox_attached=True))
        self.assertTrue(d['sandbox']['internal'])
        self.assertEqual(d['units']['dawn-fleet.service']['ActiveState'],'active')

    def test_absence_vs_query_failure_and_ambiguous_identity(self):
        self.listings.update({'dawn-ci-job':'','dawn-ci-job-api':None,
                              'dawn-ci-job-sbom':self.ids['dawn-ci-job-sbom']+'\n'+self.ids['dawn-ci-job']})
        ok,d=self.collect()
        self.assertFalse(ok)
        self.assertEqual(d['observed_runner_count'],0)
        self.assertEqual(d['absent_runner_count'],1)
        self.assertEqual(d['unknown_runner_count'],2)

    def test_gateway_missing_and_noninternal_network(self):
        self.listings['gateway']=''
        self.net_state='false'
        ok,d=self.collect()
        self.assertTrue(ok)
        self.assertEqual(d['gateway'],'ABSENT')
        self.assertFalse(d['sandbox']['internal'])
        self.assertEqual(d['observed_runner_count'],3)

    def test_replacement_and_redaction(self):
        self.arrays['dawn-ci-job']=[self.ids['dawn-ci-job'],'']
        self.states['dawn-ci-job-api']=['private token','true','false','0','0','unless-stopped']
        self.unit='LoadState=loaded\nActiveState=private token\nResult=success'
        self.net_state='private token'
        ok,d=self.collect()
        self.assertFalse(ok)
        self.assertEqual(d['runners']['dawn-ci-job'],'UNKNOWN')
        self.assertEqual(d['runners']['dawn-ci-job-api'],'UNKNOWN')
        self.assertEqual(d['sandbox'],'UNKNOWN')
        self.assertEqual(d['units']['docker.service']['ActiveState'],'UNKNOWN')

    def test_labels_and_scope_fail_closed(self):
        raw=self.fake('docker','inspect','--type','container','--format',
                      '{{.State.OOMKilled}} {{.NetworkSettings.Networks "dawn-ci_sandbox"}}',
                      self.ids['dawn-ci-job'])
        for bad in (raw.replace('github-persistent','other'),raw.replace('dawnbringer.net','dawnbringer-api'),
                    raw.replace('/dawn-ci-job','/wrong'),raw.replace('unless-stopped','private token')):
            with patch.object(m,'ci_read',side_effect=[self.ids['dawn-ci-job'],bad]):
                self.assertEqual(m.ci_container('dawn-ci-job'),('UNKNOWN',None))
        with patch.object(m,'ci_read',side_effect=AssertionError):
            self.assertEqual(m.ci_container('arbitrary'),('UNKNOWN',None))
            self.assertEqual(m.ci_unit('arbitrary'),'UNKNOWN')

    def test_local_transport_environment(self):
        hostile={'PATH':'/tmp/untrusted','DOCKER_HOST':'tcp://remote.example:2376',
                 'DOCKER_CONTEXT':'remote','DOCKER_TLS_VERIFY':'1','DOCKER_CONFIG':'/tmp/private',
                 'DBUS_SYSTEM_BUS_ADDRESS':'tcp:host=remote.example,port=1234',
                 'SYSTEMD_HOST':'remote.example','HOME':'/tmp/private'}
        expected={'PATH':'/usr/sbin:/usr/bin:/sbin:/bin','LC_ALL':'C',
                  'HOME':'/nonexistent','DOCKER_CONFIG':'/nonexistent',
                  'DOCKER_HOST':'unix:///var/run/docker.sock'}
        with patch.dict(m.os.environ,hostile,clear=True),patch.object(
                m.sp,'run',return_value=m.sp.CompletedProcess([],0,'','')) as run:
            self.assertEqual(m.ci_read('docker','container','ls'),'')
            self.assertEqual(m.ci_read('systemctl','show','docker.service','-p','LoadState'),'')
            self.assertEqual(run.call_count,2)
            for call in run.call_args_list:
                self.assertEqual(call.kwargs['env'],expected)
            self.assertEqual(dict(m.os.environ),hostile)

    def test_local_queries_and_cli_dispatch(self):
        for result,expected in [(m.sp.CompletedProcess([],0,'','private token'),''),
                                (m.sp.CompletedProcess([],1,'','private token'),None),
                                (m.sp.CompletedProcess([],0,'x'*2049,''),None)]:
            with patch.object(m.sp,'run',return_value=result) as run:
                self.assertEqual(m.ci_read('docker','container','ls'),expected)
                self.assertEqual(run.call_args.args[0],('docker','container','ls'))
                self.assertEqual(run.call_args.kwargs['timeout'],5)
        with patch.object(m.sp,'run',side_effect=m.sp.TimeoutExpired('docker',5)):
            self.assertIsNone(m.ci_read('docker','container','ls'))
        import ast,sys,types
        from unittest.mock import Mock
        block=ast.parse(Path(m.__file__).read_text()).body[-1]
        for value,code in [(True,0),(False,2)]:
            narrow=Mock(return_value=value)
            full=Mock(side_effect=AssertionError)
            env=types.SimpleNamespace(environ={},geteuid=lambda:0)
            cli=types.SimpleNamespace(argv=['monitor.py','--drone-ci-status'],exit=sys.exit)
            with self.assertRaises(SystemExit) as exc:
                exec(compile(ast.Module(body=[block],type_ignores=[]),'monitor.py','exec'),
                     {'__name__':'__main__','os':env,'sys':cli,'drone_ci_status':narrow,'report':full,'len':len})
            self.assertEqual(exc.exception.code,code)
            narrow.assert_called_once_with()
            full.assert_not_called()
