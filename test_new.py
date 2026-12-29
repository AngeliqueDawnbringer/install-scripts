"""Isolated staging checks without changing the host."""
import os, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import new
from test_edge_installer import EdgeLauncher  # register public Edge launcher in existing offline suite
from test_edge_shell import EdgeShell
from test_techshift_bootstrap import Console as TechShiftBootstrapCompatibility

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
class AppRouteInstaller(unittest.TestCase):
    def setUp(self):
        import subprocess
        self.subprocess=subprocess
        self.root=Path(__file__).resolve().parent
        self.source=(self.root/'install-app-route.sh').read_text()
        self.assertTrue(self.source.endswith('main "$@"\n'))
    def unpack(self, text, dest):
        # Exercise only the actual launcher extraction/checksum function
        # with disposable scratch. Do not execute main/root adoption.
        isolated=text.rsplit('main "$@"\n',1)[0]+'unpack "$1"\n'
        return self.subprocess.run(['/bin/bash','-c',isolated,'fixture',str(dest)],
            env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},capture_output=True,timeout=10)
    def test_exact_package_and_single_role_admission(self):
        import hashlib
        subprocess=self.subprocess
        subprocess.run(['/bin/bash','-n',str(self.root/'install-app-route.sh')],check=True)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);result=self.unpack(self.source,root)
            self.assertEqual(result.returncode,0,result.stderr)
            expected={'adopt-controller.py':'25d54b361b6f5a0e248024142c6383ea821650a134fbad58f533e5d93c85ce1f',
                'candidate/web-update.py':'b3c5aed128a716478b863714c9a59818d1c48ba4a8a07dcff5d4deb946f2fa8c',
                'candidate/roll.py':'49b9956265e46f552800ba1317670b5290f03908c7aba8a6ce2e4ded1442bcfe'}
            self.assertEqual({str(p.relative_to(root)) for p in root.rglob('*') if p.is_file()},set(expected))
            for n,h in expected.items():self.assertEqual(hashlib.sha256((root/n).read_bytes()).hexdigest(),h)
            self.assertIn("EDGE_MANIFEST_SHA='a6750d4c4fcf2da385105e28101520bca948a3718e7df0e96640b4f5d4384632'",(root/'adopt-controller.py').read_text())
            self.assertIn("EDGE_SHA='2e7f99e54d6019fa24e0656a2bb47384d2c9ac538950b8666e3ed8656e819505'",(root/'adopt-controller.py').read_text())
        outer=self.source.split('main() {',1)[1]
        self.assertIn('web|jeanie|tino)',outer)
        self.assertIn('/usr/bin/python3 -I -B "$work/adopt-controller.py" "$role"',outer)
        for token in ('systemctl','nginx','docker','curl','wget','apt-get','sudo rm','route-commit'):
            self.assertNotIn(token,outer)
    def test_old_or_corrupt_pin_fails_before_invocation(self):
        with tempfile.TemporaryDirectory() as d:
            old_pin='0e0c22bfc349745b5c2e01604f51eb6408a627be731b84b8709633cfe69b612c'
            bad=self.source.replace('25d54b361b6f5a0e248024142c6383ea821650a134fbad58f533e5d93c85ce1f',old_pin)
            self.assertNotEqual(bad,self.source)
            self.assertNotEqual(self.unpack(bad,Path(d)).returncode,0)
        # Replacing embedded bytes while retaining pinned hash must also fail.
        with tempfile.TemporaryDirectory() as d:
            bad=self.source.replace("<<'ADOPT_CONTROLLER'\n","<<'ADOPT_CONTROLLER'\nAAAA",1)
            self.assertNotEqual(self.unpack(bad,Path(d)).returncode,0)
class EdgeSourceDiagnostic(unittest.TestCase):
    def source(self):
        src=(Path(__file__).with_name('edge-source-check.sh')).read_text()
        code=src.split("<<'PYTHON'\n",1)[1].rsplit('\nPYTHON',1)[0]
        ns={'__name__':'fixture'};exec(compile(code,'edge-source-check.sh','exec'),ns)
        return src,code,ns
    def test_exact_pins_and_fixed_read_only_entrypoint(self):
        import ast,subprocess
        src,code,ns=self.source()
        subprocess.run(['/bin/bash','-n',str(Path(__file__).with_name('edge-source-check.sh'))],check=True)
        self.assertIn('EUID != 0 || $# != 0',src)
        self.assertEqual(ns['OLD_MANIFEST_SHA'],'cf09686705bddf2316a397758fe85954584ebf0e98f29564a0cc0d8001e05fac')
        self.assertEqual(ns['NEW_ARCHIVE'],'62da12ac57dc33e617105297b53f46058fe8e097b52b729964728072584ce325')
        self.assertEqual(ns['NEW'],'sha256:9fb47fb00de1c9a27eb5bd365001f15929832be4e259cca36b06351ed5fe1ed5')
        forbidden={'write','write_bytes','write_text','mkdir','unlink','replace','rename','save','mode_write','migrate_v8','verify_release','pull','tick'}
        self.assertFalse(any(isinstance(n,ast.Attribute) and n.attr in forbidden for n in ast.walk(ast.parse(code))))
        calls=[n for n in ast.walk(ast.parse(code)) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr=='read_carrier']
        self.assertEqual(len(calls),3)
        self.assertTrue(all(any(k.arg=='pull' and isinstance(k.value,ast.Constant) and k.value.value is False for k in n.keywords) for n in calls))
    def test_fixed_phase_and_no_raw_private_output(self):
        import contextlib,io
        _,_,ns=self.source();out,err=io.StringIO(),io.StringIO()
        def fail():
            ns['PHASE']='PRIOR_SOURCE_RECEIPTS';print('private fixture output');raise RuntimeError('private fixture error')
        with patch.dict(ns,{'main':fail}),contextlib.redirect_stdout(out),contextlib.redirect_stderr(err):self.assertEqual(ns['entry'](),1)
        self.assertEqual(out.getvalue(),'HOLD PRIOR_SOURCE_RECEIPTS; no raw private diagnostics\n');self.assertEqual(err.getvalue(),'')
        out=io.StringIO()
        with patch.dict(ns,{'main':lambda:None}),contextlib.redirect_stdout(out):self.assertEqual(ns['entry'](),0)
        self.assertEqual(out.getvalue(),'PASS READ_ONLY_MIGRATION_PREFLIGHT; no source or runtime change\n')
if __name__=='__main__': unittest.main()
