import ast,contextlib,hashlib,io,json,sys,types,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).parent
def sha(b):return hashlib.sha256(b).hexdigest()
class Tests(unittest.TestCase):
 def setUp(self):
    p=ROOT/'normal-entry.py';self.raw=p.read_bytes();self.m=types.ModuleType('fixture_normal_commission');self.m.__file__=str(p);exec(compile(self.raw,str(p),'exec'),self.m.__dict__)
 def test_exact_package_and_non_circular_pins(self):
    m=self.m;pkg=ROOT/'normal-controller-v1'
    self.assertEqual(sha((pkg/'SHA256SUMS').read_bytes()),m.NORMAL_PACKAGE_SHA)
    self.assertEqual((pkg/'SHA256SUMS').read_bytes(),''.join(v+'  '+n+'\n' for n,v in sorted(m.NORMAL_MEMBERS.items())).encode('ascii'))
    self.assertEqual({p.name for p in pkg.iterdir()},set(m.NORMAL_MEMBERS)|{'SHA256SUMS'})
    for n,h in m.NORMAL_MEMBERS.items():self.assertEqual(sha((pkg/n).read_bytes()),h)
    self.assertEqual(sha((ROOT/'normal-roll.py').read_bytes()),m.NORMAL_SOURCE_SHA)
    self.assertEqual(sha((ROOT/'normal-adopt.py').read_bytes()),m.NORMAL_ADOPT_SHA)
    for p in [ROOT/'normal-roll.py',ROOT/'normal-adopt.py',pkg/'normal_runtime.py',pkg/'normal_apply.py',pkg/'normal_builder.py']:
        tree=ast.parse(p.read_text());self.assertTrue(any(isinstance(x,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='READY' for t in x.targets) and isinstance(x.value,ast.Constant) and x.value.value is False for x in tree.body))
    self.assertFalse(m.ADOPT_READY)
 def test_actual_custody_rejects_each_tampered_member_and_outer_source(self):
    import shutil,tempfile
    m=self.m;pkg=ROOT/'normal-controller-v1'
    with tempfile.TemporaryDirectory() as td:
        root=Path(td)/'held';root.mkdir();shutil.copytree(pkg,root/'normal-controller-v1')
        for n in ('normal-roll.py','normal-adopt.py','normal-prefetch.py'):shutil.copyfile(ROOT/n,root/n)
        reader=types.SimpleNamespace(trusted_root_file=lambda p:p.read_bytes())
        records=m.verify_commission_bytes(reader,root)
        self.assertEqual(records[1],(pkg/'normal-target-receipt.json').read_bytes())
        for path in [root/'normal-controller-v1'/n for n in sorted(set(m.NORMAL_MEMBERS)|{'SHA256SUMS'})]+[root/n for n in ('normal-roll.py','normal-adopt.py','normal-prefetch.py')]:
            before=path.read_bytes();path.write_bytes(before+b'\n')
            with self.subTest(path=path.name),self.assertRaises(RuntimeError):m.verify_commission_bytes(reader,root)
            path.write_bytes(before)
        extra=root/'normal-controller-v1'/'extra.py';extra.write_bytes(b'foreign')
        with self.assertRaises(RuntimeError):m.verify_commission_bytes(reader,root)
 def test_exact_nested_loader_target_and_adoption_pins(self):
    pkg=ROOT/'normal-controller-v1';m=self.m
    def constants(file):
        t=ast.parse(file.read_text())
        return {node.targets[0].id:ast.literal_eval(node.value) for node in t.body if isinstance(node,ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Name) and isinstance(node.value,ast.Constant)}
    roll=constants(ROOT/'normal-roll.py');adopt=constants(ROOT/'normal-adopt.py')
    target=constants(pkg/'normal_target.py');receive=constants(pkg/'normal_receive.py')
    self.assertEqual(roll['LEGACY_LOADER_SHA'],sha((pkg/'legacy-loader.py').read_bytes()))
    self.assertEqual(roll['NORMAL_PACKAGE_SHA'],adopt['NORMAL_PACKAGE_SHA']);self.assertEqual(roll['NORMAL_PACKAGE_SHA'],m.NORMAL_PACKAGE_SHA)
    self.assertEqual(adopt['NORMAL_SOURCE_SHA'],m.NORMAL_SOURCE_SHA)
    self.assertEqual(roll['NORMAL_RECEIPT_SHA'],adopt['NORMAL_RECEIPT_SHA'])
    self.assertEqual(roll['NORMAL_RECEIPT_SHA'],target['RECEIPT_SHA']);self.assertEqual(target['RECEIPT_SHA'],receive['NORMAL_RECEIPT_SHA'])
    self.assertEqual(target['COMPOSE_BLOB'],receive['NORMAL_COMPOSE_BLOB'])
    self.assertIs(roll['READY'],False);self.assertIs(adopt['READY'],False);self.assertIsNone(roll['NORMAL_SELF_SHA'])
    self.assertEqual(sha((pkg/'legacy-receive-base.py').read_bytes()),m.BASE_CHECK_SHA)
    self.assertEqual(sha((pkg/'legacy-receive-fresh.py').read_bytes()),m.FRESH_CHECK_SHA)
 def test_actual_held_roll_entry_and_loader_custody_before_import(self):
    import subprocess
    p=ROOT/'normal-roll.py';pkg=ROOT/'normal-controller-v1'
    real=subprocess.run(['/usr/bin/python3','-I','-B',str(p),'api'],capture_output=True,timeout=10)
    self.assertEqual(real.returncode,1);self.assertEqual(real.stderr,b'HOLD_API_NORMAL_RUNTIME_NOT_COMMISSIONED\n')
    roll=types.ModuleType('fixture_held_normal_roll');roll.__file__=str(p);exec(compile(p.read_bytes(),str(p),'exec'),roll.__dict__)
    seen=[]
    legacy=types.SimpleNamespace(load_package=lambda _:('legacy','adapter','authority','builder','other'))
    def load(name,path,data):
        seen.append((name,path,hashlib.sha256(data).hexdigest()))
        return legacy if name=='api_normal_original_loader' else types.SimpleNamespace()
    with patch.object(roll,'READY',True),patch.object(roll,'SOURCE',p),patch.object(roll,'PACKAGE',pkg),patch.object(roll,'trusted_read',side_effect=lambda path:path.read_bytes()),patch.object(roll,'load',side_effect=load):
        out=roll.load_all();self.assertEqual(out[1:4],('legacy','adapter','authority'));self.assertEqual(seen[0],('api_normal_original_loader',pkg/'legacy-loader.py',roll.LEGACY_LOADER_SHA))
        self.assertEqual(legacy.NORMAL_SELF_SHA,sha(p.read_bytes()));out[-1]()
    seen.clear()
    def tamper(path):
        data=path.read_bytes()
        return data+b'x' if path==pkg/'legacy-loader.py' else data
    with patch.object(roll,'READY',True),patch.object(roll,'SOURCE',p),patch.object(roll,'PACKAGE',pkg),patch.object(roll,'trusted_read',side_effect=tamper),patch.object(roll,'load',side_effect=load):
        with self.assertRaises(RuntimeError):roll.load_all()
    self.assertFalse(seen)
 def test_explicit_commission_held_before_bootstrap(self):
    m=self.m;m.SELF_RAW=self.raw;m.SELF_SHA=sha(self.raw)
    with patch.object(m.os,'geteuid',return_value=0),patch.object(m.sys,'argv',[m.__file__,'--commission']),patch.object(m,'run_verified',side_effect=AssertionError('host read')):
        with self.assertRaisesRegex(SystemExit,'SOURCE_COMMISSION_NOT_AUTHORIZED'):m.main(('--commission',))
 def test_readonly_dispatch_synthetic_exact_summary(self):
    m=self.m;m.SELF_RAW=self.raw;m.SELF_SHA=sha(self.raw)
    receipt=json.loads((ROOT/'normal-controller-v1/normal-target-receipt.json').read_bytes())
    t=dict(release=dict(version=receipt['version'],revision=receipt['revision'],order=[receipt['run'],receipt['attempt']],carrier_ref=receipt['carrier']['name']+'@'+receipt['carrier']['digest']),receipt_sha256=m.NORMAL_RECEIPT_SHA,both_slots_adopted=False,activation_authorized=False,publication_authorized=False)
    result=dict(target=t,mode='NORMAL_UPGRADE',mount_plan_sha256='a'*64,initial_state_sha256='b'*64,activation_authorized=False,publication_authorized=False,source_controller_applied=False)
    expected=m.summary(result);result['private_internal_packet_sentinel']={'private':'raw data'};calls=[]
    def clobber(root,runner,command):
        calls.append(command);m.sys.argv=['candidate-roll.py','api'];return result
    for args in (('--check',),('--check','--verbose'),('--check','--debug')):
        with patch.object(m.os,'geteuid',return_value=0),patch.object(m.os,'umask'),patch.object(m.os,'environ',{}),patch.object(m.sys,'argv',[m.__file__,*args]),patch.object(m,'run_verified',side_effect=clobber),contextlib.redirect_stdout(io.StringIO()) as out:m.entrypoint()
        actual=json.loads(out.getvalue());self.assertEqual(actual,expected);self.assertNotIn('private_internal_packet_sentinel',out.getvalue());self.assertFalse(actual['source_controller_applied'])
    self.assertEqual(calls,['--check']*3)
    # Both direct helper and actual CLI reject uncommissioned operation before
    # package/host reads, irrespective of ambient argv or debug mode.
    for args in (('--commission',),('--commission','--debug')):
        with patch.object(m.os,'geteuid',return_value=0),patch.object(m.sys,'argv',[m.__file__,*args]),patch.object(m,'run_verified',side_effect=AssertionError('host read')),self.assertRaisesRegex(SystemExit,'SOURCE_COMMISSION_NOT_AUTHORIZED'):m.entrypoint()
    with self.assertRaisesRegex(SystemExit,'SOURCE_COMMISSION_NOT_AUTHORIZED'):m.run_verified(Path('/not-used'),None,'--commission')
    # The actual helper and main consume only explicit captured command,
    # never global argv after authenticated loader imports.
    for name in ('main','run_verified'):
        node=next(n for n in ast.parse(self.raw).body if isinstance(n,ast.FunctionDef) and n.name==name)
        self.assertFalse(any(isinstance(n,ast.Attribute) and n.attr=='argv' for n in ast.walk(node)))
