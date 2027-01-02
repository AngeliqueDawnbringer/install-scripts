import ast,base64,contextlib,hashlib,io,json,re,tempfile,unittest,os,sys,stat,subprocess,errno,fcntl,time
from pathlib import Path
from unittest.mock import patch
from test_app_lock_defer_source import unpack as old_unpack,Local as OldLocal
R=Path(__file__).parent
EDGE='/opt/dawn-edge-production'
def unpack():
 text=(R/'install-app-source-independent.sh').read_text();rows={n:base64.b64decode(b) for n,t,b in re.findall(r'base64 -d > "\$package/([^\"]+)" <<\'(SOURCE_MEMBER_\d+)\'\n(.*?)\n\2\n',text,re.S)};pins={n:h for h,n in re.findall(r'(?m)^([a-f0-9]{64})  ([^\n]+)$',text)}
 if set(rows)!=set(pins) or any(hashlib.sha256(v).hexdigest()!=pins[n] for n,v in rows.items()):raise AssertionError('package closure')
 return rows
class Local(OldLocal):
 def p(self,p):
  if str(p).startswith(EDGE):raise AssertionError('peer source forbidden')
  return super().p(p)
class AppSourceIndependent(unittest.TestCase):
 def setUp(self):
  self.rows=unpack();self.n={'__name__':'fixture','__file__':'source-successor.py'};exec(compile(self.rows['source-successor.py'],'source-successor.py','exec'),self.n);self.old={'__name__':'fixture','__file__':'legacy-adopter.py'};exec(compile(self.rows['legacy-adopter.py'],'legacy-adopter.py','exec'),self.old)
 def test_exact_package_runtime_route_bytes(self):
  prior=old_unpack();self.assertEqual(self.rows['legacy-adopter.py'],prior['legacy-adopter.py']);self.assertEqual(set(self.rows),{'legacy-adopter.py','roll.py','source-successor.py','web-update.py'})
  for n in ('web-update.py','roll.py'):
   a=self.rows[n];b=prior[n];pre=a[:a.index(b'def independent_prior(')];pre=pre.replace(b'def route_signed(s,slot,expected=None,target=False,*,source_only_retained=False):\n    require(type(source_only_retained) is bool and (not source_only_retained or (slot!=s[\'active\'] and not target)),\'Invalid retained source-only proof scope\')\n',b'def route_signed(s,slot,expected=None,target=False):\n').replace(b'    if source_only_retained:route_retained_source_port(slot,proof)\n    else:route_port(slot,proof)\n',b'    route_port(slot,proof)\n');i=pre.index(b'def route_retained_source_port(');j=pre.index(b'def route_port(',i);pre=pre[:i]+pre[j:];i=pre.index(b'def route_lock_ident(');j=pre.index(b'def route_image(',i);old_i=b.index(b'def route_lock_ident(');old_j=b.index(b'def route_image(',old_i);pre=pre[:i]+b[old_i:old_j]+pre[j:];self.assertEqual(pre,b[:b.index(b'def lock_defer_source_guard(')]);main=b"if __name__=='__main__':";am=a[a.index(main):];am=re.sub(rb'try:route_acquire_retry\(lambda:source_adoption_read\([^\n]+\)\)\n',b'try:route_acquire()\n',am);self.assertEqual(am,b[b.index(main):]);self.assertEqual(hashlib.sha256(a).hexdigest(),self.n['SOURCES']['web' if n=='web-update.py' else 'jeanie'][1])
  self.assertNotIn(b'edge_source(',self.rows['source-successor.py']);self.assertNotIn(b"['tick']",self.rows['source-successor.py']);self.assertNotIn(b'edge-source-manifest.json',self.rows['source-successor.py'])
 def test_source_only_all_roles_crash_health_and_reapply(self):
  for app in ('web','jeanie','tino'):
   for mode in ('ordinary','crash','health','identity','stage','foreign'):
    with self.subTest(app=app,mode=mode),tempfile.TemporaryDirectory() as d,contextlib.redirect_stdout(io.StringIO()):
     l=Local(Path(d));old=b'fixture old source';oldsha=hashlib.sha256(old).hexdigest();_,newsha,name=self.n['SOURCES'][app];new=self.rows[name];dst,state,unit,*_=self.old['APP'][app];root=Path(state).parent;old_module=dict(self.old,paused=lambda *_:None);s={'active':'blue','previous':'green'}
     if mode=='stage':s['web_stage_intent' if app=='web' else 'family_stage_intent']={}
     before=self.n['raw'](s);l.backup(state,before);l.backup(dst,old if mode!='foreign' else b'foreign');locks=[];calls=[];drift=[False];intent=root/'app-source-independent-intent.json';marker=root/'app-source-independent-committed.json'
     def acquire():locks.append(True)
     def release():locks.pop()
     def fence():self.assertEqual(locks,[True])
     def signed(s,x,*,source_only_retained):fence();self.assertIs(source_only_retained,x!=s['active']);calls.append('signed:'+x);return {'slot':x,'identity':'changed' if drift[0] else 'exact'},None
     def direct(x):fence();calls.append('direct:'+x)
     def front(x,s):
      fence();calls.append('front:'+x);self.assertEqual(m['state'],s)
      if mode=='health':raise RuntimeError('health')
      if mode=='identity':drift[0]=True
     def guard():fence();self.assertEqual(l.read(dst),new);self.assertFalse(l.exists(intent))
     def forbidden(*_):raise AssertionError('peer route invocation')
     m={'route_app':lambda:app,'route_acquire':acquire,'route_release_locks':release,'route_fence':fence,'route_signed':signed,'route_direct':direct,'route_front':front,'source_adoption_read':lambda p,mode:l.read(p),'independent_prior':lambda old:{'kind':'fixture','sha256':'a'*64},'lock_defer_source_guard':guard,'tick':forbidden,'route_call':forbidden}
     with patch.dict(self.n['SOURCES'],{app:((oldsha,),newsha,name)}),patch.dict(self.n,acquire_source_locks=lambda m,src,allowed:(self.assertIn(hashlib.sha256(src()).hexdigest(),allowed) if mode!='foreign' else self.n['need'](False),m['route_acquire']())):
      run=lambda:self.n['commission'](app,new,l,old_module,m,oldsha)
      if mode in ('health','identity','stage','foreign'):
       with self.assertRaises(RuntimeError):run()
       self.assertFalse(l.exists(intent));self.assertFalse(l.exists(marker));self.assertEqual(l.changed,[]);continue
      if mode=='crash':
       l.crash=True
       with self.assertRaises(RuntimeError):run()
       self.assertTrue(l.exists(intent));self.assertEqual(l.read(dst),new);self.assertEqual(self.n['select_predecessor'](app,newsha,l,root),oldsha);l.crash=False
      self.assertEqual(run(),'SOURCE_ADOPTED');self.assertEqual(self.n['select_predecessor'](app,newsha,l,root),oldsha);self.assertEqual(run(),'SOURCE_ALREADY_CURRENT');v=self.n['strict'](l.read(marker));self.assertEqual(v['schema'],'app-source-independent-committed-v1');self.assertNotIn('edge_source_manifest_sha256',v);self.assertEqual(v['state_sha256'],hashlib.sha256(before).hexdigest());self.assertEqual(l.read(state),before);self.assertEqual(l.changed,[str(dst)]);self.assertEqual(set(calls),{'signed:blue','signed:green','direct:blue','front:blue'});self.assertEqual(locks,[])
 def test_historical_139_and_known_unmarked_guard(self):
  old=old_unpack()
  for app in ('web','jeanie','tino'):
   with self.subTest(app=app),tempfile.TemporaryDirectory() as d:
    root=Path(d);name='web-update.py' if app=='web' else 'roll.py';direct='web-direct-update.py' if app=='web' else 'family-direct-roll.py';legacy=self.n['SOURCES'][app][0][1];prior_sha=hashlib.sha256(old[direct]).hexdigest();newsha=hashlib.sha256(self.rows[name]).hexdigest();historical=root/'app-lock-defer-source-committed.json';current=root/'app-source-independent-committed.json';source=Path('/etc/dawn-web-production/update.py') if app=='web' else root/'roll.py';backup=source.with_name(source.name+'.before-lock-defer-'+legacy);independent_backup=source.with_name(source.name+'.before-source-independent-'+prior_sha)
    prior=dict(schema='app-lock-defer-source-direct-committed-v1',app=app,old_sha256=legacy,new_sha256=prior_sha,state_sha256='1'*64,edge_source_manifest_sha256='dd1091f5aa37da2d75746cba9d79e5fe659d8793dea293e5932f9bf2fdc164b3',old_marker_sha256=None);historical.write_bytes(self.n['raw'](prior));bad=[False]
    def req(ok,msg):
     if not ok:raise RuntimeError(msg)
    class H:
     def sha256(self,b):
      if b==b'fixture mapped exact old bytes':return type('Digest',(),{'hexdigest':lambda _:legacy})()
      return hashlib.sha256(b)
    def read(p,mode):
     if p==source:return self.rows[name]
     if p==backup:return b'foreign' if bad[0] else b'fixture mapped exact old bytes'
     if p==independent_backup:return old[direct]
     return p.read_bytes()
    ns=dict(Path=Path,D=root,route_fence=lambda:None,route_app=lambda:app,require=req,source_adoption_read=read,route_json=self.n['strict'],route_canonical=self.n['raw'],route_id=lambda x:type(x) is str and bool(re.fullmatch('[a-f0-9]{64}',x)),hashlib=H());tree=ast.parse(self.rows[name]);nodes=[x for x in tree.body if getattr(x,'name','') in ('independent_prior','lock_defer_source_guard')];exec(compile(ast.Module(body=nodes,type_ignores=[]),name,'exec'),ns)
    proof=ns['independent_prior'](prior_sha);self.assertEqual(proof,{'kind':'lock-defer-v1','sha256':hashlib.sha256(historical.read_bytes()).hexdigest()});current.write_bytes(self.n['raw'](dict(schema='app-source-independent-committed-v1',app=app,old_sha256=prior_sha,new_sha256=newsha,state_sha256='2'*64,own_proof_sha256='3'*64,prior_marker=proof)));ns['lock_defer_source_guard']();bad[0]=True
    with self.assertRaises(RuntimeError):ns['lock_defer_source_guard']()
    bad[0]=False;historical.unlink();self.assertIsNone(ns['independent_prior'](legacy));
    with self.assertRaises(FileNotFoundError):ns['lock_defer_source_guard']()
 def test_actual_shell_and_inactive_static_port(self):
  text=(R/'install-app-source-independent.sh').read_text()
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);script=root/'fixture.sh';script.write_text(text.rsplit('main "$@"',1)[0]+'unpack_lock_defer "$1"');out=root/'members';out.mkdir();cp=subprocess.run(['/bin/bash',str(script),str(out)],capture_output=True,timeout=10);self.assertEqual(cp.returncode,0,cp.stderr);self.assertEqual({p.name:p.read_bytes() for p in out.iterdir()},self.rows)
  for n,role,port in (('web-update.py','cache',18082),('roll.py','web',18085)):
   row={'Id':'a','Image':'b','HostConfig':{'PortBindings':{'8080/tcp':[{'HostIp':'127.0.0.1','HostPort':str(port)}]}},'State':{'Running':False},'NetworkSettings':{'Ports':{}}}
   def req(ok,msg):
    if not ok:raise RuntimeError(msg)
   def forbidden(*_):raise AssertionError('inactive runtime probe forbidden')
   ns=dict(inspect=lambda _:row,require=req,PORT={'green':port},ports={'green':port},docker=forbidden);tree=ast.parse(self.rows[n]);exec(compile(ast.Module(body=[x for x in tree.body if getattr(x,'name','')=='route_retained_source_port'],type_ignores=[]),n,'exec'),ns);proof={'roles':{role:{'container_id':'a','config':'b'}}};ns['route_retained_source_port']('green',proof);row['HostConfig']['PortBindings']={}
   with self.assertRaises(RuntimeError):ns['route_retained_source_port']('green',proof)
 def test_standard_historical_and_clean_distinct(self):
  old=old_unpack()
  for app in ('web','jeanie','tino'):
   with self.subTest(app=app),tempfile.TemporaryDirectory() as d:
    root=Path(d);name='web-update.py' if app=='web' else 'roll.py';legacy=self.n['SOURCES'][app][0][0];prior_sha=hashlib.sha256(old[name]).hexdigest();historical=root/'app-lock-defer-source-committed.json';older=root/'web-controller-source-committed.json';source=Path('/etc/dawn-web-production/update.py') if app=='web' else root/'roll.py';backup=source.with_name(source.name+'.before-lock-defer-'+legacy)
    prior_web=dict(schema='web-controller-source-committed-v1',old_sha256='7ea4741bcf1656675c2df508c10057813b3b43b58373e103a5c7ecba6ab22ed0',new_sha256=legacy,initial_state_sha256='1'*64,edge_source_manifest_sha256='b084aa17ad40d4c2c8e86a10addec4d5765efe2cd7c9987ab88fa2c77e88951f')
    if app=='web':older.write_bytes(self.n['raw'](prior_web))
    prior=dict(schema='app-lock-defer-source-committed-v1',app=app,old_sha256=legacy,new_sha256=prior_sha,state_sha256='2'*64,edge_source_manifest_sha256='dd1091f5aa37da2d75746cba9d79e5fe659d8793dea293e5932f9bf2fdc164b3',old_marker_sha256=hashlib.sha256(older.read_bytes()).hexdigest() if app=='web' else None);historical.write_bytes(self.n['raw'](prior))
    def req(ok,msg):
     if not ok:raise RuntimeError(msg)
    class H:
     def sha256(self,b):
      if b==b'fixture mapped exact old bytes':return type('Digest',(),{'hexdigest':lambda _:legacy})()
      return hashlib.sha256(b)
    def read(p,mode):return b'fixture mapped exact old bytes' if p==backup else p.read_bytes()
    ns=dict(Path=Path,D=root,route_fence=lambda:None,route_app=lambda:app,require=req,source_adoption_read=read,route_json=self.n['strict'],route_canonical=self.n['raw'],route_id=lambda x:type(x) is str and bool(re.fullmatch('[a-f0-9]{64}',x)),hashlib=H());tree=ast.parse(self.rows[name]);nodes=[x for x in tree.body if getattr(x,'name','')=='independent_prior'];exec(compile(ast.Module(body=nodes,type_ignores=[]),name,'exec'),ns);self.assertEqual(ns['independent_prior'](prior_sha)['kind'],'lock-defer-v1')
    if app=='web':
     older.write_bytes(self.n['raw'](dict(prior_web,initial_state_sha256='3'*64)))
     with self.assertRaises(RuntimeError):ns['independent_prior'](prior_sha)
     older.write_bytes(self.n['raw'](prior_web));historical.unlink();self.assertEqual(ns['independent_prior'](legacy)['kind'],'web-abi1-v1')
    else:
     historical.unlink()
     for digest in self.n['FAMILY_OLD'][1:5]:self.assertIsNone(ns['independent_prior'](digest))
    with self.assertRaises(RuntimeError):ns['independent_prior']('e'*64)
  class Clean:
   def exists(self,p):return False
  oldmask=os.umask(0o077);os.umask(oldmask)
  try:
   with patch.dict(os.environ,{},clear=True),patch.object(os,'geteuid',return_value=0),patch.object(sys,'argv',['fixture','web','--debug']),patch.dict(self.n,load=lambda *_:(b'',{'Local':Clean,'APP':self.old['APP']})):
    with self.assertRaises(self.n['CleanBootstrapRequired']):self.n['main']()
  finally:os.umask(oldmask)
 def test_real_source_lock_wait_late_missing_acl(self):
  names={'require','route_lock_ident','route_lock_snapshot','route_fence','AppWriterBusy','route_acquire','route_acquire_retry','route_release_locks'}
  class RootStat:
   def __init__(self,x):self.x=x
   def __getattr__(self,k):return 0 if k in ('st_uid','st_gid') else getattr(self.x,k)
  class P:
   def __init__(self,p):self.p=p
   def __fspath__(self):return str(self.p)
   def lstat(self):return RootStat(self.p.lstat())
  for name in ('web-update.py','roll.py'):
   for outcome in ('clear','deadline','late','missing-race','late-acl','late-inode','source-drift','permission'):
    with self.subTest(name=name,outcome=outcome),tempfile.TemporaryDirectory() as d,contextlib.redirect_stdout(io.StringIO()) as out:
     a,b=[Path(d)/x for x in ('a','b')];a.touch(mode=0o600);b.touch(mode=0o600);clock=[0.0];delays=[];source=[b'exact source'];armed=[False];changed=[False];self.n['START']=0
     class O:
      def __getattr__(self,k):
       if k=='fstat':return lambda fd:RootStat(os.fstat(fd))
       if k=='open':
        def op(p,flags,*args,**kw):
         if outcome=='missing-race' and flags&os.O_RDWR and os.fspath(p)==str(b) and not changed[0]:b.unlink();changed[0]=True
         if flags&os.O_CREAT:raise AssertionError('lock recreation forbidden')
         return os.open(p,flags,*args,**kw)
        return op
       if k=='listxattr':
        def attrs(fd,*args,**kw):
         if armed[0] and not changed[0] and n['EDGE_LOCKS'] and fd==n['EDGE_LOCKS'][-1][1]:
          changed[0]=True
          if outcome=='late-acl':return ['system.posix_acl_access']
          if outcome=='late-inode':b.rename(b.with_suffix('.replaced'));b.touch(mode=0o600)
         return os.listxattr(fd,*args,**kw)
        return attrs
       return getattr(os,k)
     tree=ast.parse(self.rows[name]);n=dict(os=O(),fcntl=fcntl,stat=stat,errno=errno,time=time,EDGE_LOCKS=(),APP_LOCK_PATHS=(P(a),P(b)));exec(compile(ast.Module(body=[x for x in tree.body if getattr(x,'name','') in names],type_ignores=[]),name,'exec'),n)
     with b.open('rb') as incumbent:
      if outcome not in ('missing-race','late-acl','late-inode','permission'):fcntl.flock(incumbent,fcntl.LOCK_EX|fcntl.LOCK_NB)
      def sleep(delay):
       self.assertEqual(n['EDGE_LOCKS'],());delays.append(delay);clock[0]+=delay
       with a.open('rb') as first:fcntl.flock(first,fcntl.LOCK_EX|fcntl.LOCK_NB)
       if outcome in ('clear','late') and len(delays)==2:fcntl.flock(incumbent,fcntl.LOCK_UN)
       if outcome=='source-drift':source[0]=b'changed'
      def src():
       if n['EDGE_LOCKS'] and outcome=='late':clock[0]=301
       return source[0]
      if outcome in ('late-acl','late-inode'):
       exact=n['route_fence'];calls=[0]
       def fence():
        calls[0]+=1
        if calls[0]==3:armed[0]=True
        exact()
       n['route_fence']=fence
      if outcome=='permission':
       def permission():raise PermissionError(errno.EACCES,'denied')
       n['route_acquire']=permission
      with patch.object(time,'monotonic',side_effect=lambda:clock[0]),patch.object(time,'sleep',side_effect=sleep):
       fn=lambda:self.n['acquire_source_locks'](n,src,(hashlib.sha256(b'exact source').hexdigest(),))
       if outcome=='clear':fn();n['route_fence']();n['route_release_locks']();self.assertEqual(delays,[10,20])
       elif outcome in ('deadline','late'):
        with self.assertRaises(self.n['SourceBusy']):fn()
        self.assertEqual(sum(delays),300 if outcome=='deadline' else 30)
       elif outcome=='missing-race':
        with self.assertRaises(FileNotFoundError):fn()
        self.assertFalse(b.exists())
       elif outcome=='permission':
        with self.assertRaises(PermissionError):fn()
       else:
        with self.assertRaises(RuntimeError) as caught:fn()
        self.assertNotIsInstance(caught.exception,self.n['SourceBusy'])
        if outcome in ('late-acl','late-inode'):self.assertTrue(changed[0])
      self.assertEqual(n['EDGE_LOCKS'],())
if __name__=='__main__':unittest.main()
