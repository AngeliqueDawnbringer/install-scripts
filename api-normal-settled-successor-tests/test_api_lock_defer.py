import ast,contextlib,sys,types,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).parent
def extract(file,names,ns):
 tree=ast.parse((ROOT/file).read_text());exec(compile(ast.Module(body=[x for x in tree.body if getattr(x,'name','') in names],type_ignores=[]),file,'exec'),ns)
class Tests(unittest.TestCase):
 def setUp(self):
    self.clock=0;self.tries=0;self.active=0
    def sleep(n):self.assertEqual(self.active,0);self.clock+=n
    class N:
        def need(_,ok,reason):
            if not ok:raise RuntimeError('API_NORMAL_PLAN_'+reason)
    self.n=dict(contextlib=contextlib,N=N(),time=types.SimpleNamespace(monotonic=lambda:self.clock,sleep=sleep))
    extract('normal_receive.py',{'AppFlockBusy','AppFlockBudgetExpired','normal_app_locks'},self.n)
    @contextlib.contextmanager
    def attempt(*a):
        self.tries+=1;self.active+=1
        try:raise self.n['AppFlockBusy']('APP_FLOCK_BUSY')
        finally:self.active-=1
        yield
    self.n['normal_one_lock_attempt']=attempt
    self.r=dict(sys=sys);extract('normal-roll.py',{'ordinary_busy_defer'},self.r)
 def test_typed_budget_exact_and_old_mode(self):
    for enabled in (False,True):
        self.clock=0;self.tries=0
        cls=self.n['AppFlockBudgetExpired'] if enabled else RuntimeError
        with self.assertRaises(cls) as e:
            with self.n['normal_app_locks'](types.SimpleNamespace(LOCKS=('a','b','c','d')),report_busy=lambda *_:None,defer_busy_timeout=enabled):self.fail('body entered')
        self.assertIs(type(e.exception),cls);self.assertEqual(self.clock,300);self.assertEqual(self.active,0)
 def test_only_ordinary_pre_mutation(self):
    with patch.dict(sys.modules,normal_receive=types.SimpleNamespace(AppFlockBudgetExpired=self.n['AppFlockBudgetExpired'])):
        f=self.r['ordinary_busy_defer'];e=self.n['AppFlockBudgetExpired']('APP_FLOCK_BUSY_TIMEOUT')
        for args,phase,mutation,error,want in [(('api',),'APP_LOCKS',False,e,True),(('api','--debug'),'APP_LOCKS',False,e,False),(('api',),'RECOVERY',False,e,False),(('api',),'APP_LOCKS',True,e,False),(('api',),'APP_LOCKS',False,RuntimeError('APP_FLOCK_BUSY_TIMEOUT'),False)]:
            self.assertIs(f(args,types.SimpleNamespace(phase=phase,mutation_possible=mutation),error),want)
if __name__=='__main__':unittest.main()
