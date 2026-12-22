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

    def test_truthy_flags_are_not_live(self):
        for flag in ['false',1,{},None]:
            self.row['live']=flag
            with self.assertRaises(ValueError):propose(self.row)

if __name__=='__main__':unittest.main()
