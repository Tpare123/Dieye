"""Windows print queues and per-job settings. Never write system defaults."""
import ctypes as ct
from contextlib import contextmanager
import re
import win32print as wp
import win32gui as gui
import win32con as C
import pymupdf as fitz
from PIL import Image

def names():
    rows=wp.EnumPrinters(wp.PRINTER_ENUM_LOCAL|wp.PRINTER_ENUM_CONNECTIONS,None,4)
    try:default=wp.GetDefaultPrinter()
    except OSError:default=''
    return sorted({r['pPrinterName'] for r in rows},key=lambda n:(n!=default,n.casefold())),default

@contextmanager
def opened(name):
    handle=wp.OpenPrinter(name)
    try:yield handle
    finally:wp.ClosePrinter(handle)

def capabilities(name):
    with opened(name) as h:
        cfg=wp.GetPrinter(h,2)
    if not cfg['pDevMode']:raise ValueError('缺少打印驱动，请在 Windows 中安装后刷新。')
    def cap(key,default):
        try:return wp.DeviceCapabilities(name,cfg['pPortName'],key)
        except Exception:return default
    paper=list(zip(cap(C.DC_PAPERNAMES,[]),cap(C.DC_PAPERS,[])))
    return cfg['pDevMode'],paper,cap(C.DC_DUPLEX,0)==1,cap(C.DC_COLORDEVICE,1)!=0,cfg['Status']

def properties(name,mode,hwnd):
    with opened(name) as h:
        out=wp.GetPrinter(h,2)['pDevMode']
        ok=wp.DocumentProperties(hwnd,h,name,out,mode,C.DM_IN_BUFFER|C.DM_IN_PROMPT|C.DM_OUT_BUFFER)
        if ok<0:raise ValueError('驱动未能打开打印机属性')
        return out if ok==1 else None

def configure(name,mode,paper,landscape,color,duplex):
    with opened(name) as h:
        cfg=wp.GetPrinter(h,2)
        if cfg['Status'] & 0x1083:raise ValueError('打印队列已暂停、离线或报错，请检查设备后刷新。')
        out=cfg['pDevMode']
        if paper:
            mode.Fields &= ~(C.DM_PAPERLENGTH|C.DM_PAPERWIDTH|C.DM_FORMNAME)
            mode.PaperSize=paper;mode.Fields|=C.DM_PAPERSIZE
        mode.Orientation=2 if landscape else 1
        mode.Copies=1;mode.Scale=100;mode.Duplex=duplex;mode.Color=2 if color else 1
        mode.Fields|=C.DM_ORIENTATION|C.DM_COPIES|C.DM_SCALE|C.DM_DUPLEX|C.DM_COLOR
        if wp.DocumentProperties(0,h,name,out,mode,C.DM_IN_BUFFER|C.DM_OUT_BUFFER)!=1:
            raise ValueError('打印机拒绝了这些设置，请刷新后重试。')
        if duplex>1 and out.Duplex!=duplex:raise ValueError('驱动不支持所选双面方式。')
        if paper and out.PaperSize!=paper:raise ValueError('驱动不支持所选纸张。')
        return out

def pages(value,total):
    result=[];used=set()
    for token in re.split('[,，、]',value.strip()):
        pair=re.fullmatch(r'\s*(\d{1,6})(?:\s*[-–]\s*(\d{1,6}))?\s*',token)
        if not pair:raise ValueError('请输入排版后的面号，例如 1,3-5')
        a,b=int(pair[1]),int(pair[2] or pair[1])
        if not 1<=a<=b<=total:raise ValueError(f'面号应在 1–{total} 内，且起点不能大于终点。')
        for n in range(a-1,b):
            if n in used:raise ValueError('打印范围有重复，请检查面号。')
            result.append(n);used.add(n)
    return result

def sequence(selected,copies,duplex,collate):
    if not collate and not duplex:
        for index in selected:
            for _ in range(copies):yield index
        return
    for copy in range(copies):
        yield from selected
        if duplex and len(selected)%2 and copy+1<copies:yield None

def geometry(dc):
    w,h,dx,dy=[wp.GetDeviceCaps(dc,i) for i in (8,10,88,90)]
    if min(w,h,dx,dy)<=0:raise ValueError('无法读取可打印区域')
    return w,h,dx,dy

def placement(rect,area,shrink):
    w,h,dx,dy=area
    rotate=(rect.width>rect.height)!=(w/dx>h/dy)
    a,b=(rect.height,rect.width) if rotate else (rect.width,rect.height)
    scale=min(w*72/dx/a,h*72/dy/b)
    if shrink:scale=min(1,scale)
    width,height=min(w,round(a*scale*dx/72)),min(h,round(b*scale*dy/72))
    return (w-width)//2,(h-height)//2,width,height,90 if rotate else 0

def raster(page,width,height,angle,gray):
    a,b=(page.rect.height,page.rect.width) if angle else (page.rect.width,page.rect.height)
    zoom=min(width/a,height/b,(24000000/(a*b))**.5)
    pix=page.get_pixmap(matrix=fitz.Matrix(zoom,zoom).prerotate(angle),
        colorspace=fitz.csGRAY if gray else fitz.csRGB,alpha=False)
    return Image.frombytes('L' if gray else 'RGB',(pix.width,pix.height),pix.samples).convert('RGB')

_gdi=ct.WinDLL('gdi32',use_last_error=True)
_blit=_gdi.StretchDIBits
_blit.argtypes=[ct.c_void_p]+[ct.c_int]*8+[ct.c_void_p,ct.c_void_p,ct.c_uint,ct.c_ulong]
_blit.restype=ct.c_int

def draw(dc,page,area,gray,shrink):
    import struct
    x,y,w,h,angle=placement(page.rect,area,shrink)
    image=raster(page,w,h,angle,gray)
    iw,ih=image.size;stride=(iw*3+3)&~3
    header=struct.pack('<IiiHHIIiiII',40,iw,-ih,1,24,0,stride*ih,0,0,0,0)
    data=image.tobytes('raw','BGR',stride,1)
    if _blit(int(dc),x,y,w,h,0,0,iw,ih,data,header,0,0x00CC0020)<=0:
        raise OSError('驱动无法绘制此面，打印已中止。')

def send(name,mode,doc,order,title,gray,shrink,progress,output=None):
    dc=gui.CreateDC('WINSPOOL',name,mode)
    started=False
    try:
        area=geometry(dc)
        job=wp.StartDoc(dc,(title,output,None,0));started=True
        for pos,index in enumerate(order):
            if not progress(pos):raise InterruptedError('已要求取消打印。已送入设备的纸张可能继续打印。')
            wp.StartPage(dc)
            if index is not None:draw(dc,doc[index],area,gray,shrink)
            wp.EndPage(dc)
        wp.EndDoc(dc);started=False
        return job
    finally:
        if started:
            try:wp.AbortDoc(dc)
            except Exception:pass
        gui.DeleteDC(dc)
