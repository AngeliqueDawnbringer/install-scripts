"""Exact additive V5 source package, private disposable ordinary native tests."""
import hashlib,os,subprocess,sys,tempfile,unittest
from pathlib import Path
from api_v5_historical_wrapper import V5,V5_SIZE,V4,prior_v5_wrapper
from api_v6_historical_wrapper import prior_v6_wrapper
ROOT=Path(__file__).resolve().parent
ENV={"PATH":"/usr/bin:/bin","LANG":"C.UTF-8","PYTHONDONTWRITEBYTECODE":"1"}
PINS={'normal-roll.py': 'b3c32fb0e94d4ae61d432220be12b075940fc970e7259f307b832cc1bed1fe2b', 'normal-successor.py': 'adc0574b6e1a9ba6b8f075876ac067bf7e9e8db3281cfccaf96b757f6d7bb680', 'normal-successor-entry.py': '0fb6cff4922759d1cee2f4c550f92f896f91f012eb3fb408071bfc036e19cc5f', 'normal-controller-v5/SHA256SUMS': 'a9df4213906aa4c5fe811b38e306cbacf65c0185a9a30d0048af30f43315a6df', 'normal-controller-v5/capacity_profile.py': '8f79734136e428611dea7e92f0b5998d43135281b45fe0699a0f5356fbc8c983', 'normal-controller-v5/first_target.py': '3f913c447f37a8391adf4220a73eea62f2211ae488f3b406c1c8af9c8ac36069', 'normal-controller-v5/legacy-loader.py': '53aef2b6e13b4156fbe57e9062bf0b8c64eb6bf39dd08c36337d4da31944b088', 'normal-controller-v5/legacy-receive-base.py': '5a58d4303b743dde88211e21c6e36a9688498d26de210f804eb85f7730edfa46', 'normal-controller-v5/legacy-receive-fresh.py': 'b9aa7022112a75fdc48c77ea1458a3bab5858cf0ae517df604bbe19d7409d329', 'normal-controller-v5/normal-target-receipt.json': '7615df949ace65934c73ebd04540d360097bbc02fc525ab60de8b4611557d760', 'normal-controller-v5/normal_apply.py': 'd24b42a17f30909155271e3e69ce3a442aef76c38e402668e0282ee1f0a1c36c', 'normal-controller-v5/normal_authority.py': 'ab71c9c26dfbb7976d296781b9391d4fc2428c9713f5235b797ac478912a224d', 'normal-controller-v5/normal_builder.py': '45dc0c3581fed0b5e28197b26a0cc720118e76b0ed1bf8fd2db03e0a727c841c', 'normal-controller-v5/normal_candidate_context.py': '9b0d5fa8fe497f3149ac3ea465cf4b37127e07475f5665adf16b4dc7629605a5', 'normal-controller-v5/normal_candidate_ingress.py': 'cb41dbe5e8e0fdcf40458f430c197c2b5ebb97b36e310903992793e7c881e15d', 'normal-controller-v5/normal_candidate_v5.py': '7d2d0a2241335759f35d0e45b47fe51d48ff9e6b8cfa3767cb89c786ac4b0015', 'normal-controller-v5/normal_edge_current.py': '73422cca3b7c2fd61fcb7c78971a521c09c01a347ef499e9ccf9a23c8716fa8e', 'normal-controller-v5/normal_plan.py': 'e2554f71c38f1ec10e9cbc2604ee8cadafd44ffd20617e077fe03dce16fa63cf', 'normal-controller-v5/normal_receive.py': 'd4b71b964bee885176057a0ce491b09e3a4400196aa742b0c83c2ff5cc4bf148', 'normal-controller-v5/normal_runtime.py': 'c428b6ffed0aea2ffe96032a456e38fde3e689a03cf1b44c20c27abe2c4b511c', 'normal-controller-v5/normal_stage_recovery.py': '9d5ec0b37603902043fb3871335926b944118fb3a404c288fcc5efe6527afe8a', 'normal-controller-v5/normal_target.py': '70dc9131ffb6e8089015654d8abf6cf16d92fc9f4db931b69ac8a49a37f7ff2e', 'normal-controller-v5/receive_target.py': '0c32d9279d9ffa021cf8ba975cb1056fd9c32d13aebbfb31458183432e8be6bb'}
TESTS={'test_normal_candidate_context.py': '0c71420dfca63df15095830fb1ee559b92f09f6ac549b9fb1010c2564820b3dc', 'test_normal_candidate_ingress.py': 'fb3e8317f140b9e7efaf658fa8fddbdf42e8e0d2907bc1f80d65f3dcd445563c', 'test_normal_candidate_v5.py': '656abbd59e9ed1ee838e58e60f308a0db11e4d8b7f06df654fc9665abc8fae25', 'test_normal_dynamic_protocol.py': 'a20498aab8b9cc191d572dd176b88efebb3894edb92d76f472bfae4aa4368f95', 'test_own_settled.py': '1ad215b80b3ec5c230eb7ec66b16cd4c7147868cb2e87b6aa291c7948f0e4cfd', 'test_v5_physical.py': 'acafc92ad6ab650731a978dc034064068738d003d1a51245d2b283ce7dca4ebb'}
def sha(b):return hashlib.sha256(b).hexdigest()
def need(ok):
 if not ok:raise RuntimeError("DYNAMIC_SUCCESSOR_NATIVE_HOLD")
def unpack(base):
 raw=prior_v6_wrapper((ROOT/"install-app-route.sh").read_bytes());need(len(raw)==V5_SIZE and sha(raw)==V5);old=prior_v5_wrapper(raw);need(sha(old)==V4)
 script=base/"unpack.sh";tail=b'main "$@"\n';need(raw.endswith(tail));script.write_bytes(raw[:-len(tail)]+b'unpack_api_normal_dynamic_successor "$1"\n')
 result=subprocess.run(["/bin/bash",str(script),str(base)],env=ENV,capture_output=True,timeout=30);need((result.returncode,result.stdout,result.stderr)==(0,b"",b""))
 p=base/"normal-dynamic-successor";need(len(PINS)==23 and set(PINS)=={str(q.relative_to(p)) for q in p.rglob("*") if q.is_file()})
 for n,h in PINS.items():need(sha((p/n).read_bytes())==h)
 return raw,old,p
class NormalDynamicSuccessor(unittest.TestCase):
 def test_exact_package_wrapper_and_historical_projection(self):
  with tempfile.TemporaryDirectory() as td:
   base=Path(td);raw,old,p=unpack(base)
   self.assertEqual(prior_v5_wrapper(old),old);self.assertEqual(sha(old),V4)
   for b in (raw+b"x",raw.replace(b"--commission-normal-dynamic-successor",b"--commission-normal-dynamic-foreign",1)):
    with self.assertRaises(RuntimeError):prior_v5_wrapper(b)
   for n in ("normal-roll.py","normal-successor.py","normal-successor-entry.py"):
    b=(p/n).read_bytes();compile(b,n,"exec");self.assertIn(b"READY=True\n",b)
   for flags in (["--invalid"],["--verbose","--debug"]):
    q=subprocess.run(["/bin/bash",str(ROOT/"install-app-route.sh"),"api","--commission-normal-dynamic-successor",*flags],env=ENV,capture_output=True,timeout=30);self.assertEqual((q.returncode,q.stdout,q.stderr),(2,b"",b""))
   dispatch=base/"dispatch.sh";dispatch.write_bytes(raw.rsplit(b'main "$@"\n',1)[0]+b'api_normal_dynamic_successor() { printf "%s\\n" "$@"; }\nmain "$@"\n')
   for flags,expected in (([],b"\n"),(["--debug"],b"--debug\n"),(["--verbose"],b"--verbose\n")):
    q=subprocess.run(["/bin/bash",str(dispatch),"api","--commission-normal-dynamic-successor",*flags],env=ENV,capture_output=True,timeout=30);self.assertEqual((q.returncode,q.stdout,q.stderr),(0,expected,b""))
 def test_actual_own_successor_and_dynamic_protocol(self):
  from test_api_normal_commission_held import prepare
  source=ROOT/"api-normal-dynamic-successor-tests";need(set(TESTS)=={p.name for p in source.iterdir()});data={n:(source/n).read_bytes() for n in TESTS};need(all(sha(b)==TESTS[n] for n,b in data.items()))
  with tempfile.TemporaryDirectory() as td,prepare() as (r,_,m),m.prepare(r) as (work,_):
   base=Path(td);_,old,p=unpack(base);oldpath=base/"old-wrapper.sh";oldpath.write_bytes(old)
   fixture=base/"fixture";fixture.mkdir();pkg=p/"normal-controller-v5"
   for q in pkg.iterdir():(fixture/("PACKAGE-SHA256SUMS" if q.name=="SHA256SUMS" else q.name)).write_bytes(q.read_bytes())
   for n in ("normal-roll.py","normal-successor.py","normal-successor-entry.py"):(fixture/n).write_bytes((p/n).read_bytes())
   (fixture/"normal_successor.py").write_bytes((p/"normal-successor.py").read_bytes())
   plan=(ROOT/"api-normal-successor-tests/test_normal_plan.py").read_bytes();need(sha(plan)=="28caaeda23ff66c604ab15dbe1bd56fb37815af8789476636b70b3062978bd35");(fixture/"test_normal_plan.py").write_bytes(plan)
   for n,b in data.items():(fixture/n).write_bytes(b)
   env=dict(ENV,PYTHONPATH=str(work/"baseline"),DAWN_TEST_OLD_INSTALLER_PATH=str(oldpath))
   sets=(("test_v5_physical","test_own_settled"),("test_normal_candidate_context","test_normal_candidate_ingress","test_normal_candidate_v5","test_normal_dynamic_protocol"))
   for opt in ([],["-O"]):
    for names,count in zip(sets,(12,29)):
     q=subprocess.run([sys.executable,"-B",*opt,"-m","unittest","-q",*names],env=env,cwd=fixture,capture_output=True,timeout=120)
     self.assertEqual(q.returncode,0,q.stderr.decode(errors="replace")[-6000:]);self.assertIn(("Ran "+str(count)+" tests").encode(),q.stderr)
if __name__=="__main__":unittest.main()
