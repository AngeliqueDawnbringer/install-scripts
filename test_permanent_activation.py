"""Retired legacy activation: offline negative regression fixtures."""
import hashlib, json, pathlib, runpy, subprocess, tempfile, types, unittest
from unittest.mock import patch, Mock

HERE=pathlib.Path(__file__).parent
G=runpy.run_path(str(HERE/'site.py'))['permanent_drone_tick'].__globals__
SOURCE='faad57c278f20ec43b6c4d97c82221dac96d14a28d14c90cc769ebd6e5f72431'

class AutoPermanent(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        d=pathlib.Path(self.temp.name);self.dev=d/'dawn-dev';self.dev.mkdir()
        self.api=d/'dawn-api';self.api.mkdir()
        (self.dev/'api').touch()
        (self.dev/'release-window').write_text('1798250217')
        (self.dev/'api-active').write_text(SOURCE)
        (self.dev/'dev.py').write_bytes((HERE/'site.py').read_bytes())
        self.calls=[]
        self.data=b'fixture private pinned helper'
        self.mon=b'fixture monitor'
        self.filehash=hashlib.sha256(self.data).hexdigest()
        self.fake_run=Mock()
        self.fake_sp=types.SimpleNamespace(SubprocessError=__import__('subprocess').SubprocessError,
                         check_output=Mock(return_value=self.data),run=Mock(side_effect=self.apply))
        self.override=dict(DEV=self.dev,API=self.api,PATCH_PATH=d/'dawn-patch/patch.py',active=lambda:True,
          window_deadline=lambda:'1798250217',drone_recovery_status=lambda *a:'recovery_verified',
          GITHUB_PREP_FILES={'activate-permanent.sh':self.filehash},GITHUB_PREP_MONITOR_SHA=hashlib.sha256(self.mon).hexdigest(),
          release_fetch=lambda *a:self.mon,run=self.fake_run,read=lambda *a:G['GITHUB_PREP_REV'],sp=self.fake_sp)
    def apply(self,args,**kw):
        self.calls.append(args)
        self.assertEqual(args[2],'--approve-permanent')
        (self.dev/'drone-permanent-v3.done').write_text('{}')
        return types.SimpleNamespace(returncode=0,stderr='')
    def call(self):
        with patch.dict(G,self.override):G['permanent_drone_tick']()
    def test_exact_old_permanent_activation_remains_retired(self):
        self.call();self.call();self.assertFalse(self.calls);self.fake_run.assert_not_called();self.fake_sp.check_output.assert_not_called()
    def test_not_opted_in(self):
        (self.dev/'release-window').unlink();self.call();self.assertFalse(self.calls)
    def test_no_replay_after_attempt(self):
        (self.dev/'drone-permanent-v3.attempt').touch();self.call();self.assertFalse(self.calls)
    def test_wrong_active_revision(self):
        (self.dev/'api-active').write_text('0'*64);self.call();self.assertFalse(self.calls)
    def test_recovery_unconfirmed(self):
        self.override['drone_recovery_status']=lambda *a:'recovery_unconfirmed'
        self.call();self.assertFalse(self.calls)
    def test_wrong_package_holds(self):
        self.fake_sp.check_output.return_value=b'wrong'
        self.call();self.assertFalse(self.calls);self.assertFalse((self.dev/'drone-permanent-v3.auto-held').exists())
    def test_clone_failure_does_not_consume_attempt(self):
        self.fake_run.side_effect=subprocess.CalledProcessError(1,['git'])
        self.call();self.assertFalse(self.calls);self.assertFalse((self.dev/'drone-permanent-v3.auto-held').exists())
        self.fake_run.side_effect=None
        self.call();self.assertFalse(self.calls);self.fake_run.assert_not_called()
    def test_busy_retries_without_hold(self):
        self.fake_sp.run.side_effect=lambda *a,**k:types.SimpleNamespace(returncode=1,stderr='Permanent fleet activation held: Deployment agent busy; try when idle')
        self.call();self.assertFalse((self.dev/'drone-permanent-v3.auto-held').exists())
        self.fake_sp.run.side_effect=self.apply
        self.call();self.assertFalse(self.calls);self.fake_run.assert_not_called()
