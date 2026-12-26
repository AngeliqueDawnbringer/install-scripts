import os,sys,runpy,tempfile,json,time
from pathlib import Path
from unittest.mock import patch,Mock
import web as w
with patch.object(w,'docker',return_value='') as docker:
 for cache in [None,'bad','sha256:'+'1'*64]:
    v={'cache':cache,'sha':'a'*40,'version':'2026.12.26-010.1'}
    tag=w.ROOT+'-cache@'+str(cache)
    docker.return_value=json.dumps([{'Id':'image','RepoDigests':[tag],'Config':{'Labels':{'org.opencontainers.image.revision':v['sha']}}}])
    try: result=w.signed_cache(v,(True,1,2,3))
    except RuntimeError:assert cache in (None,'bad')
    else:assert result==(True,1,2,'image') and cache.startswith('sha256:')
print('Cache digest validation passed')
sys.argv=['roll.py','jeanie']
g=runpy.run_path('roll.py')['tick'].__globals__
with tempfile.TemporaryDirectory() as td:
 d=Path(td)
 s={'active':'green','previous':'blue','versions':{'blue':'v1','green':'v2'},'ids':{'blue':['a'],'green':['b']}}
 orig='dawnbringer-jeanie-web-1'
 def inspect(n):
    if n=='cid':return {'Name':'/'+orig,'Config':{'Labels':{'com.docker.compose.project':'dawnbringer-jeanie','com.docker.compose.service':'web'}},'State':{'Running':True},'Id':'cid'}
    return {'Config':{'Labels':{'net.dawn.slot':n.removeprefix('dawn-')}},'State':{'Health':{'Status':'healthy'}}}
 g.update(state=s,STATE=d/'state',inspect=inspect,active=lambda n:n=='dawn-production@jeanie.timer',files=lambda:[],wait=Mock(),plan=Mock(),originals=lambda:{orig:'cid'},run=lambda *args:'127.0.0.1:18181',docker=Mock())
 try:g['retire']()
 except RuntimeError:pass
 else:raise AssertionError
 g['docker'].assert_not_called()
 g['run']=Mock(side_effect=['good','127.0.0.1:18181'])
 try:g['retire']()
 except RuntimeError:pass
 else:raise AssertionError
 assert [a.args[0] for a in g['docker'].call_args_list]==['stop','start']
 g['run']=Mock(return_value='good')
 g['retire']()
 assert s['retired']
print('Old-port refusal, rollback after stop and exact removal passed')
