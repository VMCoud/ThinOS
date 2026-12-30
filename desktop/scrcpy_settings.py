"""Per-terminal display preferences. ADB owns the pairing keys."""
from PySide6.QtCore import QSettings, QSize, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QFrame, QGraphicsDropShadowEffect,
                               QGridLayout, QHBoxLayout, QLineEdit, QPushButton, QScrollArea,
                               QVBoxLayout, QWidget)

from scrcpy_devices import STATES
from visual import Sheet, WindowDot, button, icon, label


OPTIONS = {
    "size": ("最长边", {0: "原始尺寸", 720: "720 px", 1080: "1080 px", 1600: "1600 px", 1920: "1920 px", 2560: "2560 px"}),
    "fps": ("帧率上限", {n: f"{n} FPS" for n in (30, 60, 90, 120)}),
    "bitrate": ("视频码率", {n: f"{n} Mbps" for n in (2, 4, 8, 12, 16, 24, 32)}),
    "rotation": ("画面旋转", {n: f"{n}°" for n in (0, 90, 180, 270)}),
    "keyboard": ("键盘输入", {"uhid": "实体键盘 · UHID", "sdk": "系统按键 · SDK", "text": "文本优先"}),
    "fit": ("显示模式", {"auto": "自动适配", "stretched": "铺满屏幕",
                         "letterbox": "保持比例", "unscaled": "原始尺寸"}),
}
SWITCHES = {"fullscreen": "全屏启动", "control": "键盘和鼠标控制", "audio": "转发手机声音",
            "screen_off": "投屏时关闭手机屏幕", "auto": "首选设备上线时自动投屏", "retry": "断线后自动重连"}
DEFAULTS = dict(idroid=True, size=1920, fps=60, bitrate=8, rotation=0, fullscreen=True, control=True,
                audio=True, screen_off=False, auto=False, retry=True, preferred="",
                keyboard="uhid", fit="auto", network_address="", debug_address="")


def store():
    return QSettings("ThinOS", "Android")


def save_connection(target, network):
    store().setValue("network_address" if network else "debug_address", target)


def preferences():
    settings = store()
    values = DEFAULTS.copy()
    for key, default in DEFAULTS.items():
        try:
            value = settings.value(key, default, type=type(default))
        except (ValueError, TypeError, OverflowError):
            continue
        if key not in OPTIONS or value in OPTIONS[key][1]:
            values[key] = value
    return values


class PhoneSettings(QWidget):
    requested = Signal(str)

    def __init__(self, hub=None, parent=None, *, footer=None):
        super().__init__(parent)
        self.hub = hub
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.standalone = footer is not None
        layout.setSpacing(10 if self.standalone else 12)
        if self.standalone:
            layout.setAlignment(Qt.AlignTop)
        if not self.standalone:
            layout.addWidget(label("Android 投屏", "section"))
        if hub:
            connection = self.group(layout) if self.standalone else layout
            self.devices_ui(connection)
            self.wireless_ui(connection)
            if self.standalone:
                footer.addWidget(button("刷新设备", self.refresh, glyph="refresh"))
                footer.addStretch()
                footer.addWidget(self.disconnect_button)
                footer.addWidget(self.project)
            hub.changed.connect(self.populate)
            hub.message.connect(self.show_message)
            self.populate()
            if self.standalone:
                layout = self.group(layout)
            layout.addWidget(label("画面与控制", "section"))
        options = preferences()
        mode_row = QHBoxLayout()
        mode_row.addWidget(label("投屏模式"))
        self.mode = QComboBox()
        self.mode.setAccessibleName("投屏模式")
        self.mode.addItem("iDroid", True)
        self.mode.addItem("普通投屏", False)
        self.mode.setCurrentIndex(self.mode.findData(options["idroid"]))
        mode_row.addWidget(self.mode, 1)
        layout.addLayout(mode_row)
        self.preset = label("2560 × 1152  ·  420 DPI  ·  H.265  ·  40 Mbps\n"
                            "画面拉伸铺满全屏，鼠标按画面位置点击。键盘优先输入文本，右 Ctrl+F 切换全屏。", "muted")
        self.preset.setWordWrap(True)
        layout.addWidget(self.preset)
        self.mirror = QWidget()
        layout.addWidget(self.mirror)
        grid = QGridLayout(self.mirror)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(5 if self.standalone else 10)
        for i, (key, (title, choices)) in enumerate(OPTIONS.items()):
            box = QComboBox()
            box.setAccessibleName(title)
            if key == "keyboard":
                self.keyboard = box
                box.setToolTip("UHID 使用手机的实体键盘布局和输入法。若设备不支持，可改用 SDK 或文本优先。")
            elif key == "fit":
                box.setToolTip("自动适配会随画面方向切换。横屏拉伸铺满，竖屏保持原始比例居中显示。")
            for value, text in choices.items():
                box.addItem(text, value)
            box.setCurrentIndex(box.findData(options[key]))
            box.currentIndexChanged.connect(
                lambda _, k=key, b=box: store().setValue(k, b.currentData()))
            row, col = divmod(i, 2)
            grid.addWidget(label(title), row, 2 * col)
            grid.addWidget(box, row, 2 * col + 1)
        switch_row = grid.rowCount()
        shared = QHBoxLayout()
        self.switches = {}
        for i, (key, text) in enumerate(SWITCHES.items()):
            box = self.switches[key] = QCheckBox(text)
            box.setChecked(options[key])
            box.toggled.connect(lambda checked, k=key: store().setValue(k, checked))
            if key in ("auto", "retry"):
                shared.addWidget(box, 1)
            else:
                grid.addWidget(box, switch_row + i // 2, 2 * (i % 2), 1, 2)
        layout.addLayout(shared)
        for widget in (self.keyboard, self.switches["screen_off"]):
            self.switches["control"].toggled.connect(widget.setEnabled)
            widget.setEnabled(options["control"])
        note = label("设置自动保存，下次投屏生效。声音转发需要 Android 11 或更高版本。", "muted")
        note.setWordWrap(True)
        grid.addWidget(note, switch_row + 2, 0, 1, 4)
        self.mode.currentIndexChanged.connect(self.change_mode)
        self.show_mode()

    def change_mode(self):
        store().setValue("idroid", self.mode.currentData())
        self.show_mode()

    def show_mode(self):
        idroid = self.mode.currentData()
        self.preset.setVisible(idroid)
        self.mirror.setVisible(not idroid)
        if self.hub:
            self.project.setText("启动 iDroid" if idroid else "开始投屏")

    @staticmethod
    def group(layout):
        card = QFrame()
        card.setObjectName("deviceGroup")
        shadow = QGraphicsDropShadowEffect(card)
        shadow.setOffset(0, 2)
        shadow.setBlurRadius(9)
        shadow.setColor(QColor(0, 0, 0, 24))
        card.setGraphicsEffect(shadow)
        layout.addWidget(card)
        content = QVBoxLayout(card)
        content.setContentsMargins(16, 10, 16, 10)
        content.setSpacing(6)
        return content

    def devices_ui(self, layout):
        row = QHBoxLayout()
        self.devices = QComboBox()
        self.devices.setAccessibleName("Android 设备")
        self.devices.setPlaceholderText("未连接 Android 设备")
        if self.standalone:
            badge = label("", "phoneBadge")
            badge.setFixedSize(48, 48)
            badge.setAlignment(Qt.AlignCenter)
            badge.setPixmap(icon("phone", "#ffffff").pixmap(32, 32))
            row.addWidget(badge)
            self.devices.setObjectName("phoneSelector")
        self.devices.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.devices.setMinimumContentsLength(9)
        row.addWidget(self.devices, 1)
        self.prefer = button("设为首选", self.remember)
        self.project = button("投屏", self.launch, "primary", "phone")
        row.addWidget(self.prefer)
        if not self.standalone:
            row.addWidget(self.project)
        layout.addLayout(row)
        self.detail = label("", "muted")
        self.detail.setTextFormat(Qt.PlainText)
        self.detail.setWordWrap(True)
        layout.addWidget(self.detail)
        self.devices.currentIndexChanged.connect(self.selection)

    def wireless_ui(self, layout):
        modes = QFrame()
        modes.setObjectName("adbModes")
        modes.setFixedHeight(40)
        tabs = QHBoxLayout(modes)
        tabs.setContentsMargins(3, 3, 3, 3)
        tabs.setSpacing(4)
        group = QButtonGroup(modes)
        self.network_mode = QPushButton("网络 ADB")
        self.debug_mode = QPushButton("无线调试")
        self.usb_mode = QPushButton("USB 连接")
        for tab in (self.usb_mode, self.network_mode, self.debug_mode):
            tab.setCursor(Qt.PointingHandCursor)
            tab.setCheckable(True)
            group.addButton(tab)
            tabs.addWidget(tab, 1)
        layout.addWidget(modes)
        self.hint = label("", "muted")
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)

        self.pair_row = QWidget()
        pairing = QHBoxLayout(self.pair_row)
        pairing.setContentsMargins(0, 0, 0, 0)
        self.pair_address = QLineEdit()
        self.pair_address.setAccessibleName("无线调试配对地址")
        self.pair_address.setPlaceholderText("配对弹窗中的 IP:配对端口")
        self.code = QLineEdit()
        self.code.setAccessibleName("六位配对码")
        self.code.setAlignment(Qt.AlignCenter)
        self.code.setPlaceholderText("六位配对码")
        self.code.setEchoMode(QLineEdit.Password)
        self.code.setMaxLength(6)
        self.code.setFixedWidth(118)
        self.pair_button = button("配对", self.pair)
        self.code.returnPressed.connect(self.pair)
        pairing.addWidget(self.pair_address, 1)
        pairing.addWidget(self.code)
        pairing.addWidget(self.pair_button)
        layout.addWidget(self.pair_row)

        row = QHBoxLayout()
        saved = preferences()
        self.network_address = QLineEdit(saved["network_address"])
        self.network_address.setAccessibleName("网络 ADB 地址")
        self.network_address.setPlaceholderText("手机 IP 或 IP:端口")
        self.debug_address = QLineEdit(saved["debug_address"])
        self.debug_address.setAccessibleName("无线调试连接地址")
        self.debug_address.setPlaceholderText("无线调试主页的 IP:连接端口")
        for field in (self.network_address, self.debug_address):
            field.returnPressed.connect(lambda: self.wireless("connect"))
            row.addWidget(field, 1)
        self.connect_button = button("连接", lambda: self.wireless("connect"), "primary")
        row.addWidget(self.connect_button)
        self.disconnect_button = button("断开连接", lambda: self.wireless("disconnect"))
        if not self.standalone:
            row.addWidget(self.disconnect_button)
        layout.addLayout(row)
        self.note = label("", "muted")
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        self.usb_mode.setChecked(self.standalone)
        self.network_mode.setChecked(not self.standalone)
        self.switch_mode()
        group.buttonToggled.connect(self.switch_mode)

    def switch_mode(self, tab=None, checked=True):
        if not checked:
            return
        network = self.network_mode.isChecked()
        self.network_address.setVisible(network)
        debug = self.debug_mode.isChecked()
        self.debug_address.setVisible(debug)
        self.pair_row.setVisible(debug)
        self.connect_button.setVisible(network or debug)
        self.disconnect_button.setVisible(network or debug)
        self.note.hide()
        self.code.clear()
        self.note.clear()
        if tab is not None:
            tab.setFocus()
        if self.usb_mode.isChecked():
            self.hint.setText("用数据线连接手机，在开发者选项中打开 USB 调试，并在手机上允许调试。")
        elif network:
            self.hint.setText("手机需已开启网络 ADB。只输入 IP 时使用端口 5555，也可以指定端口。")
        else:
            self.hint.setText("Android 11 及以上：打开无线调试，使用配对码配对。已配对可直接连接。")

    def show_message(self, text):
        self.note.setText(text)
        self.note.setVisible(bool(text) and not self.usb_mode.isChecked())

    def pair(self):
        self.hub.wireless("pair", self.pair_address.text(), self.code.text())
        self.code.clear()

    def wireless(self, command):
        network = self.network_mode.isChecked()
        field = self.network_address if network else self.debug_address
        self.hub.wireless(command, field.text(), network=network)

    def refresh(self):
        if self.hub:
            self.hub.refresh()

    def populate(self):
        previous = self.devices.currentData() or preferences()["preferred"]
        items = []
        for device in self.hub.devices.values():
            title = f"{device.name}  ·  {device.transport}"
            if not self.standalone or device.state != "device":
                title += f"  ·  {STATES[device.state]}"
            items.append((title, device.serial))
        if items != [(self.devices.itemText(i), self.devices.itemData(i)) for i in range(self.devices.count())]:
            self.devices.clear()
            for text, serial in items:
                self.devices.addItem(text, serial)
            self.devices.setCurrentIndex(max(0, self.devices.findData(previous)))
        self.selection()

    def selection(self):
        device = self.hub.devices.get(self.devices.currentData())
        ready = bool(device and device.state == "device" and not self.hub.error)
        self.project.setEnabled(ready)
        preferred = preferences()["preferred"]
        chosen = bool(device and device.serial == preferred)
        self.prefer.setText("取消首选" if chosen else "设为首选")
        self.prefer.setEnabled(ready or bool(preferred and not device))
        if not device and preferred:
            self.prefer.setText("清除首选")
        hint = "等待设备连接"
        if device:
            hint = f"{device.serial}  ·  {STATES[device.state]}"
        if self.standalone and device:
            serial = self.detail.fontMetrics().elidedText(device.serial, Qt.ElideMiddle, 320)
            hint = f"{STATES[device.state]}  ·  {serial}"
        self.detail.setText(self.hub.error or hint)
        role = "online" if ready else "muted"
        if self.detail.objectName() != role:
            self.detail.setObjectName(role)
            self.detail.style().unpolish(self.detail)
            self.detail.style().polish(self.detail)

    def remember(self):
        serial = self.devices.currentData()
        store().setValue("preferred", serial if serial and serial != preferences()["preferred"] else "")
        self.selection()
        self.hub.changed.emit()

    def launch(self):
        if self.project.isEnabled():
            self.requested.emit(self.devices.currentData())


class PhoneDialog(Sheet):
    def __init__(self, hub, parent):
        super().__init__(parent, Qt.Dialog | Qt.FramelessWindowHint)
        self.setObjectName("phoneDialog")
        self.setWindowTitle("手机投屏")
        self.expanded = False
        root = QVBoxLayout(self)
        root.setContentsMargins(1, 1, 1, 1)
        root.setSpacing(0)
        title = QFrame()
        title.setObjectName("phoneTitle")
        title.setFixedHeight(46)
        header = QHBoxLayout(title)
        header.setContentsMargins(12, 7, 12, 7)
        header.setSpacing(0)
        self.close_button = WindowDot("关闭", "#ff6059", "close", self.reject)
        self.minimize = WindowDot("收起到主页", "#ffbd44", "minimize", self.hide)
        self.zoom = WindowDot("切换窗口大小", "#28c840", "zoom", self.toggle_size)
        for control in (self.close_button, self.minimize, self.zoom):
            header.addWidget(control)
        heading = label(self.windowTitle(), "phoneHeading")
        heading.setAlignment(Qt.AlignCenter)
        header.addWidget(heading, 1)
        header.addSpacing(63)
        root.addWidget(title)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("settingsScroll")
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setWidgetResizable(True)
        root.addWidget(self.scroll, 1)
        body = QWidget()
        body.setObjectName("settingsPage")
        content = QVBoxLayout(body)
        content.setContentsMargins(18, 12, 18, 12)
        footer = QFrame()
        footer.setObjectName("deviceFooter")
        actions = QHBoxLayout(footer)
        actions.setContentsMargins(18, 11, 18, 11)
        self.page = PhoneSettings(hub, footer=actions)
        self.page.mode.currentIndexChanged.connect(self.center)
        self.footer = footer
        content.addWidget(self.page)
        self.scroll.setWidget(body)
        root.addWidget(footer)
        for item in self.findChildren(QPushButton):
            item.setAutoDefault(False)
        self.page.usb_mode.setFocus()

    def toggle_size(self):
        self.expanded = not self.expanded
        self.center()

    def center(self):
        bounds = self.parentWidget().screen().availableGeometry()
        # Reserve room for wireless pairing so switching transports stays still.
        height = 560 if self.page.mode.currentData() else 720
        size = QSize(860, 790) if self.expanded else QSize(700, height)
        self.resize(size.boundedTo(bounds.size()))
        self.move(bounds.center() - self.rect().center())

    def showEvent(self, event):
        super().showEvent(event)
        self.center()
        self.page.refresh()

    def hideEvent(self, event):
        self.page.code.clear()
        super().hideEvent(event)
