"""Pure layout calculations shared between the screen and checked export."""
import math,re
import pymupdf as fitz
import layout as lay

def singles(value,total,partial=False):
    if not value.strip():return set()
    pages=set()
    for token in re.split(r'[,，、\s]+',value.strip()):
        m=re.fullmatch(r'(\d{1,6})(?:[-–](\d{1,6}))?',token)
        if not m:raise ValueError('单独保留页请填页码或范围，例如 1,3-5')
        a=int(m[1]);b=int(m[2] or a)
        if a<1 or b<a or (not partial and b>total):raise ValueError('单独保留的页码超出范围或顺序错误')
        pages.update(range(a-1,min(total,b)))
    return pages

def sections(settings,total,partial):
    keep=singles(settings.get('keep',''),total,partial)
    rules=[]
    for spec in settings.get('ranges',[]):
        if len(spec)!=3 or any(type(x)!=int for x in spec):
            raise ValueError('请完整填写起始页、结束页和每面页数')
        a,b,n=spec
        if not 1<=a<=b or (not partial and b>total):
            raise ValueError(f'原页 {a}–{b} 范围有误，请按原文件页码填写（共 {total} 页）')
        if not 1<=n<=99:raise ValueError('每面可设 1–99 页')
        if any(a<=i+1<=b for i in keep):raise ValueError('分段与单独打印的页码重叠')
        rules.append((a-1,b,n))
    cursor=0
    for start,end,n in sorted(rules):
        if start<cursor:raise ValueError('分段页码不能重叠')
        if start>=total:break
        if start>cursor:yield cursor,start,0
        yield start,min(end,total),n
        cursor=end
    if cursor<total:yield cursor,total,0

def quality(plan,floor):
    # Count each original once even when it was split into many strips.
    fonts={}
    for item in plan['pages']:
        i=item['source_page']
        pt=item['effective_min_font_pt'] or 0
        fonts[i]=min(fonts.get(i,pt),pt)
    pts=sorted(fonts.values())
    small=sum(pt<floor-.01 for pt in pts)
    plan['small_pages']=small
    return (plan['output_pages'],small,-pts[len(pts)//10],-pts[len(pts)//2],-pts[0],plan['nup'])

def combined(sheets,floor,margin,settings,partial=False):
    total=len(sheets)
    blocks=list(sections(settings,total,partial))
    keep=singles(settings.get('keep',''),total,partial)
    base=settings.get('n',0)
    if type(base)!=int or not 0<=base<=99:raise ValueError('每面页数无效')
    free=[sheets[i] for a,b,n in blocks if not n for i in range(a,b) if i not in keep]
    auto=None
    if not base and free:
        auto=_grid(free,floor,margin,dict(settings,keep='',n=0))
        base=auto['nup']
        if len(free)==total:
            auto['settings']=settings
            return auto
    base=base or 1
    maps=[];offset=0;size=None
    for a,b,n in blocks:
        local=','.join(str(i-a+1) for i in keep if a<=i<b)
        plan=_grid(sheets[a:b],floor,margin,dict(settings,n=n or base,keep=local))
        if size is None or not n:size=plan['size']
        for item in plan['pages']:
            item['source_page']+=a
            item['output_page']+=offset
            item['sheet_size']=plan['size']
            maps.append(item)
        offset+=plan['output_pages']
    result=lay.plan('mix',base,*size,maps)
    result.update(bands=True,settings=settings)
    quality(result,floor)
    return result

def _grid(sheets,floor,margin,settings):
    n=settings.get('n',0)
    gap=settings.get('gap',2)*lay.MM
    orient=settings.get('orient',0)
    trim=settings.get('trim',True)
    close=settings.get('close',True)
    m=margin*lay.MM
    keep=singles(settings.get('keep',''),len(sheets))
    if type(n) is not int or not 0<=n<=99 or not 0<=gap<=40*lay.MM or orient not in (0,1,2):
        raise ValueError('无效的组合参数')
    prepared={}
    options=[]
    for count in ([n] if n else [2,4,6,9,12,16,1]):
        for landscape in (False,True):
            if orient and (orient==2)!=landscape:continue
            w,h=(842,595) if landscape else (595,842)
            # For a given row count only the narrowest grid can improve scale.
            custom=[c for c in range(1,count+1) if c==1 or math.ceil(count/c)<math.ceil(count/(c-1))]
            for cols in {1:[1],2:[1,2],4:[2],6:[2,3],9:[3]}.get(count,custom):
                rows=math.ceil(count/cols)
                cw=(w-2*m-(cols-1)*gap)/cols
                ch=(h-2*m-(rows-1)*gap)/rows
                if min(cw,ch)<10:continue
                maps=[];slot=0;j=0;below=0
                for i,s in enumerate(sheets):
                    if i not in prepared:
                        pieces=[(s.crop if trim else s.full,s.size)]
                        if close and s.bands:
                            pieces=[(r if trim else fitz.Rect(0,r.y0,s.full.width,r.y1),pt) for r,pt in s.bands]
                        elif close and len(s.strips)>1:
                            pieces=[(r if trim else fitz.Rect(0,r.y0,s.full.width,r.y1),s.size) for r in s.strips]
                        # Tiny fragments must not turn into poster-sized headings.
                        # Match the original pixel grid for unscaled pieces.
                        pieces=[(fitz.Rect(math.floor(r.x0),math.floor(r.y0),math.ceil(r.x1),math.ceil(r.y1))&s.full,pt)
                                for r,pt in pieces]
                        sep=min(gap,3)
                        need=[floor/pt if pt else 1 for _,pt in pieces]
                        height=sum(r.height*k for (r,_),k in zip(pieces,need))
                        prepared[i]=(pieces,sep,need,height)
                    pieces,sep,need,height=prepared[i]
                    factor=min((ch-sep*(len(pieces)-1))/height,
                               min(cw/(r.width*k) for (r,_),k in zip(pieces,need)))
                    if factor>=1 and min(cw/r.width for r,_ in pieces)>=1 and sum(r.height for r,_ in pieces)+sep*(len(pieces)-1)<=ch and min(need)>0 and max(need)<=1:
                        factor=1
                        need=[1]*len(pieces)
                        height=sum(r.height for r,_ in pieces)
                    if factor<=0:break
                    if not n and count>1:
                        if s.unknown or any(not pt or pt*k*factor<floor-.01 for (_,pt),k in zip(pieces,need)):
                            below+=1
                            if below*10>len(sheets):break
                    if i in keep:
                        if slot:j+=1;slot=0
                        item=lay.entry(i,j,s.full,0,0,1,s)
                        item['single']=True
                        maps.append(item);j+=1
                        continue
                    x=m+(slot%cols)*(cw+gap)
                    y=m+(slot//cols)*(ch+gap)+(ch-height*factor-sep*(len(pieces)-1))/2
                    for (r,pt),k in zip(pieces,need):
                        f=k*factor
                        left=x+(cw-r.width*f)/2
                        top=y
                        if f==1 and sep>=1 and cw-r.width>2 and ch-height-sep*(len(pieces)-1)>2:
                            left,top=round(left),round(y)
                        item=lay.entry(i,j,r,left,top,f,s)
                        item['effective_min_font_pt']=pt*f if pt else None
                        maps.append(item);y+=r.height*f+sep
                    slot+=1
                    if slot==count:j+=1;slot=0
                if len({x['source_page'] for x in maps})!=len(sheets):continue
                plan=lay.plan('mix',count,w,h,maps)
                plan.update(bands=True,settings=settings)
                score=quality(plan,floor)
                if n or count==1 or plan['small_pages']*10<=len(sheets):
                    options.append((score,plan))
    if not options:raise ValueError('纸张空间不足，请减小边距或间隔')
    return min(options,key=lambda pair:pair[0])[1]

def candidates(sheets,method,floor,margin,fixed,mix=None,partial=False):
    if method=='mix':
        return [combined(sheets,floor,margin,mix or {},partial)],[]
    plans,failed=lay.candidates(sheets,method,floor,margin,4)
    if fixed and method in ('auto','trim','blocks') and not any(v['output_pages']<=math.ceil(len(sheets)/2) for v in plans):
        variant=lay.margin_plan(None,sheets,floor,margin)
        if variant and method=='blocks':variant['method']='blocks'
        if variant:plans.append(variant)
    return plans,failed

def encode(s):
    return [list(s.full),list(s.crop),[list(r) for r in s.strips],s.size,s.unknown,
            [(list(r),pt) for r,pt in s.bands or []]]

def decode(a):
    return lay.Sheet(fitz.Rect(a[0]),fitz.Rect(a[1]),list(map(fitz.Rect,a[2])),a[3],a[4],
                     [(fitz.Rect(r),pt) for r,pt in a[5]])
