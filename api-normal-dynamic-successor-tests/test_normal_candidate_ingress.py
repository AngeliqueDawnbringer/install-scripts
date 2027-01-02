from unittest.mock import patch
import subprocess
import unittest
from test_normal_candidate_v5 import Fixture,digest,mfest,sha
import normal_candidate_ingress as I
import normal_candidate_v5 as C

class Runner:
    def __init__(self,f):
        self.f=f;self.calls=[];self.fail=False;self.bad_pull=False;self.bad_alias=False
    def __call__(self,args,**kwargs):
        self.calls.append(args)
        assert args[:5]==['/usr/bin/prlimit','--fsize=1048577:1048577','--','/usr/bin/docker',args[4]]
        assert kwargs['env']==I.ENV and kwargs['stderr']==subprocess.DEVNULL and kwargs['stdin']==subprocess.DEVNULL
        if self.fail:raise subprocess.CalledProcessError(1,args)
        operation=args[4:];ref=operation[-1]
        if operation[0]=='pull':
            md='sha256:'+sha(self.f.raw[ref])
            if self.bad_pull:md=digest('wrong')
            kwargs['stdout'].write(('Digest: '+md+'\nStatus: fixture\n').encode())
        else:
            assert operation[:4]==['buildx','imagetools','inspect','--raw']
            raw=self.f.raw[ref]
            if self.bad_alias and ref==C.CHANNEL:raw=mfest(digest('foreign'),True)
            kwargs['stdout'].write(raw+b'\n') # existing producer's one optional CLI LF
        kwargs['stdout'].flush()
        return subprocess.CompletedProcess(args,0)

class Tests(unittest.TestCase):
    def test_exact_authorized_fixed_shape(self):
        f=Fixture();r=Runner(f)
        out=I._capture_prepared(r,f.inspect,f.verify,f.fence,lambda:f.now,f.old)
        self.assertEqual(out['release']['order'],[10,1])
        self.assertTrue(all(x[-1] in f.raw for x in r.calls))
        self.assertEqual(sum(x[4]=='pull' for x in r.calls),9)
        self.assertFalse(out['activation_authorized'])
        self.assertFalse(out['publication_authorized'])

    def test_bad_digest_or_alias_fails_before_role_pulls(self):
        for flag in ('bad_pull','bad_alias'):
            f=Fixture();r=Runner(f);setattr(r,flag,True)
            with self.assertRaises(ValueError):
                I._capture_prepared(r,f.inspect,f.verify,f.fence,lambda:f.now,f.old)
            self.assertEqual(sum(x[4]=='pull' for x in r.calls),1)

    def test_bad_signature_no_role_pulls(self):
        f=Fixture();r=Runner(f);f.signature=b'X'*64
        with self.assertRaises(ValueError):
            I._capture_prepared(r,f.inspect,f.verify,f.fence,lambda:f.now,f.old)
        self.assertEqual(sum(x[4]=='pull' for x in r.calls),2)

    def test_old_channel_no_role_pulls(self):
        f=Fixture();r=Runner(f);f.old['order']=[11,1]
        with self.assertRaises(ValueError):
            I._capture_prepared(r,f.inspect,f.verify,f.fence,lambda:f.now,f.old)
        self.assertEqual(sum(x[4]=='pull' for x in r.calls),2)

    def test_missing_buildx_or_transport_is_typed_hold(self):
        f=Fixture();r=Runner(f);r.fail=True
        with self.assertRaisesRegex(I.Hold,'API_NORMAL_CANDIDATE_TRANSPORT_HOLD'):
            I._capture_prepared(r,f.inspect,f.verify,f.fence,lambda:f.now,f.old)
        self.assertEqual(len(r.calls),1)

    def test_lost_custody_after_raw_zero_subsequent_pull(self):
        f=Fixture();r=Runner(f)
        def fence():
            if len(r.calls)==2:raise ValueError('lost fixture custody')
        with self.assertRaisesRegex(ValueError,'lost fixture custody'):
            I._capture_prepared(r,f.inspect,f.verify,fence,lambda:f.now,f.old)
        self.assertEqual(len(r.calls),2)
        self.assertEqual(sum(x[4]=='pull' for x in r.calls),1)

    def test_remote_failure_still_post_fenced(self):
        f=Fixture();r=Runner(f);r.fail=True;counts=[]
        def fence():counts.append(len(r.calls))
        with self.assertRaises(I.Hold):
            I._capture_prepared(r,f.inspect,f.verify,fence,lambda:f.now,f.old)
        self.assertEqual(counts,[0,1])

    def test_hard_off(self):
        self.assertIs(I.READY,True)
        with patch.object(I,'READY',False),self.assertRaises(I.Hold):I.capture_current(None,None,None,None)

if __name__=='__main__':unittest.main()
