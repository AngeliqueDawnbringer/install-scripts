"""Exact v4 source-only successor and dynamic authenticated runtime adapter."""
import hashlib,os,subprocess,tempfile,unittest
from pathlib import Path
from api_v5_historical_wrapper import prior_v5_wrapper
ROOT=Path(__file__).resolve().parent
OLD='9602b263492132d6181d4bf33ff4566a97bde4ef72ca007bbd2f8543f53a97e6'
WRAPPER='6ce24ca957455b678700c117e274c7b98a0afbe9ad721ae0e35520c35184e57a'
WRAPPER_SIZE=2275621
ENV={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8','PYTHONDONTWRITEBYTECODE':'1'}
PINS={'normal-roll.py':'f7f1495f1e62f7edfd6903509fbd15f45908d5371d27ce5fc3fe5b5e265f1096','normal-successor.py':'bd0c285a407dd5228a9918046807b13da3b432f64365d8c7ebd12b960a9d851f','normal-successor-entry.py':'04b057af262224abb36ba63f572df8aa7fe707c27c153754fdc5691e64408448','normal-controller-v4/SHA256SUMS':'2aa064a40df1182853944b17489fa785969b6cd768c1ac34b33560b52a5dec01'}
TEST={'actual_old_loader_replay.py':'bf6af4e328771de176908375858eb8d10429b63a243ba5c8cd0477cda09b1300','test_v4_physical.py':'2e23aeb9f3f7c0e17bdfb649a8dafa0cd7bb3d3d17ef96ac1458dd1b47a56732','test_own_settled.py':'8bed189e92e49b8054031b99c9903c9e8c16315d2fcc22ec56ebbfc9db2d2d2c','test_dynamic_child.py':'82c81a973f2d907efc266e2a0e39ac0a537160587194dcb5002a501066ef5fb4'}
def sha(b):return hashlib.sha256(b).hexdigest()
def need(x):
 if not x:raise RuntimeError('INDEPENDENT_SUCCESSOR_NATIVE_HOLD')
def prior_independent_wrapper(b):
 b=prior_v5_wrapper(b)
 need(type(b) is bytes and len(b)==WRAPPER_SIZE and sha(b)==WRAPPER)
 a=b.index(b'\nunpack_api_normal_independent_successor() {\n')
 z=b.index(b'\nmain() {\n',a)
 branch=b'    if [[ ${1-} = api && ${2-} = --commission-normal-independent-successor ]]; then\n        shift 2\n        api_normal_independent_successor "$@"\n        return\n    fi\n'
 need(b.count(branch)==1)
 old=(b[:a]+b[z:]).replace(branch,b'',1)
 need(sha(old)==OLD);return old
def unpack(base):
 raw=prior_v5_wrapper((ROOT/'install-app-route.sh').read_bytes());old=prior_independent_wrapper(raw)
 fixture=base/'unpack.sh';fixture.write_bytes(raw.rsplit(b'main "$@"\n',1)[0]+b'unpack_api_normal_independent_successor "$1"\nunpack_api_normal_settled_successor "$1"\n')
 q=subprocess.run(['/bin/bash',str(fixture),str(base)],env=ENV,capture_output=True,timeout=30);need((q.returncode,q.stdout,q.stderr)==(0,b'',b''))
 p=base/'normal-independent-successor';pins=dict(PINS)
 for line in (p/'normal-controller-v4/SHA256SUMS').read_text().splitlines():
  h,n=line.split('  ',1);name='normal-controller-v4/'+n;need(name not in pins);pins[name]=h
 need(len(pins)==20 and set(pins)=={str(q.relative_to(p)) for q in p.rglob('*') if q.is_file()})
 for n,h in pins.items():need(sha((p/n).read_bytes())==h)
 return raw,old,p
def sources():
 p=ROOT/'api-normal-independent-successor-tests';need(set(TEST)=={x.name for x in p.iterdir()})
 result={n:(p/n).read_bytes() for n in TEST};need(all(sha(b)==TEST[n] for n,b in result.items()));return result
class NormalIndependentSuccessor(unittest.TestCase):
 def test_exact_enabled_additive_source(self):
  with tempfile.TemporaryDirectory() as td:
   base=Path(td);raw,old,p=unpack(base)
   for n in ('normal-roll.py','normal-successor.py','normal-successor-entry.py'):
    b=(p/n).read_bytes();compile(b,n,'exec');self.assertIn(b'READY=True\n',b)
   prior=base/'normal-settled-successor/normal-controller-v3'
   package=p/'normal-controller-v4'
   for n in package.iterdir():
    if n.name not in ('SHA256SUMS','normal_runtime.py','normal_plan.py','normal_edge_current.py'):self.assertEqual(n.read_bytes(),(prior/n.name).read_bytes())
   for flags in (['--invalid'],['--verbose','--debug']):
    q=subprocess.run(['/bin/bash',str(ROOT/'install-app-route.sh'),'api','--commission-normal-independent-successor',*flags],env=ENV,capture_output=True,timeout=30);self.assertEqual((q.returncode,q.stdout,q.stderr),(2,b'',b''))
   dispatch=base/'dispatch.sh';dispatch.write_bytes(raw.rsplit(b'main "$@"\n',1)[0]+b'api_normal_independent_successor() { printf "%s\\n" "$@"; }\nmain "$@"\n')
   for flags,expected in (([],b'\n'),(['--debug'],b'--debug\n'),(['--verbose'],b'--verbose\n')):
    q=subprocess.run(['/bin/bash',str(dispatch),'api','--commission-normal-independent-successor',*flags],env=ENV,capture_output=True,timeout=30);self.assertEqual((q.returncode,q.stdout,q.stderr),(0,expected,b''))
 def test_actual_old_loader(self):
  with tempfile.TemporaryDirectory() as td:
   base=Path(td);_,old,p=unpack(base);data=sources()
   path=base/'old-wrapper.sh';path.write_bytes(old);replay=base/'replay.py';replay.write_bytes(data['actual_old_loader_replay.py'])
   for opt in ([],['-O']):
    for flag in ('none','--debug','--verbose','--unfixed','--error'):
     q=subprocess.run(['/usr/bin/python3','-BI',*opt,str(replay),str(path),str(p/'normal-successor-entry.py'),flag],env=ENV,capture_output=True,timeout=30)
     self.assertEqual((q.returncode,q.stdout,q.stderr),(0,b'ACTUAL_SIGNED_OLD_LOADER_PASS\n',b''))
 def test_actual_own_and_runtime_proof(self):
  from test_api_normal_commission_held import prepare
  data=sources()
  with tempfile.TemporaryDirectory() as td,prepare() as (r,_,m),m.prepare(r) as (work,_):
   base=Path(td);_,old,p=unpack(base);oldpath=base/'old-wrapper.sh';oldpath.write_bytes(old)
   plan=(ROOT/'api-normal-successor-tests/test_normal_plan.py').read_bytes();need(sha(plan)=='28caaeda23ff66c604ab15dbe1bd56fb37815af8789476636b70b3062978bd35')
   (p/'test_normal_plan.py').write_bytes(plan)
   package=p/'normal-controller-v4';oldpackage=base/'normal-settled-successor/normal-controller-v3'
   for n in ('normal_runtime.py','normal_plan.py','normal_edge_current.py'):(p/n).write_bytes((package/n).read_bytes())
   (p/'PACKAGE-SHA256SUMS').write_bytes((package/'SHA256SUMS').read_bytes())
   (p/'normal_successor.py').write_bytes((p/'normal-successor.py').read_bytes())
   for n in ('test_v4_physical.py','test_own_settled.py','test_dynamic_child.py'):(p/n).write_bytes(data[n])
   env=dict(ENV,PYTHONPATH=str(oldpackage)+':'+str(work/'baseline'),DAWN_TEST_OLD_INSTALLER_PATH=str(oldpath))
   for opt in ([],['-O']):
    for name,count in (('test_v4_physical.py',8),('test_own_settled.py',2),('test_dynamic_child.py',3)):
     q=subprocess.run(['/usr/bin/python3','-B',*opt,str(p/name)],cwd=p,env=env,capture_output=True,timeout=90)
     self.assertEqual(q.returncode,0,q.stderr.decode(errors='replace')[-6000:]);self.assertIn(('Ran '+str(count)+' tests').encode(),q.stderr)
   runtime=base/'tests';runtime.mkdir();candidate=base/'candidate';candidate.mkdir()
   (candidate/'normal-roll.py').write_bytes((p/'normal-roll.py').read_bytes());historical=candidate/'normal-controller-v1';historical.mkdir()
   receipt=(package/'normal-target-receipt.json').read_bytes();need(sha(receipt)=='7615df949ace65934c73ebd04540d360097bbc02fc525ab60de8b4611557d760');(historical/'normal-target-receipt.json').write_bytes(receipt)
   old_tests={'test_normal_lifecycle.py':'3ebbb80474b4b3da303c704cf56204d539efa3c09c7f4c4f113602b87c87c3c4','test_normal_plan.py':'28caaeda23ff66c604ab15dbe1bd56fb37815af8789476636b70b3062978bd35','test_partial_recovery.py':'ab7c590b921cf3ff3f0d170488f889b89fa66dd2fb5aeb47101e0f59f6f9b999','test_runtime_progress.py':'9b7e86affc1c848d4807609e1272f494b0dcc30eff489f96814825e08c043758'}
   for n,h in old_tests.items():
    b=(ROOT/'api-normal-successor-tests'/n).read_bytes();need(sha(b)==h);(runtime/n).write_bytes(b)
   env=dict(ENV,PYTHONPATH=str(package)+':'+str(work/'baseline'))
   for opt in ([],['-O']):
    q=subprocess.run(['/usr/bin/python3','-B',*opt,'-m','unittest','discover','-s',str(runtime),'-p','test_*.py'],cwd=runtime,env=env,capture_output=True,timeout=90)
    self.assertEqual(q.returncode,0,q.stderr.decode(errors='replace')[-6000:]);self.assertIn(b'Ran 24 tests',q.stderr)
if __name__=='__main__':unittest.main()
