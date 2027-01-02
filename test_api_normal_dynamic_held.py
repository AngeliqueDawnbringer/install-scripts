"""Held exact V5 offline composition; native fixture only, no source install."""
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parent
HELD=ROOT/'api-normal-dynamic-runtime-held'
MANIFEST='5acf6c4d052d457fd24e1656326a3979ecb4ddeb5f5645f25a5b1c4730d9c839'
PACKAGE='1aaa4910feef4c1fd35e6ee23dc8b8eac7c537fe6310411b6699b27fdcc27f2a'
V4='2aa064a40df1182853944b17489fa785969b6cd768c1ac34b33560b52a5dec01'
ENV={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8','PYTHONDONTWRITEBYTECODE':'1'}
def need(x):
    if not x:raise RuntimeError('API_NORMAL_DYNAMIC_HELD_SOURCE')
def sha(b):return hashlib.sha256(b).hexdigest()
def pins(raw):
    result={}
    for line in raw.decode('ascii').splitlines():
        h,n=line.split('  ',1);need(re.fullmatch('[a-f0-9]{64}',h) and re.fullmatch('[A-Za-z0-9_.-]+',n) and n not in result);result[n]=h
    return result
def compose(base):
    from test_api_normal_independent_successor import unpack
    raw=(HELD/'SHA256SUMS').read_bytes();need(sha(raw)==MANIFEST)
    files=pins(raw);need(set(files)|{'SHA256SUMS'}=={x.name for x in HELD.iterdir()})
    for n,h in files.items():need(sha((HELD/n).read_bytes())==h)
    source=base/'v4';source.mkdir(mode=0o700)
    _,_,p=unpack(source)
    old=p/'normal-controller-v4';oldmanifest=(old/'SHA256SUMS').read_bytes();need(sha(oldmanifest)==V4)
    pkg=base/'normal-controller-v5';pkg.mkdir(mode=0o700)
    m=(HELD/'PACKAGE-SHA256SUMS').read_bytes();need(sha(m)==PACKAGE);new=pins(m)
    need(len(new)==19 and set(new)-set(pins(oldmanifest))=={'normal_candidate_v5.py','normal_candidate_context.py','normal_candidate_ingress.py'})
    for name,h in new.items():
        src=HELD/name if name in files else old/name
        need(src.is_file() and not src.is_symlink() and sha(src.read_bytes())==h)
        shutil.copyfile(src,pkg/name)
    (pkg/'SHA256SUMS').write_bytes(m)
    need(set(new)|{'SHA256SUMS'}=={p.name for p in pkg.iterdir()})
    return pkg
class NormalDynamicHeld(unittest.TestCase):
    def test_exact_offline_composition(self):
        with tempfile.TemporaryDirectory() as td:
            pkg=compose(Path(td))
            for p in HELD.iterdir():
                if p.suffix=='.py':compile(p.read_bytes(),p.name,'exec')
            roll=(HELD/'normal-roll.py').read_text()
            self.assertIn("PACKAGE=ROOT/'normal-controller-v5'",roll)
            self.assertIn("NORMAL_PACKAGE_SHA='"+PACKAGE+"'",roll)
            self.assertIn('READY=False\n',roll)
            self.assertIn("NORMAL_ROOT=L.ROOT/'normal-controller-v5'",(pkg/'normal_runtime.py').read_text())
            self.assertIn("api-normal-controller-source-committed-v5",(pkg/'normal_runtime.py').read_text())
            for n in ('normal_candidate_v5.py','normal_candidate_context.py','normal_candidate_ingress.py'):
                self.assertIn('READY=False\n',(pkg/n).read_text().replace('READY = False','READY=False'))

    def test_exact_own_source_successor_physical_held(self):
        from test_api_normal_commission_held import prepare
        from test_api_normal_independent_successor import unpack
        with tempfile.TemporaryDirectory() as td,prepare() as (r,_,m),m.prepare(r) as (work,_):
            base=Path(td);raw,_,p=unpack(base)
            current=base/'current-wrapper.sh';current.write_bytes(raw)
            oldpackage=p/'normal-controller-v4'
            candidate=base/'v5-source-fixture';candidate.mkdir()
            for item in HELD.iterdir():
                if item.suffix=='.py' or item.name=='PACKAGE-SHA256SUMS':
                    (candidate/item.name).write_bytes(item.read_bytes())
            (candidate/'normal_successor.py').write_bytes((candidate/'normal-successor.py').read_bytes())
            plan=(ROOT/'api-normal-successor-tests/test_normal_plan.py').read_bytes()
            need(sha(plan)=='28caaeda23ff66c604ab15dbe1bd56fb37815af8789476636b70b3062978bd35')
            (candidate/'test_normal_plan.py').write_bytes(plan)
            for name in ('normal-successor.py','normal-successor-entry.py','normal-roll.py'):
                self.assertIn(b'READY=False\n',(candidate/name).read_bytes())
            env=dict(ENV,PYTHONPATH=str(oldpackage)+':'+str(work/'baseline'),DAWN_TEST_OLD_INSTALLER_PATH=str(current))
            for opt in ([],['-O']):
                for name,count in (('test_own_settled.py',2),('test_v5_physical.py',8)):
                    runner='import sys,os,runpy;sys.path[:0]=os.environ["PYTHONPATH"].split(":");p=sys.argv.pop(1);runpy.run_path(p,run_name="__main__")'
                    result=subprocess.run(['/usr/bin/python3','-B',*opt,'-c',runner,str(candidate/name)],cwd=candidate,env=env,capture_output=True,timeout=90)
                    self.assertEqual(result.returncode,0,result.stderr.decode('utf-8','replace')[-6000:])
                    self.assertIn(('Ran '+str(count)+' tests').encode(),result.stderr)

    def test_exact_offline_protocol_controls(self):
        with tempfile.TemporaryDirectory() as td:
            pkg=compose(Path(td))
            env=dict(ENV,PYTHONPATH=str(pkg)+':'+str(HELD))
            names=('test_normal_candidate_v5','test_normal_candidate_context',
                   'test_normal_dynamic_protocol','test_normal_candidate_ingress')
            for opt in ([],['-O']):
                result=subprocess.run(['/usr/bin/python3',*opt,'-B','-m','unittest','-v',*names],env=env,cwd=HELD,timeout=60,capture_output=True)
                self.assertEqual(result.returncode,0,result.stderr.decode('utf-8','replace')[-2048:])
                self.assertIn(b'Ran 29 tests',result.stderr)
                self.assertIn(b'OK',result.stderr)

if __name__=='__main__':unittest.main()
