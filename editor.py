"""Private, single-article review session. The public website never loads this module."""
import base64
import hashlib
import hmac
import html
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import time
from urllib.parse import parse_qs

LOCAL='http://127.0.0.1:18765'
PRIVATE='https://publish.dawnbringer.net'
e=lambda value:html.escape(str(value),quote=True)

class Rejected(Exception):
    def __init__(self,status,reason):
        self.status=status
        self.reason=reason

class Unconfirmed(Rejected):
    """The reviewed write may have succeeded. Never offer to submit it again."""
    def __init__(self,version):
        super().__init__('502 Bad Gateway','Publication could not be verified. Do not resubmit. Check history for a new edition.')
        self.version=version

def need(ok,status='400 Bad Request',why='Invalid request.'):
    if not ok: raise Rejected(status,why)

def call(path,data=None):
    token=Path('/run/secrets/publish_token').read_text().strip()
    need(re.fullmatch('[a-f0-9]{64}',token),'503 Service Unavailable','Publisher unavailable.')
    body=None if data is None else json.dumps(data,ensure_ascii=False).encode()
    need(not body or len(body)<=1048576)
    conn=http.client.HTTPConnection('127.0.0.1',8080,timeout=8)
    try:
        conn.request('GET' if data is None else 'PUT','/v1/'+path,body,
                     {'Authorization':'Bearer '+token,'Content-Type':'application/json'})
        reply=conn.getresponse()
        if reply.status==404:raise Rejected('404 Not Found','Edition unavailable.')
        need(reply.status!=409,'409 Conflict','A newer edition exists. Reload before reviewing.')
        need(reply.status==200,'502 Bad Gateway','Publisher did not confirm the request. Check history before retrying.')
        return json.loads(reply.read(2097152))
    finally:conn.close()

def page(content):
    return '''<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Dawnbringer · Editorial review</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f1f6fa;color:#10273d;font:17px/1.55 system-ui}
header{background:#09243f;color:#fff;padding:1.2rem max(4%,(100% - 58rem)/2)}
main{margin:2rem auto;width:min(92%,58rem)}section{overflow-wrap:anywhere;background:white;border:1px solid #d5e4ec;border-radius:16px;padding:clamp(1rem,3vw,2rem);margin:1rem 0}
a,small{color:#00656b;font-weight:650}h1,h2{line-height:1.16;overflow-wrap:anywhere;letter-spacing:-.03em}
h2{font-size:1.25rem}textarea,pre{font:inherit;width:100%;padding:1rem;background:#edf5fa;white-space:pre-wrap;overflow-wrap:anywhere;border:1px solid #b5cbd9;border-radius:8px}
pre{max-height:24rem;overflow:auto}button{background:#076972;color:white;font:inherit;font-weight:bold;border:0;border-radius:10px;padding:.8rem 1rem;cursor:pointer}nav{display:flex;flex-wrap:wrap;gap:1rem}
.revise{background:#e2f8f2;color:#07565b;margin:0 .7rem .75rem 0}
.comparison{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:1rem}
.comparison pre{margin:.4rem 0 0}.comparison div+div pre{background:#e2f8f2;border-color:#76b9ac}
.comparison h4{margin:0}.comparison pre:focus-visible{outline:3px solid #00656b}
@media(max-width:680px){.comparison{grid-template-columns:minmax(0,1fr)}}
</style><header><b>Dawnbringer</b> &nbsp; / &nbsp; Private editorial review</header><main>'''+content+'</main></html>'

def fields(text):
    params=parse_qs(text,keep_blank_values=True,strict_parsing=True,max_num_fields=6,errors='strict')
    need(all(len(v)==1 for v in params.values()))
    return {k:v[0] for k,v in params.items()}

def dot_proposal(raw,article):
    if not isinstance(raw,bytes) or len(raw)>16384: raise ValueError('Proposal size')
    def unique_fields(pairs):
        record=dict(pairs)
        if len(record)!=len(pairs):raise ValueError('Repeated proposal field')
        return record
    doc=json.loads(raw,object_pairs_hook=unique_fields)
    fields={'id','title','summary','rationale','cover','alt'}
    if isinstance(doc,dict) and 'expected' in doc:
        if type(doc['expected']) is not int or not 1<=doc['expected']<=999999999:
            raise ValueError('Invalid source edition')
        fields.add('expected')
    if not isinstance(doc,dict) or set(doc)!=fields or type(doc['id']) is not int or doc['id']!=article:
        raise ValueError('Unexpected proposal')
    for key in fields-{'id','expected'}:
        text=doc[key]
        if not isinstance(text,str) or len(text)>2000 or any(ord(c)<32 for c in text):
            raise ValueError('Expected short plain text')
    if not doc['title'].strip() or not doc['rationale'].strip() or not (doc['summary'].strip() or doc['cover'].strip()):
        raise ValueError('Missing proposal content')
    return doc

def fetch_dot(article):
    # The only input read from the review branch is one bounded JSON blob.
    import subprocess,tempfile
    if type(article) is not int or not 10<article<10**9: raise ValueError('Article ID')
    with tempfile.TemporaryDirectory() as repo:
        env=dict(os.environ,GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL='/dev/null',GIT_TERMINAL_PROMPT='0',
            GIT_SSH_COMMAND='ssh -F /dev/null -i /opt/dawn-web/deploy -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile=/opt/dawn-web/known_hosts -o GlobalKnownHostsFile=/dev/null -o ConnectTimeout=10')
        def git(*args):
            return subprocess.check_output(['git','-C',repo,*args],env=env,timeout=60)
        git('init','--bare','--quiet')
        git('fetch','--quiet','--depth=1','--no-tags','--no-recurse-submodules',
            'git@github.com:AngeliqueDawnbringer/dawnbringer.net.git','refs/heads/dot-review')
        revision=git('rev-parse','FETCH_HEAD').decode().strip()
        obj=revision+':review/'+str(article)+'.json'
        if not 0<int(git('cat-file','-s',obj))<=16384: raise ValueError('Proposal size')
        data=git('cat-file','blob',obj)
        dot_proposal(data,article)
        print('Private proposal',revision,'article',article)
        return base64.b64encode(data).decode('ascii')

def changed_fields(before,after):
    """Treat the publisher's encoded TOC and its decoded equivalent alike."""
    def value(data,key):
        item=data.get(key)
        if key=='toc' and isinstance(item,str):
            try:return json.loads(item)
            except ValueError:pass
        return item
    return [key for key in sorted(set(before)|set(after)) if value(before,key)!=value(after,key)]

def rollback_impact(current,edition):
    """A read-only summary. No raw fields or author-supplied field names."""
    fields=set(changed_fields(current['data'],edition['data']))
    version=current['version']
    if not fields:return f'<p>Same content as edition {version}.</p>'
    labels=[]
    for group,keys in [('title',{'title','short_title'}),('summary',{'summary'}),
                       ('article text',{'body'}),('cover',{'cover','cover_version'}),
                       ('layout and navigation',{'layout','sidebar','toc'}),
                       ('publication date',{'published'}),('author',{'author'}),
                       ('category and topics',{'category','topics'})]:
        if fields & keys:labels.append(group)
        fields-=keys
    if fields:labels.append('other metadata')
    hint=''
    if 'cover' in labels:
        hint='<p>Check the cover separately. Restoring article text does not restore image bytes.</p>'
    return f'<p><b>Different from edition {version}</b> · {", ".join(labels)}</p>'+hint

class Portal:
    def __init__(self,article,password_hash,until,origin=LOCAL,backend=call):
        if not (10<article<10**9 and origin in (LOCAL,PRIVATE) and re.fullmatch('[0-9a-f]{64}',password_hash)):
            raise ValueError('Invalid review configuration')
        self.path='articles/'+str(article)
        self.article=article
        self.until=until
        self.origin=origin
        self.password_hash=password_hash
        self.key=secrets.token_bytes(32)
        self.backend=backend
        self.dot=None

    def sign(self,*values):
        value=json.dumps(values,sort_keys=True,separators=(',',':')).encode()
        return hmac.digest(self.key,value,'sha256').hex()

    def get(self,version):
        row=self.backend(self.path+('?version='+str(version) if version else ''))
        need(type(row['version']) is int and 0<row['version']<=999999999 and
             row['id']==self.article and (not version or version==row['version']) and row['live'] is True,
             '409 Conflict','Withdrawn or unexpected edition. No changes allowed.')
        return row

    def checked_cover(self,data):
        """Read media metadata only. Never fetch picture bytes or trust a stale preview."""
        cover=data.get('cover')
        need(isinstance(cover,str),'409 Conflict','Missing cover reference.')
        key=cover.removesuffix('.webp')
        need(re.fullmatch('[a-z0-9-]{1,80}',key),'409 Conflict','Unexpected cover reference.')
        expected=data.get('cover_version')
        need(type(expected) is int and expected>0,'409 Conflict','Missing cover version.')
        media=self.backend('media/'+key)
        need(isinstance(media,dict) and type(media.get('version')) is int and media['version']==expected,
             '409 Conflict','Cover changed. Review the media separately.')
        return key,media

    def cover_only(self):
        return self.dot is not None and not self.dot['summary'].strip()

    def history(self,page):
        """Show at most five private edition summaries. Issue no action proofs."""
        current=self.get(0)
        version=current['version']
        first=version-(page-1)*5
        need(first>=1,'404 Not Found','No editions on this page.')
        nav=f'<nav aria-label="Edition history"><a href="/?version={version}">Current edition</a>'
        if self.cover_only():nav+='<a href="/">Cover idea</a>'
        if page>1:nav+=f'<a href="/?history={page-1}">← Newer editions</a>'
        if first>5:nav+=f'<a href="/?history={page+1}">Older editions →</a>'
        nav+='</nav>'
        sections=[]
        for number in range(first,max(first-5,0),-1):
            try:
                entry=current if number==version else self.get(number)
            except Rejected as err:
                if err.status[:3] not in ('404','409'):raise
                sections.append(f'<section><h2>Edition {number}</h2><p>Unavailable for review</p></section>')
                continue
            data=entry['data']
            action='Review current edition' if number==version else 'Review for rollback'
            if self.cover_only():action='View edition'
            summary=data.get('summary') or 'No summary saved'
            impact='' if number==version else rollback_impact(current,entry)
            sections.append(f'<section><small>EDITION {number} · {e(entry["changed"])}</small>'
                f'<h2>{e(data["title"])}</h2><p>{e(summary[:280])}{"…" if len(summary)>280 else ""}</p>'
                f'<p>Cover {e(data["cover"])} · version {e(str(data["cover_version"]))}</p>'
                f'{impact}<a href="/?version={number}">{action} {number} →</a></section>')
        return (f'<small>ARTICLE {self.article} · CURRENT EDITION {version}</small><h1>Edition history</h1>'
                '<p>Choose an edition to review its contents. Restoring an earlier edition requires a separate preview and approval.</p>'
                +nav+''.join(sections))

    def handle(self,env):
        from drafts import propose
        need(time.time()<self.until,'403 Forbidden','Session expired.')
        need(env.get('HTTP_HOST')==self.origin.split('//')[1] and env.get('PATH_INFO')=='/','404 Not Found','Unknown address.')
        header=env.get('HTTP_AUTHORIZATION','')
        try:raw=base64.b64decode(header[6:],validate=True) if header.startswith('Basic ') else b''
        except ValueError:raw=b''
        need(raw.startswith(b'editor:') and hmac.compare_digest(hashlib.sha256(raw[7:]).hexdigest(),self.password_hash),
             '401 Unauthorized','Sign in as editor.')
        method=env['REQUEST_METHOD']
        need(method in ('GET','POST'),'405 Method Not Allowed','Method not allowed.')
        query=fields(env.get('QUERY_STRING',''))
        if 'history' in query:
            need(method=='GET','405 Method Not Allowed','History is read-only.')
            need(set(query)=={'history'} and re.fullmatch('[1-9][0-9]{0,8}',query['history']))
            return self.history(int(query['history']))
        need(set(query)<={'version'} and re.fullmatch('[1-9][0-9]{0,8}',query.get('version','1')))
        selected=int(query.get('version',0))
        if method=='POST':
            need(not self.cover_only(),'405 Method Not Allowed','Cover review is read-only.')
            need(env.get('HTTP_ORIGIN')==self.origin,'403 Forbidden','Origin rejected.')
            need(env.get('CONTENT_TYPE')=='application/x-www-form-urlencoded')
            size=int(env.get('CONTENT_LENGTH') or 0)
            need(0<size<=60000)
            form=fields(env['wsgi.input'].read(size).decode())
            need(set(form)=={'action','source','summary','proof'})
            need(form['action'] in ('preview','approve','revise'))
        current=self.get(0)
        version=current['version']
        if self.dot and not selected and 'expected' in self.dot:
            need(self.dot['expected']==version,'409 Conflict','This suggestion targets a different edition. Prepare a new proposal.')
        need(0<=selected<=version)
        restoring=0<selected<version
        edition=self.get(selected) if restoring else current
        source=self.sign('source',current,edition)
        data=edition['data'].copy()
        label='Restore edition '+str(selected) if restoring else 'Review summary'
        head=f'<small>ARTICLE {self.article} · CURRENT EDITION {version}</small><h1>{e(data["title"])}</h1>'
        latest=f'/?version={version}' if self.dot and selected else '/'
        nav=f'<nav><a href="{latest}">Current edition</a><a href="/?history=1">Edition history</a>'
        if self.cover_only() and selected:nav+='<a href="/">Cover idea</a>'
        cursor=selected or version
        if cursor>1:nav+=f'<a href="/?version={cursor-1}">← Edition {cursor-1}</a>'
        if cursor<version:nav+=f'<a href="/?version={cursor+1}">Edition {cursor+1} →</a>'
        nav+='</nav>'
        def editing(suggestion,panel,notes):
            return head+nav+panel+f'''<section><small>EDITION {cursor} · {e(edition['changed'])}</small>
<h2>{label}</h2>{rollback_impact(current,edition) if restoring else ''}<p>{notes}</p>
<form method="post"><input type="hidden" name="source" value="{source}">
<input type="hidden" name="proof" value="{self.sign('preview',source)}">
<label for="summary">{'Historical summary' if restoring else 'Draft summary'}</label>
<textarea id="summary" name="summary" rows="5" maxlength="4000" {'readonly' if restoring else ''}>{e(suggestion)}</textarea>
<button name="action" value="preview">Preview changes</button></form></section>
<section><h2>Article source</h2><pre>{e(data['body'])}</pre></section>'''

        if method=='GET':
            draft=propose(edition)
            suggestion=data.get('summary','') if restoring else draft['proposal'].get('summary',data.get('summary',''))
            notes=' · '.join(map(e,draft['notes']))
            panel=''
            if self.dot and not selected:
                doc=self.dot
                need(doc['title']==data['title'],'409 Conflict','Article title changed. Recheck the proposal.')
                key,media=self.checked_cover(data)
                panel=f'<section><h2>Dot suggestion · unapproved</h2><p>{e(doc["rationale"])}</p>'
                if 'expected' in doc:
                    panel+=f'<p>Proposal prepared for edition {version}.</p>'
                else:
                    panel+='<p><b>Source edition unknown.</b> Compare this suggestion with the current article before approving any edits.</p>'
                if key in ('dawn','linux','firewall','threats','laptop') and media['version']==1:
                    panel+=f'''<p>The site may display a separate illustration from the website release.
<a href="https://new.dawnbringer.net/blog/{self.article}/" target="_blank" rel="noopener noreferrer">Check the current staging cover</a> before proposing a replacement.</p>'''
                panel+=f'<h3>Current summary</h3><p>{e(data.get("summary",""))}</p>'
                suggestion=doc['summary'] or data.get('summary','')
                if doc['cover']:
                    alt=e(doc['alt']) if doc['alt'].strip() else 'No alternative text proposed'
                    panel+=f'<h3>Cover idea</h3><p>{e(doc["cover"])}</p><p>Suggested alt text · {alt}</p>'
                if self.cover_only():
                    panel+=f'<small>Publisher media {e(key)} · edition {media["version"]}.</small></section>'
                else:
                    panel+=f'<small>Publisher media {e(key)} · edition {media["version"]}. Only the summary can be approved here.</small></section>'
            if self.cover_only():
                return (head+nav+panel+'<section><h2>Cover review only</h2>'
                        '<p>Open a separate editing session to change the article or restore an edition.</p>'
                        f'<h3>Edition {cursor}</h3><p>{notes}</p><pre>{e(data["body"])}</pre></section>')
            return editing(suggestion,panel,notes)
        need(hmac.compare_digest(source,form['source']),'409 Conflict','Edition changed. Reopen the current article.')
        summary=form['summary'].replace('\r\n','\n').strip()
        need(len(summary)<=4000 and '\0' not in summary)
        if not restoring:
            need(summary and summary!=data.get('summary',''),'422 Unprocessable Entity','Provide a changed, nonempty summary.')
            data['summary']=summary
        if isinstance(data.get('toc'),str):data['toc']=json.loads(data['toc'])
        payload={'expected':version,'data':data}
        proof=self.sign('approve',source,payload)
        if form['action']=='preview':
            need(hmac.compare_digest(form['proof'],self.sign('preview',source)),'403 Forbidden','Invalid request.')
            differences=[]
            for key in changed_fields(current['data'],data):
                before=current['data'].get(key)
                after=data.get(key)
                field={'toc':'Table of contents','body':'Article text','published':'Publication date',
                       'cover_version':'Cover version','short_title':'Short title'}.get(key,key.capitalize())
                panels=[]
                for name,value in [('Current',before),('Proposed',after)]:
                    text='<em>Empty</em>' if value in ('',None) else e(value)
                    panels.append(f'<div><h4>{name}</h4><pre tabindex="0" aria-label="{name} · {e(field)}">{text}</pre></div>')
                differences.append(f'<h3>{e(field)}</h3><div class="comparison">{"".join(panels)}</div>')
            need(differences,'422 Unprocessable Entity','These editions have identical content.')
            key,media=self.checked_cover(data)
            cover_note=f'Cover reference: {e(key)}, version {media["version"]}.'
            if restoring:
                cover_note+=' Restoring this edition does not replace image files.'
            elif self.dot and not selected and self.dot['cover'].strip():
                cover_note+=' The cover idea and suggested alt text stay private. Only the summary will change.'
            revise='' if restoring else '<button class="revise" name="action" value="revise">Edit draft</button>'
            return head+nav+f'''<section><small>REVIEW BEFORE PUBLISHING</small><h2>{label}</h2>{''.join(differences)}
<p>{cover_note}</p>
<p>Approval publishes a new edition immediately. Earlier editions remain in history.</p>
<form method="post"><input type="hidden" name="source" value="{source}">
<input type="hidden" name="proof" value="{proof}"><textarea hidden name="summary">{e(summary)}</textarea>
{revise}<button name="action" value="approve">Approve and publish edition {version+1}</button></form></section>'''
        need(hmac.compare_digest(form['proof'],proof),'403 Forbidden','Review the exact changes before approving.')
        if form['action']=='revise':
            need(not restoring)
            return editing(summary,'<p>Changes are still private. Preview your edits before approval.</p>',' · '.join(map(e,propose(edition)['notes'])))
        need(form['action']=='approve')
        self.checked_cover(data)
        try:
            result=self.backend(self.path,payload)
        except Rejected as err:
            if not err.status.startswith('5'):raise
            raise Unconfirmed(version) from None
        except (ValueError,TypeError,KeyError,OSError,http.client.HTTPException):
            raise Unconfirmed(version) from None
        if not (isinstance(result,dict) and result.get('live') is True
                and type(result.get('version')) is int
                and result=={'id':self.article,'version':version+1,'live':True}):
            raise Unconfirmed(version)
        # Only read after the one approved PUT. Never repeat an uncertain write.
        try:
            stored=self.get(0)
            actual=stored['data'].copy()
            if isinstance(actual.get('toc'),str):actual['toc']=json.loads(actual['toc'])
            confirmed=stored['version']==version+1 and actual==data
        except (Rejected,ValueError,TypeError,KeyError,AttributeError,OSError,http.client.HTTPException):
            confirmed=False
        if not confirmed:raise Unconfirmed(version)
        return head+f'<section><h2>Edition {version+1} published</h2><p>The saved article was verified against the publisher.</p><a href="/?version={version+1}">Check published edition {version+1}</a></section>'

    def __call__(self,env,start):
        status='200 OK'
        try:content=self.handle(env)
        except Unconfirmed as err:
            status=err.status
            # Open a known edition via GET, even if a Dot suggestion is now stale.
            content=e(err.reason)+f' <a href="/?version={err.version}">Inspect history from edition {err.version}</a>'
        except Rejected as err:
            status=err.status
            content=e(err.reason)+' <a href="/">Start over</a>'
        except (ValueError,TypeError,KeyError,OSError,http.client.HTTPException):
            status='503 Service Unavailable'
            content='Review unavailable. Check current history before retrying.'
        headers=[('Content-Type','text/html; charset=utf-8'),('Cache-Control','private, no-store'),
                 ('Referrer-Policy','same-origin'),('X-Content-Type-Options','nosniff'),
                 ('Content-Security-Policy',"default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'")]
        if status.startswith('401'):headers.append(('WWW-Authenticate','Basic realm="Dawn private review"'))
        start(status,headers)
        return [page(content).encode()]

def create():
    app=Portal(int(os.environ['ARTICLE']),os.environ['REVIEW_HASH'],int(os.environ['EXPIRES']),os.environ['REVIEW_ORIGIN'])
    if os.environ.get('DOT_REVIEW'):
        app.dot=dot_proposal(base64.b64decode(os.environ['DOT_REVIEW'],validate=True),app.article)
    return app

IMAGE='dawn-editor:session'
DRAFT_SHA='d3ca385e6222845ff8b1f480595a4eac78bec0e4ecd73caa444602b63cb9be61'
TOKEN='/var/lib/dawn-web/publish_token'
DOCKERFILE="""FROM debian:trixie-slim
RUN apt-get update && apt-get install -y --no-install-recommends gunicorn python3 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY --chmod=0644 editor.py drafts.py ./
ENV PYTHONDONTWRITEBYTECODE=1
USER 65532:65532
ENTRYPOINT ["gunicorn","--bind","unix:/access/review.sock","--umask","63","--workers","1","--threads","2","--timeout","30","editor:create()"]
"""

def docker(*args):
    import subprocess
    return subprocess.check_output(['docker',*args],text=True).strip()

def build():
    import tempfile
    draft=Path(__file__).with_name('drafts.py').read_bytes()
    if hashlib.sha256(draft).hexdigest()!=DRAFT_SHA:raise SystemExit('Check drafts.py')
    with tempfile.TemporaryDirectory() as ctx:
        for name,body in [('Dockerfile',DOCKERFILE.encode()),('editor.py',Path(__file__).read_bytes()),('drafts.py',draft)]:
            (Path(ctx)/name).write_bytes(body)
        docker('build','--pull','--tag',IMAGE,ctx)
        return docker('image','inspect','--format','{{.Id}}',IMAGE)

def check_publisher(info):
    cfg=info['Config']
    labels=cfg['Labels']
    if not (info['State']['Running'] and labels.get('com.docker.compose.project')=='dawn-web'
            and labels.get('com.docker.compose.service')=='publisher'
            and 'LISTEN_ADDR=127.0.0.1:8080' in cfg['Env']
            and 'WEB_ORIGIN=https://new.dawnbringer.net' in cfg['Env']
            and not info['HostConfig']['PortBindings']
            and info['HostConfig']['NetworkMode']=='dawn-web_data'
            and list(info['NetworkSettings']['Networks'])==['dawn-web_data']
            and any(m['Source']==TOKEN and m['Destination']=='/run/secrets/publish_token'
                    and not m['RW'] for m in info['Mounts'])):
        raise SystemExit('Expected the isolated staging publisher. Check deployment.')

def launch(image,network,access,uid,gid,article,password,until,origin,token=TOKEN,proposal=''):
    return docker('run','--rm','--detach','--network',network,'--read-only',
        '--user',f'{uid}:{gid}','--cap-drop','ALL','--security-opt','no-new-privileges',
        '--pids-limit','64','--memory','192m','--tmpfs','/tmp:rw,noexec,nosuid,nodev,size=32m,mode=1777',
        '--mount',f'type=bind,src={access},dst=/access',
        '--mount',f'type=bind,src={token},dst=/run/secrets/publish_token,readonly',
        '-e','DOT_REVIEW='+proposal,'-e','ARTICLE='+str(article),'-e','REVIEW_ORIGIN='+origin,
        '-e','EXPIRES='+str(until),'-e','REVIEW_HASH='+hashlib.sha256(password.encode()).hexdigest(),image)

def ready(path,origin):
    import socket
    for _ in range(60):
        try:
            with socket.socket(socket.AF_UNIX) as sock:
                sock.settimeout(2)
                sock.connect(str(path))
                sock.sendall(('GET / HTTP/1.1\r\nHost: '+origin.split('//')[1]+'\r\nConnection: close\r\n\r\n').encode())
                if sock.makefile('rb').readline(128).startswith(b'HTTP/1.1 401 '):return
        except OSError:pass
        time.sleep(.2)
    raise SystemExit('Private authentication check failed')

def main():
    import select,sys,tempfile,signal
    if not (sys.flags.isolated and os.geteuid()==0 and os.isatty(0) and os.isatty(1)
            and len(sys.argv)>=2 and re.fullmatch('[1-9][0-9]{1,8}',sys.argv[1]) and int(sys.argv[1])>10
            and sys.argv[2:] in ([],['--private-origin'],['--dot'],['--private-origin','--dot'])):
        raise SystemExit('Use sudo /usr/bin/python3 -I editor.py ARTICLE_ID [--private-origin] [--dot] in a private terminal')
    uid,gid=int(os.environ.get('SUDO_UID',0)),int(os.environ.get('SUDO_GID',0))
    if uid<=0 or gid<=0:raise SystemExit('Use sudo from a non-root reviewer account')
    os.environ.clear()
    os.environ.update(PATH='/usr/sbin:/usr/bin:/sbin:/bin',HOME='/root',LANG='C.UTF-8',DOCKER_HOST='unix:///var/run/docker.sock')
    os.umask(0o077)
    origin=PRIVATE if '--private-origin' in sys.argv[2:] else LOCAL
    proposal=fetch_dot(int(sys.argv[1])) if '--dot' in sys.argv[2:] else ''
    image=build()
    publisher=docker('ps','--no-trunc','-q','--filter','label=com.docker.compose.project=dawn-web',
                     '--filter','label=com.docker.compose.service=publisher')
    if not re.fullmatch('[0-9a-f]{64}',publisher):raise SystemExit('Expected one staging publisher')
    check_publisher(json.loads(docker('inspect',publisher))[0])
    def stop(*unused):raise SystemExit('Closing review')
    for sig in (signal.SIGHUP,signal.SIGTERM):signal.signal(sig,stop)
    with tempfile.TemporaryDirectory(dir='/run',prefix='dawn-review-') as access:
        os.chown(access,uid,gid)
        password=secrets.token_urlsafe(32)
        until=int(time.time())+3600
        cid=launch(image,'container:'+publisher,access,uid,gid,int(sys.argv[1]),password,until,origin,proposal=proposal)
        try:
            path=Path(access)/'review.sock'
            ready(path,origin)
            print('Private review container',cid[:12],'image',image[:19])
            if origin==LOCAL:print('From your workstation run ssh -NT -o ExitOnForwardFailure=yes -L 127.0.0.1:18765:'+str(path)+' twilight@dawnbringer.net')
            else:print('Private TLS gateway upstream for this reviewer only',path)
            print('Open',origin,'as editor. Session password',password)
            print('Press Enter to close. Expires within one hour.',flush=True)
            if select.select([sys.stdin],[],[],max(0,until-time.time()))[0]:sys.stdin.readline()
        finally:docker('stop','-t','5',cid)

if __name__=='__main__':main()
