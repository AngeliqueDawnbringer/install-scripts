"""Actual native fixture command renderer, no Docker locally."""
import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
import native_normal_lifecycle as V
import broker_mounts as B
from test_normal_plan import fixture,digest
class Tests(unittest.TestCase):
 def test_exact_native_fixture_mounts_match_synthetic_issuer_layout(self):
    with tempfile.TemporaryDirectory() as td,patch.object(B,'API_ROOT',td):
        root=Path(td);calls=[];actual={}
        for role in B.ROLES:(root/'blue'/role).mkdir(parents=True)
        (root/'decisions').mkdir()
        fake=SimpleNamespace(root=root,prefix='fixture',owned=set(),image=digest('a'))
        def call(*args,**kw):
            self.assertEqual(args[0],'create')
            calls.append(args);role=args[-1];rows=[]
            for i,arg in enumerate(args):
                if arg!='--mount':continue
                spec=dict(x.split('=',1) for x in args[i+1].split(','))
                rows.append(dict(Type='bind',Source=spec['src'],Destination=spec['dst'],RW=True))
            actual[role]=rows
            return format(len(calls),'064x').encode()+b'\n'
        def inspect(cid):return dict(Image=fake.image,Config=dict(Labels={'net.dawn.fixture':fake.prefix}),State={'Running':False})
        with patch.object(V,'call',side_effect=call),patch.object(V,'inspect',side_effect=inspect):
            proof=V.NativeJournal.create_generation(fake,'blue','a',1)
        self.assertEqual(set(proof['roles']),set(B.ROLES));self.assertEqual(len(fake.owned),7)
        B.verify_mount_rows(fixture()['snapshot'],'blue',actual)
        self.assertEqual([x['Destination'] for x in actual['issuer']],['/socket','/decisions'])
        self.assertEqual(len(calls),7)
        self.assertTrue(all('drone-vault' not in arg and 'drone-enroll' not in arg for call in calls for arg in call if arg!=V.SERVER))

 def test_exact_native_seed_exited_before_selected_singletons(self):
    from api_route_contract import JOBS
    roles={slot:{role:{'container_id':format(i+1+2*j,'064x')} for i,role in enumerate(JOBS)} for j,slot in enumerate(('blue','green'))}
    rows={v['container_id']:dict(Id=v['container_id'],Config={'Labels':{'net.dawn.fixture':'fixture'}},State=dict(Status='created',Running=False,Restarting=False,Pid=0)) for rr in roles.values() for v in rr.values()}
    fake=SimpleNamespace(selected='blue',read=lambda:{'previous':'green'},proofs={s:{'roles':rr} for s,rr in roles.items()},owned=set(rows),prefix='fixture')
    fake.require_exited_jobs=lambda proof:V.NativeJournal.require_exited_jobs(fake,proof)
    calls=[]
    def call(*args,**kw):
        cid=args[-1];calls.append(args)
        self.assertTrue(all(not rows[v['container_id']]['State']['Running'] for v in roles['blue'].values()))
        self.assertLessEqual(sum(int(x['State']['Running']) for x in rows.values()),1)
        rows[cid]['State']=dict(Status='running' if args[0]=='start' else 'exited',Running=args[0]=='start',Restarting=False,Pid=99 if args[0]=='start' else 0)
    with patch.object(V,'call',side_effect=call),patch.object(V,'inspect',side_effect=lambda cid:rows[cid]):
        V.NativeJournal.seed_exited_jobs(fake,'green')
        self.assertEqual(calls,[(verb,*extra,v['container_id']) for v in roles['green'].values() for verb,extra in [('start',()),('stop',('-t','1'))]])
        rows[roles['blue'][JOBS[0]]['container_id']]['State']['Running']=True
        with self.assertRaises(RuntimeError):V.NativeJournal.seed_exited_jobs(fake,'green')
        self.assertEqual(len(calls),4)
 def test_exact_native_nonexited_singleton_rejects_before_any_removal(self):
    from api_route_contract import JOBS
    proof={'slot':'green','roles':{role:{'container_id':format(i+1,'064x')} for i,role in enumerate(JOBS)}}
    rows={v['container_id']:dict(Id=v['container_id'],Config={'Labels':{'net.dawn.fixture':'fixture'}},State=dict(Status='exited',Running=False,Restarting=False,Pid=0)) for v in proof['roles'].values()}
    fake=SimpleNamespace(selected='blue',read=lambda:{'stage_intent':{'retained':proof}},owned=set(rows),prefix='fixture')
    fake.require_exited_jobs=lambda p:V.NativeJournal.require_exited_jobs(fake,p)
    with patch.object(V,'call') as command,patch.object(V,'inspect',side_effect=lambda cid:rows[cid]):
        for role in JOBS:
            state=rows[proof['roles'][role]['container_id']]['State']
            for status in ('created','dead','removing','unknown',None):
                state['Status']=status
                with self.assertRaises(RuntimeError):V.NativeJournal.remove_retained(fake,proof)
            state['Status']='exited'
        command.assert_not_called()
