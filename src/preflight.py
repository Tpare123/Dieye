"""One in-flight or verified print job per window, bound to the completed import."""
from concurrent.futures import Future
import hashlib,json,shutil,sys,tempfile
from pathlib import Path
from PySide6.QtCore import QObject,QProcess,QTimer,Signal
import integrity_core as core

class Preflight(QObject):
    finished=Signal()
    def __init__(self,window):
        super().__init__(window)
        self.proc=self.key=self.work=self.result=None
        self.ticket=None
        self.error=''
        self.delay=QTimer(self)
        self.delay.setSingleShot(True)
        self.delay.timeout.connect(self.background)

    def reset(self):
        self.delay.stop()
        child=self.proc
        self.proc=self.key=self.result=None
        self.error=''
        if child:
            child.kill();child.waitForFinished(2500);child.deleteLater()
        if self.ticket is not None and not self.ticket.done():
            self.ticket.cancel()
        if self.ticket is not None:self.work=None
        self.ticket=None
        if self.work:
            shutil.rmtree(self.work,ignore_errors=True)
            self.work=None

    def for_export(self,source,opts,cached):
        # Never hand a print-only approximation to a different export job.
        if (self.key!=(source,opts,cached) or opts['fmt']!='pdf' or
                not (self.proc or self.result)):
            return None
        if self.ticket is None:
            self.ticket=Future()
            if self.result:
                self.ticket.set_result(dict(self.result))
        # This PDF may now be the active preview. The session owns it until exit.
        return self.ticket

    def schedule(self):
        self.delay.start(320)

    def eligible(self,i):
        w=self.parent()
        return (i in w.results and i in w.cache and w.active!=i and not w.writer
                and not w.timer.isActive() and w.cache[i].get('_verified_import')
                and not w.cache[i]['partial'])

    def background(self):
        w=self.parent();i=w.queue.currentRow()
        if not self.eligible(i) or w.proc or w.pending:return
        opts=w.options(i,printing=True)
        # Reflow remains explicit: do not change the layout at import time.
        if opts['mode']!='save' or (opts.get('mix') or {}).get('flow'):return
        try:self.ensure(i,opts)
        except (OSError,ValueError):self.reset()

    def ensure(self,i,opts):
        self.delay.stop()
        w=self.parent()
        if not self.eligible(i):raise ValueError('请等待原件校验完成')
        meta=w.cache[i];source=w.files[i]
        cached={k:meta[k] for k in ('baseline','baseline_sha256','input_sha256')}
        key=(source,opts,cached)
        if self.key==key and (self.proc or self.result):return
        self.reset()
        self.work=Path(tempfile.mkdtemp(prefix='print-',dir=w.tmp.name))
        self.key=key
        req=self.work/'input.json';resp=self.work/'result.json'
        job=dict(source=str(source),workspace=str(self.work),cached=cached,**opts)
        if source.suffix.lower()=='.docx' and meta.get('word_content_check'):
            job['verified_import']=dict(source=str(source),**cached,check=meta['word_content_check'],sheets=meta['sheets'])
        payload=json.dumps(job).encode('utf8')
        req.write_bytes(payload)
        child=QProcess(self);self.proc=child
        child.finished.connect(lambda *args:self.complete(child,resp))
        child.errorOccurred.connect(lambda err:self.complete(child,resp) if err==QProcess.FailedToStart else None)
        args=[] if getattr(sys,'frozen',False) else [str(Path(__file__).with_name('app.py'))]
        from PySide6.QtCore import QProcessEnvironment
        env=QProcessEnvironment.systemEnvironment()
        env.insert('DIEYE_JOB_SHA256',hashlib.sha256(payload).hexdigest())
        child.setProcessEnvironment(env)
        child.start(sys.executable,args+['--print-check',str(req),str(resp)])

    def complete(self,child,resp):
        if child is not self.proc:return
        self.proc=None;child.deleteLater()
        try:
            data=json.loads(resp.read_text('utf8'))
            if not data['ok']:raise ValueError(data['error'])
            r=data['result']
            if r['review_required']:raise ValueError('存在需要人工核对的内容，请先查看校验报告。')
            self.verify(r)
            self.result=r
        except Exception as exc:self.error=str(exc)
        if self.ticket is not None and not self.ticket.done():
            if self.result:self.ticket.set_result(dict(self.result))
            else:self.ticket.set_exception(ValueError(self.error))
        self.finished.emit()

    def verify(self,r):
        source,_,cached=self.key
        if (r['input_sha256']!=cached['input_sha256'] or core.digest(source)!=cached['input_sha256']
            or Path(r['baseline'])!=Path(cached['baseline'])
            or core.digest(r['baseline'])!=cached['baseline_sha256']
            or core.digest(r['preview'])!=r['preview_sha256']):
            raise ValueError('原件、原版或打印版已变化，请重新导入并核对。')
