"""Local device controls for the unlocked launcher; independent of RDP audio."""
import re
from shutil import which

from PySide6.QtCore import QProcess, QProcessEnvironment, Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtNetwork import QNetworkInterface
from PySide6.QtWidgets import QDialog, QHBoxLayout, QListWidget, QSlider, QVBoxLayout

from visual import button, label
from settings import DisplayRow, NetworkRow, PerformanceDialog


def device_info():
    for screen in QGuiApplication.screens():
        size = screen.size() * screen.devicePixelRatio()
        yield f"显示器  {screen.name()}    {size.width()} × {size.height()}    {screen.refreshRate():.1f} Hz"
    flags = QNetworkInterface.InterfaceFlag
    found = False
    for interface in QNetworkInterface.allInterfaces():
        state = interface.flags()
        if state & flags.IsLoopBack or not state & flags.IsUp:
            continue
        for entry in interface.addressEntries():
            found = True
            yield f"网络  {interface.humanReadableName()}    {entry.ip().toString()}/{entry.prefixLength()}"
    if not found:
        yield "未检测到已启用的非回环网络地址"


def volume_percent(tool, output):
    if tool == "wpctl":
        match = re.search(r"Volume:\s*(\d+(?:\.\d+)?)", output)
        if match:
            return round(float(match[1]) * 100)
    else:
        channels = re.findall(r"(\d+)%", output)
        if channels:
            return max(map(int, channels))
    raise ValueError("无法解析输出音量")


class DevicePanel(QDialog):
    def __init__(self, parent):
        super().__init__(parent, Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setWindowTitle("设备设置")
        self.resize(630, 560)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(12)
        layout.addWidget(label("设备设置", "title"))
        layout.addWidget(label("本机显示和网络", "section"))
        self.info = QListWidget()
        layout.addWidget(self.info)
        self.network = NetworkRow()
        self.display = DisplayRow()
        layout.addWidget(self.network)
        layout.addWidget(self.display)
        layout.addWidget(label("默认输出音量 · 仅影响本机", "section"))
        row = QHBoxLayout()
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setAccessibleName("本机输出音量")
        self.slider.setRange(0, 100)
        self.level = label("—")
        self.level.setMinimumWidth(54)
        self.slider.valueChanged.connect(lambda value: self.level.setText(f"{value}%"))
        row.addWidget(self.slider)
        row.addWidget(self.level)
        self.apply = button("应用音量", lambda: self.run(self.slider.value()), "primary")
        row.addWidget(self.apply)
        layout.addLayout(row)
        self.status = label("", "muted")
        layout.addWidget(self.status)
        footer = QHBoxLayout()
        self.refresh_button = button("刷新", self.refresh)
        self.refresh_button.clicked.connect(lambda: self.network.refresh())
        self.refresh_button.clicked.connect(lambda: self.display.refresh())
        footer.addWidget(self.refresh_button)
        self.performance = None
        self.performance_button = button("远程桌面性能", self.open_performance)
        footer.addWidget(self.performance_button)
        footer.addStretch()
        footer.addWidget(button("关闭", self.reject))
        layout.addLayout(footer)
        self.process = None
        self.refresh()

    def open_performance(self):
        if self.performance is not None:
            return
        dialog = self.performance = PerformanceDialog(self)
        dialog.finished.connect(lambda: setattr(self, "performance", None))
        dialog.finished.connect(dialog.deleteLater)
        dialog.open()

    def refresh(self):
        self.info.clear()
        self.info.addItems(list(device_info()))
        self.tool = next((name for name in ("wpctl", "pactl") if which(name)), None)
        self.run()

    def controls(self, ready, message):
        self.slider.setEnabled(ready)
        self.apply.setEnabled(ready)
        self.refresh_button.setEnabled(self.process is None)
        self.status.setText(message)

    def run(self, value=None):
        if self.process is not None:
            return
        if not self.tool:
            self.controls(False, "未找到 wpctl 或 pactl，音量调节不可用。")
            return
        writing = value is not None
        if self.tool == "wpctl":
            args = ["set-volume" if writing else "get-volume", "@DEFAULT_AUDIO_SINK@"]
        else:
            args = ["set-sink-volume" if writing else "get-sink-volume", "@DEFAULT_SINK@"]
        if writing:
            args.append(f"{value}%")
        proc = self.process = QProcess(self)
        self.controls(False, "正在应用…" if writing else "正在读取…")
        env = QProcessEnvironment.systemEnvironment()
        env.insert("LC_ALL", "C")
        proc.setProcessEnvironment(env)
        timer = QTimer(proc)
        timer.setSingleShot(True)
        timer.timeout.connect(proc.kill)

        def complete(ok):
            if self.process is not proc:
                return
            timer.stop()
            self.process = None
            proc.deleteLater()
            if ok and writing:
                self.run()  # Display the actual device level after rounding.
                return
            if ok:
                output = bytes(proc.readAllStandardOutput()).decode(errors="replace")
                try:
                    level = volume_percent(self.tool, output)
                except ValueError:
                    pass
                else:
                    self.slider.setValue(min(100, level))
                    self.level.setText(f"{self.slider.value()}%")
                    message = (f"当前音量 {level}%，应用时最高可设为 100%。" if level > 100
                               else "应用后立即生效，不更改静音状态。")
                    self.controls(True, message)
                    return
            self.level.setText("—")
            self.controls(False, "音量操作失败，请检查音频服务后刷新。")

        proc.finished.connect(lambda code, status: complete(
            code == 0 and status == QProcess.ExitStatus.NormalExit))
        proc.errorOccurred.connect(lambda error: complete(False))
        timer.start(3000)
        proc.start(self.tool, args)

    def done(self, result):
        if self.performance:
            self.performance.reject()
        self.display.stop()
        self.network.stop()
        proc, self.process = self.process, None
        if proc is not None:
            proc.kill()
        super().done(result)
