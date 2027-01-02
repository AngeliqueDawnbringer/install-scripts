"""Held commission-package verification in the existing ordinary API CI only."""
import contextlib,hashlib,os,stat,subprocess,tempfile,unittest,types
from pathlib import Path
from api_v5_historical_wrapper import prior_v5_wrapper
from api_v6_historical_wrapper import V6, V6_SIZE
from test_api_normal_successor import prior_wrapper, WRAPPER as SUCCESSOR_WRAPPER
ROOT=Path(__file__).resolve().parent
SOURCE={'test_inactive_overwrite.py': '66adcf1e1dda23aa598b216ca5bc07efcd1411e1e7ef0a6e24528ac049e76a60', 'fixture_enabled.py': '4b1a83dbe27fdce6e261c0e536b121c99b40ed519e0fc6f1c4794ce80cd49528', 'native-fixtures/native_normal_lifecycle.py': 'e1e56ac17bc8797c08ba6992a1c889be6f5ab33e82f234db4d586c2655f49873', 'native-fixtures/test_normal_lifecycle.py': '44f476183adaf80c052c0eab94aa955cd12ed27c20f7f21d8a57b7340c35e91a', 'native-fixtures/test_normal_plan.py': '28caaeda23ff66c604ab15dbe1bd56fb37815af8789476636b70b3062978bd35', 'native_replay.py': '524138b2a81f009e24d3b8441a054e65859c7216243367e02ca3093a8fc6539f', 'normal-adopt.py': 'd5c7bc65ae041f555fb6c00fdddfc6423f77e8f5f47b5dcb7ffdddcf3bf79230', 'normal-controller-v1/SHA256SUMS': 'a02cd7d0bc72b281dc8502286fe49776622e91dd3d3ed6d163b00400e5772735', 'normal-controller-v1/capacity_profile.py': '8f79734136e428611dea7e92f0b5998d43135281b45fe0699a0f5356fbc8c983', 'normal-controller-v1/first_target.py': '3f913c447f37a8391adf4220a73eea62f2211ae488f3b406c1c8af9c8ac36069', 'normal-controller-v1/legacy-loader.py': '53aef2b6e13b4156fbe57e9062bf0b8c64eb6bf39dd08c36337d4da31944b088', 'normal-controller-v1/legacy-receive-base.py': '5a58d4303b743dde88211e21c6e36a9688498d26de210f804eb85f7730edfa46', 'normal-controller-v1/legacy-receive-fresh.py': 'b9aa7022112a75fdc48c77ea1458a3bab5858cf0ae517df604bbe19d7409d329', 'normal-controller-v1/normal-target-receipt.json': '7615df949ace65934c73ebd04540d360097bbc02fc525ab60de8b4611557d760', 'normal-controller-v1/normal_apply.py': 'c2ff2e30cfe9359a41f433c94d46802fc5e3c44f65c65af0bf4ada6e202f7e1f', 'normal-controller-v1/normal_authority.py': 'ab71c9c26dfbb7976d296781b9391d4fc2428c9713f5235b797ac478912a224d', 'normal-controller-v1/normal_builder.py': 'f67fd064329334b65fa89cc66a42740ecc78117f92daf177d3790d914cfd0206', 'normal-controller-v1/normal_plan.py': '2d90ba3dd19aa379fb4888032fa7bf343487927f97f8056b8b241ee0d6fa9f98', 'normal-controller-v1/normal_receive.py': 'b4cabf8906c039e52d0967656645512817cd9a2586bb4fb831ccf1bfbc7bdd2e', 'normal-controller-v1/normal_runtime.py': 'c263424a0e634a83d944ff1e7a1f3085e7acc3802a3c3f3cd528291e78fc58ac', 'normal-controller-v1/normal_target.py': '9817d416aa992b5e1d2391e05eb3af139b0fc88c41e7d448468bceba63bb1bce', 'normal-controller-v1/receive_target.py': '0c32d9279d9ffa021cf8ba975cb1056fd9c32d13aebbfb31458183432e8be6bb', 'normal-entry.py': '84eed053ad00675e356615e4340056eb54f8ec07127a60f14d707cc41cf486af', 'normal-prefetch.py': '1db4fd919db499c84c45de34f1d3ff6db54572df2f2e704d5a9afcb45a5ae7ff', 'normal-roll.py': '03115e106e1990b07eee1c67721ff74d3a8899c90565f45479f616a6b3e0c52e', 'test_actual_late_hold.py': '4ff6de4a6e5be5ac9f2576842d7f04b634a45e9e8e00ce49f3e65649c7c6e5b0', 'test_actual_legacy_stage.py': 'e3d9978a7e31b3ef19273bd46f5ae293dedf883b1f3d49713d76a543d6076792', 'test_adoption_reproof.py': '5ebfa24a65135a3cdbb49890a52e94e67bdb6944e8b2a00d11f501bd769ac232', 'test_combined_receive.py': 'ea1d14b2b73382d8a3430e3195c6c8fec9e82c5e003ce7ec80d1261e232761c1', 'test_commission_package.py': '1a53b4a7cae315127945b79b3ee0c3bb0ef078d512304e6d36001d09a3e16695', 'test_enabled_commission.py': '769ac63258b9f5a31a005bf128a02909ce37e1df0825d76bc55fb25054adfc10', 'test_exact_bootstrap.py': '2cbecf74a0d202f1af56dc10c3b62e1e66760f22bdc68a9f6ec6b652b324715d', 'test_native_replay.py': 'b97c72715df7cc661e4c31f9af333a3274ae4c60b60ead71868d018bb8ab8134', 'test_operational_active_composition.py': '6c2ea1ee57e09180175c9384d9b9d3f1fefe3d3fb1bdad650ddc793e90f76b0e', 'test_prefetch_integration.py': '07705037a14f1f5eac05db90f842b14aba2777b7844295dfe84f7d895c2d8cd1', 'test_stable_six.py': '5c8aa1f3a4e174c0a6bf42d965e168c424ed8f0029a703e7ad3c75bb22c307cb'}
WRAPPER="be09d4018d4d24d6b7b2a15c231d1e8c4639a5410b15ae2d1662877b38ce7523"
def need(ok):
    if not ok:raise RuntimeError('NORMAL_COMMISSION_FIXTURE_HOLD')
def identity(s):return (s.st_dev,s.st_ino,s.st_mode,s.st_uid,s.st_gid,s.st_nlink,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
def read(path,pin,maximum):
    old=path.lstat();need(stat.S_ISREG(old.st_mode) and old.st_uid==os.getuid() and old.st_nlink==1 and not old.st_mode&0o022 and 1<=old.st_size<=maximum)
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
    with os.fdopen(fd,'rb') as f:
        need(identity(os.fstat(f.fileno()))==identity(old));b=f.read(maximum+1)
        need(identity(os.fstat(f.fileno()))==identity(old) and identity(path.lstat())==identity(old) and hashlib.sha256(b).hexdigest()==pin)
        return b
def closure(root):
    directories={root,root/'normal-controller-v1',root/'native-fixtures'}
    before={d:identity(d.lstat()) for d in directories}
    for d in directories:
        s=d.lstat();need(stat.S_ISDIR(s.st_mode) and s.st_uid==os.getuid() and not s.st_mode&0o022)
    def paths():return {str(p.relative_to(root)) for d in directories for p in d.iterdir() if p not in directories}
    need(paths()==set(SOURCE))
    data={n:read(root/n,h,131072) for n,h in SOURCE.items()}
    need(paths()==set(SOURCE) and all(identity(d.lstat())==before[d] for d in directories))
    return data
@contextlib.contextmanager
def prepare():
    data=closure(ROOT/'api-normal-commission-held')
    wrapper=prior_wrapper(prior_v5_wrapper(read(ROOT/'install-app-route.sh',V6,V6_SIZE)))
    with tempfile.TemporaryDirectory() as td:
        r=Path(td);p=r/'api-normal-commission-held';p.mkdir(mode=0o700)
        for n,b in data.items():
            dest=p/n;dest.parent.mkdir(mode=0o700,parents=True,exist_ok=True);dest.write_bytes(b)
        # Reconstruct exact V19 fixture bytes from exact actual public
        # operational wrapper using only verified captured generator source.
        generator=data['fixture_enabled.py'];g=types.ModuleType('fixture_enabled_verified');g.__file__=str(p/'fixture_enabled.py')
        exec(compile(generator,g.__file__,'exec'),g.__dict__)
        prior=g.restore_public(wrapper,g.enable(p))
        (r/'install-app-route.sh').write_bytes(prior)
        (r/'install-app-route-operational.sh').write_bytes(wrapper)
        f=r/'api-normal-controller-held';f.mkdir(mode=0o700)
        for n,b in data.items():
            if n.startswith('native-fixtures/'):(f/Path(n).name).write_bytes(b)
        source=data['native_replay.py'];m=types.ModuleType('fixture_commission_native');m.__file__=str(p/'native_replay.py')
        exec(compile(source,m.__file__,'exec'),m.__dict__)
        yield r,p,m
class NormalCommissionHeld(unittest.TestCase):
    def test_exact_package_and_legacy_assembly(self):
        with prepare() as (r,p,m),m.prepare(r) as (work,env):
            env.update(PYTHONPATH=str(p/'normal-controller-v1')+':'+str(work/'baseline'),DAWN_TEST_INSTALLER_PATH=str(r/'install-app-route.sh'),DAWN_TEST_NATIVE_FIXTURE_DIR=str(r/'api-normal-controller-held'))
            for flags in ([],['-O']):
                result=subprocess.run(['/usr/bin/python3','-B',*flags,'-m','unittest','discover','-s',str(p),'-p','test_*.py'],cwd=p,env=env,capture_output=True,timeout=60)
                self.assertEqual(result.returncode,0,result.stderr.decode(errors='replace')[-6000:]);self.assertIn(b'Ran 49 tests',result.stderr)
    def test_outer_fixture_custody_and_tamper(self):
        with prepare() as (r,p,m):
            data=closure(p)
            q=p/'normal-controller-v1/normal_authority.py';q.write_bytes(data['normal-controller-v1/normal_authority.py']+b'x')
            with self.assertRaises(RuntimeError):closure(p)
            q.write_bytes(data['normal-controller-v1/normal_authority.py'])
            extra=p/'foreign.py';extra.write_bytes(b'foreign')
            with self.assertRaises(RuntimeError):closure(p)
            extra.unlink()
            self.assertEqual(closure(p),data)
def native():
    need(os.environ.get('GITHUB_ACTIONS')=='true' and os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted')
    with prepare() as (r,p,m):
        m.native(r)
        subprocess.run(['/usr/bin/python3','-B',str(p/'test_enabled_commission.py'),'Cases.test_enabled_dispatch_missing_lock','Cases.test_actual_composed_pre_mutation_retry_and_failure_stages'],cwd=p,env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},check=True,timeout=60)
if __name__=='__main__':unittest.main()
