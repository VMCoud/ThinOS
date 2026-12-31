from __future__ import annotations

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QMenu, QPushButton, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget,
)

from moonlight_host import HostProbe
from quick_panel import DeviceButton
import system_preferences as prefs
from visual import Card, Clock, EmptyArt, button, label


class Home(QWidget):
    openRequested = Signal(dict)
    phoneRequested = Signal(str)
    wakeRequested = Signal(str)
    overviewRequested = Signal()
    adminRequested = Signal()
    cancelRequested = Signal()

    def __init__(self):
        super().__init__()
        self.profiles = []
        self.streaming_id = ""
        self.sessions = {}
        self.default = ""
        self.cards = []
        self.page = 0
        self.columns = 3
        self.rows = 1
        self.busy = False
        self.selected_id = None
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(13)
        self.clock = Clock()
        root.addWidget(self.clock)
        row = QHBoxLayout()
        row.addWidget(label("远程桌面", "libraryTitle"))
        row.addStretch()
        self.overview = button("会话总览", self.overviewRequested.emit, glyph="desktop")
        self.overview.hide()
        row.addWidget(self.overview)
        self.wake_button = QPushButton("唤醒电脑")
        self.wake_button.setCursor(Qt.PointingHandCursor)
        self.wake_button.setMenu(QMenu(self.wake_button))
        self.wake_button.hide()
        row.addWidget(self.wake_button)
        self.phone_serial = ""
        self.phone_card = button("", lambda: self.phoneRequested.emit(self.phone_serial), "primary", "phone")
        self.phone_button = button("手机投屏", lambda: self.phoneRequested.emit(""), "phoneEntry", "phone")
        self.phone_button.setToolTip("打开手机投屏窗口 · USB、网络 ADB 或无线调试")
        for item in (self.phone_card, self.phone_button):
            item.hide()
            row.addWidget(item)
        self.prev = button("", lambda: self.turn(-1), glyph="prev")
        self.next = button("", lambda: self.turn(1), glyph="next")
        for pager, title in ((self.prev, "上一页"), (self.next, "下一页")):
            pager.setObjectName("pager")
            pager.setFixedSize(34, 34)
            pager.setAccessibleName(title)
            pager.setToolTip(title)
        self.indicator = label("", "pageCount")
        row.addWidget(self.prev)
        row.addWidget(self.indicator)
        row.addWidget(self.next)
        root.addLayout(row)
        self.stack = QStackedWidget()
        self.gallery = QWidget()
        self.grid = QGridLayout(self.gallery)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(15)
        self.stack.addWidget(self.gallery)
        panel = QFrame()
        panel.setObjectName("panel")
        empty = QHBoxLayout(panel)
        empty.setSpacing(26)
        empty.addStretch()
        empty.addWidget(EmptyArt())
        info = QVBoxLayout()
        info.setSpacing(10)
        info.addStretch()
        self.empty_title = label("正在读取配置…", "title")
        self.empty_detail = label("", "muted")
        info.addWidget(self.empty_title)
        info.addWidget(self.empty_detail)
        self.create = button("添加桌面", self.adminRequested.emit, "primary", "add")
        self.create.hide()
        info.addSpacing(7)
        info.addWidget(self.create, 0, Qt.AlignmentFlag.AlignLeft)
        info.addStretch()
        empty.addLayout(info)
        empty.addStretch()
        self.stack.addWidget(panel)
        self.stack.setCurrentIndex(1)
        root.addWidget(self.stack, 1)
        shelf = QFrame()
        shelf.setObjectName("homeShelf")
        footer = QHBoxLayout(shelf)
        footer.setContentsMargins(16, 3, 6, 3)
        footer.setSpacing(12)
        self.note = label("", "muted")
        self.note.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.note.setWordWrap(True)
        footer.addWidget(self.note, 1)
        self.manage_hint = label("管理员可拖动排序、复制桌面和设置设备", "muted")
        self.manage_hint.hide()
        footer.addWidget(self.manage_hint)
        self.action = button("取消", self.cancelRequested.emit)
        self.action.hide()
        footer.addWidget(self.action)
        self.device_button = DeviceButton()
        footer.addWidget(self.device_button)
        self.note.setFixedHeight(42)
        root.addWidget(shelf)

    def show_phones(self, allowed, devices, preferred):
        self.phone_button.setVisible(allowed)
        online = [d for d in devices if d.state == "device"]
        selected = next((d for d in online if d.serial == preferred), online[0] if online else None)
        self.phone_serial = selected.serial if selected else ""
        self.phone_card.setVisible(allowed and bool(selected))
        if selected:
            title = self.phone_card.fontMetrics().elidedText(selected.name, Qt.ElideRight, 130)
            self.phone_card.setText(f"{title} · {selected.transport} 投屏")
            self.phone_card.setToolTip(f"{selected.name} · {selected.transport}")
        self.phone_button.setText(f"手机投屏 ({len(online)})" if online else "手机投屏")
        if "@phone" in self.sessions:
            self.phone_button.setText("返回投屏")
            self.phone_card.hide()

    def message(self, text="", action=""):
        self.note.setText(text or ("方向键  选择桌面        Enter  连接        Esc  取消" if self.cards else ""))
        self.manage_hint.setVisible(bool(self.cards) and not text and not action)
        self.action.setText(action)
        self.action.setVisible(bool(action))

    def empty(self, error=""):
        self.empty_title.setText("暂时无法读取桌面" if error else "还没有远程桌面")
        self.empty_detail.setText(error + "，正在重试。" if error else "管理员解锁后可添加 RDP 桌面或 Moonlight 串流。")
        self.create.setVisible(not error)

    def configure(self, data):
        menu = self.wake_button.menu()
        menu.clear()
        addresses = prefs.read().get("wake", {})
        for profile in data["profiles"]:
            pid = profile["id"]
            if addresses.get(pid, {}).get("host") == profile["host"]:
                title = f"{profile['name']} · {profile['host']}".replace("&", "&&")
                action = menu.addAction(title)
                action.triggered.connect(lambda checked=False, key=pid: self.wakeRequested.emit(key))
        self.wake_button.setVisible(not menu.isEmpty())
        if self.cards and self.profiles == data["profiles"] and self.default == data["defaultId"]:
            return
        self.profiles = data["profiles"]
        self.default = data["defaultId"]
        self.empty()
        self.stack.setCurrentIndex(0 if self.profiles else 1)
        ids = {profile["id"] for profile in self.profiles}
        self.reflow(self.selected_id if self.selected_id in ids else self.default, force=True)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.reflow()

    @property
    def capacity(self):
        return self.columns * self.rows

    def configure_clock(self, prefs):
        self.clock.setProperty("seconds", prefs.get("seconds", False))
        self.clock.setProperty("twelve", prefs.get("twelve", False))
        self.clock.setVisible(prefs.get("clock", True))
        self.clock.tick()

    def reflow(self, target=None, force=False):
        columns = min(max(1, len(self.profiles)), 4 if self.width() >= 1260 else 3)
        rows = 2 if len(self.profiles) > columns else 1
        height = self.height()
        self.clock.setFixedHeight(max(140, round(height * (.34 if rows == 2 else .48))))
        if not force and (columns, rows) == (self.columns, self.rows):
            return
        start = self.page*self.capacity
        self.rows, self.columns = rows, columns
        if not force:
            target = self.selected_id
        pos = next((n for n, item in enumerate(self.profiles) if item["id"] == target), start)
        if pos >= len(self.profiles):
            pos = 0
        self.page = pos // self.capacity
        self.render(pos % self.capacity)

    def render(self, focus_index):
        for card in self.cards:
            if card.probe:
                card.probe.stop()
            self.grid.removeWidget(card)
            card.hide()
            card.deleteLater()
        self.cards.clear()
        start = self.page*self.capacity
        pages = (len(self.profiles)+self.capacity-1)//self.capacity
        for widget in (self.prev, self.next, self.indicator):
            widget.setVisible(pages > 1)
        self.prev.setEnabled(self.page > 0 and not self.busy)
        self.next.setEnabled(self.page+1 < pages and not self.busy)
        self.indicator.setText(f"  {self.page+1} / {pages}  ")
        for i in range(4):
            self.grid.setColumnStretch(i, int(i < self.columns))
        for i in range(2):
            self.grid.setRowStretch(i, int(i < self.rows))
        for i, profile in enumerate(self.profiles[start:start+self.capacity]):
            card = Card(profile, profile["id"] == self.default)
            card.session_state = self.sessions.get(profile["id"], "")
            if "moonlight" in profile:
                card.probe = HostProbe(card, profile["host"])
                card.probe.changed.connect(card.set_status)
                card.streaming = profile["id"] == self.streaming_id
            card.installEventFilter(self)
            card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
            card.clicked.connect(lambda checked=False, p=profile: self.openRequested.emit(p))
            card.moveRequested.connect(lambda dx, dy, index=i: self.move_card(index, dx, dy))
            self.grid.addWidget(card, i//self.columns, i%self.columns)
            self.cards.append(card)
            card.show()
        if self.cards:
            selected = self.cards[min(focus_index, len(self.cards)-1)]
            self.selected_id = selected.profile["id"]
            if not self.busy:
                selected.setFocus()
        else:
            self.selected_id = None

    def eventFilter(self, obj, event):
        if not self.busy and event.type() == QEvent.Type.FocusIn and obj in self.cards:
            self.selected_id = obj.profile["id"]
        return super().eventFilter(obj, event)

    def selected_slot(self):
        return next((i for i, card in enumerate(self.cards)
                     if card.profile["id"] == self.selected_id), 0)

    def set_sessions(self, states):
        self.sessions = states
        self.overview.setVisible(bool(states))
        for card in self.cards:
            card.session_state = states.get(card.profile["id"], "")
            card.update()

    def set_streaming(self, profile_id):
        self.streaming_id = profile_id
        for card in self.cards:
            if card.probe:
                card.streaming = card.profile["id"] == profile_id
                card.update()

    def set_busy(self, busy):
        self.busy = busy
        self.wake_button.setEnabled(not busy)
        self.phone_card.setEnabled(not busy)
        self.phone_button.setEnabled(not busy)
        self.gallery.setEnabled(not busy)
        self.prev.setEnabled(not busy and self.page > 0)
        self.next.setEnabled(not busy and (self.page+1)*self.capacity < len(self.profiles))
        if busy:
            self.action.setFocus()
        elif self.cards:
            self.cards[self.selected_slot()].setFocus()

    def turn(self, delta):
        page = self.page + delta
        if not self.busy and 0 <= page*self.capacity < len(self.profiles):
            self.page = page
            self.render(self.selected_slot())

    def move_card(self, index, dx, dy):
        pos = self.page*self.capacity + index + dx + dy*self.columns
        if not 0 <= pos < len(self.profiles):
            return
        page, offset = divmod(pos, self.capacity)
        if page != self.page:
            self.page = page
            self.render(offset)
        else:
            self.cards[offset].setFocus(Qt.FocusReason.TabFocusReason)
