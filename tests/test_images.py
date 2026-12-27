"""Compression regressions on native PDF images and generated Word drawing parts."""
from pathlib import Path
import sys,tempfile,unittest
from io import BytesIO
from zipfile import ZipFile
from PIL import Image
import pymupdf as fitz
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from image_options import settings,apply
from wordout import Writer

class Images(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.d=Path(self.tmp.name)
        self.im=Image.effect_noise((1080,720),40).convert('RGB')
        w=Writer(self.d/'a.docx',12)
        w.para('Do not change my words')
        w.picture(self.im,216,144);w.section(595,842,15,True);w.finish()
        buf=BytesIO();self.im.save(buf,'PNG')
        with fitz.open() as d:
            p=d.new_page();p.insert_text((20,50),'Do not change my words')
            xref=p.insert_image(fitz.Rect(15,110,231,254),stream=buf.getvalue())
            # Use DeviceRGB as produced by the bundled Writer PDF exporter.
            d.xref_set_key(xref,'ColorSpace','/DeviceRGB')
            d.save(self.d/'a.pdf')
    def tearDown(self):self.tmp.cleanup()
    def check(self,ext,key):
        src=self.d/('a.'+ext)
        cfg=settings(key,120,65)
        out=self.d/(ext+key);out.mkdir()
        old=src.read_bytes()
        result=apply(src,out,cfg,lambda x:None)
        self.assertEqual(src.read_bytes(),old)
        if key=='off':self.assertEqual(src,result)
        if key not in ('off','lossless'):
            self.assertTrue(cfg['applied'],cfg)
            self.assertLess(result.stat().st_size,len(old))
        if ext=='pdf':
            with fitz.open(result) as d:
                self.assertEqual(d[0].get_text().strip(),'Do not change my words')
                pix=fitz.Pixmap(d,d[0].get_images()[0][0])
                im=Image.frombytes('RGB',(pix.width,pix.height),pix.samples)
        else:
            with ZipFile(result) as z,ZipFile(src) as original:
                self.assertEqual(z.read('word/document.xml'),original.read('word/document.xml'))
                n=next(n for n in z.namelist() if n.startswith('word/media/'))
                self.assertIn(n[5:].encode(),z.read('word/_rels/document.xml.rels'))
                im=Image.open(BytesIO(z.read(n)))
        if key in ('off','lossless'):self.assertEqual(self.im.tobytes(),im.tobytes())
        else:self.assertEqual(im.size,(cfg['dpi']*3,cfg['dpi']*2))
    def test_word(self):
        for key in ('off','lossless','print','balanced','small','custom'):
            with self.subTest(key=key):self.check('docx',key)
    def test_pdf(self):
        for key in ('off','lossless','print','balanced','small','custom'):
            with self.subTest(key=key):self.check('pdf',key)
    def test_invalid(self):
        for dpi,q in [(12,60),(601,60),(180,0),(180,100)]:
            with self.assertRaises(ValueError):settings('custom',dpi,q)
        with self.assertRaises(ValueError):settings('invalid')
    def test_mask_protected(self):
        from image_options import jpeg_images
        with fitz.open(self.d/'a.pdf') as doc:
            xref=doc[0].get_images()[0][0]
            doc.xref_set_key(xref,'Mask','[0 0 0 0 0 0]')
            original=doc.xref_stream_raw(xref)
            self.assertEqual(jpeg_images(doc,settings('small')),0)
            self.assertEqual(original,doc.xref_stream_raw(xref))
    def test_no_images(self):
        with fitz.open() as d:
            p=d.new_page();p.insert_text((10,20),'Hello')
            d.save(self.d/'plain.pdf')
        src=self.d/'plain.pdf'
        cfg=settings('small')
        self.assertEqual(apply(src,self.d,cfg,lambda s:None),src)
        self.assertFalse(cfg['applied'])
if __name__=='__main__':unittest.main()
