"""Print the checked layout via a Windows queue, independent of export format."""
import json
from pathlib import Path
from PySide6.QtCore import Qt,QTimer,QEvent
from PySide6.QtGui import QPixmap,QImage
from PySide6.QtWidgets import (QDialog,QLabel,QPushButton,QHBoxLayout,QVBoxLayout,QWidget,
    QComboBox,QLineEdit,QSpinBox,QCheckBox,QScrollArea,QMessageBox,QFileDialog,QProgressBar,
    QApplication,QFrame)
import pymupdf as fitz
import print_spool as spool
import preview

class PrintDialog(QDialog):
    def __init__(self,window,index):
        super().__init__(window)
        self.setWindowTitle('打印  ·  叠页')
        self.setMinimumSize(620,290)
        from PySide6.QtCore import QSize
        self.resize(QSize(960,730).boundedTo(window.screen().availableSize()-QSize(18,44)))
        self.setFont(window.font())
        self.setStyleSheet(window.styleSheet()+"""
        QDialog {background:#fff}
        #paperArea {background:#e8eef5;border-radius:10px}
        #printTitle {font-size:21px;font-weight:bold;color:#102f53}
        #paperView {background:white;border:1px solid #cad5e0}
        #problem {color:#a94412}
        #hint {font-size:12px;color:#226c70}
        """)
        self.index=index;self.preflight=window.preflight
        self.source=window.files[index];self.print_folder=window.directory or self.source.parent;meta=window.cache[index]
        self.opts=window.options(index,printing=True)
        self.doc=self.result=self.mode=self.worker=None
        self.pending=preview.estimate(meta,self.opts)
        self.pos=min(window.page,self.pending['output_pages']-1)
        if window.view.index():
            self.pos=next((m['output_page']-1 for m in self.pending['pages'] if m['source_page']==window.page+1),self.pos)
        self.doc=preview.Pages(self.pending)
        self.device_error='';self.failure='';self.busy=False;self.abort=False
        self.wheel=None;self.loading=True
        def row(v):
            r=QHBoxLayout();r.setSpacing(7);v.addLayout(r);return r
        def label(v,text,style=''):
            l=QLabel(text);l.setWordWrap(True);l.setObjectName(style);v.addWidget(l);return l
        def combo(v,items=()):
            c=QComboBox();c.addItems(items);v.addWidget(c,1 if isinstance(v,QHBoxLayout) else 0)
            c.currentIndexChanged.connect(self.update_view)
            return c
        def button(v,title,slot,style='outline'):
            b=QPushButton(title);b.setObjectName(style);b.setAutoDefault(False)
            b.clicked.connect(lambda:slot());v.addWidget(b);return b
        root=QVBoxLayout(self);root.setContentsMargins(18,14,18,14);root.setSpacing(10)
        self.heading=QWidget();root.addWidget(self.heading)
        head=QHBoxLayout(self.heading);head.setContentsMargins(0,0,0,0);label(head,'打印','printTitle');head.addStretch()
        name=label(head,self.fontMetrics().elidedText(self.source.name,Qt.ElideMiddle,450),'muted')
        name.setToolTip(str(self.source))
        body=row(root);body.setSpacing(15)
        self.panel=QScrollArea();self.panel.setWidgetResizable(True);self.panel.setFrameShape(QFrame.NoFrame)
        self.panel.setFixedWidth(326);self.panel.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        form=QWidget();self.panel.setWidget(form);body.addWidget(self.panel)
        v=QVBoxLayout(form);v.setContentsMargins(1,2,10,4);v.setSpacing(7)
        pr=row(v);label(pr,'打印机','section');pr.addStretch()
        button(pr,'刷新',self.refresh,'quiet')
        self.properties=button(pr,'打印机属性',self.preferences,'quiet')
        self.device=combo(v);self.device.setMinimumWidth(0)
        self.device.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.device.currentIndexChanged.connect(self.select_device)
        self.device_note=label(v,'读取 Windows 打印队列…','hint')
        copies=row(v);label(copies,'份数');self.copies=QSpinBox()
        self.copies.setRange(1,999);self.copies.setFixedWidth(91);copies.addWidget(self.copies)
        self.copies.valueChanged.connect(self.update_view)
        self.collate=QCheckBox('逐份打印');self.collate.setChecked(True);copies.addWidget(self.collate)
        label(v,'打印范围','section')
        self.which=combo(v,['全部打印面','当前预览面','自定义范围'])
        self.ranges=QLineEdit();self.ranges.setPlaceholderText('例如 1,3-5');v.addWidget(self.ranges)
        self.ranges.textChanged.connect(self.update_view)
        label(v,'按排版后的面号选择，每面只打印一次拼版。','muted')
        self.reverse=QCheckBox('逆序打印');v.addWidget(self.reverse)
        self.reverse.toggled.connect(self.update_view)
        label(v,'纸张与打印方式','section')
        sizes=row(v);self.paper=combo(sizes);self.orient=combo(sizes,['自动方向','纵向','横向'])
        self.duplex=combo(v);self.side_note=label(v,'','muted')
        self.color=combo(v)
        self.fit=combo(v,['适合可打印区域','仅缩小超出部分'])
        v.addStretch()
        self.right=QFrame();self.right.setObjectName('paperArea');body.addWidget(self.right,1)
        pane=QVBoxLayout(self.right);pane.setContentsMargins(14,12,14,12)
        self.caption=label(pane,'正在计算打印版面…','section');self.caption.setAlignment(Qt.AlignCenter)
        self.view=QLabel();self.view.setAlignment(Qt.AlignCenter);self.view.setMinimumSize(1,1)
        from PySide6.QtWidgets import QSizePolicy
        self.view.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Ignored)
        pane.addWidget(self.view,1)
        nav=row(pane);nav.addStretch()
        self.prev=button(nav,'上一面',lambda:self.turn(-1))
        self.number=label(nav,'');self.number.setAlignment(Qt.AlignCenter);self.number.setMinimumWidth(98)
        self.nxt=button(nav,'下一面',lambda:self.turn(1));nav.addStretch()
        self.note=label(pane,'','muted')
        self.progress=QProgressBar();self.progress.setRange(0,0);self.progress.setFixedHeight(4)
        root.addWidget(self.progress)
        foot=row(root);self.status=label(foot,'正在检查原件…');foot.setStretch(0,1)
        self.cancel=button(foot,'取消',self.reject)
        self.go=button(foot,'打印',self.submit,'primary');self.go.setMinimumWidth(115);self.go.setEnabled(False)
        self.frames={}
        self.warm=QTimer(self);self.warm.setSingleShot(True)
        self.warm.timeout.connect(lambda:self.prefetch())
        self.direction=1
        self.timer=QTimer(self);self.timer.setSingleShot(True);self.timer.timeout.connect(self.paint_sheet)
        self.watch=QTimer(self);self.watch.timeout.connect(self.tick)
        self.loading=False;self.ranges.hide();self.selection=None
        self.area_cache={};self.default_device=''
        QApplication.instance().installEventFilter(self)
        QTimer.singleShot(0,self.prepare)

    def prepare(self):
        if not self.isVisible():return
        try:
            self.preflight.ensure(self.index,self.opts)
            self.work=self.preflight.work
            self.worker=self.preflight.proc
            if self.worker:
                self.preflight.finished.connect(self.checked)
                self.watch.start(300)
                self.tick()
            else:self.checked()
        except Exception as exc:
            self.failure='未通过打印校验。'+str(exc)
            self.progress.hide()
        self.refresh()

    def tick(self):
        try:
            data=json.loads((self.work/'event.json').read_text('utf8'))
            if self.mode:self.status.setText(data.get('message','正在核对打印版…'))
        except (OSError,ValueError):pass

    def checked(self):
        self.worker=None;self.watch.stop();self.progress.hide()
        try:
            r=self.preflight.result
            if not r or self.work!=self.preflight.work:
                raise ValueError(self.preflight.error or '排版已变更，请重新打开打印窗口。')
            self.preflight.verify(r)
            doc=fitz.open(r['preview'])
            if not len(doc) or len(doc)!=r['output_pages']:raise ValueError('打印面数不一致')
            old=len(self.doc);self.doc.close();self.doc=doc
            self.frames.clear();self.warm.stop()
            self.pos=min(self.pos,len(doc)-1);self.result=r
            if old!=len(doc):
                if self.which.currentIndex()!=0:
                    self.which.setCurrentIndex(2);self.ranges.clear()
                self.note.setText(f'重排后从 {old} 面变为 {len(doc)} 面，请确认范围。'+r['review_note'])
            else:self.note.setText(r['review_note'])
        except Exception as e:self.failure='未通过打印校验。'+str(e)
        self.update_view()

    def refresh(self):
        old=self.device.currentText();self.loading=True;self.device.clear()
        try:
            items,default=spool.names();self.default_device=default
            self.device.addItems(items)
            self.device.setCurrentText(old if old in items else default)
            self.device_error='' if items else '没有可用打印机。请在 Windows 添加设备后刷新。'
        except Exception as e:self.device_error='读取打印机失败。'+str(e)
        self.loading=False;self.select_device()

    def select_device(self,*_):
        if self.loading:return
        self.mode=None;self.loading=True;self.area_cache.clear()
        self.paper.clear();self.duplex.clear();self.color.clear()
        name=self.device.currentText()
        if name:
            try:
                self.mode,papers,duplex,color,status=spool.capabilities(name)
                self.device_error=''
                for title,code in papers:self.paper.addItem(title.strip(),code)
                if not papers:self.paper.addItem('驱动默认纸张',0)
                self.duplex.addItem('单面打印',1)
                if duplex:
                    self.duplex.addItem('双面打印 · 长边翻转',2)
                    self.duplex.addItem('双面打印 · 短边翻转',3)
                self.side_note.setText('双面多份按整份分隔，必要时补空白背面。' if duplex else '此驱动未提供自动双面打印。')
                if color:self.color.addItem('彩色',2)
                self.color.addItem('黑白 / 灰度',1)
                self.apply_mode(False)
                self.device_note.setText('Windows 打印队列 · '+('默认打印机' if name==self.default_device else '已选择'))
            except Exception as e:self.mode=None;self.device_error='无法读取设备。'+str(e)
        if not self.mode:self.device_note.setText(self.device_error)
        self.properties.setEnabled(self.mode is not None)
        self.loading=False;self.update_view()

    def apply_mode(self,all_settings):
        def select(combo,value):
            i=combo.findData(value)
            combo.setCurrentIndex(max(0,i))
        select(self.paper,self.mode.PaperSize)
        select(self.color,self.mode.Color)
        if all_settings:
            select(self.duplex,self.mode.Duplex)
            self.orient.setCurrentIndex(self.mode.Orientation)
            self.copies.setValue(max(1,self.mode.Copies))

    def preferences(self):
        try:
            mode=spool.properties(self.device.currentText(),self.mode,int(self.winId()))
            if mode:
                self.loading=True;self.mode=mode;self.area_cache.clear();self.apply_mode(True)
        except Exception as e:QMessageBox.warning(self,'打印机属性',str(e))
        finally:self.loading=False;self.update_view()
    def turn(self,delta):
        self.direction=delta
        order=self.navigation()
        if self.pos in order:self.pos=order[max(0,min(order.index(self.pos)+delta,len(order)-1))]
        self.update_view()

    def navigation(self):
        if self.which.currentIndex()==1:return list(range(len(self.doc)))
        try:return self.selected()
        except ValueError:return []

    def selected(self):
        if self.which.currentIndex()==1:ids=[self.pos]
        elif self.which.currentIndex()==2:ids=spool.pages(self.ranges.text(),len(self.doc))
        else:ids=list(range(len(self.doc)))
        if self.reverse.isChecked():ids.reverse()
        return ids

    def update_view(self,*_):
        if self.loading or self.busy or self.doc is None:return
        self.go.setEnabled(False);self.ranges.setVisible(self.which.currentIndex()==2)
        order=self.navigation()
        key=(self.which.currentIndex(),self.ranges.text(),self.reverse.isChecked())
        if order and (self.pos not in order or (key!=self.selection and self.selection is not None and
                (self.which.currentIndex()==2 or self.reverse.isChecked()!=self.selection[-1]))):
            self.pos=order[0]
        self.selection=key
        self.prev.setEnabled(bool(order) and self.pos!=order[0]);self.nxt.setEnabled(bool(order) and self.pos!=order[-1])
        self.number.setText(f'第 {self.pos+1} / {len(self.doc)} 面')
        self.caption.setText('打印预览' if self.result else '排版估算 · 正在校验')
        self.collate.setVisible(self.duplex.currentIndex()<=0)
        if not self.result:self.note.setText(self.pending['review_note'])
        self.warm.stop();self.timer.start(0)

    def configured(self):
        if not self.mode:raise ValueError(self.device_error or '请选择打印机')
        rect=self.doc[0].rect
        landscape=self.orient.currentIndex()==2 or (self.orient.currentIndex()==0 and rect.width>rect.height)
        return spool.configure(self.device.currentText(),self.mode,self.paper.currentData(),
                               landscape,self.color.currentData()==2,self.duplex.currentData())

    def paint_sheet(self):
        if not self.doc or self.busy:return
        self.go.setEnabled(False)
        try:
            key=(self.paper.currentIndex(),self.orient.currentIndex(),self.duplex.currentIndex(),
                 self.color.currentIndex(),bool(self.result))
            if key not in self.area_cache:
                mode=self.configured()
                dc=spool.gui.CreateDC('WINSPOOL',self.device.currentText(),mode)
                try:
                    self.area_cache[key]=(spool.geometry(dc),*[spool.wp.GetDeviceCaps(dc,c) for c in (110,111,112,113)])
                finally:spool.gui.DeleteDC(dc)
            area,pw,ph,ox,oy=self.area_cache[key]
            if min(pw,ph)<=0:pw,ph=area[:2];ox=oy=0
            key=(key,self.fit.currentIndex(),self.view.width(),self.view.height())
            def frame(pos):
                token=(key,pos)
                if token in self.frames:return self.frames[token]
                page=self.doc[pos]
                x,y,w,h,angle=spool.placement(page.rect,area,self.fit.currentIndex()==1)
                factor=max(.02,min((self.view.width()-6)/pw,(self.view.height()-6)/ph))
                bitmap=spool.raster(page,max(1,round(w*factor)),max(1,round(h*factor)),angle,self.color.currentData()==1)
                from PIL import Image
                canvas=Image.new('RGB',(max(1,round(pw*factor)),max(1,round(ph*factor))),'white')
                canvas.paste(bitmap,(round((x+ox)*factor),round((y+oy)*factor)))
                image=QImage(canvas.tobytes(),canvas.width,canvas.height,canvas.width*3,QImage.Format_RGB888).copy()
                pix=QPixmap.fromImage(image)
                if len(self.frames)>=8:self.frames.pop(next(iter(self.frames)))
                self.frames[token]=pix
                return pix
            self.view.setPixmap(frame(self.pos))
            order=self.navigation()
            if self.pos in order:
                ahead=order.index(self.pos)+self.direction
                if 0<=ahead<len(order) and (key,order[ahead]) not in self.frames:
                    def prefetch():
                        if self.doc and not self.busy:
                            try:frame(order[ahead])
                            except Exception:pass
                    self.prefetch=prefetch;self.warm.start(140)
            ids=self.selected()
            n=self.copies.value()
            sheets=((len(ids)+1)//2 if self.duplex.currentData()>1 else len(ids))*n
            if self.failure:raise ValueError(self.failure)
            if self.result:
                self.status.setText(f'已核对   ·   {len(ids)} 面 × {n} 份   ·   预计 {sheets} 张纸')
                self.go.setEnabled(True)
            else:self.status.setText('正在核对拼版区域，可先设置打印参数。')
        except Exception as e:
            self.status.setText(self.failure or str(e))
            if not self.mode:self.view.clear()

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,'timer'):
            compact=self.height()<495 or self.width()<730
            self.heading.setVisible(not compact)
            self.layout().setContentsMargins(*((6,5,6,5) if compact else (18,14,18,14)))
            self.layout().setSpacing(4 if compact else 10)
            self.panel.setFixedWidth(300 if compact else 326)
            self.update_view()

    def eventFilter(self,obj,event):
        if event.type() in (QEvent.MouseButtonPress,QEvent.MouseButtonDblClick):
            self.wheel=None
            if isinstance(obj,QWidget) and event.button()==Qt.LeftButton:
                while obj and obj!=self:
                    if isinstance(obj,(QComboBox,QSpinBox)):
                        self.wheel=obj;break
                    obj=obj.parentWidget()
        elif event.type()==QEvent.Wheel and isinstance(obj,(QComboBox,QSpinBox)) and self.isAncestorOf(obj):
            if self.wheel is not obj:
                QApplication.sendEvent(self.panel.verticalScrollBar(),event)
                event.accept();return True
        elif event.type()==QEvent.WindowDeactivate and obj is self:self.wheel=None
        return False

    def submit(self):
        if self.busy or not self.result or not self.go.isEnabled():return
        self.busy=True;self.go.setEnabled(False);self.abort=False
        self.panel.setEnabled(False);self.right.setEnabled(False)
        self.cancel.setText('停止打印')
        try:
            name=self.device.currentText()
            path=None
            if name.casefold()=='microsoft print to pdf':
                path,_=QFileDialog.getSaveFileName(self,'保存打印结果',str(self.print_folder/(self.source.stem+'_打印.pdf')),'PDF 文件 (*.pdf)')
                if not path:return
                if not path.lower().endswith('.pdf'):path+='.pdf'
                if Path(path).exists():raise ValueError('为避免覆盖文件，请选择新的文件名。')
            mode=self.configured()
            r=self.result
            if self.preflight.result is not r:raise ValueError('打印版本已过期，请重新打开打印窗口。')
            self.preflight.verify(r)
            ids=self.selected();copies=self.copies.value()
            duplex=self.duplex.currentData()>1
            total=len(ids)*copies+((copies-1) if duplex and len(ids)%2 else 0)
            self.progress.setRange(0,total);self.progress.show()
            def progress(pos):
                self.progress.setValue(pos)
                self.status.setText(f'正在发送第 {pos+1} / {total} 面…')
                QApplication.processEvents()
                return not self.abort
            order=spool.sequence(ids,copies,duplex,self.collate.isChecked())
            job=spool.send(name,mode,self.doc,order,self.source.name,self.color.currentData()==1,
                           self.fit.currentIndex()==1,progress,path)
            self.parent().info.setText(f'已提交到 {name}  ·  任务 {job}')
            self.busy=False;self.accept()
        except Exception as e:
            QMessageBox.warning(self,'打印未完成',str(e)+'\n如已提交部分页面，请先检查打印队列。')
        finally:
            self.busy=False
            if self.isVisible():
                self.cancel.setText('取消');self.panel.setEnabled(True);self.right.setEnabled(True)
                self.progress.hide();self.update_view()

    def reject(self):
        if self.busy:self.abort=True;return
        super().reject()

    def done(self,code):
        if self.busy:self.abort=True;return
        QApplication.instance().removeEventFilter(self)
        self.timer.stop();self.warm.stop();self.prefetch=None;self.frames.clear();self.watch.stop()
        if self.worker:
            self.preflight.finished.disconnect(self.checked)
            self.worker=None
            if (self.opts.get('mix') or {}).get('flow'):self.preflight.reset()
        if self.doc:self.doc.close();self.doc=None
        super().done(code)
