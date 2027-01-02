"""Actual runtime stage logger/dispatch, bounded silent timeout and safe failure."""
import contextlib,fcntl,importlib.util,io,json,os,stat,subprocess,sys,tempfile,time,types,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]/'candidate'
spec=importlib.util.spec_from_file_location('fixture_new_roll',ROOT/'normal-roll.py');M=importlib.util.module_from_spec(spec);spec.loader.exec_module(M)
class Tests(unittest.TestCase):
 def test_silent_real_timeout_typed_no_raw_command_or_output(self):
    lines=[];p=M.Progress('debug',writer=lines.append,heartbeat_seconds=.01);p.note('VERIFY_INACTIVE_HEALTH')
    with self.assertRaises(subprocess.TimeoutExpired) as ctx:
     p.runner([sys.executable,'-I','-B','-c',"import time; print('PRIVATE-OUTPUT-NEVER-LOG'); time.sleep(2)"],capture_output=True,timeout=.08)
    result=p.failure(ctx.exception)
    self.assertIn('reason=SUBPROCESS_TIMEOUT',result);self.assertIn('stage=VERIFY_INACTIVE_HEALTH',result)
    self.assertTrue(any('command still running' in x for x in lines));self.assertTrue(any('command_finished' in x for x in lines));self.assertNotIn('PRIVATE-OUTPUT',str(lines)+result);self.assertNotIn('time.sleep',str(lines)+result)
 def test_typed_default_and_modes(self):
    for mode in ('normal','verbose','debug'):
     lines=[];p=M.Progress(mode,writer=lines.append);p.note('APP_LOCKS');p.busy(10,300);p.note('PERSIST_STAGE_INTENT');p.note('CREATE_INACTIVE_ROLE','broker')
     result=p.failure(RuntimeError('API_NORMAL_PLAN_APP_LOCK_FENCE'))
     self.assertIn('reason=APP_LOCK_FENCE',result);self.assertIn('intent or typed recovery may be required',result)
     self.assertTrue(any('role=broker' in x for x in lines));self.assertTrue(any('retry_in_seconds=10' in x for x in lines))
     self.assertEqual(any('PROGRESS' in x for x in lines),mode!='normal');self.assertEqual(any(x.startswith('DEBUG') for x in lines),mode=='debug')
     p.note('CREATE_INACTIVE_ROLE','PRIVATE-ROLE');self.assertNotIn('PRIVATE-ROLE',str(lines))
 def test_actual_entrypoint_only_json_stdout_and_safe_failure(self):
    for mode in ('api','--verbose','--debug'):
     args=['api'] if mode=='api' else ['api',mode]
     def execute(p):p.note('BOOTSTRAP');p.note('NO_CHANGE');return {'outcome':'NO_CHANGE_EXACT_PINNED_TARGET','active':'blue'}
     with patch.object(M.sys,'argv',['roll.py',*args]),patch.object(M.os,'geteuid',return_value=0),patch.object(M.os,'umask'),patch.object(M.os,'environ',{}),patch.object(M,'execute',side_effect=execute),contextlib.redirect_stdout(io.StringIO()) as out,contextlib.redirect_stderr(io.StringIO()) as err:M.main()
     self.assertEqual(json.loads(out.getvalue()),{'outcome':'NO_CHANGE_EXACT_PINNED_TARGET','active':'blue'});self.assertIn('NO_CHANGE',err.getvalue())
    def fail(p):p.note('ROUTE_HANDOFF');raise RuntimeError('PRIVATE-RAW-SECRET')
    with patch.object(M.sys,'argv',['roll.py','api','--debug']),patch.object(M.os,'geteuid',return_value=0),patch.object(M.os,'umask'),patch.object(M.os,'environ',{}),patch.object(M,'execute',side_effect=fail),contextlib.redirect_stdout(io.StringIO()) as out,contextlib.redirect_stderr(io.StringIO()) as err,self.assertRaisesRegex(SystemExit,'stage=ROUTE_HANDOFF; reason=PROOF_OR_OPERATION_HELD') as ctx:M.main()
    self.assertEqual(out.getvalue(),'');self.assertNotIn('PRIVATE',err.getvalue()+str(ctx.exception))
 def test_actual_execute_with_bounded_lock_and_typed_stage(self):
    from test_normal_lifecycle import Journal,Builder,fixture_effects
    import normal_stage_recovery as J
    from test_normal_plan import digest
    import normal_receive as W,normal_target as T,normal_runtime as U,normal_builder as B,normal_authority as A,normal_apply as Q,controller as C, runtime_adapter as L
    class View:
     def __init__(self,x):
      for n in ('st_dev','st_ino','st_mode','st_nlink','st_size','st_mtime_ns','st_ctime_ns'):setattr(self,n,getattr(x,n))
      self.st_uid=self.st_gid=0
    class Leaf:
     def __init__(self,p):self.p=p
     def __str__(self):return str(self.p)
     def __fspath__(self):return str(self.p)
     @property
     def parent(self):return self.p.parent
     def lstat(self):return View(self.p.lstat())
    for fail in (None,'before-commit'):
     with tempfile.TemporaryDirectory() as td:
      root=Path(td);ops=Journal(root);ops.verify_normal_committed_source=lambda p=None:True
      lockdir=root/'locks';lockdir.mkdir();paths=tuple(Leaf(lockdir/str(i)) for i in range(4))
      for leaf in paths:leaf.p.touch(mode=0o600)
      holder=os.open(paths[2],os.O_RDWR);fcntl.flock(holder,fcntl.LOCK_EX|fcntl.LOCK_NB);ticks=[0];sleeps=[]
      def sleep(x):
       self.assertEqual(x,10)
       for leaf in paths[:2]:
        with os.fdopen(os.open(leaf,os.O_RDWR),'rb') as fd:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
       fcntl.flock(holder,fcntl.LOCK_UN);ticks[0]+=x;sleeps.append(x)
      adapter=types.SimpleNamespace(LOCKS=paths,stat=stat,fcntl=fcntl,need=lambda x:None if x else (_ for _ in ()).throw(RuntimeError('fixture custody')),dircheck=lambda p:self.assertEqual(p,lockdir),os=types.SimpleNamespace(open=os.open,close=os.close,fstat=lambda fd:View(os.fstat(fd)),listxattr=os.listxattr,O_RDWR=os.O_RDWR,O_NOFOLLOW=os.O_NOFOLLOW,O_NONBLOCK=os.O_NONBLOCK))
      target=dict(release=dict(order=[2,1],revision='c'*64,version='v2',api_config=digest('c'),broker_config=digest('c')),profile={})
      builder=Builder(ops,target);ops.fail=fail;lines=[];progress=M.Progress('debug',writer=lines.append)
      loaded=(None,None,adapter,None,None,None,{'normal-target-receipt.json':b'fixture'},lambda:None)
      try:
       with patch.object(M,'load_all',return_value=loaded),patch.object(A,'build_authority',return_value=types.SimpleNamespace(inspect=lambda *_:None)),patch.object(U,'NormalOps',return_value=ops),patch.object(B,'NormalBuilder',return_value=builder),patch.object(T,'resolve',return_value=target),patch.object(W,'time',types.SimpleNamespace(monotonic=lambda:ticks[0],sleep=sleep)),patch.object(L,'ROOT',root),patch.object(L,'STATE',root/'state.json'),patch.object(L,'REQUEST',root/'route-handoff.json'),patch.object(L,'read',side_effect=lambda p,*a:Path(p).read_bytes()),patch.object(L,'dircheck',side_effect=lambda p:None),patch.object(C,'REQUEST',str(root/'route-handoff.json')),patch('capacity_profile.verify_created',return_value=True),patch.object(J,'READY',True),patch.object(J,'converge',side_effect=lambda o,r,progress:fixture_effects(o,builder,dict(target=target,mount_plan_sha256=__import__('first_target').sha(__import__('normal_plan').normal_mounts(o.model['snapshot']))),progress)):
        if fail is None:
         result=M.execute(progress);self.assertEqual(result['outcome'],'NORMAL_UPDATE_COMPLETE');self.assertEqual(ops.read()['active'],'green')
        else:
         with self.assertRaises(RuntimeError) as ctx:M.execute(progress)
         self.assertIn('intent or typed recovery may be required',progress.failure(ctx.exception));self.assertIn('route_handoff',ops.read());self.assertEqual(ops.read()['active'],'blue')
       self.assertEqual(sleeps,[10]);self.assertTrue(any('APP_FLOCK_BUSY' in x for x in lines));self.assertTrue(any('STAGE_INTENT' in x for x in lines));self.assertTrue(any('ROUTE_HANDOFF' in x for x in lines))
      finally:os.close(holder)
 def test_resumed_effect_failure_and_terminal_after_return(self):
    lines=[];p=M.Progress('normal',writer=lines.append);p.note('CREATE_INACTIVE_ROLE','broker')
    self.assertIn('intent or typed recovery may be required',p.failure(RuntimeError('failure')))
    def failure(progress):
     progress.note('FINAL_PROOF');raise RuntimeError('API_NORMAL_PLAN_APP_LOCK_FENCE')
    with patch.object(M.sys,'argv',['roll.py','api']),patch.object(M.os,'geteuid',return_value=0),patch.object(M.os,'umask'),patch.object(M.os,'environ',{}),patch.object(M,'execute',side_effect=failure),contextlib.redirect_stdout(io.StringIO()) as out,contextlib.redirect_stderr(io.StringIO()) as err,self.assertRaisesRegex(SystemExit,'APP_LOCK_FENCE'):M.main()
    self.assertNotIn('STAGE COMPLETE',err.getvalue());self.assertEqual(out.getvalue(),'')
 def test_invalid_args_no_host_before_dispatch(self):
    for args in ([],['api','--unknown'],['api','--debug','--verbose']):
     with patch.object(M.sys,'argv',['roll.py',*args]),patch.object(M.os,'geteuid',side_effect=AssertionError('host')),patch.object(M,'execute',side_effect=AssertionError('execute')),self.assertRaisesRegex(SystemExit,'INVALID_FLAGS'):M.main()
if __name__=='__main__':unittest.main()
