from pathlib import Path
_source=Path(__file__).with_name('techshift-edge62-route-status.py')
_saved=__name__
__name__='techshift_edge62_diagnostic_fixture'
exec(compile(_source.read_bytes(),str(_source),'exec'),globals())
__name__=_saved

import unittest,unittest.mock as M,tempfile,copy
class T(unittest.TestCase):
 def setUp(self):
  roles={r:{'manifest':'sha256:'+str(i)*64,'config':'sha256:'+str(i+3)*64,'container_id':str(i+6)*64} for i,r in enumerate(('website','publisher','cache'),1)}
  proof={'slot':'blue','revision':'b'*64,'carrier_ref':'ghcr.io/angeliquedawnbringer/techshift-web-release@sha256:'+'1'*64,'carrier_config':'sha256:'+'2'*64,'payload_sha256':'3'*64,'roles':roles}
  self.q={'schema':'dawn-edge-route-request-v1','app':'techshift','nonce':'a'*64,'rollback':False,'old':proof,'new':copy.deepcopy(proof)}
  self.state={'active':'blue','slots':{'blue':{'sha':'b'*64,'images':[roles['website']['manifest'],roles['publisher']['manifest']],'cache':roles['cache']['manifest']}}}
  self.r={'schema':'dawn-edge-route-receipt-v1','app':'techshift','phase':'stable','nonce':self.q['nonce'],'slot':'blue','revision':'b'*64,'request_sha256':digest(canonical(self.q)),'generation_sha256':'c'*64}
  self.e={'schema':'edge-cutover-failure-v1','stage':'START','detail':'UNKNOWN','class':'HOLD','role':'UNKNOWN'}
 def test_valid(self):self.assertEqual(result(0,canonical(self.r),b'',self.q)['result'],'PASS')
 def test_wrong_nonce(self):
  self.r['nonce']='d'*64
  with self.assertRaises(Hold):result(0,canonical(self.r),b'',self.q)
 def test_foreign_stdout(self):
  with self.assertRaises(Hold):result(0,b'PRIVATE_SENTINEL',b'',self.q)
 def test_typed(self):
  self.e['source']='route_core_v3.py';self.e['line']=88;self.e['secret']='PRIVATE_SENTINEL';row=result(1,b'PRIVATE_SENTINEL',b'EDGE_CUTOVER_FAILURE '+canonical(self.e)+b'\nPRIVATE_SENTINEL',self.q)
  self.assertEqual(row['class'],'HOLD');self.assertEqual(row['line'],88);self.assertNotIn('PRIVATE_SENTINEL',str(row))
 def test_foreign_typed(self):
  self.e['class']='PRIVATE_SENTINEL';row=result(1,b'',b'EDGE_CUTOVER_FAILURE '+canonical(self.e),self.q);self.assertEqual(set(row),{'result','reason','child_exit'})
 def test_duplicate_typed(self):
  line=b'EDGE_CUTOVER_FAILURE '+canonical(self.e);self.assertNotIn('class',result(1,b'',line+b'\n'+line,self.q))
 def test_granular_stable_predicates(self):
  stable_request(self.state,self.q,canonical(self.q))
  def reject(reason,fn):
   s=copy.deepcopy(self.state);q=copy.deepcopy(self.q);s,q=fn(s,q)
   with self.subTest(reason=reason),self.assertRaisesRegex(Hold,'^'+reason+'$'):stable_request(s,q,canonical(q))
  def st(s,q,k,v):s[k]=v;return s,q
  def req(s,q,k,v):q[k]=v;return s,q
  def proof(s,q,which,k,v):q[which][k]=v;return s,q
  def role(s,q,which,k,v):q[which]['roles']['website'][k]=v;return s,q
  reject('STATE_OBJECT_REQUIRED',lambda s,q:([],q))
  reject('STATE_ACTIVE_SLOT_INVALID',lambda s,q:st(s,q,'active','x'))
  reject('STATE_PENDING_PRESENT',lambda s,q:st(s,q,'pending',None))
  reject('STATE_HANDOFF_PRESENT',lambda s,q:st(s,q,'route_handoff',None))
  reject('STATE_SLOTS_INVALID',lambda s,q:st(s,q,'slots',[]))
  reject('STATE_ACTIVE_SLOT_MISSING',lambda s,q:st(s,q,'slots',{}))
  reject('STATE_REVISION_INVALID',lambda s,q:(dict(s,slots={'blue':{'sha':'bad'}}),q))
  reject('REQUEST_OBJECT_REQUIRED',lambda s,q:(s,[]))
  reject('REQUEST_FIELDS_INVALID',lambda s,q:req(s,q,'foreign',1))
  reject('REQUEST_SCHEMA_INVALID',lambda s,q:req(s,q,'schema','x'))
  reject('REQUEST_APP_INVALID',lambda s,q:req(s,q,'app','web'))
  reject('REQUEST_NONCE_INVALID',lambda s,q:req(s,q,'nonce','x'))
  reject('REQUEST_ROLLBACK_TYPE_INVALID',lambda s,q:req(s,q,'rollback',0))
  reject('REQUEST_ROLLBACK_PRESENT',lambda s,q:req(s,q,'rollback',True))
  reject('REQUEST_OLD_PROOF_INVALID',lambda s,q:req(s,q,'old',[]))
  reject('REQUEST_NEW_PROOF_INVALID',lambda s,q:req(s,q,'new',[]))
  reject('REQUEST_PROOF_FIELDS_INVALID',lambda s,q:proof(s,q,'old','foreign',1))
  reject('REQUEST_PROOF_SLOT_INVALID',lambda s,q:proof(s,q,'old','slot','x'))
  reject('REQUEST_PROOF_REVISION_INVALID',lambda s,q:proof(s,q,'old','revision','x'))
  reject('REQUEST_CARRIER_REF_INVALID',lambda s,q:proof(s,q,'old','carrier_ref','x'))
  reject('REQUEST_CARRIER_CONFIG_INVALID',lambda s,q:proof(s,q,'old','carrier_config','x'))
  reject('REQUEST_PAYLOAD_HASH_INVALID',lambda s,q:proof(s,q,'old','payload_sha256','x'))
  reject('REQUEST_ROLE_SET_INVALID',lambda s,q:proof(s,q,'old','roles',{}))
  reject('REQUEST_ROLE_FIELDS_INVALID',lambda s,q:role(s,q,'old','foreign',1))
  reject('REQUEST_ROLE_MANIFEST_INVALID',lambda s,q:role(s,q,'old','manifest','x'))
  reject('REQUEST_ROLE_CONFIG_INVALID',lambda s,q:role(s,q,'old','config','x'))
  reject('REQUEST_ROLE_CONTAINER_INVALID',lambda s,q:role(s,q,'old','container_id','x'))
  reject('REQUEST_ROLE_ALIAS_INVALID',lambda s,q:role(s,q,'old','config',q['old']['roles']['publisher']['config']))
  reject('REQUEST_NOT_STABLE_SLOT',lambda s,q:proof(s,q,'new','slot','green'))
  reject('REQUEST_NOT_STABLE_REVISION',lambda s,q:proof(s,q,'new','revision','d'*64))
  reject('REQUEST_NOT_STABLE_ROLES',lambda s,q:role(s,q,'new','config','sha256:'+'f'*64))
  reject('REQUEST_NOT_STABLE_CARRIER',lambda s,q:proof(s,q,'new','payload_sha256','f'*64))
  def stale_slot(s,q):q['old']['slot']=q['new']['slot']='green';return s,q
  def stale_revision(s,q):q['old']['revision']=q['new']['revision']='f'*64;return s,q
  reject('REQUEST_SELECTED_SLOT_MISMATCH',stale_slot)
  reject('REQUEST_SELECTED_REVISION_MISMATCH',stale_revision)
  def bad_manifest(s,q):s['slots']['blue']['images']=[];return s,q
  reject('STATE_ROLE_MANIFESTS_INVALID',bad_manifest)
  def stale_manifest(s,q):q['old']['roles']['website']['manifest']=q['new']['roles']['website']['manifest']='sha256:'+'f'*64;return s,q
  reject('REQUEST_SELECTED_ROLE_MANIFEST_MISMATCH',stale_manifest)
  with self.assertRaisesRegex(Hold,'REQUEST_CANONICAL_BYTES_MISMATCH'):stable_request(self.state,self.q,canonical(self.q)+b' ')
 def test_process(self):
  fd=os.open('/dev/null',os.O_RDONLY)
  try:
   rc,o,e=bounded([sys.executable,'-c','import sys;print("ok");print("safe",file=sys.stderr)'],ENV,fd,3);self.assertEqual((rc,o,e),(0,b'ok\n',b'safe\n'))
   with self.assertRaisesRegex(Hold,'CHILD_OUTPUT_LIMIT'):bounded([sys.executable,'-c','print("x"*70000)'],ENV,fd,3)
   with self.assertRaisesRegex(Hold,'CHILD_TIMEOUT'):bounded([sys.executable,'-c','import time;time.sleep(5)'],ENV,fd,0.05)
  finally:os.close(fd)
 def test_descendant_pipe_after_parent_exit(self):
  fd=os.open('/dev/null',os.O_RDONLY);real_popen=subprocess.Popen;real_killpg=os.killpg;children=[];killed=[]
  def spawn(*args,**kwargs):
   p=real_popen(*args,**kwargs);children.append(p);return p
  def kill(group,sig):
   killed.append((group,sig,children[-1].poll()));return real_killpg(group,sig)
  try:
   with M.patch(__name__+'.subprocess.Popen',side_effect=spawn),M.patch(__name__+'.os.killpg',side_effect=kill):
    begin=time.monotonic()
    with self.assertRaisesRegex(Hold,'CHILD_TIMEOUT'):bounded([sys.executable,'-c','import os,time; p=os.fork(); os._exit(0) if p else time.sleep(10)'],ENV,fd,0.3)
    self.assertLess(time.monotonic()-begin,3)
   self.assertEqual(len(children),1);self.assertEqual(killed,[(children[0].pid,signal.SIGKILL,0)])
  finally:os.close(fd)
 def test_custody_and_snapshot(self):
  with tempfile.TemporaryDirectory() as td,M.patch(__name__+'.UID',os.geteuid()),M.patch(__name__+'.GID',os.getegid()):
   p=Path(td);a=p/'app';a.mkdir(mode=0o700);e=p/'edge';e.mkdir(mode=0o700);child=e/'update.py';child.write_bytes(b'fixture');man=e/'source-manifest.json';man.write_bytes(b'manifest');st=a/'state.json';req=a/'route-handoff.json';lock=a/'update.lock';st.write_bytes(canonical(self.state));req.write_bytes(canonical(self.q));lock.write_bytes(b'');[x.chmod(0o600) for x in (child,man,st,req,lock)]
   with M.patch(__name__+'.APP',a),M.patch(__name__+'.CHILD',child),M.patch(__name__+'.MANIFEST',man),M.patch(__name__+'.CHILD_SHA',digest(b'fixture')),M.patch(__name__+'.MANIFEST_SHA',digest(b'manifest')):
    self.assertEqual(snapshot()[-1],self.q);before=req.read_bytes();state_before=st.read_bytes()
    st.write_bytes(b'{"active":1,"active":2}')
    with self.assertRaisesRegex(Hold,'STATE_JSON_INVALID'):snapshot()
    st.write_bytes(state_before);req.write_bytes(b'{"x":1,"x":2}')
    with self.assertRaisesRegex(Hold,'REQUEST_JSON_INVALID'):snapshot()
    req.write_bytes(before)
    req.chmod(0o644)
    with self.assertRaises(Hold):snapshot()
    req.chmod(0o600);req.unlink();req.symlink_to(st)
    with self.assertRaises(OSError):snapshot()
    req.unlink();req.write_bytes(before);req.chmod(0o600)
    fd=os.open(lock,os.O_RDONLY|os.O_NOFOLLOW);other=os.open(lock,os.O_RDONLY|os.O_NOFOLLOW)
    try:
     check_fd(lock,fd,0o600);fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
     with self.assertRaises(BlockingIOError):fcntl.flock(other,fcntl.LOCK_EX|fcntl.LOCK_NB)
    finally:os.close(other);os.close(fd)
    self.assertEqual(snapshot()[-1],self.q);self.assertEqual(req.read_bytes(),before)
if __name__=='__main__':unittest.main()
