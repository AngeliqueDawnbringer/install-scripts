import copy,os,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from test_normal_plan import fixture,digest
import normal_apply as A
import normal_plan as N
import first_target as F
import broker_mounts as B
class Tests(unittest.TestCase):
 def run_case(self,point=None):
    f=fixture();s=copy.deepcopy(f['state']);layout=N.normal_observation(f);calls=[]
    release=dict(order=[2,1],revision='c'*64,version='v2',api_config=digest('c'),broker_config=digest('d'))
    packet=dict(mode=N.NORMAL,schema='api-normal-stage-authority-v1',mount_plan_sha256=F.sha(layout),initial_state_sha256=F.sha(s),target=dict(release=release,profile={}))
    created={role:format(i+100,'064x') for i,role in enumerate(B.ROLES)}
    if point=='reuse':created[B.ROLES[0]]=next(iter(f['retained']['roles'].values()))['container_id']
    if point=='duplicate':created[B.ROLES[0]]=created[B.ROLES[1]]
    new=dict(slot='green',revision=release['revision'],carrier_ref='ghcr.io/angeliquedawnbringer/dawn-api-release@'+digest('c'),carrier_config=digest('c'),payload_sha256='c'*64,roles={r:dict(container_id=c,manifest=digest('e'),config=release['broker_config' if r=='broker' else 'api_config']) for r,c in created.items()})
    rows={r:dict(Id=c,Image=release['broker_config' if r=='broker' else 'api_config'],Mounts=f['retained_mounts'][r]) for r,c in created.items()}
    def cas(o,b,n):
        nonlocal s
        self.assertEqual(s,b);s=copy.deepcopy(n)
        if point=='cas-after-write' and 'stage_intent' not in s:raise RuntimeError('crash')
        if point=='post-cas-capacity' and 'stage_intent' not in s:rows['broker']['cap_bad']=True
    def request(old,new):
        if point=='request':raise RuntimeError('request')
        q=dict(schema='dawn-edge-route-request-v1',app='api',nonce='a'*64,old=old,new=new,rollback=point=='foreign-request')
        if point=='zero-nonce':q['nonce']='0'*64
        if point=='extra-field':q['extra']=True
        if point=='foreign-app':q['app']='web'
        return q
    def promote(o,q,order):
        nonlocal s
        self.assertTrue(s['hold']);calls.append('promote')
        if point=='promotion-before-pending':raise RuntimeError('promote')
        s.update(pending='green',route_handoff=q)
        if point=='promotion-after-pending':raise RuntimeError('pending')
        s.pop('pending');s.pop('route_handoff');s.update(active='green',hold=False)
        return copy.deepcopy(s)
    def finish(q):
        calls.append('finish')
        if point=='finish':raise RuntimeError('finish')
    def capacity(profile,role,row):
        calls.append('cap')
        return not row.get('cap_bad') and not (point=='final-capacity' and calls.count('cap')>2*len(B.ROLES))
    def docker(*a):
        self.assertEqual(a[:5],('ps','-a','--no-trunc','-q','--filter'))
        return b'foreign\n' if point=='retained-present' else b''
    oldrows={r:dict(Id=v['container_id'],Image=v['config'],Mounts=copy.deepcopy(f['active_mounts'][r]),State=dict(Running=False,Pid=0)) for r,v in f['active']['roles'].items()}
    for row in rows.values():row['State']=dict(Running=False,Pid=0)
    if point=='old-mount-drift':oldrows['broker']['Mounts']=[]
    def signed(proof,**kw):
        if proof['slot']=='blue':return {},copy.deepcopy(oldrows),(True,False) if point=='old-job-drift' else (True,True)
        return {},copy.deepcopy(rows),(False,False)
    o=SimpleNamespace(verify_normal_committed_source=lambda p:True,observe_normal_pair=lambda:copy.deepcopy(f),finish_request=finish)
    b=SimpleNamespace(verify_normal_release=lambda v:True,verify_normal_options=lambda *a:True,create_stopped=lambda *a:created,normal_created_rows=lambda *a:copy.deepcopy(rows),docker=docker,start_http=lambda *a:calls.append('start'),signed_proof=lambda *a:new,verify_normal_stage=lambda *a:True,request=request,a=SimpleNamespace(signed=signed,health=lambda p:calls.append("active-health") or (None if point!="active-health" else (_ for _ in ()).throw(RuntimeError("active unhealthy")))))
    c=SimpleNamespace(pre_stage=lambda o:copy.deepcopy(s),cas=cas,pair_fence=lambda o:dict(api='blue'),read=lambda o:copy.deepcopy(s),promote=promote)
    with patch.object(A,'READY',True),patch.object(A.R,'READY',True),patch.object(A,'request_absent',side_effect=RuntimeError('REQUEST_JOURNAL_PRESENT') if point=='old-journal' else None):
        if point:
            with self.assertRaises((RuntimeError,ValueError)):A.stage_and_promote(packet,o,b,c,capacity)
        else:
            self.assertEqual(A.stage_and_promote(packet,o,b,c,capacity)['active'],'green')
    return s,calls
 def test_success_and_capacity_repeated(self):
    s,c=self.run_case();self.assertEqual(s['order'],[2,1]);self.assertFalse(s['hold']);self.assertEqual(c.count('cap'),5*len(B.ROLES))
 def test_request_crash_keeps_exact_intent(self):
    for p in ('request','foreign-request','zero-nonce','extra-field','foreign-app','old-job-drift','old-mount-drift'):
      with self.subTest(p=p):
        s,c=self.run_case(p);self.assertEqual(s['order'],[1,1]);self.assertIn('stage_intent',s);self.assertNotIn('promote',c)
 def test_advanced_order_never_unheld_before_typed_route(self):
    for p in ('cas-after-write','promotion-before-pending'):
      with self.subTest(p=p):
        s,c=self.run_case(p);self.assertTrue(s['hold']);self.assertEqual(s['active'],'blue');self.assertEqual(s['order'],[2,1])
 def test_pending_and_committed_cleanup_failure_not_overwritten(self):
    s,_=self.run_case('promotion-after-pending');self.assertIn('route_handoff',s);self.assertEqual(s['pending'],'green');self.assertTrue(s['hold'])
    s,_=self.run_case('finish');self.assertEqual(s['active'],'green');self.assertFalse(s['hold'])
 def test_retained_absent_ids_and_final_capacity(self):
    for p in ('reuse','duplicate','retained-present','final-capacity'):
      with self.subTest(p=p):
        s,c=self.run_case(p);self.assertIn('stage_intent',s);self.assertEqual(s['order'],[1,1]);self.assertNotIn('promote',c)

 def test_active_anchor_unhealthy_never_intent_or_replacement(self):
    s,c=self.run_case("active-health");self.assertNotIn("stage_intent",s);self.assertEqual(c,["active-health"])
 def test_prior_journal_blocks_before_intent(self):
    s,c=self.run_case('old-journal');self.assertEqual(s['order'],[1,1]);self.assertNotIn('stage_intent',s);self.assertEqual(c,[])
 def test_actual_request_path_metadata_and_committed_cleanup(self):
    L=A.L
    with tempfile.TemporaryDirectory() as td:
      root=Path(td);request=root/'route-handoff.json';state=root/'state.json'
      q={'nonce':'a'*64};before={'active':'green','hold':False};state.write_bytes(L.raw(before));state.chmod(0o600)
      def local_parent(p):
        self.assertEqual(p,root);self.assertTrue(p.is_dir());self.assertFalse(p.is_symlink())
      # Disposable root explicitly substitutes only parent trust check;
      # actual path lookup, metadata/no-follow, existing finish and fsync run.
      with patch.object(L,'ROOT',root),patch.object(L,'REQUEST',request),patch.object(L,'STATE',state),patch.object(L,'dircheck',side_effect=local_parent):
        o=L.LocalOps((),lambda p:None,None)
        self.assertIsNone(A.request_absent(o))
        request.write_bytes(L.raw(q));request.chmod(0o600)
        with self.assertRaisesRegex(RuntimeError,'REQUEST_JOURNAL_PRESENT'):A.request_absent(o)
        self.assertEqual(request.read_bytes(),L.raw(q))
        with patch.object(L,'read',side_effect=lambda p: L.raw(before) if p==state else L.raw(q)):
          with patch.object(Path,'unlink',side_effect=OSError('before unlink')):
            with self.assertRaises(OSError):o.finish_request(q)
        self.assertTrue(request.exists())
        with self.assertRaises(RuntimeError):A.request_absent(o)
        with patch.object(L,'read',side_effect=lambda p: L.raw(before) if p==state else L.raw(q)):
          o.finish_request(q)
        self.assertIsNone(A.request_absent(o))
        request.symlink_to(root/'nonexistent')
        with self.assertRaises(RuntimeError):A.request_absent(o)
        self.assertTrue(request.is_symlink());request.unlink()
        request.mkdir()
        with self.assertRaises(RuntimeError):A.request_absent(o)
        request.rmdir();os.mkfifo(request)
        with self.assertRaises(RuntimeError):A.request_absent(o)
        request.unlink()

 def test_post_cas_capacity_drift_sticky_hold_no_promote(self):
    s,c=self.run_case('post-cas-capacity');self.assertEqual(s['order'],[2,1]);self.assertTrue(s['hold']);self.assertEqual(s['active'],'blue');self.assertNotIn('promote',c)
