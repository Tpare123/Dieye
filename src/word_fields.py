"""Inspect printable OOXML without updating external fields or editing the source."""
import re
from collections import Counter
from xml.etree import ElementTree as ET
from integrity_core import W, risks
from layout import NeedsReview, norm

SAFE = {'PAGE','NUMPAGES','SECTIONPAGES','HYPERLINK','TOC','PAGEREF','REF'}
PAGE = {'PAGE','NUMPAGES','SECTIONPAGES'}
NUM = '\x00'
ADVICE = '请在 Word 或 WPS 的打印预览中确认内容，另存为 PDF 后导入。'
REASONS = {
    'documentProtection':'文档已启用编辑保护或保护状态不明',
    'commentReference':'有批注，请确认是否打印批注',
    'vanish':'有隐藏文字，请确认打印范围',
    'object':'有嵌入对象', 'altChunk':'有外部文档片段',
    'txbxContent':'有文本框，请核对文字及位置', 'anchor':'有浮动对象，请核对位置',
    'webHidden':'有仅在网页中隐藏的特殊文字',
}

def refuse(reason):
    raise NeedsReview(reason+'。'+ADVICE)

def inspect(parts):
    counts=Counter()
    paragraphs={}
    header_parts={}
    uniform=set()
    passthrough={'fldChar','instrText','fldSimple','documentProtection','webHidden'}
    for item in risks(parts):
        if item in passthrough:continue
        if item.startswith('word/embeddings/'):refuse('含嵌入文件')
        if item.startswith('_xmlsignatures/'):refuse('含数字签名')
        refuse(REASONS.get(item,'有修订记录，请确认要打印的版本'))

    for name,payload in parts.items():
        if name.endswith('.rels'):
            for rel in ET.fromstring(payload):
                if rel.get('TargetMode')=='External' and not rel.get('Type','').endswith('/hyperlink'):
                    refuse('有外部链接对象，无法确认离线内容')
        if not (name.startswith('word/') and name.endswith('.xml')):continue
        root=ET.fromstring(payload)
        for flag in root.iter(W+'documentProtection'):
            if flag.get(W+'enforcement','0').lower() not in ('0','off','false'):
                refuse(REASONS['documentProtection'])
        if name=='word/document.xml':
            sections=list(root.iter(W+'sectPr'))
            if len(sections)==1 and sections[0].find(W+'titlePg') is None:
                for kind in ('header','footer'):
                    refs=sections[0].findall(W+kind+'Reference')
                    if len(refs)==1 and refs[0].get(W+'type')=='default':
                        uniform.add('word/'+kind)
        is_margin=name.startswith(('word/header','word/footer'))
        stack=[]
        rows=[]
        def classify(code):
            key=(code.strip().split() or [''])[0].upper()
            if key not in SAFE:
                label=key if re.fullmatch('[A-Z]{1,26}',key) else '未知'
                refuse('含不支持自动更新的 Word 域（'+label+'）')
            counts[key]+=1
            return key

        def begin_result(frame):
            frame['key']=classify(''.join(frame['code']))
            if frame['key'] in PAGE:row.append(NUM)
        def finish():
            if not stack:refuse('Word 域缺少起始标记')
            frame=stack.pop()
            if not frame.get('key'):begin_result(frame)
            if frame['key'] not in PAGE and not frame['cached']:
                refuse(frame['key']+' 域没有已保存的显示内容')

        def walk(el):
            nonlocal row
            if el.tag==W+'p':
                row=[]
                rows.append(row)
            if el.tag==W+'fldSimple':
                stack.append(dict(code=[el.get(W+'instr','')],cached=False))
                begin_result(stack[-1])
            elif el.tag==W+'fldChar':
                kind=el.get(W+'fldCharType')
                if kind=='begin':
                    if stack and not stack[-1].get('key'):refuse('不支持嵌套域指令')
                    stack.append(dict(code=[],cached=False))
                elif kind=='separate' and stack and not stack[-1].get('key'):
                    begin_result(stack[-1])
                elif kind=='end':finish()
                else:refuse('Word 域的起止或分隔标记不完整')
            elif el.tag==W+'instrText':
                if not stack or stack[-1].get('key'):refuse('有未配对的 Word 域指令')
                stack[-1]['code'].append(el.text or '')
            elif el.tag==W+'t':
                value=norm(el.text or '')
                if value and stack and not stack[-1].get('key'):refuse('域指令和正文混在一起')
                if value:
                    for f in stack:f['cached']=True
                    if not any(f.get('key') in PAGE for f in stack):row.append(value)
            elif el.tag==W+'hyperlink':
                counts['hyperlink_elements']+=1
            for child in el:walk(child)
            if el.tag==W+'fldSimple':finish()

        row=[]
        walk(root)
        if stack:refuse('Word 域未闭合')
        values=[''.join(a) for a in rows if a]
        if is_margin and values:header_parts[name]=''.join(values)
        if values and name.startswith(('word/document','word/header','word/footer','word/footnotes','word/endnotes')):
            paragraphs[name]=values
    return dict(fields=dict(counts),paragraphs=paragraphs,margins=header_parts,uniform=uniform)

def pattern(value):
    return r'(?:[0-9]+|[IVXLCDMivxlcdm]+|[〇零一二三四五六七八九十百千]+)'.join(
        re.escape(s) for s in value.split(NUM))

def verify(info,pages,raw):
    margins=info['margins']
    body=info['paragraphs'].get('word/document.xml',[])
    expected=''.join(body)
    trimmed=[]
    verified=0
    for index,page in enumerate(pages,1):
        for group in ('word/header','word/footer'):
            options=[s for k,s in margins.items() if k.startswith(group)]
            for value in sorted(options,key=len,reverse=True):
                pat=pattern(value)
                match=re.search('^'+pat if group.endswith('header') else pat+'$',page)
                if match:
                    page=page[:match.start()]+page[match.end():]
                    verified+=1
                    break
            else:
                if len(options)==1 and group in info['uniform']:
                    # Check every repeating margin, also when the PDF stream
                    # emitted the footer first. Multi-section headers vary.
                    if not re.search(pattern(options[0]),pages[index-1]):
                        refuse(f'第 {index} 页的页眉或页脚未能核对')
        trimmed.append(page)
    plain=''.join(trimmed)
    exact=bool(expected) and expected==plain
    all_text=''.join(pages)
    required=[p for values in info['paragraphs'].values() for p in values]
    for item,count in Counter(required).items():
        if NUM in item:
            matched=max(len(re.findall(pattern(item),stream)) for stream in (raw,all_text,plain))
        else:
            matched=max(stream.count(item) for stream in (raw,all_text,plain))
        if matched<count:refuse('转换后有段落或页码无法核对，已停止输出')
    if body and not exact:
        # A reordered table or repeated headings may add runs. Never reuse a match.
        def in_order(stream):
            pos=0
            for item in body:
                if NUM in item:
                    m=re.compile(pattern(item)).search(stream,pos)
                    if not m:return False
                    pos=m.end()
                else:
                    i=stream.find(item,pos)
                    if i<0:return False
                    pos=i+len(item)
            return True
        if not any(in_order(s) for s in (plain,raw,all_text)):
            refuse('无法按原顺序逐段核对正文和表格')
    return dict(paragraphs_checked=len(required),missing_paragraphs=0,fields=info['fields'],
                body_chars=len(expected.replace(NUM,'')),exact_body=exact,margin_matches=verified,
                scope='按阅读顺序核对非空白文字、表格段落及页眉页脚，动态页码按显示结果检查。')
