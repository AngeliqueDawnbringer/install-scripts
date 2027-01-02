import ast,base64,gzip,hashlib,io,pathlib,re,subprocess,sys,tarfile,unittest
ROOT=pathlib.Path(__file__).resolve().parent
LAUNCHER=ROOT.parent.parent/'install-fixture-allocator.sh'
class Test(unittest.TestCase):
 def test_exact_embedded_package(self):
  raw=LAUNCHER.read_text();line=re.search(r"raw=base64.b64decode\('([A-Za-z0-9+/=]+)',validate=True\)",raw)
  self.assertIsNotNone(line);data=base64.b64decode(line.group(1),validate=True)
  self.assertIn("need(hashlib.sha256(raw).hexdigest()=='"+hashlib.sha256(data).hexdigest()+"')",raw)
  expected={p.name:p.read_bytes() for p in (ROOT/'payload').iterdir() if p.is_file()}
  manifest=b''.join((hashlib.sha256(b).hexdigest()+'  '+n+'\n').encode() for n,b in sorted(expected.items()))
  expected['PAYLOAD.SHA256SUMS']=manifest
  with tarfile.open(fileobj=io.BytesIO(gzip.decompress(data)),mode='r:') as archive:
   rows=archive.getmembers();self.assertEqual(len(rows),len(expected))
   self.assertEqual(set(x.name for x in rows),set(expected))
   for m in rows:
    self.assertTrue(m.isfile() and m.uid==m.gid==0 and m.mode==0o600)
    self.assertEqual(archive.extractfile(m).read(),expected[m.name])
  for n,b in expected.items():
   if n.endswith('.py'):ast.parse(b,filename=n)
  self.assertEqual(subprocess.run(['/bin/bash','-n',str(LAUNCHER)],check=False).returncode,0)
 def test_actual_state_machine(self):
  p=subprocess.run([sys.executable,'-I','-B',str(ROOT/'test_state_machine.py')],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=30)
  self.assertEqual(p.returncode,0);self.assertIn(b'Ran 11 tests',p.stdout);self.assertIn(b'OK',p.stdout)
if __name__=='__main__':unittest.main(verbosity=2)
