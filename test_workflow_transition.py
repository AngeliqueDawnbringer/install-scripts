"""Offline regression: exact checkout-v7 workflow must not pass the December agent gate.

Run explicitly on the existing reviewed installer source. This is not a replacement
positive fixture for the automatic updater and does not change the pinned workflow.
"""
import hashlib
import json
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import Mock,patch

ROOT=Path(__file__).parent
ORIGINAL='62a578d546e4f317c3afc9ea76fa3a99ee209955e22fb077236105e70af3cc24'
V7='1663caf0bf8b9a014e85a25cca855007cef3f2118dfc739f768ba422f80e224d'
FIXTURE=ROOT/'tests/fixtures/dawn-checkout-v7-dec24.yml.txt'

def sha(data):
    return hashlib.sha256(data).hexdigest()


class WorkflowTransition(unittest.TestCase):
    def setUp(self):
        ns=runpy.run_path(str(ROOT/'site.py'))
        self.g=ns['window_update'].__globals__
        self.old=(ROOT/'site.py').read_bytes()
        self.candidate=self.old+b'\n# synthetic successor, not executable in this test\n'
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.d=Path(self.tmp.name)
        self.cutoff=str(self.g['WINDOW_END'])
        for name in ('until','release-window'):(self.d/name).write_text(self.cutoff)
        (self.d/'dev.py').write_bytes(self.old)
        self.runinfo=dict(status='completed',conclusion='success',event='push',workflow_id=462593177,
                          path='.github/workflows/dawn.yml',actor=dict(id=7858578),repository=dict(id=1505700211),
                          head_repository=dict(id=1505700211),head_branch='main',head_sha='a'*64,run_number=166)
        self.files={'agent-release.json':json.dumps({'from':sha(self.old),'to':sha(self.candidate),'until':int(self.cutoff)}).encode(),
                    'dawn.yml':FIXTURE.read_bytes(),'site.py':self.candidate,'SHA256SUMS':(sha(self.candidate)+'  site.py\n').encode()}
        self.fetch=Mock(side_effect=lambda url:json.dumps({'workflow_runs':[self.runinfo]}).encode()
                        if 'api.github.com' in url else self.files[url.split('/')[-1]])
        self.run=Mock(side_effect=AssertionError('activation forbidden'))
        for ctx in (patch.dict(self.g,DEV=self.d,PATCH_PATH=self.d/'unused',release_fetch=self.fetch,run=self.run),
                    patch('time.time',return_value=int(self.cutoff)-100)):
            ctx.start();self.addCleanup(ctx.stop)

    def test_exact_new_workflow_refused_before_candidate_fetch(self):
        self.assertEqual(self.g['WORKFLOW_HASH'],ORIGINAL)
        self.assertEqual(sha((ROOT/'.github/workflows/dawn.yml').read_bytes()),ORIGINAL)
        self.assertEqual(sha(self.files['dawn.yml']),V7)
        with self.assertRaisesRegex(RuntimeError,'Workflow changed'):
            self.g['window_update']()
        self.run.assert_not_called()
        requested=[c.args[0] for c in self.fetch.call_args_list]
        self.assertFalse(any(url.endswith('/site.py') or url.endswith('/SHA256SUMS') for url in requested))
        self.assertEqual((self.d/'dev.py').read_bytes(),self.old)
        self.assertEqual((self.d/'until').read_text(),self.cutoff)
        self.assertEqual((self.d/'release-window').read_text(),self.cutoff)
        self.assertFalse((self.d/'release-number').exists())

    def test_cutoff_prevents_attempt_even_with_workflow(self):
        with patch('time.time',return_value=int(self.cutoff)):
            self.g['window_update']()
        self.fetch.assert_not_called()
        self.run.assert_not_called()
        self.assertEqual((self.d/'until').read_text(),self.cutoff)

    def test_already_installed_manifest_does_not_authorize_next_successor(self):
        # A current installed release with the same target hash may return early.
        # That is not acceptance of the changed workflow for a new successor.
        self.files['agent-release.json']=json.dumps({'from':'b'*64,'to':sha(self.old),'until':int(self.cutoff)}).encode()
        self.g['window_update']()
        self.run.assert_not_called()
        self.assertFalse((self.d/'release-number').exists())
        self.fetch.reset_mock()
        self.files['agent-release.json']=json.dumps({'from':sha(self.old),'to':sha(self.candidate),'until':int(self.cutoff)}).encode()
        with self.assertRaisesRegex(RuntimeError,'Workflow changed'):
            self.g['window_update']()
        self.run.assert_not_called()

if __name__=='__main__':
    unittest.main()
