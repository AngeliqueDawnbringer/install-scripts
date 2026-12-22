import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch,Mock
import patch as p

A='sha256:'+'1'*64
B='sha256:'+'2'*64

class Patches(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.cfg=self.root/'compose.yaml'
        self.cfg.touch()
        self.old=dict.fromkeys(p.GROUPS['web'],A)
        self.new=dict.fromkeys(self.old,B)
        for key,value in dict(ROOT=self.root,dc=Mock(return_value=''),current=Mock(return_value=self.old),health=Mock(),docker=Mock(return_value='/'),
                              build=Mock(return_value=B),apply=Mock()).items():
            pair=patch.object(p,key,value)
            pair.start()
            self.addCleanup(pair.stop)
        disk=patch('shutil.disk_usage',return_value=Mock(total=20*1024**3,free=10*1024**3))
        self.disk=disk.start()
        self.addCleanup(disk.stop)

    def test_build_only(self):
        p.patch('web',self.cfg,False)
        self.assertEqual(p.build.call_count,3)
        p.apply.assert_not_called()
        self.assertFalse((self.root/'web.pending').exists())

    def test_unchanged(self):
        p.build.return_value=A
        p.patch('web',self.cfg,True)
        p.apply.assert_not_called()

    def test_recover(self):
        p.apply.side_effect=[RuntimeError('candidate unhealthy'),None]
        with self.assertRaises(RuntimeError):p.patch('web',self.cfg,True)
        self.assertEqual([x.args[2] for x in p.apply.call_args_list],[self.new,self.old])
        self.assertFalse((self.root/'web.pending').exists())

    def test_interrupted(self):
        p.apply.side_effect=RuntimeError('unavailable')
        with self.assertRaises(RuntimeError):p.patch('web',self.cfg,True)
        self.assertTrue((self.root/'web.pending').exists())
        p.apply.side_effect=None
        p.patch('web',self.cfg,True)
        self.assertEqual(p.apply.call_args.args[2],self.old)
        self.assertFalse((self.root/'web.pending').exists())

    def test_newer_release_blocks_recovery(self):
        p.apply.side_effect=RuntimeError('candidate unhealthy')
        p.dc.return_value='active'
        p.docker.side_effect=lambda *a: '/' if a[0]=='info' else 'sha256:'+'3'*64
        with self.assertRaisesRegex(RuntimeError,'another deployment'):p.patch('web',self.cfg,True)
        self.assertEqual(p.apply.call_count,1)
        self.assertTrue((self.root/'web.pending').exists())

    def test_success(self):
        p.patch('web',self.cfg,True)
        self.assertEqual(json.loads((self.root/'web.last').read_text())['new'],self.new)
        p.apply.assert_called_once_with('web',self.cfg,self.new,list(self.old))

    def test_race(self):
        p.current.side_effect=[self.old,self.new]
        with self.assertRaises(RuntimeError):p.patch('web',self.cfg,True)
        p.apply.assert_not_called()

    def test_low_disk(self):
        self.disk.return_value.free=0
        with self.assertRaises(RuntimeError):p.patch('web',self.cfg,True)
        p.build.assert_not_called()

    def test_disk_drops_during_build(self):
        plenty=self.disk.return_value
        low=Mock(total=20*1024**3,free=2*1024**3)
        self.disk.side_effect=[plenty,low]
        with self.assertRaisesRegex(RuntimeError,'Insufficient'):
            p.patch('web',self.cfg,True)
        self.assertEqual(p.build.call_count,1)
        p.apply.assert_not_called()
        self.assertFalse((self.root/'web.pending').exists())

    def test_disk_drops_before_switch(self):
        plenty=self.disk.return_value
        self.disk.side_effect=[plenty]*4+[Mock(total=100*1024**3,free=8*1024**3)]
        with self.assertRaisesRegex(RuntimeError,'Insufficient'):
            p.patch('web',self.cfg,True)
        self.assertEqual(p.build.call_count,3)
        p.apply.assert_not_called()

    def test_runtime_guard(self):
        base=['debian 12','8.4.3','old','files']
        for ix,value in [(0,'debian 13'),(1,'8.5.0'),(1,'8.4.2'),(3,'different')]:
            new=base.copy()
            new[ix]=value
            with self.assertRaises(RuntimeError):p.validate('website',base,new)
        self.assertTrue(p.validate('website',base,['debian 12','8.4.4','new','files']))
        self.assertFalse(p.validate('website',base,base))

    def test_alpine_patch_series(self):
        old=['alpine 3.23.3','nginx version: nginx/1.28.0','packages']
        self.assertTrue(p.validate('cache',old,['alpine 3.23.8',*old[1:]]))
        for bad in ['alpine 3.23.2','alpine 3.24.0','alpine 4.0.0','debian 13']:
            with self.assertRaises(RuntimeError):p.validate('cache',old,[bad,*old[1:]])

    def test_scope(self):
        self.assertEqual({s for services in p.GROUPS.values() for s in services},
                         {'website','cache','publisher','broker','observer','public','mail'})
        for k in p.BASE:
            self.assertNotIn('latest',p.runtime(k))
            if k!='cache':
                self.assertIn('COPY --from=deployed',p.overlay(k))
                self.assertNotIn('secrets',p.overlay(k))
        self.assertNotIn('dawn-dev',p.TIMER+p.SERVICE)
        self.assertNotIn('reboot',p.TIMER+p.SERVICE)

if __name__=='__main__':unittest.main()
