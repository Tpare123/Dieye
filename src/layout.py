"""Candidate geometry in PDF points. No changes to source streams."""
import math
from dataclasses import dataclass
from pathlib import Path

import pymupdf as fitz
from PIL import Image, ImageFilter, ImageChops, ImageStat

MM=72/25.4
LABEL={'mix':'多页打印','original':'保留原版','nup':'整页拼版','trim':'智能去白边','blocks':'内容块重排','flow':'全文紧凑重排','edit':'可编辑转换','copy':'仅转换格式'}
class NeedsReview(ValueError): pass

def norm(s):
    return ''.join(s.split())

def text(page, clip=None):
    return norm(page.get_text('text',clip=clip,flags=fitz.TEXTFLAGS_TEXT))

def lines(page):
    return [line for block in page.get_text('dict',flags=fitz.TEXT_MEDIABOX_CLIP)['blocks'] for line in block.get('lines',[])]

def font(page):
    return min((s['size'] for ln in lines(page) for s in ln['spans'] if s['text'].strip()),default=None)

@dataclass
class Sheet:
    full:fitz.Rect
    crop:fitz.Rect
    strips:list
    size:float|None
    unknown:bool
    bands:list|None=None

def inspect(p):
    # PDF drawing bounds include thin strokes and light marks that a bitmap threshold can miss.
    full=p.rect
    spans=lines(p)
    minimum=min((s['size'] for l in spans for s in l['spans'] if s['text'].strip()),default=None)
    rects=[fitz.Rect(l['bbox']) & full for l in spans]
    shapes=p.get_bboxlog()
    unknown=minimum is None or any(t=='fill-image' and fitz.Rect(box).get_area()>full.get_area()*.5 for t,box in shapes)
    if p.rotation or p.cropbox!=p.mediabox or len(shapes)>20000:
        return Sheet(full,full,[full],minimum,unknown)
    for kind,box in shapes:
        r=fitz.Rect(box)
        if r.is_empty:continue
        if r.is_infinite:return Sheet(full,full,[full],minimum,unknown)
        rects.append(r & full)
    rects=[r for r in rects if not r.is_empty]
    if not rects:return Sheet(full,full,[full],minimum,unknown)
    area=fitz.Rect()
    for r in rects:area|=r
    crop=(area+(-3,-3,3,3)) & full
    # Keep all columns of a horizontal band together. Do not cut through any object.
    rows=[]
    for r in sorted(rects,key=lambda x:x.y0):
        if rows and r.y0<=rows[-1][1]+13:
            rows[-1][1]=max(rows[-1][1],r.y1)
        else:rows.append([r.y0,r.y1])
    strips=[fitz.Rect(crop.x0,max(full.y0,y-3),crop.x1,min(full.y1,end+3)) for y,end in rows]
    if len(strips)>1 and ''.join(text(p,r) for r in strips)!=text(p): strips=[crop]
    bands=page_bands(p,full,spans,shapes,minimum) if not unknown else None
    return Sheet(full,crop,strips,minimum,unknown,bands)

def grid(sheets,key,n,landscape,cols,margin):
    w,h=(842,595) if landscape else (595,842)
    rows=n//cols
    cw=(w-2*margin-(cols-1)*6)/cols
    ch=(h-2*margin-(rows-1)*6)/rows
    maps=[]
    for i,s in enumerate(sheets):
        r=s.full if key=='nup' else s.crop
        factor=min(cw/r.width,ch/r.height)
        x=margin+(i%cols)*(cw+6)+(cw-r.width*factor)/2
        y=margin+((i%n)//cols)*(ch+6)+(ch-r.height*factor)/2
        maps.append(entry(i,i//n,r,x,y,factor,s))
    return plan(key,n,w,h,maps)

def entry(i,j,r,x,y,scale,s):
    return dict(source_page=i+1,output_page=j+1,clip=list(r),rect=[x,y,x+r.width*scale,y+r.height*scale],
                scale=scale,effective_min_font_pt=s.size*scale if s.size else None,scanned_or_no_text=s.unknown)

def plan(key,n,w,h,maps):
    return dict(method=key,nup=n,size=[w,h],pages=maps,output_pages=maps[-1]['output_page'],
                font=min((m['effective_min_font_pt'] for m in maps if m['effective_min_font_pt']),default=None))

def pack(sheets,floor,margin,landscape,cols):
    w,h=(842,595) if landscape else (595,842)
    width=(w-2*margin-8*(cols-1))/cols
    maps=[];slot=0;y=margin
    for i,s in enumerate(sheets):
        f=max(floor/s.size,0.25) if s.size else 1
        if f*s.crop.width>width or any(f*r.height>h-2*margin for r in s.strips):return
        for r in s.strips:
            if y+r.height*f>h-margin+.001:slot+=1;y=margin
            x=margin+(slot%cols)*(width+8)+(width-r.width*f)/2
            maps.append(entry(i,slot//cols,r,x,y,f,s))
            y+=r.height*f+4
    return plan('blocks',0,w,h,maps)

def candidates(sheets,method,floor,margin,limit=4):
    pool=[];rejected=[]
    for key in ('nup','trim','blocks'):
        if method not in ('auto',key):continue
        options=[]
        for landscape in (True,False):
            if key=='blocks':
                options.extend(pack(sheets,floor,margin*MM,landscape,c) for c in (1,2))
            else:
                for n in (2,4):
                    if n>limit:continue
                    for c in ((1,2) if n==2 else (2,)):
                        options.append(grid(sheets,key,n,landscape,c,margin*MM))
        usable=[v for v in options if v and (not v['font'] or v['font']>=floor-.0001) and
            not any(m['scanned_or_no_text'] and m['scale']<.9999 for m in v['pages'])]
        if usable:
            pool.append(min(usable,key=lambda v:(v['output_pages'],-(v['font'] or 0))))
        else:
            vals=[v['font'] for v in options if v and v['font']]
            rejected.append(dict(method=key,reason='字号无法可靠测量，保留原尺寸' if any(s.unknown for s in sheets)
                            else '可用空间或字号不满足要求',best_font=max(vals,default=None)))
    return pool,rejected

def page_bands(p,full,lines_data,shapes,minimum):
    spans=[(fitz.Rect(sp['bbox']),sp['size']) for line in lines_data
           for sp in line['spans'] if sp['text'].strip()]
    objects=[fitz.Rect(box)&full for _,box in shapes]
    objects.extend(fitz.Rect(l['bbox'])&full for l in lines_data)
    objects.extend(a['from']&full for a in p.get_links())
    groups=[]
    for box in sorted(objects,key=lambda r:r.y0):
        if box.is_empty:continue
        if groups and (box.y0<=groups[-1].y1+12 or
                       (groups[-1].y1>full.height*.13 and box.y0<full.height*.87)):
            groups[-1]|=box
        else:groups.append(box)
    bands=[]
    for box in groups:
        clip=(box+(-2,-2,2,2))&full
        size=min((pt for area,pt in spans if area.intersects(clip)),default=minimum)
        bands.append((clip,size))
    return bands

def margin_plan(document,sheets,floor,margin):
    """Keep adjacent originals together. Only close proven empty header/footer gaps."""
    if len(sheets)<2 or any(s.unknown or not s.bands for s in sheets):return None
    m=margin*MM
    width=(842-2*m-6)/2
    height=595-2*m
    options=[]
    for s in sheets:
        bands=[(r,pt,floor/pt) for r,pt in s.bands]
        total=sum(r.height*f for r,_,f in bands)
        if not total or len(bands)>6:
            options.append(None)
            continue
        factor=min((height-3*(len(bands)-1))/total,min(width/(r.width*f) for r,_,f in bands))
        options.append((bands,factor) if factor>=1 else None)
    maps=[];i=j=0
    while i<len(sheets):
        if i+1<len(sheets) and options[i] and options[i+1]:
            for column in (0,1):
                bands,factor=options[i]
                y=m
                for r,minimum,scale in bands:
                    f=scale*factor
                    x=m+column*(width+6)+(width-r.width*f)/2
                    item=entry(i,j,r,x,y,f,sheets[i])
                    item['effective_min_font_pt']=minimum*f
                    maps.append(item)
                    y+=r.height*f+3
                i+=1
        else:
            r=sheets[i].full
            item=entry(i,j,r,0,0,1,sheets[i])
            item['single']=True
            maps.append(item)
            i+=1
        j+=1
    if j>=len(sheets):return None
    result=plan('trim',2,842,595,maps)
    result['bands']=True
    return result


def raster(p,clip=None,zoom=1):
    pix=p.get_pixmap(clip=clip,matrix=fitz.Matrix(zoom,zoom),alpha=False)
    return Image.frombytes('RGB',(pix.width,pix.height),pix.samples)

def difference(a,b):
    if a.size!=b.size:b=b.resize(a.size,Image.Resampling.LANCZOS)
    blur=ImageFilter.GaussianBlur(1.15)
    diff=ImageChops.difference(a.filter(blur),b.filter(blur))
    return sum(ImageStat.Stat(diff).mean)/765

def check_map(source,output,candidate,part=0,parts=1):
    # Keep all areas of each source in the coverage check, even across output faces.
    lists={}
    def rendered(page,clip,zoom,slot):
        if parts==1:return raster(page,clip,zoom)
        if slot not in lists or lists[slot][0]!=page.number:
            lists[slot]=(page.number,page.get_displaylist())
        pix=lists[slot][1].get_pixmap(clip=clip,matrix=fitz.Matrix(zoom,zoom),alpha=False)
        return Image.frombytes('RGB',(pix.width,pix.height),pix.samples)
    items=candidate['pages']
    if len(output)!=candidate['output_pages']:raise NeedsReview('输出页数不一致')
    sequence=[m['source_page'] for m in items]
    if sequence!=sorted(sequence) or set(sequence)!=set(range(1,len(source)+1)):raise NeedsReview('原页缺失或错序')
    last=0;seen={}; clips={}
    for m in items:
        i,j=m['source_page'],m['output_page']
        if j not in (last,last+1) or not j:raise NeedsReview('输出次序不一致')
        last=j
        clips.setdefault(i,[]).append(fitz.Rect(m['clip']))
        if (j-1)%parts!=part:continue
        p,q=source[i-1],output[j-1]
        r,d=fitz.Rect(m['clip']),fitz.Rect(m['rect'])
        if abs(d.width-r.width*m['scale'])>.01 or abs(d.height-r.height*m['scale'])>.01:
            raise NeedsReview('裁切区域与缩放比例不匹配')
        if d.is_empty or not q.rect.contains(d) or any((d&a).get_area()>.01 for a in seen.setdefault(j,[])):
            raise NeedsReview('输出越界或区域重叠')
        seen[j].append(d)
        if text(p,r)!=text(q,d):raise NeedsReview(f'第 {i} 页文字或顺序核对失败')
        zoom=min(1,1000/max(r.width,r.height))
        score=difference(rendered(p,r,zoom,0),rendered(q,d,zoom/m['scale'],1))
        m['render_difference']=round(score,6)
        if score>.032:raise NeedsReview(f'第 {i} 页图像核对差异过大')
    if last!=len(output):raise NeedsReview('未匹配的输出页')
    for i,areas in clips.items():
        if (i-1)%parts!=part:continue
        p=source[i-1]
        if any(a.y1>b.y0+.01 for a,b in zip(areas,areas[1:])):raise NeedsReview('页内区域重复或错序')
        if candidate.get('bands'):
            # Writer may emit the footer before the body. Require each original
            # glyph in exactly one band and keep the text comparison per band.
            for line in lines(p):
                box=fitz.Rect(line['bbox'])&p.rect
                if not box.is_empty and sum(a.contains(box) for a in areas)!=1:
                    raise NeedsReview(f'第 {i} 页文字区域不完整')
        elif ''.join(text(p,r) for r in areas)!=text(p):raise NeedsReview(f'第 {i} 页文字被截断')
        for _,box in p.get_bboxlog():
            r=fitz.Rect(box)&p.rect
            if not r.is_empty and not any(a.contains(r) for a in areas):raise NeedsReview(f'第 {i} 页图形边界不完整')

def copy_print_links(source,out,items,verify=False):
    """Map Word index links to the new physical page and printed coordinates."""
    by_page={}
    for m in items:by_page.setdefault(m['source_page']-1,[]).append(m)
    def mapped(m,point):
        return (point-fitz.Rect(m['clip']).tl)*m['scale']+fitz.Rect(m['rect']).tl
    copied=skipped=0;seen={}
    for i,regions in by_page.items():
        for link in source[i].get_links():
            kind=link['kind']
            if kind==fitz.LINK_GOTO and link.get('page') in by_page:
                to=link.get('to')
                if not isinstance(to,fitz.Point):to=fitz.Point()
                target=min(by_page[link['page']],key=lambda r:to.distance_to(fitz.Rect(r['clip'])))
                box=fitz.Rect(target['clip'])
                point=fitz.Point(max(box.x0,min(box.x1,to.x)),max(box.y0,min(box.y1,to.y)))
                spec=dict(kind=kind,page=target['output_page']-1,to=mapped(target,point),zoom=0)
            elif kind==fitz.LINK_URI and link.get('uri','').lower().startswith(('https://','http://','mailto:')):
                spec=dict(kind=kind,uri=link['uri'])
            else:
                skipped+=1
                continue
            part=max(regions,key=lambda m:(link['from']&fitz.Rect(m['clip'])).get_area())
            box=link['from']&fitz.Rect(part['clip'])
            if box.is_empty:
                skipped+=1
                continue
            spec['from']=fitz.Rect(mapped(part,box.tl),mapped(part,box.br))
            j=part['output_page']-1
            if verify:
                if j not in seen:seen[j]=list(out[j].get_links())
                for k,actual in enumerate(seen[j]):
                    if (actual['kind']==kind and actual.get('uri')==spec.get('uri')
                            and actual.get('page')==spec.get('page')
                            and max(abs(a-b) for a,b in zip(actual['from'],spec['from']))<.15
                            and ('to' not in spec or (isinstance(actual.get('to'),fitz.Point)
                                 and abs(actual['to']-spec['to'])<.15))):
                        seen[j].pop(k)
                        break
                else:raise NeedsReview(f'第 {j+1} 面的链接位置或目标回读失败')
            else:out[j].insert_link(spec)
            copied+=1
    return dict(copied=copied,skipped=skipped)


def compose(src,candidate,dst,links=False,preview=None,parallel=None):
    # Use a private in-memory view so rotation normalization never mutates the input.
    with fitz.open(src) as source,fitz.open() as out:
        for p in source:
            if p.rotation:p.remove_rotation()
        for m in candidate['pages']:
            i=m['source_page']-1
            if len(out)<m['output_page']:
                w,h=(source[i].rect.width,source[i].rect.height) if m.get('single') else m.get('sheet_size',candidate['size'])
                q=out.new_page(width=w,height=h)
            if source[i].get_contents():
                q.show_pdf_page(fitz.Rect(m['rect']),source,i,clip=fitz.Rect(m['clip']))
        if links:candidate['links']=copy_print_links(source,out,candidate['pages'])
        out.save(dst,garbage=3,deflate=True)
        if preview:preview(str(dst))
        with fitz.open(dst) as result:
            if parallel:
                import face_checks
                face_checks.check(source,result,candidate,parallel)
            else:check_map(source,result,candidate)
            if links:
                total=sum(len(p.get_links()) for p in result)
                if candidate.get('after_flow'):
                    if candidate['links']['skipped']:raise NeedsReview('重排后存在未映射的链接')
                    copy_print_links(source,result,candidate['pages'],verify=True)
                if total!=candidate['links']['copied']:raise NeedsReview('链接回读数量不一致')

