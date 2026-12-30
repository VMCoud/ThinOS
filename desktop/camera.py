"""User-initiated local V4L2 preview. Frames stay in memory."""
from pathlib import Path
import re
from PySide6.QtCore import QProcess, Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QComboBox

from peripherals import read
from settings import Controls
from visual import button, label


def cameras(root=Path("/sys/class/video4linux")):
    for node in sorted(root.glob("video*")):
        if re.fullmatch(r"video\d+", node.name) and read(node / "index", "0") == "0":
            yield read(node / "name", node.name), "/dev/" + node.name


class Camera(Controls):
    def __init__(self):
        super().__init__("本机摄像头")
        self.selector = QComboBox()
        self.selector.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.start = button("开始预览", self.toggle)
        self.actions(self.selector, self.start)
        self.frame = label("预览已关闭")
        self.frame.setFixedHeight(252)
        self.frame.setAlignment(Qt.AlignCenter)
        self.form.addRow(self.frame)
        self.watchdog = QTimer(self)
        self.watchdog.setSingleShot(True)
        self.watchdog.timeout.connect(self.failed)

    def refresh(self):
        if self.process:
            return
        self.selector.clear()
        for name, path in cameras():
            self.selector.addItem(f"{name} · {path}", path)
        self.start.setEnabled(bool(self.selector.count()))
        self.note.setText("" if self.selector.count() else "未检测到摄像头。")

    def toggle(self):
        if self.process:
            self.stop()
            return
        path = self.selector.currentData()
        if not path:
            return
        self.selector.setEnabled(False)
        self.start.setText("停止预览")
        self.buffer = bytearray()
        self.note.setText("正在读取本机摄像头…")
        proc = self.process = QProcess(self)
        proc.setStandardErrorFile(QProcess.nullDevice())
        proc.readyReadStandardOutput.connect(self.frames)
        proc.finished.connect(self.failed)
        proc.errorOccurred.connect(self.failed)
        self.watchdog.start(8000)
        proc.start("ffmpeg", ["-nostdin", "-loglevel", "error", "-f", "v4l2", "-i", path,
                              "-vf", "fps=10,scale=400:250:force_original_aspect_ratio=decrease",
                              "-f", "image2pipe", "-vcodec", "mjpeg", "pipe:1"])

    def frames(self):
        if self.sender() is not self.process:
            return
        self.buffer.extend(self.process.readAllStandardOutput().data())
        while (end := self.buffer.find(b"\xff\xd9")) >= 0:
            image = QPixmap()
            if image.loadFromData(bytes(self.buffer[:end + 2]), "JPEG"):
                self.frame.setPixmap(image)
                self.watchdog.start(5000)
                self.note.setText("正在预览")
            del self.buffer[:end + 2]
        if len(self.buffer) > 2**20:
            self.failed()

    def failed(self):
        if self.process and self.sender() in (self.process, self.watchdog):
            self.stop()
            self.note.setText("预览失败，请检查设备占用、权限及 FFmpeg。")

    def hideEvent(self, event):
        self.stop()
        super().hideEvent(event)

    def stop(self):
        self.watchdog.stop()
        super().stop()
        self.buffer = bytearray()
        self.selector.setEnabled(True)
        self.start.setText("开始预览")
        self.frame.setText("预览已关闭")
        self.note.clear()
