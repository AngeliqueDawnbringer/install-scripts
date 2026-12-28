"""Run all unit modules. Docker integration stays on the GitHub-hosted runtime matrix."""
from pathlib import Path
from contextlib import ExitStack
from functools import wraps
from unittest.mock import patch
import inspect
import io, hashlib
import ast, json, os, re, subprocess, sys, time, unittest
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))

def validate(plan,found,passed):
    if not plan or len(set(plan))!=len(plan) or sorted(plan)!=sorted(found) or sorted(plan)!=sorted(passed):
        raise ValueError('missing, duplicate or unaccounted unit tests')

def ids(suite, *, check_methods=False):
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from ids(test, check_methods=check_methods)
        else:
            if check_methods:
                # Plain unittest can mark a coroutine or generator successful
                # without executing its body. Reject before invoking it.
                method = getattr(test, test._testMethodName)
                if (inspect.isgeneratorfunction(method) or inspect.isasyncgenfunction(method)
                        or (inspect.iscoroutinefunction(method)
                            and not isinstance(test, unittest.IsolatedAsyncioTestCase))):
                    raise ValueError('unexecuted test body: ' + test.id())
            yield test.id()

def checked_method(test, record):
    """Keep unittest's skip/decorator metadata and real async execution."""
    method = getattr(test, test._testMethodName)

    def complete(value):
        # A plain TestCase silently ignores the object returned by async def,
        # generators, and synchronous decorators that return a coroutine.
        if inspect.iscoroutine(value) or inspect.isgenerator(value):
            value.close()
        if value is not None:
            raise AssertionError('test returned an unconsumed result: ' + test.id())

        record['completed'].append(test.id())

    if isinstance(test, unittest.IsolatedAsyncioTestCase) and inspect.iscoroutinefunction(method):
        @wraps(method)
        async def awaited():
            record['started'].append(test.id())
            complete(await method())
        return awaited

    @wraps(method)
    def checked():
        record['started'].append(test.id())
        complete(method())
    return checked


def exercise(suite,plan,record,stream=None):
    record.update(started=[], completed=[])
    class Results(unittest.TextTestResult):
        def addSuccess(self,test):
            super().addSuccess(test)
            record['executed'].append(test.id())
    record['discovered']=sorted(ids(suite, check_methods=True))
    validate(plan,record['discovered'],plan)
    with ExitStack() as stack:
        def bind(group):
            for test in group:
                if isinstance(test, unittest.TestSuite):
                    bind(test)
                else:
                    stack.enter_context(patch.object(test, test._testMethodName, checked_method(test,record)))
        bind(suite)
        result=unittest.TextTestRunner(resultclass=Results,stream=stream).run(suite)
    record.update(skips=[t.id() for t,_ in result.skipped],
                  failures=[t.id() for t,_ in result.failures+result.errors+result.expectedFailures]
                           +[t.id() for t in result.unexpectedSuccesses],
                  count=result.testsRun)
    if not result.wasSuccessful() or result.skipped or result.expectedFailures or result.testsRun!=len(plan):
        raise ValueError('incomplete verification')
    validate(plan,record['discovered'],record['executed'])
    if sorted(record['started']) != sorted(plan) or sorted(record['completed']) != sorted(plan):
        raise ValueError('test body execution mismatch')


def inventory(raw):
    def unique(pairs):
        if len(dict(pairs))!=len(pairs):
            raise ValueError('duplicate module in unit inventory')
        return dict(pairs)
    counts=json.loads(raw,object_pairs_hook=unique)
    if not isinstance(counts,dict) or not counts or any(
            not module.isidentifier() or type(n) is not int or n<=0 for module,n in counts.items()):
        raise ValueError('invalid or empty unit inventory')
    return counts


def declared_methods(module, source):
    """Only direct methods on top-level classes enter this unittest plan."""
    tree = ast.parse(source)
    functions = (ast.FunctionDef, ast.AsyncFunctionDef)
    methods = {fn: module+'.'+cls.name+'.'+fn.name
               for cls in tree.body if isinstance(cls, ast.ClassDef)
               for fn in cls.body if isinstance(fn, functions) and fn.name.startswith('test_')}

    class CheckDefinitions(ast.NodeVisitor):
        def visit_FunctionDef(self, node):
            if node.name.startswith('test_') and node not in methods:
                raise ValueError('unaccounted test definition in '+module)
            # A local fixture inside a method is not a module test.

        visit_AsyncFunctionDef = visit_FunctionDef

    CheckDefinitions().visit(tree)
    return list(methods.values())


def guards():
    # Exercise the actual result collector, including a real unittest skip.
    class Probe(unittest.TestCase):
        def test_ok(self): pass
        def test_wrapper(self): return self.test_unawaited()
        async def test_unawaited(self): self.fail('fixture')
        def test_generator(self): yield 'fixture'
        async def test_async_generator(self): yield 'fixture'
        def test_skip(self): self.skipTest('fixture')
        def test_fail(self): self.fail('fixture')
        def test_dependency(self): raise ModuleNotFoundError('fixture')
        @unittest.expectedFailure
        def test_expected(self): self.fail('fixture')
        @unittest.expectedFailure
        def test_unexpected(self): pass
    def check(methods,expected=None):
        suite=unittest.TestSuite(Probe('test_'+m) for m in methods)
        plan=list(ids(suite)) if expected is None else expected
        exercise(suite,plan,dict(executed=[]),io.StringIO())
    check(['ok'])
    ok=Probe('test_ok').id()
    rejected=[]
    for method in ('unawaited', 'generator', 'async_generator'):
        try:
            check([method])
        except ValueError as exc:
            if str(exc) != 'unexecuted test body: ' + Probe('test_' + method).id():
                raise
            rejected.append(method)
        else:
            raise RuntimeError('unexecuted test counted as passing: ' + method)
    wrapped = unittest.TestSuite([Probe('test_wrapper')])
    output = io.StringIO()
    record = dict(executed=[])
    try:
        exercise(wrapped, list(ids(wrapped)), record, output)
    except ValueError:
        if (record['executed'] or record.get('failures') != [Probe('test_wrapper').id()]
                or 'test returned an unconsumed result:' not in output.getvalue()):
            raise
        rejected.append('wrapper')
    else:
        raise RuntimeError('unconsumed wrapper result counted as passing')
    for reason,methods,plan in (
            ('empty',[],None),('omitted',[],[ok]),('duplicate',['ok','ok'],None),
            ('unknown',['ok'],['other']),('skipped',['skip'],None),
            ('failed',['fail'],None),('dependency',['dependency'],None),
            ('expected-failure',['expected'],None),('unexpected-success',['unexpected'],None)):
        try:
            check(methods,plan)
        except ValueError:
            rejected.append(reason)
        else:
            raise RuntimeError('invalid test inventory accepted: '+reason)
    for reason,raw in [('duplicate-module','{"a":1,"a":2}'),('empty-module','{"a":0}')]:
        try:
            inventory(raw)
        except ValueError:
            rejected.append(reason)
        else:
            raise RuntimeError('invalid unit module accepted: '+reason)
    # A custom TestCase can report success without calling the method, or
    # call it repeatedly. Count entry and normal completion independently.
    class Calls(unittest.TestCase):
        def _callTestMethod(self, method):
            for _ in range(self.calls):
                method()
        def test_body(self): pass

    for label, count in [('not-called', 0), ('repeated', 2)]:
        probe = Calls('test_body')
        probe.calls = count
        record = dict(executed=[])
        try:
            exercise(unittest.TestSuite([probe]), [probe.id()], record, io.StringIO())
        except ValueError as exc:
            if (str(exc) != 'test body execution mismatch' or record['executed'] != [probe.id()]
                    or record['started'] != [probe.id()] * count or record['completed'] != record['started']):
                raise
            rejected.append(label)
        else:
            raise RuntimeError('invalid invocation count accepted: ' + label)
    for label, source in [('free-test', 'def test_one(): pass'),
                          ('async-free-test', 'async def test_one(): pass'),
                          ('conditional-test', 'if True:\n    def test_one(): pass')]:
        try:
            declared_methods('fixture', source)
        except ValueError as exc:
            if str(exc) != 'unaccounted test definition in fixture':
                raise
            rejected.append(label)
        else:
            raise RuntimeError('unaccounted definition accepted: ' + label)
    return rejected


def source_checks(record):
    # The same public checks run locally and in the hosted job.
    subprocess.run(['git','diff','--quiet','HEAD','--'],check=True)
    if subprocess.check_output(['git','ls-files','--others','--exclude-standard']):
        raise ValueError('untracked input in verification checkout')
    record['entry_sha256']=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    record['inventory_sha256']=hashlib.sha256((root/'scripts/unit-counts.json').read_bytes()).hexdigest()
    record['checksums_sha256']=hashlib.sha256((root/'SHA256SUMS').read_bytes()).hexdigest()
    subprocess.run(['sha256sum','--strict','-c','SHA256SUMS'],check=True)
    record['checks'].append('checksums')
    scripts=sorted(root.glob('*.sh'))
    if not scripts:
        raise ValueError('missing shell scripts')
    for script in scripts:
        subprocess.run(['bash','-n',str(script)],check=True)
        record['syntax'].append(script.name)
    record['checks'].append('shell')
    pattern=r'BEGIN .*PRIVATE KEY|hooks[.]office[.]com/|github_pat_[a-zA-Z0-9_]{20,}'
    scan=subprocess.run(['grep','-E',pattern,*map(str,scripts),'README.md'],stdout=subprocess.DEVNULL)
    if scan.returncode!=1:
        raise ValueError('source content check failed or incomplete')
    record['checks'].append('content')


if __name__=='__main__':
    os.chdir(root)
    rev=subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip()
    start=time.monotonic()
    record=dict(revision=rev,checks=[],syntax=[],registered=[],executed=[],discovered=[],
                skips=[],failures=[],count=0,python=sys.version,passed=False)
    try:
        if not re.fullmatch(r'(?!0+$)(?:[0-9a-f]{40}|[0-9a-f]{64})',rev) or rev!=os.environ.get('GITHUB_SHA',rev):
            raise SystemExit('wrong revision')
        source_checks(record)
        record['negative_guards']=guards()
        if len(set(record['negative_guards']))!=20:
            raise ValueError('missing negative control')
        counts=inventory((root/'scripts/unit-counts.json').read_text())
        found=set(subprocess.check_output(['git','ls-files','-z','*.py'],text=True).split('\0'))
        modules=sorted(counts)
        tests={name for name in found if Path(name).name.startswith('test') or name.endswith('_test.py')}
        required={m+'.py' for m in modules}|{'test_patch_docker.py'}
        record['files']=dict(required=sorted(required),discovered=sorted(tests),
                             missing=sorted(required-tests),unclassified=sorted(tests-required))
        if required!=tests:
            raise ValueError('missing or unclassified test file')
        plan=[]
        for module in modules:
            methods=declared_methods(module,(root/(module+'.py')).read_text())
            if len(methods)!=counts[module] or not methods:
                raise SystemExit('Changed case inventory: '+module)
            plan.extend(methods)
        record['registered']=plan
        exercise(unittest.defaultTestLoader.loadTestsFromNames(modules),plan,record)
        if record['checks']!=['checksums','shell','content'] or not record['syntax']:
            raise ValueError('missing preflight evidence')
        record['passed']=True
    except BaseException as error:
        record['failure_type']=type(error).__name__
        raise
    finally:
        record['duration_ms']=round((time.monotonic()-start)*1000)
        data=json.dumps(record,sort_keys=True)
        print(data,flush=True)
        output=Path(os.environ.get('RUNNER_TEMP') or subprocess.check_output(['git','rev-parse','--absolute-git-dir'],text=True).strip())
        dest=output/('unit-'+rev+'.json')
        tmp=dest.with_suffix('.tmp')
        tmp.write_text(data+'\n')
        tmp.replace(dest)
