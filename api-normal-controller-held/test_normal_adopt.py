import os,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import normal_adopt as A
import normal_runtime as U
class Tests(unittest.TestCase):
 def test_hard_off_before_dependencies(self):
    with self.assertRaisesRegex(RuntimeError,'NORMAL_ADOPT_NOT_COMMISSIONED'):A.commission(*([None]*16))
 def test_actual_disposable_exclusive_package(self):
    with tempfile.TemporaryDirectory() as td:
      root=Path(td);dest=root/'normal-controller-v1'
      local=SimpleNamespace(exists=lambda p:p.exists() or p.is_symlink(),read=lambda p:p.read_bytes(),lineage=lambda p:None,syncdir=lambda p:None)
      def rename(src,dst):
        self.assertFalse(dst.exists());os.rename(src,dst)
      adopter=SimpleNamespace(rename_new=rename)
      data={'normal_plan.py':b'code','SHA256SUMS':b'fixture'}
      with patch.object(U,'NORMAL_ROOT',dest),patch.object(U.L,'ROOT',root):
        A.write_new_package(local,adopter,data,lambda:None)
        self.assertEqual({p.name:p.read_bytes() for p in dest.iterdir()},data)
        A.write_new_package(local,adopter,data,lambda:None)
        (dest/'normal_plan.py').write_bytes(b'foreign')
        with self.assertRaises(RuntimeError):A.write_new_package(local,adopter,data,lambda:None)
        self.assertEqual((dest/'normal_plan.py').read_bytes(),b'foreign')
 def test_actual_launcher_hard_off(self):
    import subprocess
    p=Path(__file__).with_name('normal_roll.py')
    r=subprocess.run(['/usr/bin/python3','-I','-B',str(p),'api'],capture_output=True,timeout=10)
    self.assertEqual(r.returncode,1);self.assertEqual(r.stderr,b'HOLD_API_NORMAL_RUNTIME_NOT_COMMISSIONED\n')
 def test_context_exit_late_drift_real_marker_sticky_foreign_unchanged(self):
    import contextlib,hashlib
    from types import SimpleNamespace
    import runtime_adapter as L
    import first_target as F
    names={'normal_plan.py','normal_authority.py','normal_receive.py','normal_target.py','normal_builder.py','normal_apply.py','normal_runtime.py','normal-target-receipt.json','legacy-loader.py','legacy-receive-base.py','legacy-receive-fresh.py','capacity_profile.py','receive_target.py','first_target.py'}
    data={n:n.encode() for n in names};data['SHA256SUMS']=''.join(A.sha(v)+'  '+n+'\n' for n,v in sorted(data.items())).encode()
    old=b'legacy';new=b'normal source'
    packet=dict(initial_state_sha256='a'*64,source=dict(manifest_sha256=F.EDGE_MANIFEST,marker_sha256='a'*64,water_sha256='b'*64,pair_sha256='c'*64,package_sha256='d'*64))
    for variant in ('late-owned','foreign-committed','foreign-intent'):
      with self.subTest(variant=variant),tempfile.TemporaryDirectory() as td:
        root=Path(td);source=root/'roll.py';state=root/'state.json';intent=root/'normal.intent';complete=root/'normal.committed';dest=root/'normal-controller-v1'
        source.write_bytes(old);state.write_bytes(b'old state')
        class Local:
          def read(self,p):return p.read_bytes()
          def exists(self,p):return p.exists() or p.is_symlink()
          def lineage(self,p):self_root=root;assert p==self_root
          def syncdir(self,p):pass
          def backup(self,p,b):
            if not self.exists(p):
                fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
                with os.fdopen(fd,'wb') as f:f.write(b)
            if p.read_bytes()!=b:raise RuntimeError('foreign')
          def replace(self,p,a,b):
            assert p.read_bytes()==a;p.write_bytes(b)
          def remove_exact(self,p,b):
            assert p.read_bytes()==b;p.unlink()
        local=Local()
        @contextlib.contextmanager
        def locks():
            yield (1,2,3,4),lambda x:None
            if variant=='foreign-committed':complete.write_bytes(b'foreign-committed')
            if variant=='foreign-intent':intent.write_bytes(b'foreign-intent')
            raise RuntimeError('late fence drift')
        adapter=SimpleNamespace(held_app_locks=locks,LOCKS=('a','b','c','d'))
        adopter=SimpleNamespace(STATE=state,CURRENT=source,OLD=A.sha(old),paused=lambda l:None,stage_locked=lambda *a:None,rename_new=os.rename)
        roll=SimpleNamespace(source_boot_id=lambda:'boot',source_lock_identities=lambda f:[[i]*6 for i in f])
        def prove(*args):args[-1]();return packet
        with patch.object(A,'READY',True),patch.object(A.R,'READY',True),patch.object(U,'READY',True),patch.object(A,'NORMAL_SOURCE_SHA',A.sha(new)),patch.object(A,'NORMAL_PACKAGE_SHA',A.sha(data['SHA256SUMS'])),patch.object(A,'NORMAL_RECEIPT_SHA',A.sha(data['normal-target-receipt.json'])),patch.object(U,'SOURCE',source),patch.object(U,'SOURCE_INTENT',intent),patch.object(U,'SOURCE_COMMITTED',complete),patch.object(U,'OPTIONAL_INTENT',root/'optional-intent'),patch.object(U,'OPTIONAL_COMMITTED',root/'optional-complete'),patch.object(U,'NORMAL_ROOT',dest),patch.object(U.L,'ROOT',root),patch.object(A.R,'normal_check_locked',side_effect=prove):
          with self.assertRaises(RuntimeError):A.commission(None,None,roll,None,adapter,None,None,root,local,adopter,None,None,lambda:None,data['normal-target-receipt.json'],new,data)
        self.assertEqual(source.read_bytes(),new)
        if variant=='late-owned':
            self.assertTrue(intent.exists());self.assertEqual(L.strict(intent.read_bytes())['schema'],'api-normal-controller-source-intent-v1')
            self.assertEqual(L.strict(complete.read_bytes())['schema'],'api-normal-controller-source-committed-v1')
        elif variant=='foreign-committed':
            self.assertEqual(complete.read_bytes(),b'foreign-committed');self.assertFalse(intent.exists())
        else:self.assertEqual(intent.read_bytes(),b'foreign-intent')
