"""Disposable Docker tests, only for a GitHub-hosted CI runner."""
import os
import hashlib
from pathlib import Path
import tempfile
import sys
import time
import patch as p

def failed_server_switch(root,cfg,prior,k):
    """A healthy image can fail its application contract after Compose starts it."""
    from unittest.mock import patch
    group='api' if k=='api' else 'web'
    reason={'api':'Broker authorization failed','publisher':'Publisher authorization failed',
            'website':'Empty article feed'}[k]
    tag='dawn-fixture-'+k+':unavailable'
    dockerfile=f"""FROM dawn-patch-{k}:tested
ENV DAWN_FIXTURE_UNAVAILABLE=1
"""
    p.docker('build','--pull=false','--network=none','-t',tag,'-',body=dockerfile)
    candidate=p.docker('image','inspect','--format','{{.Id}}',tag)
    assert candidate not in prior.values()
    p.smoke(candidate,k,cfg)
    assert p.current(group,cfg)==prior
    # Change just one runtime. Leave Compose, health checks, retries,
    # image tagging, journal writes and the entire recovery path intact.
    def chosen(kind,image,config):
        assert config==cfg
        return candidate if k==kind else image
    with patch.object(p,'build',side_effect=chosen):
        try:
            p.patch(group,cfg,True)
        except RuntimeError as err:
            assert str(err)==reason,str(err)
        else:
            raise AssertionError('Unhealthy fixture passed application checks')
    assert not (root/(group+'.pending')).exists()
    assert not (root/(group+'.last')).exists()
    assert p.current(group,cfg)==prior
    previous=p.docker('image','inspect','--format','{{.Id}}','dawn-patch-'+k+':previous')
    assert previous==prior['public' if k=='api' else k]
    p.health(group,cfg)
    print('Rejected',k,reason,'and verified original images and health')

def api_switch(root,cfg,old):
    # No live socket directory. Remap only the host side of the loopback probes.
    import json
    from unittest.mock import patch
    sockets=root/'sockets'
    fixture=root/'fixture.py'
    fixture.write_text("""import http.server,os,socketserver,sys,time
if sys.argv[1]=='observer':
    time.sleep(600)
    sys.exit(0)
class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self,*args):pass  # Unix peers have no TCP address
    def do_GET(self):
        assert sys.argv[1]=='public'
        data={'/health':b'{"status":"ok"}','/v1/basic/amp/status':b'{"items":[{"online":1}]}'}
        self.send_response(200 if self.path in data else 404)
        self.end_headers()
        self.wfile.write(data.get(self.path,b''))
    def do_POST(self):
        assert sys.argv[1]=='broker' and self.path=='/exchange'
        self.send_response(503 if os.getenv('DAWN_FIXTURE_UNAVAILABLE') else 403)
        self.end_headers()
path='/socket/http.sock'
if os.path.exists(path):os.unlink(path)
socketserver.UnixStreamServer(path,Handler).serve_forever()
""")
    fixture.chmod(0o644)
    services={}
    p.ROOT=root
    for name in p.GROUPS['api']:
        folder=sockets/name
        folder.mkdir(parents=True)
        folder.chmod(0o700)
        services[name]={'image':'dawn-api-local:${DAWN_REV:?}','network_mode':'none','read_only':True,
            'command':['python3','-B','/test.py',name],'user':f'{os.getuid()}:{os.getgid()}',
            'volumes':[str(folder)+':/socket',str(fixture)+':/test.py:ro']}
    cfg.write_text(json.dumps({'services':services}))
    candidate=p.docker('image','inspect','--format','{{.Id}}','dawn-patch-api:tested')
    assert old!=candidate
    p.docker('tag',old,'dawn-api-local:dev-blue')
    os.environ['DAWN_REV']='dev-blue'
    def paths(name):
        assert name=='/var/lib/dawn-api/sockets'
        return sockets
    prior=dict.fromkeys(services,old)
    updated=dict.fromkeys(services,candidate)
    try:
        p.dc('api',cfg,'up','-d','--pull','never')
        with patch.object(p,'Path',side_effect=paths):
            for _ in range(50):
                if all((sockets/name/'http.sock').is_socket() for name in ('public','broker')):break
                time.sleep(.2)
            else:
                print(p.dc('api',cfg,'logs','--tail','10'))
                raise RuntimeError('Fixture sockets unavailable')
            p.health('api',cfg)
            import monitor
            expected=[hashlib.sha256(data).hexdigest() for data in (
                b'application=lambda: True\n',b'worker_api=lambda: True\n',b'',b'import psycopg\n')]
            assert 'observer files match' in monitor.api_runtime(expected)
            assert p.current('api',cfg)==prior
            os.environ['DAWN_REV']='patch-current'
            record=root/'api.pending'
            p.write(record,json.dumps(dict(config=str(cfg),compose_sha256=hashlib.sha256(cfg.read_bytes()).hexdigest(),old=prior,new=updated,changed=list(services))).encode())
            p.apply('api',cfg,updated,list(services))
            assert p.current('api',cfg)==updated
            assert 'observer files match' in monitor.api_runtime(expected)
            p.recover('api',cfg,record)
            assert not record.exists() and p.current('api',cfg)==prior
            assert 'observer files match' in monitor.api_runtime(expected)
            print('API, broker and observer activation and journal recovery passed')
            failed_server_switch(root,cfg,prior,'api')
            assert 'observer files match' in monitor.api_runtime(expected)
    finally:p.dc('api',cfg,'down')

def web_switch(root,cfg,old,k):
    """Exercise Compose activation and rollback on a disposable runner with a PHP fixture."""
    import json
    p.ROOT=root
    php=root/'fixture.php'
    php.write_text("""<?php
if (getenv('REVIEW')) { http_response_code(getenv('DAWN_FIXTURE_UNAVAILABLE') ? 503 : 401); exit; }
if (getenv('DAWN_FIXTURE_UNAVAILABLE') && $_SERVER['REQUEST_URI']==='/api/articles/latest') {
    echo '{"items":[{"cards":[]}]}';
    exit;
}
echo match($_SERVER['REQUEST_URI']) {
    '/' => 'DNS record inspector',
    '/blog/?page=1' => 'Article archive',
    '/api/articles/latest' => '{"items":[{"cards":[{"title":"Fixture"}]}]}',
    default => 'Unknown'
};
""")
    php.chmod(0o644)
    conf=root/'cache.conf'
    conf.write_text("""pid /tmp/test.pid;
events {}
http {
    client_body_temp_path /tmp/body;
    proxy_temp_path /tmp/proxy;
    fastcgi_temp_path /tmp/fastcgi;
    uwsgi_temp_path /tmp/uwsgi;
    scgi_temp_path /tmp/scgi;
    resolver 127.0.0.11 valid=1s ipv6=off;
    server {
        listen 8080;
        location / {
            set $backend website:8080;
            proxy_pass http://$backend;
        }
    }
}
""")
    conf.chmod(0o644)
    services={}
    for role in ('website','publisher'):
        ref='dawn-web-'+role
        p.docker('tag',old,ref)
        services[role]={'image':ref,'entrypoint':['php','-S','0.0.0.0:8080','/fixture.php'],
                        'read_only':True,'user':'33:33','volumes':[str(php)+':/fixture.php:ro']}
    services['publisher'].update(networks=['data'],environment={'REVIEW':'1','LISTEN_ADDR':'127.0.0.1:8080',
                                                              'WEB_ORIGIN':'https://new.dawnbringer.net'})
    services['publisher']['entrypoint'][2]='127.0.0.1:8080'
    for name in ('publish_token','web_writer'):
        dummy=root/name
        dummy.write_text('fixture')
        services['publisher']['volumes'].append(str(dummy)+':/run/secrets/'+name+':ro')
    services['cache']={'image':p.BASE['cache'],'ports':['127.0.0.1:18081:8080'],'read_only':True,
                       'entrypoint':['nginx','-g','daemon off;'],'user':'101:101','tmpfs':['/tmp'],
                       'volumes':[str(conf)+':/etc/nginx/nginx.conf:ro']}
    cfg.write_text(json.dumps({'services':services,'networks':{'default':{'internal':False},'data':{'internal':True}}}))
    p.docker('pull',p.BASE['cache'])
    cache=p.docker('image','inspect','--format','{{.Id}}',p.BASE['cache'])
    prior={'website':old,'publisher':old,'cache':cache}
    updated=prior.copy()
    updated[k]=p.docker('image','inspect','--format','{{.Id}}','dawn-patch-'+k+':tested')
    changed=[k]
    if k=='website':
        import runpy
        preflight=runpy.run_path(str(Path(__file__).with_name('site.py')))['website_preflight']
        preflight(old,updated['website'])
        import subprocess
        broken='dawn-fixture-website:broken'
        p.docker('build','--network=none','-t',broken,'-',body=
                 "FROM dawn-patch-website:tested\nUSER root\nRUN echo '<?php if (' >/srv/web/views/broken.php\nUSER www-data\n")
        try:preflight(old,p.docker('image','inspect','--format','{{.Id}}',broken))
        except subprocess.CalledProcessError:pass
        else:raise AssertionError('Invalid PHP template accepted')
        p.build('cache',cache,cfg)
        updated['cache']=p.docker('image','inspect','--format','{{.Id}}','dawn-patch-cache:runtime')
        changed.append('cache')
    assert old!=updated[k]
    try:
        p.dc('web',cfg,'up','-d','--pull','never')
        time.sleep(3)
        p.health('web',cfg)
        import monitor
        assert p.current('web',cfg)==prior
        assert 'anonymous HTTP 401' in monitor.publisher_check()
        record=root/'web.pending'
        p.write(record,json.dumps(dict(config=str(cfg),compose_sha256=hashlib.sha256(cfg.read_bytes()).hexdigest(),old=prior,new=updated,changed=changed)).encode())
        p.apply('web',cfg,updated,changed)
        assert p.current('web',cfg)==updated
        assert 'anonymous HTTP 401' in monitor.publisher_check()
        p.recover('web',cfg,record)
        assert not record.exists() and p.current('web',cfg)==prior
        assert 'anonymous HTTP 401' in monitor.publisher_check()
        print('Activation and recovery passed for',changed)
        failed_server_switch(root,cfg,prior,k)
        assert 'anonymous HTTP 401' in monitor.publisher_check()
    except Exception:
        print(p.dc('web',cfg,'logs','--tail','10'))
        raise
    finally:p.dc('web',cfg,'down')

def failed_worker_switch(root,cfg,old):
    """Exercise real Compose recovery after a healthy build loses its heartbeat."""
    import subprocess
    from unittest.mock import patch
    # Keep the tested Python and modules. This process stays up but never
    # acknowledges the broker. No broker or customer network is involved.
    tag='dawn-fixture-mail:stalled'
    p.docker('build','--pull=false','--network=none','-t',tag,'-',body=
             'FROM dawn-patch-mail:tested\nENTRYPOINT ["python","-c","import time; time.sleep(600)"]\n')
    stalled=p.docker('image','inspect','--format','{{.Id}}',tag)
    assert stalled!=old
    p.smoke(stalled,'mail',cfg)
    assert p.current('worker',cfg)=={'mail':old}
    # Substitute only the build result. Leave the journal, tag changes, retry
    # budget, health probes, service replacement and recovery unmodified.
    with patch.object(p,'build',return_value=stalled) as build:
        try:
            p.patch('worker',cfg,True)
        except subprocess.CalledProcessError as err:
            assert 'exec' in err.cmd and '/tmp/heartbeat' in err.cmd[-1],err.cmd
        else:
            raise AssertionError('Worker without a heartbeat was accepted')
        build.assert_called_once_with('mail',old,cfg)
    assert not (root/'worker.pending').exists()
    assert not (root/'worker.last').exists()
    assert p.current('worker',cfg)=={'mail':old}
    assert p.docker('image','inspect','--format','{{.Id}}','dawn-patch-mail:previous')==old
    p.health('worker',cfg)
    print('Stalled worker rejected and original heartbeat verified')

def source_release(k,root,base):
    """Rebuild fixture source on a tested runtime, not an upstream image."""
    import runpy
    import subprocess
    import tarfile
    agent=runpy.run_path(str(Path(__file__).with_name('site.py')))
    tag='dawn-web-website:latest' if k=='website' else 'dawn-api-local:dev-blue'
    candidate='dawn-source-fixture:'+k
    p.docker('tag',base,tag)
    context=root/('source-'+k)
    context.mkdir()
    before=p.probe(base,"dpkg-query -W | LC_ALL=C sort | sha256sum")
    if k=='website':
        for directory in ('app','views','public/assets'):
            (context/directory).mkdir(parents=True)
        for filename in ('content.php','article.php','media.php','network.php','BetaGate.php'):
            (context/'app'/filename).write_text('<?php // source fixture')
        (context/'views/new.php').write_text('<?php echo "new fixture";')
        (context/'public/index.php').write_text('<?php http_response_code(204);')
        (context/'public/assets/font.woff').write_text('fixture')
        (context/'public/assets/mark.svg').write_text('<svg/>')
        stale='FROM '+tag+'\nUSER root\nRUN touch /srv/web/views/removed.php\nUSER www-data\n'
        p.docker('build','--pull=false','--network=none','-t',tag,'-',body=stale)
        previous=p.docker('image','inspect','-f','{{.Id}}',tag)
        archive=root/'source.tar'
        with tarfile.open(archive,'w') as f:
            for name in ('app','views','public'):f.add(context/name,arcname=name)
        packed=agent['source_archive'](archive,tag)
        with open(packed,'rb') as f:
            subprocess.run(['docker','build','--builder','default','--pull=false','--network=none',
                            '-t',candidate,'-'],stdin=f,check=True)
        check="test -f /srv/web/views/new.php && test ! -e /srv/web/views/removed.php && php -l /srv/web/public/index.php"
    else:
        previous=base
        for filename,data in {'basic.py':'application=lambda: True\nSOURCE="new fixture"\n',
                              'broker.py':'worker_api=lambda: True\n','observe.py':'',
                              'pgstore.py':'import psycopg\n'}.items():
            (context/filename).write_text(data)
        recipe=context/'Dockerfile.dawn-source'
        recipe.write_text(agent['source_dockerfile'](k,tag))
        p.docker('build','--builder','default','--pull=false','--network=none','-f',str(recipe),'-t',candidate,str(context))
        check="python3 -B -c 'import basic, broker, pgstore; assert basic.SOURCE == \"new fixture\"'"
    actual=p.docker('image','inspect','-f','{{.Id}}',candidate)
    agent['source_verify'](previous,actual)
    assert before==p.probe(actual,"dpkg-query -W | LC_ALL=C sort | sha256sum")
    p.probe(actual,check)
    print('Source-only release retained package inventory, runtime configuration and prior layers',k)

def exercise(k,root):
    # All fixtures contain public dummy files. No live mounts or applications.
    cfg=root/'compose.yaml'
    (root/'cache.conf').write_text('pid /tmp/test.pid; events {} http { client_body_temp_path /tmp/body; proxy_temp_path /tmp/proxy; fastcgi_temp_path /tmp/fcgi; uwsgi_temp_path /tmp/uwsgi; scgi_temp_path /tmp/scgi; server { listen 8080; } }')
    stub={
      'cache':'',
      'website':"""RUN command -v curl && mkdir -p /srv/web/public /srv/web/views /srv/web/app && touch /srv/web/public/index.php && printf 'ServerRoot /etc/apache2\\nServerName localhost\\nLoadModule mpm_prefork_module /usr/lib/apache2/modules/mod_mpm_prefork.so\\nErrorLog /dev/stderr\\n' >/etc/dawn.conf""",
      'api':"""RUN apt-get update && apt-get install -y --no-install-recommends python3 && mkdir /app && touch /app/observe.py && echo 'application=lambda: True' >/app/basic.py && echo 'worker_api=lambda: True' >/app/broker.py && echo 'import psycopg' >/app/pgstore.py""",
      'mail':"""RUN mkdir /app && touch /app/observe.py && printf 'def run(): pass\\nif __name__=="__main__":\\n import pathlib,time\\n while True:\\n  pathlib.Path("/tmp/heartbeat").touch()\\n  time.sleep(1)\\n' >/app/client.py
WORKDIR /app
USER 65532:65532
ENTRYPOINT ["python","-B","-u","client.py"]"""
    }
    stub['publisher']=stub['website']+' && mkdir /seed && touch /seed/example.webp'
    tag='dawn-fixture-'+k
    p.docker('build','-t',tag,'-',body='FROM '+p.BASE[k]+'\n'+stub[k]+'\n',timeout=300)
    old=p.docker('image','inspect','--format','{{.Id}}',tag)
    new=p.build(k,old,cfg)
    if k in ('website','api'):
        source_release(k,root,p.docker('image','inspect','-f','{{.Id}}','dawn-patch-'+k+':tested'))
    if k in ('website','publisher'):return web_switch(root,cfg,old,k)
    if k=='api':
        api_switch(root,cfg,old)
        from test_api_normal_held import native_entrypoint
        native_entrypoint()
        from test_api_normal_controller import native
        native()
        from test_api_normal_commission_held import native as commission_native
        commission_native()
        from test_api_normal_recovery_native import native as recovery_native
        recovery_native()
        from test_api_normal_dynamic_native import native as dynamic_native
        return dynamic_native()
    if k!='mail':return
    p.ROOT=root
    cfg.write_text('services:\n  mail:\n    network_mode: none\n    image: dawn-mail-worker-mail\n    read_only: true\n    tmpfs: ["/tmp"]\n')
    p.docker('tag',old,'dawn-mail-worker-mail')
    try:
        p.dc('worker',cfg,'up','-d','--pull','never','mail')
        time.sleep(2)
        p.health('worker',cfg)
        candidate=p.docker('image','inspect','--format','{{.Id}}','dawn-patch-mail:tested')
        p.apply('worker',cfg,{'mail':candidate},['mail'])
        import json,hashlib
        assert p.current('worker',cfg)=={'mail':candidate}
        p.docker('tag',old,'dawn-patch-mail:previous')
        plan=dict(config=str(cfg),compose_sha256=hashlib.sha256(cfg.read_bytes()).hexdigest(),
                  old={'mail':old},new={'mail':candidate},changed=['mail'])
        p.write(root/'worker.last',json.dumps(plan).encode())
        p.rollback('worker',cfg)
        assert p.current('worker',cfg)=={'mail':old} and (root/'worker.undone').is_file()
        failed_worker_switch(root,cfg,old)
    finally:
        p.dc('worker',cfg,'down')

if __name__=='__main__':
    if os.environ.get('GITHUB_ACTIONS')!='true' or os.environ.get('RUNNER_ENVIRONMENT')!='github-hosted':
        raise SystemExit('Use only on a disposable GitHub-hosted runner')
    with tempfile.TemporaryDirectory() as folder:exercise(sys.argv[1],Path(folder))
    if sys.argv[1]=='website':
        from test_systemd_profile import native
        native()
    if sys.argv[1]=='cache':
        import subprocess
        checks=Path('mx-recovery.sh').read_text().split('[[ $EUID = 0 ]]')[0]
        fixture=r"""
        src=$(docker run --rm -d --network none -e POSTGRES_HOST_AUTH_METHOD=trust -e POSTGRES_DB=dawnbringer_api postgres:17-bookworm -c listen_addresses=)
        folder=$(mktemp -d)
        trap 'cleanup; docker rm -fv "$src"; rm -rf "$folder"' EXIT
        for _ in {1..60}; do
            if docker exec "$src" sh -ec 'test "$(cat /proc/1/comm)" = postgres && pg_isready -U postgres'; then break; fi
            sleep 1
        done
        docker exec "$src" psql -U postgres -d dawnbringer_api -c 'CREATE ROLE dawn_owner;CREATE SCHEMA api AUTHORIZATION dawn_owner;CREATE ROLE dawn_public;GRANT USAGE ON SCHEMA api TO dawn_public;'
        docker exec "$src" pg_dump -Fc -U postgres -d dawnbringer_api >"$folder/api.dump"
        cat >"$folder/mx.sql" <<'SQL'
CREATE TABLE api.mx_observations(id integer);
CREATE FUNCTION api.lookup(text,text,boolean) RETURNS jsonb LANGUAGE sql AS $$ SELECT NULL::jsonb $$;
SQL
        verify_copy "$src" "$(docker inspect -f '{{.Image}}' "$src")" "$folder/api.dump" "$folder/mx.sql"
        test "$(docker exec "$src" psql -XAtq -U postgres -d dawnbringer_api -c "SELECT to_regclass('api.mx_observations') IS NULL")" = t
        """
        subprocess.run(['bash','-ec',checks+fixture],check=True)
        # Check the monitor against an isolated synthetic PostgreSQL 17 schema.
        # These fixture objects only exist in the disposable source container.
        import monitor
        probe=r"""
        sql(){ docker exec -i "$src" psql -XAtqw -v ON_ERROR_STOP=1 -U postgres -d dawnbringer_api -c "$1"; }
        check_history(){
            observed=$(sql "$query")
            [[ "$observed" = "$1" ]] || { echo "unexpected history state $observed"; exit 1; }
        }
        check_history '17|f|f|f|t|f|f|f|f|f'
        sql 'CREATE TABLE api.jobs(id int);
             CREATE TABLE api.reports(id int);
             CREATE TABLE api.observation_runs(id int);
             CREATE FUNCTION api.publish_tracked(text,jsonb,jsonb) RETURNS int LANGUAGE sql AS $$ SELECT 1 $$;
             CREATE FUNCTION api.track_report() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RETURN NEW; END $$;
             CREATE TRIGGER history_job AFTER INSERT ON api.jobs FOR EACH ROW EXECUTE FUNCTION api.track_report();
             CREATE TRIGGER history_report AFTER INSERT ON api.reports FOR EACH ROW EXECUTE FUNCTION api.track_report();'
        check_history '17|t|t|t|t|f|f|f|f|f'
        sql 'CREATE TABLE api.confirmation_days(id int);
             CREATE FUNCTION api.published_days(text) RETURNS int LANGUAGE sql AS $$ SELECT 1 $$;
             CREATE TRIGGER confirmation_day AFTER INSERT ON api.observation_runs FOR EACH ROW EXECUTE FUNCTION api.track_report();
             CREATE TRIGGER confirmation_sets AFTER INSERT ON api.reports FOR EACH ROW EXECUTE FUNCTION api.track_report();'
        check_history '17|t|t|t|f|t|t|t|f|f'
        sql 'DROP TRIGGER confirmation_sets ON api.reports;'
        # Exact body from the reviewed API history-days migration.
        sql "$(cat <<'SQL'
CREATE OR REPLACE FUNCTION api.track_report() RETURNS trigger
 LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
DECLARE kv record;
BEGIN
 PERFORM api.record_report(NEW.domain,NEW.payload,NEW.checked);
 FOR kv IN SELECT * FROM jsonb_each(coalesce(NEW.payload->'rrsets','{}'::jsonb)) LOOP
  IF kv.key IN ('a','aaaa','nameservers','mx','spf','dmarc','tlsa','tls_rpt','mta_sts',
                'caa','cname','soa','ds','dnskey','https','svcb','srv')
     AND jsonb_typeof(kv.value)='string' AND length(kv.value::text)<=4096 THEN
   PERFORM api.record_run(NEW.domain,'scheduled_set_'||kv.key,
     CASE WHEN kv.key IN ('a','aaaa') THEN 'addresses' ELSE kv.key END,kv.value,NEW.checked);
  END IF;
 END LOOP;
 RETURN NEW;
END $$;
SQL
)"
        check_history '17|t|t|t|t|t|t|t|t|f'
        sql 'DROP TRIGGER history_report ON api.reports; DROP FUNCTION api.publish_tracked(text,jsonb,jsonb);'
        check_history '17|t|f|f|t|t|t|t|t|f'
        """
        subprocess.run(['bash','-ec',checks+fixture.split('        docker exec "$src" pg_dump')[0]+probe],
                       env=dict(os.environ,query=monitor.HISTORY_SQL),check=True)
        checks=Path('policies.sh').read_text().split('[[ $EUID = 0 ]]')[0]
        subprocess.run(['bash','-ec',checks+fixture.replace('mx_observations','policy_observations')],check=True)
        # Exercise the actual transport restore and state guards, using synthetic
        # projections here. The API repository tests the pinned SQL migrations.
        script=Path('transport.sh').read_text()
        checks=script.split('[[ $EUID = 0 ]]')[0]+script[script.index('state(){'):script.index('healthy(){')]
        setup=fixture.split('        docker exec "$src" pg_dump')[0]
        teardown=fixture[fixture.index('        verify_copy "$src"'):].replace('mx_observations','transport_observations')
        projection=r"""
SET ROLE dawn_owner;
CREATE TABLE api.transport_observations(feature text);
CREATE FUNCTION api.map_lookup(text,text) RETURNS jsonb LANGUAGE sql AS $$ SELECT NULL::jsonb $$;
CREATE FUNCTION api.capture() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RETURN NEW; END $$;
CREATE TRIGGER transport_complete AFTER UPDATE ON api.jobs
 FOR EACH ROW WHEN (NEW.verdict='null MX') EXECUTE FUNCTION api.capture();
"""
        baseline=r"""
        docker exec -i "$src" psql -v ON_ERROR_STOP=1 -U postgres -d dawnbringer_api <<'SQL'
SET ROLE dawn_owner;
CREATE TABLE api.jobs(verdict text);
CREATE FUNCTION api.exchange(text,jsonb) RETURNS jsonb LANGUAGE sql AS $$ SELECT NULL::jsonb /* policy_observations */ $$;
SQL
        docker exec "$src" pg_dump -Fc -U postgres -d dawnbringer_api >"$folder/api.dump"
        rollback=test
        """
        # Both plans run on private scratch copies. Neither writes the source database.
        for upgraded in (False,True):
            forward=projection
            if upgraded:
                forward+="ALTER TABLE api.transport_observations ADD CONSTRAINT transport_v2_verdict CHECK(feature IS NOT NULL);"
                back="""CREATE OR REPLACE TRIGGER transport_complete AFTER UPDATE ON api.jobs
 FOR EACH ROW WHEN (NEW.verdict='present') EXECUTE FUNCTION api.capture();"""
                states='expected=upgraded; fallback=reverted'
            else:
                back='ALTER TABLE api.jobs DISABLE TRIGGER transport_complete;'
                states='expected=enabled; fallback=disabled'
            trial=checks+setup+baseline+states+"\ncat >\"$folder/mx.sql\" <<'SQL'\n"+forward+"\nSQL\n"
            trial+="cat >\"$folder/rollback.sql\" <<'SQL'\n"+back+"\nSQL\n"+teardown
            subprocess.run(['bash','-ec',trial],check=True)

if __name__=='__main__' and sys.argv[1] in ('website','publisher'):
    # Build both private socket targets using only synthetic data and runtime files.
    k=sys.argv[1]
    with tempfile.TemporaryDirectory() as folder:
        root=Path(folder)
        (root/'fpm.conf').write_text("[global]\nerror_log = /proc/self/fd/2\ndaemonize = no\n[www]\nlisten = /run/dawn/php.sock\nlisten.mode = 0660\npm = dynamic\npm.max_children = 8\npm.start_servers = 2\npm.min_spare_servers = 1\npm.max_spare_servers = 3\npm.max_requests = 500\ncatch_workers_output = yes\nclear_env = yes\nenv[WEB_POSTGRES] = $WEB_POSTGRES\nenv[WEB_ORIGIN] = $WEB_ORIGIN\nsecurity.limit_extensions = .php\nphp_admin_flag[expose_php] = off\n")
        (root/'http.conf').write_text("worker_processes 1;\npid /tmp/nginx.pid;\nerror_log /dev/stderr warn;\nevents { worker_connections 128; }\nhttp {\n    access_log off;\n    server_tokens off;\n    client_body_temp_path /tmp/body;\n    proxy_temp_path /tmp/proxy;\n    fastcgi_temp_path /tmp/fcgi;\n    uwsgi_temp_path /tmp/uwsgi;\n    scgi_temp_path /tmp/scgi;\n    server {\n        listen 127.0.0.1:8080;\n        client_max_body_size 5m;\n        location / {\n            include /etc/nginx/fastcgi_params;\n            fastcgi_param SCRIPT_FILENAME /srv/web/public/index.php;\n            fastcgi_param HTTP_AUTHORIZATION $http_authorization;\n            fastcgi_pass unix:/run/dawn/php.sock;\n        }\n    }\n}\n")
        (root/'start.sh').write_text("#!/bin/bash\nset -eu\nphp-fpm -F -y /usr/local/etc/dawn-fpm.conf &\npool=$!\nnginx -c /etc/dawn.conf -g 'daemon off;' &\nhttp=$!\nstop() {\n  kill -QUIT \"$http\" \"$pool\" 2>/dev/null || true\n  wait || true\n}\ntrap stop EXIT\ntrap 'exit 0' TERM INT QUIT\nwait -n \"$pool\" \"$http\" || exit 1\nexit 1\n")
        (root/'index.php').write_text('<?php http_response_code('+('204' if k=='website' else '401')+');')
        (root/'Dockerfile').write_text('''FROM php:8.4-fpm-bookworm
COPY fpm.conf /usr/local/etc/dawn-fpm.conf
COPY http.conf /etc/dawn.conf
COPY start.sh /srv/start.sh
COPY index.php /srv/web/public/index.php
RUN mkdir -p /seed /srv/web/views /srv/web/app && touch /seed/example.webp
''')
        p.docker('build','-t','fpm-fixture',str(root),timeout=300)
        old=p.docker('image','inspect','--format','{{.Id}}','fpm-fixture')
        new=p.build(k,old,root/'compose.yaml')
        assert new!=old
        if k=='website':source_release(k,root,new)
        name='fpm-check-'+k
        p.docker('run','--name',name,'--network','none','--read-only','--cap-drop','ALL',
                 '--tmpfs','/tmp:mode=1777,size=16m','--tmpfs','/run/dawn:uid=33,gid=33,mode=0750,size=1m','-d',new)
        try:
            for _ in range(25):
                if k=='website':
                    if p.docker('inspect','-f','{{.State.Health.Status}}',name)=='healthy':break
                else:
                    if p.docker('exec',name,'sh','-c','curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:8080/v1/settings || true')=='401':break
                time.sleep(1)
            else:raise AssertionError('FPM fixture did not become ready')
        finally:p.docker('rm','-f',name)
