"""Launcher and in-session shortcuts for the current viewer permissions."""
from shutil import which

from PySide6.QtCore import QProcess, QProcessEnvironment, Qt, QTimer
from PySide6.QtNetwork import QNetworkInterface
from PySide6.QtWidgets import QDialog, QHBoxLayout, QPushButton, QVBoxLayout

from audio import Mixer
from device import DevicePanel, device_info, volume_percent
from visual import button, label


class QuickButton(QPushButton):
    def __init__(self):
        super().__init__("快捷设置")
        self.setAccessibleName("快捷设置")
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
        self.setText(self.network + "  ·  " + (self.sound or "快捷设置"))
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
        self.setText(self.network + "  ·  " + (self.sound or "快捷设置"))


class QuickPanel(QDialog):
    def __init__(self, parent, policy):
        super().__init__(parent, Qt.Dialog | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.permissions = policy
        self.center = None
        self.setWindowTitle("快捷设置")
        self.setFixedWidth(454)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(14)
        layout.addWidget(label("快捷设置", "title"))
        addresses = [line for line in device_info() if not line.startswith("显示器")]
        summary = label("\n".join(addresses[:2]), "muted")
        summary.setWordWrap(True)
        layout.addWidget(summary)
        shortcuts = QHBoxLayout()
        if policy["wifi"] or policy["network"]:
            shortcuts.addWidget(button("网络设置", lambda: self.open_center("网络")))
        if policy["bluetooth"]:
            shortcuts.addWidget(button("蓝牙管理", lambda: self.open_center("蓝牙")))
        if shortcuts.count():
            layout.addLayout(shortcuts)
        self.mixers = []
        if which("pactl"):
            for key in ("audio", "microphone"):
                if policy[key]:
                    mixer = Mixer(key == "microphone")
                    self.mixers.append(mixer)
                    layout.addWidget(mixer)
                    mixer.refresh()
        actions = QHBoxLayout()
        actions.addWidget(button("全部设置", self.open_center))
        if policy.get("security", {}).get("monitor"):
            actions.addWidget(button("性能监控", lambda: self.open_center("性能监控")))
        actions.addStretch()
        actions.addWidget(button("关闭", self.reject, "primary"))
        layout.addLayout(actions)

    def open_center(self, page=""):
        if self.center:
            return
        for mixer in self.mixers:
            mixer.stop_meter()
        center = self.center = DevicePanel(self, policy=self.permissions)
        if page:
            matches = center.nav.findItems(page, Qt.MatchExactly)
            if matches:
                center.nav.setCurrentItem(matches[0])

        center.finished.connect(self.center_closed)
        center.finished.connect(center.deleteLater)
        center.open()

    def center_closed(self):
        self.center = None
        if self.isVisible():
            for mixer in self.mixers:
                mixer.refresh()

    def done(self, result):
        if self.center:
            self.center.reject()
        for mixer in self.mixers:
            mixer.stop()
        super().done(result)
