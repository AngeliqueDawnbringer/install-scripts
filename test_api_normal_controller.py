"""Existing installer test runner: held normal source and disposable lifecycle.
The actual production installer wrapper/normal receipt remain byte-identical.
"""
import contextlib,hashlib,os,shutil,subprocess,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parent
def sha(data):return hashlib.sha256(data).hexdigest()
@contextlib.contextmanager
def prepare():
    with tempfile.TemporaryDirectory() as td,tempfile.TemporaryDirectory() as wd:
        root=Path(td);work=Path(wd);script=work/'fixture.sh'
        text=(ROOT/'install-app-route.sh').read_text()
        assert text.endswith('main "$@"\n')
        script.write_text(text.rsplit('main "$@"\n',1)[0]+'unpack_api "$1"\nunpack_api_receive_held "$1"\nunpack_api_fresh_receive "$1"\n')
        subprocess.run(['/bin/bash',str(script),td],env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True,timeout=30)
        baseline=root/'baseline';(root/'candidate').rename(baseline)
        for q in (root/'fresh-receive').iterdir():shutil.copyfile(q,baseline/q.name)
        for name in ('candidate-roll.py','api-receive-check.py'):shutil.copyfile(root/name,baseline/name)
        # Exact reviewed existing typed package bytes checked in original unpack
        # and fixed old receipt, not a network or local production input.
        candidate=root/'candidate';shutil.copytree(ROOT/'api-normal-controller-held',candidate)
        env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8','PYTHONPATH':str(candidate)+':'+str(baseline),'PYTHONDONTWRITEBYTECODE':'1'}
        yield root,env
class NormalControllerHeld(unittest.TestCase):
    def test_exact_held_source_and_disposable_lifecycle(self):
        with prepare() as (root,env):
            p=subprocess.run(['/usr/bin/python3','-B','-m','unittest','discover','-s','candidate','-p','test_normal*.py'],cwd=root,env=env,capture_output=True,timeout=30)
            self.assertEqual(p.returncode,0,p.stderr.decode(errors='replace')[-4000:])
            self.assertIn(b'Ran 37 tests',p.stderr)
            # Real production-adoption/activation modules still literal off.
            p=subprocess.run(['/usr/bin/python3','-B','-c','import normal_adopt,normal_roll,normal_apply,normal_runtime; assert not any(x.READY for x in (normal_adopt,normal_roll,normal_apply,normal_runtime))'],cwd=root,env=env,capture_output=True,timeout=10)
            self.assertEqual(p.returncode,0)
def native():
    if os.environ.get('GITHUB_ACTIONS')!='true' or os.environ.get('RUNNER_ENVIRONMENT')!='github-hosted':
        raise RuntimeError('NORMAL_NATIVE_FIXTURE_HOSTED_ONLY')
    with prepare() as (root,env):
        env.update(GITHUB_ACTIONS='true',RUNNER_ENVIRONMENT='github-hosted')
        subprocess.run(['/usr/bin/python3','-B',str(root/'candidate/native_normal_lifecycle.py')],cwd=root,env=env,check=True,timeout=240)
if __name__=='__main__':unittest.main()
