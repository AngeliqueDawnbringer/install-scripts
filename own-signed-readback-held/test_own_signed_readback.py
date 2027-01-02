"""Real synthetic Ed25519 and sealed memfd; no host, daemon, or collector."""
import copy, datetime, fcntl, hashlib, json, os, unittest
from unittest.mock import patch
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
import own_signed_readback as B

def dg(s):return 'sha256:'+hashlib.sha256(s.encode()).hexdigest()
def hx(s):return dg(s)[7:]
def compact(v):return json.dumps(v,separators=(',',':'),ensure_ascii=False).encode()

class Proof(unittest.TestCase):
    def setUp(self):
        self.key=Ed25519PrivateKey.generate()
        self.der=self.key.public_key().public_bytes(Encoding.DER,PublicFormat.SubjectPublicKeyInfo)
        self.pin=patch.object(B,'DER_SHA',B.sha(self.der));self.pin.start();self.addCleanup(self.pin.stop)
        self.now=int(datetime.datetime(2027,1,2,12,tzinfo=datetime.timezone.utc).timestamp())
        self.capture={'schema':'api-own-signed-capture-v1','source_sha256':B.SOURCE_SHA,'package_sha256':B.PACKAGE_SHA,
            'marker_sha256':hx('marker'),'witness_sha256':hx('witness'),'state_sha256':hx('state'),'boot_id':'01234567-1234-1234-1234-0123456789ab','observed_at':self.now,
            'active':'blue','previous':'green','order':[100,1],'versions':{},'ids':{},'slots':{},'active_jobs':[True,True],'retained_jobs':[False,False],
            'optional_absent':True,'settled':True,'route_asserted':False}
        self.docs={};self.envelopes={}
        for slot,run in [('blue',100),('green',99)]:
            v=dict(attempt=1,bases=['fixture'+str(i)+':1@'+dg('base'+str(i)) for i in range(4)],branch='staging',component='api',environment='production',
                images=[dg(slot+'api'),dg(slot+'broker'),dg(slot+'worker')],names=['dawn-api','dawn-broker','dawn-worker'],repo=B.REPO,run=run,
                runtimes={r:dg(slot+r) for r in ('github-admin','drone-standby','php-worker','php-reports')},sha=hx(slot+'revision'),time=self.now-10,
                version='2027.01.02-'+str(run).zfill(3)+'.1')
            self.docs[slot]=v;carrier=B.CARRIER+dg(slot+'carrier');config=dg(slot+'carrierconfig')
            ids=[dg(slot+'apiconfig'),dg(slot+'brokerconfig')]
            self.capture['ids'][slot]=ids;self.capture['versions'][slot]=v['version']
            self.capture['slots'][slot]={'slot':slot,'revision':v['sha'],'carrier_ref':carrier,'carrier_config':config,'payload_sha256':'',
                'roles':{role:{'manifest':v['images'][1 if role=='broker' else 0],'config':ids[1 if role=='broker' else 0],'container_id':hx(slot+role)} for role in B.ROLES}}
            self.resign(slot)
    def resign(self,slot,body=None):
        d=self.docs[slot];body=compact(d) if body is None else body
        p=self.capture['slots'][slot];p['payload_sha256']=B.sha(body)
        self.envelopes[slot]={'carrier_ref':p['carrier_ref'],'carrier_config':p['carrier_config'],'payload':body,'signature':self.key.sign(body)}
    def call(self,**change):
        raw=B.canon(self.capture)
        return B.report(**(dict(before=raw,after=raw,expected_sha=B.sha(raw),observed_at=self.now,checked_at=self.now+1,der=self.der,envelopes=self.envelopes)|change))
    def held(self,**change):
        self.assertEqual(self.call(**change),{'schema':'api-own-signed-readback-held-v1','status':'unknown','route_selection_asserted':False,'collection_authorized':False})
    def test_exact_redacted_pair_and_both_colors(self):
        out=self.call();self.assertEqual(out['status'],'matched-offline');self.assertEqual(out['active'],'blue')
        self.assertEqual(set(out['slots'][0]),{'slot','version','carrier_binding_sha256','revision_binding_sha256','signature_verified','local_roles_match'})
        self.assertNotIn(self.capture['slots']['blue']['carrier_ref'],str(out));self.assertNotIn(self.capture['slots']['blue']['roles']['public']['container_id'],str(out));self.assertNotIn(self.capture['boot_id'],str(out));self.assertFalse(out['route_selection_asserted'])
        self.capture['active'],self.capture['previous']='green','blue';self.capture['order']=[99,1];self.docs['blue']['run']=98;self.resign('blue')
        self.assertEqual(self.call()['active'],'green')
    def test_wrong_key_and_signature(self):
        k=Ed25519PrivateKey.generate().public_key().public_bytes(Encoding.DER,PublicFormat.SubjectPublicKeyInfo);self.held(der=k)
        self.envelopes['green']['signature']=bytes(64);self.held()
    def test_capture_drift_and_clock(self):
        for changes in (dict(after=b'foreign'),dict(expected_sha=hx('foreign')),dict(checked_at=self.now+31),dict(checked_at=self.now-1),dict(observed_at=True),dict(before=None)):
            self.held(**changes)
    def test_source_boot_settled_and_optional(self):
        for key,value in [('source_sha256',hx('foreign')),('package_sha256',hx('foreign')),('marker_sha256','0'*64),('witness_sha256','0'*64),('boot_id','00000000-0000-0000-0000-000000000000'),('settled',False),('optional_absent',False),('route_asserted',True),('active_jobs',[1,True]),('retained_jobs',[False,True])]:
            old=self.capture[key];self.capture[key]=value;self.held();self.capture[key]=old
    def test_role_config_and_manifest_forgeries(self):
        r=self.capture['slots']['blue']['roles']['observer']
        for k,value in [('config',dg('bad')),('manifest',dg('bad')),('container_id',self.capture['slots']['green']['roles']['public']['container_id'])]:
            old=r[k];r[k]=value;self.held();r[k]=old
        del self.capture['slots']['blue']['roles']['observer'];self.held()
    def test_carrier_binding_and_distinctness(self):
        self.envelopes['blue']['carrier_config']=dg('foreign');self.held()
        self.envelopes['blue']['carrier_config']=self.capture['slots']['blue']['carrier_config']
        self.capture['slots']['green']['carrier_ref']=self.capture['slots']['blue']['carrier_ref'];self.envelopes['green']['carrier_ref']=self.capture['slots']['green']['carrier_ref'];self.held()
    def test_signed_scope_and_order(self):
        for key,value in [('repo','foreign'),('environment','test'),('branch','main'),('component','broker'),('sha',hx('foreign')),('run',101),('attempt',2),('version','2027.99.99-100.1')]:
            old=self.docs['blue'][key];self.docs['blue'][key]=value;self.resign('blue');self.held();self.docs['blue'][key]=old;self.resign('blue')
        self.docs['green']['run']=100;self.resign('green');self.held()
    def test_signed_base_refs_canonical_distinct_and_bounded(self):
        old=self.docs['blue']['bases']
        for refs in (
            ['@'+dg('base0'),*old[1:]], [' :1@'+dg('base0'),*old[1:]],
            ['fixture0:1\\n@'+dg('base0'),*old[1:]], ['fixture0:1@'+dg('other'),old[0],*old[2:]],
            list(reversed(old)), ['fixture0@'+dg('base0'),*old[1:]],
            ['foreign/fixture0:1@'+dg('base0'),*old[1:]], ['fixture0:'+('x'*129)+'@'+dg('base0'),*old[1:]],
        ):
            self.docs['blue']['bases']=sorted(refs) if refs!=list(reversed(old)) else refs
            self.resign('blue');self.held()
        self.docs['blue']['bases']=old;self.resign('blue');self.assertEqual(self.call()['status'],'matched-offline')
        # API/broker can legitimately refer to one exact role-image digest.
        self.docs['blue']['images'][1]=self.docs['blue']['images'][0]
        self.capture['slots']['blue']['roles']['broker']['manifest']=self.docs['blue']['images'][0]
        self.resign('blue');self.held()  # one manifest cannot bind two configs
        self.capture['ids']['blue'][1]=self.capture['ids']['blue'][0]
        self.capture['slots']['blue']['roles']['broker']['config']=self.capture['ids']['blue'][0]
        self.assertEqual(self.call()['status'],'matched-offline')
    def test_signed_raw_duplicate_and_noncompact(self):
        d=compact(self.docs['blue'])
        for body in (d+b'\n',d.replace(b'"run":100',b'"run":100,"run":100'),d.replace(b'"run":100',b'"run":1e999')):
            self.resign('blue',body);self.held()
    def test_missing_and_foreign_envelope(self):
        for e in ({}, {'blue':self.envelopes['blue']}, dict(self.envelopes,red=self.envelopes['blue'])):self.held(envelopes=e)
    def test_memfd_seals_and_no_writes(self):
        with B.sealed_memfd('fixture',b'public') as fd:
            self.assertEqual(os.read(fd,6),b'public')
            with self.assertRaises(OSError):os.write(fd,b'x')
            with self.assertRaises(OSError):os.ftruncate(fd,0)
    def test_inert_and_absent_adapter(self):
        self.assertIs(B.READY,False)
        with self.assertRaises(RuntimeError):B.execute()
        self.held(before=None,after=None)

if __name__=='__main__':unittest.main()
