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
