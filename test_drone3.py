import unittest
from unittest.mock import patch,Mock
import drone3 as d
class Tests(unittest.TestCase):
    def test_exact_container_command(self):
        ref='ghcr.io/angeliquedawnbringer/dawn-worker@sha256:'+'1'*64
        a=d.command(ref)
        self.assertEqual(a[:4],['docker','run','-d','--name'])
        self.assertEqual(a[-1],ref);self.assertEqual(a[a.index('--name')+1],d.CONTAINER)
        self.assertEqual(a[a.index('--network')+1],d.NETWORK)
        self.assertEqual(a[a.index('--restart')+1],'no')
        self.assertEqual(a[a.index('--memory')+1],'192m')
        self.assertEqual(a[a.index('--cpus')+1],'0.5')
        self.assertIn('--read-only',a);self.assertNotIn('--privileged',a);self.assertNotIn('-p',a);self.assertNotIn('--publish',a)
        self.assertEqual(a.count('--mount'),1);self.assertIn('readonly',a[a.index('--mount')+1]);self.assertNotIn('docker.sock',' '.join(a))
        for bad in (ref.replace('@sha256:',':'),ref.replace('dawn-worker','dawn-api'),'ubuntu:latest'):
            with self.assertRaises(ValueError):d.command(bad)
    def test_leaf_constraints_and_expiry(self):
        fp=d.sha(b'pub')
        for extensions in ('X509v3 Basic Constraints: critical\n CA:TRUE\nX509v3 Extended Key Usage:\n TLS Web Client Authentication\n','X509v3 Basic Constraints: critical\n CA:FALSE\nX509v3 Extended Key Usage:\n TLS Web Server Authentication\n'):
            with patch.object(d,'openssl',side_effect=[('subject=CN=dawn-'+fp[:16]).encode(),b'pem',b'pub',extensions.encode()]),patch.object(d.subprocess,'run') as run:
                with self.assertRaises(ValueError):d.verify_chain(b'ca',b'issuer',b'leaf',fp)
                run.assert_not_called()
        ext=b'X509v3 Basic Constraints: critical\n CA:FALSE\nX509v3 Extended Key Usage:\n TLS Web Client Authentication\n'
        with patch.object(d,'openssl',side_effect=[('subject=CN=dawn-'+fp[:16]).encode(),b'pem',b'pub',ext,ValueError('expired')]),patch.object(d.subprocess,'run') as run:
            with self.assertRaises(ValueError):d.verify_chain(b'ca',b'issuer',b'leaf',fp)
            run.assert_not_called()
    def test_resource_bounds(self):
        good='MemAvailable: 524288 kB\n'
        d.resources(good,2*1024**3)
        for mem,free in [(good,1),(good.replace('524288','524287'),2*1024**3),('x',2*1024**3)]:
            with self.assertRaises(ValueError):d.resources(mem,free)
    def test_preflight_holds_existing(self):
        with patch.object(d.os,'geteuid',return_value=0),patch.object(d.platform,'machine',return_value='x86_64'),patch.object(d.shutil,'which',return_value='/usr/bin/tool'),patch.object(d,'resources'),patch.object(d,'call',side_effect=[b'{"OSType":"linux","DockerRootDir":"/tmp"}',b'abc']),patch.object(d,'release_module') as r:
            with self.assertRaises(ValueError):d.preflight()
            r.assert_not_called()
    def test_pending_enrollment_no_start(self):
        conn=Mock();conn.getresponse.return_value.status=202;conn.getresponse.return_value.read.return_value=b''
        with patch.object(d,'prepare',return_value='1'*64),patch.object(d.Path,'exists',return_value=False),patch.object(d,'openssl',return_value=b'sig'),patch.object(d,'protected',return_value=b'csr'),patch('builtins.input',return_value='REQUEST DRONE3 ENROLLMENT'),patch.object(d.http.client,'HTTPSConnection',return_value=conn),patch.object(d,'new') as new,patch.object(d,'start') as start:
            d.enrollment();new.assert_not_called();start.assert_not_called()
    def test_no_owner_approval_no_network(self):
        with patch.object(d,'prepare',return_value='1'*64),patch.object(d.Path,'exists',return_value=False),patch('builtins.input',return_value='no'),patch.object(d.http.client,'HTTPSConnection') as conn:
            d.enrollment();conn.assert_not_called()
if __name__=='__main__':unittest.main()
