"""Run all unit modules. Docker integration stays on the GitHub-hosted runtime matrix."""
from pathlib import Path
import io
import ast, json, os, re, subprocess, sys, time, unittest
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))

def validate(plan,found,passed):
    if not plan or len(set(plan))!=len(plan) or sorted(plan)!=sorted(found) or sorted(plan)!=sorted(passed):
        raise ValueError('missing, duplicate or unaccounted unit tests')

def ids(suite):
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from ids(test)
        else:
            yield test.id()

def exercise(suite,plan,record,stream=None):
    class Results(unittest.TextTestResult):
        def addSuccess(self,test):
            super().addSuccess(test)
            record['executed'].append(test.id())
    record['discovered']=sorted(ids(suite))
    validate(plan,record['discovered'],plan)
    result=unittest.TextTestRunner(resultclass=Results,stream=stream).run(suite)
    record.update(skips=[t.id() for t,_ in result.skipped],
                  failures=[t.id() for t,_ in result.failures+result.errors],
                  count=result.testsRun)
    if not result.wasSuccessful() or result.skipped or result.expectedFailures or result.testsRun!=len(plan):
        raise ValueError('incomplete verification')
    validate(plan,record['discovered'],record['executed'])


def guards():
    # Exercise the actual result collector, including a real unittest skip.
    class Probe(unittest.TestCase):
        def test_ok(self): pass
        def test_skip(self): self.skipTest('fixture')
        def test_fail(self): self.fail('fixture')
        def test_dependency(self): raise ModuleNotFoundError('fixture')
    def check(methods,expected=None):
        suite=unittest.TestSuite(Probe('test_'+m) for m in methods)
        plan=list(ids(suite)) if expected is None else expected
        exercise(suite,plan,dict(executed=[]),io.StringIO())
    check(['ok'])
    ok=Probe('test_ok').id()
    rejected=[]
    for reason,methods,plan in (
            ('empty',[],None),('omitted',[],[ok]),('duplicate',['ok','ok'],None),
            ('unknown',['ok'],['other']),('skipped',['skip'],None),
            ('failed',['fail'],None),('dependency',['dependency'],None)):
        try:
            check(methods,plan)
        except ValueError:
            rejected.append(reason)
        else:
            raise RuntimeError('invalid test inventory accepted: '+reason)
    return rejected


if __name__=='__main__':
    rev=subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip()
    if not re.fullmatch(r'(?!0+$)(?:[0-9a-f]{40}|[0-9a-f]{64})',rev) or rev!=os.environ.get('GITHUB_SHA',rev):
        raise SystemExit('wrong revision')
    start=time.monotonic()
    record=dict(revision=rev,registered=[],executed=[],discovered=[],python=sys.version,passed=False)
    try:
        record['negative_guards']=guards()
        counts=json.loads((root/'scripts/unit-counts.json').read_text())
        modules=sorted(file.stem for file in root.glob('test*.py') if file.name!='test_patch_docker.py')
        if modules!=sorted(counts):
            raise SystemExit('Unregistered or missing test module')
        plan=[]
        for module in modules:
            tree=ast.parse((root/(module+'.py')).read_text())
            methods=[module+'.'+cls.name+'.'+fn.name for cls in tree.body if isinstance(cls,ast.ClassDef)
                     for fn in cls.body if isinstance(fn,(ast.FunctionDef,ast.AsyncFunctionDef)) and fn.name.startswith('test_')]
            if len(methods)!=counts[module] or not methods:
                raise SystemExit('Changed case inventory: '+module)
            plan.extend(methods)
        record['registered']=plan
        exercise(unittest.defaultTestLoader.loadTestsFromNames(modules),plan,record)
        record['passed']=True
    finally:
        record['duration_ms']=round((time.monotonic()-start)*1000)
        data=json.dumps(record,sort_keys=True)
        print(data,flush=True)
        output=Path(os.environ.get('RUNNER_TEMP') or subprocess.check_output(['git','rev-parse','--absolute-git-dir'],text=True).strip())
        (output/('unit-'+rev+'.json')).write_text(data+'\n')
