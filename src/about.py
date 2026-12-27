"""Manual, anonymous stable release check. No unattended downloads or execution."""
import json
import re
import time
from email.utils import parsedate_to_datetime
from PySide6.QtCore import Qt, QUrl, QSize, QTimer
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QPushButton,
                               QScrollArea, QVBoxLayout, QWidget)

VERSION = "1.1.1"
REPO = "Tpare123/Dieye"
HOME = "https://github.com/" + REPO
API = "https://api.github.com/repos/" + REPO + "/releases/latest"


def version(tag):
    if not isinstance(tag, str) or not re.fullmatch(r"v(?:0|[1-9]\d{0,5})(?:\.(?:0|[1-9]\d{0,5})){2}", tag, re.ASCII):
        raise ValueError("version")
    return tuple(map(int, tag[1:].split(".")))


def inspect_release(data):
    tag = data["tag_name"]
    newer = version(tag) > version("v" + VERSION)
    if data["draft"] is not False or data["prerelease"] is not False:
        raise ValueError("channel")
    page = HOME + "/releases/tag/" + tag
    if data["html_url"] != page:
        raise ValueError("origin")
    name = f"Dieye-{tag}-Windows-x64.zip"
    package, = [a for a in data["assets"] if a["name"] == name]
    if (package["state"] != "uploaded" or not package["size"] > 0
            or package["browser_download_url"] != HOME + "/releases/download/" + tag + "/" + name
            or not re.fullmatch("sha256:[0-9a-f]{64}", package["digest"])):
        raise ValueError("package")
    return newer, tag, page, package["digest"][7:]


def delay(headers):
    value = headers.get("retry-after", "")
    if value.isdecimal():
        return max(1, int(value))
    try:
        until = parsedate_to_datetime(value).timestamp() if value else float(headers["x-ratelimit-reset"])
        return max(1, int(until - time.time()) + 1)
    except (KeyError, TypeError, ValueError, OverflowError):
        return 60


class About(QDialog):
    def __init__(self, parent, root):
        super().__init__(parent)
        self.setWindowTitle("叠页  ·  GitHub 与更新")
        self.setStyleSheet(parent.styleSheet() + """
            QDialog, QScrollArea, QWidget#aboutPanel {background:#fff;border:0}
            QLabel#aboutName {font-size:21px;font-weight:700;color:#113760}
            QLabel#result {padding:10px;background:#edf5ff;color:#164978;border-radius:8px}
        """)
        self.resize(QSize(460,385).boundedTo(parent.screen().availableSize()-QSize(22,48)))
        self.network = QNetworkAccessManager(self)
        self.active = self.cache = None
        self.retry_at = 0
        layout = QVBoxLayout(self)
        area = QScrollArea()
        area.setWidgetResizable(True)
        layout.addWidget(area)
        panel = QWidget()
        panel.setObjectName("aboutPanel")
        area.setWidget(panel)
        box = QVBoxLayout(panel)
        box.setSpacing(10)
        head = QHBoxLayout()
        box.addLayout(head)
        icon = QLabel()
        icon.setPixmap(QPixmap(str(root/"assets/dieye.png")).scaled(44,44,Qt.KeepAspectRatio,Qt.SmoothTransformation))
        head.addWidget(icon)
        name = QLabel("叠页  Dieye")
        name.setObjectName("aboutName")
        head.addWidget(name)
        head.addStretch()
        head.addWidget(QLabel("v" + VERSION + "  ·  Windows x64"))
        box.addWidget(QLabel("制作人  Tpare123     ·     AGPL-3.0-or-later"))
        def action(row, text, url):
            button = QPushButton(text)
            button.setAutoDefault(False)
            button.setToolTip(url)
            button.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(url)))
            row.addWidget(button)
            return button
        action(box, "GitHub   ·   Tpare123/Dieye     ☆ Star", HOME)
        links = QHBoxLayout()
        box.addLayout(links)
        action(links, "更新日志", HOME+"/releases")
        action(links, "反馈问题", HOME+"/issues")
        action(links, "个人网站", "https://tpare123.github.io/")
        self.status = QLabel("手动检查 GitHub 正式版。文档、路径和打印记录不会上传。")
        self.status.setObjectName("result")
        self.status.setTextFormat(Qt.PlainText)
        self.status.setWordWrap(True)
        self.status.setTextInteractionFlags(Qt.TextSelectableByMouse)
        box.addWidget(self.status)
        self.download = QPushButton("前往新版发布页")
        self.download.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(self.cache[1][2])))
        self.download.hide()
        box.addWidget(self.download)
        box.addStretch()
        self.check = QPushButton("检查更新")
        self.check.setObjectName("primary")
        self.check.clicked.connect(self.start)
        self.check.setDefault(True)
        layout.addWidget(self.check)

    def start(self):
        if self.active is not None:
            return
        wait = self.retry_at - time.monotonic()
        if wait > 0:
            self.status.setText(f"GitHub 请求受限，请在 {int(wait)+1} 秒后重试。")
            return
        self.download.hide()
        req = QNetworkRequest(QUrl(API))
        req.setAttribute(QNetworkRequest.RedirectPolicyAttribute, QNetworkRequest.ManualRedirectPolicy)
        req.setRawHeader(b"User-Agent", b"Dieye-Update")
        req.setRawHeader(b"Accept", b"application/vnd.github+json")
        if self.cache and self.cache[0]:
            req.setRawHeader(b"If-None-Match", self.cache[0])
        self.check.setEnabled(False)
        self.status.setText("正在查询 GitHub 最新正式版…")
        reply = self.active = self.network.get(req)
        timer = QTimer(reply)
        timer.setSingleShot(True)
        timer.timeout.connect(reply.abort)
        timer.start(12000)
        reply.downloadProgress.connect(lambda size, total: reply.abort() if size > 1048576 else None)
        reply.finished.connect(self.finish)

    def finish(self):
        reply = self.active
        self.active = None
        self.check.setEnabled(True)
        reply.deleteLater()
        code = reply.attribute(QNetworkRequest.HttpStatusCodeAttribute)
        if code in (403,429,503):
            headers = {bytes(k).decode().lower():bytes(v).decode("ascii","ignore") for k,v in reply.rawHeaderPairs()}
            self.retry_at = time.monotonic() + delay(headers)
            self.start()
            return
        if code == 404:
            self.status.setText("暂未找到正式版，请打开更新日志查看。")
            return
        if code == 304 and self.cache:
            result = self.cache[1]
        elif code == 200 and not reply.error().value:
            try:
                body = bytes(reply.readAll())
                if len(body) > 1048576:
                    raise ValueError()
                result = inspect_release(json.loads(body))
                self.cache = (bytes(reply.rawHeader("ETag")), result)
            except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
                self.status.setText("无法核实正式版或 Windows x64 包信息，请查看 GitHub 发布页。")
                return
        else:
            self.status.setText("检查失败，请检查网络或代理后重试。仍可离线处理文档。")
            return
        newer, tag, page, digest = result
        self.status.setText((f"发现新版本 {tag}，请下载到新目录并核对 SHA-256。\n"+digest)
                            if newer else f"无需更新。GitHub 最新正式版为 {tag}。")
        self.download.setVisible(newer)
