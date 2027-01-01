"""Existing installer test runner: held normal source and disposable lifecycle.
The actual production installer wrapper/normal receipt remain byte-identical.
"""
import contextlib,hashlib,os,shutil,stat,subprocess,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parent
def sha(data):return hashlib.sha256(data).hexdigest()
SOURCE={'native_normal_lifecycle.py': 'e1e56ac17bc8797c08ba6992a1c889be6f5ab33e82f234db4d586c2655f49873', 'normal-target-receipt.json': '7615df949ace65934c73ebd04540d360097bbc02fc525ab60de8b4611557d760', 'normal_adopt.py': '3e804ad6795a3034a263504184d0714f4e430caacd5cdc04fd723f3894439af8', 'normal_apply.py': 'c2ff2e30cfe9359a41f433c94d46802fc5e3c44f65c65af0bf4ada6e202f7e1f', 'normal_authority.py': '7609eec21e5e1513425a04feb485ad8e0fa141af53ccaf7871057cb78822d611', 'normal_builder.py': 'f67fd064329334b65fa89cc66a42740ecc78117f92daf177d3790d914cfd0206', 'normal_plan.py': '2d90ba3dd19aa379fb4888032fa7bf343487927f97f8056b8b241ee0d6fa9f98', 'normal_receive.py': 'f965cf53693e08a6022dfd98560c97cf40c400a13e11950e801bd9de40aec5fc', 'normal_roll.py': '0062b23994b3ea2ad9886f201e9a91369218b8c6841ddb2192bee514f1c3753f', 'normal_runtime.py': 'e8de94e101a0d376dc5cc322afafcf6f589fca5ded69f02c2913d704a345053f', 'normal_target.py': '9080fbe81a2e3cc0bdb29fe0661d519a7531b2b2aeb0800456d3b29bd8d3b7fc', 'test_inactive_overwrite.py': 'c72f4b02f3b9911a4e0e7c9d504df51d93131885a262f1aee8e130d1367097ca', 'test_normal_actual_target.py': '9ec7f5856e01e2f9b23473dcde40e7a19b050748d3b7ac0f038ff06e8b05b7cc', 'test_normal_adopt.py': 'e5d2e12b544d9559e9af7a18a8964549f94a704733c28d950c695914a000a16e', 'test_normal_apply.py': '04cd785ad1a31f873378aa97335b3c452629bde797420518c5dfc84bdd5f72d6', 'test_normal_builder.py': '9e3f17805c9a56e9171b24083bedc04b90ccb93fe05b2c6ea34053bac4d438bc', 'test_normal_lifecycle.py': '44f476183adaf80c052c0eab94aa955cd12ed27c20f7f21d8a57b7340c35e91a', 'test_normal_native_mounts.py': '213bffb0694acdca5d90bec2c443d748e92b450671824a051ab11a448b232629', 'test_normal_plan.py': '28caaeda23ff66c604ab15dbe1bd56fb37815af8789476636b70b3062978bd35', 'test_normal_receive.py': 'c7affd95f1fef83bc1e9f48f4f55b1de20a974213cf63dcc994e4f43e7bf8c86', 'test_normal_runtime.py': '555d98b826aa52fd7c04a03afd4654651c00ddf2c762a73a165e0066dad8f725'}
def exact_source(root):
    # Fixed checkout closure; never copy an unverified path or follow links.
    d=root.lstat()
    if not stat.S_ISDIR(d.st_mode) or d.st_uid!=os.getuid() or d.st_mode&0o022:
        raise RuntimeError('NORMAL_FIXTURE_SOURCE_CUSTODY')
    def identity(v):return (v.st_dev,v.st_ino,v.st_mode,v.st_uid,v.st_gid,v.st_nlink,v.st_size,v.st_mtime_ns,v.st_ctime_ns)
    if {p.name for p in root.iterdir()}!=set(SOURCE):raise RuntimeError('NORMAL_FIXTURE_SOURCE_CLOSURE')
    result={}
    for name,pin in SOURCE.items():
        path=root/name;before=path.lstat()
        if not stat.S_ISREG(before.st_mode) or before.st_uid!=os.getuid() or before.st_nlink!=1 or before.st_mode&0o022 or not 1<=before.st_size<=131072:
            raise RuntimeError('NORMAL_FIXTURE_SOURCE_CUSTODY')
        fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
        with os.fdopen(fd,'rb') as f:
            if identity(os.fstat(f.fileno()))!=identity(before):raise RuntimeError('NORMAL_FIXTURE_SOURCE_DRIFT')
            data=f.read(131073)
            if identity(os.fstat(f.fileno()))!=identity(before) or identity(path.lstat())!=identity(before) or sha(data)!=pin:
                raise RuntimeError('NORMAL_FIXTURE_SOURCE_DRIFT')
        result[name]=data
    if identity(root.lstat())!=identity(d) or {p.name for p in root.iterdir()}!=set(SOURCE):
        raise RuntimeError('NORMAL_FIXTURE_SOURCE_DRIFT')
    return result

@contextlib.contextmanager
def prepare():
    with tempfile.TemporaryDirectory() as td,tempfile.TemporaryDirectory() as wd:
        root=Path(td);work=Path(wd);script=work/'fixture.sh'
        text=(ROOT/'install-app-route.sh').read_text()
        if not text.endswith('main "$@"\n'):raise RuntimeError('NORMAL_FIXTURE_WRAPPER_FRAMING')
        script.write_text(text.rsplit('main "$@"\n',1)[0]+'unpack_api "$1"\nunpack_api_receive_held "$1"\nunpack_api_fresh_receive "$1"\n')
        subprocess.run(['/bin/bash',str(script),td],env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True,timeout=30)
        baseline=root/'baseline';(root/'candidate').rename(baseline)
        for q in (root/'fresh-receive').iterdir():shutil.copyfile(q,baseline/q.name)
        for name in ('candidate-roll.py','api-receive-check.py'):shutil.copyfile(root/name,baseline/name)
        # Exact reviewed existing typed package bytes checked in original unpack
        # and fixed old receipt, not a network or local production input.
        candidate=root/'candidate';candidate.mkdir(mode=0o700)
        for name,data in exact_source(ROOT/'api-normal-controller-held').items():(candidate/name).write_bytes(data)
        env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8','PYTHONPATH':str(candidate)+':'+str(baseline),'PYTHONDONTWRITEBYTECODE':'1'}
        yield root,env
class NormalControllerHeld(unittest.TestCase):
    def test_native_source_closure_and_custody(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)/'source';root.mkdir(mode=0o700)
            original=exact_source(ROOT/'api-normal-controller-held')
            for n,data in original.items():(root/n).write_bytes(data)
            self.assertEqual(exact_source(root),original)
            name=next(iter(original));path=root/name
            path.write_bytes(b'wrong')
            with self.assertRaises(RuntimeError):exact_source(root)
            path.write_bytes(original[name])
            foreign=root/'foreign.py';foreign.write_bytes(b'not executable')
            with self.assertRaises(RuntimeError):exact_source(root)
            foreign.unlink();path.unlink();external=Path(td)/'external';external.write_bytes(original[name]);path.symlink_to(external)
            with self.assertRaises(RuntimeError):exact_source(root)
            path.unlink();os.link(external,path)
            with self.assertRaises(RuntimeError):exact_source(root)
    def test_exact_held_source_and_disposable_lifecycle(self):
        with prepare() as (root,env):
            p=subprocess.run(['/usr/bin/python3','-B','-m','unittest','discover','-s','candidate','-p','test_*.py'],cwd=root,env=env,capture_output=True,timeout=30)
            self.assertEqual(p.returncode,0,p.stderr.decode(errors='replace')[-4000:])
            self.assertIn(b'Ran 43 tests',p.stderr)
            # Real production-adoption/activation modules still literal off.
            p=subprocess.run(['/usr/bin/python3','-B','-c','import normal_adopt,normal_roll,normal_apply,normal_runtime,normal_plan,normal_receive,normal_builder,normal_target; import sys; sys.exit(0 if all(x.READY is False for x in (normal_adopt,normal_roll,normal_apply,normal_runtime,normal_plan,normal_receive,normal_builder,normal_target)) else 1)'],cwd=root,env=env,capture_output=True,timeout=10)
            self.assertEqual(p.returncode,0)
def native():
    if os.environ.get('GITHUB_ACTIONS')!='true' or os.environ.get('RUNNER_ENVIRONMENT')!='github-hosted':
        raise RuntimeError('NORMAL_NATIVE_FIXTURE_HOSTED_ONLY')
    with prepare() as (root,env):
        env.update(GITHUB_ACTIONS='true',RUNNER_ENVIRONMENT='github-hosted')
        subprocess.run(['/usr/bin/python3','-B',str(root/'candidate/native_normal_lifecycle.py')],cwd=root,env=env,check=True,timeout=240)
if __name__=='__main__':unittest.main()
