import copy
import unittest
from drafts import propose

class EditorialTest(unittest.TestCase):
    def setUp(self):
        self.text='This is an introductory sentence with sufficient context for a reader.'
        self.row=dict(id=1113,live=True,version=2,data=dict(summary='',body='<p>'+self.text+' Later.</p>'))

    def test_revision(self):
        old=copy.deepcopy(self.row)
        suggestion=propose(self.row)
        self.assertEqual(self.row,old)
        self.assertEqual(suggestion['proposal'],{'summary':self.text})
        self.assertNotIn('data',suggestion)
        self.row['version']+=1
        self.assertNotEqual(propose(self.row)['source_sha256'],suggestion['source_sha256'])

    def test_preserve(self):
        self.row['data']['summary']='Existing introduction'
        self.assertFalse(propose(self.row)['proposal'])
        self.row['live']=False
        with self.assertRaises(ValueError):propose(self.row)

    def test_omit(self):
        for text in ['<code>'+self.text+'</code>','token '+self.text,'<script>'+self.text+'</script>']:
            self.row['data']['body']='<p>'+text+'</p>'
            self.assertFalse(propose(self.row)['proposal'])

    def test_only_visible_prose(self):
        for hidden in ['<div hidden><p>{}</p></div>', '<p aria-hidden="true">{}</p>',
                       '<p><span style="display: none">{}</span></p>',
                       '<p><kbd>{}</kbd></p>', '<div hidden><div></div><p>{}</p></div>',
                       '<blockquote><p>{}</p></blockquote>', '<p><s>{}</s></p>']:
            self.row['data']['body']=hidden.format('Hidden '+self.text)+'<p>'+self.text+'</p>'
            self.assertEqual(propose(self.row)['proposal'],{'summary':self.text},hidden)

    def test_existing_summary_image_review_and_privacy(self):
        self.row['data'].update(summary='Preserve me',body=(
            '<img src="https://invalid.example/private" alt="sensitive" width="100" height="100">'
            '<amp-img src="/images/photo.png" height="0"></amp-img>'
            '<img src="/static/archive.jpg" alt="" width="50" height="80">'
            '<amp-img src="/media/photo/v3.webp"></amp-img>'
            '<img src="data:image/webp;base64,QQ==" width="1" height="1" alt="">'))
        old=copy.deepcopy(self.row)
        suggestion=propose(self.row)
        self.assertEqual(self.row,old)
        self.assertEqual(suggestion['proposal'],{})
        self.assertEqual(suggestion['notes'],[
            'Check the image source or replace it with versioned media (image 1)',
            'Check the image dimensions (image 2)',
            'Review missing alternative text (image 2)'])
        for text in ['private','sensitive','QQ==','invalid.example']:
            self.assertNotIn(text,str(suggestion))

    def test_many_images_are_bounded_and_do_not_join_sentences(self):
        self.row['data']['body']='<p>This is an incomplete sentence with a missing <img> statement here.</p>'+'<img>'*10+'<p>'+self.text+'</p>'
        item=propose(self.row)
        self.assertEqual(item['proposal'],{'summary':self.text})
        self.assertEqual(len(item['notes']),2)
        self.assertTrue(all('1, 2, 3, 4 and 7 more' in note for note in item['notes']))

    def test_media_review_does_not_guess_at_the_database(self):
        for src in ['/media/logo/v0.webp','/static/%2e%2e/file.png','//elsewhere/image.png','']:
            with self.subTest(src=src):
                self.row['data'].update(summary='Existing',body='<img width="200" height="100" alt="" src="'+src+'">')
                self.assertIn('image source',propose(self.row)['notes'][0])

    def test_relative_dates_never_become_archive_summaries(self):
        for phrase in ('TODAY','yesterday','next week','Two years ago','at the moment','currently','this month','last night','tomorrow'):
            with self.subTest(phrase=phrase):
                self.row['data']['body']='<p>'+phrase+' this version reached the end of its support period.</p><p>'+self.text+'</p>'
                item=propose(self.row)
                self.assertEqual(item['proposal'],{'summary':self.text})
                self.assertEqual(item['notes'].count('Check time-sensitive wording against the original publication date'),1)
        self.row['data']['body']='<p>In 2015 the migration happened after many months of preparation.</p>'
        self.assertIn('summary',propose(self.row)['proposal'])

    def test_local_link_review_is_private_and_never_fetches(self):
        self.row['data'].update(summary='Existing',body=(
            '<a href="#later">Later</a><a href="#Two%20words">Label</a>'
            '<a href="#private-id">Broken</a><a href="/blog/1113/old/#other">Other article</a>'
            '<a href="https://invalid.example/path?private-id">Offsite</a><a href="#">Placeholder</a>'
            '<h2 id="later">Title</h2><a name="Two words"></a>'
            '<h2 id="duplicate">First</h2><p id="duplicate">Next</p><a href="#duplicate">Duplicate</a>'))
        item=propose(self.row)
        self.assertFalse(item['proposal'])
        self.assertEqual(item['notes'],['Check missing in-page link targets (link 3, 6)',
                                        'Check ambiguous in-page link targets (link 7)'])
        for text in ['private-id','invalid.example','duplicate']:self.assertNotIn(text,str(item))

    def test_link_review_bounded(self):
        self.row['data'].update(body='<a href="#lost">Broken</a>'*21,summary='Existing')
        self.assertEqual(propose(self.row)['notes'],['Check missing in-page link targets (link 1, 2, 3, 4 and 17 more)'])

    def test_truthy_flags_are_not_live(self):
        for flag in ['false',1,{},None]:
            self.row['live']=flag
            with self.assertRaises(ValueError):propose(self.row)

from proposal import prepare_summary, prepare, validate, retry_decision, digest


class DraftTests(unittest.TestCase):
    def setUp(self):
        self.cover = dict(asset='a'*32,sha256='b'*64,alt='A mail gateway',licence='Original')
        self.args = dict(article_id=1114,edition=2,media_revision=3,
                         fields=dict(summary='Mail policy guide',cover=self.cover),
                         rationale='Clarify scope',provenance='Editorial fixture',key='c'*32)
        self.source = (2,3)
        self.asset = dict(sha256='b'*64,validated=True,mime='image/webp')

    def check(self, proposal):
        return validate(proposal,current=lambda article:self.source,
                        private_cover=lambda article,asset:self.asset)

    def test_digest_and_retry(self):
        proposal = prepare(**self.args)
        checked = self.check(proposal)
        self.assertEqual(checked['body']['kind'],'combined')
        self.assertEqual(retry_decision(None,checked),'insert')
        self.assertEqual(retry_decision(proposal['digest'],checked),'return-existing')
        with self.assertRaises(ValueError):
            retry_decision('d'*64,checked)

    def test_does_not_accept_control_fields(self):
        for k in ('publish','approved','reviewer','rollback','delete','body','path'):
            with self.assertRaises(ValueError):
                prepare(**dict(self.args,fields={k:'yes'}))
        with self.assertRaises(ValueError):
            self.check(dict(prepare(**self.args),publish=True))

    def test_stale(self):
        for source in (None,(3,3),(2,4)):
            self.source=source
            with self.assertRaises(ValueError):
                self.check(prepare(**self.args))

    def test_invalid_asset(self):
        for bad in (None,dict(self.asset,mime='text/html'),dict(self.asset,validated=False),
                    dict(self.asset,sha256='a'*64)):
            self.asset=bad
            with self.assertRaises(ValueError):
                self.check(prepare(**self.args))

    def test_untrusted_markup(self):
        for text in ('<script>','x\x00',' ','x'*501):
            with self.assertRaises(ValueError):
                prepare(**dict(self.args,fields={'summary':text}))

    def test_tampering(self):
        proposal=prepare(**self.args)
        proposal['body']['fields']['cover']['alt']='Another image'
        with self.assertRaises(ValueError):
            self.check(proposal)
        proposal['body']['kind']='publish'
        proposal['digest']=digest(proposal['body'])
        with self.assertRaises(ValueError):
            self.check(proposal)

    def test_missing_provenance_and_external_asset(self):
        with self.assertRaises(ValueError):
            prepare(**dict(self.args,provenance=''))
        self.cover['asset']='https://example.test/image'
        with self.assertRaises(ValueError):
            prepare(**self.args)

    def test_copy_only(self):
        self.asset=None
        checked=self.check(prepare(**dict(self.args,fields={'title':'New title'})))
        self.assertEqual(checked['body']['kind'],'copy')


    def test_summary_adapter(self):
        row=dict(id=1114,live=True,version=2,data=dict(summary='',body='<p>This is a sufficiently detailed opening sentence for review.</p>'))
        proposal=prepare_summary(row,media_revision=3,rationale='Summary missing',
                                 provenance='Existing introduction',key='c'*32)
        checked=self.check(proposal)
        self.assertEqual(set(checked['body']['fields']),{'summary'})
        row['data']['summary']='Existing summary'
        with self.assertRaises(ValueError):
            prepare_summary(row,media_revision=3,rationale='Summary missing',
                            provenance='Existing introduction',key='c'*32)

    def test_comparison(self):
        from proposal import comparison
        row=dict(id=1114,live=True,version=2,data=dict(summary='<old & text>',
                 cover='hidden-name.webp',cover_version=3))
        html=comparison(prepare(**self.args),source=row,private_cover=lambda *_:self.asset)
        self.assertIn('&lt;old &amp; text&gt;',html)
        for expected in ('Mail policy guide','A mail gateway','Original','Cover revision 3'):
            self.assertIn(expected,html)
        for hidden in ('hidden-name','<form','<img',self.cover['asset'],self.args['key']):
            self.assertNotIn(hidden,html)
        self.assertEqual(row['data']['summary'],'<old & text>')

    def test_comparison_refuses_invalid_source(self):
        from proposal import comparison
        row=dict(id=1114,live=True,version=2,data=dict(cover_version=3,title='Unchanged'))
        for changes in (dict(id=1115),dict(live=False),dict(version=3),dict(data={}),dict(version=True)):
            with self.assertRaises(ValueError):
                comparison(prepare(**self.args),source=dict(row,**changes),private_cover=lambda *_:self.asset)
        with self.assertRaises(ValueError):
            comparison(prepare(**dict(self.args,fields={'title':'Unchanged'})),
                       source=row,private_cover=lambda *_:None)

    def test_reserved_and_out_of_range_ids(self):
        for article_id in (0,1,9,10,True,'1114',1000000000):
            with self.assertRaises(ValueError):
                prepare(**dict(self.args,article_id=article_id))
        for article_id in (11,999999999):
            self.assertEqual(prepare(**dict(self.args,article_id=article_id))['body']['article_id'],article_id)

    def test_decision_is_metadata_only(self):
        from datetime import datetime, timezone
        from proposal import decision
        envelope=prepare(**self.args)
        pending=dict(draft='f'*32,version=4,state='pending_review',envelope=envelope)
        request=dict(draft='f'*32,version=4,digest=envelope['digest'],action='approve')
        args=dict(session=object(),reviewer_identity=lambda session:'human_1',
                  article_owner=lambda article:'human_1',pending=pending,
                  current=lambda _:self.source,private_cover=lambda *_:self.asset,
                  now=datetime(2026,12,23,tzinfo=timezone.utc))
        for action,state in [('approve','approved'),('reject','rejected')]:
            detail=decision(dict(request,action=action),**args)
            self.assertEqual(detail['state'],state)
            self.assertEqual(detail['reviewer'],'human_1')
            self.assertEqual((detail['edition'],detail['media_revision']),(2,3))
            self.assertNotIn('fields',detail)
            self.assertNotIn('rationale',detail)
            self.assertNotIn(self.cover['asset'],str(detail))
        self.assertEqual(pending['state'],'pending_review')
        for change in (dict(version=3),dict(draft='0'*32),dict(digest='0'*64),
                       dict(action='publish'),dict(reviewer='forged'),dict(version=True)):
            with self.assertRaises(ValueError):
                decision(dict(request,**change),**args)
        for state in ('rejected','approved','stale','published','prepared','failed'):
            with self.assertRaises(ValueError):
                decision(request,**dict(args,pending=dict(pending,state=state)))
        with self.assertRaises(PermissionError):
            decision(request,**dict(args,reviewer_identity=lambda session:None))
        with self.assertRaises(ValueError):
            decision(request,**dict(args,private_cover=lambda *_:None))
        self.source=(2,4)
        with self.assertRaises(ValueError):
            decision(request,**args)

    def test_decision_requires_current_article_owner_before_private_lookups(self):
        from datetime import datetime, timezone
        from proposal import decision
        envelope = prepare(**self.args)
        pending = dict(draft='f'*32,version=4,state='pending_review',envelope=envelope)
        request = dict(draft='f'*32,version=4,digest=envelope['digest'],action='approve')
        lookups=[]
        def unavailable(*_):
            self.fail('Unauthorized human must not reach source or private media')
        def owner_lookup(article):
            lookups.append(article)
            return owner
        base=dict(session=object(),reviewer_identity=lambda session:'human_1',
                  article_owner=owner_lookup,pending=pending,current=unavailable,
                  private_cover=unavailable,now=datetime(2026,12,23,tzinfo=timezone.utc))
        for owner in (None,'','human_2',True,'Human_1','x'*65):
            # Reject is an owner decision too. A changed assignment cannot reuse
            # a comparison from before the ownership transfer.
            for action in ('approve','reject'):
                with self.subTest(owner=owner,action=action):
                    with self.assertRaises(PermissionError):
                        decision(dict(request,action=action),**base)
        self.assertEqual(lookups,[self.args['article_id']]*12)
        owner='human_1'
        detail=decision(request,**dict(base,current=lambda _:self.source,
                        private_cover=lambda *_:self.asset))
        self.assertEqual(detail['reviewer'],'human_1')
        self.assertEqual(pending['state'],'pending_review')
        self.assertNotIn('owner',detail)

class SharedUpdaterFrameworkSourceTests(unittest.TestCase):
    def test_exact_common_policy_and_role_fixture(self):
        import pathlib, re, subprocess, sys
        root=pathlib.Path(__file__).resolve().parent
        env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8','DAWN_TEST_FAMILY_WRAPPER':str(root/'install-app-source-fixed-retry.sh')}
        for flags in (['-I','-B'],['-I','-OB']):
            with self.subTest(flags=flags):
                result=subprocess.run([sys.executable,*flags,'-m','unittest','discover','-s',str(root/'updater-framework-held'),'-p','test_*.py'],cwd=root,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=60,check=False)
                self.assertEqual(result.returncode,0,result.stdout[-12000:])
                self.assertRegex(result.stdout,r'(?m)^Ran 43 tests in [0-9.]+s$')
                self.assertRegex(result.stdout,r'(?m)^OK$')
                self.assertNotRegex(result.stdout,r'(?im)skipped|expected failures|unexpected successes')

if __name__=='__main__':unittest.main()
