"""Offline end-to-end timings. No mocked renderers or document readers."""
from pathlib import Path
import json,time,traceback
from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from desktop_check import wait,add
from integrity_core import digest

def run(app,Window,args):
    root=Path(args[0]);root.mkdir(exist_ok=True,parents=True)
    path=Path(args[1]).resolve()
    w=Window(QSettings(str(root/'test.ini'),QSettings.IniFormat))
    report={'sha256':digest(path)}
    def note(key,value):
        report[key]=value
        (root/'times.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    try:
        w.resize(1240,820);w.show();w.toggle(True);QTest.qWait(250)
        if 'warm' in args:QTest.qWait(14000)
        start=time.perf_counter()
        def clock():return round(time.perf_counter()-start,3)
        add(app,w,path,'drop')
        QTest.qWait(40)
        assert w.view.isEnabled() and w.proc
        wait(lambda:0 in w.results or w.errors,timeout=300)
        assert not w.errors and w.view.index()==0 and w.document and not w.canvas.pixmap().isNull(),w.errors
        note('layout_first',clock())
        w.view.group.button(1).click()
        assert w.document and w.view.index()==1
        w.view.group.button(0).click()
        if 'short' in args:return 0
        wait(lambda:0 in w.results and not w.results[0].get('partial') or w.errors,timeout=300)
        assert not w.errors,w.errors
        note('layout_all',clock())
        wait(lambda:w.proc is None,timeout=300)
        assert not w.errors,w.errors
        note('ready',clock())
        assert w.start.isEnabled()
        base=Path(w.results[0]['baseline'])
        if base!=path:
            import shutil
            shutil.copyfile(base,root/'source-render.pdf')
        note('pages',w.results[0]['output_pages'])
        w.turn(4)
        w.grab().save(str(root/'balanced.png'))
        w.turn(-w.page)
        def measure(title,operation):
            begin=time.perf_counter()
            operation()
            while w.timer.isActive():
                QTest.qWait(5)
                if time.perf_counter()-begin>15:raise TimeoutError(title)
            QTest.qWait(25)
            assert not w.errors and w.results.get(0) and w.document and w.canvas.isVisible(),w.errors
            assert not w.canvas.pixmap().isNull()
            r=w.results[0]
            note(title,[round(time.perf_counter()-begin,3),r['output_pages'],r['method']])
        for name,idx in [('compact',2),('clear',0),('balanced',1)]:
            measure(name,lambda:w.profile.group.button(idx).click())
        for n in (1,2,4,6,9):
            measure(str(n),lambda:w.density.button(n).click())
            assert w.results[0]['output_pages']==(72+n-1)//n
        measure('smart',w.smart.click)
        w.grab().save(str(root/'combined.png'))
        measure('auto',lambda:w.density.button(0).click())
        w.reset_mix();wait(lambda:not w.timer.isActive())
        note('reads',w.job)
        assert w.job==1 and not list(Path(w.tmp.name).glob('export-*'))
        assert not list(Path(w.tmp.name).rglob('*.docx')) and not w.history
        for n in (0,len(w.document)//2,len(w.document)-1):
            w.turn(n-w.page);assert w.page==n and not w.canvas.pixmap().isNull()
        w.view.group.button(1).click()
        assert len(w.document)==w.results[0]['source_pages']
        w.view.group.button(0).click()
        if 'noexport' in args:return 0
        w.directory=root/'exports'
        began=time.perf_counter()
        w.start.click()
        wait(lambda:w.writer is None,timeout=450)
        note('export_sec',round(time.perf_counter()-began,3))
        r=w.results[0]
        assert 0 in w.history,w.errors
        out=Path(w.history[0]['output'])
        assert digest(out)==r['output_sha256']==r['preview_sha256']
        assert digest(path)==report['sha256']
        note('export',str(out))
        return 0
    except Exception:
        note('error',traceback.format_exc());return 1
    finally:w.close()
