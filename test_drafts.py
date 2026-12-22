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

if __name__=='__main__':unittest.main()
