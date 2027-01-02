"""Held exact additive settled source successor and busy-defer native tests."""
import hashlib,os,subprocess,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parent
OLD='c36404c39486651313bbbbba15b9fe845d6626c7bf6fa88e037c723182121c69'
WRAPPER='c4bbbed3cfa6ff6a049c00f21c46851d9d0646e944a29ac3602a2d17eee5c317'
PINS={'normal-roll.py':'438593b485adf8a989cb6b455031a1a65e3bbbe78df38e2ae0062777bba42442','normal-controller-v3/SHA256SUMS':'67ccad2128492c7d9e1a9627bdba2c8d03ffe29a1ffc238bf152583e95a6d5fc','normal-controller-v3/normal_stage_recovery.py':'a52abecff5da78fad75eb0277e61f2492c1a9c9b6ef3ce5e5210d8e44f7e3ede','normal-successor.py':'655de29b029d3adddb2ac1a63544d94e1d0b05a42d1029849f82cc0272257401','normal-successor-entry.py':'3ec15f8576423485eb3b54ad6cf357ce31f07376fa856fd86f6dcc235aadd99a'}
TEST={'test_settled_phase.py':'e5fad181c7da706c00e33d6c1e8043a216cd6d56fb85a6824cd4b6373f1d094c','test_settled_physical.py':'0f359064b28342af73c1bbdfb9cdad74ac9857f5ef605dd3e5788736596361ca','test_api_lock_defer.py':'8b22731d7f4b937d3e8743e1946fdd8cdffc11d8589fb9d10bf86b4795e52a96'}
ENV={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8','PYTHONDONTWRITEBYTECODE':'1'}
def sha(b):return hashlib.sha256(b).hexdigest()
def need(x):
 if not x:raise RuntimeError('SETTLED_SUCCESSOR_NATIVE_HOLD')
def prior_settled_wrapper(b):
 need(sha(b)==WRAPPER)
 a=b.index(b'unpack_api_normal_settled_successor() {\n');z=b.index(b'main() {\n',a)
 branch=b'    if [[ ${1-} = api && ${2-} = --commission-normal-settled-successor ]]; then\n        shift 2\n        api_normal_settled_successor "$@"\n        return\n    fi\n'
 need(b.count(branch)==1)
 old=(b[:a]+b[z:]).replace(branch,b'',1);need(sha(old)==OLD);return old
def unpack(base):
 raw=(ROOT/'install-app-route.sh').read_bytes();prior_settled_wrapper(raw)
 fixture=base/'unpack.sh';fixture.write_bytes(raw.rsplit(b'main "$@"\n',1)[0]+b'unpack_api_normal_settled_successor "$1"\nunpack_api_normal_successor "$1"\n')
 result=subprocess.run(['/bin/bash',str(fixture),str(base)],env=ENV,capture_output=True,timeout=30);need(result.returncode==0 and not result.stdout and not result.stderr)
 package=base/'normal-settled-successor';p=package/'normal-controller-v3';manifest=(p/'SHA256SUMS').read_bytes()
 rows=dict(PINS)
 for line in manifest.decode('ascii').splitlines():
  h,n=line.split('  ',1);path='normal-controller-v3/'+n;need(path not in rows or rows[path]==h);rows[path]=h
 need(len(rows)==19 and set(rows)=={str(q.relative_to(package)) for q in package.rglob('*') if q.is_file()})
 for n,h in rows.items():need(sha((package/n).read_bytes())==h)
 return raw,package
def test_sources():
 p=ROOT/'api-normal-settled-successor-tests';need(set(TEST)=={q.name for q in p.iterdir()})
 result={n:(p/n).read_bytes() for n in TEST};need(all(sha(b)==TEST[n] for n,b in result.items()));return result
class NormalSettledSuccessor(unittest.TestCase):
 def test_exact_held_wrapper_and_runtime_delta(self):
  with tempfile.TemporaryDirectory() as td:
   base=Path(td);raw,p=unpack(base)
   for n in ('normal-successor.py','normal-successor-entry.py'):
    b=(p/n).read_bytes();compile(b,n,'exec');self.assertIn(b'READY=False\n',b)
   prior=base/'normal-successor';self.assertEqual((prior/'normal-controller-v2/normal_stage_recovery.py').read_bytes(),(p/'normal-controller-v3/normal_stage_recovery.py').read_bytes())
   for n in (p/'normal-controller-v3').iterdir():
    if n.name not in ('SHA256SUMS','normal_runtime.py','normal_receive.py'):self.assertEqual(n.read_bytes(),(prior/'normal-controller-v2'/n.name).read_bytes())
   self.assertEqual((p/'normal-controller-v3/normal_runtime.py').read_bytes(),(prior/'normal-controller-v2/normal_runtime.py').read_bytes().replace(b'normal-controller-v2',b'normal-controller-v3',1))
   result=subprocess.run(['/bin/bash',str(ROOT/'install-app-route.sh'),'api','--commission-normal-settled-successor'],env=ENV,capture_output=True,timeout=30)
   self.assertEqual((result.returncode,result.stdout,result.stderr),(1,b'',b'HOLD_API_NORMAL_SETTLED_SUCCESSOR_NOT_COMMISSIONED; no source, role or timer action\n'))
 def test_actual_settled_source_and_busy(self):
  from test_api_normal_commission_held import prepare
  data=test_sources()
  with tempfile.TemporaryDirectory() as td,prepare() as (r,_,m),m.prepare(r) as (work,_):
   base=Path(td);raw,p=unpack(base);(base/'old-wrapper.sh').write_bytes(prior_settled_wrapper(raw))
   plan=(ROOT/'api-normal-successor-tests/test_normal_plan.py').read_bytes();need(sha(plan)=='28caaeda23ff66c604ab15dbe1bd56fb37815af8789476636b70b3062978bd35')
   (p/'test_normal_plan.py').write_bytes(plan)
   for n in ('test_settled_phase.py','test_settled_physical.py'):(p/n).write_bytes(data[n])
   env=dict(ENV,PYTHONPATH=str(base/'normal-successor/normal-controller-v2')+':'+str(work/'baseline'),DAWN_TEST_OLD_INSTALLER_PATH=str(base/'old-wrapper.sh'))
   for opt in ([],['-O']):
    result=subprocess.run(['/usr/bin/python3','-B',*opt,'-m','unittest','discover','-s',str(p),'-p','test_settled*.py'],cwd=p,env=env,capture_output=True,timeout=90)
    self.assertEqual(result.returncode,0,result.stderr.decode(errors='replace')[-6000:]);self.assertIn(b'Ran 12 tests',result.stderr)
   busy=base/'busy';busy.mkdir();(busy/'normal-roll.py').write_bytes((p/'normal-roll.py').read_bytes());(busy/'normal_receive.py').write_bytes((p/'normal-controller-v3/normal_receive.py').read_bytes());(busy/'test_api_lock_defer.py').write_bytes(data['test_api_lock_defer.py'])
   for opt in ([],['-O']):
    result=subprocess.run(['/usr/bin/python3','-B',*opt,str(busy/'test_api_lock_defer.py')],cwd=busy,env=ENV,capture_output=True,timeout=30)
    self.assertEqual(result.returncode,0,result.stderr.decode(errors='replace')[-6000:]);self.assertIn(b'Ran 2 tests',result.stderr)
   # Every unchanged recovery/state/route journal fixture also executes
   # against the new runtime package, not only the old embedded source.
   runtime=base/'tests';runtime.mkdir();candidate=base/'candidate';candidate.mkdir()
   (candidate/'normal-roll.py').write_bytes((p/'normal-roll.py').read_bytes())
   # Historical recovery fixture reads the target receipt at its original
   # exact path; only the disposable projection uses the historical name.
   historical=candidate/'normal-controller-v1';historical.mkdir()
   receipt=(p/'normal-controller-v3/normal-target-receipt.json').read_bytes();need(sha(receipt)=='7615df949ace65934c73ebd04540d360097bbc02fc525ab60de8b4611557d760')
   (historical/'normal-target-receipt.json').write_bytes(receipt)
   old_tests={'test_normal_lifecycle.py':'3ebbb80474b4b3da303c704cf56204d539efa3c09c7f4c4f113602b87c87c3c4','test_normal_plan.py':'28caaeda23ff66c604ab15dbe1bd56fb37815af8789476636b70b3062978bd35','test_partial_recovery.py':'ab7c590b921cf3ff3f0d170488f889b89fa66dd2fb5aeb47101e0f59f6f9b999','test_runtime_progress.py':'9b7e86affc1c848d4807609e1272f494b0dcc30eff489f96814825e08c043758'}
   for n,h in old_tests.items():
    raw=(ROOT/'api-normal-successor-tests'/n).read_bytes();need(sha(raw)==h);(runtime/n).write_bytes(raw)
   env=dict(ENV,PYTHONPATH=str(p/'normal-controller-v3')+':'+str(work/'baseline'))
   for opt in ([],['-O']):
    result=subprocess.run(['/usr/bin/python3','-B',*opt,'-m','unittest','discover','-s',str(runtime),'-p','test_*.py'],cwd=runtime,env=env,capture_output=True,timeout=90)
    self.assertEqual(result.returncode,0,result.stderr.decode(errors='replace')[-6000:]);self.assertIn(b'Ran 24 tests',result.stderr)
if __name__=='__main__':unittest.main()
