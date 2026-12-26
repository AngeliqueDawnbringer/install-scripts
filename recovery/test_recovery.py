from unittest.mock import patch,Mock
from pathlib import Path
import tempfile,json,datetime
import pg,repair
def refuses(f):
    try:f()
    except RuntimeError:return
    raise AssertionError('unsafe condition allowed')
for month,utc in ((1,2),(7,1)):
    day=datetime.datetime(2027,month,17,utc,tzinfo=datetime.timezone.utc)
    assert pg.window(day) and not pg.window(day-datetime.timedelta(seconds=1)) and not pg.window(day+datetime.timedelta(minutes=40))
assert pg.eligible(170001,190000) and pg.eligible(170001,170002)
assert not pg.eligible(190001,190000) and not pg.eligible(190000,200000)
with patch.object(pg,'docker') as d:
    refuses(lambda:pg.recover({'phase':'opening'}))
    d.assert_not_called()
with patch.object(repair,'read',return_value=b'{"services":{"publisher":{"image":"expected"}}}'):
    key='com.docker.compose.project.config_files'
    p='/opt/dawn-web/source/stack/compose.yaml'
    assert repair.project({key:p+','+str(repair.base/'publisher-override.json')})==Path(p)
    refuses(lambda:repair.project({key:p+',/tmp/override'}))
    refuses(lambda:repair.project({key:'/opt/dawn-web/../../tmp/compose.yaml'}))
with tempfile.TemporaryDirectory() as t:
    def docker(*a):
        if a[0]=='ps':return '1\n2' if '--filter' in a else '2'
        if a[0]=='image':return '[{"Config":{"Labels":null}}]'
        if a[-1]=='1':raise repair.sp.CalledProcessError(1,'inspect')
        return json.dumps([dict(Name='/dawn-live',Image='sha256:'+'1'*64,Id='2',State={'Status':'running'},Config={'Image':'demo'})])
    with patch.object(repair,'base',Path(t)),patch.object(repair,'docker',docker),patch.object(repair,'lock'),patch.object(repair,'package_list',return_value=[]):
        repair.inventory()
        assert json.loads((Path(t)/'images.json').read_text())['images'][0]['name']=='dawn-live'
print('Window, downgrade, exposure, override and container race checks passed')
