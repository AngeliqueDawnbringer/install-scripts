import ast,importlib.util,pathlib,unittest
P=pathlib.Path(__file__).with_name('edge-first-v3-check.py')
s=importlib.util.spec_from_file_location('d',P);D=importlib.util.module_from_spec(s);s.loader.exec_module(D)
class Diagnostic(unittest.TestCase):
 def test_docker_read_only(self):
  calls=[];f=D.checked_docker(lambda *a,**kw:calls.append(a))
  for a in (('container','inspect','fixed'),('image','inspect','fixed'),('volume','inspect','fixed'),('container','ls','--all'),('image','ls','--digests'),('port','fixed','8080/tcp'),('info','--format','fixed'),('compose','version'),('exec','--user','33:33','a'*64,'/usr/bin/stat','-Lc','%d %i %a %u %g','/run/edge-routes')):f(*a)
  self.assertEqual(len(calls),9)
  for a in (('pull','image'),('container','rm','fixed'),('compose','up'),('container','start','fixed'),('stop','fixed'),('exec','--user','33:33','a'*64,'/usr/bin/stat','-Lc','%d %i %a %u %g','/secret'),('image','tag','a','b'),('volume','create','x')):
   with self.assertRaises(ValueError):f(*a)
  self.assertEqual(len(calls),9)
 def test_no_mutating_scope_entrypoint(self):
  tree=ast.parse(P.read_text())
  calls={n.func.attr for n in ast.walk(tree) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute)}
  self.assertFalse(calls & {'select','stage','ensure_initial','finish','recover_exact','cutover_exact','prepare_stopped','save','write','unlink','rename','start','stop','mkdir','rmdir','remove','replace','pull'})
 def test_fixed_error_only(self):
  try: raise ValueError('PRIVATE_SECRET')
  except ValueError as e:value=D.failure('OLD_HEALTH',e)
  self.assertEqual(value,'OLD_HEALTH HOLD ValueError NONE');self.assertNotIn('PRIVATE_SECRET',value)
if __name__=='__main__':unittest.main()
