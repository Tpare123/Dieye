import sys,tempfile,zipfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
import engine,word_fields,layout
from integrity_core import W
from test_word import fixture

def run(xml):return '<w:r>'+xml+'</w:r>'
def flag(kind):return run(f'<w:fldChar w:fldCharType="{kind}"/>')
def text(t):return run('<w:t>'+t+'</w:t>')
def field(code,content):
    return flag('begin')+''.join(run(f'<w:instrText>{c}</w:instrText>') for c in code)+flag('separate')+content+flag('end')
def data(body,tag="document"):
    return {f'word/{tag}.xml':f'<w:{tag} xmlns:w="{W[1:-1]}"><w:p>{body}</w:p></w:{tag}>'.encode()}
def check(body):return word_fields.inspect(data(body))

class FieldChecks(unittest.TestCase):
    def test_nested_and_split(self):
        toc=field([' TOC '],field([' HYP','ERLINK "https://example.org"'],text('目录'))+field([' PAGEREF entry '],text('12')))
        result=check(toc)
        self.assertEqual(result['fields'],{'TOC':1,'HYPERLINK':1,'PAGEREF':1})
        self.assertTrue(word_fields.verify(result,['目录12'],'目录12')['exact_body'])
        with self.assertRaises(layout.NeedsReview):word_fields.verify(result,['目录13'],'目录13')
    def test_disabled_protection(self):
        for value in ('false','off','0'):
            check(f'<w:documentProtection w:enforcement="{value}"/>')
        with self.assertRaisesRegex(layout.NeedsReview,'已启用'):
            check('<w:documentProtection w:enforcement="1"/>')
    def test_actual_risks(self):
        for content in (flag('begin'),flag('separate'),flag('end'),run('<w:instrText>PAGE</w:instrText>'),
                        '<w:ins/>','<w:commentReference/>','<w:object/>',field(['TOC'],''),
                        field(['INCLUDE','TEXT url'],text('unsafe')),field(['DDEAUTO cmd'],text('bad')),
                        '<w:fldSimple w:instr="DATE"/>'):
            with self.subTest(content=content),self.assertRaisesRegex(layout.NeedsReview,'PDF'):
                check(content)
    def test_number_not_cache(self):
        footer=text('第')+'<w:fldSimple w:instr="PAGE">'+text('38')+'</w:fldSimple>'+text('页')
        result=word_fields.inspect({**data(text('正文')),**data(footer,'footer1')})
        self.assertTrue(word_fields.verify(result,['正文第1页'],'正文第1页')['exact_body'])
        with self.assertRaises(layout.NeedsReview):word_fields.verify(result,['正文第页'],'正文第页')
    def test_order_duplicate_coverage(self):
        result=check(text('alpha')+'</w:p><w:p>'+text('beta')+'</w:p><w:p>'+text('alpha'))
        for page in ('alphaalpha','alphabeta','alphaalphabeta'):
            with self.assertRaises(layout.NeedsReview):word_fields.verify(result,[page],page)
    def test_repeating_footer_loss(self):
        sec='<w:sectPr><w:footerReference w:type="default"/></w:sectPr>'
        info=word_fields.inspect({**data(text('AB')+sec),**data(text('Page')+field(['PAGE'],''),'footer1')})
        with self.assertRaisesRegex(layout.NeedsReview,'第 2 页'):
            word_fields.verify(info,['APage1','B'],'APage1B')
    def test_mixed_orientation_and_links(self):
        with tempfile.TemporaryDirectory() as t:
            src=Path(t)/'base.pdf';dst=Path(t)/'out.pdf'
            with engine.fitz.open() as d:
                for i in range(3):
                    p=d.new_page(width=595,height=842)
                    p.insert_text((50,26),'Header',fontsize=8.5)
                    p.insert_text((50,130),'Paragraph',fontsize=11.5)
                    if i==0:p.insert_text((50,721),'Dense text',fontsize=8.5)
                    p.insert_text((270,821),str(i+1),fontsize=9)
                d[0].insert_link(dict(kind=1,page=2,to=engine.fitz.Point(60,125),
                    **{'from':engine.fitz.Rect(50,115,110,133)}))
                d.save(src)
            with engine.fitz.open(src) as d:
                plan=layout.margin_plan(d,[layout.inspect(p) for p in d],7.5,7)
            self.assertEqual(plan['output_pages'],2)
            self.assertTrue(plan['pages'][0]['single'])
            layout.compose(src,plan,dst,links=True)
            with engine.fitz.open(dst) as out:
                self.assertEqual(out[0].get_links()[0]['page'],1)
                self.assertGreater(out[0].get_links()[0]['to'].x,421)
                self.assertGreaterEqual(min(layout.font(p) for p in out),7.49)
    def test_link_readback_rejects_changed_destination(self):
        with engine.fitz.open() as src,engine.fitz.open() as dst:
            for doc,target in [(src,1),(dst,0)]:
                doc.new_page();doc.new_page()
                doc[0].insert_link(dict(kind=1,page=target,to=engine.fitz.Point(20,30),
                    **{'from':engine.fitz.Rect(30,30,70,50)}))
            maps=[dict(source_page=i,output_page=i,scale=1,clip=[0,0,595,842],rect=[0,0,595,842]) for i in (1,2)]
            layout.copy_print_links(src,src,maps,verify=True)
            with self.assertRaisesRegex(layout.NeedsReview,'链接位置或目标'):
                layout.copy_print_links(src,dst,maps,verify=True)

    def test_real_field_docx(self):
        with tempfile.TemporaryDirectory() as t:
            src=Path(t)/'fields.docx';fixture(src)
            parts=engine.core.docx_data(src)
            intro=field([' HYPE','RLINK "https://example.org" '],text('Link'))
            parts['word/document.xml']=parts['word/document.xml'].replace(b'<w:p>',('<w:p>'+intro+'</w:p><w:p>').encode(),1)
            with zipfile.ZipFile(src,'w') as z:
                for k,v in parts.items():z.writestr(k,v)
            original=src.read_bytes()
            result=engine.prepare(src,Path(t)/'work')
            self.assertEqual(result['word_content_check']['fields']['HYPERLINK'],1)
            self.assertNotEqual(result['method'],'flow')
            self.assertLess(result['output_pages'],result['source_pages'])
            self.assertEqual(src.read_bytes(),original)
