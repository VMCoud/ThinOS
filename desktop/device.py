"""Local device center shared by the launcher and the administrator."""
import re
from shutil import which

from PySide6.QtCore import QProcess, QProcessEnvironment, Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtNetwork import QNetworkInterface
from PySide6.QtWidgets import (QCheckBox, QDialog, QGridLayout, QHBoxLayout, QListWidget,
                               QScrollArea, QSlider, QStackedWidget, QVBoxLayout, QWidget)

from camera import Camera
from hardware import Hardware
from monitor import Monitor
from peripherals import Peripherals
from printer import Printers
from security import Security
from remote_control import Binding
from usb import Storage
from audio import Mixer
from bluetooth import Bluetooth
from device_policy import LABELS, permissions
from display import Layout
from input_devices import Keyboard, Mouse
from network import IPSettings, Wired, Wireless
from power import ACTIONS, Power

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
    def __init__(self, parent, *, draft=None, policy=None):
        flags = Qt.Dialog | Qt.FramelessWindowHint
        if policy is not None:
            flags |= Qt.WindowStaysOnTopHint
        super().__init__(parent, flags)
        self.setWindowTitle("设备设置")
        self.resize(850, 610)
        self.performance = None
        self.process = None
        self.permissions = {}
        self.controls_list = []
        self.update_pages = {}
        self.network = self.display = None
        self.admin = policy is None
        allowed = dict.fromkeys(LABELS, True) if self.admin else policy
        self.output = allowed["audio"]
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 18)
        root.setSpacing(14)
        root.addWidget(label("设备设置", "title"))
        content = QHBoxLayout()
        content.setSpacing(20)
        self.nav = QListWidget()
        self.nav.setFixedWidth(160)
        self.nav.setAccessibleName("设置类别")
        content.addWidget(self.nav)
        self.pages = QStackedWidget()
        content.addWidget(self.pages, 1)
        root.addLayout(content, 1)
        overview = self.page("本机概览")
        overview.insertWidget(0, label("显示器与网络地址", "section"))
        self.info = QListWidget()
        self.info.setMinimumHeight(160)
        overview.insertWidget(1, self.info)
        if self.output:
            self.volume(overview)
        if allowed["network"] or allowed["wifi"]:
            sections = []
            if allowed["network"]:
                self.network = NetworkRow(allowed["wifi"])
                sections.extend([self.network, Wired()])
            if allowed["wifi"]:
                sections.append(Wireless(allowed["network"]))
            if allowed["network"]:
                sections.append(IPSettings(tuple(sections)))
            self.page("网络", *sections)
        if self.output or allowed["microphone"]:
            mixers = [Mixer(key == "microphone") for key in ("audio", "microphone") if allowed[key]]
            self.page("声音", *mixers)
        if allowed["display"]:
            self.display = DisplayRow()
            self.page("显示", self.display, Layout(self.display))
        if allowed["bluetooth"]:
            self.page("蓝牙", Bluetooth())
        if allowed["input"]:
            self.page("鼠标和键盘", Mouse(), Keyboard())
        if any(allowed[key] for key in ("idle", *ACTIONS)):
            self.page("电源", Power(allowed))
        access = allowed.get("security", {})
        for key, title, factory in (
                ("peripherals", "外部设备", Peripherals), ("storage", "USB 管理", Storage),
                ("printing", "打印机", Printers), ("preview", "摄像头", Camera),
                ("hardware", "硬件信息", Hardware), ("monitor", "性能监控", Monitor)):
            if self.admin or access.get(key):
                self.page(title, factory())
        if self.admin and draft is not None:
            self.security = Security(draft)
            self.page("安全策略", self.security)
            self.policy_page(draft)
            if parent and hasattr(parent.window(), "api"):
                self.page("集中管理", Binding(parent.window()))
        footer = QHBoxLayout()
        self.refresh_button = button("刷新", self.refresh)
        footer.addWidget(self.refresh_button)
        if self.admin:
            self.performance_button = button("远程桌面性能", self.open_performance)
            footer.addWidget(self.performance_button)
        footer.addStretch()
        footer.addWidget(button("关闭", self.reject, "primary"))
        root.addLayout(footer)
        self.nav.currentRowChanged.connect(self.pages.setCurrentIndex)
        self.pages.currentChanged.connect(self.refresh)
        self.nav.setCurrentRow(0)
        self.refresh()
        self.poll = QTimer(self)
        self.poll.timeout.connect(self.poll_audio)
        self.poll.start(5000)

    def page(self, title, *widgets):
        self.nav.addItem(title)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setObjectName("settingsScroll")
        page = QWidget()
        page.setObjectName("settingsPage")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(4, 4, 14, 4)
        layout.setSpacing(18)
        for widget in widgets:
            layout.addWidget(widget)
            if hasattr(widget, "stop"):
                self.controls_list.append(widget)
        layout.addStretch()
        scroll.setWidget(page)
        index = self.pages.addWidget(scroll)
        self.update_pages[index] = [w for w in widgets if hasattr(w, "refresh")]
        return layout

    def policy_page(self, draft):
        layout = self.page("用户权限")
        layout.insertWidget(0, label("允许普通用户操作", "section"))
        layout.insertWidget(1, label("关闭后在管理员页面保存配置，权限才会生效。", "muted"))
        grid = QGridLayout()
        layout.insertLayout(2, grid)
        current = permissions(draft)

        def changed():
            draft["devicePolicy"] = {key: box.isChecked() for key, box in self.permissions.items()}

        for index, (key, title) in enumerate(LABELS.items()):
            box = self.permissions[key] = QCheckBox(title)
            box.setChecked(current[key])
            box.toggled.connect(changed)
            grid.addWidget(box, index // 2, index % 2)

    def poll_audio(self):
        for widget in self.update_pages.get(self.pages.currentIndex(), []):
            if isinstance(widget, Mixer) and widget.isVisible() and not widget.selector.view().isVisible():
                widget.refresh()

    def volume(self, layout):
        layout.takeAt(layout.count() - 1)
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
        for widget in self.update_pages.get(self.pages.currentIndex(), []):
            if widget.isEnabled():
                widget.refresh()
        if not self.output or self.pages.currentIndex() != 0:
            return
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
        self.poll.stop()
        for widget in self.controls_list:
            widget.stop()
        proc, self.process = self.process, None
        if proc is not None:
            proc.kill()
        super().done(result)
