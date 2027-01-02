import unittest
from unittest.mock import Mock,patch
import worker3_update as u
D='sha256:'+'1'*64;I='sha256:'+'2'*64;E='sha256:'+'3'*64;OLD='sha256:'+'4'*64;NEW='sha256:'+'5'*64
A='a'*64;B='b'*64;C='c'*64
def release(n=7,**kw):
    return dict(order=[n,1],version='2026.12.27-017.1',revision=A,envelope_digest=D,image_digest=I)|kw
def applied(**kw):return dict(release(),image_id=OLD,container_id=A,verified_at=100)|kw
class Tests(unittest.TestCase):
    def test_near_expiry_and_expired_never_mutate(self):
        ext=b'X509v3 Basic Constraints: critical\n CA:FALSE\nX509v3 Extended Key Usage:\n TLS Web Client Authentication\n'
        fp=u.sha(b'pub')
        for label in ('expired','near-expiry'):
            with patch.object(u,'openssl',side_effect=[('subject=CN=dawn-'+fp[:16]).encode(),b'pem',b'pub',ext,ValueError(label)]) as cmd,patch.object(u.subprocess,'run') as chain:
                with self.assertRaises(ValueError):u.verify_chain(b'ca',b'issuer',b'leaf',fp)
                self.assertEqual(cmd.call_args.args,('x509','-noout','-checkend','900'))
                chain.assert_not_called()
            m=Mock();m.image.return_value={'Id':OLD}
            with patch.object(u,'current'),patch.object(u,'health',return_value=True),patch.object(u,'certificate_window',side_effect=ValueError(label)),patch.object(u,'write') as write,patch.object(u,'remove_known') as rm:
                with self.assertRaises(ValueError):u.transition(m,release(8),applied(),NEW)
                write.assert_not_called();rm.assert_not_called()
    def test_expiry_rechecked_after_intent(self):
        m=Mock();m.image.return_value={'Id':OLD}
        with patch.object(u,'current'),patch.object(u,'health',return_value=True),patch.object(u,'certificate_window',side_effect=[None,ValueError('near expiry')]),patch.object(u,'write') as write,patch.object(u,'remove_known') as rm,patch.object(u,'no_container',return_value=False) as absent:
            with self.assertRaises(ValueError):u.transition(m,release(8),applied(),NEW)
            write.assert_called_once();rm.assert_not_called();absent.assert_not_called()
    def test_exact_fresh_command_and_no_persistence(self):
        a=u.command(u.WORKER+'@'+I)
        self.assertEqual(a[a.index('--network')+1],u.NETWORK)
        self.assertEqual(a[a.index('--restart')+1],'no');self.assertEqual(a[a.index('--name')+1],u.NAME)
        self.assertNotIn('--publish',a);self.assertNotIn('docker.sock',' '.join(a));self.assertIn('--read-only',a)
        self.assertIn(b'OnCalendar=*-*-* *:00/2:00 UTC',u.TIMER_RAW)
        self.assertNotIn(b'dawn-worker-update',u.SERVICE_RAW+u.TIMER_RAW)
        with self.assertRaises(ValueError):u.command(u.WORKER+':latest')
    def test_monotonic_and_failed_floor(self):
        self.assertFalse(u.decide(release(),applied(),None))
        self.assertTrue(u.decide(release(8),applied(),None))
        self.assertFalse(u.decide(release(8),applied(),release(8)))
        for v,f in [(release(6),None),(release(image_digest=E),None),(release(8,image_digest=E),release(8)),(release(8),release(9))]:
            with self.assertRaises(ValueError):u.decide(v,applied(),f)
    def test_success_only_after_heartbeat(self):
        m=Mock();m.image.return_value={'Id':OLD}
        d=release(8)
        with patch.object(u,'certificate_window'),patch.object(u,'current'),patch.object(u,'health',return_value=True),patch.object(u,'write') as write,patch.object(u,'remove_known') as rm,patch.object(u,'create',return_value=B),patch.object(u,'wait') as wait,patch.object(u,'known') as known,patch.object(u,'call') as call,patch.object(u.Path,'unlink'):
            u.transition(m,d,applied(),NEW)
            rm.assert_called_once_with(A,OLD);wait.assert_called_once_with(B);known.assert_called_once_with(B,NEW,restart='no')
            call.assert_called_once_with('docker','update','--restart','unless-stopped',B)
            self.assertEqual(write.call_args_list[0].args[0],u.PENDING)
            self.assertEqual(write.call_args_list[1].args[1]['container_id'],B)
    def test_candidate_failure_restores_old_exact(self):
        m=Mock();m.image.return_value={'Id':OLD}
        with patch.object(u,'certificate_window'),patch.object(u,'current'),patch.object(u,'health',return_value=True),patch.object(u,'write') as write,patch.object(u,'remove_known') as rm,patch.object(u,'create',side_effect=[B,C]),patch.object(u,'wait',side_effect=[ValueError('bad'),None]),patch.object(u,'known'),patch.object(u,'call',side_effect=[b'[{"HostConfig":{"RestartPolicy":{"Name":"no"}}}]',b'']) as call,patch.object(u,'no_container',return_value=True),patch.object(u.Path,'unlink'):
            with self.assertRaises(ValueError):u.transition(m,release(8),applied(),NEW)
            self.assertEqual(rm.call_args_list[1].args,(B,NEW));self.assertEqual(write.call_args_list[1].args[1]['container_id'],C)
            self.assertEqual(write.call_args_list[-1].args[0],u.FAILED)
    def test_uncertain_create_never_blindly_restores(self):
        m=Mock();m.image.return_value={'Id':OLD}
        with patch.object(u,'certificate_window'),patch.object(u,'current'),patch.object(u,'health',return_value=True),patch.object(u,'write') as write,patch.object(u,'remove_known'),patch.object(u,'create',side_effect=ValueError('uncertain')) as create,patch.object(u,'no_container',return_value=False),patch.object(u.Path,'unlink') as unlink:
            with self.assertRaises(ValueError):u.transition(m,release(8),applied(),NEW)
            create.assert_called_once();write.assert_called_once();unlink.assert_not_called()
if __name__=='__main__':unittest.main()
