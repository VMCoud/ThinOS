"""Local device center shared by the launcher and the administrator."""
import re
from shutil import which

from PySide6.QtCore import QProcess, QProcessEnvironment, QSize, Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtNetwork import QNetworkInterface
from PySide6.QtWidgets import (QAbstractButton, QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout,
                               QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QScrollArea, QSlider, QStackedWidget, QVBoxLayout, QWidget)

from camera import Camera
from hardware import Hardware
from monitor import Monitor, NetworkQuality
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
from network import IPSettings, RecoverySettings, WakeSettings, Wired, Wireless
from power import ACTIONS, Power
from maintenance import About, Disk, Maintenance, Protection, RecoveryLog, Software
from system_settings import Accessibility, Appearance, DateTime, General, Hostname, Startup

from visual import Sheet, WindowDot, button, device_icon, label
from settings import Controls, DisplayRow, NetworkRow, PerformanceDialog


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


GROUPS = {
    "系统": ("本机概览", "通用", "外观", "桌面与启动", "日期与时间", "辅助功能", "关于本机"),
    "连接与设备": ("网络", "蓝牙", "声音", "显示", "鼠标和键盘", "电源", "外部设备", "摄像头", "打印机", "USB 管理"),
    "管理与维护": ("存储空间", "系统保护", "硬件信息", "性能监控", "用户权限", "安全策略", "集中管理"),
}


class DevicePanel(Sheet):
    def __init__(self, parent, *, draft=None, policy=None, reconnect=None, recovery=None, profiles=()):
        flags = Qt.Dialog | Qt.FramelessWindowHint
        if policy is not None:
            flags |= Qt.WindowStaysOnTopHint
        super().__init__(parent, flags)
        self.setWindowTitle("设备设置")
        self.setObjectName("deviceSettings")
        self.resize(900, 660)
        self.performance = None
        self.process = None
        self.permissions = {}
        self.controls_list = []
        self.update_pages = {}
        self.network = self.display = None
        self.recovery = None
        self.viewer_policy = policy
        self.admin = policy is None
        allowed = dict.fromkeys(LABELS, True) if self.admin else policy
        self.output = allowed["audio"]
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        sidebar = QFrame()
        sidebar.setObjectName("deviceSidebar")
        sidebar.setFixedWidth(208)
        rail = QVBoxLayout(sidebar)
        rail.setContentsMargins(12, 0, 12, 10)
        rail.setSpacing(0)
        title_row = QHBoxLayout()
        title_row.setContentsMargins(6, 0, 0, 0)
        title_row.setSpacing(0)
        title_row.addWidget(WindowDot("关闭设备设置", "#ff6059", "close", self.reject))
        heading = label("设备设置", "sidebarTitle")
        heading.setFixedHeight(60)
        title_row.addWidget(heading, 1)
        rail.addLayout(title_row)
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索设置")
        self.search.setAccessibleName("搜索设置")
        self.search.setClearButtonEnabled(True)
        rail.addWidget(self.search)
        rail.addSpacing(6)
        self.category = QComboBox()
        self.category.setAccessibleName("设置分组")
        self.category.addItem("全部设置")
        rail.addWidget(self.category)
        rail.addSpacing(10)
        self.empty = label("未找到匹配的设置", "muted")
        self.empty.hide()
        rail.addWidget(self.empty)
        self.nav = QListWidget()
        self.nav.setObjectName("deviceNav")
        self.nav.setIconSize(QSize(22, 22))
        self.nav.setSpacing(1)
        self.nav.setUniformItemSizes(True)
        self.nav.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.nav.setAccessibleName("设置类别")
        self.nav.viewport().setCursor(Qt.PointingHandCursor)
        rail.addWidget(self.nav)
        root.addWidget(sidebar)

        content = QVBoxLayout()
        content.setSpacing(0)
        title_bar = QFrame()
        title_bar.setObjectName("deviceHeader")
        header = QHBoxLayout(title_bar)
        header.setContentsMargins(20, 0, 20, 0)
        self.page_title = label("", "deviceTitle")
        self.page_title.setFixedHeight(60)
        header.addWidget(self.page_title, 1)
        self.refresh_button = button("刷新", self.refresh, glyph="refresh")
        header.addWidget(self.refresh_button)
        content.addWidget(title_bar)
        self.pages = QStackedWidget()
        content.addWidget(self.pages, 1)
        root.addLayout(content, 1)

        overview = self.page("本机概览")
        details = self.group(overview)
        details.addWidget(label("显示器与网络地址", "section"))
        self.info = QListWidget()
        self.info.setIconSize(QSize(20, 20))
        self.info.setHorizontalScrollMode(QListWidget.ScrollPerPixel)
        details.addWidget(self.info)
        if self.output:
            self.volume(self.group(overview))
        launcher = parent.window() if parent else None
        recovery = recovery or getattr(launcher, "recovery", None)
        if draft is not None:
            profiles = draft.get("profiles", [])
        if not hasattr(launcher, "apply_preferences"):
            launcher = None
        if self.admin:
            self.page("通用", Hostname(launcher), General(launcher), Software(launcher))
            self.page("外观", Appearance(launcher))
            self.page("桌面与启动", Startup(launcher, parent, draft))
            self.page("日期与时间", DateTime(launcher))
            self.page("辅助功能", Accessibility(launcher))
        if allowed["network"] or allowed["wifi"]:
            sections = []
            if allowed["network"]:
                self.network = NetworkRow(allowed["wifi"])
                sections.extend([self.network, Wired(recovery)])
            if allowed["wifi"]:
                sections.append(Wireless(allowed["network"]))
            if allowed["network"]:
                if self.admin:
                    sections.extend([RecoverySettings(recovery), WakeSettings(profiles)])
                ip = IPSettings(tuple(sections))
                sections.insert(0, ip)
                if recovery:
                    self.recovery = recovery
                    recovery.sections = sections
            self.page("网络", *sections)
        if self.output or allowed["microphone"]:
            mixers = [Mixer(key == "microphone") for key in ("audio", "microphone") if allowed[key]]
            self.page("声音", *mixers)
        if allowed["display"]:
            self.display = DisplayRow()
            self.page("显示", self.display, Layout(self.display))
        if allowed["bluetooth"]:
            if reconnect is None and parent is not None:
                reconnect = getattr(parent.window(), "reconnect", None)
            self.page("蓝牙", Bluetooth(reconnect))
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
                if factory is Monitor:
                    self.page(title, NetworkQuality(profiles), Monitor())
                else:
                    self.page(title, factory())
        if self.admin:
            self.page("存储空间", Disk())
            protection = Protection(launcher)
            history = RecoveryLog()
            protection.updated.connect(history.refresh)
            self.page("系统保护", protection, history, Maintenance(launcher, draft))
            self.page("关于本机", About())
        if self.admin and draft is not None:
            self.security = Security(draft)
            self.page("安全策略", self.security)
            self.policy_page(draft)
            if parent and hasattr(parent.window(), "api"):
                self.page("集中管理", Binding(parent.window()))
        actions = QFrame()
        actions.setObjectName("deviceFooter")
        footer = QHBoxLayout(actions)
        footer.setContentsMargins(20, 10, 20, 10)
        if self.admin:
            self.performance_button = button("远程桌面性能", self.open_performance, glyph="desktop")
            footer.addWidget(self.performance_button)
        footer.addStretch()
        footer.addWidget(button("关闭", self.reject, "primary"))
        content.addWidget(actions)
        self.nav.currentTextChanged.connect(self.page_title.setText)
        self.nav.currentRowChanged.connect(self.pages.setCurrentIndex)
        self.pages.currentChanged.connect(self.refresh)
        for index in range(self.nav.count()):
            self.index_page(index)
        titles = {self.nav.item(i).text() for i in range(self.nav.count())}
        for group, names in GROUPS.items():
            if titles.intersection(names):
                self.category.addItem(group)
        self.category.setVisible(self.category.count() > 2)
        self.search.setVisible(len(titles) > 1)
        self.search.textChanged.connect(self.filter_pages)
        self.category.currentIndexChanged.connect(self.filter_pages)
        self.nav.setCurrentRow(0)
        self.refresh()
        self.poll = QTimer(self)
        self.poll.timeout.connect(self.poll_audio)
        self.poll.start(5000)

    def filter_pages(self):
        query = self.search.text().strip().casefold()
        section = GROUPS.get(self.category.currentText())
        matches = []
        for index in range(self.nav.count()):
            item = self.nav.item(index)
            visible = (not section or item.text() in section) and query in item.data(Qt.UserRole)
            item.setHidden(not visible)
            if visible:
                matches.append(index)
        self.empty.setVisible(not matches)
        if matches:
            if self.nav.currentRow() not in matches:
                self.nav.setCurrentRow(matches[0])
            self.nav.scrollToItem(self.nav.currentItem())

    def showEvent(self, event):
        super().showEvent(event)
        bounds = self.screen().availableGeometry()
        self.resize(self.size().boundedTo(bounds.size()))
        frame = self.frameGeometry()
        frame.moveCenter(bounds.center())
        self.move(frame.topLeft())

    @staticmethod
    def group(layout):
        box = QFrame()
        box.setObjectName("deviceGroup")
        group = QVBoxLayout(box)
        group.setContentsMargins(16, 14, 16, 14)
        group.setSpacing(12)
        layout.insertWidget(layout.count() - 1, box)
        return group

    def page(self, title, *widgets):
        self.nav.addItem(QListWidgetItem(device_icon(title), title))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setObjectName("settingsScroll")
        page = QWidget()
        page.setObjectName("settingsPage")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(20, 18, 20, 20)
        layout.setSpacing(12)
        layout.addStretch()  # Keep groups at the top even on short pages.
        for widget in widgets:
            if isinstance(widget, Controls) and widget.heading.text() == title:
                widget.heading.hide()
            self.group(layout).addWidget(widget)
            if hasattr(widget, "stop"):
                self.controls_list.append(widget)
        scroll.setWidget(page)
        index = self.pages.addWidget(scroll)
        self.update_pages[index] = [w for w in widgets if hasattr(w, "refresh")]
        return layout

    def index_page(self, index):
        page = self.pages.widget(index).widget()
        terms = [self.nav.item(index).text()]
        for field in page.findChildren(QWidget):
            if isinstance(field, QLineEdit):
                terms.append(field.placeholderText())
            elif isinstance(field, (QLabel, QAbstractButton)):
                terms.append(field.text())
            terms.append(field.accessibleName())
        self.nav.item(index).setData(Qt.UserRole, " ".join(terms).casefold())

    def policy_page(self, draft):
        layout = self.group(self.page("用户权限"))
        layout.addWidget(label("允许普通用户操作", "section"))
        layout.addWidget(label("关闭后在管理员页面保存配置，权限才会生效。", "muted"))
        grid = QGridLayout()
        layout.addLayout(grid)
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
        self.status.setWordWrap(True)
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
        for line in device_info():
            glyph = "显示" if line.startswith("显示器") else "网络"
            item = QListWidgetItem(device_icon(glyph), line)
            item.setToolTip(line)
            self.info.addItem(item)
        rows = min(6, max(2, self.info.count()))
        self.info.setFixedHeight(rows * max(32, self.info.sizeHintForRow(0)) + 16)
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
        if self.recovery:
            self.recovery.panel_closed()
            self.recovery = None
        self.poll.stop()
        for widget in self.controls_list:
            widget.stop()
        proc, self.process = self.process, None
        if proc is not None:
            proc.kill()
        super().done(result)
