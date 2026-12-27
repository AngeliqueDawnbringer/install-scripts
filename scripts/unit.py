"""Run all unit modules. Docker integration stays on the GitHub-hosted runtime matrix."""
from pathlib import Path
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

def guards():
    for items in ([],['test_a','test_a'],['test_b'],['test_a','unexpected']):
        try:
            validate(['test_a'],['test_a'],items)
        except ValueError:
            continue
        raise RuntimeError('invalid test inventory accepted')

if __name__=='__main__':
    guards()
    rev=subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip()
    if not re.fullmatch(r'(?!0+$)(?:[0-9a-f]{40}|[0-9a-f]{64})',rev) or rev!=os.environ.get('GITHUB_SHA',rev):
        raise SystemExit('wrong revision')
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
    start=time.monotonic()
    record=dict(revision=rev,registered=plan,executed=[],discovered=[],python=sys.version,passed=False)
    class Results(unittest.TextTestResult):
        def addSuccess(self,test):
            super().addSuccess(test)
            record['executed'].append(test.id())
    try:
        suite=unittest.defaultTestLoader.loadTestsFromNames(modules)
        record['discovered']=sorted(ids(suite))
        validate(plan,record['discovered'],plan)
        result=unittest.TextTestRunner(resultclass=Results).run(suite)
        record.update(skips=[t.id() for t,_ in result.skipped],failures=[t.id() for t,_ in result.failures+result.errors],count=result.testsRun)
        validate(plan,record['discovered'],record['executed'])
        if not result.wasSuccessful() or result.skipped or result.expectedFailures or result.testsRun!=len(plan):
            raise SystemExit('incomplete verification')
        record['passed']=True
    finally:
        record['duration_ms']=round((time.monotonic()-start)*1000)
        data=json.dumps(record,sort_keys=True)
        print(data,flush=True)
        output=Path(os.environ.get('RUNNER_TEMP') or subprocess.check_output(['git','rev-parse','--absolute-git-dir'],text=True).strip())
        (output/('unit-'+rev+'.json')).write_text(data+'\n')
