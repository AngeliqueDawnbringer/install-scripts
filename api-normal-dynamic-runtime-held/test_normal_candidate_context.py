import unittest
from copy import deepcopy
from test_normal_candidate_v5 import Fixture,sha
import normal_candidate_context as D

class Tests(unittest.TestCase):
    def setUp(self):
        self.f=Fixture();self.c=self.f.capture()
        self.before={'active':'blue','previous':'green','order':[9,1],'hold':False}
        self.intent={'schema':'api-normal-inactive-stage-v1','slot':'green','control_order':[10,1],
                     'revision':self.c['release']['revision'],'active_proof_sha256':sha(b'active'),
                     'retained':{'slot':'green','role':'fixture'},'mount_plan_sha256':sha(b'layout')}
        self.source=sha(b'own source')
    def bind(self):
        return D.bind(self.c,self.before,self.intent,self.source,self.f.verify,self.f.now)
    def validate(self,r):
        return D.validate(r,self.before,self.intent,self.source,self.f.verify,self.f.now)
    def test_exact_record_recovery_no_alias(self):
        r=self.bind();self.f.now+=8*86400
        self.assertEqual(self.validate(r),self.c)
        # Exact immutable recovery proof does not read mutable channel.
        self.f.raw.clear()
        out=D.reprove(self.c,self.f.inspect,self.f.verify,self.f.fence,lambda:self.f.now,fresh=False)
        self.assertEqual(out,self.c)
    def test_before_and_intent_and_source_drift(self):
        r=self.bind()
        for k in ('before_state_sha256','intent_sha256','source_sha256','candidate_sha256'):
            x=deepcopy(r);x[k]=sha(b'foreign')
            with self.assertRaises(ValueError):self.validate(x)
        self.before['active']='green'
        with self.assertRaises(ValueError):self.validate(r)
    def test_pending_or_no_new_target_denies(self):
        self.before['pending']={}
        with self.assertRaises(ValueError):self.bind()
        self.before.pop('pending');self.c['no_change']=True
        with self.assertRaises(ValueError):self.bind()
    def test_candidate_config_and_signed_payload_drift(self):
        r=self.bind();r['candidate']['roles']['broker']['config_id']=self.c['roles']['worker']['config_id']
        r['candidate_sha256']=D.sha(r['candidate'])
        with self.assertRaises(ValueError):self.validate(r)
        self.f=Fixture();self.c=self.f.capture()
        ref=self.c['release']['carrier_ref']
        self.f.local[ref]['Config']['Labels']['net.dawn.signature']='foreign'
        with self.assertRaises(ValueError):
            D.reprove(self.c,self.f.inspect,self.f.verify,self.f.fence,lambda:self.f.now,fresh=False)
    def test_stale_cannot_new_admit(self):
        self.f.now+=8*86400
        with self.assertRaises(ValueError):self.bind()
    def test_handoff_exact_retained_record_and_new_identity(self):
        old={'slot':'blue','revision':'fixture'}
        self.intent['active_proof_sha256']=D.sha(old)
        record=self.bind()
        q={'old':old,'new':{k:self.c['release'][k] for k in ('carrier_ref','carrier_config','payload_sha256','revision')}}
        self.assertEqual(D.handoff_candidate(record,q,([9,1],[10,1]),self.source,self.f.verify,self.f.now),self.c)
        q['new']['revision']=sha(b'foreign')
        with self.assertRaises(ValueError):
            D.handoff_candidate(record,q,([9,1],[10,1]),self.source,self.f.verify,self.f.now)

    def test_target_shape_no_provider_invention(self):
        v=D.target(self.c)
        self.assertEqual(v['receipt_sha256'],D.sha(self.c))
        self.assertNotIn('artifact_sha256',v)
        self.assertIs(v['activation_authorized'],False)

if __name__=='__main__':unittest.main()
