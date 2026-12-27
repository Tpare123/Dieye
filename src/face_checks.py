"""Partition by output face. Each process owns its own MuPDF documents."""
import json,os,sys,subprocess,tempfile
from pathlib import Path
import pymupdf as fitz
from integrity_core import digest
import layout as lay

def group_task(request,response):
    try:
        args=json.loads(Path(request).read_text('utf8'))
        src,dst=args['paths']
        if [digest(f) for f in (src,dst)]!=args['hashes']:
            raise lay.NeedsReview('核对期间文档发生变化')
        with fitz.open(src) as original,fitz.open(dst) as output:
            for p in original:
                if p.rotation:p.remove_rotation()
            data=args['plan']
            lay.check_map(original,output,data,part=args['part'],parts=args['parts'])
            scores={i:m['render_difference'] for i,m in enumerate(data['pages'])
                    if (m['output_page']-1)%args['parts']==args['part']}
        result=dict(scores=scores)
    except Exception as ex:result=dict(error=str(ex) or '区域核对异常')
    Path(response).write_text(json.dumps(result),encoding='utf8')

def check(source,output,candidate,progress):
    count=min(7,max(1,(os.cpu_count() or 2)//2),len(output)//3)
    if count<2:
        lay.check_map(source,output,candidate)
        return
    paths=[source.name,output.name]
    hashes=[digest(f) for f in paths]
    exe=[sys.executable]
    if not getattr(sys,'frozen',False):exe.append(str(Path(__file__).with_name('app.py')))
    children=[]
    with tempfile.TemporaryDirectory(dir=Path(output.name).parent) as tmp:
        try:
            for part in range(1,count):
                req=Path(tmp)/f'{part}.json';resp=req.with_suffix('.out')
                req.write_text(json.dumps(dict(paths=paths,hashes=hashes,plan=candidate,
                    parts=count,part=part)),encoding='utf8')
                child=subprocess.Popen(exe+['--verify-faces',str(req),str(resp)],
                     creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                children.append((child,resp,part))
            lay.check_map(source,output,candidate,part=0,parts=count)
            for child,resp,part in children:
                if child.wait(timeout=900)!=0 or not resp.is_file():
                    raise lay.NeedsReview('部分打印面未能完成核对')
                result=json.loads(resp.read_text('utf8'))
                if 'error' in result:raise lay.NeedsReview(result['error'])
                for i,m in enumerate(candidate['pages']):
                    if (m['output_page']-1)%count==part:
                        score=result['scores'].get(str(i))
                        if score is None or not 0<=score<=.032:
                            raise lay.NeedsReview('打印区域核对不完整')
                        m['render_difference']=score
                progress(f'正在核对拼版文字和图像 · {part+1}/{count} 组')
            if [digest(f) for f in paths]!=hashes:raise lay.NeedsReview('核对期间文档发生变化')
        finally:
            for child,_,_ in children:
                if child.poll() is None:child.kill();child.wait()
