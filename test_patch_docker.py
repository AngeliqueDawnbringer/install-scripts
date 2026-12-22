"""Disposable Docker tests, only for a GitHub-hosted CI runner."""
import os
from pathlib import Path
import tempfile
import sys
import time
import patch as p

def exercise(k,root):
    # All fixtures contain public dummy files. No live mounts or applications.
    cfg=root/'compose.yaml'
    (root/'cache.conf').write_text('pid /tmp/test.pid; events {} http { client_body_temp_path /tmp/body; proxy_temp_path /tmp/proxy; fastcgi_temp_path /tmp/fcgi; uwsgi_temp_path /tmp/uwsgi; scgi_temp_path /tmp/scgi; server { listen 8080; } }')
    stub={
      'cache':'',
      'website':"""RUN mkdir -p /srv/web/public && touch /srv/web/public/index.php && printf 'ServerRoot /etc/apache2\\nServerName localhost\\nLoadModule mpm_prefork_module /usr/lib/apache2/modules/mod_mpm_prefork.so\\nErrorLog /dev/stderr\\n' >/etc/dawn.conf""",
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
    if k!='mail':return
    p.ROOT=root
    cfg.write_text('services:\n  mail:\n    image: dawn-mail-worker-mail\n    read_only: true\n    tmpfs: ["/tmp"]\n')
    p.docker('tag',old,'dawn-mail-worker-mail')
    try:
        p.dc('worker',cfg,'up','-d','--pull','never','mail')
        time.sleep(2)
        p.health('worker',cfg)
        candidate=p.docker('image','inspect','--format','{{.Id}}','dawn-patch-mail:tested')
        p.apply('worker',cfg,{'mail':candidate},['mail'])
        p.apply('worker',cfg,{'mail':old},['mail'])
    finally:
        p.dc('worker',cfg,'down')

if __name__=='__main__':
    if os.environ.get('GITHUB_ACTIONS')!='true' or os.environ.get('RUNNER_ENVIRONMENT')!='github-hosted':
        raise SystemExit('Use only on a disposable GitHub-hosted runner')
    with tempfile.TemporaryDirectory() as folder:exercise(sys.argv[1],Path(folder))
