"""Local print planning and non-overwriting destination selection."""
from pathlib import Path
import json
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter
from types import SimpleNamespace
import os, uuid, math
import layout as lay
import word_fields
import planning
from layout import NeedsReview, LABEL
import wordout as wo
import image_options as images
import pymupdf as fitz
import integrity_core as core

PROFILES = {
    'clear': {'floor': 9.0, 'maximum': 2},
    'balanced': {'floor': 7.5, 'maximum': 2},
    'compact': {'floor': 6.0, 'maximum': 4},
}


def choose_nup(minimum_font, profile='balanced'):
    settings = PROFILES[profile]
    for count, scale in ((4, 0.47), (2, 0.673)):
        if count <= settings['maximum'] and minimum_font * scale >= settings['floor']:
            return count
    return 1


def unique_output(source, directory=None, suffix='.pdf',tag='_省页打印'):
    source = Path(source)
    directory = Path(directory) if directory else source.parent
    base = source.stem + tag
    result = directory / (base + suffix)
    number = 2
    while result.exists() or Path(str(result)+'.report.json').exists() or result.resolve() == source.resolve():
        result = directory / (base + f'_{number}' + suffix)
        number += 1
    return result





def runtime_root():
    return Path(sys.executable).parent if getattr(sys,'frozen',False) else Path(__file__).resolve().parents[1]


def convert_word(source, folder, extension='pdf',shared=None,first=False):
    folder=Path(folder).resolve(); folder.mkdir(parents=True,exist_ok=True)
    binary=runtime_root()/'runtime/libreoffice/program/soffice.com'
    if not binary.exists(): binary=binary.with_suffix('.exe')
    if not binary.exists(): raise RuntimeError('缺少随程序提供的文档转换引擎，请使用完整发行文件夹。')
    profile=Path(shared) if shared else Path(folder)/'lo-profile'
    profile.mkdir(exist_ok=True)
    (profile/'user').mkdir(exist_ok=True)
    if not shared or extension=='warm':(profile/'user/registrymodifications.xcu').write_text('''<?xml version="1.0" encoding="UTF-8"?>
<oor:items xmlns:oor="http://openoffice.org/2001/registry"><item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="MacroSecurityLevel" oor:op="fuse"><value>3</value></prop></item><item oor:path="/org.openoffice.Office.Writer/Content/Update"><prop oor:name="Link" oor:op="fuse"><value>2</value></prop></item></oor:items>''',encoding='utf-8')
    env=os.environ.copy()
    env.update(TMP=str(folder),TEMP=str(folder),PYTHONDONTWRITEBYTECODE='1')
    env.pop('PYTHONHOME',None);env.pop('PYTHONPATH',None)
    env['PATH']=os.pathsep.join([str(binary.parent),os.environ['SystemRoot']+'/System32',os.environ['SystemRoot']])
    if getattr(sys,'frozen',False) and os.name=='nt':
        import ctypes
        ctypes.windll.kernel32.SetDllDirectoryW(None)
    # Disable Writer's default lossy image export, including intermediate preview renders.
    pdf_filter='pdf:writer_pdf_Export:'+json.dumps({
        'UseLosslessCompression':{'type':'boolean','value':'true'},
        'ReduceImageResolution':{'type':'boolean','value':'false'}},separators=(',',':'))
    if extension=='warm':
        blank=folder/'warm.rtf'
        blank.write_text(r'{\rtf1\ansi\fs22 A}',encoding='ascii')
        return subprocess.run([str(binary),f'-env:UserInstallation={profile.as_uri()}','--headless','--nodefault','--norestore','--nofirststartwizard',str(blank)],
            env=env,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if first:
        pdf_filter=pdf_filter.replace(':{',':{"PageRange":{"type":"string","value":"1-2"},',1)
    completed=subprocess.run([str(binary),f'-env:UserInstallation={profile.as_uri()}',
        '--headless','--norestore','--convert-to',pdf_filter if extension=='pdf' else 'docx:Office Open XML Text',
        '--outdir',str(folder),str(source)],capture_output=True,timeout=180,env=env,
        creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    target=Path(folder)/(Path(source).stem+'.'+extension)
    if completed.returncode or not target.exists():
        raise RuntimeError('Word 转换失败：文件可能加密、损坏或包含不支持的对象。')
    return target


def norm(text):
    return ''.join(text.split())


def check_docx_render(docx,pdf,info=None):
    info=info or word_fields.inspect(core.docx_data(docx))
    with fitz.open(pdf) as document:
        pages=[reading_order(p) for p in document]
        raw=''.join(lay.text(p) for p in document)
    return word_fields.verify(info,pages,raw)


def pdf_fingerprint(path):
    with fitz.open(path) as document:
        text=Counter(norm(''.join(p.get_text() for p in document)))
        images=Counter()
        for page in document:
            for image in page.get_images(full=True):
                try: images[fitz.Pixmap(document,image[0]).digest.hex()]+=1
                except Exception: images[str(document.extract_image(image[0]).get('image',b''))]+=1
        return text,images


def plan_pdf(document,profile):
    floor=PROFILES[profile]['floor']; maximum=PROFILES[profile]['maximum']
    for count in (4,2):
        if count>maximum: continue
        width,height=(842,595) if count==2 else (595,842)
        cols,rows=(2,1) if count==2 else (2,2)
        cw=(width-2*5*72/25.4-(cols-1)*6)/cols
        ch=(height-2*5*72/25.4-(rows-1)*6)/rows
        acceptable=True; unknown=False; minimum=None
        for page in document:
            scale=min(cw/page.rect.width,ch/page.rect.height)
            fonts=[s['size'] for b in page.get_text('dict')['blocks'] if 'lines' in b for l in b['lines'] for s in l['spans'] if s['text'].strip()]
            if not fonts: unknown=True
            else:
                value=min(fonts)*scale; minimum=min(value,minimum) if minimum is not None else value
                if value<floor: acceptable=False
        if acceptable: return {'nup':count,'minimum_font':minimum,'scanned_or_no_text':unknown}
    return {'nup':1,'minimum_font':None,'scanned_or_no_text':False}



def reading_order(p,columns=1):
    # Some Writer PDFs put punctuation in a separate run preceding the rest of the line.
    chars=[(c['origin'][1],c['origin'][0],c['c']) for b in p.get_text('rawdict',flags=fitz.TEXT_MEDIABOX_CLIP)['blocks']
           for l in b['lines'] for s in l['spans'] for c in s['chars']]
    result=[]
    for col in range(columns):
        rows=[]
        for y,x,c in sorted(chars):
            if min(columns-1,int(x*columns/p.rect.width))!=col:continue
            if not rows or y>rows[-1][0]+1.7:rows.append((y,[]))
            rows[-1][1].append((x,c))
        result.extend(c for _,line in rows for x,c in sorted(line,key=lambda a:a[0]))
    return norm(''.join(result))

def check_text(path,expected,columns=1,pictures=0):
    with fitz.open(path) as d:
        if ''.join(lay.text(p) for p in d)!=expected and ''.join(reading_order(p,columns) for p in d)!=expected:
            raise NeedsReview('回读时文字或顺序不一致，已拦截该方案')
        if sum(len(p.get_image_info()) for p in d)<pictures:raise NeedsReview('回读时图片数量不匹配')
        for p in d:
            for im in p.get_image_info():
                if not (p.rect+(-.5,-.5,.5,.5)).contains(fitz.Rect(im['bbox'])):raise NeedsReview('图片超出纸张边界')
        return len(d),min((s for p in d if (s:=lay.font(p))),default=None)

def verify_input(d):
    if d.needs_pass or not len(d): raise NeedsReview('文件已加密或无页面，请提供可读取的副本')
    if d.embfile_count() or d.get_ocgs():raise NeedsReview('文档含附件或可选图层，请先确认打印范围')
    for p in d:
        if list(p.annots() or []) or list(p.widgets() or []):
            raise NeedsReview(f'第 {p.number+1} 页有批注或表单，请先在原应用确认打印范围并导出打印版 PDF')

def summarize(v):
    return {k:v[k] for k in ('method','output_pages','font','nup','reason','best_font') if k in v}

def verify_reflow(baseline,rendered,word,docx,columns):
    """Only accept equivalent logical pages. Layout coordinates may change."""
    core.verify_docx(word,docx)
    checked=check_docx_render(docx,rendered)
    if pdf_fingerprint(rendered)!=pdf_fingerprint(baseline):
        raise NeedsReview('重排前后文字或图片不一致')
    def destinations(p):
        result=[]
        for link in p.get_links():
            if link['kind']==fitz.LINK_GOTO and 0<=link.get('page',-1)<len(p.parent):
                target=('page',link['page'])
            elif link['kind']==fitz.LINK_URI and link.get('uri','').lower().startswith(('https://','http://','mailto:')):
                target=('uri',link['uri'])
            else:raise NeedsReview('无法核对链接目标')
            result.append(target)
        return result
    with fitz.open(baseline) as before,fitz.open(rendered) as after:
        verify_input(after)
        if len(before)!=len(after):raise NeedsReview('重排改变了原页数或自动页码')
        declared=sum(checked['fields'].get(k,0) for k in ('hyperlink_elements','HYPERLINK'))
        if sum(len(p.get_links()) for p in before)<declared:
            raise NeedsReview('原版中可回读的链接少于 Word 声明的链接')
        for p,q in zip(before,after):
            if reading_order(p)!=reading_order(q,columns):
                raise NeedsReview(f'第 {p.number+1} 页的文字、顺序或页码发生变化')
            if destinations(p)!=destinations(q):
                raise NeedsReview(f'第 {p.number+1} 页的链接数量或目标发生变化')
            if Counter(x['digest'] for x in p.get_image_info(hashes=True))!=Counter(x['digest'] for x in q.get_image_info(hashes=True)):
                raise NeedsReview(f'第 {p.number+1} 页的图片发生变化')
            for im in q.get_image_info():
                if not (q.rect+(-.5,-.5,.5,.5)).contains(fitz.Rect(im['bbox'])):
                    raise NeedsReview('图片超出纸张边界')
    return checked

def linked_candidate(word,baseline,work,options,floor,margin,spacing,columns,progress,limit):
    if columns!=1:raise NeedsReview('双栏可能改变页码顺序，请使用单栏')
    if spacing<1:raise NeedsReview('行距不足可能使文字重叠，请将行距设为 1 倍或以上')
    progress('按原页重新分行，保留书签和自动页码')
    docx=work/'linked.docx'
    # Keep a small allowance for ink bounds when fitting two columns on A4.
    cell=(595-(2*margin+options.get('gap',2))*lay.MM)/2
    size=math.ceil(floor*2)/2+.5
    width=max(240,min(284,math.floor(cell*size/floor)-13))
    core.compact(SimpleNamespace(input=word,output=docx,min_font=size,font_scale=.1,
        margin_mm=margin,spacing=spacing,columns=1,preserve_fields=True,body_width=width))
    rd=convert_word(docx,work/'linked-render')
    progress('逐页核对正文、表格、页眉页脚和链接目标')
    checked=verify_reflow(baseline,rd,word,docx,columns)
    with fitz.open(rd) as d:
        sheets=[lay.inspect(p) for p in d]
    if any(s.unknown for s in sheets):raise NeedsReview('部分原页无法核对字号')
    cfg=options
    if options.get('recommended') and not options.get('manual'):
        cfg=dict(options,n=0,orient=0)
    post=planning.combined(sheets,floor,margin,cfg)
    if post['output_pages']>limit:raise NeedsReview('重新分行需要更多纸面')
    post['after_flow']=True
    progress('核对重排后的每个区域和每处链接')
    out=work/'linked-mix.pdf'
    lay.compose(rd,post,out,links=True)
    return dict(post,pdf=out,docx=None,reflow_check=checked)

def prepare(source,workspace,profile='balanced',mode='save',method='auto',fmt='pdf',style='fixed',
            floor=None,margin=7,spacing=1.,columns=1,progress=lambda x:None,ready=lambda x:None,compact_word=True,draft=lambda x:None,
            compression='off',image_dpi=200,image_quality=85,mix=None,cached=None,verified_import=None,print_check=False):
    work=Path(workspace).resolve();work.mkdir(parents=True,exist_ok=True)
    source=Path(source).resolve()
    ext=source.suffix.lower()
    if not source.is_file() or ext not in ('.pdf','.docx','.doc'):raise NeedsReview('请选择本机的 PDF、DOCX 或 DOC 文件')
    if fmt not in ('pdf','docx') or method not in ('auto','nup','trim','blocks','flow','mix') or mode not in ('save','convert'):raise ValueError('未知模式')
    floor=float(floor or PROFILES[profile]['floor'])
    if not (1<=floor<=72 and 0<=margin<=70 and .5<=spacing<=5 and columns in (1,2)):raise ValueError('自定义参数超出范围')
    cross=(ext=='.pdf') != (fmt=='pdf')
    image_config=images.settings(compression if cross else 'off',image_dpi,image_quality)
    original_hash=core.digest(source)
    if cached and cached['input_sha256']!=original_hash:
        raise NeedsReview('原件已经变化，请重新加载后再导出')
    progress('检查原件与打印范围')
    word=None;word_check=None;baseline=source;native=None
    if ext!='.pdf':
        progress('正在调用内置 Word 排版引擎')
        word=convert_word(source,work/'legacy','docx') if ext=='.doc' else source
        info=word_fields.inspect(core.docx_data(word))
        progress('核对 Word 原版、正文和页码')
        if cached:
            baseline=Path(cached['baseline'])
            if core.digest(baseline)!=cached['baseline_sha256']:raise NeedsReview('原版缓存已变化，请重新加载')
        else:baseline=convert_word(source,work/'baseline')
        proof=verified_import if print_check and ext=='.docx' and cached else None
        if (proof and Path(proof['source']).resolve()==source and
            all(proof[k]==cached[k] for k in ('input_sha256','baseline','baseline_sha256')) and
            proof['check'].get('missing_paragraphs')==0 and proof['check'].get('fields')==info['fields']):
            word_check=dict(proof['check'],reused_import=True)
            progress('已复用导入时的正文、表格和页码核对')
        else:word_check=check_docx_render(word,baseline,info)
    with fitz.open(baseline) as d:
        verify_input(d)
        ready(str(baseline))
        original_pages=len(d)
        if (word_check and word_check.get('reused_import') and
                len(proof.get('sheets',[]))==original_pages):
            sheets=[planning.decode(a) for a in proof['sheets']]
        else:sheets=[lay.inspect(p) for p in d]
        needs_raw=not print_check or method in ('flow','auto') or (mix and mix.get('flow'))
        raw=''.join(lay.text(p) for p in d) if needs_raw else None
        orig_font=min((s.size for s in sheets if s.size),default=None)
    unknown=any(s.unknown for s in sheets)
    unchanged=dict(method='original' if mode=='save' else 'copy',nup=1,font=orig_font,
                   output_pages=original_pages,pages=[],pdf=baseline,docx=word)
    fixed_word=bool(word_check and word_check['fields'])
    choices=[];failed=[];notes=[];scores=[];note=''
    editable=fmt=='docx' and style=='editable' and not word
    linked=bool(fixed_word and mode=='save' and fmt=='pdf' and method=='mix' and mix
                and mix.get('flow') and not mix.get('keep') and not mix.get('ranges'))
    fallback=''
    if mode=='save' and not editable:
        plans,failed=planning.candidates(sheets,method,floor,margin,fixed_word,mix)
        if linked:
            try:
                if unknown:raise NeedsReview('原件存在字号未知的页面')
                choices.append(linked_candidate(word,baseline,work,mix,floor,margin,spacing,columns,progress,plans[0]['output_pages']))
            except (RuntimeError,ValueError,subprocess.TimeoutExpired) as exc:
                fallback='未应用重新分行，已改用原页拼版。'+str(exc)
                failed.append(dict(method='flow',reason=str(exc)))
        for v in ([] if choices else plans):
            if v['output_pages']>=original_pages and method=='auto':
                failed.append(dict(summarize(v),reason='没有减少打印面数'));continue
            progress('逐页核对 · '+LABEL[v['method']])
            try:
                path=work/(v['method']+('-margins' if v.get('bands') else '')+'.pdf')
                lay.compose(baseline,v,path,links=fixed_word,preview=draft if not choices else None,
                            parallel=progress if print_check else None)
                if linked and v.get('links',{}).get('skipped'):raise NeedsReview('原页拼版存在未映射的链接')
                choices.append(dict(v,pdf=path,docx=None))
            except (RuntimeError,ValueError) as ex:
                if method=='mix':raise NeedsReview('组合方案未通过核对，请调整参数。'+str(ex)) from ex
                failed.append(dict(summarize(v),reason=str(ex)))
    mix_flow=not linked and method=='mix' and mix and mix.get('flow') and not mix.get('keep') and not mix.get('ranges')
    if editable or (mode=='save' and (method in ('auto','flow') or mix_flow) and compact_word and (original_pages>1 or method=='flow')):
        if not fixed_word:progress('生成可编辑文字并核对排版' if editable else '比较全文紧凑排版')
        try:
            docx=work/'tight.docx';pics=0
            if word:
                if fixed_word:raise NeedsReview('为保留链接、目录和页码，跳过全文重排')
                if mode=='save' and unknown:raise NeedsReview('存在字号未知的页面，保留原版')
                core.compact(SimpleNamespace(input=word,output=docx,min_font=floor,font_scale=.1,
                                             margin_mm=margin,spacing=spacing,columns=columns))
                expected=raw
            else:
                edit_pt=floor if mode=='save' else max(8,min(15,orig_font or 11))
                expected,notes,pics=wo.editable(baseline,docx,edit_pt,margin if mode=='save' else 15,
                    spacing if mode=='save' else 1.,columns if mode=='save' else 1,mode=='save',editable,progress)
                if not notes and expected!=raw:raise NeedsReview('源文字提取核对失败')
            if editable:docx=images.apply(docx,work,image_config,progress)
            rd=convert_word(docx,work/'readback')
            if word:
                check_docx_render(docx,rd)
                if pdf_fingerprint(rd)!=pdf_fingerprint(baseline):raise NeedsReview('Word 图文核对不一致')
            count,actual=check_text(rd,expected,columns if mode=='save' else 1,pics)
            if not editable and (not actual or actual<floor-.01):raise NeedsReview('全文重排未达到字号下限')
            if mix_flow:
                with fitz.open(rd) as compacted:
                    verify_input(compacted)
                    compact_sheets=[lay.inspect(p) for p in compacted]
                post=planning.combined(compact_sheets,floor,margin,mix)
                post_path=work/'flow-mix.pdf'
                lay.compose(rd,post,post_path)
                choices.append(dict(post,pdf=post_path,docx=None,after_flow=True))
            if word and not mix_flow:native=docx
            if not mix_flow:choices.append(dict(method='edit' if editable else 'flow',font=actual,nup=1,output_pages=count,
                                pages=[],docx=docx,pdf=rd))
        except (RuntimeError,ValueError,subprocess.TimeoutExpired) as e:
            if editable:raise NeedsReview('可编辑转换未通过校验，请切换至保真模式。'+str(e)) from e
            failed.append(dict(method='flow',reason=str(e)))
    if not editable and (method=='auto' or not choices or mode=='convert'):choices.append(unchanged)
    def rank(v):
        return (v['output_pages'],0 if v is unchanged else 1,-(v['font'] or 0),list(LABEL).index(v['method']))
    selected=min(choices,key=rank)
    if mode=='save' and not editable and selected['output_pages']>original_pages:
        failed.append(dict(summarize(selected),reason='结果比原件更长'))
        choices=[unchanged];selected=unchanged
    if mode=='save' and selected is unchanged:
        note='未找到同时满足内容与字号要求的更省页方案，已保留原版。'
    if unknown:note+='部分页面字号无法可靠测量，请核对扫描内容。'
    if editable:note+='可编辑版需对照原件，识别结果可能有误。'
    if ext=='.doc':note+='旧版 DOC 需确认转换后的布局。'
    if word and fmt=='docx' and not selected['docx']:note+='此拼版使用保真图片，文字不可编辑。'
    if not word and fmt=='docx' and not editable:note+='保真 Word 使用页面图片，文字不可编辑。'
    if fixed_word:note+='已按原页保留域显示内容，请核对打印效果。'
    elif word and fmt=='pdf':note+='请对照原件核对 Word 中的图表。'
    if word_check:
        word_check['links']=selected.get('links')
        if selected.get('bands'):
            word_check['single_pages']=[m['source_page'] for m in selected['pages'] if m.get('single')]
            note='保持原页顺序，收紧空白。'+('指定页面单独排印。' if word_check['single_pages'] else '')+('保真 Word 为图片页。' if fmt=='docx' else '')
    if selected.get('reflow_check'):
        word_check['reflow']=selected['reflow_check']
        note='已按原页重新分行，页码及链接核对通过。'
        small=sorted({m['source_page'] for m in selected['pages'] if (m.get('effective_min_font_pt') or 0)<floor-.01})
        word_check['small_pages']=small
        if small:note+=f"原页 {', '.join(map(str,small[:10]))} 等共 {len(small)} 页含小字，请放大检查。"
    elif fallback:note=fallback
    elif selected.get('after_flow'):note+='已在核对全文重排后叠加组合拼版。'
    preview=selected['pdf'];artifact=preview
    if fmt=='docx':
        artifact=selected['docx'] if (word or editable) else None
        if not artifact:
            artifact=work/'fixed.docx'
            draft(str(preview))
            wo.fidelity(preview,artifact,progress)
            if not word:artifact=images.apply(artifact,work,image_config,progress)
            progress('回读保真 Word 并逐页检查')
            rd=convert_word(artifact,work/'fixed-check')
            try:
                scores=wo.compare_pages(preview,rd)
            except NeedsReview as ex:
                if not image_config['applied']:raise
                image_config.update(applied=False,after=image_config['before'],reason='压缩版回读差异过大，保留原质量',detail=str(ex))
                artifact=work/'fixed.docx'
                rd=convert_word(artifact,work/'fixed-original')
                scores=wo.compare_pages(preview,rd)
            preview=rd
    elif word:
        preview=artifact=images.apply(artifact,work,image_config,progress)
    if core.digest(source)!=original_hash:raise NeedsReview('预览期间原件发生变化，请重新导入')
    if cached and core.digest(baseline)!=cached['baseline_sha256']:raise NeedsReview('核对期间原版发生变化，请重新加载')
    progress('核对完成')
    return dict(input=str(source),input_sha256=original_hash,source_pages=original_pages,output_pages=selected['output_pages'],
        reduction_percent=round(100*(1-selected['output_pages']/original_pages),1),mode=mode,method=selected['method'],
        method_label=LABEL[selected['method']],profile=profile,floor=floor,font=selected['font'],margin=margin,spacing=spacing,columns=columns,
        fmt=fmt,style=style,mix=mix,after_flow=bool(selected.get('after_flow')),image_compression=image_config,nup=selected['nup'],pages=selected['pages'],word_content_check=word_check,
        status='manual_review' if notes or editable or unknown or word else 'automatic_checks_passed_visual_review_required',
        review_note=note or '已完成自动核对，请查看打印效果。',review_regions=notes,word_page_diff=scores,
        plan={'scanned_or_no_text':unknown,'compared':[summarize(v) for v in choices],'excluded':failed},
        artifact=str(artifact),preview=str(preview),baseline=str(baseline),preview_sha256=core.digest(preview),
        output_sha256=core.digest(artifact),native=str(native) if native else '',review_required=bool(editable or notes),
        checks='原件哈希、可打印页面及适用的文字顺序、区域映射、图像差异或 Word 结构检查，仍需人工查看。')

def publish(result,directory=None,confirmed=False,extra_docx=False):
    if result['review_required'] and not confirmed:raise NeedsReview('请先对照原件，确认导出可编辑内容')
    source=Path(result['input']);artifact=Path(result['artifact'])
    if (core.digest(source)!=result['input_sha256'] or core.digest(artifact)!=result['output_sha256']
        or core.digest(result['preview'])!=result['preview_sha256']):raise NeedsReview('原件或预览已更新，请重新生成')
    if result.get('baseline_sha256') and core.digest(result['baseline'])!=result['baseline_sha256']:
        raise NeedsReview('原版缓存已变化，请重新生成预览')
    folder=Path(directory).resolve() if directory else source.parent
    folder.mkdir(exist_ok=True,parents=True)
    tag='_省页打印' if result['mode']=='save' else '_格式转换'
    dst=unique_output(source,folder,'.'+result['fmt'],tag)
    public={k:v for k,v in result.items() if k not in ('artifact','preview','baseline','native')}
    public.update(output=str(dst),user_acknowledged=confirmed)
    written=[]
    def stage(file,src,expected):
        tmp=file.with_name('.dieye-'+uuid.uuid4().hex+'.part')
        try:
            shutil.copyfile(src,tmp)
            if core.digest(tmp)!=expected or core.digest(src)!=expected:raise IOError('写入核对失败')
            if core.digest(source)!=result['input_sha256']:raise NeedsReview('原件已变化，请重新导入')
            if os.name=='nt':tmp.rename(file)
            else:os.link(tmp,file)
            written.append(file)
        finally:tmp.unlink(missing_ok=True)
    try:
        if extra_docx and result['native'] and result['fmt']=='pdf':
            aux=unique_output(source,folder,'.docx')
            stage(aux,result['native'],core.digest(result['native']));public['compact_docx']=str(aux)
        stage(dst,artifact,result['output_sha256'])
    except Exception:
        for path in written:path.unlink(missing_ok=True)
        raise
    return public

def process_file(source,directory=None,profile='balanced',progress=lambda text:None,compact_word=True,confirmed=False,**options):
    import render_cache
    with tempfile.TemporaryDirectory(prefix='dieye-',dir=render_cache.folder()) as work:
        result=prepare(source,work,profile,progress=progress,compact_word=compact_word,**options)
        return publish(result,directory,confirmed,extra_docx=not options)

