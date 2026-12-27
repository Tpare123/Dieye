import sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
import pymupdf as fitz
import engine,planning,preview,layout
from test_word import fixture

class PreviewCheck(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.source=self.root/'test.pdf'
        with fitz.open() as d:
            for i in range(9):
                p=d.new_page()
                p.insert_text((40,70),f'Test page {i}',fontsize=17)
                p.insert_text((40,700),f'Footer {i}',fontsize=16)
            d.save(self.source)
        self.events=[]
        self.meta=preview.index(self.source,self.root,lambda **event:self.events.append(event))

    def test_index_and_switch_never_create_outputs(self):
        self.assertTrue(any(e.get('first',{}).get('partial') for e in self.events))
        self.assertTrue(any(e.get('indexed') for e in self.events))
        for method in ('auto','nup','trim','blocks','flow','mix'):
            r=preview.estimate(self.meta,dict(method=method,mode='save',style='fixed',floor=7.5,margin=7,
                fmt='pdf',compression='off',image_dpi=200,image_quality=85))
            v=preview.Pages(r)
            self.assertEqual(len(v),r['output_pages'])
            self.assertIn('Test',v[0].get_text())
            v.close()
        self.assertEqual(list(self.root.iterdir()),[self.source])

    def test_combined_export_and_single(self):
        mix=dict(n=2,trim=True,close=True,orient=2,keep='1,4-5',gap=3)
        r=engine.prepare(self.source,self.root/'work',method='mix',mix=mix)
        self.assertEqual(r['method'],'mix')
        self.assertEqual([m['source_page'] for m in r['pages'] if m.get('single')],[1,4,5])
        self.assertTrue(all('render_difference' in m for m in r['pages']))
        self.assertLess(r['output_pages'],9)
        with fitz.open(r['preview']) as out:
            self.assertEqual(out[1].rect.width,842)
            self.assertIn('Test page 8',out[-1].get_text())

    def test_source_change_blocks_export(self):
        self.source.write_bytes(b'changed')
        with self.assertRaisesRegex(layout.NeedsReview,'原件'):
            engine.prepare(self.source,self.root/'work',cached=self.meta)

    def test_baseline_change_blocks_export(self):
        doc=self.root/'simple.docx';fixture(doc)
        self.assertTrue(preview.excerpt(doc))
        self.meta['input_sha256']=engine.core.digest(doc)
        self.source.write_bytes(b'changed')
        with self.assertRaisesRegex(layout.NeedsReview,'缓存'):
            engine.prepare(doc,self.root/'work',cached=self.meta)

    def test_manual_grid_respects_requested_count(self):
        for n in (1,2,4,6,9):
            mix=dict(n=n,manual=True,trim=False,close=False,gap=2)
            result=engine.prepare(self.source,self.root/str(n),method='mix',mix=mix,floor=24)
            self.assertEqual(result['output_pages'],(9+n-1)//n)
            self.assertTrue(all('render_difference' in m for m in result['pages']))
    def test_section_mapping_preview_export(self):
        mix=dict(n=2,ranges=[[6,8,3],[3,5,2]],keep='9',flow=True)
        opts=dict(method='mix',mix=mix,mode='save',floor=7.5,margin=7,style='fixed',fmt='pdf',
                  compression='off',image_dpi=200,image_quality=85)
        result=preview.estimate(self.meta,opts)
        expected=[(1,1),(2,1),(3,2),(4,2),(5,3),(6,4),(7,4),(8,4),(9,5)]
        exported=engine.prepare(self.source,self.root/'segments',**opts)
        for item in (result,exported):
            self.assertEqual(list(dict.fromkeys((m['source_page'],m['output_page']) for m in item['pages'])),expected)
        pages=preview.Pages(result)
        try:
            with fitz.open(exported['preview']) as pdf:
                self.assertEqual([p.rect for p in pdf],[pages[i].rect for i in range(len(pages))])
        finally:pages.close()
        for rules in ([[3,5,2],[5,7,3]],[[1,10,2]],[[6,4,3]],[[1,9,4]],[[1,3,100]]):
            with self.assertRaises(ValueError):list(planning.sections(dict(keep='9',ranges=rules),9,False))

    def test_keep_ranges(self):
        self.assertEqual(planning.singles('1，3-5',7),{0,2,3,4})
        for token in ('9','2-1','0','-3','a'):
            with self.assertRaises(ValueError):planning.singles(token,7)
