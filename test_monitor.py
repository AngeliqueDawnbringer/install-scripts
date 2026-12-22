import contextlib,io,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import monitor as m

class Evidence(unittest.TestCase):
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
