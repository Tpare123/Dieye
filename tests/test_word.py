import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from engine import process_file, check_docx_render, NeedsReview
import pymupdf as fitz

def fixture(path):
    ns='http://schemas.openxmlformats.org/wordprocessingml/2006/main'
    paragraphs=''.join(f'<w:p><w:pPr><w:spacing w:after="240" w:line="360" w:lineRule="auto"/></w:pPr><w:r><w:rPr><w:sz w:val="24"/></w:rPr><w:t>段落 {i}: 原文内容完整保留。 Keep content {i} unchanged.</w:t></w:r></w:p>' for i in range(90))
    with zipfile.ZipFile(path,'w') as z:
        z.writestr('word/document.xml',f'<w:document xmlns:w="{ns}"><w:body>{paragraphs}<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440"/></w:sectPr></w:body></w:document>')
        z.writestr('[Content_Types].xml','<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        z.writestr('_rels/.rels','<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')

class WordTests(unittest.TestCase):
    def test_real_conversion_compaction_without_word(self):
        with tempfile.TemporaryDirectory() as folder:
            source=Path(folder)/'测试.docx'; fixture(source)
            result=process_file(source,profile='balanced')
            self.assertLess(result['output_pages'],result['source_pages'])
            self.assertEqual(result['word_content_check']['missing_paragraphs'],0)
            self.assertTrue(Path(result['compact_docx']).exists())
    def test_missing_rendered_content_fails(self):
        with tempfile.TemporaryDirectory() as folder:
            source=Path(folder)/'source.docx'; fixture(source)
            d=fitz.open(); d.new_page(); d.save(Path(folder)/'blank.pdf'); d.close()
            with self.assertRaises(NeedsReview): check_docx_render(source,Path(folder)/'blank.pdf')

if __name__=='__main__': unittest.main()
