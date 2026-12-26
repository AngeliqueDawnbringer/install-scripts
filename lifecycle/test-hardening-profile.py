"""Offline selector and receiver control-flow checks; no host operations."""
import ast
from pathlib import Path

def need(ok,msg):
    if not ok:
        raise RuntimeError(msg)

for path in ('roll.py','web.py'):
    tree=ast.parse(Path(__file__).with_name(path).read_text())
    functions={n.name:n for n in tree.body if isinstance(n,ast.FunctionDef)}
    ctx={'require':need}
    exec(compile(ast.Module(body=[functions['hardening_profile']],type_ignores=[]),path,'exec'),ctx)
    f=ctx['hardening_profile']
    assert f({}) is False
    assert f({'hardening':{'schema':1,'profile':'updater-systemd-v1'}}) is True
    for bad in (None, {}, {'schema':True,'profile':'updater-systemd-v1'},
                {'schema':1,'profile':'arbitrary'}, {'schema':1,'profile':'updater-systemd-v1','unit':'ssh.service'},
                {'schema':1,'profile':'updater-systemd-v1','settings':{'ExecStart':'bad'}}):
        try:f({'hardening':bad})
        except RuntimeError:pass
        else:raise AssertionError(bad)
    v=ast.unparse(functions['verify'])
    assert v.index('openssl') < v.index('hardening_profile')
    tick=ast.unparse(functions['tick'])
    assert tick.rfind('promote(') < tick.rfind('ensure_hardening(')
    assert 'systemctl' in ast.unparse(functions['ensure_hardening'])
    assert 'restart' not in ast.unparse(functions['ensure_hardening'])
    print(path, 'selector 8/8; signature first; apply after promotion only')

# Mock systemd and root ownership in a temporary directory, never /etc.
import os, stat, tempfile
class TestPath(type(Path())):
    def lstat(self):
        real=super().lstat()
        values=list(real);values[4]=0
        return os.stat_result(values)

tree=ast.parse(Path(__file__).with_name('roll.py').read_text())
names={'HARDENING_FIELDS','HARDENING_BODY','hardening_profile','ensure_hardening'}
nodes=[n for n in tree.body if (isinstance(n,ast.FunctionDef) and n.name in names) or
       (isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in names for t in n.targets))]
with tempfile.TemporaryDirectory() as td:
    calls=[]
    def mock_run(*args):
        calls.append(args)
        if args[1]=='show':
            return '\n'.join(k+'='+v for k,v in ctx['HARDENING_FIELDS'].items())
        return ''
    def test_path(path):
        if path=='/etc/systemd/system': return TestPath(td)
        assert Path(path).is_relative_to(td)
        return TestPath(path)
    ctx={'require':need,'Path':test_path,'stat':stat,'os':os,'tempfile':tempfile,
         'run':mock_run,'trusted':lambda p:p.read_bytes()}
    exec(compile(ast.Module(body=nodes,type_ignores=[]),'mock-receiver','exec'),ctx)
    fn=ctx['ensure_hardening']
    unit='dawn-web-production.service'
    target=Path(td)/(unit+'.d')/'70-dawn-updater-hardening.conf'
    fn({},unit);assert not target.exists() and not calls
    v={'hardening':{'schema':1,'profile':'updater-systemd-v1'}}
    try:fn(v,'ssh.service')
    except RuntimeError:pass
    else:raise AssertionError
    assert not calls
    fn(v,unit);assert target.read_bytes()==ctx['HARDENING_BODY']
    assert [a[1] for a in calls]==['daemon-reload','show']
    calls.clear();fn(v,unit);assert [a[1] for a in calls]==['show']
    target.unlink();calls.clear()
    ctx['run']=lambda *args:calls.append(args) or ''
    try:fn(v,unit)
    except RuntimeError:pass
    else:raise AssertionError
    assert not target.exists()
    assert [a[1] for a in calls]==['daemon-reload','show','daemon-reload']
print('Mocked fixed-unit install, no-op, idempotency, unrelated unit rejection, rollback PASS')
