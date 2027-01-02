import base64,json,unittest
from unittest.mock import patch,Mock
import worker_oci_update as u
D='sha256:'+'1'*64;I='sha256:'+'2'*64;OLD='sha256:'+'3'*64;NEW='sha256:'+'4'*64
def order(**kwargs):
    return dict(schema='dawn-owner-interim-worker-release-v1',component='mail',envelope_digest=D,source_revision='a'*64,run=77,attempt=2)|kwargs
def data(**kwargs):
    return dict(bases=[],environment='production',version='2026.12.27-014.1',names=list(u.NAMES),component='api',branch='staging',repo='AngeliqueDawnbringer/dawnbringer-api',sha='a'*64,run=77,attempt=2,time=100,images=[D,D,I],runtimes={})|kwargs
def labels(v):
    return {'net.dawn.release':base64.b64encode(json.dumps(v).encode()).decode(),'net.dawn.signature':base64.b64encode(b'a'*64).decode()}
class WorkerOCI(unittest.TestCase):
    def test_commissioned_floor_and_rollback(self):
        floor=u.FLOOR_RELEASE
        d=dict(floor,version='2026.12.27-017.1')
        u.enforce_floor(d,floor)
        for bad in [dict(d,order=[floor['order'][0]-1,1]),dict(d,image_digest=D),dict(d,envelope_digest=I),dict(d,revision='a'*64)]:
            with self.assertRaises(ValueError):u.enforce_floor(bad,floor)
        with self.assertRaises(ValueError):u.enforce_floor(d,dict(floor,order=[1,1]))
        u.enforce_floor(dict(d,order=[floor['order'][0]+1,1]),floor)
    def test_baseline_and_absent_pending_hold(self):
        for records,actual,ok in [
            ({'legacy-baseline.json':dict(legacy_revision=u.LEGACY_REVISION,image_id=OLD)},OLD,True),
            ({'legacy-baseline.json':dict(legacy_revision=u.LEGACY_REVISION,image_id=OLD)},NEW,False),
            ({},OLD,False)]:
            with patch.object(u,'read_record',side_effect=lambda p:records.get(p.name)),patch.object(u,'current',return_value=actual):
                if ok:u.check_baseline()
                else:
                    with self.assertRaises(ValueError):u.check_baseline()
        d=u.verify_envelope(labels(data()),order(),verify=Mock(),now=200)
        txn=dict(d,old_image_id=OLD,image_id=NEW,started=99)
        with patch.object(u,'read_record',return_value=txn),patch.object(u,'current',side_effect=ValueError('absent')),patch.object(u,'recreate') as recreate:
            with self.assertRaises(ValueError):u.recover_pending()
            recreate.assert_not_called()
    def test_root_stage_and_commissioned_floor_order(self):
        source=u.__reviewed_source__
        text=source.split('def install():',1)[1].split('def needs_image',1)[0]
        self.assertIn('source=file_bytes(STAGED,65536)',text)
        self.assertIn('file_bytes(STAGED,65536)==source',text)
        self.assertIn('record(FLOOR,FLOOR_RELEASE)',text)
        self.assertIn('image_id=baseline',text)
        self.assertLess(text.index('record(FLOOR,FLOOR_RELEASE)'),text.index("system('start',TIMER)"))
        self.assertLess(source.index('enforce_floor(desired,read_record(FLOOR))'),source.index('candidate=pull_worker(desired)'))
    def test_exact_pinned_interim_desired(self):
        self.assertEqual(u.desired_object(order()),order())
        for bad in [order(envelope_digest='production'),order(run=True),order(component='drone'),order(url='https://other.invalid'),order(source_revision='x'*64)]:
            with self.assertRaises(ValueError):u.desired_object(bad)
    def test_scoped_signed_envelope(self):
        verify=Mock()
        got=u.verify_envelope(labels(data()),order(),verify=verify,now=200)
        verify.assert_called_once();self.assertEqual(got['image_digest'],I)
        self.assertEqual(got['order'],[77,2]);self.assertEqual(got['envelope_digest'],D)
        for bad in [data(environment='test'),data(branch='main'),data(component='worker'),data(names=u.NAMES[::-1]),data(sha='b'*64),data(run=78),data(attempt=True),data(time=9999),data(images=[I,I,'latest'])]:
            with self.assertRaises(ValueError):u.verify_envelope(labels(bad),order(),verify=Mock(),now=200)
        with self.assertRaises(ValueError):u.verify_envelope(labels(data()),order(),verify=Mock(side_effect=ValueError()),now=200)
        with self.assertRaises(ValueError):u.exact_json('{"run":1,"run":2}')
    def test_real_disposable_ed25519_signature(self):
        import os,subprocess
        def fd(raw):
            d=os.memfd_create('fixture');os.write(d,raw);os.lseek(d,0,os.SEEK_SET);return d
        private=subprocess.check_output(['openssl','genpkey','-algorithm','ED25519'])
        key=fd(private)
        pub=fd(subprocess.check_output(['openssl','pkey','-in',f'/proc/self/fd/{key}','-pubout'],pass_fds=(key,)))
        raw=json.dumps(data()).encode();message=fd(raw)
        sig=subprocess.check_output(['openssl','pkeyutl','-sign','-rawin','-inkey',f'/proc/self/fd/{key}','-in',f'/proc/self/fd/{message}'],pass_fds=(key,message))
        actual=u.run
        def wrapped(*args,**kw):
            kw['pass_fds']=tuple(kw.get('pass_fds',()))+(pub,)
            os.lseek(pub,0,os.SEEK_SET)
            return actual(*args,**kw)
        try:
            with patch.object(u,'KEY',u.Path(f'/proc/self/fd/{pub}')),patch.object(u,'trusted_state'),patch.object(u,'run',side_effect=wrapped):
                u.signature(raw,sig)
                with self.assertRaises(ValueError):u.signature(raw+b' ',sig)
        finally:
            for d in (key,pub,message):os.close(d)
    def test_fixed_registry_digest_and_revision(self):
        d=u.verify_envelope(labels(data()),order(),verify=Mock(),now=200)
        ref=u.WORKER+'@'+I
        card=dict(Id=NEW,Os='linux',Architecture={'x86_64':'amd64','aarch64':'arm64'}[u.platform.machine()],RepoDigests=[ref],Config=dict(Labels={'org.opencontainers.image.revision':d['revision']}))
        with patch.object(u,'docker') as docker,patch.object(u,'image',return_value=card):
            self.assertEqual(u.pull_worker(d),NEW);docker.assert_called_once_with('pull',ref,timeout=300)
        with patch.object(u,'docker'),patch.object(u,'image',return_value=dict(card,RepoDigests=[u.WORKER+':latest'])):
            with self.assertRaises(ValueError):u.pull_worker(d)
        with patch.object(u,'docker'),patch.object(u,'image',return_value=dict(card,Config=dict(Labels={} ))):
            with self.assertRaises(ValueError):u.pull_worker(d)
    def test_production_pointer_only_and_existing_generation(self):
        ref=u.ENVELOPE+'@'+D
        card=dict(Id=NEW,RepoDigests=[ref],Config=dict(Labels=labels(data())))
        with patch.object(u,'docker') as docker,patch.object(u,'image',return_value=card),patch.object(u,'verify_envelope',return_value={'version':'ok'}) as verify:
            self.assertEqual(u.production_release(),{'version':'ok'})
            docker.assert_called_once_with('pull',u.ENVELOPE+':production',timeout=35)
            self.assertEqual(verify.call_args.args[1]['envelope_digest'],D)
        with patch.object(u,'docker'),patch.object(u,'image',return_value=dict(card,RepoDigests=[])):
            with self.assertRaises(ValueError):u.production_release()
        d=u.verify_envelope(labels(data()),order(),verify=Mock(),now=200)
        for records,expected in [({},True),({'applied.json':dict(d,image_id=NEW)},False),({'failed.json':dict(d)},False)]:
            with patch.object(u,'read_record',side_effect=lambda p:records.get(p.name)),patch.object(u,'current',return_value=NEW),patch.object(u,'healthy',return_value=True):
                self.assertIs(u.needs_image(d),expected)
        self.assertIn(b'OnCalendar=*-*-* *:00/2:00 UTC',u.TIMER_OVERRIDE)
        self.assertIn(b'RandomizedDelaySec=0',u.TIMER_OVERRIDE)
    def test_commission_probe_precedes_timer_and_source_changes(self):
        text=(getattr(u,'__reviewed_source__',None) or u.Path(u.__file__).read_text()).split('def install():',1)[1].split('def main():',1)[0]
        self.assertLess(text.index('release=public_probe(public)'),text.index("system('stop',TIMER)"))
        self.assertLess(text.index('release=public_probe(public)'),text.index('STATE.mkdir'))
        self.assertLess(text.index('create(BACKUP,old'),text.index('replace_file(UPDATER,WRAPPER'))
        self.assertIn("show(SERVICE_UNIT,'ActiveState') in ('inactive','failed')",text)
        self.assertIn("TIMER_OVERRIDE",text)
        self.assertNotIn("system('stop',SERVICE_UNIT)",text)
    def test_pending_recovery_same_worker_only(self):
        d=u.verify_envelope(labels(data()),order(),verify=Mock(),now=200)
        txn=dict(d,old_image_id=OLD,image_id=NEW,started=99)
        records={'pending.json':txn}
        with patch.object(u,'read_record',side_effect=lambda p:records.get(p.name)),patch.object(u,'record',side_effect=lambda p,v:records.update({p.name:v})),patch.object(u,'current',return_value=NEW),patch.object(u,'image',return_value={'Id':NEW}),patch.object(u,'recreate') as recreate,patch.object(u.Path,'unlink'):
            u.recover_pending();recreate.assert_called_once_with(OLD);self.assertEqual(records['failed.json']['restored_image_id'],OLD)
        with patch.object(u,'read_record',return_value=txn),patch.object(u,'current',return_value=D),patch.object(u,'recreate') as recreate:
            with self.assertRaises(ValueError):u.recover_pending()
            recreate.assert_not_called()
    def test_one_worker_and_rollback(self):
        d=u.verify_envelope(labels(data()),order(),verify=Mock(),now=200)
        records={}
        with patch.object(u,'read_record',side_effect=lambda p:records.get(p.name)),patch.object(u,'record',side_effect=lambda p,v:records.update({p.name:v})),patch.object(u,'current',side_effect=[OLD,NEW]),patch.object(u,'healthy',return_value=True),patch.object(u,'docker') as docker,patch.object(u,'image',return_value={'Id':OLD}),patch.object(u,'recreate') as recreate,patch.object(u.Path,'unlink'):
            self.assertEqual(u.transition(d,NEW),'applied and verified')
            recreate.assert_called_once_with(NEW);self.assertEqual(records['applied.json']['image_id'],NEW)
            docker.assert_called_once_with('tag',OLD,'dawn-mail-worker-oci-rollback:'+OLD.split(':')[1])
        records={}
        with patch.object(u,'read_record',side_effect=lambda p:records.get(p.name)),patch.object(u,'record',side_effect=lambda p,v:records.update({p.name:v})),patch.object(u,'current',return_value=OLD),patch.object(u,'healthy',return_value=True),patch.object(u,'docker'),patch.object(u,'image',return_value={'Id':OLD}),patch.object(u,'recreate',side_effect=[ValueError('bad'),None]) as recreate,patch.object(u.Path,'unlink'):
            with self.assertRaises(ValueError):u.transition(d,NEW)
            self.assertEqual([x.args[0] for x in recreate.call_args_list],[NEW,OLD])
            self.assertNotIn('applied.json',records);self.assertEqual(records['failed.json']['restored_image_id'],OLD)
    def test_replay_prior_drift_and_failed_generation(self):
        d=u.verify_envelope(labels(data()),order(),verify=Mock(),now=200)
        for records in ({'applied.json':dict(order=[78,1])},{'applied.json':dict(order=[76,1],image_id=NEW)},{'failed.json':dict(order=[77,2])}):
            with patch.object(u,'read_record',side_effect=lambda p:records.get(p.name)),patch.object(u,'current',return_value=OLD),patch.object(u,'recreate') as recreate:
                with self.assertRaises(ValueError):u.transition(d,NEW)
                recreate.assert_not_called()
if __name__=='__main__':unittest.main()
