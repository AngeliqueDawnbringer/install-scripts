from unittest.mock import patch
import base64
import datetime
import hashlib
import unittest
from copy import deepcopy
import normal_candidate_v5 as C
from capacity_profile import canon, COMMANDS, MEMORY

def sha(x):
    return hashlib.sha256(x).hexdigest()

def digest(x):
    return "sha256:"+sha(x.encode())

def mfest(conf, zero=False):
    return canon(dict(schemaVersion=2,
        mediaType='application/vnd.oci.image.manifest.v1+json',
        config=dict(mediaType='application/vnd.oci.image.config.v1+json',digest=conf,size=1024),
        layers=[] if zero else [dict(mediaType='application/vnd.oci.image.layer.v1.tar+gzip',digest=digest('layer'),size=123)]))

class Fixture:
    def __init__(self):
        self.now=int(datetime.datetime(2027,1,2,6,0,tzinfo=datetime.timezone.utc).timestamp())
        self.revision=sha(b'candidate')
        self.rows={}
        self.raw={}
        self.local={}
        self.fences=0
        self.alias_reads=0
        labels={'org.opencontainers.image.source':'https://github.com/'+C.REPO,'org.opencontainers.image.revision':self.revision}
        profile=dict(schema='api-runtime-profile-v1',revision=self.revision,compose_blob=C.COMPOSE,
                     roles={r:dict(command=list(COMMANDS[r]),memory_bytes=MEMORY[r]) for r in COMMANDS})
        for r in C.ROLES:
            conf=digest(r);raw=mfest(conf);md='sha256:'+sha(raw)
            ref=C.PREFIX+r+'@'+md
            self.raw[ref]=raw;self.rows[r]=md
            ls=deepcopy(labels)
            if r in ('api','broker'):ls['net.dawn.api.runtime-profile-v1']=canon(profile).decode()
            self.local[ref]=dict(Id=conf,RepoDigests=[ref],Os='linux',Architecture='amd64',Config=dict(Labels=ls))
        self.d=dict(bases=['base@'+digest(str(i)) for i in range(4)],environment='production',
                    version='2027.01.02-001.1',names=['dawn-api','dawn-broker','dawn-worker'],component='api',
                    branch='staging',repo=C.REPO,sha=self.revision,run=10,attempt=1,time=self.now-5,
                    images=[self.rows[x] for x in C.ROLES[:3]],runtimes={x:self.rows[x] for x in C.ROLES[3:]})
        self.carrier_config=digest('carrier');self.carrier=mfest(self.carrier_config,True)
        self.carrier_ref=C.CARRIER+'@sha256:'+sha(self.carrier)
        self.raw[C.CHANNEL]=self.carrier;self.raw[self.carrier_ref]=self.carrier
        self.local[self.carrier_ref]=dict(Id=self.carrier_config,RepoDigests=[self.carrier_ref],
                                         Config=dict(Labels={'org.opencontainers.image.source':'https://github.com/'+C.REPO}))
        self.old=dict(order=[9,1],carrier_ref=C.CARRIER+'@'+digest('oldcar'),carrier_config=digest('oldcfg'),
                      payload_sha256=sha(b'oldpayload'),revision=sha(b'oldrev'))
        self.seal()

    def seal(self):
        self.body=canon(self.d);self.signature=b'S'*64
        self.local[self.carrier_ref]['Config']['Labels'].update({
            'net.dawn.release':base64.b64encode(self.body).decode(),
            'net.dawn.signature':base64.b64encode(self.signature).decode()})

    def verify(self,b,s):
        # Synthetic verifier seam only; production fixed pinned Ed25519
        # verifier and actual signed private artifacts must be replayed separately.
        return b==self.body and s==self.signature

    def read(self,ref):
        if ref==C.CHANNEL:self.alias_reads+=1
        return self.raw[ref]

    def inspect(self,kind,ref):
        assert kind=='image'
        return deepcopy(self.local[ref])

    def fence(self):self.fences+=1

    def capture(self):
        return C.capture(self.read,self.inspect,self.verify,self.fence,lambda:self.now,self.old)

class Tests(unittest.TestCase):
    def test_exact_current_and_no_optional_dependency(self):
        f=Fixture();out=f.capture()
        self.assertEqual(f.alias_reads,3)
        self.assertEqual(out['release']['order'],[10,1])
        self.assertEqual(set(out['roles']),set(C.ROLES))
        self.assertFalse(out['no_change'])
        self.assertIs(out['activation_authorized'],False)
        self.assertIs(out['publication_authorized'],False)
        self.assertNotIn('drone0-private-bootstrap-code-support-v1',str(out))

    def test_equal_only_exact_current(self):
        f=Fixture();out=f.capture();v=out['release']
        f.old={k:v[k] for k in f.old}
        self.assertTrue(f.capture()['no_change'])
        f.old['revision']=sha(b'foreign')
        with self.assertRaises(ValueError):f.capture()

    def test_rollback_stale_and_signature(self):
        f=Fixture();f.old['order']=[11,1]
        with self.assertRaises(ValueError):f.capture()
        f=Fixture();f.now+=8*86400
        with self.assertRaises(ValueError):f.capture()
        f=Fixture();f.signature=b'X'*64
        with self.assertRaises(ValueError):f.capture()

    def test_raw_role_digest_and_local_configuration(self):
        f=Fixture();ref=C.PREFIX+'worker@'+f.rows['worker']
        f.raw[ref]=mfest(digest('foreign'))
        with self.assertRaises(ValueError):f.capture()
        f=Fixture();ref=C.PREFIX+'broker@'+f.rows['broker']
        f.local[ref]['Id']=digest('foreign')
        with self.assertRaises(ValueError):f.capture()
        f=Fixture();ref=C.PREFIX+'php-worker@'+f.rows['php-worker']
        f.local[ref]['Architecture']='arm64'
        with self.assertRaises(ValueError):f.capture()

    def test_profile_and_source_identity(self):
        f=Fixture();ref=C.PREFIX+'api@'+f.rows['api']
        f.local[ref]['Config']['Labels']['net.dawn.api.runtime-profile-v1']='{}'
        with self.assertRaises(ValueError):f.capture()
        f=Fixture();ref=C.PREFIX+'worker@'+f.rows['worker']
        f.local[ref]['Config']['Labels']['org.opencontainers.image.source']='https://example.test/foreign'
        with self.assertRaises(ValueError):f.capture()

    def test_alias_drift_and_clock(self):
        f=Fixture();original=f.read
        def drift(ref):
            raw=original(ref)
            return mfest(digest('different carrier'),True) if ref==C.CHANNEL and f.alias_reads>1 else raw
        f.read=drift
        with self.assertRaises((ValueError,KeyError)):f.capture()
        f=Fixture();times=iter([f.now,f.now-1,f.now])
        with self.assertRaises(ValueError):
            C.capture(f.read,f.inspect,f.verify,f.fence,lambda:next(times),f.old)

    def test_late_final_role_alias_drift(self):
        f=Fixture();original=f.inspect
        def drift(kind,ref):
            obj=original(kind,ref)
            if f.alias_reads==2 and ref==C.PREFIX+'php-reports@'+f.rows['php-reports']:
                f.raw[C.CHANNEL]=mfest(digest('replacement'),True)
            return obj
        f.inspect=drift
        with self.assertRaises(ValueError):f.capture()
        self.assertEqual(f.alias_reads,3)

    def test_fractional_clock_rollback_and_expiry(self):
        f=Fixture()
        ticks=iter([f.now+0.8,f.now+0.1])
        with self.assertRaises(ValueError):
            C.capture(f.read,f.inspect,f.verify,f.fence,lambda:next(ticks),f.old)
        for t in (True,float('nan'),float('inf')):
            with self.assertRaises(ValueError):
                C.capture(f.read,f.inspect,f.verify,f.fence,lambda:t,f.old)
        f=Fixture();f.now=f.d['time']+7*86400+0.1
        with self.assertRaises(ValueError):f.capture()

    def test_wrong_version_and_duplicate_scope(self):
        f=Fixture();f.d['version']='2027.01.01-001.1';f.seal()
        with self.assertRaises(ValueError):f.capture()
        f=Fixture();f.d['runtimes']['foreign']=digest('foreign');f.seal()
        with self.assertRaises(ValueError):f.capture()
        f=Fixture();f.d['component']='edge';f.seal()
        with self.assertRaises(ValueError):f.capture()

    def test_exact_producer_manifest_media_and_fields(self):
        raw=mfest(digest('fixture'))
        obj=C.strict(raw,1048576)
        obj['config']['mediaType']='application/vnd.docker.container.image.v1+json'
        with self.assertRaises(ValueError):C.manifest(canon(obj))
        obj=C.strict(raw,1048576);obj['annotations']={'x':'y'}
        with self.assertRaises(ValueError):C.manifest(canon(obj))
        obj=C.strict(raw,1048576);obj['layers'][0]['mediaType']='application/vnd.docker.image.rootfs.diff.tar.gzip'
        with self.assertRaises(ValueError):C.manifest(canon(obj))

    def test_operational_hard_off(self):
        f=Fixture()
        self.assertIs(C.READY,True)
        with patch.object(C,'READY',False),self.assertRaises(ValueError):C.resolve(f.read,f.inspect,f.verify,f.fence,lambda:f.now,f.old)
        self.assertEqual(f.alias_reads,0)

if __name__=='__main__':unittest.main()
