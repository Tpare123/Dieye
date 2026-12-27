import sys
import tempfile
import unittest
from pathlib import Path
import pymupdf as fitz
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'src'))
from engine import process_file, NeedsReview, plan_pdf

class ProcessingTests(unittest.TestCase):
    def test_scan_and_rotation_keep_pages(self):
        with tempfile.TemporaryDirectory() as folder:
            source=Path(folder)/'scan.pdf'
            original=fitz.open();p=original.new_page();p.insert_text((30,50),'Image-only document',fontsize=22)
            image=p.get_pixmap().tobytes('png');original.close()
            d=fitz.open()
            for index in range(4):
                p=d.new_page();p.insert_image(p.rect,stream=image)
                if index==1:p.set_rotation(90)
            d.save(source);d.close()
            result=process_file(source,profile='compact')
            self.assertEqual(result['output_pages'],4)
            self.assertEqual(Path(result['output']).read_bytes(),source.read_bytes())
            self.assertTrue(result['plan']['excluded'])
            self.assertTrue(result['plan']['scanned_or_no_text'])

    def test_custom_directory_and_repeat(self):
        with tempfile.TemporaryDirectory() as folder:
            source=Path(folder)/'source.pdf';target=Path(folder)/'chosen'
            d=fitz.open();p=d.new_page();p.insert_text((30,50),'Content',fontsize=16);d.save(source);d.close()
            first=process_file(source,target)
            second=process_file(source,target)
            self.assertEqual(Path(first['output']).parent,target)
            self.assertNotEqual(first['output'],second['output'])

    def test_one_up_retains_bytes(self):
        with tempfile.TemporaryDirectory() as folder:
            source=Path(folder)/'small.pdf'
            d=fitz.open();p=d.new_page();p.insert_text((40,50),'Tiny font must not be smaller',fontsize=7);d.save(source);d.close()
            result=process_file(source)
            self.assertEqual(result['nup'],1)
            self.assertEqual(source.read_bytes(),Path(result['output']).read_bytes())

    def test_actual_page_size_controls_scale(self):
        d=fitz.open(); p=d.new_page(width=1190,height=1684)
        p.insert_text((50,80),'Large sheet small type',fontsize=11)
        self.assertEqual(plan_pdf(d,'balanced')['nup'],1)
        d.close()

    def test_report_name_collision(self):
        from engine import unique_output
        with tempfile.TemporaryDirectory() as folder:
            source=Path(folder)/'source.pdf'; source.write_bytes(b'test')
            taken=unique_output(source)
            Path(str(taken)+'.report.json').write_text('old report')
            self.assertNotEqual(unique_output(source),taken)
    def test_pdf_content_and_default_location(self):
        with tempfile.TemporaryDirectory() as folder:
            source=Path(folder)/'example.pdf'
            doc=fitz.open()
            for i in range(4):
                page=doc.new_page()
                page.insert_text((50,70),f'Page {i+1} content intact',fontsize=14)
            doc.save(source); doc.close()
            original=source.read_bytes()
            result=process_file(source, profile='balanced')
            self.assertEqual(result['source_pages'],4)
            self.assertEqual(result['output_pages'],1)
            with fitz.open(result['output']) as check:
                s=''.join(check[0].get_text().split())
                self.assertEqual(s,''.join(f'Page{i+1}contentintact' for i in range(4)))
            self.assertEqual(Path(result['output']).parent,source.parent)
            self.assertEqual(source.read_bytes(),original)
            self.assertNotIn('report',result)
            self.assertEqual(set(source.parent.iterdir()),{source,Path(result['output'])})
    def test_annotations_require_decision(self):
        with tempfile.TemporaryDirectory() as folder:
            source=Path(folder)/'notes.pdf'
            doc=fitz.open(); page=doc.new_page()
            page.add_text_annot((30,30),'Do not lose this note')
            doc.save(source); doc.close()
            with self.assertRaises(NeedsReview): process_file(source)

if __name__=='__main__': unittest.main()
