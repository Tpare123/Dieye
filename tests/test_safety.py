import sys,tempfile,unittest,copy,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from engine import *
from layout import inspect,compose,candidates,check_map

class Safety(unittest.TestCase):
    def setUp(self):
        self.dir=tempfile.TemporaryDirectory()
        self.root=Path(self.dir.name);self.source=self.root/'中文 文件.pdf'
        with fitz.open() as d:
            for i in range(5):
                p=d.new_page()
                for j in range(3):p.insert_text((50,50+315*j),f'Original {i}:{j}',fontsize=13)
                p.draw_line((25,85),(350,85),color=(.94,.94,.94),width=.5)
            d.save(self.source)
            self.plan=candidates([inspect(p) for p in d],'blocks',7.5,7)[0][0]
        self.out=self.root/'test.pdf'
        compose(self.source,self.plan,self.out)
    def tearDown(self):self.dir.cleanup()
    def test_block_savings(self):
        with fitz.open(self.source) as a,fitz.open(self.out) as b:
            check_map(a,b,self.plan)
            self.assertEqual(''.join(lay.text(p) for p in a),''.join(lay.text(p) for p in b))
            self.assertLess(len(b),math.ceil(len(a)/2))
    def test_bad_map(self):
        with fitz.open(self.source) as a,fitz.open(self.out) as b:
            for action in ('duplicate','omit','order','cut'):
                bad=copy.deepcopy(self.plan);m=bad['pages']
                if action=='duplicate':m.insert(0,m[0])
                if action=='omit':m[:]=[e for e in m if e['source_page']!=3]
                if action=='order':m[0],m[-1]=m[-1],m[0]
                if action=='cut':m[0]['clip'][0]+=48
                with self.assertRaises(NeedsReview,msg=action):check_map(a,b,bad)
    def test_bad_content(self):
        for word in ['Origina 0:0','rOiginal 0:0','Original 0:00']:
            with fitz.open(self.source) as a,fitz.open(self.out) as b:
                p=a[0];p.add_redact_annot(p.search_for('Original 0:0')[0]);p.apply_redactions()
                p.insert_text((50,50),word,fontsize=13)
                with self.assertRaises(NeedsReview):check_map(a,b,self.plan)
    def test_guarded_publish(self):
        res=prepare(self.source,self.root/'work',method='blocks')
        first=publish(res)
        self.assertEqual(Path(first['output']).parent,self.source.parent)
        other=self.root/'中文目录'
        out=publish(res,other)
        self.assertEqual(Path(out['output']).parent,other)
        self.assertNotEqual(out['output'],publish(res,other)['output'])
        with self.assertRaises(OSError):publish(res,self.source)
        Path(res['artifact']).write_bytes(b'changed')
        with self.assertRaises(NeedsReview):publish(res,other)
        self.assertFalse(list(other.glob('*.part')))
    def test_rotated_and_odd(self):
        with fitz.open(self.source) as d:
            d[1].set_rotation(90);d.save(self.root/'rotated.pdf')
        r=prepare(self.root/'rotated.pdf',self.root/'work',method='nup',floor=5)
        self.assertEqual(len(r['pages']),5,r['plan'])
        self.assertIn(r['output_pages'],(2,3))
    def test_small_type_edge(self):
        with fitz.open() as d:
            for i in range(3):
                p=d.new_page()
                p.insert_text((1,20),'tiny',fontsize=5)
                p.draw_line((1,821),(594,821),color=(.96,.96,.96),width=.3)
            d.save(self.root/'small.pdf')
        r=prepare(self.root/'small.pdf',self.root/'work')
        self.assertEqual(r['method'],'original')
    def test_locked(self):
        with fitz.open(self.source) as d:
            d.save(self.root/'locked.pdf',encryption=fitz.PDF_ENCRYPT_AES_256,owner_pw='testowner',user_pw='test')
        with self.assertRaises(NeedsReview):prepare(self.root/'locked.pdf',self.root/'work')

if __name__=='__main__':unittest.main()
