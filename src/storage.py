"""Local cache shared by the GUI, preview, Office and print subprocesses."""
import os
import sys
import tempfile
from pathlib import Path
from uuid import uuid4

KEY = "DIEYE_CACHE_ROOT"


def probe(path):
    # A single real mkdir/write/delete test. mkdtemp can retry permission
    # errors thousands of times on Windows when the parent is read-only.
    path = Path(path).resolve()
    path.mkdir(parents=True, exist_ok=True)
    test = path / (".dieye-" + uuid4().hex)
    test.mkdir()
    try:
        with (test / "probe").open("xb") as handle:
            handle.write(b"ok")
    finally:
        (test / "probe").unlink(missing_ok=True)
        test.rmdir()
    return path


def activate(path):
    os.environ[KEY] = os.environ["TMP"] = os.environ["TEMP"] = str(path)
    tempfile.tempdir = str(path)


def worker():
    path = os.environ.get(KEY) or Path(sys.executable).parent / "cache"
    activate(probe(path))


def select(root, prefs, ask):
    from hashlib import sha256
    key = "cache/" + sha256(str(root).casefold().encode()).hexdigest()
    saved = prefs.value(key, "", type=str)
    default = root / "cache"
    path = default
    while True:
        try:
            chosen = probe(path)
        except OSError as error:
            if saved and Path(saved).is_absolute() and path == default:
                path = Path(saved)
                saved = ""
                continue
            parent = ask(path, error)
            if not parent:
                return False
            path = Path(parent) / "DieyeCache"
            continue
        activate(chosen)
        if path != default:
            prefs.setValue(key, str(chosen))
            prefs.sync()
        return True
