import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtGui import QRawFont
from app import Window
import pymupdf as fitz

APP=QApplication.instance() or QApplication([])

class GuiTests(unittest.TestCase):
    def test_batch_preview_and_output(self):
        with tempfile.TemporaryDirectory() as folder:
            source=Path(folder)/'sample.pdf'; d=fitz.open()
            for i in range(4):
                p=d.new_page(); p.insert_text((50,60),f'Preview {i}',fontsize=16)
            d.save(source);d.close()
            window=Window(QSettings(str(Path(folder)/'ui.ini'),QSettings.IniFormat));window.show();window.add_paths([str(source)])
            self.assertTrue(QRawFont.fromFont(window.font()).supportsCharacter(ord('叠')))
            self.assertIsNone(window.directory)
            from desktop_check import wait
            self.assertEqual(window.queue.currentRow(),0)
            wait(lambda:window.proc is None)
            self.assertFalse(window.errors)
            self.assertEqual(window.results[0]['output_pages'],1)
            self.assertEqual(window.counter.text(),'1 / 1')
            window.view.group.button(1).click()
            window.turn(1);self.assertEqual(window.counter.text(),'2 / 4')
            window.view.group.button(0).click()
            self.assertEqual(window.counter.text(),'1 / 1')
            shown=[]
            window.reveal_outputs=shown.append
            window.start.click()
            wait(lambda:window.writer is None)
            self.assertTrue(Path(window.history[0]['output']).exists())
            self.assertEqual(shown,[[window.history[0]['output']]])
            self.assertFalse(list(Path(folder).glob('*.report.json')))
            self.assertFalse(window.canvas.pixmap().isNull())
            window.clear_queue()
            self.assertEqual(window.queue.count(),0)
            window.close()

if __name__=='__main__':unittest.main()
