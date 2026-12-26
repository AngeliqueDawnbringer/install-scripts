"""Retired legacy activation: offline negative regression fixtures."""
import json,pathlib,runpy,tempfile,time,types,unittest
from unittest.mock import patch,Mock
HERE=pathlib.Path(__file__).parent
G=runpy.run_path(str(HERE/'site.py'))['github_prepare_tick'].__globals__

class AutoGitHubPrepare(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=pathlib.Path(self.temp.name);self.dev=self.root/'dev';self.dev.mkdir();self.state=self.root/'api';self.state.mkdir();self.base=self.state/'drone-standby';self.base.mkdir()
        (self.dev/'drone-permanent-v3.done').touch();(self.dev/'api').touch();(self.dev/'release-window').write_text('1798250217');(self.dev/'dev.py').write_bytes((HERE/'site.py').read_bytes())
        (self.base/'active').write_text('a'*64);self.orders=self.base/'orders'/('A'*64);self.orders.mkdir(parents=True)
        for k in ('node','site'):(self.orders/('last-'+k)).write_text(json.dumps({'seen':int(time.time())}))
        self.run=Mock(side_effect=self.apply);self.override=dict(DEV=self.dev,active=lambda:True,window_deadline=lambda:'1798250217',drone_recovery_status=lambda *a:'permanent_verified',read=lambda *a:'true')
    def apply(self,args,**kw):
        self.assertEqual(args,['docker','exec','-i','dawn-drone-standby','python3','trigger_prepare.py','prepare']);self.assertEqual(kw['input'],'YES\n')
        (self.orders/'policy').write_text(json.dumps(dict(revision=1,expires=int(time.time())+3599,roles=['github'],apps={},firewall='',migration='')))
        return types.SimpleNamespace(returncode=0)
    def call(self):
        with patch.dict(G,self.override),patch.object(G['sp'],'run',self.run):G['github_prepare_tick'](self.state,self.root/'conf')
    def test_exact_old_preparation_remains_retired(self):
        self.call();self.call();self.run.assert_not_called();self.assertFalse((self.dev/'drone1-github-image-prep-v1.done').exists())
    def test_wrong_receipt(self):
        self.override['drone_recovery_status']=lambda *a:'permanent_unconfirmed';self.call();self.run.assert_not_called()
    def test_no_optin(self):
        (self.dev/'release-window').write_text('0');self.call();self.run.assert_not_called()
    def test_not_fresh(self):
        (self.orders/'last-site').write_text(json.dumps({'seen':1}));self.call();self.run.assert_not_called()
    def test_prior_revocation_not_overwritten(self):
        (self.orders/'policy').write_text(json.dumps(dict(revision=1,expires=0,roles=[],apps={},firewall='',migration='')));self.call();self.run.assert_not_called();self.assertFalse((self.dev/'drone1-github-image-prep-v1.held').exists())
    def test_hold(self):
        (self.orders/'hold').touch();self.call();self.run.assert_not_called()
    def test_failed_attempt_not_retried(self):
        self.run.side_effect=lambda *a,**kw:types.SimpleNamespace(returncode=1);self.call();self.call();self.run.assert_not_called();self.assertFalse((self.dev/'drone1-github-image-prep-v1.done').exists());self.assertFalse((self.dev/'drone1-github-image-prep-v1.attempt').exists())
    def test_worker_not_broker(self):
        (self.dev/'worker').touch();self.call();self.run.assert_not_called()

if __name__=='__main__':unittest.main()
