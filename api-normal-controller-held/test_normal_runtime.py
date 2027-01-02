import copy,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import normal_runtime as U
import first_target as F
import runtime_adapter as L
class Tests(unittest.TestCase):
 def test_source_pins_hard_off(self):
    with self.assertRaises(RuntimeError):U.pins(SimpleNamespace(NORMAL_PACKAGE_SHA='a'*64,NORMAL_RECEIPT_SHA='b'*64,NORMAL_SELF_SHA='c'*64))
 def test_actual_disposable_package_members_and_drift(self):
    names=('normal_plan.py','normal_authority.py','normal_receive.py','normal_target.py','normal_builder.py','normal_apply.py','normal_runtime.py','normal-target-receipt.json','legacy-loader.py','legacy-receive-base.py','legacy-receive-fresh.py','capacity_profile.py','receive_target.py','first_target.py')
    with tempfile.TemporaryDirectory() as td:
      root=Path(td)
      for name in names:(root/name).write_bytes(name.encode())
      manifest=''.join(U.sha((root/n).read_bytes())+'  '+n+'\n' for n in names).encode();(root/'SHA256SUMS').write_bytes(manifest)
      roll=SimpleNamespace(NORMAL_PACKAGE_SHA=U.sha(manifest),NORMAL_RECEIPT_SHA=U.sha((root/'normal-target-receipt.json').read_bytes()),NORMAL_SELF_SHA='c'*64,trusted_read=lambda p:p.read_bytes())
      with patch.object(U,'READY',True),patch.object(U,'NORMAL_ROOT',root):
        self.assertEqual(set(U.read_package(roll)),set(names))
        (root/'normal_plan.py').write_bytes(b'foreign')
        with self.assertRaises(RuntimeError):U.read_package(roll)
        (root/'normal_plan.py').write_bytes(b'normal_plan.py');(root/'unknown').touch()
        with self.assertRaises(RuntimeError):U.read_package(roll)
 def test_exact_committed_marker_and_boot(self):
    receipt=b'synthetic exact signed input placeholder'
    roll=SimpleNamespace(NORMAL_PACKAGE_SHA='a'*64,NORMAL_RECEIPT_SHA=U.sha(receipt),NORMAL_SELF_SHA='c'*64,source_boot_id=lambda:'boot',source_lock_identities=lambda f:[[i]*6 for i in range(4)])
    source=dict(manifest_sha256=F.EDGE_MANIFEST,marker_sha256='a'*64,water_sha256='b'*64,pair_sha256='c'*64,package_sha256='d'*64)
    marker=dict(schema='api-normal-controller-source-committed-v1',mode=U.MODE,source_sha256='c'*64,package_sha256='a'*64,receipt_sha256=U.sha(receipt),initial_state_sha256='d'*64,initial_packet_sha256='e'*64,boot_id='boot',lock_identities=roll.source_lock_identities(None),edge_source=source)
    packet=dict(mode='NORMAL_UPGRADE',schema='api-normal-stage-authority-v1',target=dict(receipt_sha256=U.sha(receipt)))
    with patch.object(U,'READY',True):
      self.assertEqual(U.validate_committed(L.raw(marker),roll,None,{'normal-target-receipt.json':receipt},packet),marker)
      for k,v in [('mode','optional'),('boot_id','other'),('source_sha256','f'*64),('receipt_sha256','f'*64),('lock_identities',[])]:
        m=dict(marker,**{k:v})
        with self.subTest(k=k),self.assertRaises(RuntimeError):U.validate_committed(L.raw(m),roll,None,{'normal-target-receipt.json':receipt},packet)
      with self.assertRaises(RuntimeError):U.validate_committed(L.raw(marker),roll,None,{'normal-target-receipt.json':receipt},dict(packet,mode='OPTIONAL'))
 def test_existing_marker_metadata_no_contents(self):
    with tempfile.TemporaryDirectory() as td:
      p=Path(td)/'optional'
      U.absent(p)
      p.symlink_to(Path(td)/'missing')
      with self.assertRaises(RuntimeError):U.absent(p)
      self.assertTrue(p.is_symlink())
