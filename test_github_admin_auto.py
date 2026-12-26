"""Retired legacy activation: offline negative regression fixtures."""
import hashlib,pathlib,runpy,subprocess,tempfile,types,unittest
from unittest.mock import patch,Mock
HERE=pathlib.Path(__file__).parent
G=runpy.run_path(str(HERE/'site.py'))['github_admin_tick'].__globals__
SOURCE='faad57c278f20ec43b6c4d97c82221dac96d14a28d14c90cc769ebd6e5f72431'
class AutoGitHubAdmin(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        d=pathlib.Path(self.temp.name);self.dev=d/'dev';self.dev.mkdir();self.api=d/'api';self.api.mkdir()
        for f in ('api','drone-permanent-v3.done'):(self.dev/f).touch()
        (self.dev/'release-window').write_text('1798250217');(self.dev/'api-active').write_text(SOURCE);(self.dev/'dev.py').write_bytes((HERE/'site.py').read_bytes())
        self.data=b'fixture private reviewed admin-only helper';self.calls=[];self.fake_run=Mock();self.fake_sp=types.SimpleNamespace(SubprocessError=subprocess.SubprocessError,check_output=Mock(return_value=self.data),run=Mock(side_effect=self.apply))
        self.override=dict(DEV=self.dev,API=self.api,PATCH_PATH=d/'dawn-patch/patch.py',active=lambda:True,window_deadline=lambda:'1798250217',drone_recovery_status=lambda *a:'permanent_verified',GITHUB_ADMIN_FILES={'activate-github-admin.sh':hashlib.sha256(self.data).hexdigest()},run=self.fake_run,read=lambda *a:G['GITHUB_ADMIN_REV'],sp=self.fake_sp)
    def apply(self,args,**kw):
        self.calls.append(args);self.assertEqual(args[2],'--approve-github-admin');(self.dev/'github-admin-v1.done').write_text('{}');return types.SimpleNamespace(returncode=0,stderr='')
    def call(self):
        with patch.dict(G,self.override):G['github_admin_tick']()
    def test_retired_even_with_exact_markers(self):self.call();self.call();self.assertFalse(self.calls);self.fake_run.assert_not_called();self.fake_sp.check_output.assert_not_called()
    def test_no_permanent_receipt(self):(self.dev/'drone-permanent-v3.done').unlink();self.call();self.assertFalse(self.calls)
    def test_wrong_predecessor(self):(self.dev/'api-active').write_text('0'*64);self.call();self.assertFalse(self.calls)
    def test_unconfirmed_standby(self):self.override['drone_recovery_status']=lambda *a:'permanent_unconfirmed';self.call();self.assertFalse(self.calls)
    def test_wrong_hash_held(self):self.fake_sp.check_output.return_value=b'wrong';self.call();self.call();self.assertFalse(self.calls);self.assertFalse((self.dev/'github-admin-v1.auto-held').exists())
    def test_network_retry_does_not_consume_attempt(self):
        self.fake_run.side_effect=subprocess.CalledProcessError(1,['git']);self.call();self.assertFalse(self.calls);self.assertFalse((self.dev/'github-admin-v1.auto-held').exists());self.fake_run.side_effect=None;self.call();self.assertFalse(self.calls);self.fake_run.assert_not_called()
    def test_no_replay_after_attempt(self):(self.dev/'github-admin-v1.attempt').touch();self.call();self.assertFalse(self.calls)
    def test_unchanged_deadline(self):(self.dev/'release-window').write_text('1798250220');self.call();self.assertFalse(self.calls)
class RetiredActivationBoundary(unittest.TestCase):
    def test_direct_legacy_entrypoints_never_touch_state(self):
        names=('github_prepare_tick','github_admin_tick','github_admin_recovery_tick',
               'github_admin_form_tick','github_pilot_tick','permanent_drone_tick')
        guard=Mock(side_effect=AssertionError('legacy state access'))
        with patch.dict(G,{k:guard for k in ('read','write','run','release_fetch','active','drone_recovery_status')}), patch('builtins.open',guard):
            for name in names:
                self.assertEqual(G[name](),'retired')
            self.assertEqual(G['github_reviewed_successor']('old',(),None,None,None),'retired')
            self.assertEqual(G['migration_tick'](G['DRONE_REQUEST']),'retired')
        guard.assert_not_called()

    def test_normal_api_poll_never_dispatches_legacy_activation(self):
        from unittest.mock import mock_open
        events=[]
        normal=('api_release','mx_tick','policy_tick','draft_tick','migration_tick','check_window_update')
        legacy=('github_prepare_tick','github_admin_tick','github_admin_recovery_tick',
                'github_admin_form_tick','github_pilot_tick','permanent_drone_tick')
        overrides={k:Mock(side_effect=lambda *a,k=k:events.append((k,a))) for k in normal}
        overrides.update({k:Mock(side_effect=AssertionError('old activation invoked')) for k in legacy})
        overrides['_blue_API_SOURCE_REVIEW_AUTHORIZED']=False
        with patch.dict(G,overrides), patch('builtins.open',mock_open()), patch.object(G['fcntl'],'flock'):
            G['api_poll']()
        self.assertEqual(events,[(k,()) for k in normal])
        for k in legacy:overrides[k].assert_not_called()

if __name__=='__main__':unittest.main()
