"""Pure local signed-envelope readback contract; no actual Docker/keys/host."""
import base64,copy,json,os,subprocess,time,unittest
from unittest.mock import patch
import readback as r
def digest(c):return 'sha256:'+c*64
def fixture():
    state={'active':'blue','previous':'green','versions':{'blue':'2026.01.01-002.1','green':'2026.01.01-001.1'},'ids':{'blue':[digest('a'),digest('b')],'green':[digest('c'),digest('d')]},'order':[200,1]}
    refs={};images={};verified={}
    for slot,chars in [('blue','12345ab'),('green','6789fcd')]:
        ptr,env,api,broker,worker,aid,bid=chars
        ref=r.REPO+'@'+digest(ptr);refs[ref]=digest(env)
        v={'version':state['versions'][slot],'names':['dawn-api','dawn-broker','dawn-worker'],'images':[digest(api),digest(broker),digest(worker)],'sha':ptr*64,'run':200 if slot=='blue' else 100,'attempt':1}
        data=base64.b64encode(json.dumps(v).encode()).decode();labels={'net.dawn.release':data,'net.dawn.signature':'synthetic'}
        images[ref]={'Id':digest(env),'RepoDigests':[ref],'Config':{'Labels':labels}};verified[data]=v
        for name,d,img in [('dawn-api',api,aid),('dawn-broker',broker,bid)]:
            k=r.ROOT+name+'@'+digest(d);images[k]={'Id':digest(img),'RepoDigests':[k],'Config':{'Labels':{'org.opencontainers.image.revision':v['sha']}}}
    return state,refs,images,verified
class Readback(unittest.TestCase):
    def setUp(self):self.state,self.refs,self.images,self.verified=fixture()
    def verify(self,labels):
        if labels['net.dawn.signature']!='synthetic':raise ValueError()
        return self.verified[labels['net.dawn.release']]
    def run_readback(self):return r.readback(self.state,self.refs,self.images.__getitem__,self.verify)
    def test_exact_pair_and_private_digest_not_returned(self):
        out=self.run_readback();self.assertEqual(out['active'],'blue');self.assertEqual(out['previous'],'green');self.assertTrue(out['signed_order_verified'])
        self.assertEqual(len(out['slots']),2)
        for row,ref in zip(out['slots'],self.refs):
            self.assertTrue(row['signature_verified']);self.assertTrue(row['local_api_broker_image_matches_state'])
            self.assertEqual(row['pointer_binding_sha256'],r.sha(ref.encode()))
            self.assertNotIn(ref,json.dumps(out))
        for value in self.images.values():self.assertNotIn(value['Id'],json.dumps(out))
    def test_missing_duplicate_or_wrong_pointer(self):
        pair=next(iter(self.refs));value=self.refs.pop(pair)
        with self.assertRaises(RuntimeError):self.run_readback()
        self.refs[pair]=value
        alternate=r.REPO+'@'+digest('0');self.refs[alternate]=value;self.images[alternate]=copy.deepcopy(self.images[pair]);self.images[alternate]['RepoDigests']=[alternate]
        with self.assertRaises(RuntimeError):self.run_readback()
    def test_signature_and_revision_mismatch_hold(self):
        ref=next(iter(self.refs));self.images[ref]['Config']['Labels']['net.dawn.signature']='wrong'
        with self.assertRaises(ValueError):self.run_readback()
        self.images[ref]['Config']['Labels']['net.dawn.signature']='synthetic'
        img=next(k for k in self.images if k.startswith(r.ROOT+'dawn-api@'))
        self.images[img]['Config']['Labels']['org.opencontainers.image.revision']='wrong'
        with self.assertRaises(RuntimeError):self.run_readback()
    def test_pending_or_state_id_mismatch(self):
        self.state['pending']={}
        with self.assertRaises(RuntimeError):self.run_readback()
        self.state.pop('pending');self.state['ids']['blue'][0]=digest('f')
        with self.assertRaises(RuntimeError):self.run_readback()
    def test_local_listing_filters_exact_repository(self):
        a=r.REPO+'\t'+digest('1')+'\t'+digest('2')
        other='other/release\t'+digest('3')+'\t'+digest('4')
        with patch.object(r,'docker',return_value=a+'\n'+other) as d:
            self.assertEqual(r.local_refs(),{r.REPO+'@'+digest('1'):digest('2')})
            self.assertEqual(d.call_args.args[:2],('image','ls'))
    def test_inspect_requests_fixed_fields_only(self):
        ref=r.REPO+'@'+digest('1')
        with patch.object(r,'docker',return_value='\t'.join(map(json.dumps,[digest('2'),[ref],'data','sig']))) as d:
            self.assertEqual(r.inspect(ref)['Config']['Labels'],{'net.dawn.release':'data','net.dawn.signature':'sig'})
            self.assertNotIn('Env',d.call_args.args[3]);self.assertEqual(d.call_args.args[-1],ref)
        with self.assertRaises(RuntimeError):r.inspect('arbitrary')
    def test_docker_disallows_mutating_command(self):
        with patch.object(r.subprocess,'check_output') as x:
            with self.assertRaises(RuntimeError):r.docker('image','pull','anything')
            x.assert_not_called()
    def test_exact_active_order_and_previous_lower(self):
        self.state['order']=[201,1]
        with self.assertRaises(RuntimeError):self.run_readback()
        self.state['order']=[200,1]
        previous=next(v for v in self.verified.values() if v['version']==self.state['versions']['green'])
        previous['run']=200
        with self.assertRaises(RuntimeError):self.run_readback()
        previous['run']=100;self.state['retiring']=False
        with self.assertRaises(RuntimeError):self.run_readback()
    def test_docker_fixed_socket_no_context(self):
        with patch.object(r.subprocess,'check_output',return_value='') as x:
            r.docker('image','ls')
            self.assertEqual(x.call_args.args[0],['docker','--host','unix:///var/run/docker.sock','image','ls'])
            self.assertNotIn('DOCKER_CONTEXT',x.call_args.kwargs['env'])
            self.assertNotIn('DOCKER_CONFIG',x.call_args.kwargs['env'])
    def test_memfd_actual_synthetic_ed25519_scope_and_tamper(self):
        private=subprocess.check_output(['openssl','genpkey','-algorithm','ED25519'],stderr=subprocess.DEVNULL,timeout=10)
        with r.sealed_memfd('fixture-private',private) as k:
            public=subprocess.check_output(['openssl','pkey','-in',f'/proc/self/fd/{k}','-pubout'],pass_fds=(k,),stderr=subprocess.DEVNULL,timeout=10)
            def labels(raw):
                with r.sealed_memfd('fixture-message',raw) as d:
                    sig=subprocess.check_output(['openssl','pkeyutl','-sign','-rawin','-inkey',f'/proc/self/fd/{k}','-in',f'/proc/self/fd/{d}'],pass_fds=(k,d),stderr=subprocess.DEVNULL,timeout=10)
                return {'net.dawn.release':base64.b64encode(raw).decode(),'net.dawn.signature':base64.b64encode(sig).decode()}
            v={'environment':'production','branch':'staging','repo':'AngeliqueDawnbringer/dawnbringer-api','component':'api',
               'names':['dawn-api','dawn-broker','dawn-worker'],'sha':'a'*64,'version':'2026.01.01-002.1','run':200,'attempt':1,
               'time':int(time.time()),'images':[digest('1'),digest('2'),digest('3')]}
            raw=json.dumps(v).encode();verified=labels(raw)
            self.assertEqual(r.verify_labels(verified,public),v)
            tampered=dict(verified,**{'net.dawn.release':base64.b64encode(raw+b' ').decode()})
            with self.assertRaises(subprocess.CalledProcessError):r.verify_labels(tampered,public)
            for changed in (dict(v,branch='main'),dict(v,component='web'),dict(v,environment='staging'),dict(v,repo='other/repo'),dict(v,names=['dawn-api']),dict(v,images=[digest('1'),'invalid',digest('3')]),dict(v,sha='invalid'),dict(v,version='1'),dict(v,run=True),dict(v,attempt=False),dict(v,time=int(time.time())+600)):
                with self.assertRaises(RuntimeError):r.verify_labels(labels(json.dumps(changed).encode()),public)
            duplicate=raw[:-1]+b',"branch":"staging"}'
            with self.assertRaises(RuntimeError):r.verify_labels(labels(duplicate),public)
    def test_memfd_seals_deny_writes(self):
        with r.sealed_memfd('fixture-seals',b'abc') as fd:
            with self.assertRaises(OSError):os.write(fd,b'changed')
            os.lseek(fd,0,os.SEEK_SET);self.assertEqual(os.read(fd,3),b'abc')
    def test_fixed_phase_readback_failures(self):
        with patch.object(r,'docker',side_effect=RuntimeError('private detail')):
            with self.assertRaises(RuntimeError):r.local_refs()
            self.assertEqual(r._phase,'LOCAL_RELEASE_LIST')
        with patch.object(r,'docker',return_value=''):
            with self.assertRaises(RuntimeError):r.local_refs()
            self.assertEqual(r._phase,'LOCAL_RELEASE_ROWS')
        self.state['pending']={}
        with self.assertRaises(RuntimeError):self.run_readback()
        self.assertEqual(r._phase,'STATE_PAIR');self.state.pop('pending')
        self.state['order']=[201,1]
        with self.assertRaises(RuntimeError):self.run_readback()
        self.assertEqual(r._phase,'SIGNED_ORDER');self.state['order']=[200,1]
        self.state['ids']['blue'][0]=digest('f')
        with self.assertRaises(RuntimeError):self.run_readback()
        self.assertEqual(r._phase,'IMAGE_MATCH')
        with self.assertRaises(RuntimeError):r.phase('private arbitrary error')
        self.assertEqual(r._phase,'IMAGE_MATCH')
if __name__=='__main__':unittest.main()
