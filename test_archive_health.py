import contextlib
import io
import unittest
from unittest.mock import patch, Mock
import archive_health as h

class ArchiveHealth(unittest.TestCase):
    @patch.object(h,'run')
    def test_only_exact_deployment_markers_are_visible(self,run):
        import json
        rev='b'*40
        def event(message,stamp='1767225600000000'):
            return json.dumps(dict(MESSAGE=message,__REALTIME_TIMESTAMP=stamp))
        run.return_value='\n'.join([
            event('Building staging website '+rev),event('Restoring prior website '+rev),
            event('Staging checks passed '+rev),event('Staging checks passed '+rev+' private'),
            event('Building staging website '+rev,'private'),event('Staging checks passed '+'a'*64),
            event(['private']),event('private'),json.dumps(['private']),'not JSON'])
        data=h.deployment_events()
        self.assertEqual([x['event'] for x in data],['build started','rollback requested','checks passed'])
        self.assertTrue(all(x['utc']=='2026-01-01T00:00:00Z' and x['revision']==rev for x in data))
        self.assertNotIn('private',str(data))
        args=run.call_args.args
        self.assertIn('_SYSTEMD_UNIT=dawn-dev@site.service',args)
        self.assertIn('--since=-1h',args)
        self.assertIn('--lines=32',args)
        run.return_value=None
        self.assertIsNone(h.deployment_events())
        run.return_value=''
        self.assertEqual(h.deployment_events(),[])

    def test_log_labels_only(self):
        raw = ('[php:error] Dawnbringer archive feed failed: PDOException at content.php:95 SECRET\n'
               'Dawnbringer rendering failed: JsonException at index.php:22\n'
               'Dawnbringer homepage feed failed: RuntimeException at content.php:3\n'
               'upstream timed out, request: "GET /?q=private"\n'
               'upstream prematurely closed connection\n'
               'unrelated secret')
        counts=h.classify_logs(raw)
        self.assertEqual(counts, {'application database errors':1,'application JSON errors':1,
                                 'application other errors':1,'upstream timeout':1,'upstream closed':1})
        self.assertEqual(h.classify_logs('upstream timed out\n'+'ignored\n'*501),{})
        self.assertNotIn('private',str(counts))

    @patch.object(h,'run')
    def test_container_evidence(self,run):
        cid='a'*64
        run.side_effect=[cid+'\n','false 3\n','upstream timed out private\n',cid+'\n']
        self.assertEqual(h.container_evidence('cache'),{'state':'sampled','restarts':3,
                         'oom_killed':False,'signals':{'upstream timeout':1}})
        self.assertEqual(run.call_args_list[2].args,('docker','logs','--since','1h','--tail','500',cid))
        run.side_effect=[cid,'true 4',None,'b'*64]
        self.assertIn('changed',h.container_evidence('website')['state'])
        run.side_effect=[cid,'malformed',None,cid]
        self.assertIsNone(h.container_evidence('website')['signals'])
        run.side_effect=[cid+'\n'+'b'*64]
        self.assertIn('UNKNOWN',h.container_evidence('cache')['state'])

    def test_incomplete_success_responses(self):
        import json
        archive,latest,page,all_posts=[path for label,path in h.ROUTES]
        html=b'Article archive /api/articles/page/1?size=all</html>'
        self.assertIsNone(h.response_failure(archive,html))
        self.assertTrue(h.response_failure(archive,html[:-2]))
        cards=[dict(url=f'/blog/{i}/sample/') for i in range(1,52)]
        def body(rows,total=51):
            return json.dumps(dict(items=[dict(cards=rows,total=total)])).encode()
        def home(rows, later=(), more=None):
            return json.dumps(dict(items=[dict(cards=rows, additional=list(later),
              more=(len(rows)+len(later)>3) if more is None else more)])).encode()
        self.assertIsNone(h.response_failure(page,body(cards[:50])))
        self.assertIsNone(h.response_failure(all_posts,body(cards)))
        for count in range(1,10):
            self.assertIsNone(h.response_failure(latest,home(cards[:min(5,count)],cards[5:count])))
        for path,raw in [(page,body(cards)),(page,body(cards[:49])),(all_posts,body(cards[:50])),
                         (all_posts,body(cards[:1],True)),(latest,home(cards[:1]*2)),
                         (latest,home([None])),(latest,home([])),(latest,b'{}'),(latest,b'[]'),
                         (latest,b'private'),(latest,b'\xff'),(latest,b'{"items":[null]}'),
                         (latest,home(cards[:6])),(latest,home(cards[:5],cards[5:10])),
                         (latest,home(cards[:4],cards[4:5])),(latest,home(cards[:5],cards[:1])),
                         (latest,home(cards[:5],more=False)),(latest,home(cards[:1],more=True)),
                         (latest,home(cards[:5],more=1)),(latest,body(cards[:5])),
                         (page,b'{"items":[{"cards":[{"url":"/blog/14/linux/"}],"total":1,"total":1}]}'),
                         (page,b'{"items":[{"cards":[{"url":"/blog/14/linux/","url":"/blog/15/linux/"}],"total":1}]}'),
                         (page,b'{"items":[{"cards":[{"url":"/blog/14/linux/","x":NaN}],"total":1}]}'),
                         (page,b'{"items":[{"cards":[{"url":"/blog/14/linux/","x":1e309}],"total":1}]}')]:
            with self.subTest(path=path,raw=raw[:80]):
                reason=h.response_failure(path,raw)
                self.assertTrue(reason)
                self.assertNotIn('private',reason)
        with self.assertRaises(ValueError):
            h.response_failure('https://example.test',b'{}')

    @patch.object(h.http.client,'HTTPConnection')
    def test_probe_classification(self, factory):
        conn=factory.return_value
        response=conn.getresponse.return_value
        for code,cache,body,expected in [
                (200,'MISS',b'{"items":[{"cards":[{"url":"/blog/14/linux/"}],"total":1}]}',None),
                (200,'HIT',b'','invalid feed JSON'),(503,'unknown private',b'Site temporarily unavailable.','application format'),
                                         (503,'BYPASS',b'password=private','other response')]:
            response.status=code;response.getheader.return_value=cache;response.read.return_value=body
            result=h.probe('/api/articles/page/1?size=all')
            self.assertEqual(result['status'],code)
            self.assertEqual(result.get('failure'),expected)
            self.assertNotIn('private',str(result))
        factory.assert_called_with('127.0.0.1',18081,timeout=5)
        conn.request.assert_called_with('GET','/api/articles/page/1?size=all',headers={'Host':'new.dawnbringer.net',
                                         'User-Agent':'Dawnbringer-archive-health/1'})
        conn.request.side_effect=TimeoutError('secret')
        self.assertEqual(h.probe('/blog/?size=all')['failure'],'connection or timeout')
        conn.close.assert_called()
        with self.assertRaises(ValueError):h.probe('https://example.org')

    @patch.object(h,'container_evidence',return_value={'state':'UNKNOWN'})
    @patch.object(h,'probe')
    @patch.object(h,'deployment_events',return_value=[])
    def test_report(self,events,probe,container):
        probe.side_effect=[{'status':200}]*3+[{'status':503}]
        out=io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(h.report(),2)
        self.assertIn('show-all feed',out.getvalue())
        self.assertEqual(probe.call_count,4)
        self.assertEqual(container.call_count,2)


class FixtureAllocatorTransport(unittest.TestCase):
    def test_exact_offline_disposable_socket_transport(self):
        import pathlib, subprocess, sys
        script = pathlib.Path(__file__).resolve().parent / 'fixture-allocator' / 'test_transport_native.py'
        result = subprocess.run([sys.executable, '-I', '-B', str(script)], stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, timeout=60, check=False)
        self.assertEqual(result.returncode, 0, 'disposable AF_UNIX transport failed')
        self.assertIn(b'Ran 6 tests', result.stdout)
        self.assertIn(b'OK', result.stdout)

class FixtureCommissionSource(unittest.TestCase):
    def test_exact_embedded_package_and_state_machine(self):
        import pathlib, subprocess, sys
        script = pathlib.Path(__file__).resolve().parent / 'fixture-allocator' / 'commission' / 'test_package.py'
        result = subprocess.run([sys.executable, '-I', '-B', str(script)], stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, timeout=60, check=False)
        self.assertEqual(result.returncode, 0, 'commission source/package regression failed')
        self.assertIn(b'Ran 2 tests', result.stdout)
        self.assertIn(b'OK', result.stdout)

if __name__=='__main__':unittest.main()
