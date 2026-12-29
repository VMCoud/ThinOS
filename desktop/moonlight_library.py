"""Native app picker with one bounded, lazy cover request at a time."""
from PySide6.QtCore import QProcess, QSize, Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import QComboBox

from moonlight_settings import client, environment


class Library(QComboBox):
    def __init__(self):
        super().__init__()
        self.setEditable(True)
        self.setAccessibleName("串流应用")
        self.setIconSize(QSize(36, 48))
        self.setMaxVisibleItems(7)
        self.proc = QProcess(self)
        self.proc.setProcessEnvironment(environment())
        self.proc.setStandardErrorFile(QProcess.nullDevice())
        self.proc.finished.connect(self.loaded)
        self.proc.errorOccurred.connect(self.failed)
        self.host = ""
        self.pending = []
        self.active = None
        self.highlighted.connect(self.prioritize)

    def populate(self, host, names):
        self.stop()
        self.host = host
        old = self.currentText()
        self.clear()
        self.addItems(names)
        if old in names or not names:
            self.setCurrentText(old)
        self.pending = list(range(min(8, len(names))))
        self.load_next()

    def prioritize(self, index):
        if index >= 0 and self.itemIcon(index).isNull() and self.active != index:
            if index in self.pending:
                self.pending.remove(index)
            self.pending.insert(0, index)
            self.load_next()

    def load_next(self):
        if self.active is not None or not self.pending or not self.isVisible():
            return
        try:
            program = client()
        except ValueError:
            return
        self.active = self.pending.pop(0)
        self.proc.start(program, ["cover", self.host, self.itemText(self.active)])

    def failed(self, error):
        if error == QProcess.FailedToStart:
            self.active = None
            self.pending.clear()

    def loaded(self, code, status):
        data = bytes(self.proc.readAllStandardOutput())
        index, self.active = self.active, None
        if index is None:
            return
        if not code and status == QProcess.NormalExit and data.startswith(b"\x89PNG\r\n\x1a\n"):
            width = int.from_bytes(data[16:20], "big")
            height = int.from_bytes(data[20:24], "big")
            image = QPixmap()
            if 0 < width <= 2048 and 0 < height <= 2048 and image.loadFromData(data, "PNG"):
                self.setItemIcon(index, QIcon(image.scaled(72, 96, Qt.KeepAspectRatio, Qt.SmoothTransformation)))
        self.load_next()

    def stop(self):
        self.active = None
        self.pending.clear()
        if self.proc.state() != QProcess.NotRunning:
            self.proc.kill()
            self.proc.waitForFinished(1000)
