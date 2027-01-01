import hashlib,json,sys,types,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'baseline'))
import normal_authority as A
import normal_receive as C
import normal_apply
from test_normal_plan import fixture
class Tests(unittest.TestCase):
 def test_hard_off_before_any_dependency(self):
    with self.assertRaisesRegex(RuntimeError,'SIGNED_NORMAL_CONTRACT_REQUIRED'):
        C.normal_check(*([None]*14))
    with self.assertRaisesRegex(RuntimeError,'SIGNED_NORMAL_CONTRACT_REQUIRED'):
        C.validate_bound_target(b'anything',{},[1,1])
    with self.assertRaisesRegex(RuntimeError,'APPLY_NOT_COMMISSIONED'):normal_apply.stage_and_promote(None,None,None,None,None)
 def test_authority_shared_reads_not_owner_pin(self):
    class Common:
        def __init__(self,*args):raise AssertionError('owner constructor')
        def checked(self):self.fence(('locks',))
        def marker(self,*a):raise AssertionError()
        docker=jobs=exact_job=health=broker_stage_mounts=marker
        def signed(self,proof):
            snap=fixture()['active_mounts' if proof['slot']=='blue' else 'retained_mounts'];rows={}
            for k,v in proof['roles'].items():rows[k]={'Id':v['container_id'],'Image':v['config'],'Mounts':snap[k],'State':{'Running':proof['slot']=='blue','Pid':123 if proof['slot']=='blue' else 0}}
            return {},rows,()
        def inspect(self,kind,config):return {'Id':config,'Config':{'Labels':{}}}
        def broker_capability(self,proof):return False
    snap=fixture()['snapshot'];raw=json.dumps(snap).encode();reads=[]
    module=types.SimpleNamespace(Authority=Common,ROOT=Path('/fixed'),read=lambda p,*a:(reads.append(p.name),raw if p.name=='runtime.json' else hashlib.sha256(raw).hexdigest().encode())[1],strict=json.loads)
    locks=[];a=A.build_authority(module,lambda p:locks.append(p),None)
    fake_signed=patch.object(a,'signed',side_effect=lambda p,**kw:Common.signed(a,p));fake_signed.start();self.addCleanup(fake_signed.stop)
    self.assertFalse(hasattr(a,'owner_pin'));self.assertFalse(hasattr(a,'broker_host_custody'));self.assertFalse(hasattr(a,'broker_stage_bound'))
    self.assertEqual(a.broker_snapshot(),snap);self.assertEqual(reads,['runtime.json','runtime.sha256','runtime.json','runtime.sha256'])
    f=fixture()
    with patch.object(A,'namespace_absence',return_value=('marker-absent',('1',2,3))) as probe:
        self.assertEqual(a.enrollment_absent(f['active'],f['retained']),{'state':'not-commissioned','active_marker':False,'retained_marker':False});self.assertEqual(probe.call_count,2)
    for value in ('foreign','drone0-private-bootstrap-ready-v1',None):
        with patch.object(a,'inspect',return_value={'Id':f['active']['roles']['broker']['config'],'Config':{'Labels':{'net.dawn.broker-capability':value}}}),self.assertRaises(RuntimeError):a.enrollment_absent(f['active'],f['retained'])
    with patch.object(A,'namespace_absence',side_effect=RuntimeError('marker-present')),self.assertRaises(RuntimeError):a.enrollment_absent(f['active'],f['retained'])
    module.read=lambda p,*a:b'bad'
    with self.assertRaises(RuntimeError):a.broker_snapshot()
 def test_actual_synthetic_namespace_metadata_only(self):
    import tempfile,os
    with tempfile.TemporaryDirectory() as d:
        proc=Path(d)/'123';proc.mkdir();(proc/'ns').mkdir();(proc/'ns/mnt').touch();(proc/'stat').write_text('123 (broker) '+' '.join(['S']+['1']*25))
        (proc/'root').mkdir()
        with patch.object(A,'Path',side_effect=lambda value:Path(d) if value=='/proc' else Path(value)),patch.object(A,'NAMESPACE_UIDS',(os.getuid(),)):
            self.assertEqual(A.namespace_absence(123)[0],'namespace-path-absent')
            enroll=proc/'root/drone-enroll';enroll.mkdir(mode=0o700)
            self.assertEqual(A.namespace_absence(123)[0],'namespace-path-absent')
            public=enroll/'public';public.mkdir(mode=0o700)
            self.assertEqual(A.namespace_absence(123)[0],'marker-absent')
            marker=public/'drone0-capability-ready-v1.json'
            marker.write_bytes(b'NEVER_READ_SENTINEL')
            with self.assertRaises(RuntimeError):A.namespace_absence(123)
            marker.unlink();marker.symlink_to(proc/'root')
            with self.assertRaises(RuntimeError):A.namespace_absence(123)
            marker.unlink();public.chmod(0o777)
            with self.assertRaises(RuntimeError):A.namespace_absence(123)
            public.chmod(0o700);public.rmdir();public.symlink_to(proc/'root',target_is_directory=True)
            with self.assertRaises(OSError):A.namespace_absence(123)
if __name__=='__main__':unittest.main()
