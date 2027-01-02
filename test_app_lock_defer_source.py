import ast,base64,contextlib,hashlib,io,json,re,tempfile,unittest,os,errno,fcntl,stat,subprocess,sys
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).parent
def unpack():
    text=(ROOT/'install-app-lock-defer.sh').read_text()
    rows={}
    for name,tag,encoded in re.findall(r'base64 -d > "\$package/([^"]+)" <<\'(SOURCE_MEMBER_\d+)\'\n(.*?)\n\2\n',text,re.S):
        rows[name]=base64.b64decode(encoded)
    pins=dict((n,h) for h,n in re.findall(r'(?m)^([a-f0-9]{64})  ([^\n]+)$',text))
    if set(rows)!=set(pins):raise AssertionError("package closure")
    for n,r in rows.items():
        if hashlib.sha256(r).hexdigest()!=pins[n]:raise AssertionError("package integrity")
    return rows
def load(raw,name):
    n={'__name__':'fixture','__file__':name};exec(compile(raw,name,'exec'),n);return n
class Local:
    def __init__(self,root):self.root=root;self.crash=False;self.changed=[]
    def p(self,p):return self.root/str(p).lstrip('/')
    def read(self,p):return self.p(p).read_bytes()
    def exists(self,p):return self.p(p).exists()
    def backup(self,p,raw):
        q=self.p(p);q.parent.mkdir(parents=True,exist_ok=True)
        if q.exists():
            if q.read_bytes()!=raw:raise RuntimeError('foreign')
        else:q.write_bytes(raw)
    def replace(self,p,old,new):
        q=self.p(p);assert q.read_bytes()==old;q.write_bytes(new);self.changed.append(str(p))
        if self.crash:raise RuntimeError('interrupted after source replace')
    def remove_exact(self,p,raw):
        assert self.read(p)==raw;self.p(p).unlink()
class AppLockDeferSource(unittest.TestCase):
    def setUp(self):
        self.rows=unpack();self.m=load(self.rows['source-successor.py'],'source-successor.py')
        self.legacy=load(self.rows['legacy-adopter.py'],'legacy-adopter.py')
    def test_exact_package_and_current_source_pins(self):
        self.assertEqual(self.m['EDGE_SHA'],hashlib.sha256(self.rows['edge-source-manifest.json']).hexdigest())
        self.assertEqual(len(json.loads(self.rows['edge-source-manifest.json'])['files']),30)
        for app,(_,h,n) in self.m['SOURCES'].items():self.assertEqual(hashlib.sha256(self.rows[n]).hexdigest(),h)
        for n in ('web-update.py','roll.py'):
            t=ast.parse(self.rows[n]);self.assertEqual(sum(isinstance(x,ast.FunctionDef) and x.name=='lock_defer_source_guard' for x in t.body),1)
    def test_source_successor_resume_and_foreign(self):
        for app in ('web','jeanie','tino'):
            for mode in ('ordinary','crash','foreign'):
                with self.subTest(app=app,mode=mode),tempfile.TemporaryDirectory() as d,contextlib.redirect_stdout(io.StringIO()):
                    l=Local(Path(d));oldsha,newsha,name=self.m['SOURCES'][app];new=self.rows[name];old=b'old exact fixture';actual=hashlib.sha256(old).hexdigest()
                    dst,state,unit,_,pin,olds=self.legacy['APP'][app];root=Path(state).parent
                    legacy=dict(self.legacy);legacy['APP']=dict(self.legacy['APP']);legacy['APP'][app]=(dst,state,unit,name,actual,olds);legacy['paused']=lambda *a:None
                    l.backup(dst,b'foreign' if mode=='foreign' else old);before=b'{"active":"blue","previous":null}';l.backup(state,before)
                    if app=='web':
                        prev=self.m['raw']({'schema':'web-controller-source-committed-v1','new_sha256':actual,'old_sha256':olds[0],'initial_state_sha256':'1'*64,'edge_source_manifest_sha256':legacy['WEB_EDGE_ABI1'][1]});l.backup(root/'web-controller-source-committed.json',prev)
                    locks=[];calls=[]
                    def acquire():locks.append(True)
                    def release():locks.pop()
                    def fence():assert locks==[True]
                    def guard():fence();assert not l.exists(root/'app-lock-defer-source-intent.json');assert l.read(dst)==new
                    mod={'AppWriterBusy':BlockingIOError,'route_acquire':acquire,'route_release_locks':release,'route_fence':fence,'source_adoption_read':lambda p,mode:l.read(p),'route_id':lambda x:isinstance(x,str) and len(x)==64,'route_signed':lambda s,x:({'slot':x},None),'tick':lambda action:calls.append(action),'lock_defer_source_guard':guard}
                    scope=dict(self.m['SOURCES']);scope[app]=(actual,newsha,name)
                    with patch.dict(self.m['SOURCES'],scope),patch.dict(self.m,edge_source=lambda *_:None,acquire_source_locks=lambda m,*_:m['route_acquire']()):
                        if mode=='foreign':
                            with self.assertRaises(RuntimeError):self.m['commission'](app,new,l,legacy,mod,b'')
                            self.assertEqual(l.changed,[]);continue
                        if mode=='crash':
                            l.crash=True
                            with self.assertRaises(RuntimeError):self.m['commission'](app,new,l,legacy,mod,b'')
                            self.assertTrue(l.exists(root/'app-lock-defer-source-intent.json'));self.assertEqual(l.read(dst),new);l.crash=False
                        self.assertEqual(self.m['commission'](app,new,l,legacy,mod,b''),'SOURCE_ADOPTED')
                        self.assertEqual(self.m['commission'](app,new,l,legacy,mod,b''),'SOURCE_ALREADY_CURRENT')
                        self.assertEqual(l.read(state),before);self.assertEqual(l.changed,[str(dst)]);self.assertFalse(l.exists(root/'app-lock-defer-source-intent.json'));self.assertTrue(l.exists(root/'app-lock-defer-source-committed.json'));self.assertEqual(locks,[]);self.assertEqual(set(calls),{'status'})
    def test_actual_shell_unpack_and_typed_failure(self):
        text=(ROOT/'install-app-lock-defer.sh').read_text()
        with tempfile.TemporaryDirectory() as d:
            prefix=text.rsplit('main "$@"',1)[0]
            script=Path(d)/'fixture.sh';script.write_text(prefix+'unpack_lock_defer "$1"');out=Path(d)/'members';out.mkdir()
            cp=subprocess.run(['/bin/bash',str(script),str(out)],capture_output=True,timeout=10)
            self.assertEqual(cp.returncode,0,cp.stderr)
            self.assertEqual({p.name:p.read_bytes() for p in out.iterdir()},self.rows)
        cls=self.m['SourceBusy']
        self.assertIn("except m['AppWriterBusy']",self.rows['source-successor.py'].decode())
        self.assertTrue(issubclass(cls,RuntimeError))
    def test_composed_main_sanitizes_ambient_docker_environment(self):
        expected={'PATH':'/usr/sbin:/usr/bin:/sbin:/bin','HOME':'/root','LANG':'C.UTF-8','DOCKER_CONFIG':'/etc/dawn-web-production'}
        calls=[];argv=['fixture','jeanie','--debug'];oldmask=os.umask(0o077);os.umask(oldmask)
        class L:
            def read(self,p):self_seen();return b'edge'
        def self_seen():self.assertEqual(dict(os.environ),expected)
        def load(p,h,name):
            self_seen();calls.append(name)
            if name=='historical_adopter':
                self.assertIs(sys.argv,argv);return b'',{'Local':L,'APP':self.legacy['APP']}
            self.assertEqual(sys.argv[1:],['jeanie']);return b'candidate',{}
        def commission(*a):
            self_seen();self.assertIs(sys.argv,argv);calls.append('commission');return 'SOURCE_ADOPTED'
        try:
            with patch.dict(os.environ,{'DOCKER_HOST':'tcp://foreign.invalid:2375','DOCKER_CONTEXT':'foreign','DOCKER_CONFIG':'/foreign','SSH_AUTH_SOCK':'/foreign'},clear=True),patch.object(os,'geteuid',return_value=0),patch.object(sys,'argv',argv),patch.dict(self.m,load=load,commission=commission),contextlib.redirect_stdout(io.StringIO()):
                self.m['main']()
                self.assertEqual(calls,['historical_adopter','candidate_controller','commission'])
        finally:os.umask(oldmask)
    def test_exact_runtime_marker_guard(self):
        for app,name in [('web','web-update.py'),('jeanie','roll.py'),('tino','roll.py')]:
            tree=ast.parse(self.rows[name]);func=[x for x in tree.body if getattr(x,'name','')=='lock_defer_source_guard']
            with tempfile.TemporaryDirectory() as d:
                root=Path(d);oldsha,newsha,_=self.m['SOURCES'][app];prior=b'actual historical fixture'
                marker=self.m['raw']({'schema':'app-lock-defer-source-committed-v1','app':app,'old_sha256':oldsha,'new_sha256':newsha,'state_sha256':'1'*64,'edge_source_manifest_sha256':self.m['EDGE_SHA'],'old_marker_sha256':hashlib.sha256(prior).hexdigest() if app=='web' else None})
                mark=root/'app-lock-defer-source-committed.json';mark.write_bytes(marker)
                def read(p,mode):
                    if p.name=='web-controller-source-committed.json':return prior
                    if p.name==mark.name:return mark.read_bytes()
                    return self.rows[name]
                def require(ok,message):
                    if not ok:raise RuntimeError(message)
                n=dict(Path=Path,D=root,route_fence=lambda:None,route_app=lambda:app,require=require,source_adoption_read=read,route_json=self.m['strict'],route_canonical=self.m['raw'],route_id=lambda x:isinstance(x,str) and len(x)==64,hashlib=hashlib)
                exec(compile(ast.Module(body=func,type_ignores=[]),name,'exec'),n)
                n['lock_defer_source_guard']()
                (root/'app-lock-defer-source-intent.json').touch()
                with self.assertRaises(RuntimeError):n['lock_defer_source_guard']()
                (root/'app-lock-defer-source-intent.json').unlink()
                altered=json.loads(marker);altered['new_sha256']='2'*64;mark.write_bytes(self.m['raw'](altered))
                with self.assertRaises(RuntimeError):n['lock_defer_source_guard']()
    def test_busy_lock_real_existing_functions(self):
        # Both package controllers' exact lock functions under disposable
        # root metadata projection. Actual OS flock and subset cleanup.
        class RootStat:
            def __init__(self,x):self.x=x
            def __getattr__(self,k):return 0 if k in ('st_uid','st_gid') else getattr(self.x,k)
        class P:
            def __init__(self,p):self.p=p
            def __fspath__(self):return str(self.p)
            def lstat(self):return RootStat(self.p.lstat())
        class O:
            def __getattr__(self,k):return (lambda fd:RootStat(os.fstat(fd))) if k=='fstat' else getattr(os,k)
        names={'require','route_lock_ident','route_fence','AppWriterBusy','route_acquire','route_release_locks'}
        for name in ('web-update.py','roll.py'):
            with tempfile.TemporaryDirectory() as d:
                a,b=[Path(d)/x for x in ('a','b')]
                for x in (a,b):x.touch(mode=0o600)
                raw=self.rows[name];tree=ast.parse(raw);n=dict(os=O(),fcntl=fcntl,stat=stat,errno=errno,EDGE_LOCKS=(),APP_LOCK_PATHS=(P(a),P(b)))
                exec(compile(ast.Module(body=[x for x in tree.body if getattr(x,'name','') in names],type_ignores=[]),name,'exec'),n)
                with b.open('rb') as f:
                    fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
                    with self.assertRaises(n['AppWriterBusy']):n['route_acquire']()
                    with a.open('rb') as first:fcntl.flock(first,fcntl.LOCK_EX|fcntl.LOCK_NB)
                    self.assertEqual(n['EDGE_LOCKS'],())
                n['route_acquire']();n['route_fence']();n['route_release_locks']()
    def test_source_retry_actual_flock_and_custody(self):
        # Same actual package lock functions, disposable root projection.
        class RootStat:
            def __init__(self,x):self.x=x
            def __getattr__(self,k):return 0 if k in ('st_uid','st_gid') else getattr(self.x,k)
        class P:
            def __init__(self,p):self.p=p
            def __fspath__(self):return str(self.p)
            def lstat(self):return RootStat(self.p.lstat())
        class O:
            def __getattr__(self,k):return (lambda fd:RootStat(os.fstat(fd))) if k=='fstat' else getattr(os,k)
        names={'require','route_lock_ident','route_fence','AppWriterBusy','route_acquire','route_release_locks'}
        for name in ('web-update.py','roll.py'):
            for outcome in ('clear','deadline','source-drift','inode-drift','unexpected'):
                with self.subTest(name=name,outcome=outcome),tempfile.TemporaryDirectory() as d,contextlib.redirect_stdout(io.StringIO()) as output:
                    a,b=[Path(d)/x for x in ('a','b')]
                    for p in (a,b):p.touch(mode=0o600)
                    tree=ast.parse(self.rows[name]);n=dict(os=O(),fcntl=fcntl,stat=stat,errno=errno,EDGE_LOCKS=(),APP_LOCK_PATHS=(P(a),P(b)))
                    exec(compile(ast.Module(body=[x for x in tree.body if getattr(x,'name','') in names],type_ignores=[]),name,'exec'),n)
                    src=[b'exact predecessor'];clock=[0.0];delays=[]
                    with b.open('rb') as held:
                        fcntl.flock(held,fcntl.LOCK_EX|fcntl.LOCK_NB)
                        def sleep(delay):
                            self.assertEqual(n['EDGE_LOCKS'],())
                            with a.open('rb') as subset:fcntl.flock(subset,fcntl.LOCK_EX|fcntl.LOCK_NB)
                            delays.append(delay);clock[0]+=delay
                            if outcome=='clear' and len(delays)==2:fcntl.flock(held,fcntl.LOCK_UN)
                            if outcome=='source-drift':src[0]=b'foreign source'
                            if outcome=='inode-drift':b.rename(b.with_suffix('.old'));b.touch(mode=0o600)
                        if outcome=='unexpected':
                            def unexpected():raise PermissionError(errno.EACCES,'unexpected')
                            n['route_acquire']=unexpected
                        with patch.object(self.m['time'],'monotonic',side_effect=lambda:clock[0]),patch.object(self.m['time'],'sleep',side_effect=sleep):
                            fn=lambda:self.m['acquire_source_locks'](n,lambda:src[0],(hashlib.sha256(b'exact predecessor').hexdigest(),))
                            if outcome=='clear':fn();n['route_fence']();n['route_release_locks']();self.assertEqual(delays,[10,20]);self.assertIn('retry_seconds=20',output.getvalue())
                            elif outcome=='deadline':
                                with self.assertRaises(self.m['SourceBusy']):fn()
                                self.assertEqual(sum(delays),300);self.assertEqual(delays[:3],[10,20,30])
                            elif outcome=='unexpected':
                                with self.assertRaises(PermissionError):fn()
                                self.assertEqual(delays,[])
                            else:
                                with self.assertRaises(RuntimeError) as caught:fn()
                                self.assertNotIsInstance(caught.exception,self.m['SourceBusy']);self.assertEqual(delays,[10])
                    self.assertEqual(n['EDGE_LOCKS'],())
    def test_composed_main_selects_only_exact_web_direct_variant(self):
        expected={'PATH':'/usr/sbin:/usr/bin:/sbin:/bin','HOME':'/root','LANG':'C.UTF-8','DOCKER_CONFIG':'/etc/dawn-web-production'}
        for direct in (True,False):
            with self.subTest(direct=direct),contextlib.redirect_stdout(io.StringIO()):
                calls=[];argv=['fixture','web','--debug'];oldmask=os.umask(0o077);os.umask(oldmask)
                original=b'old';digest=self.m['DIRECT_WEB' if direct else 'SOURCES'][0] if direct else self.m['SOURCES']['web'][0]
                class L:
                    def read(self,p):return original if str(p)=='/etc/dawn-web-production/update.py' else b'edge'
                def load(p,h,name):
                    self.assertEqual(dict(os.environ),expected)
                    if name=='historical_adopter':return b'',{'Local':L,'APP':self.legacy['APP']}
                    selected=self.m['DIRECT_WEB'] if direct else self.m['SOURCES']['web'];self.assertEqual((p.name,h),(selected[2],selected[1]));self.assertEqual(sys.argv[1:],['web']);calls.append('candidate');return b'candidate',{}
                def commission(*a,**kw):self.assertIs(sys.argv,argv);self.assertEqual(kw,{'direct':True} if direct else {});calls.append('commission');return 'SOURCE_ADOPTED'
                original_sha=self.m['sha']
                try:
                    with patch.dict(os.environ,{},clear=True),patch.object(os,'geteuid',return_value=0),patch.object(sys,'argv',argv),patch.dict(self.m,load=load,commission=commission,sha=lambda b:digest if b==original else original_sha(b)):
                        self.m['main']();self.assertEqual(calls,['candidate','commission'])
                finally:os.umask(oldmask)
    def test_exact_direct_web_predecessor_and_runtime_guard(self):
        direct=self.m['DIRECT_WEB'];self.assertEqual(direct[0],'7ea4741bcf1656675c2df508c10057813b3b43b58373e103a5c7ecba6ab22ed0');self.assertIn(direct[0],self.legacy['APP']['web'][5]);self.assertEqual(hashlib.sha256(self.rows[direct[2]]).hexdigest(),direct[1])
        original=self.rows['web-update.py'];candidate=self.rows[direct[2]]
        def outside_guard(data):
            a=data.index(b'def lock_defer_source_guard():');b=data.index(b"if __name__=='__main__':",a);return data[:a]+data[b:]
        self.assertEqual(outside_guard(candidate),outside_guard(original))
        fn=[n for n in ast.parse(candidate).body if getattr(n,'name','')=='lock_defer_source_guard']
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);mark=root/'app-lock-defer-source-committed.json';body=dict(schema='app-lock-defer-source-direct-committed-v1',app='web',old_sha256=direct[0],new_sha256=direct[1],state_sha256='1'*64,edge_source_manifest_sha256=self.m['EDGE_SHA'],old_marker_sha256=None);mark.write_bytes(self.m['raw'](body))
            def require(ok,message):
                if not ok:raise RuntimeError(message)
            backup=[b'fixture direct prior']
            class H:
                def sha256(self,b):return type('Digest',(),{'hexdigest':lambda _:direct[0]})() if b==b'fixture direct prior' else hashlib.sha256(b)
            n=dict(Path=Path,D=root,route_fence=lambda:None,require=require,source_adoption_read=lambda p,mode:p.read_bytes() if p==mark else backup[0] if '.before-lock-defer-' in p.name else candidate,route_json=self.m['strict'],route_canonical=self.m['raw'],route_id=lambda x:isinstance(x,str) and len(x)==64,hashlib=H())
            exec(compile(ast.Module(body=fn,type_ignores=[]),'direct','exec'),n);n['lock_defer_source_guard']();backup[0]=b'foreign'
            with self.assertRaises(RuntimeError):n['lock_defer_source_guard']()
            backup[0]=b'fixture direct prior'
            for name in ('web-controller-source-committed.json','web-controller-source-intent.json','app-lock-defer-source-intent.json'):
                p=root/name;p.symlink_to(root/'absent')
                with self.assertRaises(RuntimeError):n['lock_defer_source_guard']()
                p.unlink()
            for k,v in [('schema','app-lock-defer-source-committed-v1'),('old_sha256','2'*64),('old_marker_sha256','3'*64)]:
                mark.write_bytes(self.m['raw'](dict(body,**{k:v})))
                with self.assertRaises(RuntimeError):n['lock_defer_source_guard']()
    def test_direct_web_no_fake_marker_interrupt_and_retained_proof(self):
        for mode in ('ordinary','crash','foreign','prior-marker','prior-intent','retained-failure'):
            with self.subTest(mode=mode),tempfile.TemporaryDirectory() as d,contextlib.redirect_stdout(io.StringIO()):
                l=Local(Path(d));new=self.rows['web-direct-update.py'];old=b'disposable exact predecessor';oldsha=hashlib.sha256(old).hexdigest();newsha=hashlib.sha256(new).hexdigest();dst,state,unit,_,pin,olds=self.legacy['APP']['web'];root=Path(state).parent
                legacy=dict(self.legacy);legacy['APP']=dict(self.legacy['APP']);legacy['APP']['web']=(dst,state,unit,'web-update.py',pin,(*olds,oldsha));legacy['paused']=lambda *a:None
                before=b'{"active":"blue","previous":"green"}';l.backup(state,before);l.backup(dst,b'foreign' if mode=='foreign' else old)
                marker=root/'web-controller-source-committed.json';prior_intent=root/'web-controller-source-intent.json';intent=root/'app-lock-defer-source-intent.json';committed=root/'app-lock-defer-source-committed.json'
                if mode=='prior-marker':l.backup(marker,b'foreign')
                if mode=='prior-intent':l.backup(prior_intent,b'foreign')
                locks=[];calls=[]
                def acquire():locks.append(True)
                def release():locks.pop()
                def fence():self.assertEqual(locks,[True])
                def signed(s,slot):
                    fence();calls.append(slot)
                    if mode=='retained-failure' and slot=='green':raise RuntimeError('retained proof failed')
                    return {'slot':slot},None
                def guard():
                    fence();self.assertFalse(l.exists(intent));self.assertFalse(l.exists(marker));self.assertFalse(l.exists(prior_intent));self.assertEqual(l.read(dst),new)
                mod={'AppWriterBusy':BlockingIOError,'route_acquire':acquire,'route_release_locks':release,'route_fence':fence,'source_adoption_read':lambda p,mode:l.read(p),'route_id':lambda x:isinstance(x,str) and len(x)==64,'route_signed':signed,'tick':lambda action:calls.append(action),'lock_defer_source_guard':guard}
                with patch.dict(self.m,DIRECT_WEB=(oldsha,newsha,'web-direct-update.py'),edge_source=lambda *_:None,acquire_source_locks=lambda m,*_:m['route_acquire']()):
                    run=lambda:self.m['commission']('web',new,l,legacy,mod,b'',direct=True)
                    if mode in ('foreign','prior-marker','prior-intent','retained-failure'):
                        with self.assertRaises(RuntimeError):run()
                        self.assertEqual(l.changed,[]);self.assertFalse(l.exists(intent));self.assertFalse(l.exists(committed));continue
                    if mode=='crash':
                        l.crash=True
                        with self.assertRaises(RuntimeError):run()
                        self.assertEqual(l.read(dst),new);self.assertTrue(l.exists(intent));self.assertEqual(self.m['strict'](l.read(intent))['schema'],'app-lock-defer-source-direct-intent-v1');self.assertFalse(l.exists(committed));l.crash=False
                    self.assertEqual(run(),'SOURCE_ADOPTED');self.assertEqual(run(),'SOURCE_ALREADY_CURRENT');v=self.m['strict'](l.read(committed));self.assertEqual(v['schema'],'app-lock-defer-source-direct-committed-v1');self.assertIsNone(v['old_marker_sha256']);self.assertEqual(v['old_sha256'],oldsha)
                    self.assertEqual(l.read(state),before);self.assertEqual(l.read(Path(dst).with_name(Path(dst).name+'.before-lock-defer-'+oldsha)),old);self.assertFalse(l.exists(marker));self.assertFalse(l.exists(prior_intent));self.assertFalse(l.exists(intent));self.assertEqual(l.changed,[str(dst)]);self.assertEqual(set(calls),{'blue','green','status'});self.assertEqual(locks,[])
                    l.p(Path(dst).with_name(Path(dst).name+'.before-lock-defer-'+oldsha)).unlink()
                    with self.assertRaises(FileNotFoundError):run()
                    self.assertEqual(l.changed,[str(dst)])
    def test_composed_main_family_selects_exact_direct_pin(self):
        for app in ('jeanie','tino'):
            for pin in (*self.m['DIRECT_FAMILY_OLD'],self.m['SOURCES'][app][0]):
                with self.subTest(app=app,pin=pin),contextlib.redirect_stdout(io.StringIO()):
                    direct=pin in self.m['DIRECT_FAMILY_OLD'];calls=[];argv=['fixture',app,'--debug'];oldmask=os.umask(0o077);os.umask(oldmask);oldbytes=b'fixture old source'
                    class L:
                        def read(self,p):return oldbytes if str(p)==self_outer.legacy['APP'][app][0] else b'edge'
                    self_outer=self
                    def load(p,h,name):
                        if name=='historical_adopter':return b'',{'Local':L,'APP':self.legacy['APP']}
                        selected=(pin,*self.m['DIRECT_FAMILY']) if direct else self.m['SOURCES'][app];self.assertEqual((p.name,h),(selected[2],selected[1]));self.assertEqual(sys.argv[1:],[app]);calls.append('candidate');return b'candidate',{}
                    def commission(*a,**kw):self.assertIs(sys.argv,argv);self.assertEqual(kw,{'direct':True,'direct_old':pin} if direct else {});calls.append('commission');return 'SOURCE_ADOPTED'
                    original_sha=self.m['sha']
                    try:
                        with patch.dict(os.environ,{},clear=True),patch.object(os,'geteuid',return_value=0),patch.object(sys,'argv',argv),patch.dict(self.m,load=load,commission=commission,sha=lambda b:pin if b==oldbytes else original_sha(b)):
                            self.m['main']();self.assertEqual(calls,['candidate','commission'])
                    finally:os.umask(oldmask)
    def test_family_direct_exact_known_pins_and_role_guard(self):
        pins=self.m['DIRECT_FAMILY_OLD'];self.assertEqual(len(pins),4)
        for app in ('jeanie','tino'):self.assertEqual(tuple(self.legacy['APP'][app][5]),pins)
        digest,name=self.m['DIRECT_FAMILY'];candidate=self.rows[name];self.assertEqual(hashlib.sha256(candidate).hexdigest(),digest)
        def outside_guard(data):
            a=data.index(b'def lock_defer_source_guard():');b=data.index(b"if __name__=='__main__':",a);return data[:a]+data[b:]
        self.assertEqual(outside_guard(candidate),outside_guard(self.rows['roll.py']))
        fn=[n for n in ast.parse(candidate).body if getattr(n,'name','')=='lock_defer_source_guard']
        for app in ('jeanie','tino'):
            with tempfile.TemporaryDirectory() as d:
                root=Path(d);mark=root/'app-lock-defer-source-committed.json';data=dict(schema='app-lock-defer-source-direct-committed-v1',app=app,old_sha256=pins[0],new_sha256=digest,state_sha256='1'*64,edge_source_manifest_sha256=self.m['EDGE_SHA'],old_marker_sha256=None)
                def require(ok,message):
                    if not ok:raise RuntimeError(message)
                class H:
                    def sha256(self,b):return type('Digest',(),{'hexdigest':lambda _:b.decode().split(':')[1]})() if b.startswith(b'fixture:') else hashlib.sha256(b)
                n=dict(Path=Path,D=root,route_fence=lambda:None,route_app=lambda:app,require=require,source_adoption_read=lambda p,mode:p.read_bytes() if p==mark else ('fixture:'+p.name.rsplit('-',1)[1]).encode() if '.before-lock-defer-' in p.name else candidate,route_json=self.m['strict'],route_canonical=self.m['raw'],route_id=lambda x:isinstance(x,str) and len(x)==64,hashlib=H())
                exec(compile(ast.Module(body=fn,type_ignores=[]),'family-direct','exec'),n)
                for pin in pins:mark.write_bytes(self.m['raw'](dict(data,old_sha256=pin)));n['lock_defer_source_guard']()
                for altered in (dict(data,app='tino' if app=='jeanie' else 'jeanie'),dict(data,old_sha256='2'*64),dict(data,old_marker_sha256='3'*64)):
                    mark.write_bytes(self.m['raw'](altered))
                    with self.assertRaises(RuntimeError):n['lock_defer_source_guard']()
                mark.write_bytes(self.m['raw'](data));(root/'family-controller-source-committed.json').symlink_to(root/'absent')
                with self.assertRaises(RuntimeError):n['lock_defer_source_guard']()
    def test_family_direct_resume_exact_prior_and_role(self):
        for app in ('jeanie','tino'):
            for mode in ('ordinary','crash','foreign-prior','foreign-role'):
                with self.subTest(app=app,mode=mode),tempfile.TemporaryDirectory() as d,contextlib.redirect_stdout(io.StringIO()):
                    l=Local(Path(d));new=self.rows['family-direct-roll.py'];old=b'fixture old exact family';oldsha=hashlib.sha256(old).hexdigest();newsha=hashlib.sha256(new).hexdigest();dst,state,unit,_,pin,olds=self.legacy['APP'][app];root=Path(state).parent
                    legacy=dict(self.legacy);legacy['APP']=dict(self.legacy['APP']);legacy['APP'][app]=(dst,state,unit,'roll.py',pin,(*olds,oldsha,'2'*64));legacy['paused']=lambda *a:None
                    before=b'{"active":"blue","previous":"green"}';l.backup(state,before);l.backup(dst,old);intent=root/'app-lock-defer-source-intent.json';marker=root/'app-lock-defer-source-committed.json'
                    if mode=='foreign-prior':l.backup(root/'family-controller-source-committed.json',b'foreign')
                    locks=[];calls=[]
                    def acquire():locks.append(True)
                    def release():locks.pop()
                    def fence():self.assertEqual(locks,[True])
                    def signed(s,slot):fence();calls.append(slot);return {'slot':slot},None
                    def guard():fence();self.assertEqual(l.read(dst),new);self.assertFalse(l.exists(intent))
                    mod={'AppWriterBusy':BlockingIOError,'route_acquire':acquire,'route_release_locks':release,'route_fence':fence,'source_adoption_read':lambda p,mode:l.read(p),'route_id':lambda x:isinstance(x,str) and len(x)==64,'route_signed':signed,'tick':lambda action:calls.append(action),'lock_defer_source_guard':guard}
                    with patch.dict(self.m,DIRECT_FAMILY_OLD=(oldsha,'2'*64),DIRECT_FAMILY=(newsha,'family-direct-roll.py'),edge_source=lambda *_:None,acquire_source_locks=lambda m,*_:m['route_acquire']()):
                        choose=lambda:self.m['family_direct_predecessor'](l,app,hashlib.sha256(l.read(dst)).hexdigest(),root)
                        self.assertEqual(choose(),oldsha)
                        run=lambda:self.m['commission'](app,new,l,legacy,mod,b'',direct=True,direct_old=choose())
                        if mode=='foreign-prior':
                            with self.assertRaises(RuntimeError):run()
                            self.assertEqual(l.changed,[]);continue
                        if mode=='crash' or mode=='foreign-role':
                            l.crash=True
                            with self.assertRaises(RuntimeError):run()
                            self.assertTrue(l.exists(intent));l.crash=False
                            if mode=='foreign-role':
                                v=self.m['strict'](l.read(intent));v['app']='tino' if app=='jeanie' else 'jeanie';l.p(intent).write_bytes(self.m['raw'](v))
                                with self.assertRaises(RuntimeError):choose()
                                self.assertFalse(l.exists(marker));continue
                            self.assertEqual(choose(),oldsha)
                        self.assertEqual(run(),'SOURCE_ADOPTED');self.assertEqual(choose(),oldsha);self.assertEqual(run(),'SOURCE_ALREADY_CURRENT');v=self.m['strict'](l.read(marker));self.assertEqual(v['app'],app);self.assertEqual(v['old_sha256'],oldsha);self.assertIsNone(v['old_marker_sha256']);self.assertEqual(l.read(state),before);self.assertEqual(set(calls),{'blue','green','status'});self.assertEqual(l.changed,[str(dst)])
                        saved=l.read(marker);v['old_sha256']='2'*64;l.p(marker).write_bytes(self.m['raw'](v))
                        with self.assertRaises(FileNotFoundError):run()
                        l.p(marker).write_bytes(saved);l.p(Path(dst).with_name(Path(dst).name+'.before-lock-defer-'+oldsha)).write_bytes(b'foreign backup')
                        with self.assertRaises(RuntimeError):run()
                        self.assertEqual(l.changed,[str(dst)])
if __name__=='__main__':unittest.main()
