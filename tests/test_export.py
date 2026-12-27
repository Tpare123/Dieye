import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
import engine
import preflight
import explorer_reveal


class ExportTests(unittest.TestCase):
    def test_existing_and_inflight_require_exact_match(self):
        source=Path('source.docx')
        opts={'fmt':'pdf','mix':{'n':2}}
        cached={'input_sha256':'A','baseline_sha256':'B','baseline':'original.pdf'}
        for ready in (True,False):
            job=SimpleNamespace(key=(source,opts,cached),proc=not ready,work='session',
                                result={'fmt':'pdf'} if ready else None,ticket=None)
            take=preflight.Preflight.for_export
            for different in [(Path('other'),opts,cached),(source,dict(opts,fmt='docx'),cached),
                              (source,dict(opts,mix={'n':4}),cached),
                              (source,opts,dict(cached,baseline_sha256='X'))]:
                self.assertIsNone(take(job,*different))
            self.assertEqual(job.work,'session')
            ticket=take(job,source,opts,cached)
            self.assertEqual(ticket.done(),ready)
            self.assertIs(ticket,job.ticket)
            if ready:self.assertEqual(ticket.result(),job.result)

    def test_refuse_changed_file_even_after_checks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            src,base,art=[root/n for n in ('source.docx','baseline.pdf','result.pdf')]
            for f in src,base,art:f.write_bytes(b'checked')
            sha=engine.core.digest(src)
            record=dict(input=str(src),artifact=str(art),preview=str(art),baseline=str(base),
                        input_sha256=sha,output_sha256=sha,preview_sha256=sha,baseline_sha256=sha,
                        fmt='pdf',mode='save',review_required=False)
            for f in src,base,art:
                f.write_bytes(b'modified')
                with self.assertRaises(engine.NeedsReview):engine.publish(record)
                f.write_bytes(b'checked')
            original=engine.shutil.copyfile
            def modify(source,target):
                original(source,target)
                src.write_bytes(b'changed during copy')
            with patch.object(engine.shutil,'copyfile',modify):
                with self.assertRaises(engine.NeedsReview):engine.publish(record)
            self.assertEqual(set(root.iterdir()),{src,base,art})

    def test_batch_grouping(self):
        a,b,c=[Path(p).absolute() for p in ('A/1.pdf','B/2.pdf','A/3.docx')]
        self.assertEqual(explorer_reveal.groups([a,b,c,a]),[[a,c],[b]])
