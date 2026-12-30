"""Network and volume status on the launcher device settings button."""
from shutil import which

from PySide6.QtCore import QProcess, QProcessEnvironment, QSize, Qt, QTimer
from PySide6.QtNetwork import QNetworkInterface
from PySide6.QtWidgets import QPushButton

from device import volume_percent
from visual import device_icon


class DeviceButton(QPushButton):
    def __init__(self):
        super().__init__("设备设置")
        self.setAccessibleName("设备设置")
        self.setToolTip("设备设置")
        self.setIcon(device_icon("网络"))
        self.setIconSize(QSize(19, 19))
        self.setCursor(Qt.PointingHandCursor)
        self.reader = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("LC_ALL", "C")
        self.reader.setProcessEnvironment(env)
        self.reader.finished.connect(self.loaded)
        self.timeout = QTimer(self)
        self.timeout.setSingleShot(True)
        self.timeout.timeout.connect(self.reader.kill)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(8000)
        self.allowed = False
        self.sound = ""

    def refresh(self):
        flags = QNetworkInterface.InterfaceFlag
        online = any(i.flags() & flags.IsRunning and not i.flags() & flags.IsLoopBack
                     and i.addressEntries() for i in QNetworkInterface.allInterfaces())
        self.network = "网络已连接" if online else "网络未连接"
        self.setText(self.network + "  ·  " + (self.sound or "设备设置"))
        if not self.allowed or not self.isVisible() or self.reader.state() != QProcess.NotRunning:
            return
        if which("wpctl"):
            self.reader.start("wpctl", ["get-volume", "@DEFAULT_AUDIO_SINK@"])
        elif which("pactl"):
            self.reader.start("pactl", ["get-sink-volume", "@DEFAULT_SINK@"])
        else:
            return
        self.timeout.start(3000)

    def loaded(self, code, status):
        self.timeout.stop()
        text = bytes(self.reader.readAllStandardOutput()).decode(errors="replace")
        self.sound = ""
        if self.allowed and code == 0 and status == QProcess.NormalExit:
            try:
                value = volume_percent(self.reader.program(), text)
                self.sound = "静音" if "[MUTED]" in text else f"音量 {value}%"
            except ValueError:
                pass
        self.setText(self.network + "  ·  " + (self.sound or "设备设置"))
