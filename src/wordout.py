"""Local WordprocessingML writer for fixed pages and editable paragraphs."""
from pathlib import Path
from xml.sax.saxutils import escape
from zipfile import ZipFile,ZIP_DEFLATED
from io import BytesIO
from functools import lru_cache
import math,re
import pymupdf as fitz
from PIL import Image
from layout import raster,lines,norm,text,difference,NeedsReview,MM

W='http://schemas.openxmlformats.org/wordprocessingml/2006/main'
R='http://schemas.openxmlformats.org/officeDocument/2006/relationships'
A='http://schemas.openxmlformats.org/drawingml/2006/main'
P='http://schemas.openxmlformats.org/drawingml/2006/picture'
WP='http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing'
RELS='http://schemas.openxmlformats.org/package/2006/relationships'
TYPES='http://schemas.openxmlformats.org/package/2006/content-types'
def tw(points):return round(points*20)

class Writer:
    def __init__(self,path,pt,spacing=1,columns=1):
        self.z=ZipFile(path,'x',ZIP_DEFLATED);self.body=[];self.rels=[]
        self.sz=math.ceil(pt*2);self.spacing=spacing;self.cols=columns
    def para(self,s,new=False):
        if any(ord(c)<32 and c not in '\t\n\r' for c in s):raise NeedsReview('含有特殊控制字符，请使用保真版')
        br='<w:pageBreakBefore/>' if new else ''
        self.body.append(f'<w:p><w:pPr>{br}<w:widowControl w:val="0"/><w:snapToGrid w:val="0"/><w:spacing w:before="0" w:after="0" w:line="{round(240*self.spacing)}" w:lineRule="auto"/></w:pPr><w:r><w:rPr><w:rFonts w:ascii="Arial" w:hAnsi="Arial" w:eastAsia="宋体"/><w:sz w:val="{self.sz}"/><w:szCs w:val="{self.sz}"/></w:rPr><w:t xml:space="preserve">{escape(s)}</w:t></w:r></w:p>')
    def picture(self,im,w,h,new=False,fixed=False):
        n=len(self.rels)+1;cx,cy=round(w*12700),round(h*12700)
        data=BytesIO(); im.save(data,format='PNG',compress_level=2)
        self.z.writestr(f'word/media/i{n}.png',data.getvalue())
        self.rels.append(f'<Relationship Id="i{n}" Type="{R}/image" Target="media/i{n}.png"/>')
        br='<w:pageBreakBefore/>' if new else ''
        self.body.append(f'''<w:p><w:pPr>{br}<w:snapToGrid w:val="0"/><w:spacing w:before="0" w:after="0" w:line="240" w:lineRule="auto"/><w:jc w:val="center"/><w:rPr><w:sz w:val="2"/></w:rPr></w:pPr><w:r><w:rPr><w:sz w:val="2"/></w:rPr><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="{cx}" cy="{cy}"/><wp:docPr id="{n}" name="原图 {n}"/><a:graphic><a:graphicData uri="{P}"><pic:pic><pic:nvPicPr><pic:cNvPr id="{n}" name="原图 {n}"/><pic:cNvPicPr/></pic:nvPicPr><pic:blipFill><a:blip r:embed="i{n}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill><pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>''')
        if fixed:
            anchor=('<wp:anchor distT="0" distB="0" distL="0" distR="0" simplePos="0" relativeHeight="0" behindDoc="0" locked="0" layoutInCell="1" allowOverlap="1">'
                    '<wp:simplePos x="0" y="0"/><wp:positionH relativeFrom="page"><wp:posOffset>0</wp:posOffset></wp:positionH>'
                    '<wp:positionV relativeFrom="page"><wp:posOffset>0</wp:posOffset></wp:positionV>')
            self.body[-1]=self.body[-1].replace('<wp:inline distT="0" distB="0" distL="0" distR="0">',anchor).replace('</wp:inline>','</wp:anchor>').replace('<wp:docPr','<wp:wrapNone/><wp:docPr')
    def section(self,w,h,margin,last):
        m=tw(margin)
        orientation='landscape' if w>h else 'portrait'
        sec=f'<w:sectPr><w:type w:val="nextPage"/><w:pgSz w:w="{tw(w)}" w:h="{tw(h)}" w:orient="{orientation}"/><w:pgMar w:top="{m}" w:right="{m}" w:bottom="{m}" w:left="{m}" w:header="0" w:footer="0" w:gutter="0"/><w:cols w:num="{self.cols}" w:space="300"/></w:sectPr>'
        if last:self.body.append(sec)
        else:self.body[-1]=self.body[-1].replace('</w:pPr>',sec+'</w:pPr>',1)
    def finish(self):
        self.z.writestr('[Content_Types].xml',f'<Types xmlns="{TYPES}"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="png" ContentType="image/png"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        self.z.writestr('_rels/.rels',f'<Relationships xmlns="{RELS}"><Relationship Id="r1" Type="{R}/officeDocument" Target="word/document.xml"/></Relationships>')
        self.z.writestr('word/_rels/document.xml.rels',f'<Relationships xmlns="{RELS}">{"".join(self.rels)}</Relationships>')
        self.z.writestr('word/document.xml',f'<w:document xmlns:w="{W}" xmlns:r="{R}" xmlns:wp="{WP}" xmlns:pic="{P}" xmlns:a="{A}"><w:body>{"".join(self.body)}</w:body></w:document>')
        self.z.close()

def fidelity(pdf,path,progress):
    w=Writer(path,10)
    try:
        with fitz.open(pdf) as doc:
            for i,p in enumerate(doc):
                progress(f'保真 Word · 第 {i+1} / {len(doc)} 面')
                x,y=p.rect.width,p.rect.height
                scale=min(3.34,5500/max(x,y))
                w.picture(raster(p,zoom=scale),x,y,fixed=True)
                w.section(x,y,0,i==len(doc)-1)
        w.finish()
    finally:w.z.close()

def compare_pages(src,dst):
    scores=[]
    with fitz.open(src) as a,fitz.open(dst) as b:
        if len(a)!=len(b):raise NeedsReview(f'Word 回读页数异常（{len(a)} → {len(b)}），请改用 PDF')
        for p,q in zip(a,b):
            if abs(p.rect.width-q.rect.width)>1 or abs(p.rect.height-q.rect.height)>1:raise NeedsReview('纸张尺寸改变')
            score=difference(raster(p,zoom=.85),raster(q,zoom=.85))
            if score>.038:raise NeedsReview(f'第 {p.number+1} 页保真回读差异过大，请改用 PDF')
            scores.append(round(score,5))
    return scores

@lru_cache(maxsize=1)
def recognizer():
    import onnxruntime as ort
    from engine import runtime_root
    opts=ort.SessionOptions();opts.intra_op_num_threads=2;opts.inter_op_num_threads=1
    ort.disable_telemetry_events()
    model=runtime_root()/'assets/ocr/ch_PP-OCRv4_rec_infer.onnx'
    session=ort.InferenceSession(str(model),opts,providers=['CPUExecutionProvider'])
    return session,['']+session.get_modelmeta().custom_metadata_map['character'].splitlines()+[' ']

def recognize(crop):
    import numpy as np
    s,labels=recognizer()
    width=math.ceil(48*crop.width/crop.height)
    if width>3200:return '',0
    data=np.asarray(crop.resize((width,48)).convert('RGB'),dtype='float32')
    x=np.zeros((1,3,48,max(width,320)),dtype='float32')
    x[0,:,:,:width]=data[:,:,::-1].transpose(2,0,1)/127.5-1
    pred=s.run(None,{s.get_inputs()[0].name:x})[0][0]
    ids=pred.argmax(axis=1)
    keep=(ids!=0)&(ids!=np.r_[-1,ids[:-1]])
    if not keep.any():return '',0
    return ''.join(labels[i] for i in ids[keep]),float(pred.max(axis=1)[keep].mean())

def formula(s):
    return bool(re.search(r'[=∑∫√×÷±≈→⇌≤≥∞^_₀-₉⁰-⁹]|[A-Za-z][0-9]|\d[+*/-]\d',s))

def scanned(im):
    import numpy as np
    gray=np.asarray(im.convert('L'))
    ink=gray<207
    ids=np.flatnonzero(ink.sum(axis=1)>=max(2,im.width*.001))
    if not len(ids):
        yield im,None,0,0,im.height
        return
    bands=np.split(ids,np.where(np.diff(ids)>5)[0]+1)
    cuts=[0]+[int((a[-1]+b[0])//2) for a,b in zip(bands,bands[1:])]+[im.height]
    for i,band in enumerate(bands):
        y,end=cuts[i:i+2]
        part=im.crop((0,y,im.width,end))
        top,bottom=int(band[0]),int(band[-1])+1
        xs=np.flatnonzero(ink[top:bottom].any(axis=0))
        height=bottom-top
        value='';score=0
        if len(xs) and 9<=height<=max(80,im.height*.075) and xs[-1]-xs[0]>height*1.6:
            pad=max(2,height//6)
            crop=im.crop((max(0,int(xs[0])-pad),max(y,top-pad),min(im.width,int(xs[-1])+pad+1),min(end,bottom+pad)))
            if np.max(np.diff(xs),initial=0)<height*2.4 and ink[top:bottom].sum(axis=1).max() < .8*len(xs):
                value,score=recognize(crop)
        if score<.955 or formula(value) or len(value.strip())<3:value=None
        yield part,value,score,y,end

def simple(p):
    if p.rotation or not text(p) or p.get_image_info() or p.get_drawings():return False
    if any(kind not in ('fill-text','stroke-text') for kind,_ in p.get_bboxlog()):return False
    prev=-1000
    for line in lines(p):
        s=''.join(x['text'] for x in line['spans'])
        if not s.strip():continue
        if (line['dir']!=(1.,0.) or line['bbox'][1]<prev+1 or formula(re.sub(r"(?<=[一-鿿])=(?=[一-鿿])","",s)) or
            any(v['flags']&1 or 'Math' in v['font'] or 'Symbol' in v['font'] for v in line['spans'])):return False
        prev=line['bbox'][1]
    return '�' not in text(p)

def paragraphs(p):
    for block in p.get_text('dict',flags=0)['blocks']:
        paragraph=''
        for line in block.get('lines',[]):
            s=''.join(x['text'] for x in line['spans'])
            if paragraph and re.search('[A-Za-z0-9]$',paragraph) and re.match('[A-Za-z0-9]',s):paragraph+=' '
            paragraph+=s
        if paragraph.strip():yield paragraph

def mixed_bands(p):
    # Slice only along fully unoccupied horizontal gaps. Ambiguous blocks stay pictures.
    marks=[(fitz.Rect(box)&p.rect,kind) for kind,box in p.get_bboxlog()]
    lns=lines(p)
    marks.extend((fitz.Rect(l['bbox'])&p.rect,'line') for l in lns)
    rows=[]
    for r,kind in sorted(marks,key=lambda item:item[0].y0):
        if r.is_empty:continue
        if not rows or r.y0>rows[-1][0].y1+1:
            rows.append([fitz.Rect(r),set()])
        rows[-1][0]|=r;rows[-1][1].add(kind)
    if not rows:yield p.rect,None
    for r,kinds in rows:
        region=fitz.Rect(0,max(0,r.y0-.45),p.rect.width,min(p.rect.height,r.y1+.45))
        s=p.get_text(clip=region).strip('\r\n')
        subset=[l for l in lns if region.intersects(fitz.Rect(l['bbox']))]
        if (kinds-{'fill-text','line'} or not s.strip() or formula(re.sub(r"(?<=[一-鿿])=(?=[一-鿿])","",s)) or len(subset)!=1 or
            any(v['flags']&1 or 'Math' in v['font'] for l in subset for v in l['spans'])):s=None
        yield region,s

def editable(pdf,path,pt,margin,spacing,columns,reduce,allow_scan,progress):
    w=Writer(path,pt,spacing,columns)
    notes=[];checked=[];num_pics=0
    limit=(595-margin*2*MM-(columns-1)*15)/columns
    try:
        with fitz.open(pdf) as doc:
            for i,p in enumerate(doc):
                progress(f'重排文字与图表 · {i+1} / {len(doc)}')
                new=i>0 and not reduce
                def add(s,im=None):
                    nonlocal new,num_pics
                    if im is None:
                        w.para(s,new);checked.append(norm(s))
                    else:
                        if reduce:
                            from PIL import ImageChops
                            # Only skip fully white margins above/below the image.
                            bounds=ImageChops.difference(im,Image.new('RGB',im.size,'white')).getbbox()
                            if bounds:im=im.crop((0,max(0,bounds[1]-4),im.width,min(im.height,bounds[3]+4)))
                        scale=min(limit/im.width,(835-margin*2*MM)/im.height)
                        w.picture(im,im.width*scale,im.height*scale,new)
                        num_pics+=1
                    new=False
                if simple(p):
                    for para in paragraphs(p):add(para)
                    continue
                if not allow_scan:raise NeedsReview(f'第 {i+1} 页包含图形、公式、扫描或复杂结构，全文重排不安全')
                if not text(p) or p.rotation or any(fitz.Rect(x['bbox']).get_area()>.65*p.rect.get_area() for x in p.get_image_info()):
                    im=raster(p,zoom=min(3,3900/max(p.rect.width,p.rect.height)))
                    if p.rotation and text(p):
                        add(None,im);notes.append(dict(page=i+1,region='整页',type='旋转页保留原图'));continue
                    for part,value,score,y,end in scanned(im):
                        notes.append(dict(page=i+1,region=f'{100*y/im.height:.1f}%–{100*end/im.height:.1f}%',type='OCR 待核对' if value else '保留原图',confidence=round(score,4)))
                        add(value,None if value else part)
                else:
                    for region,value in mixed_bands(p):
                        if value:add(value)
                        else:
                            add(None,raster(p,region,3))
                            notes.append(dict(page=i+1,region=f'{region.y0:.1f}–{region.y1:.1f} pt',type='保留图表或公式'))
        w.section(595,842,margin*MM,True)
        w.finish()
    finally:w.z.close()
    return ''.join(checked),notes,num_pics

