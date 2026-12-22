import contextlib
import io
import unittest
from unittest.mock import patch, Mock
import archive_health as h

class ArchiveHealth(unittest.TestCase):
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

    @patch.object(h.http.client,'HTTPConnection')
    def test_probe_classification(self, factory):
        conn=factory.return_value
        response=conn.getresponse.return_value
        for code,cache,body,expected in [(200,'HIT',b'',None),(503,'unknown private',b'Site temporarily unavailable.','application format'),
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
    def test_report(self,probe,container):
        probe.side_effect=[{'status':200}]*3+[{'status':503}]
        out=io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(h.report(),2)
        self.assertIn('show-all feed',out.getvalue())
        self.assertEqual(probe.call_count,4)
        self.assertEqual(container.call_count,2)

if __name__=='__main__':unittest.main()
