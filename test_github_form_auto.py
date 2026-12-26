"""Retired legacy activation: offline negative regression fixtures."""
import hashlib,pathlib,runpy,subprocess,tempfile,types,unittest
from unittest.mock import patch,Mock
HERE=pathlib.Path(__file__).parent
G=runpy.run_path(str(HERE/'site.py'))['github_reviewed_successor'].__globals__
class AutoGitHubForm(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);d=pathlib.Path(self.temp.name);self.dev=d/'dev';self.dev.mkdir();self.api=d/'api';self.api.mkdir();(self.dev/'api').touch();(self.dev/'release-window').write_text('1798250217');(self.dev/'api-active').write_text('faad57c278f20ec43b6c4d97c82221dac96d14a28d14c90cc769ebd6e5f72431');(self.dev/'dev.py').write_bytes((HERE/'site.py').read_bytes())
  self.calls=[];self.data=b'reviewed form fixture';self.fake_run=Mock();self.fake_sp=types.SimpleNamespace(SubprocessError=subprocess.SubprocessError,check_output=Mock(return_value=self.data),run=Mock(side_effect=self.apply));self.override=dict(DEV=self.dev,API=self.api,PATCH_PATH=d/'dawn-patch/patch.py',active=lambda:True,window_deadline=lambda:'1798250217',drone_recovery_status=lambda *a:'permanent_verified',GITHUB_FORM_FILES={'activate-github-admin-form-v2.sh':hashlib.sha256(self.data).hexdigest()},run=self.fake_run,read=lambda *a:G['GITHUB_FORM_REV'],sp=self.fake_sp)
 def apply(self,args,**kw):
  self.calls.append(args);self.assertEqual(args[2],'--approve-github-admin-form-v2');(self.dev/'github-admin-form-v2.done').write_text('{}');return types.SimpleNamespace(returncode=0,stderr='')
 def call(self):
  with patch.dict(G,self.override):G['github_admin_form_tick']()
 def test_no_recovery_no_fix(self):self.call();self.assertFalse(self.calls)
 def test_exact_old_fix_remains_retired(self):
  (self.dev/'github-admin-v1.recovery.done').touch();self.call();self.call();self.assertFalse(self.calls);self.fake_run.assert_not_called();self.fake_sp.check_output.assert_not_called()
 def test_wrong_hash_held(self):
  (self.dev/'github-admin-v1.recovery.done').touch();self.fake_sp.check_output.return_value=b'wrong';self.call();self.assertFalse(self.calls);self.assertFalse((self.dev/'github-admin-form-v2.auto-held').exists())
 def test_pilot_waits_for_form_correction(self):
  (self.dev/'github-admin-v1.recovery.done').touch();(self.dev/'drone1-github-image-prep-v1.done').touch()
  with patch.dict(G,self.override):G['github_pilot_tick']()
  self.assertFalse(self.calls)
if __name__=='__main__':unittest.main()
