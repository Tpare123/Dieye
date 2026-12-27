"""叠页 · Windows offline print composer."""
import sys,os,tempfile,json,traceback,shutil,time
from pathlib import Path

import storage
if getattr(sys, 'frozen', False):
    # Do not inherit a plugin tree from another Qt installation.
    os.environ['QT_PLUGIN_PATH']=str(Path(sys._MEIPASS)/'PySide6/plugins')
    for key in ('QT_QPA_PLATFORM_PLUGIN_PATH','QML2_IMPORT_PATH'):
        os.environ.pop(key, None)
    if sys.argv[1:2] and sys.argv[1] in ('--warm','--verify-faces','--process','--prepare','--index','--print-check'):
        storage.worker()

def contain_worker():
    # This dedicated process and its own office subprocesses exit together on cancellation.
    if os.name!='nt':return
    import ctypes as ct
    from ctypes import wintypes as wt
    k=ct.WinDLL('kernel32',use_last_error=True)
    k.CreateJobObjectW.restype=wt.HANDLE
    handle=k.CreateJobObjectW(None,None)
    if not handle:return
    limits=(ct.c_uint32*(36 if ct.sizeof(ct.c_void_p)==8 else 28))()
    limits[4]=0x2000
    h=wt.HANDLE(handle)
    if not k.SetInformationJobObject(h,9,ct.byref(limits),ct.sizeof(limits)) or not k.AssignProcessToJobObject(h,wt.HANDLE(-1)):
        k.CloseHandle(h)

def command():
    # Keep worker imports isolated from the desktop and Qt.
    contain_worker()
    from engine import process_file,prepare
    req,resp=map(Path,sys.argv[2:4])
    state={}
    def event(**data):
        state.update(data)
        dest=req.with_name('event.json')
        part=dest.with_suffix('.part')
        try:
            part.write_text(json.dumps(state),encoding='utf8')
            part.replace(dest)
        except OSError:pass
    try:
        if sys.argv[1]=='--print-check':
            import hashlib
            payload_bytes=req.read_bytes()
            if hashlib.sha256(payload_bytes).hexdigest()!=os.environ.pop('DIEYE_JOB_SHA256',''):
                raise ValueError('校验请求已变化，请重试')
            args=json.loads(payload_bytes)
            args['print_check']=True
        else:
            args=json.loads(req.read_text(encoding='utf-8-sig'))
            args.pop('verified_import',None);args.pop('print_check',None)
        if sys.argv[1]=='--index':
            import preview
            result=preview.index(**args,event=event)
        elif sys.argv[1]=='--process':result=process_file(**args)
        else:
            result=prepare(**args,progress=lambda s:event(message=s),ready=lambda p:event(baseline=p),draft=lambda p:event(draft=p))
        payload={'ok':True,'result':result}
    except Exception as ex:
        payload={'ok':False,'error':str(ex) or type(ex).__name__,'detail':traceback.format_exc()}
    resp.write_text(json.dumps(payload),encoding='utf8')
    return 0 if payload['ok'] else 2

if __name__=='__main__' and len(sys.argv)==3 and sys.argv[1]=='--warm':
    contain_worker()
    from engine import convert_word
    convert_word(None,Path(sys.argv[2]),'warm')
    sys.exit(0)

if __name__=='__main__' and len(sys.argv)==4 and sys.argv[1]=='--verify-faces':
    from face_checks import group_task
    group_task(*sys.argv[2:]);sys.exit(0)

if __name__=='__main__' and len(sys.argv)>3 and sys.argv[1] in ('--process','--prepare','--index','--print-check'):
    sys.exit(command())

import pymupdf as fitz
import preview
from PySide6.QtCore import Qt,QProcess,QSize,QTimer,QUrl,QThread,Signal,QEvent,QSettings
from PySide6.QtGui import QPixmap,QIcon,QImage,QFont,QFontDatabase,QDesktopServices,QKeySequence,QShortcut,QPainter
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QApplication,QWidget,QMainWindow,QLabel,QPushButton,QHBoxLayout,QVBoxLayout,
    QListWidget,QFileDialog,QComboBox,QDoubleSpinBox,QSpinBox,QFrame,QScrollArea,QSizePolicy,QMessageBox,QDialog,
    QCheckBox,QLineEdit,QPlainTextEdit,QDialogButtonBox,QButtonGroup,QToolButton,QListWidgetItem,QProgressBar,QAbstractItemView)
from engine import runtime_root,publish,PROFILES,LABEL
import image_options as images
import integrity_core as core

ROOT=runtime_root()
ICONS={
 'plus':'M12 5v14M5 12h14','file':'M5 3h9l5 5v13H5z M14 3v6h5M9 13h6M9 17h6',
 'folder':'M2 6q0-2 2-2h6l3 3h7q2 0 2 2v9q0 2-2 2H4q-2 0-2-2zM3 10h18',
 'panel':'M3 4h18v16H3zM9 4v16','prev':'m15 6-6 6 6 6','next':'m9 6 6 6-6 6',
 'minus':'M5 12h14','export':'M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5',
 'retry':'M20 10a8 8 0 1 0-1 7M20 4v6h-6','fit':'M3 5v14M21 5v14M6 12h12m-3-3 3 3-3 3M9 9l-3 3 3 3',
 'printer':'M6 8V3h12v5M6 17H3V9h18v8h-3M6 14h12v7H6zM17 11h1',
 'shield':'M12 2 4 5v7q0 6 8 10 8-4 8-10V5zM8 12l3 3 5-6',
 'sliders':'M3 7h6m4 0h8M3 17h10m4 0h4M9 4h4v6H9zM13 14h4v6h-4z',
 'trash':'M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7'}
def icon(key,white=False):
    color='#ffffff' if white else '#2363a1'
    svg=f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="{ICONS[key]}" fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>'
    pix=QPixmap(40,40);pix.fill(Qt.transparent)
    p=QPainter(pix);QSvgRenderer(svg.encode()).render(p);p.end()
    return QIcon(pix)

def box(parent=None,h=False,margin=0,gap=8):
    w=QHBoxLayout(parent) if h else QVBoxLayout(parent)
    w.setContentsMargins(margin,margin,margin,margin);w.setSpacing(gap);return w

def frame(layout,name='',h=False,margin=0,gap=8,stretch=0):
    w=QFrame();w.setObjectName(name);layout.addWidget(w,stretch)
    return w,box(w,h,margin,gap)

def label(row,value,name='',stretch=0):
    l=QLabel(value);l.setTextFormat(Qt.PlainText);l.setObjectName(name);row.addWidget(l,stretch);return l

def button(row,title,callback,key='',name='',tip=None):
    b=QPushButton(title);b.setObjectName(name)
    if key:b.setIcon(icon(key,name=='primary'));b.setIconSize(QSize(17,17))
    b.setAccessibleName(tip or title)
    if tip:b.setToolTip(tip)
    b.clicked.connect(lambda checked=False:callback());row.addWidget(b);return b

class Segments(QFrame):
    changed=Signal(int)
    def __init__(self,row,names,selected=0):
        super().__init__();self.setObjectName('segments');row.addWidget(self)
        h=box(self,True,3,2);self.group=QButtonGroup(self)
        for i,name in enumerate(names):
            b=QPushButton(name);b.setCheckable(True);b.setObjectName('tab');h.addWidget(b,1);self.group.addButton(b,i)
        self.group.button(selected).setChecked(True);self.group.idClicked.connect(self.changed.emit)
    def index(self):return self.group.checkedId()
    def select(self,i):self.group.button(i).setChecked(True)

class Reveal(QThread):
    failed=Signal(str)
    def __init__(self,paths,parent):
        super().__init__(parent)
        self.paths=paths
    def run(self):
        try:
            from explorer_reveal import reveal
            errors=reveal(self.paths)
            if not errors:return
        except Exception:
            errors=[str(Path(self.paths[0]).parent)]
        self.failed.emit('文件已保存，无法自动选中，请打开 '+errors[0])

class Export(QThread):
    done=Signal(int,object)
    progress=Signal(str)
    def __init__(self,items,folder,confirmed,root,jobs):
        super().__init__();self.items=items;self.folder=folder;self.confirmed=confirmed;self.root=root;self.jobs=jobs
    def run(self):
        import subprocess
        for idx,r in self.items:
            if self.isInterruptionRequested():break
            try:
                if not r.get('estimated'):
                    publishable={k:v for k,v in r.items() if k!='options'}
                    self.done.emit(idx,(publish(publishable,self.folder,self.confirmed),r))
                    continue
                cached,proof,ticket=self.jobs[idx]
                if ticket is not None:
                    self.progress.emit('正在复用已核对的排版，检查原件与输出…' if ticket.done() else '正在完成后台逐页核对…')
                    deadline=time.monotonic()+1200
                    while not ticket.done():
                        if self.isInterruptionRequested():return
                        if time.monotonic()>deadline:raise RuntimeError('等待校验超时，请重新导出')
                        self.msleep(35)
                    final=ticket.result().copy()
                    if (Path(final['input'])!=Path(r['input']) or final['input_sha256']!=cached['input_sha256']
                            or final['baseline']!=cached['baseline'] or final['fmt']!='pdf'):
                        raise ValueError('校验结果已过期，请重新生成预览')
                else:
                    work=Path(tempfile.mkdtemp(prefix='export-',dir=self.root))
                    req=work/'request.json';resp=work/'result.json'
                    import hashlib
                    request=dict(source=r['input'],workspace=str(work),cached=cached,**r['options'])
                    if proof:request['verified_import']=proof
                    payload=json.dumps(request).encode('utf8')
                    req.write_bytes(payload)
                    env=dict(os.environ,DIEYE_JOB_SHA256=hashlib.sha256(payload).hexdigest())
                    args=[] if getattr(sys,'frozen',False) else [str(Path(__file__).resolve())]
                    with subprocess.Popen([sys.executable,*args,'--print-check',str(req),str(resp)],env=env,
                         creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as proc:
                        start=time.monotonic()
                        while proc.poll() is None:
                            if self.isInterruptionRequested() or time.monotonic()-start>1200:
                                proc.terminate()
                                raise RuntimeError('已取消导出或处理超时')
                            try:self.progress.emit(json.loads((work/'event.json').read_text('utf8'))['message'])
                            except (OSError,ValueError,KeyError):pass
                            self.msleep(60)
                    data=json.loads(resp.read_text('utf8'))
                    if not data['ok']:raise ValueError(data['error'])
                    final=data['result']
                final['baseline_sha256']=cached['baseline_sha256']
                if self.isInterruptionRequested():break
                if r['review_required'] or (r['pages'] and not final['pages'] and final['method']=='original'):
                    self.done.emit(idx,('review',final))
                    continue
                saved=publish(final,self.folder,self.confirmed)
                self.done.emit(idx,(saved,final))
            except Exception as exc:self.done.emit(idx,str(exc))

class Window(QMainWindow):
    def __init__(self,settings=None,data_base=None):
        super().__init__()
        self.setWindowTitle('叠页  ·  省页打印');self.setWindowIcon(QIcon(str(ROOT/'assets/dieye.ico')))
        self.setMinimumSize(620,290);self.resize(QSize(1240,820).boundedTo(self.screen().availableSize()-QSize(18,44)));self.setAcceptDrops(True)
        QFontDatabase.addApplicationFont(str(ROOT/'assets/fonts/NotoSansSC.ttf'))
        self.setFont(QFont('Microsoft YaHei UI',10))
        self.data_base=data_base or ROOT
        self.prefs=settings if settings is not None else storage.configuration(ROOT)[0]
        self.tmp=preview.session(ROOT)
        from preflight import Preflight
        self.preflight=Preflight(self)
        self.reveals=set()
        self.warm=None;self.recommended=False;self.cache={};self.originals={};self.excerpts={};self.stamps={}
        self.files=[];self.results={};self.errors={};self.history={};self.pending=[];self.positions={}
        self.directory=storage.setting(self.prefs,storage.OUTPUT);self.document=None;self.doc_path=None;self.page=0;self.zoom=1.;self.fit='page'
        self.revision=0;self.active=None;self.proc=None;self.job=0;self.writer=None;self.previous=-1
        self.timer=QTimer(self);self.timer.setSingleShot(True);self.timer.timeout.connect(self.recalc)
        self.poll=QTimer(self);self.poll.timeout.connect(self.update_progress)
        self.render_timer=QTimer(self);self.render_timer.setSingleShot(True);self.render_timer.timeout.connect(self.render)
        self.build_ui()
        if os.name=='nt' and ('--speed-check' in sys.argv or getattr(sys,'frozen',False)) and '--acceptance' not in sys.argv:
            self.warm=QProcess(self)
            args=[] if getattr(sys,'frozen',False) else [str(Path(__file__).resolve())]
            self.warm_temp=preview.session(ROOT)
            self.warm_root=Path(self.warm_temp.name)/'engine'
            self.warm.start(sys.executable,args+['--warm',str(self.warm_root)])
        self.setStyleSheet((ROOT/'assets/studio.qss').read_text('utf8').replace('@ASSET@',(ROOT/'assets').as_posix()))
        self.toggle(self.prefs.value('expanded',True,type=bool),False)
        self.update_controls();self.display()
        for key,action in [('Ctrl+P',self.print_current),('Ctrl+O',self.choose_files),('Ctrl+=',lambda:self.scale(1.2)),('Ctrl+-',lambda:self.scale(.83)),
                           ('PgUp',lambda:self.turn(-1)),('PgDown',lambda:self.turn(1)),('Ctrl+0',self.fit_page)]:
            QShortcut(QKeySequence(key),self,activated=action)
    def show_about(self):
        from about import About
        if not hasattr(self,'about_box'):
            self.about_box=About(self,ROOT)
        self.about_box.open()
    def build_ui(self):
        main=QWidget();self.setCentralWidget(main);root=box(main,gap=0)
        self.header,top=frame(root,'header',True,13,12)
        label(top,'').setPixmap(QPixmap(str(ROOT/'assets/dieye.png')).scaled(32,32,Qt.KeepAspectRatio,Qt.SmoothTransformation))
        label(top,'叠页','brand');top.addSpacing(16)
        self.mode=Segments(top,['省页排版','仅转换格式']);self.mode.changed.connect(self.changed);self.mode.setMaximumWidth(250)
        top.addStretch()
        self.shield=label(top,'');self.shield.setPixmap(icon('shield').pixmap(17,17))
        self.privacy=label(top,'本机处理 · 原件保留','muted')
        self.github=button(top,'',self.show_about,name='outline',tip='GitHub · 关于叠页与检查更新')
        self.github.setIcon(QIcon(str(ROOT/'assets/github.svg')))
        self.github.setIconSize(QSize(22,22))
        self.github.setFixedWidth(44)
        self.add=button(top,'添加文件',self.choose_files,'plus','outline','添加文件   Ctrl+O')
        _,body=frame(root,'body',True,0,0,1)
        self.sidebar,left=frame(body,'sidebar',margin=12,gap=10);self.sidebar.setFixedWidth(213)
        head=box(h=True);left.addLayout(head)
        self.file_title=label(head,'文件列表','section',1)
        self.clear=button(head,'',self.clear_queue,'trash','quiet','清空文件列表')
        self.queue=QListWidget();self.queue.setWordWrap(False);self.queue.setSpacing(2)
        self.queue.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.queue.setDragDropMode(QAbstractItemView.NoDragDrop);self.queue.setAcceptDrops(False)
        self.queue.currentRowChanged.connect(self.select);left.addWidget(self.queue)
        label(left,'可拖入多个文件','muted')
        _,center=frame(body,'workspace',gap=0,stretch=1)
        self.toolbar,tools=frame(center,'toolbar',True,9,5)
        self.panel=button(tools,'文件',lambda:self.toggle(self.sidebar.isHidden()),'panel','quiet','收起或展开文件列表')
        tools.addStretch();self.view=Segments(tools,['省页效果','原件']);self.view.changed.connect(self.switch_view);self.view.setMaximumWidth(192)
        tools.addStretch()
        self.retry=button(tools,'',self.retry_one,'retry','quiet','重新生成当前预览')
        self.progress=QProgressBar();self.progress.setRange(0,0);self.progress.setTextVisible(False);self.progress.setFixedHeight(3);center.addWidget(self.progress)
        self.scroll=QScrollArea();self.scroll.setFrameShape(QFrame.NoFrame);self.scroll.setWidgetResizable(False)
        self.scroll.setAlignment(Qt.AlignCenter);self.scroll.setAcceptDrops(False);self.scroll.viewport().setAcceptDrops(False)
        self.canvas=QLabel();self.canvas.setAlignment(Qt.AlignCenter);self.canvas.setObjectName('paper')
        self.scroll.setWidget(self.canvas);center.addWidget(self.scroll,1)
        self.wheel_target=None
        self.quick=QPlainTextEdit();self.quick.setReadOnly(True);self.quick.setObjectName('quick')
        self.quick.setMinimumWidth(60);self.quick.hide();center.addWidget(self.quick,1)
        self.empty,emp=frame(center,'empty',margin=16,gap=12,stretch=1);emp.addStretch()
        self.mark=label(emp,'');self.mark.setAlignment(Qt.AlignCenter)
        self.empty_title=label(emp,'','large');self.empty_title.setAlignment(Qt.AlignCenter)
        self.detail=label(emp,'','muted');self.detail.setWordWrap(True);self.detail.setAlignment(Qt.AlignCenter)
        self.call=button(emp,'添加文件',self.empty_click,'plus','outline');emp.setAlignment(self.call,Qt.AlignHCenter);emp.addStretch()
        self.navigation,nav=frame(center,'nav',True,7,4);nav.addStretch()
        self.prev=button(nav,'',lambda:self.turn(-1),'prev','quiet','上一页')
        self.counter=label(nav,'—');self.counter.setAlignment(Qt.AlignCenter);self.counter.setMinimumWidth(58)
        self.next=button(nav,'',lambda:self.turn(1),'next','quiet','下一页')
        nav.addSpacing(12)
        self.shrink=button(nav,'',lambda:self.scale(.83),'minus','quiet','缩小')
        self.percent=button(nav,'整页',self.fit_page,name='quiet',tip='恢复整页显示')
        self.enlarge=button(nav,'',lambda:self.scale(1.2),'plus','quiet','放大')
        self.fit_btn=button(nav,'',self.fit_width,'fit','quiet','适合宽度')
        nav.addStretch()
        self.filename=label(center,'','filename');self.filename.setAlignment(Qt.AlignCenter)
        right=QScrollArea();right.setWidgetResizable(True);right.setFrameShape(QFrame.NoFrame);right.setFixedWidth(270)
        self.settings_scroll=right
        right.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body.addWidget(right)
        page=QFrame();page.setObjectName('right');right.setWidget(page)
        form=box(page,margin=16,gap=10);label(form,'排版与输出','section')
        self.layout_box,lay=frame(form,gap=8)
        self.mix_box,mx=frame(lay,gap=7)
        self.smart=button(mx,'智能排页',self.smart_layout,'sliders','primary','自动选择阅读字号、每面页数、方向、边距与间隔，之后仍可手动修改')
        self.smart_note=label(mx,'','muted');self.smart_note.setWordWrap(True)
        label(mx,'每面打印几页','section')
        self.density=QButtonGroup(self)
        for line in [(0,1,2),(4,6,9)]:
            row=box(h=True,gap=5);mx.addLayout(row)
            for n in line:
                b=QPushButton(f'{n} 页' if n else '自动')
                b.setObjectName('density');b.setCheckable(True)
                self.density.addButton(b,n);row.addWidget(b,1)
        custom_row=box(h=True,gap=5);mx.addLayout(custom_row)
        custom_pages=QPushButton('自定义页数');custom_pages.setObjectName('density')
        custom_pages.setCheckable(True);self.density.addButton(custom_pages,100)
        custom_row.addWidget(custom_pages,1)
        self.page_count=QSpinBox();self.page_count.setRange(1,99);self.page_count.setValue(3)
        self.page_count.setSuffix(' 页');self.page_count.setAccessibleName('每面打印页数')
        self.page_count.setToolTip('每面 1–99 页，自动排列行列')
        self.page_count.valueChanged.connect(self.changed);custom_row.addWidget(self.page_count,1)
        self.density.button(0).setChecked(True)
        self.density.idClicked.connect(self.choose_density)
        self.density_note=label(mx,'','hint');self.density_note.setWordWrap(True)
        self.range_fields=[]
        self.range_toggle=button(mx,'分段设置  ▸',self.toggle_ranges,'sliders')
        self.range_panel,body=frame(mx,gap=6)
        self.range_panel.hide()
        label(body,'按原页码设置，每段另起一面。其余页沿用上方设置。','hint').setWordWrap(True)
        head=box(h=True,gap=3);body.addLayout(head)
        for title in ('起始页','结束页','每面页数'):label(head,title,'hint',1)
        head.addSpacing(31)
        self.range_rows=box(gap=5);body.addLayout(self.range_rows)
        button(body,'添加区间',self.add_range,'plus')
        self.direction=Segments(mx,['自动方向','纵向','横向']);self.direction.changed.connect(self.changed)
        gaprow=box(h=True);mx.addLayout(gaprow);label(gaprow,'页面间隔','',1)
        self.gap=QDoubleSpinBox();self.gap.setRange(0,40);self.gap.setValue(2);self.gap.setSuffix(' mm')
        self.gap.setDecimals(1);self.gap.setSingleStep(.5);self.gap.setKeyboardTracking(False)
        gaprow.addWidget(self.gap);self.gap.valueChanged.connect(self.changed)
        self.keep=QLineEdit();self.keep.setPlaceholderText('单独打印的原页，如 1,4-6')
        self.keep.setMaxLength(500);self.keep.textChanged.connect(self.changed);mx.addWidget(self.keep)
        self.mix_flow=QCheckBox('缩小文字，重新分行')
        self.mix_trim=QCheckBox('裁掉纸张四周的空白')
        self.mix_close=QCheckBox('缩短页面内部的大段留白')
        for check,tip in [(self.mix_trim,'只收窄外边，让同一格里的内容更大。'),
                          (self.mix_close,'把上下内容移近，保留原来的分行。'),
                          (self.mix_flow,'导出时尝试调整行距和分栏，可能改变分页。')]:
            mx.addWidget(check);check.setChecked(check!=self.mix_flow)
            check.toggled.connect(self.changed)
            if check is not self.mix_flow:label(mx,tip,'muted').setWordWrap(True)
        self.mix_note=label(mx,'','muted');self.mix_note.setWordWrap(True)
        button(mx,'恢复默认设置',self.reset_mix,name='quiet')
        label(lay,'阅读字号','muted');self.profile=Segments(lay,['清晰','均衡','极限'],1);self.profile.changed.connect(self.set_profile)
        h=box(h=True);lay.addLayout(h);self.font_note=label(h,'正文 ≥ 7.5 磅','hint',1)
        self.custom=button(h,'自定义',self.expand,'sliders','quiet')
        self.fields,advanced=frame(lay,'fields',margin=9,gap=5);self.fields.hide()
        def spin(name,lo,hi,value,step,suffix):
            r=box(h=True);advanced.addLayout(r);label(r,name,'',1)
            v=QDoubleSpinBox();v.setRange(lo,hi);v.setDecimals(1);v.setSingleStep(step);v.setValue(value);v.setSuffix(suffix);r.addWidget(v)
            v.valueChanged.connect(self.changed);return v
        self.floor=spin('参考字号',1,72,7.5,.1,' 磅');self.margin=spin('页边距',0,70,7,.5,' mm')
        self.spacing=spin('行距',.5,5,1,.1,' 倍')
        self.cols=Segments(advanced,['单栏','双栏']);self.cols.changed.connect(self.changed)
        label(advanced,'行距与分栏用于全文重排','muted')
        button(advanced,'恢复均衡设置',self.reset_values,name='quiet')
        label(form,'输出格式','muted')
        self.fmt=Segments(form,['PDF','Word']);self.fmt.changed.connect(self.changed)
        self.format_note=label(form,'仅转换格式时自动选择另一种格式。切回省页排版可自选。','muted');self.format_note.setWordWrap(True)
        self.style_box,style=frame(form,gap=5)
        self.word_style=Segments(style,['保真版','可编辑']);self.word_style.changed.connect(self.changed)
        self.style_note=label(style,'','muted');self.style_note.setWordWrap(True)
        self.image_box,img=frame(form,gap=5)
        label(img,'图片压缩 · 仅格式互转','muted')
        self.compression=QComboBox()
        self.compression.setAccessibleName('图片压缩')
        for key,(title,dpi,quality) in images.PRESETS.items():
            self.compression.addItem(title,key)
        img.addWidget(self.compression)
        self.compression.currentIndexChanged.connect(self.changed)
        self.image_custom,line=frame(img,h=True,gap=5)
        self.image_dpi=QSpinBox();self.image_quality=QSpinBox()
        for control,lo,hi,val,suffix,tip in [(self.image_dpi,96,600,200,' DPI','最大分辨率'),(self.image_quality,40,95,85,'','JPEG 质量')]:
            control.setRange(lo,hi);control.setValue(val);control.setSuffix(suffix)
            control.setKeyboardTracking(False);control.setAccessibleName(tip);control.setToolTip(tip)
            line.addWidget(control,1);control.valueChanged.connect(self.changed)
        self.image_quality.setPrefix('质量 ')
        self.image_note=label(img,'','muted');self.image_note.setWordWrap(True)
        self.image_note.setToolTip('压缩可能降低图片清晰度。保真 Word 按整页图片处理，建议选择高清或无损。')
        label(form,'保存位置','muted')
        self.output=button(form,'选择文件夹',self.choose_directory,'folder','outline')
        self.reset=button(form,'输出到原文件位置',self.reset_directory,name='outline')
        self.path_label=label(form,'','hint');self.path_label.setWordWrap(True)
        self.storage_btn=button(form,'存储位置与缓存',self.show_storage,'sliders','outline')
        self.storage_btn.setToolTip('查看配置与缓存目录，设置导出和缓存位置')
        form.addStretch()
        self.report_btn=button(form,'查看校验报告',self.show_report,'file','quiet')
        self.reveal_btn=button(form,'打开输出文件夹',self.reveal,'folder','quiet')
        self.file_note=label(form,'','muted');self.file_note.setWordWrap(True)
        self.footer,footer=frame(root,'footer',True,12,10)
        texts=box(gap=2);footer.addLayout(texts,1)
        self.summary=label(texts,'','section');self.info=label(texts,'','muted')
        for l in (self.summary,self.info,self.filename):l.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        self.cancel=button(footer,'取消',self.cancel_queue,name='quiet')
        self.batch=button(footer,'批量导出',lambda:self.export(True),name='outline')
        self.print_btn=button(footer,'打印',self.print_current,'printer','outline','打印当前文件  Ctrl+P')
        self.print_btn.setMinimumHeight(28)
        self.preflight.finished.connect(self.print_progress)
        self.start=button(footer,'导出当前文件',lambda:self.export(False),'export','primary')
        QApplication.instance().installEventFilter(self)
    def toggle(self,expanded,save=True):
        self.sidebar.setVisible(expanded)
        self.settings_scroll.setVisible(self.width()>=870 or not expanded)
        self.panel.setText('收起' if expanded else f'文件 {len(self.files)}')
        if save and self.width()>=870:self.prefs.setValue('expanded',expanded)
        self.render_timer.start(50)
    def expand(self):
        self.fields.setVisible(self.fields.isHidden())
        self.custom.setText('收起' if not self.fields.isHidden() else '自定义')
    def set_profile(self,i):
        self.floor.blockSignals(True);self.floor.setValue([9,7.5,6][i]);self.floor.blockSignals(False);self.changed()
    def reset_values(self):
        self.profile.select(1);self.cols.select(0);self.margin.setValue(7);self.spacing.setValue(1);self.set_profile(1)
    def pages_per_side(self):
        n=self.density.checkedId()
        return self.page_count.value() if n==100 else n
    def choose_density(self,n):
        self.recommended=False
        self.changed()
    def ranges(self):
        return [[field.value() for field in fields] for _,fields in self.range_fields]

    def toggle_ranges(self):
        self.range_panel.setVisible(self.range_panel.isHidden())
        self.update_controls()

    def add_range(self):
        start=min(999999,1+max((b for a,b,n in self.ranges()),default=0))
        widget,row=frame(self.range_rows,h=True,gap=3)
        fields=[]
        for title,value,limit in [('起始页',start,999999),('结束页',start,999999),('每面页数',2,99)]:
            field=QSpinBox()
            field.setRange(1,limit);field.setValue(value);field.setKeyboardTracking(False)
            field.setAccessibleName(title);field.setToolTip(title)
            field.setStyleSheet('QSpinBox { padding: 3px 1px; min-width: 0px; }')
            field.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
            row.addWidget(field,1);fields.append(field)
            field.valueChanged.connect(self.changed)
        delete=button(row,'',lambda:self.remove_range(widget),'trash',tip='删除区间')
        delete.setFixedWidth(29);delete.setStyleSheet('padding:0px')
        self.range_fields.append((widget,fields))
        self.changed()

    def remove_range(self,widget):
        self.range_fields=[pair for pair in self.range_fields if pair[0] is not widget]
        self.range_rows.removeWidget(widget);widget.hide();widget.deleteLater()
        self.changed()

    def smart_layout(self):
        i=self.queue.currentRow()
        if i not in self.cache or self.cache[i]['partial'] or self.active==i:return
        import planning
        meta=self.cache[i]
        sheets=meta.get('_decoded') or [planning.decode(a) for a in meta['sheets']]
        from itertools import product
        pool=[]
        try:
            for (profile,floor),(margin,gap) in product(enumerate((9,7.5,6)),[(7,2),(5,1),(9,3)]):
                for trim,close in [(False,False),(True,False),(True,True)]:
                    cfg=dict(n=0,gap=gap,trim=trim,close=close,keep=self.keep.text().strip(),ranges=self.ranges())
                    plan=planning.combined(sheets,floor,margin,cfg)

                    # Choose 6 pt only if it saves over 20% versus the larger presets.
                    cost=plan['output_pages']*(5 if profile==2 else 4)
                    rank=(cost,profile,planning.quality(plan,floor),close,trim)
                    pool.append((rank,margin,cfg,plan))
        except ValueError as e:
            self.info.setText(str(e));return
        rank,margin,cfg,plan=min(pool,key=lambda x:x[0])
        self.profile.select(rank[1]);self.set_profile(rank[1])
        self.mix_trim.setChecked(cfg['trim']);self.mix_close.setChecked(cfg['close'])
        # The smart preview compares original-page layouts only.
        self.mix_flow.setChecked(False)
        self.spacing.setValue(1);self.cols.select(0)
        self.margin.setValue(margin);self.gap.setValue(cfg['gap'])
        count=plan['nup']
        if not self.density.button(count):
            self.page_count.setValue(count)
            count=100
        self.density.button(count).setChecked(True)
        self.direction.select(0 if self.range_fields else 2 if plan['size'][0]>plan['size'][1] else 1)
        self.recommended=True
        self.changed()

    def reset_mix(self):
        for widget,_ in self.range_fields:self.remove_range(widget)
        self.range_panel.hide()
        self.mix_trim.setChecked(True);self.mix_close.setChecked(True);self.mix_flow.setChecked(False)
        self.reset_values();self.density.button(0).setChecked(True);self.page_count.setValue(3);self.recommended=False;self.direction.select(0);self.gap.setValue(2);self.keep.clear();self.changed()
    def options(self,i,printing=False):
        convert=self.mode.index()==1
        pdf=self.files[i].suffix.lower()=='.pdf'
        fmt=('docx' if pdf else 'pdf') if convert else ('pdf','docx')[self.fmt.index()]
        if printing:fmt='pdf'
        editable=fmt=='docx' and pdf and self.word_style.index()
        mix=None
        if not convert and not editable:
            mix=dict(trim=self.mix_trim.isChecked(),close=self.mix_close.isChecked(),
                flow=self.mix_flow.isChecked() and not (self.cache.get(i,{}).get('fixed') and (fmt=='docx' or self.cols.index() or self.spacing.value()<1)) and not self.range_fields and not self.keep.text().strip(),n=self.pages_per_side(),manual=self.pages_per_side()>0 and not self.recommended,recommended=self.recommended,
                orient=self.direction.index(),gap=self.gap.value(),keep=self.keep.text().strip(),ranges=self.ranges())
        return dict(mix=mix,profile=['clear','balanced','compact'][self.profile.index()],fmt=fmt,
            mode='convert' if convert else 'save',method='flow' if editable else 'auto' if convert else 'mix',
            style='editable' if editable else 'fixed',floor=self.floor.value(),margin=self.margin.value(),
            spacing=self.spacing.value(),columns=self.cols.index()+1,
            compression=self.compression.currentData() if not printing and pdf!=(fmt=='pdf') else 'off',
            image_dpi=self.image_dpi.value(),image_quality=self.image_quality.value())
    def update_controls(self):
        i=self.queue.currentRow();convert=self.mode.index()==1
        pdf=i<0 or self.files[i].suffix.lower()=='.pdf'
        if convert:self.fmt.select(1 if pdf else 0)
        self.fmt.setEnabled(not convert);self.layout_box.setVisible(not convert)
        self.style_box.setVisible(pdf and self.fmt.index()==1)
        edit=pdf and self.fmt.index()==1 and self.word_style.index()
        self.mix_box.setVisible(not edit)
        self.page_count.setVisible(self.density.checkedId()==100)
        n=self.pages_per_side()
        extra=f' · {len(self.range_fields)} 个区间' if self.range_fields else ''
        self.range_toggle.setText('分段设置'+extra+('  ▸' if self.range_panel.isHidden() else '  ▾'))
        self.density_note.setText('按字号和整份文件自动选择' if not n else
            f'智能推荐 · 默认每面 {n} 页' if self.recommended else f'每面 {n} 页 · 手动指定，文字可能变小')
        fixed=self.cache.get(i,{}).get('fixed',False)
        self.format_note.setVisible(convert)
        blocked=self.range_fields or self.keep.text().strip()
        self.mix_flow.setEnabled(not blocked and not (fixed and (self.fmt.index()==1 or self.cols.index() or self.spacing.value()<1)))
        self.mix_note.setText(
            '重排可能打乱原页范围。清空分段和单独打印页后可用。' if blocked else
            '拼版 Word 使用整页图片，无法保留可点击链接。请切换为 PDF 后重排。' if fixed and self.fmt.index()==1 else
            '为保持原页顺序，请在自定义中改成单栏、行距至少 1 倍。' if fixed and (self.cols.index() or self.spacing.value()<1) else
            '智能排页保留原分行。需要重排时，请在智能排页后勾选。导出时核对页码和链接，失败则改用原页拼版。' if fixed else
            '导出时调整文字和行距，可能改变分页。')
        self.style_note.setText('全文重排，扫描文字本地识别。请核对文字和公式。' if edit else '每页保留打印外观，文字不可逐字编辑。')
        self.view.group.button(0).setText('转换效果' if convert else '省页效果')
        applicable=convert or not self.files or any((p.suffix.lower()=='.pdf')!= (self.fmt.index()==0) for p in self.files)
        self.image_box.setVisible(applicable)
        config=images.settings(self.compression.currentData(),self.image_dpi.value(),self.image_quality.value())
        self.image_custom.setVisible(config['mode']=='custom')
        hint=images.description(config)
        if config['quality'] and pdf and self.fmt.index() and not edit:
            hint+='。保真版整页为图片，小字可能变模糊。'
        self.image_note.setText(hint)
        self.font_note.setText(f'参考 {self.floor.value():g} 磅')
        self.file_title.setText(f'文件列表  {len(self.files)}')
        self.panel.setText('收起' if not self.sidebar.isHidden() else f'文件 {len(self.files)}')
        folder=str(self.directory) if self.directory else '当前 · 各自源文件夹'
        self.path_label.setText(self.fontMetrics().elidedText(folder,Qt.ElideMiddle,215))
        self.path_label.setToolTip(folder)
    def output_path(self):
        i=self.queue.currentRow()
        return self.directory or (self.files[i].parent if 0<=i<len(self.files) else None)

    def active_cache(self):
        return Path(os.environ.get(storage.KEY) or self.data_base/'cache')

    def save_output(self,path):
        try:
            if path:
                path=Path(path).resolve()
                storage.separated(path,[self.active_cache(),self.data_base/'cache',
                    storage.setting(self.prefs,storage.CACHE)],self.data_base/'配置')
                storage.probe(path,create=False)
            storage.store(self.prefs,storage.OUTPUT,path)
        except OSError as error:
            QMessageBox.warning(self,'无法更改输出位置',str(error))
            return False
        self.directory=path
        self.update_controls()
        return True

    def choose_directory(self):
        d=QFileDialog.getExistingDirectory(self,'选择统一输出文件夹',str(self.output_path() or ROOT))
        if d:self.save_output(Path(d))

    def reset_directory(self):
        self.save_output(None)

    def save_cache(self,parent):
        try:
            dest=Path(parent)/'DieyeCache' if parent else self.data_base/'cache'
            if parent:
                if not Path(parent).is_dir() or dest.is_symlink() or dest.is_junction():
                    raise OSError('请选择可用的普通文件夹。')
                if dest.resolve().is_relative_to(self.active_cache().resolve()) or dest.resolve().is_relative_to(self.data_base/'配置'):
                    raise OSError('请在当前缓存和配置目录以外选择文件夹。')
            storage.separated(self.directory,[dest],self.data_base/'配置')
            storage.probe(dest)
            storage.store(self.prefs,storage.CACHE,dest if parent else None)
            return True
        except OSError as error:
            QMessageBox.warning(self,'无法更改缓存位置',str(error))
            return False

    def show_storage(self):
        dialog=QDialog(self)
        dialog.setWindowTitle('存储位置 · 叠页')
        dialog.resize(QSize(505,535).boundedTo(self.screen().availableSize()-QSize(20,55)))
        container=box(dialog,margin=12)
        area=QScrollArea()
        area.setWidgetResizable(True);area.setFrameShape(QFrame.NoFrame)
        container.addWidget(area,1)
        panel=QWidget();area.setWidget(panel)
        layout=box(panel,margin=8,gap=9)
        def open_dir(path):
            if not path or not path.is_dir() or not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
                QMessageBox.information(dialog,'目录不可用','请检查磁盘是否已连接。')
        def section(title,getter):
            row=box(h=True);layout.addLayout(row)
            label(row,title,'section',1)
            op=button(row,'打开',lambda:open_dir(getter()),'folder','quiet')
            field=QLineEdit();field.setReadOnly(True);field.setAccessibleName(title)
            layout.addWidget(field)
            def refresh():
                p=getter()
                field.setText(str(p) if p else '各自的原文件位置')
                field.setToolTip(field.text());field.setCursorPosition(0)
                op.setEnabled(bool(p))
                op.setToolTip('打开所在文件夹' if p else '使用原件所在位置，请先添加文件。')
            refresh()
            return refresh
        def hint(message):
            l=label(layout,message,'muted');l.setWordWrap(True)
            return l
        out=section('导出文件',self.output_path)
        row=box(h=True);layout.addLayout(row)
        button(row,'选择文件夹',lambda:(self.choose_directory(),out()))
        button(row,'输出到原文件位置',lambda:(self.reset_directory(),out()))
        hint('更改立即生效并记住选择。已导出的文件留在原处。')
        section('当前预览与打印缓存',self.active_cache)
        row=box(h=True);layout.addLayout(row)
        def change(reset=False):
            path=None if reset else QFileDialog.getExistingDirectory(dialog,'选择缓存的上级目录',str(self.active_cache().parent))
            if (reset or path) and self.save_cache(path):
                refresh_cache()
        button(row,'更改缓存位置',change)
        button(row,'恢复默认缓存',lambda:change(True))
        next_label=hint('')
        next_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        def refresh_cache():
            after=storage.setting(self.prefs,storage.CACHE) or self.data_base/'cache'
            next_label.setText(('下次启动使用：'+str(after)+'。' if after!=self.active_cache() else '')+
                '自选目录下会创建 DieyeCache。重启后生效，旧缓存不搬移。')
        refresh_cache()
        section('偏好设置',lambda:Path(self.prefs.fileName()).parent)
        hint('校验报告仅在软件内查看。请勿分享配置和缓存。')
        layout.addStretch()
        button(container,'完成',dialog.accept,name='primary')
        dialog.exec()
        dialog.deleteLater()

    def choose_files(self):
        dialog=QFileDialog(self,'添加待打印文件')
        dialog.setFileMode(QFileDialog.ExistingFiles)
        dialog.setNameFilter('支持的文档 (*.pdf *.docx *.doc)')
        if QApplication.testAttribute(Qt.AA_DontUseNativeDialogs):dialog.setOption(QFileDialog.DontUseNativeDialog)
        if dialog.exec():self.add_paths(dialog.selectedFiles())
        dialog.deleteLater()
    def dragEnterEvent(self,event):
        if event.mimeData().hasUrls() and not self.writer:event.acceptProposedAction()
    def dropEvent(self,event):
        self.add_paths([u.toLocalFile() for u in event.mimeData().urls()]);event.acceptProposedAction()
    def add_paths(self,paths):
        if self.writer:return
        before=len(self.files)
        for s in paths:
            p=Path(s).resolve()
            if not p.is_file() or p in self.files or p.suffix.lower() not in ('.doc','.docx','.pdf'):continue
            idx=len(self.files);self.files.append(p)
            item=QListWidgetItem(icon('file'),'');item.setToolTip(str(p));item.setSizeHint(QSize(172,64));self.queue.addItem(item)
            self.status(idx,'等待排版');self.pending.append(idx)
        if len(self.files)>before:
            self.queue.setCurrentRow(before);self.update_controls();self.start_job()
        elif paths:self.info.setText('没有新增文件，请检查格式或重复项。')
    def status(self,i,msg):
        item=self.queue.item(i)
        if item:
            name=self.fontMetrics().elidedText(self.files[i].name,Qt.ElideMiddle,133)
            item.setText(name+'\n'+self.fontMetrics().elidedText(msg,Qt.ElideRight,135))
    def select(self,i):
        if i<0:return
        if self.width()<870:self.toggle(False,False)
        self.view.select(0);self.update_controls()
        if i in self.pending:
            self.pending.remove(i);self.pending.insert(0,i)
        self.display();self.preflight.schedule()
    def changed(self,*_):
        self.update_controls()
        if not self.files or self.writer:return
        self.history.clear()
        self.results.clear()
        self.start.setEnabled(False);self.print_btn.setEnabled(False);self.batch.setEnabled(False);self.report_btn.setEnabled(False)
        self.info.setText('正在更新当前页…')
        self.timer.start(80)
    def recalc(self):
        for i in self.cache:self.plan_one(i)
        self.display()
        self.start_job();self.preflight.schedule()
    def plan_one(self,i):
        meta=self.cache[i]
        try:
            if not meta.get('partial') and self.stamps.get(i)!=self.file_stamp(i):
                raise ValueError('源文件已变化，请重新生成预览')
            r=preview.estimate(meta,self.options(i))
            self.results[i]=r;self.errors.pop(i,None)
            self.status(i,'首屏预览' if r['partial'] else f"{r['source_pages']} → {r['output_pages']} 面 · 估算")
        except (ValueError,RuntimeError,OSError) as ex:
            self.results.pop(i,None);self.errors[i]=str(ex);self.status(i,'请检查设置')
    def file_stamp(self,i):
        stat=self.files[i].stat()
        return stat.st_size,stat.st_mtime_ns
    def retry_one(self):
        i=self.queue.currentRow()
        if i<0 or self.writer:return
        self.preflight.reset()
        if self.active==i:self.stop_job()
        for mapping in (self.results,self.errors,self.history,self.cache,self.originals,self.excerpts):mapping.pop(i,None)
        if i in self.pending:self.pending.remove(i)
        self.pending.insert(0,i);self.display();self.start_job()

    def start_job(self):
        if self.proc or not self.pending or self.writer:return
        self.job+=1;self.active=i=self.pending.pop(0)
        self.folder=Path(self.tmp.name)/str(self.job);self.folder.mkdir()
        req=self.folder/'request.json';resp=self.folder/'result.json'
        self.last_event=None
        try:self.stamps[i]=self.file_stamp(i)
        except OSError:self.stamps[i]=None
        shared=str(self.warm_root/'lo-profile') if self.warm and self.warm.state()==QProcess.Running and (self.warm_root/'lo-profile/user/registrymodifications.xcu').exists() else None
        req.write_text(json.dumps(dict(source=str(self.files[i]),workspace=str(self.folder),shared=shared)),encoding='utf8')
        self.status(i,'正在生成预览')
        child=QProcess(self);self.proc=child
        self.job_start=time.monotonic()
        if self.queue.currentRow()==i:self.display()
        child.finished.connect(lambda *args:self.finish_job(child,resp,i))
        child.errorOccurred.connect(lambda error:self.finish_job(child,resp,i) if error==QProcess.FailedToStart else None)
        args=[] if getattr(sys,'frozen',False) else [str(Path(__file__).resolve())]
        self.poll.start(180);child.start(sys.executable,args+['--index',str(req),str(resp)])
        self.update_buttons()
    def update_progress(self):
        if self.proc is None:return
        if time.monotonic()-self.job_start>900:
            i=self.active;self.stop_job();self.cache.pop(i,None);self.results.pop(i,None);self.errors[i]='排版超时，请重试或改用整页拼版。';self.display();self.start_job();return
        try:
            event=self.folder/'event.json'
            stamp=event.stat().st_mtime_ns
            if self.last_event==stamp:return
            state=json.loads(event.read_text('utf8'))
            self.last_event=stamp
        except (OSError,ValueError):return
        i=self.active
        if i is None:return
        refresh=False
        if state.get('baseline') and self.originals.get(i)!=state['baseline']:
            self.originals[i]=state['baseline'];refresh=True
        meta=state.get('indexed') or state.get('first')
        if meta and (i not in self.cache or self.cache[i]['partial']!=meta['partial']):
            self.cache[i]=meta;self.plan_one(i);refresh=True
        if i==self.queue.currentRow():
            if refresh:self.display()
            message=state.get('message','读取原件')
            self.info.setText(message+' · '+str(int(time.monotonic()-self.job_start))+' 秒')
            if self.document is None and not self.quick.isVisible():self.detail.setText(message)
    def finish_job(self,child,resp,i):
        if self.proc is not child:return
        self.poll.stop();self.proc=None;self.active=None
        reuse=False
        try:
            if not resp.is_file():raise RuntimeError('排版进程未完成，请重试或检查安装文件。')
            data=json.loads(resp.read_text('utf8'))
            if not data['ok']:raise ValueError(data['error'])
            result=data['result']
            result['_verified_import']=True
            prior=self.cache.get(i,{})
            same=(i in self.results and not prior.get('partial',True)
                  and all(prior.get(k)==result[k] for k in ('baseline','input_sha256','baseline_sha256','sheets'))
                  and self.stamps.get(i)==self.file_stamp(i) and self.results[i]['options']==self.options(i))
            self.cache[i]=result;self.originals[i]=result['baseline']
            if same:
                result['_decoded']=prior['_decoded']
                self.results[i]['word_content_check']=result.get('word_content_check')
                reuse=self.document is not None and not self.timer.isActive()
            else:self.plan_one(i)
        except Exception as e:
            self.results.pop(i,None);self.cache.pop(i,None)
            self.errors[i]=str(e);self.status(i,'需处理 · 点击重试')
        child.deleteLater()
        if i==self.queue.currentRow():
            self.update_controls()
            if reuse:self.info.setText(self.fontMetrics().elidedText(self.info.toolTip(),Qt.ElideRight,max(320,self.width()-400)))
            else:self.display()
        self.update_buttons();self.start_job();self.preflight.schedule()
    def stop_job(self):
        self.timer.stop();self.poll.stop()
        if self.proc:
            child=self.proc;self.proc=None;self.active=None
            child.kill();child.waitForFinished(2200);child.deleteLater()
    def cancel_queue(self):
        if self.writer:self.writer.requestInterruption();return
        for i in self.pending+([] if self.active is None else [self.active]):
            self.cache.pop(i,None);self.results.pop(i,None)
            self.errors[i]='已取消。可重新生成预览。';self.status(i,'已取消')
        self.pending.clear();self.stop_job();self.display()
    def clear_queue(self):
        if self.writer:return
        self.preflight.reset();self.cancel_queue();self.close_doc();self.files.clear();self.results.clear()
        self.cache.clear();self.originals.clear();self.excerpts.clear();self.stamps.clear()
        self.history.clear();self.errors.clear();self.positions.clear();self.queue.clear()
        self.update_controls();self.display()
        self.tmp.cleanup();self.tmp=preview.session(ROOT)
    def empty_click(self):
        if self.files:self.retry_one()
        else:self.choose_files()
    def close_doc(self):
        if self.document is not None:self.document.close()
        self.document=None;self.doc_path=None;self.canvas.clear()
    def switch_view(self,*_):self.display()
    def display(self):
        i=self.queue.currentRow();r=self.results.get(i)
        self.close_doc()
        self.scroll.hide();self.quick.hide();self.empty.show()
        self.navigation.setVisible(self.height()>=410)
        self.counter.setText('—');self.filename.setText('');self.percent.setText('整页')
        self.mark.setPixmap(icon('file').pixmap(45,45))
        self.empty_title.setText('拖入 PDF 或 Word 文件')
        self.detail.setText('支持 PDF、DOCX、DOC  ·  可以一次添加多份')
        self.call.setVisible(i<0 or i in self.errors)
        self.call.setText('添加文件' if i<0 else '重新生成')
        self.summary.setText('准备就绪');self.info.setText('导入后自动生成预览，确认后再导出。')
        if i>=0:
            name=self.files[i].name
            self.filename.setText(self.fontMetrics().elidedText(name,Qt.ElideMiddle,max(240,self.scroll.width()-15)))
            self.filename.setToolTip(name)
            self.summary.setText('正在排版' if i==self.active or r else '等待排版')
            self.info.setText('正在本机生成预览，原件保持不变。')
            self.empty_title.setText('正在生成预览' if self.active in (None,i) else '已加入排版队列')
            self.detail.setText('正在读取真实版面，可切换到原件查看文字')
            original=self.view.index()==1
            if not r and (i not in self.errors or original):
                path=self.originals.get(i)
                if not path and self.files[i].suffix.lower()=='.pdf':path=str(self.files[i])
                if path:
                    try:
                        self.document=fitz.open(path);self.doc_path=path
                        if self.document.needs_pass or not len(self.document):raise ValueError()
                        self.page=min(len(self.document)-1,self.positions.get((i,1),0))
                        self.empty.hide();self.scroll.show();self.navigation.show();self.render();self.render_timer.start(40)
                        self.summary.setText('原件' if original else '原件先览 · 正在计算省页布局')
                    except Exception:self.close_doc()
                elif original and self.files[i].suffix.lower()=='.docx':
                    if i not in self.excerpts:self.excerpts[i]=preview.excerpt(self.files[i])
                    if self.excerpts[i]:
                        if self.quick.toPlainText()!=self.excerpts[i]:self.quick.setPlainText(self.excerpts[i])
                        self.quick.show();self.empty.hide()
                        self.summary.setText('原件 · 文字速览' if original else '文字速览 · 正在读取原版')
                        self.info.setText('仅显示开头文字，完整图文和分页将在读取后显示。')
            if i in self.errors and not (original and (self.document is not None or self.quick.isVisible())):
                self.empty_title.setText('已取消' if '已取消' in self.errors[i] else '无法生成预览')
                self.detail.setText(self.errors[i]);self.summary.setText('需要处理');self.info.setText('请查看预览区的原因，原件未改动。')
            elif r:
                try:
                    self.doc_path=r['baseline'] if self.view.index() else r['preview']
                    self.document=preview.Pages(r) if r.get('estimated') and not original else fitz.open(self.doc_path)
                    self.page=min(len(self.document)-1,self.positions.get((i,self.view.index()),0))
                    self.empty.hide();self.scroll.show();self.navigation.show()
                    self.render();self.render_timer.start(40)
                    n=r['output_pages'];delta=r['reduction_percent']
                    reduction=(f'节省 {delta:g}%' if delta>0 else '面数不变' if delta==0 else f'增加 {-delta:g}%')
                    title=f"{r['source_pages']} 页  →  {n} 面    ·    {reduction}    ·    {r['method_label']}"
                    if original:title=f"原件 · 共 {len(self.document)} 页"
                    elif r.get('partial'):title='首屏预览 · 正在分析后续页面'
                    elif r.get('estimated'):title='预计 '+title
                    self.summary.setText(title)
                    size=f"估算 {r['font']:.1f} 磅  ·  " if r['font'] else ''
                    info=r['image_compression']
                    compression=images.summary(info)+'  ·  ' if info['mode']!='off' else ''
                    msg=compression+size+r['review_note']
                    if i in self.history:
                        notice=r['review_note']+'  ·  ' if r.get('mix') and r['mix'].get('flow') else ''
                        msg=notice+'已保存到 '+self.history[i]['output']
                    self.info.setText(self.fontMetrics().elidedText(msg,Qt.ElideRight,max(320,self.width()-400)));self.info.setToolTip(msg)
                except Exception as ex:
                    self.close_doc();self.results.pop(i,None);self.errors[i]='预览读取失败：'+str(ex);return self.display()
        self.update_buttons()
    def update_buttons(self):
        i=self.queue.currentRow();visible=self.document is not None
        idle=self.writer is None;busy=bool(self.pending or self.proc)
        self.progress.setVisible(bool(self.proc or self.writer));self.cancel.setVisible(busy or not idle)
        self.start.setEnabled(visible and idle and i in self.results and self.active!=i and not self.timer.isActive())
        self.print_btn.setEnabled(self.start.isEnabled() and i in self.cache and not self.cache[i].get('partial'))
        button_text=('导出 Word' if self.options(i)['fmt']=='docx' else '导出 PDF') if i>=0 else '导出当前文件'
        if i in self.results and self.results[i]['review_required']:
            button_text='生成并核对' if self.results[i].get('estimated') else '确认保存 Word'
        self.start.setText(button_text)
        self.batch.setVisible(len(self.files)>1);self.batch.setEnabled(idle and not busy and bool(self.results))
        self.smart.setEnabled(idle and i in self.cache and self.active!=i and not self.cache[i]['partial'])
        self.smart_note.setVisible(not self.smart.isEnabled())
        self.smart_note.setText('正在导出，完成后可调整排版。' if not idle else
            '请先添加文件。' if i<0 else '原件未能读取，请查看预览区提示并重试。' if i in self.errors else
            '正在核对整份文件，完成后可智能排页。')
        self.file_note.setVisible(i not in self.history)
        self.file_note.setText('添加文件并完成预览核对后可打印，导出后可打开文件夹。' if i not in self.results and i not in self.errors else
            '成功导出后可打开输出文件夹。')
        self.retry.setEnabled(i>=0 and idle and self.active!=i)
        self.view.setEnabled(i>=0);self.reveal_btn.setEnabled(i in self.history)
        self.report_btn.setEnabled(i in self.results or i in self.errors)
        self.clear.setEnabled(idle and bool(self.files))
        for w in (self.add,self.mode,self.layout_box,self.style_box,self.image_box,self.output,self.reset,self.storage_btn):w.setEnabled(idle)
        self.fmt.setEnabled(idle and not self.mode.index())
        for b in (self.shrink,self.enlarge,self.fit_btn,self.percent):b.setEnabled(visible)
        self.prev.setEnabled(visible and self.page>0);self.next.setEnabled(visible and self.page+1<len(self.document))
    def render(self):
        if self.document is None:return
        p=self.document[self.page];v=self.scroll.viewport()
        if self.fit:
            self.zoom=max(.08,(v.width()-36)/p.rect.width)
            if self.fit=='page':self.zoom=min(self.zoom,max(.08,(v.height()-(8 if v.height()<240 else 28))/p.rect.height))
        scale=min(self.zoom*self.devicePixelRatioF(),5200/max(p.rect.width,p.rect.height))
        pix=p.get_pixmap(matrix=fitz.Matrix(scale,scale),alpha=False)
        img=QImage(pix.samples,pix.width,pix.height,pix.stride,QImage.Format_RGB888).copy()
        bitmap=QPixmap.fromImage(img);bitmap.setDevicePixelRatio(scale/self.zoom)
        self.canvas.setPixmap(bitmap);self.canvas.resize(bitmap.deviceIndependentSize().toSize())
        self.counter.setText(f'{self.page+1} / {len(self.document)}');self.percent.setText(f'{self.zoom:.0%}')
        self.positions[self.queue.currentRow(),self.view.index()]=self.page
        self.update_buttons()
    def eventFilter(self,obj,event):
        kind=event.type()
        if kind in (QEvent.MouseButtonPress,QEvent.MouseButtonDblClick):
            self.wheel_target=None
            if event.button()==Qt.LeftButton and isinstance(obj,QWidget):
                # The text editor and arrow buttons belong to the same field.
                field=obj
                while field is not None and field is not self:
                    if isinstance(field,(QSpinBox,QDoubleSpinBox,QComboBox)) or field is self.scroll.viewport():
                        if not self.isAncestorOf(field):break
                        self.wheel_target=field
                        if field is self.scroll.viewport():
                            event.accept()
                            return True
                        break
                    field=field.parentWidget()
        elif (kind==QEvent.WindowDeactivate and obj is self or
              kind==QEvent.Hide and obj is self.wheel_target or
              kind==QEvent.KeyPress and event.key() in (Qt.Key_Tab,Qt.Key_Backtab,Qt.Key_Escape)):
            self.wheel_target=None
        elif kind==QEvent.Wheel and isinstance(obj,(QSpinBox,QDoubleSpinBox,QComboBox)) and self.isAncestorOf(obj):
            if obj is not self.wheel_target:
                QApplication.sendEvent(self.settings_scroll.verticalScrollBar(),event)
                event.accept()
                return True
        if kind==QEvent.Wheel and self.document is not None and obj is self.scroll.viewport():
            dy=event.angleDelta().y()
            if self.wheel_target is not obj:
                if event.modifiers() & Qt.ControlModifier or self.scroll.verticalScrollBar().maximum()==0:
                    event.accept()
                    return True
                return False
            if dy and event.modifiers() & Qt.ControlModifier:
                self.scale(1.15 if dy>0 else 1/1.15);return True
            if dy and self.scroll.verticalScrollBar().maximum()==0:
                self.turn(-1 if dy>0 else 1);return True
        return super().eventFilter(obj,event)
    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,'settings_scroll'):
            narrow=self.width()<870
            if narrow!=getattr(self,'narrow',None):
                self.narrow=narrow
                self.shield.setVisible(not narrow);self.privacy.setVisible(not narrow)
                self.header.layout().setSpacing(5 if narrow else 12)
                self.toggle(False if narrow else self.prefs.value('expanded',True,type=bool),False)
            compact=self.height()<455
            if compact!=getattr(self,'compact',None):
                self.compact=compact
                for bar,m in ((self.header,13),(self.toolbar,9),(self.navigation,7),(self.footer,12)):
                    padding=3 if compact else m
                    bar.layout().setContentsMargins(m,padding,m,padding)
            self.mark.setVisible(not compact)
            self.navigation.setVisible(self.height()>=410 or self.empty.isHidden())
            self.empty.layout().setContentsMargins(*([4 if self.height()<410 else 16]*4))
            self.empty.layout().setSpacing(4 if self.height()<410 else 12)
            self.filename.setVisible(self.height()>=395)
            self.render_timer.start(60)
    def turn(self,step):
        if self.document is not None:
            self.page=min(len(self.document)-1,max(0,self.page+step));self.render();self.scroll.verticalScrollBar().setValue(0)
    def scale(self,factor):
        self.fit=None;self.zoom=max(.1,min(5,self.zoom*factor));self.render()
    def fit_page(self):self.fit='page';self.render()
    def fit_width(self):self.fit='width';self.render()
    def show_report(self):
        i=self.queue.currentRow();r=self.results.get(i)
        if not r:QMessageBox.information(self,'需要处理',self.errors.get(i,''));return
        if r.get('estimated') and not r.get('word_content_check') and i==self.active:
            QMessageBox.information(self,'正在分析','原件核对尚未完成。导出时将完整检查每一页。');return
        rows=[self.files[i].name,'',r['method_label']+f"    {r['source_pages']} 页 → {r['output_pages']} 面",r['review_note'],r['checks'],'','方案比较']
        check=r.get('word_content_check')
        if check and check.get('fields'):
            fields=check['fields']
            rows[-1:-1]=['Word 内容核对',f"已核对 {check['paragraphs_checked']} 个段落，未匹配 0 个",
                         '正文和表格按顺序逐字一致（忽略空白）' if check['exact_body'] else '正文与表格顺序已核对',
                         ' · '.join(f'{key} × {count}' for key,count in fields.items())]
            if check.get('single_pages'):
                rows.insert(-1,'保留单页的原页码  '+ '、'.join(map(str,check['single_pages'])))
            if check.get('links') and r['fmt']=='pdf':
                rows.insert(-1,f"已映射 {check['links']['copied']} 处链接，未映射 {check['links']['skipped']} 处")
            rows.insert(-1,'')
        cfg=r['image_compression']
        rows[2:2]=['图片压缩  ·  '+cfg['label'],images.description(cfg)]
        if cfg['mode']!='off':
            rows.insert(4,images.summary(cfg))
            if cfg.get('detail'):rows.insert(5,cfg['detail'])
        for v in r['plan']['compared']+r['plan']['excluded']:
            f=v.get('font') or v.get('best_font')
            rows.append('  ·  '.join(filter(None,[LABEL[v['method']],str(v['output_pages'])+' 面' if 'output_pages' in v else '',f'{f:.2f} 磅' if f else '',v.get('reason')])))
        if r['review_regions']:rows+=['','请核对以下区域（百分比从页面顶部计算）']
        for a in r['review_regions']:rows.append(f"原第 {a['page']} 页   {a['region']}   {a['type']}")
        if r['fmt']=='docx':rows+=['','Word 在其他电脑上可能重新分页，精确打印建议导出 PDF。']
        if i in self.history:rows+=['',self.history[i]['output']]
        d=QDialog(self);d.setWindowTitle('校验报告');d.resize(580,490);v=box(d,margin=16)
        t=QPlainTextEdit();t.setReadOnly(True);t.setPlainText('\n'.join(rows));v.addWidget(t)
        button(v,'关闭',d.accept,name='outline');d.exec()
    def reveal(self):
        r=self.history.get(self.queue.currentRow())
        if r:self.reveal_outputs([r['output']])
    def reveal_outputs(self,paths):
        if not paths:return
        task=Reveal(paths,self)
        self.reveals.add(task)
        task.failed.connect(self.info.setText)
        task.finished.connect(lambda:self.reveals.discard(task))
        task.finished.connect(task.deleteLater)
        task.start()
    def print_progress(self):
        job=self.preflight
        i=self.queue.currentRow()
        if (not job.key or not job.eligible(i) or self.files[i]!=job.key[0]
                or self.options(i,printing=True)!=job.key[1]):return
        if job.result:
            self.status(i,f"{job.result['source_pages']} → {job.result['output_pages']} 面 · 可打印")
        elif job.error:self.status(i,'打印核对未完成 · 点击打印查看')

    def print_current(self):
        i=self.queue.currentRow()
        if not self.print_btn.isEnabled() or self.writer or self.timer.isActive() or i not in self.cache:return
        try:
            from print_dialog import PrintDialog
            dlg=PrintDialog(self,i)
            dlg.setAttribute(Qt.WA_DeleteOnClose)
            dlg.open()
        except Exception as e:QMessageBox.warning(self,'无法打开打印设置',str(e))
    def export(self,all_files):
        if self.writer or self.timer.isActive() or (not all_files and self.queue.currentRow() not in self.results):return
        if self.directory:
            try:
                storage.separated(self.directory,[self.active_cache()],self.data_base/'配置')
                storage.probe(self.directory,create=False)
            except OSError as error:
                QMessageBox.warning(self,'输出文件夹不可用',f'{error}\n请重新选择输出位置，或点击“输出到原文件位置”。')
                return
        items=sorted(self.results.items()) if all_files else [(self.queue.currentRow(),self.results[self.queue.currentRow()])]
        warn=[]
        if all_files and len(items)<len(self.files):warn.append(f'有 {len(self.files)-len(items)} 份文件未通过检查，仅导出其余 {len(items)} 份。')
        items=[(i,r) for i,r in items if self.active!=i]
        if not items:return
        risky=[self.files[i].name for i,r in items if r['review_required'] and not r.get('estimated')]
        if risky:warn.append('可编辑转换或 OCR 可能识别错误，请先核对校验报告和原件。\n'+'、'.join(risky))
        if warn and QMessageBox.question(self,'确认导出','\n'.join(warn)+'\n\n确认继续导出？',QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:return
        for i,r in items:
            if not r.get('estimated'):
                r['options']=self.options(i)
                r['baseline_sha256']=self.cache[i]['baseline_sha256']
        jobs={}
        self.saved_paths=[]
        for i,r in items:
            if not r.get('estimated'):continue
            meta=self.cache[i]
            cached={k:r[k] for k in ('input_sha256','baseline_sha256','baseline')}
            if not meta.get('_verified_import') or any(meta[k]!=v for k,v in cached.items()):
                self.info.setText('请等待原件核对完成或重新生成预览。')
                return
            proof=None
            if self.files[i].suffix.lower()=='.docx' and meta.get('word_content_check'):
                proof=dict(source=str(self.files[i]),**cached,check=meta['word_content_check'],sheets=meta['sheets'])
            ticket=self.preflight.for_export(self.files[i],r['options'],cached)
            jobs[i]=(cached,proof,ticket)
        if self.preflight.proc and not any(job[2] for job in jobs.values()):self.preflight.reset()
        self.writer=Export(items,self.directory,bool(risky),self.tmp.name,jobs)
        self.writer.progress.connect(self.info.setText)
        self.writer.done.connect(self.saved);self.writer.finished.connect(self.export_complete)
        self.info.setText('正在生成打印文件并完整核对…');self.update_buttons();self.writer.start()
    def saved(self,i,r):
        if isinstance(r,str):
            if self.writer and self.writer.isInterruptionRequested():
                self.status(i,'已取消导出');return
            self.status(i,'保存失败')
            QMessageBox.warning(self,'保存失败',self.files[i].name+'\n'+r);return
        saved,final=r
        self.results[i]=final
        if saved=='review':
            self.queue.setCurrentRow(i);self.view.select(0);self.display()
            self.status(i,'请核对后保存')
            if final['review_required']:
                self.info.setText('请对照原件。再次点击导出确认保存。')
            else:
                QMessageBox.warning(self,'未导出','拼版未通过核对，已显示原版。请查看校验报告并调整方案。')
            return
        self.saved_paths.append(saved['output'])
        self.history[i]=saved;self.status(i,'已保存 · '+saved['fmt'].upper())
    def export_complete(self):
        self.writer.deleteLater();self.writer=None;self.display();self.start_job()
        self.reveal_outputs(self.saved_paths)
        i=self.queue.currentRow()
        if i in self.results and not self.results[i].get('estimated') and i not in self.history and self.results[i]['review_required']:
            self.info.setText('已生成可编辑预览，请对照原件，确认后再次点击导出。')
    def closeEvent(self,e):
        if self.writer:
            QMessageBox.information(self,'正在保存','请等待当前导出完成。');e.ignore();return
        if any(t.isRunning() for t in self.reveals):
            e.ignore();QTimer.singleShot(120,self.close);return
        self.preflight.reset();self.stop_job();self.close_doc()
        if self.warm:self.warm.kill();self.warm.waitForFinished(3000);self.warm_temp.cleanup()
        self.tmp.cleanup();self.prefs.sync();e.accept()

if __name__=='__main__':
    if sys.platform == 'win32':
        # Match the desktop shortcut before Qt creates any native windows.
        import ctypes
        set_app_id = ctypes.OleDLL('shell32').SetCurrentProcessExplicitAppUserModelID
        set_app_id.argtypes = (ctypes.c_wchar_p,)
        set_app_id('local.dieye.printstudio')
    app=QApplication(sys.argv);app.setStyle('Fusion')
    def choose_cache(path,error):
        message = f"无法在以下位置创建预览缓存\n{path}\n\n{error}\n\n请选择可写的文件夹。叠页会在其中创建 DieyeCache，如需保留离线目录设置，请取消并先重新连接磁盘。"
        if QMessageBox.question(None,'选择缓存位置',message,QMessageBox.Ok|QMessageBox.Cancel)!=QMessageBox.Ok:
            return None
        return QFileDialog.getExistingDirectory(None,'选择可写的缓存位置')
    try:
        if '--acceptance' in sys.argv or '--speed-check' in sys.argv:
            base=ROOT
            prefs=QSettings(str(Path(sys.argv[2]).with_suffix('.ini')),QSettings.IniFormat)
        else:
            prefs,base=storage.configuration(ROOT)
        if not storage.select(base,prefs,choose_cache):
            sys.exit(1)
        storage.setting(prefs,storage.OUTPUT)
    except OSError as error:
        QMessageBox.critical(None,'无法初始化存储位置',str(error))
        sys.exit(1)
    if len(sys.argv)>3 and sys.argv[1]=='--speed-check':
        from speed_check import run
        sys.exit(run(app,Window,sys.argv[2:]))
    if '--acceptance' in sys.argv:
        from desktop_check import run
        sys.exit(run(app,Window,sys.argv[2:]))
    window=Window(prefs,base);window.show()
    if base!=ROOT:
        window.info.setText('安装目录在系统盘或不可写，数据目录为 '+str(base))
        window.info.setToolTip(window.info.text())
    if window.directory and not window.directory.is_dir():
        QMessageBox.warning(window,'输出目录已离线','已保留原设置。导出前请重新连接磁盘或选择输出文件夹。')
    if len(sys.argv)>1:window.add_paths(sys.argv[1:])
    sys.exit(app.exec())

