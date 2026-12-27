"""Portable per-user configuration and shared paths for this process tree."""
import hashlib
import os
from pathlib import Path
import shutil
import sys
import tempfile
from uuid import uuid4

KEY = 'DIEYE_CACHE_ROOT'
CACHE = 'storage/cache'
OUTPUT = 'storage/output'


def probe(path, *, create=True):
    path = Path(path).resolve()
    if create:
        path.mkdir(parents=True, exist_ok=True)
    if not path.is_dir():
        raise OSError(f'目录不存在或设备未连接：{path}')
    if shutil.disk_usage(path).free < 8 * 1024 * 1024:
        raise OSError(f'可用空间不足 8 MiB：{path}')
    test = path / ('.dieye-' + uuid4().hex)
    test.mkdir()
    try:
        with (test / 'probe').open('xb') as handle:
            handle.write(b'ok')
    finally:
        (test / 'probe').unlink(missing_ok=True)
        test.rmdir()
    return path


def activate(path):
    os.environ[KEY] = os.environ['TMP'] = os.environ['TEMP'] = str(path)
    tempfile.tempdir = str(path)


def worker():
    path = os.environ.get(KEY)
    if path:
        activate(probe(path, create=False))
    else:
        prefs, base = configuration(Path(sys.executable).parent)
        if not select(base, prefs, lambda *_: None):
            raise OSError('缓存目录不可用，请在叠页中重新选择。')


def identity(value):
    return hashlib.sha256(str(value).casefold().encode()).hexdigest()


def account():
    if os.name != 'nt':
        return identity(os.getuid())[:12]
    import win32api, win32security
    token = win32security.OpenProcessToken(win32api.GetCurrentProcess(), 8)
    sid = win32security.GetTokenInformation(token, win32security.TokenUser)[0]
    return identity(win32security.ConvertSidToStringSid(sid))[:12]


def roots(root):
    root = Path(root).resolve()
    if os.name != 'nt':
        yield root
        return
    import ctypes
    system = os.environ.get('SystemDrive', 'C:').casefold()
    if root.drive.casefold() != system:
        yield root
    for drive in os.listdrives():
        if Path(drive).drive.casefold() != system and ctypes.windll.kernel32.GetDriveTypeW(drive) == 3:
            yield Path(drive)/'DieyeData'/account()/identity(root)[:12]
    if root.drive.casefold() == system:
        yield root
    if os.environ.get('LOCALAPPDATA'):
        yield Path(os.environ['LOCALAPPDATA'])/'Dieye'/'Data'/identity(root)[:12]


def configuration(root):
    from PySide6.QtCore import QSettings
    name = '设置-' + account() + '.ini'
    error = None
    # Reuse an existing fallback file if the install folder becomes writable.
    locations = list(roots(root))
    existing = [b for b in locations if (b/'配置'/name).is_file()]
    for base in existing[:1] or locations:
        try:
            folder = probe(base/'配置')
            file = folder/name
            prefs = QSettings(str(file), QSettings.IniFormat)
            if not prefs.isWritable():
                raise OSError(f'设置文件只读：{file}')
            if not file.exists():
                old = QSettings('Dieye','PrintStudio')
                prefs.setValue('expanded',old.value('expanded',True,type=bool))
                legacy = old.value('cache/'+identity(root),'',type=str)
                if legacy and Path(legacy).is_absolute():
                    prefs.setValue('legacyFallback',legacy)
                prefs.sync()
            if prefs.status() != QSettings.NoError:
                raise OSError(f'无法读取或保存设置：{file}')
            if base != root:
                note = base/'目录说明.txt'
                if not note.exists() and (root/'目录说明.txt').is_file():
                    with note.open('xb') as f:
                        f.write((root/'目录说明.txt').read_bytes())
            return prefs,base
        except OSError as exc:
            error = exc
    raise OSError(f'无法写入配置，请检查磁盘连接和文件夹权限。\n{error}')


def setting(prefs,key):
    value = prefs.value(key,'',type=str)
    if value and not Path(value).is_absolute():
        raise OSError('无效的存储路径，请检查设置文件。')
    return Path(value) if value else None


def store(prefs,key,path):
    from PySide6.QtCore import QSettings
    before = prefs.value(key,'',type=str)
    prefs.setValue(key,str(path) if path else '')
    prefs.sync()
    if prefs.status() != QSettings.NoError:
        prefs.setValue(key,before)
        raise OSError('保存失败，请检查配置目录权限和可用空间。')


def separated(output, caches, config):
    if output:
        for parent in [*caches,config]:
            if parent and Path(output).resolve().is_relative_to(Path(parent).resolve()):
                raise OSError('请在缓存和配置目录以外保存输出文件。')


def select(root,prefs,ask):
    default = Path(root)/'cache'
    chosen = setting(prefs,CACHE)
    legacy = setting(prefs,'legacyFallback')
    target = chosen or default
    picked = False
    while True:
        try:
            if picked:
                separated(setting(prefs,OUTPUT),[target],Path(root)/'配置')
                if target.is_symlink() or target.is_junction() or target.resolve().is_relative_to(Path(root)/'配置'):
                    raise OSError('请选择配置目录以外的普通文件夹。')
            path = probe(target,create=picked or target==default)
            if picked:
                store(prefs,CACHE if chosen else 'legacyFallback',path)
            note = path/'目录说明.txt'
            if path.name in ('cache','DieyeCache') and not note.exists():
                try:
                    with note.open('x',encoding='utf-8-sig') as f:
                        f.write('叠页预览、排版、转换和打印临时文件。可能含原件内容，请勿分享。退出全部叠页窗口后可清理程序生成的缓存。请勿在此保存原件或成品。')
                except OSError:
                    pass
            activate(path)
            return True
        except OSError as error:
            if target==default and not chosen and legacy and legacy!=default and legacy.is_dir():
                target = legacy
                continue
            parent = ask(target,error)
            if not parent:
                return False
            target = Path(parent)/'DieyeCache'
            picked = True
