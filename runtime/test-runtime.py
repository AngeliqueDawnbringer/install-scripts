import runtime as m, tempfile,json
from unittest.mock import patch,Mock
from pathlib import Path
for role in m.roles:
    for fail in (True,False):
        with tempfile.TemporaryDirectory() as t:
            name='dawn-'+role
            image='sha256:'+'1'*64
            d='sha256:'+'2'*64
            v=dict(runtimes={role:d},images=[d,d],version='2026.12.26-010.1')
            states={'old':dict(Name='/'+name,Id='old',Image='original',State={'Running':True},Config={'User':'32001:33'})}
            def inspect(n):
                if n in states:return states[n]
                return next(x for x in states.values() if x['Name']=='/'+n)
            def docker(op,*a):
                if op=='create':
                    states['new']=dict(Name='/'+name+'-next',Id='new',Image=image,Config={'Labels':{'net.dawn.runtime':role}},State={'Running':False})
                    return 'new'
                if op=='rename':states[a[0]]['Name']='/'+a[1]
                if op in ('stop','start'):states[a[0]]['State']['Running']=op=='start'
                if op=='rm':del states[a[0]]
                assert sum(x['State']['Running'] for x in states.values())<=1
            def deny(r,c):
                if fail and c=='new':raise RuntimeError('test')
            with patch.multiple(m,D=Path(t),inspect=inspect,docker=docker,deny=deny),patch.object(m,"spec",lambda *a:([],[])),patch.object(m.time,'sleep'):
                try:m.update(role,v,image)
                except RuntimeError as err:assert fail and 'quarantined' in str(err)
                else:assert not fail
                assert inspect(name)['Id']==('old' if fail else 'new')
                assert inspect(name)['State']['Running']
                tx=json.loads((Path(t)/(role+'-runtime.json')).read_bytes())
                assert tx['active']==inspect(name)['Id']
                if fail: assert tx['rejected']==image
                v['runtimes']={}
                try:m.update(role,v,image)
                except RuntimeError as err:assert 'signed runtime' in str(err)
                else:raise AssertionError
print('Both runtime promotion, rejection, denial failure and single-instance tests passed')
for role in m.roles:
    admin=role=='github-admin'
    paths=({'/issuer':'github-issuer/code','/run/secrets/github-admin-proxy':'github-issuer/admin-proof','/var/lib/dawn-github-issuer':'github-issuer/private'} if admin else {'/dawn-extension':'drone-standby/code','/orders':'drone-standby/orders','/vault-master':'drone-standby/master','/proxy-token':'proxy/broker','/issued':'issued','/decisions':'decisions'})
    paths['/socket']='sockets/'+role
    args=('--workers 1 --threads 2 --timeout 60 --umask 7 --bind unix:/socket/http.sock --error-logfile /dev/null github_onboarding_wsgi:application' if admin else '--workers 2 --umask 7 --bind unix:/socket/http.sock standby:application').split()
    c=dict(Name='/dawn-'+role,Config=dict(User='32007:33' if admin else '32001:33',Cmd=args,Entrypoint=['gunicorn'],WorkingDir='/issuer' if admin else '/dawn-extension'),HostConfig=dict(NetworkMode='bridge' if admin else 'none',ReadonlyRootfs=True,CapDrop=['ALL'],SecurityOpt=['no-new-privileges'],RestartPolicy={'Name':'unless-stopped'},PidsLimit=64,Memory=134217728),Mounts=[dict(Source=str(m.A/v),Destination=k,RW=k in ('/orders','/socket','/var/lib/dawn-github-issuer'),Type='bind') for k,v in paths.items()])
    hashval='77cacb18c8941b5e4b12f6f4535f16990d2f6184f84d6480e1cde5e8aee1f90c' if admin else 'a1f5e78311cf3f343f8f780ae8f35904701a736805040e3f8e780e1e977e5ca4'
    with patch.object(Path,'resolve',lambda p,strict:p),patch.object(Path,'read_bytes',return_value=b''),patch.object(m.hashlib,'sha256') as h:
        h.return_value.hexdigest.return_value=hashval
        assert m.spec(role,c)[1]==args
        c['Mounts'][0]['RW']=True
        try:m.spec(role,c)
        except RuntimeError:pass
        else:raise AssertionError
print('Mount contracts passed')
