from pathlib import Path
_source=Path(__file__).with_name('techshift-edge62-route-status.py')
_saved=__name__
__name__='techshift_edge62_diagnostic_fixture'
exec(compile(_source.read_bytes(),str(_source),'exec'),globals())
__name__=_saved

import unittest,unittest.mock as M,tempfile
class T(unittest.TestCase):
 def setUp(self):
  self.q={'schema':'dawn-edge-route-request-v1','app':'techshift','nonce':'a'*64,'rollback':False,'old':{'slot':'blue','revision':'b'*64},'new':{'slot':'blue','revision':'b'*64}}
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
   p=Path(td);a=p/'app';a.mkdir(mode=0o700);e=p/'edge';e.mkdir(mode=0o700);child=e/'update.py';child.write_bytes(b'fixture');man=e/'source-manifest.json';man.write_bytes(b'manifest');st=a/'state.json';req=a/'route-handoff.json';lock=a/'update.lock';st.write_bytes(canonical({'active':'blue','slots':{'blue':{'sha':'b'*64}}}));req.write_bytes(canonical(self.q));lock.write_bytes(b'');[x.chmod(0o600) for x in (child,man,st,req,lock)]
   with M.patch(__name__+'.APP',a),M.patch(__name__+'.CHILD',child),M.patch(__name__+'.MANIFEST',man),M.patch(__name__+'.CHILD_SHA',digest(b'fixture')),M.patch(__name__+'.MANIFEST_SHA',digest(b'manifest')):
    self.assertEqual(snapshot()[-1],self.q);before=req.read_bytes()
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
