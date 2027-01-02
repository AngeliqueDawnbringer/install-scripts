"""Exact additive #132 successor; ordinary disposable source tests only."""
import hashlib,os,re,subprocess,tempfile,types,unittest,sys,ast,contextlib,io
from pathlib import Path
from api_v5_historical_wrapper import prior_v5_wrapper
from test_api_normal_settled_successor import prior_settled_wrapper
from unittest.mock import patch
ROOT=Path(__file__).resolve().parent
OLD='be09d4018d4d24d6b7b2a15c231d1e8c4639a5410b15ae2d1662877b38ce7523'
WRAPPER='6ce24ca957455b678700c117e274c7b98a0afbe9ad721ae0e35520c35184e57a'
PIN={'normal-roll.py':'7147cc21a78e8578779442c8d5b890be72c24ab08635f940c8f62072a524670c','normal-controller-v2/SHA256SUMS':'250048301473c7accf8544336d6c491c0490602e23da6bff2585568052f45de8','normal-controller-v2/normal_stage_recovery.py':'a52abecff5da78fad75eb0277e61f2492c1a9c9b6ef3ce5e5210d8e44f7e3ede','normal-successor.py':'5f1b2e1467575dfcb9c0ac5923dac48419e559d537f7e3a0f61eacf65e90c8fb','normal-successor-entry.py':'b1457c4cf469804bb1676eb18c9d142831e1db6239d6db593e5652829cbe4937'}
TEST={'actual_installed_loader_replay.py':'212937ec9a7b1805a583fff27ac99b3c8a7bd634a22dfcf4f92895ebecaba418','test_successor.py':'7a32cb7f36cb0f4336316fdf4510a185c662040703215b8dd63b5658d604c9e9','test_successor_physical.py':'ba115a725fcbf5e0ff824314d2771fe7aece67be7185527dc8775d02679dc52d','test_normal_lifecycle.py':'3ebbb80474b4b3da303c704cf56204d539efa3c09c7f4c4f113602b87c87c3c4','test_normal_plan.py':'28caaeda23ff66c604ab15dbe1bd56fb37815af8789476636b70b3062978bd35','test_partial_recovery.py':'ab7c590b921cf3ff3f0d170488f889b89fa66dd2fb5aeb47101e0f59f6f9b999','test_runtime_progress.py':'9b7e86affc1c848d4807609e1272f494b0dcc30eff489f96814825e08c043758'}
def sha(b):return hashlib.sha256(b).hexdigest()
def need(x):
 if not x:raise RuntimeError('SUCCESSOR_NATIVE_PACKAGE_HOLD')
def prior_wrapper(b):
 b=prior_v5_wrapper(b)
 need(sha(b)==WRAPPER);b=prior_settled_wrapper(b)
 a=b.index(b'unpack_api_normal_successor() {\n');z=b.index(b'main() {\n',a)
 branch=b'    if [[ ${1-} = api && ${2-} = --commission-normal-successor ]]; then\n        shift 2\n        api_normal_successor "$@"\n        return\n    fi\n'
 need(b.count(branch)==1)
 old=(b[:a]+b[z:]).replace(branch,b'',1);need(sha(old)==OLD);return old
ENV={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8','PYTHONDONTWRITEBYTECODE':'1'}
def unpack(base):
 raw=prior_v5_wrapper((ROOT/'install-app-route.sh').read_bytes());prior_wrapper(raw)
 fixture=base/'unpack.sh';fixture.write_bytes(raw.rsplit(b'main "$@"\n',1)[0]+b'unpack_api_normal_successor "$1"\nunpack_api_normal_commission_held "$1"\n')
 result=subprocess.run(['/bin/bash',str(fixture),str(base)],env=ENV,capture_output=True,timeout=30);need(result.returncode==0 and not result.stdout and not result.stderr)
 package=base/'normal-successor';p=package/'normal-controller-v2';manifest=(p/'SHA256SUMS').read_bytes()
 rows=dict(PIN)
 for line in manifest.decode('ascii').splitlines():
  h,n=line.split('  ',1);path='normal-controller-v2/'+n;need(path not in rows or rows[path]==h);rows[path]=h
 need(len(rows)==19 and set(rows)=={str(q.relative_to(package)) for q in package.rglob('*') if q.is_file()})
 for n,h in rows.items():need(sha((package/n).read_bytes())==h)
 return raw,package
def test_sources():
 p=ROOT/'api-normal-successor-tests';need(set(TEST)=={q.name for q in p.iterdir()})
 result={n:(p/n).read_bytes() for n in TEST};need(all(sha(b)==TEST[n] for n,b in result.items()));return result
class NormalSuccessor(unittest.TestCase):
 def test_exact_additive_unpack_and_dispatch(self):
  with tempfile.TemporaryDirectory() as td:
   base=Path(td);raw,p=unpack(base)
   for n in ('normal-roll.py','normal-successor.py','normal-successor-entry.py','normal-controller-v2/normal_stage_recovery.py'):
    b=(p/n).read_bytes();compile(b,n,'exec');self.assertIn(b'READY=True\n',b)
   old=prior_wrapper(raw);self.assertEqual(sha(old),OLD)
   # Actual wrapper rejects invalid argv before any privileged path.
   q=subprocess.run(['/bin/bash',str(ROOT/'install-app-route.sh'),'api','--commission-normal-successor','--invalid'],env=ENV,capture_output=True,timeout=30);self.assertEqual((q.returncode,q.stdout,q.stderr),(2,b'',b''))
   # Explicit dispatch only; replace call body in fixture, never invoke host.
   dispatch=base/'dispatch.sh';dispatch.write_bytes(raw.rsplit(b'main "$@"\n',1)[0]+b'api_normal_successor() { printf "%s\\n" "$@"; }\nmain "$@"\n')
   q=subprocess.run(['/bin/bash',str(dispatch),'api','--commission-normal-successor','--debug'],env=ENV,capture_output=True,timeout=30);self.assertEqual((q.returncode,q.stdout,q.stderr),(0,b'--debug\n',b''))
 def test_safe_diagnostic_stage_and_reason(self):
  with tempfile.TemporaryDirectory() as td:
   _,p=unpack(Path(td));path=p/'normal-successor-entry.py';m=types.ModuleType('fixture_successor_entry');m.__file__=str(path)
   exec(compile(path.read_bytes(),str(path),'exec'),m.__dict__)
   with contextlib.redirect_stdout(io.StringIO()) as out:m.stage('INSTALLED_PACKAGE')
   self.assertEqual(out.getvalue(),'API_NORMAL_SUCCESSOR_STAGE INSTALLED_PACKAGE\n')
   self.assertIn('stage=INSTALLED_PACKAGE reason=API_NORMAL_SUCCESSOR_OLD_PACKAGE',m.failure(RuntimeError('API_NORMAL_SUCCESSOR_OLD_PACKAGE')))
   for exc in (RuntimeError('PRIVATE-VALUE'),ValueError('PRIVATE-VALUE'),subprocess.CalledProcessError(1,['PRIVATE-VALUE'],output=b'PRIVATE-VALUE',stderr=b'PRIVATE-VALUE')):
    result=m.failure(exc);self.assertNotIn('PRIVATE-VALUE',result);self.assertIn('no role or timer action',result)
   try:exec(compile("raise KeyError('PRIVATE-VALUE')",'canonical-roll.py','exec'),{})
   except KeyError as exc:
    result=m.failure(exc);self.assertIn('where=canonical-roll.py:1',result);self.assertNotIn('PRIVATE-VALUE',result)
   with self.assertRaises(RuntimeError):m.stage('PRIVATE-VALUE')
 def test_actual_installed_loader_argv_scope(self):
  with tempfile.TemporaryDirectory() as td:
   base=Path(td);raw,p=unpack(base);data=test_sources()
   old=base/'old-wrapper.sh';old.write_bytes(prior_wrapper(raw))
   replay=base/'actual_installed_loader_replay.py';replay.write_bytes(data[replay.name])
   for opt in ([],['-O']):
    for mode in ('none','--debug','--verbose','--unfixed','--error'):
     q=subprocess.run(['/usr/bin/python3','-BI',*opt,str(replay),str(old),str(p/'normal-successor-entry.py'),mode],env=ENV,capture_output=True,timeout=30)
     self.assertEqual((q.returncode,q.stdout,q.stderr),(0,b'ACTUAL_SIGNED_OLD_LOADER_PASS\n',b''))
 def test_actual_enabled_source_and_recovery(self):
  from test_api_normal_commission_held import prepare
  data=test_sources()
  with tempfile.TemporaryDirectory() as td,prepare() as (r,_,m),m.prepare(r) as (work,_):
   base=Path(td);raw,p=unpack(base)
   (base/'old-wrapper.sh').write_bytes(prior_wrapper(raw))
   for n in ('test_successor.py','test_successor_physical.py'):(p/n).write_bytes(data[n])
   env=dict(ENV,PYTHONPATH=str(base/'normal-commission/normal-controller-v1')+':'+str(work/'baseline'),DAWN_TEST_OLD_INSTALLER_PATH=str(base/'old-wrapper.sh'))
   for opt in ([],['-O']):
    result=subprocess.run(['/usr/bin/python3','-B',*opt,'-m','unittest','discover','-s',str(p),'-p','test_successor*.py'],cwd=p,env=env,capture_output=True,timeout=90)
    self.assertEqual(result.returncode,0,result.stderr.decode(errors='replace')[-6000:]);self.assertIn(b'Ran 13 tests',result.stderr)
   tests=base/'tests';tests.mkdir();candidate=base/'candidate';candidate.mkdir()
   (candidate/'normal-roll.py').write_bytes((p/'normal-roll.py').read_bytes())
   (candidate/'normal-controller-v1').mkdir()
   (candidate/'normal-controller-v1/normal-target-receipt.json').write_bytes((p/'normal-controller-v2/normal-target-receipt.json').read_bytes())
   for n in TEST:
    if n.startswith('test_') and not n.startswith('test_successor'):(tests/n).write_bytes(data[n])
   env=dict(ENV,PYTHONPATH=str(p/'normal-controller-v2')+':'+str(work/'baseline'))
   for opt in ([],['-O']):
    result=subprocess.run(['/usr/bin/python3','-B',*opt,'-m','unittest','discover','-s',str(tests),'-p','test_*.py'],cwd=tests,env=env,capture_output=True,timeout=90)
    self.assertEqual(result.returncode,0,result.stderr.decode(errors='replace')[-6000:]);self.assertIn(b'Ran 24 tests',result.stderr)
if __name__=='__main__':unittest.main()
