import sys,pathlib
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"recovery"))
from unittest.mock import patch,Mock
from pathlib import Path
import tempfile,json
import repair as h
def exercise(fail):
    with tempfile.TemporaryDirectory() as t:
        root=Path(t)
        state={'active':'blue','versions':{'blue':'a'*40},'order':[1,1]}
        manifest=dict(sha='a'*40,run=1,attempt=1,version='2026.12.26-021.1',names=['dawn-web','dawn-web-publisher','dawn-web-network'],images=['a','b','c'])
        old='sha256:'+'1'*64
        new='sha256:'+'2'*64
        secrets=['web_writer','publish_token']
        imports=['/import/static','/import/images']
        cfg=Path('/opt/dawn-web/source/stack/compose.yaml')
        spec=dict(read_only=True,networks=['data'],cap_drop=['ALL'],secrets=[dict(source=x) for x in secrets],volumes=[dict(type='bind',source=x,target=x,read_only=True) for x in imports]+[dict(source='epoch',target='/var/lib/dawn-cache',type='volume')])
        model=dict(services=dict(publisher=spec),volumes=dict(epoch=dict(name='dawn-web_epoch')),secrets={x:dict(file='/run/secrets/'+x) for x in secrets})
        c=dict(Name='/dawn-web-publisher-1',Id='current',Image=old,HostConfig=dict(ReadonlyRootfs=True,PortBindings={},CapDrop=['ALL']),NetworkSettings=dict(Networks={'dawn-web_data':{}}),Config=dict(Labels={'com.docker.compose.project.config_files':str(cfg)}),State=dict(Health=dict(Status='healthy')),Mounts=[dict(Source=x,Destination=x) for x in imports+['/run/secrets/'+x for x in secrets]]+[dict(Name='dawn-web_epoch',Source='vol',Destination='/var/lib/dawn-cache')])
        w=dict(guard=Mock(),verify_live_build=Mock(),release=lambda:manifest,container=lambda k:dict(c),ROOT='example')
        tags={}
        def docker(*a,**kw):
            if a[:2]==('image','inspect'):
                if '-f' in a:return tags[a[-1]]
                return json.dumps([dict(Id=new,RepoDigests=['example-publisher@b'],Config=dict(Labels={'org.opencontainers.image.revision':manifest['sha']}))])
            if a[0]=='tag':tags[a[2]]=a[1]
            if 'config' in a:return json.dumps(model)
            if 'up' in a:
                c['Image']=tags[json.loads((root/'publisher-override.json').read_text())['services']['publisher']['image']]
                c['Config']['Labels']['com.docker.compose.project.config_files']=str(cfg)+','+str(root/'publisher-override.json')
            if a[0]=='exec':
                if a[2]=='curl':return '401'
                return '500' if fail and c['Image']==new else '200'
        with patch.multiple(h,base=root,webdir=root,lock=Mock(),module=lambda *a:w,docker=docker,read=lambda p:json.dumps(state).encode() if p.name=='state.json' else b'' if p==cfg else p.read_bytes()):
            try:h.publisher()
            except RuntimeError as err:assert fail and 'authenticated' in str(err)
            else:assert not fail
            assert c['Image']==(old if fail else new)
            receipt=json.loads((root/'publisher.json').read_text())
            assert receipt['active']==c['Image']
            if fail:assert receipt['failed']==new
            else:h.publisher()
for fail in (True,False):exercise(fail)
print('Publisher promotion, repeat and rollback passed')
