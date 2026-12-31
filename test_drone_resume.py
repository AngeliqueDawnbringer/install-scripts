import pathlib,tempfile,os,subprocess,sys,types,unittest,hashlib,base64,json,io,contextlib
from unittest.mock import patch,Mock
P=pathlib.Path(__file__).with_name('install-drone.sh')
def source():return P.read_text().split("<<'PY'\n",1)[1].rsplit('\nPY\n',1)[0]
def module(root=None):
 s=source()
 if root is not None:
  s=s.replace("root=Path('/var/lib/dawn-drone-pending')",f'root=Path({str(root)!r})').replace("(Path('/'),Path('/var'),Path('/var/lib'),root)",'(root,)')
 m=types.ModuleType('resume_test');exec(compile(s,'<fixture>','exec'),m.__dict__);return m
class T(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.p=pathlib.Path(self.t.name);os.chmod(self.p,0o700)
 def command(self,*a):return subprocess.check_output(['/usr/bin/openssl',*a],cwd=self.p,stderr=subprocess.DEVNULL)
 def certs(self,days='2'):
  old=os.umask(0o077)
  try:
   self.command('req','-x509','-newkey','rsa:2048','-nodes','-keyout','ca.key','-out','ca','-days','3','-subj','/CN=fixture CA','-addext','basicConstraints=critical,CA:TRUE','-addext','keyUsage=critical,keyCertSign,cRLSign')
   self.command('req','-newkey','rsa:2048','-nodes','-keyout','issuer.key','-out','issuer.csr','-subj','/CN=fixture issuer')
   (self.p/'issuer.ext').write_text('basicConstraints=critical,CA:TRUE,pathlen:0\nkeyUsage=critical,keyCertSign,cRLSign\n')
   self.command('x509','-req','-in','issuer.csr','-CA','ca','-CAkey','ca.key','-set_serial','2','-out','issuer','-days','3','-extfile','issuer.ext')
   self.command('genpkey','-algorithm','EC','-pkeyopt','ec_paramgen_curve:P-256','-out','worker.key')
   fp=hashlib.sha256(self.command('pkey','-in','worker.key','-pubout','-outform','DER')).hexdigest()
   self.command('req','-new','-key','worker.key','-out','worker.csr','-subj','/CN=dawn-'+fp[:16]);(self.p/'leaf.ext').write_text('basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\nextendedKeyUsage=clientAuth\n')
   self.command('x509','-req','-in','worker.csr','-CA','issuer','-CAkey','issuer.key','-set_serial','3','-out','leaf','-days',days,'-extfile','leaf.ext')
   (self.p/'root.pem').write_bytes((self.p/'ca').read_bytes());(self.p/'worker.crt').write_bytes((self.p/'leaf').read_bytes()+(self.p/'issuer').read_bytes())
   for n in ('worker.key','worker.crt','root.pem','ca','issuer','leaf','worker.csr'):os.chmod(self.p/n,0o600)
   return fp
  finally:os.umask(old)
 def identity(self):
  m=module(self.p);cwd=os.getcwd();os.chdir(self.p)
  try:return m.resume_identity()
  finally:os.chdir(cwd)
 def test_valid_existing_identity_and_custody(self):
  fp=self.certs();before={n:(self.p/n).read_bytes() for n in ('worker.key','worker.csr','worker.crt')};self.assertEqual(self.identity(),fp)
  self.assertEqual(before,{n:(self.p/n).read_bytes() for n in before})
  os.chmod(self.p/'worker.key',0o644)
  with self.assertRaises(SystemExit):self.identity()
  os.chmod(self.p/'worker.key',0o600);os.link(self.p/'worker.key',self.p/'hard')
  with self.assertRaises(SystemExit):self.identity()
 def test_wrong_group_and_bad_csr_signature(self):
  self.certs();original=pathlib.Path.lstat
  for target in (self.p,self.p/'worker.key',self.p/'worker.crt',self.p/'root.pem',self.p/'ca',self.p/'issuer',self.p/'leaf',self.p/'worker.csr'):
   def changed(p,*a,**kw):
    st=original(p,*a,**kw)
    if p==target:
     fields=list(st);fields[5]=123;return os.stat_result(fields)
    return st
   with patch.object(pathlib.Path,'lstat',changed),self.assertRaises(SystemExit):self.identity()
  der=self.command('req','-in','worker.csr','-outform','DER');bad=der[:-1]+bytes([der[-1]^1]);(self.p/'bad.der').write_bytes(bad)
  self.command('req','-inform','DER','-in','bad.der','-out','worker.csr')
  with self.assertRaises(SystemExit):self.identity()
 def test_absent_mismatch_expired(self):
  with self.assertRaises(SystemExit):self.identity()
  self.certs();self.command('genpkey','-algorithm','EC','-pkeyopt','ec_paramgen_curve:P-256','-out','other.key');(self.p/'worker.key').write_bytes((self.p/'other.key').read_bytes())
  with self.assertRaises(SystemExit):self.identity()
  self.certs('0');__import__('time').sleep(1.1)
  with self.assertRaises(SystemExit):self.identity()
class PureResume(unittest.TestCase):
 def test_resume_check_no_broker_or_enrollment(self):
  m=module();m.resume_identity=Mock(return_value='f'*64);m.enrol=Mock(side_effect=AssertionError);m.fetch=Mock(side_effect=AssertionError)
  with patch.object(sys,'argv',['script','8','plan','resume','1','debug']),contextlib.redirect_stdout(io.StringIO()):m.main()
  m.resume_identity.assert_called_once();m.enrol.assert_not_called();m.fetch.assert_not_called()
 def test_broker_only_timeout_and_pin(self):
  m=module();ctx=Mock();m.ssl=types.SimpleNamespace(create_default_context=lambda:ctx,SSLError=OSError);m.time=types.SimpleNamespace(sleep=Mock());m.post=Mock(return_value=(503,b''))
  with contextlib.redirect_stdout(io.StringIO()),self.assertRaisesRegex(SystemExit,'HOLD BROKER_BUNDLE_WAIT_HTTP_503'):m.fetch('f'*64,resume=True)
  self.assertEqual(m.post.call_count,1440);self.assertEqual(m.time.sleep.call_count,1439)
  self.assertTrue(all(c.args[:2]==('broker.dawnbringer.net','/exchange') for c in m.post.call_args_list))
  m.post=Mock(return_value=(200,json.dumps({'bundle':base64.b64encode(b'wrong').decode()}).encode()))
  with self.assertRaisesRegex(SystemExit,'checksum mismatch'):m.fetch('f'*64,resume=True)
  self.assertEqual(m.PIN,'c7c294e110f343f89dd7573a3a2c6da8ba31bb232474fa366805a2fd6d3f0345')
  payload=b'{"install.sh":"fixture only"}';m.PIN=hashlib.sha256(payload).hexdigest();m.post=Mock(return_value=(200,json.dumps({'bundle':base64.b64encode(payload).decode()}).encode()))
  self.assertEqual(m.fetch('f'*64,resume=True),{'install.sh':'fixture only'});m.post.assert_called_once()
 def test_initial_enrollment_source_preserved(self):
  self.assertIn('files=fetch(enrol())',source());self.assertNotIn('enrol()',source().split('if mode==\'resume\':',1)[1].split('else:\n        files=fetch(enrol())',1)[0])
if __name__=='__main__':unittest.main(verbosity=2)
