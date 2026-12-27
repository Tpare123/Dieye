"""One per-user Windows protected original render. Never a published artifact."""
from pathlib import Path
import sys,hashlib,os,json,time,struct,tempfile
import pymupdf as fitz

def folder(root=None):
    if root is None:
        root=Path(sys.executable).parent if getattr(sys,'frozen',False) else Path(__file__).resolve().parents[1]
    from storage import KEY
    target=Path(os.environ.get(KEY) or Path(root)/'cache')
    target.mkdir(parents=True,exist_ok=True)
    return target

def path():
    return folder()/'last-render.bin'

def key(source,digest):
    return hashlib.sha256(('layout-v3'+str(source)+digest+fitz.VersionBind).encode()).hexdigest()

def load(source,digest):
    try:
        import win32crypt
        p=path()
        if time.time()-p.stat().st_mtime>86400:
            p.unlink(missing_ok=True);return
        raw=p.read_bytes()
        k=key(source,digest).encode()
        if not raw.startswith(k):return
        data=win32crypt.CryptUnprotectData(raw[64:],k,None,None,1)[1]
        length=struct.unpack('<I',data[:4])[0]
        meta=json.loads(data[4:4+length])
        pdf=data[4+length:]
        if meta['input_sha256']==digest and hashlib.sha256(pdf).hexdigest()==meta['baseline_sha256']:
            return meta,pdf
    except Exception:return

def save(source,digest,meta):
    try:
        import win32crypt
        p=path()
        b=Path(meta['baseline'])
        if b.stat().st_size>32*1024*1024:return
        k=key(source,digest).encode()
        header=json.dumps(meta).encode()
        buf=struct.pack('<I',len(header))+header+b.read_bytes()
        blob=win32crypt.CryptProtectData(buf,'Dieye',k,None,None,1)
        p.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=p.parent,delete=False) as f:
            f.write(k+blob)
        Path(f.name).replace(p)
    except Exception:return
