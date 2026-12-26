"""Disposable CI machine only. Exercise a real isolated PG17 -> PG19 upgrade."""
import os,sys
assert os.environ.get('GITHUB_ACTIONS')=='true' and os.getuid()==0
import pg,json,subprocess,secrets
from pathlib import Path
assert not pg.docker('ps','-aq')
pg.D=Path('/var/lib/dawn-rollout')
pg.D.mkdir(mode=0o700)
pg.window=lambda t:True
clock=pg.now
pg.now=lambda:clock().replace(hour=3,minute=5)
for r in ['web','api']:
    api=r=='api'
    d=Path('/opt/dawn-'+r)
    d.mkdir()
    secret='/pg-admin' if api else '/run/secrets/admin'
    (d/'key').write_text(secrets.token_hex(24))
    cfg=dict(name='dawn-api-db' if api else 'dawn-web',services={'db-'+r:dict(image='postgres:17-bookworm',environment=dict(POSTGRES_DB='dawnbringer_'+r,POSTGRES_PASSWORD_FILE=secret,POSTGRES_INITDB_ARGS='--auth-host=scram-sha-256'+(' --auth-local=scram-sha-256' if api else '')),volumes=['db:/var/lib/postgresql/data',str(d)+'/key:'+secret+':ro'],healthcheck=dict(test=['CMD-SHELL','test "$$(cat /proc/1/comm)" = postgres && pg_isready -U postgres'],interval='2s',retries=12))},volumes={'db':{}})
    if api:cfg['services']['db-api'].update(network_mode='none',command=['postgres','-c','listen_addresses='])
    else:
        cfg['services']['db-web'].update(networks=['data'])
        cfg['networks']={'data':{'internal':True}}
    service=cfg['services']['db-'+r]
    if api:
        (d/'socket').mkdir()
        service['volumes'].append(str(d)+'/socket:/var/run/postgresql')
        service['healthcheck']['test'][1]='test "$$(cat /proc/1/comm)" = postgres && PGPASSWORD=$$(cat /pg-admin) psql -U postgres -d dawnbringer_api -Atqc "select 1"'
    else:
        cfg['secrets']={'admin':{'file':str(d/'key')}}
        service['secrets']=['admin']
        service['volumes'].pop()
        service['healthcheck']['test'][1]='pg_isready -h 127.0.0.1 -U postgres -d dawnbringer_web'
    p=d/'compose.json'
    pg.save(p,cfg)
    os.chown(p,0,0)
    p.chmod(0o600)
    print(p,p.stat().st_uid,oct(p.stat().st_mode),flush=True)
    pg.docker('compose','-f',str(p),'up','-d','--wait',timeout=200)
    n,c=pg.live(r)
    q='create schema api; create table api.jobs(id int); create table api.workers(id int); create table api.reports(id int);' if api else """create schema web; create role web_reader; grant usage on schema web to web_reader; create function web.read_content(text,text) returns jsonb language sql as $$select '{"headline":"ok"}'::jsonb$$;"""
    pg.sql(r,n,q+'create table public.t(i int); insert into t values(101)')
    pg.sql(r,n,'create role fixture_owner; create role fixture_writer; create role fixture_reader; create schema fixture authorization fixture_owner; set role fixture_owner; alter default privileges revoke execute on functions from public; create table fixture.content(id integer primary key, title text); create view fixture.latest as select * from fixture.content; grant usage on schema fixture to fixture_writer,fixture_reader; grant select on fixture.content to fixture_writer with grant option; grant select(title) on fixture.content to fixture_reader; reset role')
    import copy
    baseline=pg.snapshot(r,n)
    for k in ('object_acl','column_acl','schema_acl'):
        changed=copy.deepcopy(baseline)
        assert changed[k]
        changed[k]=changed[k][1:]
        try:pg.validate(baseline,changed,'__unused')
        except RuntimeError as err:assert k in str(err)
        else:raise AssertionError('ACL drift was accepted')
    real=pg.restore
    def fail(*args):
        if args[-1]:raise RuntimeError('injected final restore failure')
        return real(*args)
    pg.restore=fail
    try:pg.release(r,True)
    except RuntimeError as err:assert 'Original restarted' in str(err),str(err)
    else:raise AssertionError('Expected injected failure')
    pg.restore=real
    assert pg.inspect(n)['Id']==c['Id'] and pg.sql(r,n,'select i from t')=='101'
    print(r,'rollback PASS',flush=True)
    try:assert pg.release(r,True)
    except Exception:
        print(pg.inspect(n)['State'].get('Health',{}).get('Log',[])[-1:])
        print(pg.inspect(n)['Config']['Healthcheck'])
        raise
    assert pg.sql(r,n,'select i from t')=='101'
    assert pg.sql(r,n,'show server_version_num').startswith('19')
    assert not pg.release(r,True)
    print(r,'PASS')
