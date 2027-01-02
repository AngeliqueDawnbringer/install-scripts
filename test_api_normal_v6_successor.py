"""Distinct V6 package, held public mode and ordinary native isolated successors."""
import hashlib,os,subprocess,sys,tempfile,unittest
from pathlib import Path
from api_v6_historical_wrapper import V6,V6_SIZE,V5,prior_v6_wrapper
from api_v5_historical_wrapper import V4,prior_v5_wrapper
from test_api_normal_dynamic_successor import TESTS,ENV
ROOT=Path(__file__).resolve().parent
PINS={'normal-controller-v6/SHA256SUMS': '4f1024f911dd406a365edcab5887229f0779bef80aace69a00a0504c6c1f8344', 'normal-controller-v6/capacity_profile.py': '8f79734136e428611dea7e92f0b5998d43135281b45fe0699a0f5356fbc8c983', 'normal-controller-v6/first_target.py': '3f913c447f37a8391adf4220a73eea62f2211ae488f3b406c1c8af9c8ac36069', 'normal-controller-v6/legacy-loader.py': '53aef2b6e13b4156fbe57e9062bf0b8c64eb6bf39dd08c36337d4da31944b088', 'normal-controller-v6/legacy-receive-base.py': '5a58d4303b743dde88211e21c6e36a9688498d26de210f804eb85f7730edfa46', 'normal-controller-v6/legacy-receive-fresh.py': 'b9aa7022112a75fdc48c77ea1458a3bab5858cf0ae517df604bbe19d7409d329', 'normal-controller-v6/normal-target-receipt.json': '7615df949ace65934c73ebd04540d360097bbc02fc525ab60de8b4611557d760', 'normal-controller-v6/normal_apply.py': 'd24b42a17f30909155271e3e69ce3a442aef76c38e402668e0282ee1f0a1c36c', 'normal-controller-v6/normal_authority.py': 'ab71c9c26dfbb7976d296781b9391d4fc2428c9713f5235b797ac478912a224d', 'normal-controller-v6/normal_builder.py': '45dc0c3581fed0b5e28197b26a0cc720118e76b0ed1bf8fd2db03e0a727c841c', 'normal-controller-v6/normal_candidate_context.py': '9b0d5fa8fe497f3149ac3ea465cf4b37127e07475f5665adf16b4dc7629605a5', 'normal-controller-v6/normal_candidate_ingress.py': 'cb41dbe5e8e0fdcf40458f430c197c2b5ebb97b36e310903992793e7c881e15d', 'normal-controller-v6/normal_candidate_v5.py': '7d2d0a2241335759f35d0e45b47fe51d48ff9e6b8cfa3767cb89c786ac4b0015', 'normal-controller-v6/normal_edge_current.py': '73422cca3b7c2fd61fcb7c78971a521c09c01a347ef499e9ccf9a23c8716fa8e', 'normal-controller-v6/normal_plan.py': 'e2554f71c38f1ec10e9cbc2604ee8cadafd44ffd20617e077fe03dce16fa63cf', 'normal-controller-v6/normal_receive.py': '79450a9e1880f696663611b1ddb2764000cc607588a6e31fb7967eb098d1079a', 'normal-controller-v6/normal_runtime.py': '424ae3ac4fd88be6dacd6af7e37fbdfff7bc9f11a0ed032fb718a435f8050894', 'normal-controller-v6/normal_stage_recovery.py': '9d5ec0b37603902043fb3871335926b944118fb3a404c288fcc5efe6527afe8a', 'normal-controller-v6/normal_target.py': '70dc9131ffb6e8089015654d8abf6cf16d92fc9f4db931b69ac8a49a37f7ff2e', 'normal-controller-v6/receive_target.py': '0c32d9279d9ffa021cf8ba975cb1056fd9c32d13aebbfb31458183432e8be6bb', 'normal-roll.py': '357713367b42aae2a8e8751fcf034a41f6fdea5359fc0549443a5ee004f1e11a', 'normal-successor-entry.py': 'd16ecdbe2bf6c5c86b73a9293ea9aad0746f37765fef55ee2c5ec9843bdc2b7d', 'normal-successor.py': 'f3522a4b4b4f0c4b744c6e9a3b4ec3f63e02c8b5b673981aa87d8c997c3b68e8'}
PHYSICAL_PIN="53bb2ef5c63f794ddae33ba848cba6720f826d3ca80e9fc68c4027f533e769b2"
def sha(b):return hashlib.sha256(b).hexdigest()
def need(ok):
 if not ok:raise RuntimeError("V6_SUCCESSOR_NATIVE_HOLD")
def unpack(base):
 raw=(ROOT/"install-app-route.sh").read_bytes();need(len(raw)==V6_SIZE and sha(raw)==V6);v5=prior_v6_wrapper(raw);v4=prior_v5_wrapper(v5);need(sha(v5)==V5 and sha(v4)==V4)
 script=base/"unpack.sh";tail=b'main "$@"\n';need(raw.endswith(tail));script.write_bytes(raw[:-len(tail)]+b'unpack_api_normal_v6_successor "$1"\n')
 result=subprocess.run(["/bin/bash",str(script),str(base)],env=ENV,capture_output=True,timeout=30);need((result.returncode,result.stdout,result.stderr)==(0,b"",b""))
 p=base/"normal-v6-successor";need(len(PINS)==23 and set(PINS)=={str(q.relative_to(p)) for q in p.rglob("*") if q.is_file()})
 for n,h in PINS.items():need(sha((p/n).read_bytes())==h)
 return raw,v5,v4,p
class NormalV6Successor(unittest.TestCase):
 def test_exact_package_wrapper_and_enabled_dispatch_scope(self):
  with tempfile.TemporaryDirectory() as td:
   raw,v5,v4,p=unpack(Path(td));self.assertEqual(prior_v6_wrapper(v5),v5);self.assertEqual(prior_v5_wrapper(raw),v4)
   for b in (raw+b"x",raw.replace(b"--commission-normal-v6-successor",b"--commission-normal-v6-foreign",1)):
    with self.assertRaises(RuntimeError):prior_v6_wrapper(b)
   for n in ("normal-roll.py","normal-successor.py","normal-successor-entry.py"):
    b=(p/n).read_bytes();compile(b,n,"exec");self.assertIn(b"READY=True\n",b)
   for flags in (["--invalid"],["--verbose","--debug"]):
    q=subprocess.run(["/bin/bash",str(ROOT/"install-app-route.sh"),"api","--commission-normal-v6-successor",*flags],env=ENV,capture_output=True,timeout=30);self.assertEqual((q.returncode,q.stdout,q.stderr),(2,b"",b""))
   # Intercept the exact dispatch function only; never execute the local root installer.
   dispatch=Path(td)/"dispatch.sh";dispatch.write_bytes(raw.rsplit(b'main "$@"\n',1)[0]+b'api_normal_v6_successor() { printf "%s\\n" "$@"; }\nmain "$@"\n')
   for flags,expected in (([],b"\n"),(["--debug"],b"--debug\n"),(["--verbose"],b"--verbose\n")):
    q=subprocess.run(["/bin/bash",str(dispatch),"api","--commission-normal-v6-successor",*flags],env=ENV,capture_output=True,timeout=30);self.assertEqual((q.returncode,q.stdout,q.stderr),(0,expected,b""))
 def test_actual_all_predecessors_and_dynamic_protocol(self):
  from test_api_normal_commission_held import prepare
  source=ROOT/"api-normal-v6-successor-tests";need({p.name for p in source.iterdir()}=={"test_v6_physical.py"});physical=(source/"test_v6_physical.py").read_bytes();need(sha(physical)==PHYSICAL_PIN)
  oldtests=ROOT/"api-normal-dynamic-successor-tests";need(set(TESTS)=={p.name for p in oldtests.iterdir()});data={n:(oldtests/n).read_bytes() for n in TESTS if n!="test_v5_physical.py"};need(all(sha(b)==TESTS[n] for n,b in data.items()))
  with tempfile.TemporaryDirectory() as td,prepare() as (r,_,m),m.prepare(r) as (work,_):
   base=Path(td);_,v5,v4,p=unpack(base);paths={"v4":base/"prior-v4.sh","v5":base/"prior-v5.sh"};paths["v4"].write_bytes(v4);paths["v5"].write_bytes(v5)
   fixture=base/"fixture";fixture.mkdir();pkg=p/"normal-controller-v6"
   for q in pkg.iterdir():(fixture/("PACKAGE-SHA256SUMS" if q.name=="SHA256SUMS" else q.name)).write_bytes(q.read_bytes())
   for n in ("normal-roll.py","normal-successor.py","normal-successor-entry.py"):(fixture/n).write_bytes((p/n).read_bytes())
   (fixture/"normal_successor.py").write_bytes((p/"normal-successor.py").read_bytes());(fixture/"test_v6_physical.py").write_bytes(physical)
   plan=(ROOT/"api-normal-successor-tests/test_normal_plan.py").read_bytes();need(sha(plan)=="28caaeda23ff66c604ab15dbe1bd56fb37815af8789476636b70b3062978bd35");(fixture/"test_normal_plan.py").write_bytes(plan)
   for n,b in data.items():(fixture/n).write_bytes(b)
   for opt in ([],["-O"]):
    for version in ("v2","v3","v4","v5"):
     env=dict(ENV,PYTHONPATH=str(work/"baseline"),DAWN_TEST_OLD_RELEASE=version,DAWN_TEST_OLD_INSTALLER_PATH=str(paths["v5" if version=="v5" else "v4"]))
     q=subprocess.run([sys.executable,"-B",*opt,"-m","unittest","-q","test_v6_physical","test_own_settled"],env=env,cwd=fixture,capture_output=True,timeout=120)
     self.assertEqual(q.returncode,0,q.stderr.decode(errors="replace")[-6000:]);self.assertIn(b"Ran 16 tests",q.stderr)
    q=subprocess.run([sys.executable,"-B",*opt,"-m","unittest","-q","test_normal_candidate_context","test_normal_candidate_ingress","test_normal_candidate_v5","test_normal_dynamic_protocol"],env=env,cwd=fixture,capture_output=True,timeout=120)
    self.assertEqual(q.returncode,0,q.stderr.decode(errors="replace")[-6000:]);self.assertIn(b"Ran 29 tests",q.stderr)
if __name__=="__main__":unittest.main()
