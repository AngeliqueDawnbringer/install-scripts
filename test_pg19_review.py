import importlib.util, json, unittest
from unittest.mock import patch
spec=importlib.util.spec_from_file_location('pg19','pg19-review.py')
p=importlib.util.module_from_spec(spec);spec.loader.exec_module(p)
class Tests(unittest.TestCase):
 def test_unique_source(self):
  with patch.object(p,'cmd',return_value=b''):
   with self.assertRaises(p.Hold):p.running('web')
  with patch.object(p,'cmd',return_value=(('a'*64+'\n')*2).encode()):
   with self.assertRaises(p.Hold):p.running('api')
 def test_named_volume_health(self):
  c='a'*64
  with patch.object(p,'cmd',side_effect=[(c+'\n').encode(),('sha256:'+'b'*64+'\n').encode(),b'Filesystem 1-blocks Used Available Capacity Mounted on\n/dev/sda 100 50 50 50% /var/lib/postgresql/data\n']),patch.object(p,'dj',side_effect=[{'Running':True,'Restarting':False,'Health':{'Status':'healthy'}},[{'Destination':'/var/lib/postgresql/data','Type':'volume','RW':True,'Name':'web_data'}]]):
   self.assertEqual(p.running('web'),(c,'web_data','sha256:'+'b'*64,50))
  with patch.object(p,'cmd',return_value=(c+'\n').encode()),patch.object(p,'dj',side_effect=[{'Running':True,'Restarting':False,'Health':{'Status':'healthy'}},[{'Destination':'/var/lib/postgresql/data','Type':'bind','RW':True}]]):
   with self.assertRaises(p.Hold):p.running('api')
 def test_source_drift(self):
  s={'version_num':170012,'data_directory':'/var/lib/postgresql/data'}
  with patch.object(p,'running',side_effect=[('a','v','im',5),('b','v','im',5)]),patch.object(p,'snapshot',return_value=s):
   with self.assertRaises(p.Hold):p.preflight('web')
 def test_full_toc(self):
  src={'dump_tables':[['api','reports'],['api','jobs'],['api','workers']]}
  raw=b'1; 0 2 TABLE DATA api reports dawn_owner\n2; 0 3 TABLE DATA api jobs dawn_owner\n3; 0 4 TABLE DATA api workers dawn_owner\n'
  p.validate_toc(raw,src)
  with self.assertRaises(p.Hold):p.validate_toc(raw.splitlines()[0],src)
 def test_globals(self):
  self.assertEqual(p.globals_bytes(b'CREATE ROLE postgres;\nCREATE ROLE dawn_owner;\n'),b'CREATE ROLE dawn_owner;\n')
  for raw in (b'CREATE ROLE dawn_owner;\n',b'CREATE ROLE postgres;\nCREATE TABLESPACE xx;\n',b'CREATE ROLE postgres;\nCREATE ROLE postgres;\n'):
   with self.assertRaises(p.Hold):p.globals_bytes(raw)
 def test_acl_drift(self):
  keys=('database','databases','encoding','collate','ctype','extensions','role_sha256','acl_sha256','standard_conforming_strings','nondefault_tablespaces','dump_tables')
  s=dict.fromkeys(keys,'same');t=dict(s)
  p.compare(s,t)
  t['acl_sha256']='different'
  with self.assertRaises(p.Hold):p.compare(s,t)
 def test_api_query_password_not_args(self):
  o={'database':'dawnbringer_api','standard_conforming_strings':'on','nondefault_tablespaces':0,'databases':['dawnbringer_api','postgres'],'roles':[[r] for r in p.ROLES['api'][2]],'dump_tables':[['api','reports'],['api','jobs'],['api','workers']]}
  o.update({x:[] for x in p.ACL_KEYS})
  with patch.object(p,'cmd',return_value=json.dumps(o).encode()) as c:
   r=p.snapshot('a'*64,'api',True)
   args=c.call_args.args
   self.assertIn('BEGIN READ ONLY',args[-1])
   self.assertIn('export PGPASSWORD=$(cat /pg-admin)',args[4])
   self.assertNotIn('roles',r)
 def test_volume_guard(self):
  v={'Name':'new','Driver':'local','Scope':'local','Options':None,'Labels':{'dawn.pg19.rehearsal':'abc'}}
  with patch.object(p,'dj',return_value=v),patch.object(p,'cmd',return_value=b''):
   p.volume_guard('new','abc',[])
  with patch.object(p,'dj',return_value=v),patch.object(p,'cmd',return_value=b'other\n'):
   with self.assertRaises(p.Hold):p.volume_guard('new','abc',[])
  v['Driver']='third-party'
  with patch.object(p,'dj',return_value=v),patch.object(p,'cmd',return_value=b''):
   with self.assertRaises(p.Hold):p.volume_guard('new','abc',[])
 def test_target_fixed(self):
  self.assertIn('library/postgres:19.0-trixie@sha256:',p.IMAGE)
  self.assertTrue(p.IMAGE.endswith('a3b48114862b375a73475637947e96ac529f8833eb805f85e9b3c7257e5f03e8'))
if __name__=='__main__':unittest.main()

