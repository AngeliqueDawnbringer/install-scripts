import copy,json,unittest
import build_identity as B

def canon(x):return json.dumps(x,sort_keys=True,separators=(',',':')).encode()
def fixture(component='api',slot='blue',rev='a'*64,cap=True):
    repo,role,item,label,value=B.ROLES[component]
    labels={'org.opencontainers.image.source':'https://github.com/'+B.OWNER+repo,'org.opencontainers.image.revision':rev}
    if cap:labels[label]=value if cap is True else cap
    cfg={'Labels':labels,'Env':['PATH=/usr/bin']}
    c=canon({'os':'linux','architecture':'amd64','config':cfg})
    m=canon({'schemaVersion':2,'mediaType':'application/vnd.oci.image.manifest.v1+json','config':{'mediaType':'application/vnd.oci.image.config.v1+json','digest':B.raw_digest(c),'size':len(c)},'layers':[{'digest':'sha256:'+'1'*64}]})
    digest=B.raw_digest(m);names=['dawn-api','dawn-broker','dawn-worker'] if component=='api' else ['dawn-'+role]
    d={'repo':B.OWNER+repo,'component':role,'environment':'production','branch':'staging','version':'2027.01.02-001.1','sha':rev,'names':names,'images':[digest]+(['sha256:'+'2'*64,'sha256:'+'3'*64] if component=='api' else [])}
    img={'Id':B.raw_digest(c),'RepoDigests':[B.PREFIX+role+'@'+digest],'Config':copy.deepcopy(cfg),'Os':'linux','Architecture':'amd64'}
    return [component,item,slot,d,d['version'],m,c,img]

def row(p):
    comp=p['component'];slot=p['slot'];name=('/dawn-api-public-' if comp=='api' else '/dawn-'+comp+'-')+slot
    return {'Id':'f'*64,'Name':name,'Image':p['config'],'Config':{'Env':['PATH=/usr/bin']+[k+'='+v for k,v in p['env'].items()],'Labels':{'net.dawn.slot':comp+'-'+slot}}}
def response(p):return 'HTTP/2 200\r\nx-dawn-build: '+p['revision']+'\r\nX-Dawn-Slot: '+p['slot']+'\r\n\r\n'
def responses(p,selected=True):
    paths=('/health','/v1/basic/amp/status') if p['component']=='api' else ('/',)
    return {(o,a,k):response(p) for o in ('direct','selected') if o=='direct' or selected for a in paths for k in ('normal','spoofed')}

class T(unittest.TestCase):
    def test_signed_slot_both_sha_formats_and_unknown_old(self):
        for comp in B.ROLES:
            for rev in ('a'*40,'b'*64):
                for slot in ('blue','green'):
                    p=B.project(*fixture(comp,slot,rev));self.assertEqual((p['revision'],p['slot']),(rev,slot))
                    self.assertTrue(B.created(p,row(p),'f'*64))
            self.assertIsNone(B.project(*fixture(comp,cap=False)))
    def test_signed_scope_version_image_and_capability_drift(self):
        for key,val in [('repo','foreign'),('component','broker'),('environment','test'),('branch','other'),('version','other'),('sha','b'*64),('names',['dawn-broker']),('images',['sha256:'+'d'*64]*3)]:
            a=fixture();a[3][key]=val
            with self.assertRaises(RuntimeError):B.project(*a)
        for key,val in [('Id','sha256:'+'f'*64),('RepoDigests',[]),('Os','windows'),('Architecture','arm64')]:
            a=fixture();a[7][key]=val
            with self.assertRaises(RuntimeError):B.project(*a)
        a=fixture();a[7]['Config']['Labels']['net.dawn.build-identity']='2'
        with self.assertRaises(RuntimeError):B.project(*a)
        with self.assertRaises(RuntimeError):B.project(*fixture(cap='2'))
    def test_raw_descriptor_and_config_custody(self):
        for i in (5,6):
            a=fixture();a[i]+=b' '
            with self.assertRaises(RuntimeError):B.project(*a)
        a=fixture();a[7]['Config']['Env'].append('DAWN_BUILD_SLOT=green')
        with self.assertRaises(RuntimeError):B.project(*a)
    def test_raw_json_rejects_nonfinite_overflow(self):
        for raw in (b'{"n":1e999}',b'{"n":-1e999}',b'{"n":NaN}',b'{"n":Infinity}',b'{"n":-Infinity}'):
            with self.assertRaises(RuntimeError):B.strict(raw)
        self.assertEqual(B.strict(b'{"n":1e3}'),{'n':1000.0})
    def test_all_zero_revision_refused(self):
        for n in (40,64):
            with self.assertRaises(RuntimeError):B.project(*fixture(rev='0'*n))
    def test_header_exact_or_absent_and_duplicates(self):
        p=B.project(*fixture());good=response(p);B.identity_headers(good,p)
        for raw in (good+'X-Dawn-Build: '+p['revision'],good.replace('blue','green'),good.replace(p['revision'],'untrusted-request'),good.replace('x-dawn-build:','x-dawn-build :'),good+'HTTP/2 200\r\n',good.replace('blue','blue, blue'),good.replace('blue','bl\rue'),good.replace('HTTP/2 200','HTTP/2 503'),good.replace('X-Dawn-Slot: blue\r\n',''),good.replace('X-Dawn-Slot: blue','X-Dawn-Slot: blue\r\nx-dawn-slot: blue')):
            with self.assertRaises(RuntimeError):B.identity_headers(raw,p)
        with self.assertRaises(RuntimeError):B.identity_headers(good,None)
    def test_trailer_or_blank_separated_headers_never_certify(self):
        p=B.project(*fixture());good=response(p)
        for raw in ('HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n'+good.split('\r\n',1)[1],good+'Other: trailer\r\n','HTTP/2 200\r\n\r\nOther: trailer\r\n'):
            with self.assertRaises(RuntimeError):B.identity_headers(raw,p)
        for partial in (good.rstrip(),good[:-2],good[:-1]):
            with self.assertRaises(RuntimeError):B.identity_headers(partial,p)
        B.identity_headers(good.replace("\r\n","\n"),p)
    def test_normal_missing_or_wrong_even_if_spoof_correct(self):
        p=B.project(*fixture());r=responses(p)
        for key in r:
            for raw in ('HTTP/2 200\r\n',response(p).replace('blue','green')):
                c=dict(r);c[key]=raw
                with self.assertRaises(RuntimeError):B.observed(p,c,selected_slot='blue')
    def test_api_only_public_env_and_duplicate_refusal(self):
        p=B.project(*fixture());self.assertEqual(B.options(p),['-e','DAWN_BUILD_REVISION='+p['revision'],'-e','DAWN_BUILD_SLOT=blue'])
        for item in ('broker','intake','review','notify','issuer','observer'):
            a=fixture();a[1]=item;self.assertIsNone(B.project(*a));self.assertEqual(B.options(None),[])
        r=row(p);r['Config']['Env']+=['DAWN_BUILD_SLOT=blue']
        with self.assertRaises(RuntimeError):B.created(p,r,'f'*64)
    def test_family_no_bind_exact_env(self):
        for comp in ('jeanie','tino'):
            p=B.project(*fixture(comp,'green'));self.assertEqual(B.options(p),['-e','DAWN_DEPLOYMENT_SLOT=green'])
            for val in ('DAWN_DEPLOYMENT_SLOT=blue','DAWN_BUILD_SLOT=green','DAWN_DEPLOYMENT_SLOT=green'):
                r=row(p);r['Config']['Env'].append(val)
                with self.assertRaises(RuntimeError):B.created(p,r,'f'*64)
    def test_managed_slot_and_exact_id(self):
        p=B.project(*fixture())
        for key,val in [('Id','e'*64),('Name','/dawn-api-public-green'),('Image','sha256:'+'e'*64)]:
            r=row(p);r[key]=val
            with self.assertRaises(RuntimeError):B.created(p,r,'f'*64)
        r=row(p);r['Config']['Labels']['net.dawn.slot']='api-green'
        with self.assertRaises(RuntimeError):B.created(p,r,'f'*64)
    def test_family_direct_and_selected(self):
        p=B.project(*fixture('jeanie','green'));self.assertEqual(B.observed(p,responses(p),selected_slot='green'),'DIRECT_AND_SELECTED_HEADERS')
        self.assertEqual(B.observed(p,responses(p,False)),'DIRECT_HEADERS_ONLY')
        with self.assertRaises(RuntimeError):B.observed(p,responses(p),selected_slot='blue')
    def test_api_direct_and_selected_exact_paths(self):
        p=B.project(*fixture());r=responses(p);self.assertEqual(len(r),8);B.observed(p,r,selected_slot='blue')
        r[('selected','/exchange','normal')]=response(p)
        with self.assertRaises(RuntimeError):B.observed(p,r,selected_slot='blue')
    def test_unknown_is_not_build_or_slot_proof(self):
        p=B.project(*fixture(cap=False));self.assertIsNone(p);self.assertEqual(B.options(p),[])
        with self.assertRaises(RuntimeError):B.observed(p,{})
    def test_hard_off(self):
        self.assertIs(B.READY,False)
        with self.assertRaises(RuntimeError):B.execute()
if __name__=='__main__':unittest.main()
