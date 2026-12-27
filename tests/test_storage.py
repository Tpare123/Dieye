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
