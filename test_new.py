"""Isolated staging checks without changing the host."""
import os, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import new
from test_edge_installer import EdgeLauncher  # register public Edge launcher in existing offline suite
from test_edge_shell import EdgeShell

class Staging(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for key in ['BASE','SITE','LIVE','WEB']:
            old = getattr(new,key)
            self.addCleanup(setattr,new,key,old)
            setattr(new,key,self.root/key)
        self.cfg = """# configuration file /etc/nginx/nginx.conf:
include /etc/nginx/sites-enabled/*;
server { listen 80; listen 443 ssl; listen [::]:80; listen [::]:443 ssl; }
"""
    def config(self):
        return self.cfg + '# configuration file '+str(new.SITE)+':\n'+new.SITE.read_text()
    def test_existing(self):
        with self.assertRaises(RuntimeError):
            new.inspect(self.cfg+'server_name new.dawnbringer.net;')
        new.SITE.write_text('unmanaged')
        with self.assertRaises(RuntimeError): new.inspect(self.cfg)
    def test_public(self):
        with patch.object(new,'config',self.config),patch.object(new,'run') as command:
            new.activate(new.render(True,True),True)
            command.assert_called_once_with('systemctl','reload','nginx')
            site=new.SITE.read_text()
            for item in ['noindex','127.0.0.1:18081','listen [::]:443 ssl','limit_except GET']: self.assertIn(item,site)
            for item in ['auth_basic','publisher','server_name dawnbringer.net;']: self.assertNotIn(item,site)
    def test_default_guard(self):
        self.cfg=self.cfg.replace('listen [::]:443 ssl;','')
        with patch.object(new,'config',self.config),patch.object(new,'run') as run:
            with self.assertRaises(RuntimeError): new.activate(new.render(True,True),True)
            run.assert_not_called()
    def test_rollback(self):
        new.LIVE.mkdir()
        (new.LIVE/'fullchain.pem').touch()
        new.SITE.write_text(new.MARK+'previous')
        def check():
            if 'previous' in new.SITE.read_text(): return self.cfg
            return self.config()
        with patch.dict(os.environ), patch.object(os,'geteuid',return_value=0), patch.object(os,'umask'),patch('builtins.open',return_value=(self.root/'lock').open('w')) as lock,patch.object(new,'checkout'),patch.object(new,'prepare'),patch.object(new,'config',check),patch.object(new,'run'),patch.object(new,'read',side_effect=['default','  --wait  Wait for services']),patch.object(new.socket,'getaddrinfo',return_value=[(0,0,0,0,('192.0.2.1',443))]),patch('builtins.input',return_value='PUBLIC'),patch.object(new.time,'sleep'),patch.object(new,'probe',side_effect=RuntimeError('test')):
            with self.assertRaisesRegex(RuntimeError,'test'): new.main()
            lock.return_value.close()
        self.assertEqual(new.SITE.read_text(),new.MARK+'previous')
if __name__=='__main__': unittest.main()
