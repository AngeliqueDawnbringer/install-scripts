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
 def test_loop_one_bounded_exchange_and_no_untyped_400_retry(self):
  m=module();ctx=Mock();m.ssl=types.SimpleNamespace(create_default_context=Mock(return_value=ctx),SSLError=__import__('ssl').SSLError)
  fp='f'*64;m.loop_post=Mock(return_value=(503,b'{}'))
  self.assertEqual(m.loop_fetch(fp),(None,'HTTP_503'));m.loop_post.assert_called_once_with(fp,ctx)
  for status in (401,404):
   m.loop_post=Mock(return_value=(status,b'{}'))
   with self.assertRaisesRegex(SystemExit,'HOLD BROKER_HTTP_'):m.loop_fetch(fp)
   m.loop_post.assert_called_once()
  for status,reason in ((400,'HTTP_400_UNCLASSIFIED'),(403,'HTTP_403_DENIED_UNCLASSIFIED')):
   m.loop_post=Mock(return_value=(status,b'{}'));self.assertEqual(m.loop_fetch(fp),(None,reason));self.assertEqual(m.loop_delay(reason),900);m.loop_post.assert_called_once()
   m.loop_post=Mock(return_value=(status,b'{"reason":"revoked"}'))
   with self.assertRaisesRegex(SystemExit,'HOLD BROKER_HTTP_'):m.loop_fetch(fp)
  m.loop_post=Mock(side_effect=TimeoutError())
  self.assertEqual(m.loop_fetch(fp),(None,'NETWORK_WAIT'))
  import ssl
  m.loop_post=Mock(side_effect=ssl.SSLError('fixture'))
  with self.assertRaisesRegex(SystemExit,'TLS_VERIFICATION'):m.loop_fetch(fp)
  m.loop_post=Mock(return_value=(200,b'{"bundle":"eA=="}'))
  with self.assertRaisesRegex(SystemExit,'BUNDLE_PIN'):m.loop_fetch(fp)
  payload=b'{"install.sh":"fixture"}';m.PIN=hashlib.sha256(payload).hexdigest();m.loop_post=Mock(return_value=(200,json.dumps({'bundle':base64.b64encode(payload).decode()}).encode()))
  self.assertEqual(m.loop_fetch(fp),({'install.sh':'fixture'},'BUNDLE_VERIFIED'))
 def test_loop_pending_persistent_one_use_provisioning(self):
  m=module();a={'identity':{'fp':'f'*64},'plan':{'size':8,'approved':'same'},'level':'debug'};s={'phase':'WAITING','attempt':0,'reason':'OWNER_APPROVED','delay_s':0,'boot_id':None,'next_mono':0}
  current=[s];m.loop_clock=Mock(side_effect=[('a'*36,100),('a'*36,101),('a'*36,161)]);m.loop_records=Mock(side_effect=lambda _: (a,current[0]));m.loop_clean=Mock();m.resume_identity=Mock(return_value=a['identity']);m.loop_stop=Mock();m.enrol=Mock(side_effect=AssertionError);m.provision=Mock()
  def state(old,new):
   self.assertEqual(old,current[0]);current[0]=new
  m.loop_state=Mock(side_effect=state);m.loop_fetch=Mock(return_value=(None,'NETWORK_WAIT'))
  with contextlib.redirect_stdout(io.StringIO()):m.loop_tick(pathlib.Path('/fixture'))
  self.assertEqual(current[0],{'phase':'WAITING','attempt':1,'reason':'NETWORK_WAIT','delay_s':60,'boot_id':'a'*36,'next_mono':161});m.provision.assert_not_called();m.loop_stop.assert_not_called()
  m.loop_fetch.return_value=({'install.sh':'fixture'},'BUNDLE_VERIFIED')
  def provision(files,size,plan):
   self.assertEqual(current[0]['phase'],'PROVISIONING');self.assertEqual(size,'8');self.assertEqual(json.loads(plan),a['plan'])
  m.provision.side_effect=provision
  with contextlib.redirect_stdout(io.StringIO()):m.loop_tick(pathlib.Path('/fixture'))
  self.assertEqual(current[0],{'phase':'DONE','attempt':2,'reason':'PROVISIONING_COMPLETE','delay_s':60,'boot_id':'a'*36,'next_mono':221});m.provision.assert_called_once();m.loop_stop.assert_called_once();m.enrol.assert_not_called()
  with contextlib.redirect_stdout(io.StringIO()):m.loop_tick(pathlib.Path('/fixture'))
  self.assertEqual(m.loop_fetch.call_count,2);m.provision.assert_called_once()
 def test_generic_denial_persistent_low_rate_across_boot(self):
  m=module();a={'identity':{'fp':'f'*64},'plan':{'size':8},'level':'normal'};current=[{'phase':'WAITING','attempt':0,'reason':'OWNER_APPROVED','delay_s':0,'boot_id':None,'next_mono':0}]
  m.loop_records=Mock(side_effect=lambda _: (a,current[0]));m.loop_clean=Mock();m.resume_identity=Mock(return_value=a['identity']);m.loop_stop=Mock();m.provision=Mock();m.loop_state=Mock(side_effect=lambda old,new:current.__setitem__(0,new));m.loop_fetch=Mock(return_value=(None,'HTTP_403_DENIED_UNCLASSIFIED'))
  m.loop_clock=Mock(side_effect=[('a'*36,100),('a'*36,101),('a'*36,160),('b'*36,10),('b'*36,909),('b'*36,910),('b'*36,911)])
  with contextlib.redirect_stdout(io.StringIO()):
   m.loop_tick(pathlib.Path('/fixture'));self.assertEqual(current[0]['next_mono'],1001)
   m.loop_tick(pathlib.Path('/fixture'));m.loop_tick(pathlib.Path('/fixture'));self.assertEqual(current[0]['next_mono'],910)
   m.loop_tick(pathlib.Path('/fixture'));self.assertEqual(m.loop_fetch.call_count,1)
   m.loop_tick(pathlib.Path('/fixture'));self.assertEqual(m.loop_fetch.call_count,2)
  m.provision.assert_not_called();self.assertEqual(current[0]['attempt'],2)
 def test_loop_terminal_identity_and_interrupted_provisioning_no_replay(self):
  m=module();a={'identity':{'fp':'f'*64},'plan':{'size':8},'level':'normal'};current=[{'phase':'WAITING','attempt':0,'reason':'OWNER_APPROVED','delay_s':0,'boot_id':None,'next_mono':0}]
  m.loop_records=Mock(side_effect=lambda _: (a,current[0]));m.loop_clean=Mock();m.resume_identity=Mock(return_value={'fp':'a'*64});m.loop_stop=Mock();m.loop_fetch=Mock();m.provision=Mock();m.loop_state=Mock(side_effect=lambda old,new:current.__setitem__(0,new))
  with contextlib.redirect_stdout(io.StringIO()),self.assertRaises(SystemExit):m.loop_tick(pathlib.Path('/fixture'))
  self.assertEqual(current[0]['phase'],'HELD');m.loop_fetch.assert_not_called();m.provision.assert_not_called()
  current[0]={'phase':'PROVISIONING','attempt':1,'reason':'BUNDLE_VERIFIED_ONCE','delay_s':60,'boot_id':'a'*36,'next_mono':60}
  with contextlib.redirect_stdout(io.StringIO()):m.loop_tick(pathlib.Path('/fixture'))
  m.loop_fetch.assert_not_called();m.provision.assert_not_called()
 def test_loop_setup_preserves_approval_and_fixed_systemd_scope(self):
  m=module();root=pathlib.Path('/fixture/resume-loop');m.LOOP_ROOT=root;m.UNIT_DIR=pathlib.Path('/fixture/units');a={'fp':'f'*64,'hashes':{'worker.key':'x'}};m.resume_identity=Mock(return_value=a);m.loop_source=Mock(return_value=((1,2),b'exact script'));m.loop_dir=Mock();m.loop_sync=Mock();m.loop_create=Mock();m.loop_read=Mock(return_value=b'exact script');m.loop_approve=Mock();m.loop_units=Mock();m.loop_clean=Mock();m.loop_systemctl=Mock()
  with patch.object(pathlib.Path,'exists',return_value=False),patch.object(pathlib.Path,'is_symlink',return_value=False),patch.object(pathlib.Path,'mkdir'),patch.object(m.tempfile,'TemporaryDirectory') as td,contextlib.redirect_stdout(io.StringIO()):
   td.return_value.__enter__.return_value='/fixture/snapshot'
   m.loop_setup('8','{"size":8,"decision":"same"}','debug',pathlib.Path('/fixture/source'),9)
  rows={call.args[0].name:call.args[1] for call in m.loop_create.call_args_list}
  approval=json.loads(rows['approval.json']);self.assertEqual(approval['identity'],a);self.assertEqual(approval['plan'],{'size':8,'decision':'same'});self.assertEqual(approval['level'],'debug')
  self.assertIn(b'--resume-tick',rows[m.LOOP_SERVICE]);self.assertIn(b'OnUnitInactiveSec=60s',rows[m.LOOP_TIMER])
  self.assertEqual([x.args for x in m.loop_systemctl.call_args_list],[('daemon-reload',),('enable','--now',m.LOOP_TIMER)])
  m.loop_systemctl.reset_mock();m.loop_create.reset_mock();m.loop_source.side_effect=[((1,2),b'exact script'),((1,3),b'exact script')]
  with patch.object(pathlib.Path,'exists',return_value=False),patch.object(pathlib.Path,'is_symlink',return_value=False),patch.object(pathlib.Path,'mkdir'),patch.object(m.tempfile,'TemporaryDirectory') as td,contextlib.redirect_stdout(io.StringIO()):
   td.return_value.__enter__.return_value='/fixture/snapshot'
   with self.assertRaisesRegex(SystemExit,'SOURCE_CHANGED'):m.loop_setup('8','{"size":8}','normal',pathlib.Path('/fixture/source'),9)
  self.assertEqual(m.loop_create.call_count,1);m.loop_systemctl.assert_not_called()
 def test_interrupted_denied_attempt_never_reduces_backoff(self):
  for reason in ('HTTP_400_UNCLASSIFIED','HTTP_403_DENIED_UNCLASSIFIED'):
   m=module();a={'identity':{'fp':'f'*64},'plan':{'size':8},'level':'normal'};current=[{'phase':'WAITING','attempt':1,'reason':reason,'delay_s':900,'boot_id':'a'*36,'next_mono':900}]
   m.loop_records=Mock(side_effect=lambda _: (a,current[0]));m.loop_clean=Mock();m.resume_identity=Mock(return_value=a['identity']);m.loop_stop=Mock();m.provision=Mock();m.loop_state=Mock(side_effect=lambda old,new:current.__setitem__(0,new));m.loop_fetch=Mock(side_effect=KeyboardInterrupt)
   m.loop_clock=Mock(side_effect=[('a'*36,900),('a'*36,960),('b'*36,10),('b'*36,909),('b'*36,910),('b'*36,911),('b'*36,1811),('b'*36,1812)])
   with contextlib.redirect_stdout(io.StringIO()):
    with self.assertRaises(KeyboardInterrupt):m.loop_tick(pathlib.Path('/fixture'))
    self.assertEqual((current[0]['reason'],current[0]['delay_s'],current[0]['next_mono']),(reason,900,1800))
    m.loop_tick(pathlib.Path('/fixture'));m.loop_tick(pathlib.Path('/fixture'));m.loop_tick(pathlib.Path('/fixture'));self.assertEqual(m.loop_fetch.call_count,1)
    m.loop_fetch.side_effect=None;m.loop_fetch.return_value=(None,'NETWORK_WAIT')
    m.loop_tick(pathlib.Path('/fixture'));self.assertEqual((current[0]['reason'],current[0]['delay_s']),(reason,900))
    m.loop_fetch.return_value=(None,'HTTP_503');m.loop_tick(pathlib.Path('/fixture'));self.assertEqual((current[0]['reason'],current[0]['delay_s']),('HTTP_503',60))
   m.provision.assert_not_called()
 def test_corrupt_loop_record_stops_only_exact_unit_pair(self):
  m=module();m.loop_records=Mock(side_effect=SystemExit('bad'));m.loop_units=Mock();m.loop_systemctl=Mock();m.loop_state=Mock();m.loop_fetch=Mock()
  with contextlib.redirect_stdout(io.StringIO()),self.assertRaises(SystemExit):m.loop_tick(pathlib.Path('/fixture'))
  m.loop_systemctl.assert_called_once_with('disable','--now',m.LOOP_TIMER);m.loop_state.assert_not_called();m.loop_fetch.assert_not_called()
  m.loop_systemctl.reset_mock();m.loop_units.side_effect=SystemExit('foreign')
  with contextlib.redirect_stdout(io.StringIO()),self.assertRaises(SystemExit):m.loop_tick(pathlib.Path('/fixture'))
  m.loop_systemctl.assert_not_called();m.loop_state.assert_not_called()

if __name__=='__main__':unittest.main(verbosity=2)
