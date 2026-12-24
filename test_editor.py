import base64,copy,hashlib,io,json,os,re,secrets,subprocess,tempfile,time,unittest
from unittest.mock import patch
from pathlib import Path
from urllib.parse import urlencode
import editor as ed

def row(v=2):
    return {'id':1113,'version':v,'live':True,'changed':'2026-12-22',
            'data':{'title':'<script>Title</script>','body':'<p>A paragraph with enough material to propose a concise summary.</p>',
                    'cover':'cloud.webp','cover_version':2,'toc':'[]','summary':'' if v==2 else 'Earlier text'}}

def basic(password):
    return 'Basic '+base64.b64encode(('editor:'+password).encode()).decode()

def form(page,action,summary='Reviewed text'):
    data={key:re.search('name="'+key+'" value="([a-f0-9]{64})"',page)[1] for key in ('proof','source')}
    return dict(data,action=action,summary=summary)

class Review(unittest.TestCase):
    def setUp(self):
        self.current=row()
        self.media=2
        self.reads=[]
        self.writes=[]
        self.password=secrets.token_urlsafe()
        self.app=ed.Portal(1113,hashlib.sha256(self.password.encode()).hexdigest(),time.time()+300,backend=self.backend)

    def backend(self,path,data=None):
        self.reads.append(path)
        if path=='media/cloud':return {'version':self.media}
        if path=='articles/1113?version=1':return row(1)
        if path=='articles/1113?version=2' and self.current['version']>2:return row(2)
        self.assertEqual(path,'articles/1113')
        if data is None:return copy.deepcopy(self.current)
        self.assertEqual(data['expected'],self.current['version'])
        self.writes.append(data)
        self.current.update(data=data['data'],version=self.current['version']+1)
        return {'id':1113,'live':True,'version':self.current['version']}

    def req(self,values=None,query='',code=200,**opts):
        body=urlencode(values or {}).encode()
        env={'REQUEST_METHOD':'GET' if values is None else 'POST','PATH_INFO':'/','QUERY_STRING':query,
             'HTTP_HOST':'127.0.0.1:18765','HTTP_AUTHORIZATION':basic(self.password),'HTTP_ORIGIN':ed.LOCAL,
             'CONTENT_TYPE':'application/x-www-form-urlencoded','CONTENT_LENGTH':str(len(body)),'wsgi.input':io.BytesIO(body)}
        info=[]
        page=b''.join(self.app({**env,**opts},lambda status,headers:info.extend([status,dict(headers)]))).decode()
        self.assertEqual(info[0][:3],str(code),page[-500:])
        self.assertIn('no-store',info[1]['Cache-Control'])
        self.assertEqual('same-origin',info[1]['Referrer-Policy'])
        self.assertNotIn(self.password,page)
        self.assertNotIn('<script>',page)
        return page

    def test_illustration_notes_are_read_only(self):
        self.current['data'].update(summary='Already written',body='<img src="/images/intro.png">')
        page=self.req()
        self.assertIn('Check the image dimensions (image 1)',page)
        self.assertIn('Review missing alternative text (image 1)',page)
        self.assertIn('Already written',page)
        self.assertNotIn('Approve and publish',page)
        self.assertEqual(self.reads,['articles/1113'])
        self.assertFalse(self.writes)

    def test_dot_read_only(self):
        proposal=dict(id=1113,title=row()['data']['title'],summary='New summary',rationale='Useful',cover='<script>',alt='A cloud')
        self.app.dot=ed.dot_proposal(json.dumps(proposal).encode(),1113)
        self.req(HTTP_AUTHORIZATION='',code=401)
        self.assertFalse(self.reads)
        page=self.req()
        self.assertEqual(self.reads,['articles/1113','media/cloud'])
        for text in ['New summary','&lt;script&gt;','Cover idea','unapproved']:
            self.assertIn(text,page)
        self.assertNotIn('Cover idea',self.req(query='version=1'))
        preview=self.req(form(page,'preview','New summary'))
        self.assertIn('Approve and publish',preview)
        self.assertFalse(self.writes)
        self.media=3
        self.req(code=409)
        self.media=2
        self.app.dot['title']='Other'
        self.req(code=409)
        self.assertFalse(self.writes)
        for bad in [dict(proposal,id=42),dict(proposal,approve=True),dict(proposal,alt='x'*3000),dict(proposal,summary={},cover='')]:
            with self.assertRaises(ValueError):ed.dot_proposal(json.dumps(bad).encode(),1113)

    def test_dot_edition_guard(self):
        doc=dict(id=1113,title=row()['data']['title'],summary='Revision',rationale='Useful',cover='',alt='')
        self.app.dot=ed.dot_proposal(json.dumps(doc).encode(),1113)
        self.assertIn('Source edition unknown',self.req())
        with self.assertRaises(ValueError):
            ed.dot_proposal(b'{"expected":1,"expected":2,'+json.dumps(doc).encode()[1:],1113)
        for invalid in [True,0,-1,'2',2.0,None,1000000000]:
            with self.assertRaises(ValueError):
                ed.dot_proposal(json.dumps(dict(doc,expected=invalid)).encode(),1113)
        self.app.dot=ed.dot_proposal(json.dumps(dict(doc,expected=2)).encode(),1113)
        page=self.req()
        self.assertIn('prepared for edition 2',page)
        preview=self.req(form(page,'preview'))
        self.current['version']=3
        self.req(code=409)
        self.req(form(preview,'approve'),code=409)
        self.assertFalse(self.writes)
        self.current['version']=2
        self.current['data'].update(cover='linux.webp',cover_version=1)
        with patch.object(self.app,'backend',side_effect=lambda path: {'version':1} if path=='media/linux' else self.current):
            screen=self.req()
            self.assertIn('separate illustration',screen)
            self.assertIn('href="https://new.dawnbringer.net/blog/1113/" target="_blank" rel="noopener noreferrer"',screen)
            self.assertNotIn('<img',screen)
            self.assertFalse(self.writes)

    def test_confirm_reviewed_edition_without_replaying_dot(self):
        self.app.dot=dict(id=1113,title=row()['data']['title'],summary='Approved text',
                          expected=2,rationale='Useful',cover='',alt='')
        page=self.req()
        preview=self.req(form(page,'preview','Approved text'))
        self.assertFalse(self.writes)
        confirmation=self.req(form(preview,'approve','Approved text'))
        self.assertIn('href="/?version=3"',confirmation)
        checked=self.req(query='version=3')
        self.assertIn('Approved text',checked)
        self.assertNotIn('Dot suggestion',checked)
        self.assertIn('href="/?version=2"',checked)
        self.req(code=409)
        self.assertEqual(len(self.writes),1)

    def test_cover_only_session_never_offers_or_accepts_writes(self):
        previous=form(self.req(),'preview')
        for summary in ('','   '):
            self.app.dot=ed.dot_proposal(json.dumps(dict(id=1113,title=row()['data']['title'],
                expected=2,rationale='More specific',summary=summary,cover='A <cloud>',alt='')).encode(),1113)
            for query in ('','version=1','version=2','history=1'):
                page=self.req(query=query)
                self.assertNotIn('<form',page)
                self.assertNotIn('name="proof"',page)
                if not query:
                    self.assertIn('A &lt;cloud&gt;',page)
                    self.assertIn('No alternative text proposed',page)
                    self.assertIn('Cover review only',page)
                else:
                    self.assertIn('<a href="/">Cover idea</a>',page)
                for action in ('preview','approve'):
                    self.req(dict(previous,action=action),query=query,code=405)
            self.assertFalse(self.writes)
            self.assertIn('media/cloud',self.reads)
            self.media=3
            self.req(code=409)
            self.media=2
            self.app.dot['expected']=1
            self.req(code=409)

    def test_laptop_seed_warning(self):
        self.app.dot=dict(id=1113,title=row()['data']['title'],summary='Text',
                          expected=2,rationale='Useful',cover='',alt='')
        for version in (1,2):
            self.current['data'].update(cover='laptop.webp',cover_version=version)
            with patch.object(self.app,'backend',side_effect=lambda path:
                              {'version':version} if path=='media/laptop' else self.current):
                self.assertEqual('separate illustration' in self.req(),version==1)
        self.assertFalse(self.writes)

    def test_review_instructions_match_files(self):
        root=Path(__file__).parent
        for filename in ['editor.py','drafts.py']:
            digest=hashlib.sha256((root/filename).read_bytes()).hexdigest()
            for doc in ['EDITOR.md','README.md']:
                self.assertEqual([digest],re.findall(r'^([0-9a-f]{64})  '+re.escape(filename)+r'$',
                                                     (root/doc).read_text(),re.M))

    def test_history_is_private_and_read_only(self):
        self.req(query='history=1',HTTP_AUTHORIZATION='',code=401)
        self.req({},query='history=1',code=405)
        for query in ('history=0','history=1&version=1','history=1&history=2','history=-1'):
            self.req(query=query,code=400)
        self.assertFalse(self.reads)
        self.assertIn('href="/?history=1"',self.req())
        self.reads.clear()
        page=self.req(query='history=1')
        self.assertIn('Review for rollback 1',page)
        self.assertIn('Earlier text',page)
        self.assertIn('&lt;script&gt;',page)
        self.assertNotIn('name="proof"',page)
        self.assertNotIn('A paragraph with enough',page)
        self.assertEqual(self.reads,['articles/1113','articles/1113?version=1'])
        self.req(query='history=2',code=404)
        self.assertFalse(self.writes)

    def test_history_summarises_rollback_without_disclosing_fields(self):
        old=row(1)
        old['data'].update(body='Never show old source in the index',cover_version=1,
                           toc=[],published='2025-01-01',author='Private name',
                           topics='Private topic',**{'<script>key</script>':'Private value'})
        with patch.object(self.app,'backend',side_effect=[row(),old]) as backend:
            page=self.req(query='history=1')
            self.assertEqual(backend.call_count,2)
            self.assertTrue(all(len(c.args)==1 for c in backend.call_args_list))
        self.assertIn('Different from edition 2',page)
        self.assertIn('summary, article text, cover, publication date, author, category and topics, other metadata',page)
        self.assertIn('does not restore image bytes',page)
        for marker in ('layout and navigation','Private name','Private topic','Private value',
                       'Never show old source','key</script>','<form','name="proof"'):
            self.assertNotIn(marker,page)
        self.assertFalse(self.writes)

    def test_edition_number_must_be_a_positive_integer(self):
        for version in (True,0,-1,'2',1.0,1000000000):
            self.current['version']=version
            self.req(query='history=1',code=409)
        self.assertFalse(self.writes)

    def test_equal_rollback_and_toc_changes(self):
        old=row(1)
        old['data'].update(summary='',toc=[])
        def read(path):
            if path=='media/cloud':return {'version':2}
            return copy.deepcopy(old) if '?' in path else row()
        with patch.object(self.app,'backend',side_effect=read):
            self.assertIn('Same content as edition 2',self.req(query='history=1'))
            old_page=self.req(query='version=1')
            self.assertIn('Same content as edition 2',old_page)
            self.req(form(old_page,'preview'),query='version=1',code=422)
            old['data']['toc']=[['intro','Introduction']]
            self.assertIn('layout and navigation',self.req(query='history=1'))
            review=self.req(query='version=1')
            preview=self.req(form(review,'preview'),query='version=1')
            self.assertIn('Introduction',preview)
            self.assertIn('Restore edition 1',preview)
        self.assertFalse(self.writes)

    def test_history_limits_reads_and_hides_withdrawn_editions(self):
        def read(path):
            version=int(path.split('=')[1]) if '?' in path else 7
            if version==4:raise ed.Rejected('404 Not Found','Missing')
            data=row(version)
            if version==6:
                data['live']=False
                data['data']['summary']='Never show this'
            return data
        with patch.object(self.app,'backend',side_effect=read) as backend:
            page=self.req(query='history=1')
            self.assertEqual(backend.call_count,5)
            self.assertIn('href="/?history=2"',page)
            self.assertNotIn('Never show this',page)
            self.assertEqual(page.count('Unavailable for review'),2)
            self.assertNotIn('href="/?version=6"',page)
            backend.reset_mock()
            page=self.req(query='history=2')
            self.assertEqual(backend.call_count,3)
            self.assertIn('href="/?history=1"',page)
            self.assertNotIn('Older editions',page)
            self.assertIn('Review for rollback 1',page)

    def test_auth(self):
        self.req(HTTP_AUTHORIZATION='',code=401)
        self.req(HTTP_AUTHORIZATION=basic('other'),code=401)
        self.req(HTTP_HOST='new.dawnbringer.net',code=404)
        self.req({},HTTP_ORIGIN=ed.PRIVATE,code=403)
        self.req({},HTTP_ORIGIN='',code=403)
        self.req({},HTTP_ORIGIN='null',code=403)
        self.req(query='version=1&version=2',code=400)
        self.req(query='article=1234',code=400)
        self.app.until=0
        self.req(code=403)
        self.assertFalse(self.reads)

    def test_return_to_edit_preserves_draft_without_a_write(self):
        for origin in (ed.LOCAL,ed.PRIVATE):
            with self.subTest(origin=origin):
                self.setUp()
                self.app.origin=origin
                def request(values=None,**options):
                    return self.req(values,HTTP_HOST=origin.split('//')[1],HTTP_ORIGIN=origin,**options)
                draft='First paragraph\r\n</textarea> & <script>'
                first=request()
                first_preview=request(form(first,'preview',draft))
                self.assertIn('value="revise"',first_preview)
                request(form(first,'revise',draft),code=403)
                request(form(first_preview,'revise','Different'),code=403)
                returned=request(form(first_preview,'revise',draft))
                self.assertIn('First paragraph\n&lt;/textarea&gt; &amp; &lt;script&gt;',returned)
                self.assertIn('Preview changes',returned)
                self.assertNotIn('value="approve"',returned)
                request(form(returned,'approve','Reviewed again'),code=403)
                new=request(form(returned,'preview','Reviewed again'))
                self.assertIn('Reviewed again',new)
                self.assertFalse(self.writes)
                request(form(new,'approve','Reviewed again'))
                self.assertEqual(len(self.writes),1)
                self.assertEqual(self.writes[0]['data']['summary'],'Reviewed again')
                request(form(first_preview,'revise',draft),code=409)

    def test_rollback_cannot_be_edited(self):
        q='version=1'
        old=self.req(query=q)
        preview=self.req(form(old,'preview'),q)
        self.assertNotIn('value="revise"',preview)
        self.req(form(preview,'revise'),q,code=400)
        self.assertFalse(self.writes)

    def test_review(self):
        page=self.req()
        self.assertIn('A paragraph with enough',page)
        self.req(form(page,'approve'),code=403)
        draft='First\r\n</textarea><script>'
        preview=self.req(form(page,'preview',draft))
        self.assertIn('&lt;/textarea&gt;',preview)
        self.assertIn('aria-label="Current · Summary"><em>Empty</em>',preview)
        self.assertIn('aria-label="Proposed · Summary">First',preview)
        self.assertEqual(preview.count('class="comparison"'),1)
        self.req(form(preview,'approve','Substitution'),code=403)
        self.assertFalse(self.writes)
        approval=form(preview,'approve',draft)
        self.assertIn('Edition 3 published',self.req(approval))
        self.req(approval,code=409)
        self.assertEqual(len(self.writes),1)
        self.assertEqual(self.writes[0]['data'],dict(row()['data'],summary=draft.replace('\r',''),toc=[]))

    def test_restore(self):
        q='version=1'
        old=self.req(query=q)
        self.assertIn('Restore edition 1',old)
        preview=self.req(form(old,'preview'),q)
        self.assertIn('Earlier text',preview)
        self.assertFalse(self.writes)
        self.req(form(preview,'approve'),code=409)
        self.req(form(preview,'approve'),q)
        self.assertEqual(self.writes,[{'expected':2,'data':dict(row(1)['data'],toc=[])}])

    def test_verify_accepted_write(self):
        for fault in ('changed','media','version','withdrawn','timeout','encoded'):
            with self.subTest(fault=fault):
                self.current=row()
                self.writes=[]
                preview=self.req(form(self.req(),'preview','Approved'))
                def adapter(path,data=None):
                    result=self.backend(path,data)
                    if data is None and self.writes:
                        if fault=='changed':result['data']['summary']='different'
                        if fault=='media':result['data']['cover_version']=3
                        if fault=='version':result['version']+=1
                        if fault=='withdrawn':result['live']=False
                        if fault=='timeout':raise TimeoutError()
                        if fault=='encoded':result['data']['toc']='[]'
                    return result
                with patch.object(self.app,'backend',side_effect=adapter):
                    screen=self.req(form(preview,'approve','Approved'),code=200 if fault=='encoded' else 502)
                self.assertEqual(len(self.writes),1)
                self.assertEqual(self.reads[-1],'articles/1113')
                if fault=='encoded':self.assertIn('verified against the publisher',screen)
                else:
                    self.assertIn('Do not resubmit',screen)
                    self.assertNotIn('published</h2>',screen)
                    self.assertNotIn('different',screen)

    def test_uncertain_acknowledgement_never_invites_replay(self):
        for fault in ('timeout','gateway','invalid-live','lost-response','invalid-json'):
            with self.subTest(fault=fault):
                self.current=row()
                self.writes=[]
                self.app.dot=dict(id=1113,title=row()['data']['title'],expected=2,summary='Reviewed',
                                  rationale='Shorter',cover='',alt='')
                preview=self.req(form(self.req(),'preview'))
                def adapter(path,data=None):
                    result=self.backend(path,data)
                    if data is not None:
                        if fault=='timeout':raise TimeoutError()
                        if fault=='gateway':raise ed.Rejected('502 Bad Gateway','untrusted')
                        if fault=='invalid-json':raise ValueError()
                        if fault=='invalid-live':result['live']=1
                        if fault=='lost-response':return None
                    return result
                with patch.object(self.app,'backend',side_effect=adapter):
                    page=self.req(form(preview,'approve'),code=502)
                self.assertIn('Do not resubmit',page)
                self.assertIn('href="/?version=2"',page)
                for marker in ('Start over','<form','untrusted','published</h2>'):self.assertNotIn(marker,page)
                self.assertIn('href="/?version=3"',self.req(query='version=2'))
                self.assertEqual(len(self.writes),1)

    def test_cover_is_checked_before_offering_approval(self):
        for query in ('','version=1'):
            page=self.req(query=query)
            for value in (True,2.0,'2',None,3):
                self.media=value
                result=self.req(form(page,'preview'),query,code=409)
                self.assertNotIn('Approve and publish',result)
                self.assertNotIn('name="proof"',result)
            self.media=2
            preview=self.req(form(page,'preview'),query)
            self.assertIn('Cover reference: cloud, version 2.',preview)
            if query:self.assertIn('does not replace image files',preview)
            self.media=3
            self.req(form(preview,'approve'),query,code=409)
            self.media=2
        self.assertFalse(self.writes)

    def test_mixed_dot_preview_separates_cover_from_summary(self):
        self.app.dot=dict(id=1113,title=row()['data']['title'],expected=2,summary='Reviewed text',
                          rationale='Shorter',cover='Private concept',alt='Private caption')
        preview=self.req(form(self.req(),'preview'))
        self.assertIn('Only the summary will change',preview)
        self.assertNotIn('Private concept',preview)
        self.assertNotIn('Private caption',preview)
        self.assertFalse(self.writes)
        self.req(form(preview,'approve'))
        self.assertEqual(len(self.writes),1)
        self.assertEqual(self.writes[0]['data'],dict(row()['data'],summary='Reviewed text',toc=[]))

    def test_conflict(self):
        preview=self.req(form(self.req(),'preview'))
        self.media=5
        self.req(form(preview,'approve'),code=409)
        self.media=2
        self.current['data']['body']='Edited'
        self.req(form(preview,'approve'),code=409)
        self.current['live']=False
        self.req(code=409)
        self.assertFalse(self.writes)

    def test_boundary(self):
        info={'State':{'Running':True},'Config':{'Labels':{'com.docker.compose.project':'dawn-web',
              'com.docker.compose.service':'publisher'},'Env':['LISTEN_ADDR=127.0.0.1:8080','WEB_ORIGIN=https://new.dawnbringer.net']},
              'Mounts':[{'Source':ed.TOKEN,'Destination':'/run/secrets/publish_token','RW':False}],
              'HostConfig':{'PortBindings':{},'NetworkMode':'dawn-web_data'},'NetworkSettings':{'Networks':{'dawn-web_data':{}}}}
        ed.check_publisher(info)
        info['HostConfig']['PortBindings']={'8080/tcp':[{}]}
        with self.assertRaises(SystemExit):ed.check_publisher(info)
        info['HostConfig']['PortBindings']={}
        info['Config']['Env'][1]='WEB_ORIGIN=https://dawnbringer.net'
        with self.assertRaises(SystemExit):ed.check_publisher(info)

def smoke():
    image=ed.build()
    with tempfile.TemporaryDirectory() as tmp:
        token=Path(tmp)/'token'
        token.write_text('a'*64)
        token.chmod(0o444)
        access=Path(tmp)/'access'
        access.mkdir()
        password=secrets.token_urlsafe()
        cid=ed.launch(image,'none',str(access),os.getuid(),os.getgid(),1113,password,int(time.time())+120,ed.LOCAL,str(token))
        try:
            sock=access/'review.sock'
            ed.ready(sock,ed.LOCAL)
            assert not ed.docker('port',cid)
            assert ed.docker('inspect','--format','{{.HostConfig.ReadonlyRootfs}}',cid)=='true'
            fixture="""
from http.server import BaseHTTPRequestHandler,HTTPServer
import json
class Backend(BaseHTTPRequestHandler):
    def do_GET(self):
        assert self.headers['Authorization']=='Bearer '+'a'*64
        assert self.path in ('/v1/articles/1113','/v1/articles/1113?version=1')
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(OLD if self.path.endswith("?version=1") else ROW).encode())
HTTPServer(('127.0.0.1',8080),Backend).serve_forever()
"""
            ed.docker('exec','-d',cid,'python3','-c','ROW='+repr(row())+'\nOLD='+repr(row(1))+'\n'+fixture)
            for _ in range(10):
                out=subprocess.run(['curl','-qfs','--max-time','3','--unix-socket',str(sock),'-u','editor:'+password,ed.LOCAL+'/'],
                                   capture_output=True,text=True)
                if out.returncode==0:break
                time.sleep(.25)
            assert 'Preview changes' in out.stdout and 'a'*64 not in out.stdout and '<script>' not in out.stdout
            history=subprocess.check_output(['curl','-qfs','--max-time','4','--unix-socket',str(sock),
                '-u','editor:'+password,ed.LOCAL+'/?history=1'],text=True)
            assert 'Review for rollback 1' in history and 'Earlier text' in history
            assert 'Different from edition 2</b> · summary' in history
            assert 'a'*64 not in history and '<script>' not in history and '<form' not in history
            print('Isolated review, history, authorization and fixture publisher passed')
        finally:ed.docker('stop','-t','5',cid)

if __name__=='__main__':smoke()
