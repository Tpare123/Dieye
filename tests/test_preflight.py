import tempfile,unittest,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
import layout,preflight,integrity_core as core
import pymupdf as fitz
from types import SimpleNamespace

class Checks(unittest.TestCase):
    def test_every_part(self):
        with fitz.open() as src,fitz.open() as out:
            for i in range(4):
                src.new_page().insert_text((40,50),str(i))
                out.new_page().insert_text((40,50),str(i if i!=3 else 4))
            maps=[layout.entry(i,i,p.rect,0,0,1,layout.inspect(p)) for i,p in enumerate(src)]
            plan=layout.plan('mix',1,595,842,maps)
            layout.check_map(src,out,plan,part=0,parts=2)
            with self.assertRaisesRegex(layout.NeedsReview,'第 4 页'):
                layout.check_map(src,out,plan,part=1,parts=2)
    def test_changed_data(self):
        with tempfile.TemporaryDirectory() as t:
            files=[Path(t)/name for name in ('input','original','print')]
            for f in files:f.write_bytes(b'unchanged')
            digest=core.digest(files[0])
            job=SimpleNamespace(key=(files[0],{},dict(baseline=files[1],baseline_sha256=digest,input_sha256=digest)))
            r=dict(input_sha256=digest,baseline=files[1],preview=files[2],preview_sha256=digest)
            preflight.Preflight.verify(job,r)
            for f in files:
                f.write_bytes(b'changed')
                with self.assertRaises(ValueError):preflight.Preflight.verify(job,r)
                f.write_bytes(b'unchanged')
