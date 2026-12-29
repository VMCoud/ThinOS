"""Probe only hosts on the visible page. A failed probe never blocks launching."""
from PySide6.QtCore import QObject, QProcess, QTimer, Signal

from config_api import valid_host
from moonlight_settings import client, environment


class HostProbe(QObject):
    changed = Signal(str)

    def __init__(self, parent, address):
        super().__init__(parent)
        self.address = address
        self.proc = QProcess(self)
        self.proc.setProcessEnvironment(environment())
        self.proc.setStandardErrorFile(QProcess.nullDevice())
        self.proc.finished.connect(self.result)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(30000)
        self.refresh()

    def refresh(self):
        if self.proc.state() != QProcess.NotRunning or not valid_host(self.address):
            return
        try:
            program = client()
        except ValueError:
            return
        self.proc.start(program, ["probe", self.address])

    def result(self, code, status):
        data = bytes(self.proc.readAllStandardOutput()).strip()
        if status != QProcess.NormalExit:
            self.changed.emit("检测失败")
        elif code == 0:
            self.changed.emit({b"PAIRED": "已配对", b"ONLINE": "在线"}.get(data, "检测失败"))
        else:
            self.changed.emit({75: "离线", 65: "待配对"}.get(code, "检测失败"))

    def stop(self):
        self.timer.stop()
        if self.proc.state() != QProcess.NotRunning:
            self.proc.kill()
            self.proc.waitForFinished(1000)
