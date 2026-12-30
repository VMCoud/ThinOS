"""Local administrator workspace. Changes stay in a private draft until PUT succeeds."""
from __future__ import annotations

from copy import deepcopy
from uuid import uuid4

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLineEdit,
    QListWidget, QListWidgetItem, QSizePolicy, QSpinBox, QStackedWidget,
    QVBoxLayout, QWidget,
)

from config_api import DELAYS, check
from device import DevicePanel
from redirection import RedirectDialog
from moonlight_pair import StreamDialog
from moonlight_settings import defaults
from visual import Sheet, button, device_icon, label


class Prompt(Sheet):
    """Non-blocking modal. Never keep a secret in an accepted or dismissed field."""
    submitted = Signal(str)

    def __init__(self, parent, title, detail, action, placeholder="", *, account=False):
        super().__init__(parent, Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setWindowTitle(title)
        self.setFixedWidth(442)
        box = QVBoxLayout(self)
        box.setContentsMargins(31, 28, 31, 30)
        box.setSpacing(16)
        heading = QHBoxLayout()
        mark = label()
        mark.setPixmap(device_icon("安全策略" if placeholder else "本机概览").pixmap(32, 32))
        heading.addWidget(mark)
        heading.addWidget(label(title, "title"), 1)
        heading.setSpacing(12)
        box.addLayout(heading)
        description = label(detail, "muted")
        description.setWordWrap(True)
        box.addWidget(description)
        if account:
            self.username = QLineEdit("admin")
            self.username.setAccessibleName("管理员用户名")
            self.username.setPlaceholderText("管理员用户名")
            self.username.setMaxLength(128)
            box.addWidget(self.username)
        self.field = QLineEdit()
        self.field.setPlaceholderText(placeholder)
        self.field.setAccessibleName(placeholder)
        self.field.setMaxLength(4096)
        self.field.setEchoMode(QLineEdit.EchoMode.Password)
        self.field.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.field.setInputMethodHints(Qt.InputMethodHint.ImhHiddenText |
                                       Qt.InputMethodHint.ImhSensitiveData |
                                       Qt.InputMethodHint.ImhNoPredictiveText)
        box.addWidget(self.field)
        self.field.setVisible(bool(placeholder))
        self.error = label("", "error")
        self.error.setWordWrap(True)
        self.error.hide()
        box.addWidget(self.error)
        row = QHBoxLayout()
        row.addStretch()
        cancel = button("取消", self.reject)
        row.addWidget(cancel)
        self.go = button(action, self.send, "primary" if placeholder else "danger")
        row.addWidget(self.go)
        box.addLayout(row)
        if placeholder:
            self.go.setDefault(True)
            self.field.setFocus()
        else:
            cancel.setDefault(True)
            cancel.setFocus()

    def send(self):
        text = self.field.text()
        self.field.clear()
        if not self.field.isHidden() and not text:
            self.fail("请填写" + self.field.placeholderText())
            return
        self.field.setEnabled(False)
        self.go.setEnabled(False)
        self.error.hide()
        self.submitted.emit(text)

    def fail(self, message):
        self.error.setText(message)
        self.error.show()
        self.field.setEnabled(True)
        self.go.setEnabled(True)
        self.field.setFocus()

    def done(self, result):
        self.field.clear()
        super().done(result)


class Editor(QWidget):
    saveRequested = Signal(dict)
    reloadRequested = Signal()
    lockRequested = Signal()

    def __init__(self):
        super().__init__()
        self.draft = None
        self.loading = False
        self.conflict = False
        self.confirm = None
        self.device_panel = None
        self.stream_panel = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(15)
        header = QHBoxLayout()
        header.addWidget(label("远程桌面", "title"))
        header.addStretch()
        self.remaining = label("", "muted")
        header.addWidget(self.remaining)
        header.addSpacing(15)
        self.device_button = button("设备设置", self.show_device, glyph="desktop")
        header.addWidget(self.device_button)
        header.addWidget(button("锁定并返回", self.lockRequested.emit, glyph="lock"))
        layout.addLayout(header)

        self.content = QWidget()
        body = QHBoxLayout(self.content)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(14)
        rail = QFrame()
        rail.setObjectName("libraryRail")
        sidebar = QVBoxLayout(rail)
        sidebar.setContentsMargins(11, 14, 11, 12)
        sidebar.setSpacing(9)
        self.items = QListWidget()
        self.items.setObjectName("connections")
        self.items.setIconSize(QSize(22, 22))
        self.items.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.items.setAccessibleName("选择编辑的桌面")
        self.items.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.items.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.items.setDragDropMode(QListWidget.DragDropMode.InternalMove)
        self.items.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.items.model().rowsMoved.connect(self.reorder)
        self.items.currentRowChanged.connect(self.select)
        hint = label("拖动桌面排序 · 保存后生效", "muted")
        hint.setWordWrap(True)
        sidebar.addWidget(hint)
        sidebar.addWidget(self.items)
        self.add_button = button("添加桌面", self.add, glyph="add")
        self.copy_button = button("复制桌面", self.duplicate, glyph="copy")
        sidebar.addWidget(self.copy_button)
        sidebar.addWidget(self.add_button)
        body.addWidget(rail, 3)
        right = QVBoxLayout()
        right.setSpacing(14)
        self.stack = QStackedWidget()
        form_panel = QFrame()
        form_panel.setObjectName("panel")
        form = QGridLayout(form_panel)
        form.setContentsMargins(22, 17, 22, 17)
        form.setVerticalSpacing(12)
        form.setHorizontalSpacing(14)
        form.setColumnStretch(1, 3)
        form.setColumnStretch(3, 2)
        self.protocol = QComboBox()
        self.protocol.setAccessibleName("连接协议")
        self.protocol.addItem("FreeRDP", "rdp")
        self.protocol.addItem("Moonlight", "moonlight")
        self.protocol.currentIndexChanged.connect(self.change_protocol)
        form.addWidget(label("协议", "muted"), 0, 0)
        form.addWidget(self.protocol, 0, 1, 1, 2)
        self.rdp_widgets = []
        self.stream_button = button("配对与串流设置", self.show_stream)
        self.stream_detail = label("", "muted")
        self.stream_detail.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        form.addWidget(self.stream_button, 2, 2, 1, 2)
        form.addWidget(self.stream_detail, 3, 0, 1, 4)
        self.stream_button.hide()
        self.stream_detail.hide()
        self.remove_button = button("删除桌面", self.remove, "danger")
        form.addWidget(self.remove_button, 0, 3, Qt.AlignmentFlag.AlignRight)
        self.fields = {}
        for field, caption, placeholder, row, col in [
            ("name", "名称", "桌面名称", 1, 0), ("host", "地址", "主机名或 IPv4", 2, 0),
            ("port", "端口", "", 2, 2), ("username", "用户名", "远程账户", 3, 0),
            ("domain", "域", "选填", 3, 2),
        ]:
            if field == "port":
                edit = QSpinBox()
                edit.setRange(1, 65535)
                edit.valueChanged.connect(lambda v: self.change("port", v))
            else:
                edit = QLineEdit()
                edit.setPlaceholderText(placeholder)
                edit.textChanged.connect(lambda v, k=field: self.change(k, v.strip()))
            edit.setAccessibleName(caption)
            title = label(caption, "muted")
            if field in ("port", "username", "domain"):
                self.rdp_widgets.extend([title, edit])
            form.addWidget(title, row, col)
            form.addWidget(edit, row, col+1, 1, 3 if field == "name" else 1)
            self.fields[field] = edit

        options = QHBoxLayout()
        for field, text in [("audio", "播放远程声音"), ("clipboard", "共享剪贴板")]:
            box = QCheckBox(text)
            box.toggled.connect(lambda on, k=field: self.change(k, on))
            options.addWidget(box)
            self.rdp_widgets.append(box)
            self.fields[field] = box
        options.addStretch()
        redirect = button("外设重定向", self.show_redirect)
        self.rdp_widgets.append(redirect)
        options.addWidget(redirect)
        self.redirect_panel = None
        form.addLayout(options, 4, 0, 1, 4)
        self.stack.addWidget(form_panel)
        empty = label("点击「添加桌面」创建第一条连接。", "muted")
        empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.stack.addWidget(empty)
        right.addWidget(self.stack, 1)
        setup = QFrame()
        setup.setObjectName("panel")
        startup = QGridLayout(setup)
        startup.setContentsMargins(22, 19, 22, 19)
        startup.setHorizontalSpacing(13)
        startup.setVerticalSpacing(13)
        startup.addWidget(label("启动设置", "section"), 0, 0, 1, 4)
        self.default = QComboBox()
        self.default.setAccessibleName("默认桌面")
        self.default.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.default.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.default.currentIndexChanged.connect(self.set_default)
        startup.addWidget(label("默认桌面", "muted"), 1, 0)
        startup.addWidget(self.default, 1, 1, 1, 3)
        startup.setColumnStretch(1, 1)
        self.auto = QCheckBox("启动时自动连接")
        self.auto.toggled.connect(self.set_auto)
        startup.addWidget(self.auto, 2, 0, 1, 2)
        self.delay = QComboBox()
        self.delay.setAccessibleName("倒计时")
        for n in DELAYS:
            self.delay.addItem(f"{n} 秒" if n else "立即", n)
        self.delay.currentIndexChanged.connect(self.set_delay)
        startup.addWidget(label("倒计时", "muted"), 2, 2)
        startup.addWidget(self.delay, 2, 3)
        right.addWidget(setup)
        body.addLayout(right, 8)
        layout.addWidget(self.content, 1)

        footer = QHBoxLayout()
        self.message = label("", "error")
        self.message.setWordWrap(True)
        self.message.setMaximumHeight(52)
        footer.addWidget(self.message, 1)
        self.reload = button("重新载入", self.ask_reload)
        footer.addWidget(self.reload)
        self.save_button = button("保存配置", self.save, "primary")
        footer.addWidget(self.save_button)
        layout.addLayout(footer)

    def change_protocol(self):
        row = self.items.currentRow()
        if self.loading or row < 0:
            return
        profile = self.draft["profiles"][row]
        common = {key: profile[key] for key in ("id", "name", "host")}
        # Keep unsaved fields when the administrator toggles back before saving.
        previous = self.other_protocol.pop(profile["id"], None)
        self.other_protocol[profile["id"]] = profile
        if previous is None:
            if self.protocol.currentData() == "moonlight":
                previous = dict(moonlight=defaults())
            else:
                previous = dict(port=3389, username="", domain="", audio=True, clipboard=False)
        self.draft["profiles"][row] = previous | common
        self.select(row)

    def show_redirect(self):
        row = self.items.currentRow()
        if row < 0 or self.redirect_panel:
            return
        profile = self.draft["profiles"][row]
        dialog = self.redirect_panel = RedirectDialog(self, profile, self.draft)
        dialog.finished.connect(self.redirect_closed)
        dialog.finished.connect(dialog.deleteLater)
        dialog.open()

    def redirect_closed(self):
        self.redirect_panel = None

    def show_stream(self):
        row = self.items.currentRow()
        if row < 0 or self.stream_panel:
            return
        profile = self.draft["profiles"][row]
        dialog = self.stream_panel = StreamDialog(self, profile["host"], profile["moonlight"])

        def finished(accepted):
            self.stream_panel = None
            if accepted:
                profile["host"] = dialog.host
                profile["moonlight"] = dialog.result_options
                self.select(row)
            dialog.deleteLater()

        dialog.finished.connect(finished)
        dialog.open()

    def show_device(self):
        if self.device_panel or not self.isVisible():
            return
        panel = DevicePanel(self, draft=self.draft)
        self.device_panel = panel
        panel.finished.connect(lambda: setattr(self, "device_panel", None))
        panel.finished.connect(panel.deleteLater)
        panel.open()

    def load(self, data):
        self.other_protocol = {}
        self.draft = deepcopy(data)
        self.placeholder = None
        self.conflict = False
        self.reload.hide()
        self.loading = True
        self.items.clear()
        self.default.clear()
        self.default.addItem("不指定", "")
        for profile in data["profiles"]:
            self.append_item(profile)
        self.default.setCurrentIndex(self.default.findData(data["defaultId"]))
        self.auto.setChecked(data["autoConnect"])
        self.auto.setEnabled(bool(data["defaultId"]))
        self.delay.setCurrentIndex(self.delay.findData(data["delay"]))
        self.delay.setEnabled(data["autoConnect"])
        self.loading = False
        self.add_button.setEnabled(self.items.count() < 32)
        self.items.setCurrentRow(max(0, self.default.currentIndex()-1))
        self.select(self.items.currentRow())
        self.set_busy(False, "")
        self.items.setFocus()

    def append_item(self, profile):
        name = profile["name"] or "未命名桌面"
        item = QListWidgetItem(device_icon("显示"), name)
        item.setData(Qt.ItemDataRole.UserRole, profile["id"])
        self.items.addItem(item)
        self.default.addItem(name, profile["id"])

    def select(self, row):
        if self.loading or not self.draft:
            return
        self.copy_button.setEnabled(row >= 0 and self.items.count() < 32)
        self.stack.setCurrentIndex(0 if row >= 0 else 1)
        if row < 0:
            return
        self.loading = True
        profile = self.draft["profiles"][row]
        stream = profile.get("moonlight")
        self.protocol.setCurrentIndex(1 if stream else 0)
        for widget in self.rdp_widgets:
            widget.setVisible(not stream)
        self.stream_button.setVisible(bool(stream))
        self.stream_detail.setVisible(bool(stream))
        if stream:
            self.stream_detail.setText(f"{stream['app'][:22]}   ·   {stream['width']}×{stream['height']}   "
                                       f"{stream['fps']} FPS   ·   {stream['bitrate']/1000:g} Mbps")
        for key, edit in self.fields.items():
            if key not in profile:
                continue
            if isinstance(edit, QLineEdit):
                edit.setText(profile[key])
            elif isinstance(edit, QSpinBox):
                edit.setValue(profile[key])
            else:
                edit.setChecked(profile[key])
        self.loading = False

    def change(self, key, value):
        row = self.items.currentRow()
        if self.loading or row < 0:
            return
        self.draft["profiles"][row][key] = value
        if key == "name":
            name = value or "未命名桌面"
            self.items.item(row).setText(name)
            self.default.setItemText(row+1, name)

    def reorder(self):
        # The model has already moved the rows. Names need not be unique.
        by_id = {p["id"]: p for p in self.draft["profiles"]}
        profiles = [by_id[self.items.item(i).data(Qt.ItemDataRole.UserRole)]
                    for i in range(self.items.count())]
        self.draft["profiles"] = profiles
        self.loading = True
        self.default.clear()
        self.default.addItem("不指定", "")
        for profile in profiles:
            self.default.addItem(profile["name"] or "未命名桌面", profile["id"])
        self.default.setCurrentIndex(self.default.findData(self.draft["defaultId"]))
        self.loading = False
        self.select(self.items.currentRow())

    def duplicate(self):
        row = self.items.currentRow()
        if row < 0:
            return
        item = deepcopy(self.draft["profiles"][row])
        item.update(id=uuid4().hex, name=(item["name"] or "未命名桌面")[:29] + " 副本")
        self.insert_profile(item)

    def add_placeholder(self):
        self.add()
        self.placeholder = deepcopy(self.draft["profiles"][0])

    def add(self):
        self.insert_profile(dict(id=uuid4().hex, name="", host="", port=3389, username="",
                                 domain="", audio=True, clipboard=False))

    def insert_profile(self, item):
        if self.items.count() >= 32:
            return
        self.draft["profiles"].append(item)
        self.append_item(item)
        self.items.setCurrentRow(self.items.count()-1)
        self.fields["name"].setFocus()
        self.add_button.setEnabled(self.items.count() < 32)

    def ask(self, title, description, action, callback):
        dialog = Prompt(self, title, description, action)
        self.confirm = dialog

        def accepted(_):
            dialog.accept()
            callback()

        dialog.submitted.connect(accepted)
        dialog.finished.connect(lambda: setattr(self, "confirm", None))
        dialog.finished.connect(dialog.deleteLater)
        dialog.open()

    def remove(self):
        row = self.items.currentRow()
        if row < 0:
            return
        item = self.draft["profiles"][row]
        text = f"删除「{item['name'] or '未命名桌面'}」？保存配置后生效。"
        if item["id"] == self.draft["defaultId"]:
            text += "同时清除默认桌面并关闭自动连接。"

        def drop():
            if item["id"] == self.draft["defaultId"]:
                self.default.setCurrentIndex(0)
            self.loading = True
            self.other_protocol.pop(item["id"], None)
            self.draft["profiles"].pop(row)
            self.items.takeItem(row)
            self.default.removeItem(row+1)
            self.loading = False
            self.items.setCurrentRow(min(row, self.items.count()-1))
            self.select(self.items.currentRow())
            self.add_button.setEnabled(True)

        self.ask("删除桌面", text, "删除", drop)

    def set_default(self, index):
        if self.loading:
            return
        self.draft["defaultId"] = self.default.currentData() or ""
        self.auto.setEnabled(index > 0)
        if index <= 0:
            self.auto.setChecked(False)

    def set_auto(self, on):
        if not self.loading:
            self.draft["autoConnect"] = on
            self.delay.setEnabled(on)

    def set_delay(self, index):
        if not self.loading:
            self.draft["delay"] = self.delay.itemData(index)

    def set_busy(self, busy, message):
        self.device_button.setEnabled(not busy)
        self.content.setEnabled(not busy)
        self.save_button.setEnabled(not busy and not self.conflict)
        self.reload.setEnabled(not busy)
        self.message.setText(message)

    def stale(self):
        self.conflict = True
        self.reload.show()
        self.set_busy(False, "配置已在其他位置更改，当前草稿已保留。请重新载入。")

    def ask_reload(self):
        self.ask("重新载入", "此操作会放弃本页所有未保存的更改。", "放弃并载入",
                 self.reloadRequested.emit)

    def save(self):
        if self.conflict:
            return
        draft = deepcopy(self.draft)
        if (("devicePolicy" in draft or "securityPolicy" in draft) and self.placeholder and not draft["defaultId"]
                and draft["profiles"] == [self.placeholder]):
            draft["profiles"].clear()
        try:
            check(draft)
        except ValueError as exc:
            self.message.setText(str(exc))
            return
        self.saveRequested.emit(draft)
