"""Exercise the same file picker and drag handlers as the desktop. For offline release QA."""
import json,traceback,time,os,sys
from pathlib import Path
from PySide6.QtCore import QTimer,QSettings,QPoint,QPointF,QMimeData,QUrl,Qt
from PySide6.QtGui import QDropEvent,QDragEnterEvent
from PySide6.QtWidgets import QFileDialog
from PySide6.QtTest import QTest
from PIL import Image,ImageStat
from io import BytesIO
import integrity_core as core

def wait(predicate,timeout=175):
    start=time.monotonic()
    while not predicate():
        QTest.qWait(50)
        if time.monotonic()-start>timeout:raise RuntimeError('UI timeout')
    QTest.qWait(120)

def add(app,w,path,mode):
    if mode=='drop':
        mime=QMimeData();mime.setUrls([QUrl.fromLocalFile(str(path))])
        e=QDragEnterEvent(QPoint(280,200),Qt.CopyAction,mime,Qt.LeftButton,Qt.NoModifier)
        app.sendEvent(w,e)
        if not e.isAccepted():raise AssertionError('drag rejected')
        e=QDropEvent(QPointF(280,200),Qt.CopyAction,mime,Qt.LeftButton,Qt.NoModifier)
        app.sendEvent(w,e)
        if not e.isAccepted():raise AssertionError('drop rejected')
    else:
        def choose():
            d=next((x for x in app.topLevelWidgets() if isinstance(x,QFileDialog) and x.isVisible()),None)
            if isinstance(d,QFileDialog):
                from PySide6.QtWidgets import QLineEdit
                d.setDirectory(str(path.parent))
                def choose_name():
                    d.findChild(QLineEdit,'fileNameEdit').setText(path.name)
                    d.accept()
                QTimer.singleShot(380,choose_name)
                QTimer.singleShot(5500,d.reject)
        QTimer.singleShot(280,choose)
        QTest.mouseClick(w.add,Qt.LeftButton)
    assert w.queue.currentRow()==0 and w.files==[path],str(w.files)

def run(app,Window,args):
    config=json.loads(Path(args[0]).read_text('utf-8-sig'))
    out=Path(config['out']).resolve();out.mkdir(parents=True,exist_ok=True)
    path=out/'gui.json';summary=[]
    def record():path.write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf8')
    app.setAttribute(Qt.AA_DontUseNativeDialogs,True)
    w=Window(QSettings(str(out/'test.ini'),QSettings.IniFormat))
    if not config.get('reveal'):w.reveal_outputs=lambda paths:None
    try:
        w.show();QTest.qWait(300)
        if config.get('about'):
            w.github.click();QTest.qWait(120)
            panel=w.about_box
            assert panel.isVisible() and panel.check.isEnabled() and panel.active is None
            if config.get('online'):
                panel.check.click()
                wait(lambda:panel.active is None,20)
                (out/'update.txt').write_text(panel.status.text(),encoding='utf8')
            panel.grab().save(str(out/'about.png'))
            panel.reject()
        for n,c in enumerate(config['cases']):
            start=time.monotonic();file=Path(c['source']).resolve()
            original=core.digest(file)
            w.clear_queue();w.toggle(False);w.mode.select(0);w.fmt.select(0);w.word_style.select(0)
            w.density.button(0).setChecked(True);w.update_controls()
            add(app,w,file,c['action'])
            assert not w.start.isEnabled()
            wait(lambda: w.proc is None and not w.pending)
            assert not w.errors,str(w.errors)
            r=w.results[0]
            assert w.view.index()==0 and w.doc_path==r['preview'] and w.canvas.isVisible()
            for i in [0,r['output_pages']//2,r['output_pages']-1]:
                w.turn(i-w.page);QTest.qWait(40)
                assert w.counter.text()==f"{i+1} / {r['output_pages']}"
                assert not w.canvas.pixmap().isNull()
                im=w.canvas.pixmap().toImage().convertToFormat(w.canvas.pixmap().toImage().Format.Format_RGB888)
                img=Image.frombytes('RGB',(im.width(),im.height()),bytes(im.bits()),'raw','RGB',im.bytesPerLine())
                assert ImageStat.Stat(img).stddev[0]>1,'blank preview'
            w.turn(-w.page)
            w.view.group.button(1).click();assert len(w.document)==r['source_pages']
            w.view.group.button(0).click();assert len(w.document)==r['output_pages']
            w.fit_width();z=w.zoom;w.scale(1.2);assert w.zoom>z;w.fit_page()
            for width,height in [(1366,768),(1920,1080)]:
                w.resize(round(width/w.devicePixelRatioF()),round((height-45)/w.devicePixelRatioF()))
                w.toggle(width==1920);QTest.qWait(180)
                assert w.scroll.width()>240 and w.start.isVisible() and w.canvas.width()>75
                assert w.start.mapTo(w,w.start.rect().bottomRight()).x()<w.width()
                if n==0:w.grab().save(str(out/f'display-{width}.png'))
            w.directory=out/'exports';w.directory.mkdir(exist_ok=True);w.start.click()
            wait(lambda:w.writer is None)
            wait(lambda:not w.reveals)
            saved=w.history[0];r=w.results[0]
            assert not Path(saved['output']+'.report.json').exists()
            assert core.digest(saved['output'])==r['output_sha256'] and core.digest(file)==original
            summary.append(dict(case=c['action'],format=file.suffix,source_pages=r['source_pages'],result_pages=r['output_pages'],
                elapsed=round(time.monotonic()-start,2),first_without_selection=True,nonblank=True,export=saved['output'],
                same_hash=True,screen_scale=w.devicePixelRatioF()))
            record()
        if config.get('compression_batch'):
            w.clear_queue()
            assert w.compression.currentData()=='off'
            w.mode.group.button(1).click()
            w.add_paths(config['compression_batch'])
            w.compression.setCurrentIndex(w.compression.findData('custom'))
            w.image_dpi.setValue(180);w.image_quality.setValue(80)
            assert not w.start.isEnabled() and w.image_custom.isVisible()
            wait(lambda:not w.proc and not w.pending)
            assert len(w.results)==len(w.files)==2,w.errors
            for i in range(2):
                w.queue.setCurrentRow(i);QTest.qWait(150)
                image=w.results[i]['image_compression']
                assert not image['applied'] and image['dpi']==180 and image['quality']==80,image
                assert w.document and w.start.isEnabled()
                w.grab().save(str(out/f'compression-{i}.png'))
            w.directory=out/'batch';w.directory.mkdir(exist_ok=True);w.batch.click();wait(lambda:w.writer is None)
            assert len(w.history)==2
            for i in range(2):
                item=w.history[i]
                assert item['image_compression']['applied']
                assert core.digest(item['output'])==w.results[i]['output_sha256']
                summary.append(dict(fmt=item['fmt'],verified=True,**item['image_compression']))
            record()
        if config.get('stress'):
            w.clear_queue();w.toggle(True)
            bad=out/'corrupt.pdf';bad.write_bytes(b'invalid')
            w.add_paths([bad,config['cases'][0]['source']])
            wait(lambda:w.active==1 or 1 in w.results)
            assert 0 in w.errors and not w.start.isEnabled() and w.queue.currentRow()==0
            w.queue.setCurrentRow(1);w.profile.group.button(0).click();w.profile.group.button(1).click()
            w.cancel_queue();assert not w.proc and not w.pending and not w.results
            w.retry_one();wait(lambda:not w.proc)
            assert 1 in w.results and w.results[1]['floor']==7.5
            w.queue.setCurrentRow(0);assert w.document is None and not w.start.isEnabled()
            w.queue.setCurrentRow(1);w.turn(1);page=w.page;w.toggle(False);QTest.qWait(100)
            assert page==w.page;w.toggle(True);w.prefs.sync()
            other=Window(w.prefs);assert not other.sidebar.isHidden();other.close()
            summary.append({'cancel_retry_bad_switch_layout':'passed'});record()
            # Exercise batch with identical names and independent source directories.
            import shutil
            first=out/'甲'/'相同文件.pdf';second=out/'乙'/'相同文件.pdf'
            for f in [first,second]:
                f.parent.mkdir(exist_ok=True);shutil.copyfile(file if file.suffix=='.pdf' else config['cases'][0]['source'],f)
            w.clear_queue();w.reset.click();assert w.directory is None
            w.density.button(0).setChecked(True);w.add_paths([first,second]);wait(lambda:not w.pending and not w.proc)
            assert w.queue.currentRow()==0 and len(w.results)==2
            w.batch.click();wait(lambda:w.writer is None)
            assert all(Path(w.history[i]['output']).parent==f.parent for i,f in enumerate([first,second]))
            w.directory=out/'shared';w.directory.mkdir(exist_ok=True);w.update_controls()
            w.batch.click();wait(lambda:w.writer is None)
            assert len(list(w.directory.glob('*.pdf')))==2
            w.reset.click();assert w.directory is None
            w.floor.setValue(9);wait(lambda:not w.pending and not w.proc and not w.timer.isActive())
            assert w.results[0]['floor']==9 and w.results[0]['output_pages']>=w.results[0]['source_pages']
            summary.append({'batch_same_names_folders_and_custom':'passed'});record()
        return 0
    except Exception:
        summary.append(dict(error=traceback.format_exc(),files=w.errors));record();return 1
    finally:w.close()

