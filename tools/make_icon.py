from pathlib import Path
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtWidgets import QApplication
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtGui import QImage,QPainter
from PySide6.QtCore import Qt
from PIL import Image
root=Path(__file__).resolve().parents[1]
app=QApplication([])
img=QImage(512,512,QImage.Format.Format_ARGB32);img.fill(Qt.GlobalColor.transparent)
painter=QPainter(img);QSvgRenderer(str(root/'assets/dieye.svg')).render(painter);painter.end()
img.save(str(root/'assets/dieye.png'))
Image.open(root/'assets/dieye.png').save(root/'assets/dieye.ico',sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])
print('Icon generated')
