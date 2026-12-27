import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from PySide6.QtCore import QSettings
import storage


class CacheTests(unittest.TestCase):
    def test_fallback_and_recovery(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ), patch.object(tempfile,"tempdir",temp):
            root=Path(temp)
            prefs=QSettings(str(root/"test.ini"),QSettings.IniFormat)
            blocked=root/"cache"
            blocked.write_text("occupied")
            self.assertFalse(storage.select(root,prefs,lambda *_:None))
            self.assertTrue(storage.select(root,prefs,lambda *_:root/"临时 文件夹"))
            self.assertEqual(Path(tempfile.tempdir),root/"临时 文件夹"/"DieyeCache")
            self.assertTrue(storage.select(root,prefs,self.fail))
            storage.worker()
            self.assertEqual(os.environ["TEMP"],str(root/"临时 文件夹"/"DieyeCache"))
            self.assertEqual(blocked.read_text(),"occupied")
            blocked.unlink()
            self.assertTrue(storage.select(root,prefs,self.fail))
            self.assertEqual(Path(tempfile.tempdir),blocked)

    def test_local_settings_and_workers(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ), patch.object(tempfile,'tempdir',tmp):
            root=Path(tmp)
            with patch.object(storage,'roots',return_value=[root]):
                prefs,base=storage.configuration(root)
                self.assertEqual(Path(prefs.fileName()).parent,root/'配置')
                self.assertTrue(storage.select(base,prefs,self.fail))
                self.assertEqual(Path(tempfile.tempdir),root/'cache')
                old=root/'cache'/'sample'
                old.write_text('unchanged')
                custom=root/'数据'/'DieyeCache'
                custom.mkdir(parents=True)
                output=root/'成品'
                output.mkdir()
                storage.store(prefs,storage.CACHE,custom)
                storage.store(prefs,storage.OUTPUT,output)
                self.assertEqual(Path(tempfile.tempdir),root/'cache')
                prefs,base=storage.configuration(root)
                self.assertTrue(storage.select(base,prefs,self.fail))
                storage.worker()
                self.assertEqual(Path(os.environ['TEMP']),custom)
                self.assertEqual(storage.setting(prefs,storage.OUTPUT),output)
                self.assertEqual(old.read_text(),'unchanged')
                storage.store(prefs,storage.CACHE,None)
                self.assertTrue(storage.select(base,prefs,self.fail))
                self.assertEqual(Path(tempfile.tempdir),root/'cache')

    def test_offline_choice(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ), patch.object(tempfile,'tempdir',tmp):
            root=Path(tmp)
            prefs=QSettings(str(root/'test.ini'),QSettings.IniFormat)
            storage.store(prefs,storage.CACHE,root/'offline')
            self.assertFalse(storage.select(root,prefs,lambda *_:None))
            self.assertEqual(storage.setting(prefs,storage.CACHE),root/'offline')
            self.assertFalse((root/'offline').exists())
            self.assertFalse((root/'cache').exists())

    def test_low_space_and_conflicts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            with patch('storage.shutil.disk_usage') as usage:
                usage.return_value.free=100
                with self.assertRaises(OSError):storage.probe(root)
            for folder in ('cache','配置'):
                with self.assertRaises(OSError):
                    storage.separated(root/folder/'out',[root/'cache'],root/'配置')
