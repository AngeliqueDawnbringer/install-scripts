"""Held native replay adapter for existing ordinary hosted API fixture only.
No repository refs, public launcher invocation, real site/registry/key or activation.
"""
import contextlib,hashlib,os,shutil,subprocess,tempfile,types
from pathlib import Path
ROOT=Path(__file__).resolve().parent
WRAPPER_SHA='fb0cff03fcf8ba06646f364b68660204d2226c28a720328b96006a1ae629fb60'
ENTRY_SHA='caff23f39f74b4152c9f0882a227e76abcdd6fc875cfa2ab7d5d780973e9e22c'
FIXTURE_PINS={'native_normal_lifecycle.py':'e1e56ac17bc8797c08ba6992a1c889be6f5ab33e82f234db4d586c2655f49873','test_normal_lifecycle.py':'44f476183adaf80c052c0eab94aa955cd12ed27c20f7f21d8a57b7340c35e91a','test_normal_plan.py':'28caaeda23ff66c604ab15dbe1bd56fb37815af8789476636b70b3062978bd35'}
def sha(b):return hashlib.sha256(b).hexdigest()
def need(x):
 if not x:raise RuntimeError('NORMAL_COMMISSION_NATIVE_SOURCE_HOLD')
def exact(path,pin):
 need(path.is_file() and not path.is_symlink())
 b=path.read_bytes();need(sha(b)==pin);return b
@contextlib.contextmanager
def prepare(repo_root):
    # Test checkout only: exact V17 wrapper and #126 fixture pins first.
    repo_root=Path(repo_root)
    source=exact(repo_root/'install-app-route.sh',WRAPPER_SHA)
    fixtures={n:exact(repo_root/'api-normal-controller-held'/n,h) for n,h in FIXTURE_PINS.items()}
    path=ROOT/'normal-entry.py';entry=types.ModuleType('fixture_combined_normal_entry');entry.__file__=str(path)
    exec(compile(exact(path,ENTRY_SHA),str(path),'exec'),entry.__dict__)
    files,receipt,_,_,_=entry.verify_commission_bytes(types.SimpleNamespace(trusted_root_file=lambda p:p.read_bytes()),ROOT)
    need(receipt==files['normal-target-receipt.json'] and source.endswith(b'main "$@"\n'))
    with tempfile.TemporaryDirectory() as td,tempfile.TemporaryDirectory() as wd:
        root=Path(td);script=Path(wd)/'fixture.sh'
        script.write_bytes(source.rsplit(b'main "$@"\n',1)[0]+b'unpack_api "$1"\nunpack_api_receive_held "$1"\nunpack_api_fresh_receive "$1"\n')
        subprocess.run(['/bin/bash',str(script),td],env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},capture_output=True,check=True,timeout=30)
        baseline=root/'baseline';(root/'candidate').rename(baseline)
        for q in (root/'fresh-receive').iterdir():shutil.copyfile(q,baseline/q.name)
        for name in ('candidate-roll.py','api-receive-check.py'):shutil.copyfile(root/name,baseline/name)
        need((baseline/'candidate-roll.py').read_bytes()==files['legacy-loader.py'] and (baseline/'api-receive-check.py').read_bytes()==files['legacy-receive-base.py'] and (baseline/'check.py').read_bytes()==files['legacy-receive-fresh.py'])
        candidate=root/'candidate';candidate.mkdir(mode=0o700)
        for n,b in (files|fixtures).items():(candidate/n).write_bytes(b)
        for n,b in (files|fixtures).items():need((candidate/n).read_bytes()==b)
        env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8','PYTHONPATH':str(candidate)+':'+str(baseline),'PYTHONDONTWRITEBYTECODE':'1'}
        yield root,env
def native(repo_root):
    # Existing hosted matrix runs after local fixture image build; no local host fallback.
    need(os.environ.get('GITHUB_ACTIONS')=='true' and os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted')
    with prepare(repo_root) as (root,env):
        env.update(GITHUB_ACTIONS='true',RUNNER_ENVIRONMENT='github-hosted')
        subprocess.run(['/usr/bin/python3','-B',str(root/'candidate/native_normal_lifecycle.py')],cwd=root,env=env,check=True,timeout=240)
