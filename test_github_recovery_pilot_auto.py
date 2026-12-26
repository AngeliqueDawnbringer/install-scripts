"""Retired legacy activation: offline negative regression fixtures."""
import hashlib,pathlib,runpy,subprocess,tempfile,types,unittest
from unittest.mock import patch,Mock
HERE=pathlib.Path(__file__).parent
G=runpy.run_path(str(HERE/'site.py'))['github_reviewed_successor'].__globals__
class AutoRecoveryPilot(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        d=pathlib.Path(self.temp.name);self.dev=d/'dev';self.dev.mkdir();self.api=d/'api';self.api.mkdir();(self.dev/'api').touch();(self.dev/'release-window').write_text('1798250217');(self.dev/'api-active').write_text('faad57c278f20ec43b6c4d97c82221dac96d14a28d14c90cc769ebd6e5f72431');(self.dev/'dev.py').write_bytes((HERE/'site.py').read_bytes())
        self.calls=[];self.data=b'reviewed recovery fixture';self.fake_run=Mock();self.fake_sp=types.SimpleNamespace(SubprocessError=subprocess.SubprocessError,check_output=Mock(return_value=self.data),run=Mock(side_effect=self.apply));self.override=dict(DEV=self.dev,API=self.api,PATCH_PATH=d/'dawn-patch/patch.py',active=lambda:True,window_deadline=lambda:'1798250217',drone_recovery_status=lambda *a:'permanent_verified',GITHUB_PILOT_FILES={'recover-github-admin.sh':hashlib.sha256(self.data).hexdigest()},run=self.fake_run,read=lambda *a:G['GITHUB_PILOT_REV'],sp=self.fake_sp)
    def apply(self,args,**kw):
        self.calls.append(args);self.assertEqual(args[2],'--approve-github-admin-recovery');(self.dev/'github-admin-v1.recovery.done').write_text('{}');return types.SimpleNamespace(returncode=0,stderr='')
    def call(self):
        with patch.dict(G,self.override):G['github_admin_recovery_tick']()
    def prior(self):
        (self.dev/'github-admin-v1.attempt').touch(); (self.dev/'github-admin-backup.SsjJtP').mkdir();(self.dev/'github-admin-backup.SsjJtP/api.next').touch()
    def test_recovery_requires_final_phase_evidence(self):
        (self.dev/'github-admin-v1.attempt').touch();self.call();self.assertFalse(self.calls)
    def test_exact_old_recovery_remains_retired(self):
        self.prior();self.call();self.call();self.assertFalse(self.calls);self.assertTrue((self.dev/'github-admin-v1.attempt').exists());self.assertFalse((self.dev/'github-admin-v1.recovery.done').exists());self.fake_run.assert_not_called()
    def test_pilot_waits_without_verified_app(self):
        self.prior();(self.dev/'github-admin-v1.recovery.done').touch();(self.dev/'drone1-github-image-prep-v1.done').touch()
        with patch.dict(G,self.override):G['github_pilot_tick']()
        self.assertFalse(self.calls)
    def test_recovery_payload_hash_failure_held(self):
        self.prior();self.fake_sp.check_output.return_value=b'wrong';self.call();self.assertFalse(self.calls);self.assertFalse((self.dev/'github-admin-v1.recovery.auto-held').exists())
if __name__=='__main__':unittest.main()
