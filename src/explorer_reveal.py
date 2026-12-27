"""Show successful exports together, using Explorer's existing folder views first."""
from pathlib import Path
import os
import time


def groups(paths):
    folders = {}
    for path in paths:
        p = Path(path).absolute()
        folders.setdefault(p.parent, {})[p.name] = p
    return [list(items.values()) for items in folders.values()]


def _select(view, files):
    # SVSI_SELECT, DESELECTOTHERS, ENSUREVISIBLE and FOCUSED on the first file.
    items = [view.Folder.ParseName(p.name) for p in files]
    if not all(item is not None for item in items):
        return False
    for idx, item in enumerate(items):
        view.SelectItem(item, 0x1D if idx == 0 else 1)
    chosen = view.SelectedItems()
    return {Path(chosen.Item(i).Path) for i in range(chosen.Count)} == set(files)


def _show(files, shell_app):
    import win32gui
    from win32com.shell import shell
    folder = files[0].parent
    if shell_app is not None:
        windows = shell_app.Windows()
        for i in range(windows.Count):
            try:
                window = windows.Item(i)
                view = window.Document
                if Path(view.Folder.Self.Path) != folder:
                    continue
                hwnd = int(window.HWND)
            except Exception:
                continue  # A tab can close during enumeration.
            if win32gui.IsIconic(hwnd):
                win32gui.ShowWindow(hwnd, 9)
            try:
                win32gui.SetForegroundWindow(hwnd)
            except Exception:
                win32gui.FlashWindow(hwnd, True)
            # Explorer can receive the rename notification after the exporter.
            for attempt in range(8):
                try:
                    if _select(view, files):
                        return
                except Exception:
                    pass
                time.sleep(.075)
            # Do not create another window if the view is filtered or stale.
            raise OSError('无法选中文件，可能已移动或被筛选。')
    directory = shell.SHILCreateFromPath(str(folder), 0)[0]
    children = [shell.SHILCreateFromPath(str(p), 0)[0][-1:] for p in files]
    shell.SHOpenFolderAndSelectItems(directory, children, 0)


def reveal(paths):
    from ctypes import OleDLL
    ole = OleDLL("ole32")
    ole.CoUninitialize.restype = None
    ole.CoInitializeEx(None, 2)
    try:
        try:
            from win32com.client.dynamic import Dispatch
            explorer = Dispatch('Shell.Application')
        except Exception:
            explorer = None
        failed = []
        for files in groups(paths):
            try:
                _show(files, explorer)
            except Exception:
                failed.append(str(files[0].parent))
        return failed
    finally:
        explorer = None
        ole.CoUninitialize()
