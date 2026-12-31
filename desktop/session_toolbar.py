"""Non-activating X11 controls for the external fullscreen client."""

import os
import re
from string import Template

from PySide6.QtCore import (QEasingCurve, QPoint, QProcess, QProcessEnvironment,
                            QPropertyAnimation, QRectF, QSize, QTimer, Qt, Signal)
from PySide6.QtGui import QColor, QCursor, QLinearGradient, QPainter, QPainterPath, QRegion
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel,
                               QPushButton, QVBoxLayout, QWidget)

from device_policy import permissions, security
from visual import colors, label, session_icon
from peripherals import serial_ports
from redirection import usb_argument
from usb import mapped_drives


def serial_summary(mappings, ports):
    rows = [mapping.split("=") for mapping in mappings]
    rows.sort(key=lambda row: (row[1] not in ports, int(row[0][3:])))
    lines = [f"{port}  {ports.get(device, '未连接 · 等待插入')}" for port, device in rows[:4]]
    if len(rows) > 4:
        online = sum(device in ports for _, device in rows)
        lines.append(f"共 {len(rows)} 个串口 · 已连接 {online} 个")
    return lines


def make_toolbar(owner, endpoint, mode):
    app = QApplication.instance()
    if not isinstance(app, QApplication) or app.platformName() != "xcb":
        return None
    return SessionToolbar(owner if isinstance(owner, QWidget) else None, endpoint, mode)


def volume_command(action):
    if os.access("/usr/bin/wpctl", os.X_OK):
        sink = "@DEFAULT_AUDIO_SINK@"
        args = (["set-mute", sink, "toggle"] if action == "mute" else
                ["set-volume", "-l", "1.0", sink, "5%+" if action == "up" else "5%-"])
        return "/usr/bin/wpctl", args
    if os.access("/usr/bin/pactl", os.X_OK):
        sink = "@DEFAULT_SINK@"
        args = (["set-sink-mute", sink, "toggle"] if action == "mute" else
                ["set-sink-volume", sink, "+5%" if action == "up" else "-5%"])
        return "/usr/bin/pactl", args
    return None


def volume_level(text):
    match = re.search(r"Volume:\s+(\d+(?:\.\d+)?)", text)
    if match:
        return round(float(match[1]) * 100)
    match = re.search(r"(\d+)%", text)
    return int(match[1]) if match else None


BAR_STYLE = Template("""
#sessionBar QLabel { color: $ink; font-size: 13px; background: transparent; }
#sessionBar QLabel#stats { background: $panel; padding: 8px 12px; border: 1px solid $rule; border-radius: 10px; }
#sessionBar QLabel#connectionDetail { background: $field; padding: 10px 12px; border-radius: 11px; }
#sessionBar QLabel#protocol { font-size: 14px; font-weight: 600; }
#sessionBar QLabel#summary { color: $muted; font-size: 12px; }
#sessionBar QLabel#onlineDot { background: $success; border-radius: 4px; }
#sessionBar QLabel#separator { background: $border; }
#sessionBar QFrame#soundGroup {
    background: $base; border: 1px solid $rule; border-radius: 18px;
}
#sessionBar QLabel#level { color: $accent; font-size: 13px; font-weight: 600; }
#sessionBar QPushButton {
    color: $ink; background: transparent; padding: 0; min-height: 34px;
    border: none; border-radius: 17px; font-size: 14px;
}
#sessionBar QPushButton:hover { background: $hover; }
#sessionBar #soundGroup QPushButton:hover { background: $panel; }
#sessionBar QPushButton:pressed, #sessionBar #soundGroup QPushButton:pressed { background: $pressed; }
#sessionBar QPushButton:disabled { background: transparent; }
#sessionBar QPushButton#disconnect { background: $danger_bg; }
#sessionBar QPushButton#disconnect:hover { background: $danger_hover; }
#sessionBar QPushButton#disconnect:pressed { background: $danger_pressed; }
#sessionBar QPushButton#cancel { background: $control; }
#sessionBar QPushButton#cancel:hover { background: $hover; }
#sessionBar QPushButton#confirm { background: $selected; color: white; font-weight: 600; }
#sessionBar QPushButton#confirm:hover { background: $primary_hover; }
#sessionBar QPushButton#confirm:pressed { background: $primary_down; }
#sessionBar QToolTip { background: $panel; color: $ink; border: 1px solid $border; }
""")


class SessionToolbar(QFrame):
    leave = Signal(bool)
    androidKey = Signal(int)

    def __init__(self, owner, endpoint, mode=""):
        flags = (Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint |
                 Qt.X11BypassWindowManagerHint | Qt.WindowDoesNotAcceptFocus)
        super().__init__(owner, flags)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_QuitOnClose, False)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setObjectName("sessionBar")
        self.light = owner is None or owner.property("light") is not False
        self.monitor_allowed = security(getattr(owner, "data", {}))["monitor"]
        self.stats = ""
        self.overlay = None
        self.showing_info = False
        self.foreground = True
        self.manager = getattr(owner, "sessions", None)
        self.slide = QPropertyAnimation(self, b"pos", self)
        self.slide.setDuration(190)
        self.slide.setEasingCurve(QEasingCurve.OutCubic)

        self.strip = QWidget(self)
        self.strip.setFixedHeight(56)
        row = QHBoxLayout(self.strip)
        row.setContentsMargins(16, 0, 11, 0)
        row.setSpacing(5)
        logo = QLabel()
        logo.setPixmap(session_icon("brand").pixmap(30, 30))
        logo.setAccessibleName("ThinOS")
        row.addWidget(logo)
        row.addSpacing(3)
        stream = mode == "Moonlight"
        android = mode == "Scrcpy"
        title = "投屏" if android else "串流协议" if stream else "性能模式"
        self.raw_details = f"{title}  {mode}\n{endpoint}" if mode else endpoint
        status = QVBoxLayout()
        status.setSpacing(0)
        heading = QHBoxLayout()
        heading.setSpacing(6)
        dot = label("", "onlineDot")
        dot.setFixedSize(8, 8)
        heading.addWidget(dot)
        heading.addWidget(label("Android" if android else "Moonlight" if stream else "FreeRDP", "protocol"))
        heading.addStretch()
        status.addLayout(heading)
        self.summary = label("等待统计" if stream and self.monitor_allowed else mode or "远程桌面", "summary")
        self.summary.setFixedWidth(114)
        status.addWidget(self.summary)
        row.addLayout(status)
        row.setAlignment(status, Qt.AlignVCenter)

        def control(title, glyph, callback):
            item = QPushButton()
            item.setProperty("glyph", glyph)
            item.setIconSize(QSize(21, 21))
            item.setFixedSize(34, 34)
            item.setFocusPolicy(Qt.NoFocus)
            item.setCursor(Qt.PointingHandCursor)
            item.setToolTip(title)
            item.setAccessibleName(title)
            item.clicked.connect(callback)
            return item

        if android and owner is not None and owner.phone.options["control"]:
            for caption, glyph, key in (("返回", "back", 4), ("手机主页", "home", 3),
                                        ("最近任务", "recent", 187), ("手机休眠", "sleep", 223),
                                        ("唤醒手机", "wake", 224), ("降低手机音量", "minus", 25),
                                        ("提高手机音量", "plus", 24)):
                row.addWidget(control(caption, glyph, lambda _, k=key: self.androidKey.emit(k)))

        group = QFrame()
        group.setObjectName("soundGroup")
        group.setFixedHeight(38)
        sound = QHBoxLayout(group)
        sound.setSpacing(0)
        sound.setContentsMargins(1, 0, 1, 0)
        self.volume = [
            control("降低本机音量", "minus", lambda: self._adjust("down")),
            control("切换静音", "sound", lambda: self._adjust("mute")),
            control("提高本机音量", "plus", lambda: self._adjust("up")),
        ]
        self.level = label("—", "level")
        self.level.setAlignment(Qt.AlignCenter)
        self.level.setFixedWidth(43)
        sound.addWidget(self.volume[0])
        sound.addWidget(self.volume[1])
        sound.addWidget(self.level)
        sound.addWidget(self.volume[2])
        self.sound_group = group
        self.audio_allowed = True
        row.addWidget(group)
        if hasattr(owner, "open_device"):
            row.addWidget(control("设备设置", "settings", owner.open_device))
            self.set_audio_allowed(permissions(owner.data)["audio"])
        row.addSpacing(5)
        self.info = control("连接信息", "info", self._toggle_info)
        self.home = control("返回主页", "home", self._confirm_home)
        self.disconnect = control("断开连接", "power", lambda: self.leave.emit(False))
        self.disconnect.setObjectName("disconnect")
        row.addWidget(self.info)
        if self.manager:
            self.switcher = control("会话总览", "switch", lambda: self.manager.popup(self.switcher))
            self.switcher.setToolTip(("会话总览  " + self.manager.shortcut_label()).strip())
            row.addWidget(self.switcher)
        row.addWidget(self.home)
        divider = label("", "separator")
        divider.setFixedSize(1, 22)
        row.addSpacing(2)
        row.addWidget(divider)
        row.addSpacing(2)
        row.addWidget(self.disconnect)

        self.panel = QWidget(self)
        panel = QVBoxLayout(self.panel)
        panel.setContentsMargins(20, 14, 20, 14)
        self.detail = label("", "connectionDetail")
        self.detail.setTextFormat(Qt.PlainText)
        self.detail.setWordWrap(True)
        panel.addWidget(self.detail)
        actions = QHBoxLayout()
        self.cancel = QPushButton("取消")
        self.confirm = QPushButton("确认断开并返回主页")
        for item, name, callback in ((self.cancel, "cancel", self._close_panel),
                                     (self.confirm, "confirm", lambda: self.leave.emit(True))):
            item.setObjectName(name)
            item.setFixedHeight(34)
            item.setFocusPolicy(Qt.NoFocus)
            item.setCursor(Qt.PointingHandCursor)
            item.clicked.connect(callback)
            actions.addWidget(item, 1 if item is self.cancel else 2)
        panel.addLayout(actions)
        self.apply_theme(self.light)
        self.ensurePolished()
        self.strip.move(0, 8)
        self.panel.move(0, 70)
        self.device_timer = QTimer(self)
        self.device_timer.timeout.connect(self.device_info)
        self.request = {}
        self._size_controls()

        self.reader = QProcess(self)
        self.reader.setStandardErrorFile(QProcess.nullDevice())
        self.reader.finished.connect(self._read_volume)
        self.read_timeout = QTimer(self)
        self.read_timeout.setSingleShot(True)
        self.read_timeout.timeout.connect(self.reader.kill)
        self.reader.errorOccurred.connect(self._read_error)
        self.refresh = QTimer(self)
        self.refresh.timeout.connect(self._refresh_volume)
        self.mixer = QProcess(self)
        self.mixer.setStandardOutputFile(QProcess.nullDevice())
        self.mixer.setStandardErrorFile(QProcess.nullDevice())
        self.mixer.finished.connect(self._volume_done)
        self.mixer.errorOccurred.connect(self._volume_error)
        self.timeout = QTimer(self)
        self.timeout.setSingleShot(True)
        self.timeout.timeout.connect(self.mixer.kill)

        # FreeRDP owns the desktop, so a hidden widget cannot use enterEvent.
        self.poll = QTimer(self)
        self.poll.timeout.connect(self._track)
        self.dismiss = QTimer(self)
        self.dismiss.setSingleShot(True)
        self.dismiss.timeout.connect(self._collapse)
        self.poll.start(100)

    def device_info(self):
        request = self.request
        lines = [self.details]
        if self.stats:
            lines.append(self.stats)
        for channel, key, title, default in (("printer", "queue", "打印", "全部队列"),
                                              ("microphone", "source", "录音", "系统默认"),
                                              ("camera", "cameraId", "摄像头", "自动"),
                                              ("usb", "usb", "USB", ""),
                                              ("sink", "sink", "输出", "")):
            if request.get(channel):
                name = request.get(key) or default
                short = self.detail.fontMetrics().elidedText(name, Qt.ElideMiddle, self.detail.width() - 90)
                lines.append(f"{title}  {short}")
        changed = False
        if request.get("serial"):
            lines.extend(serial_summary(request["serial"], serial_ports()))
        if request.get("drive"):
            drives = [a for a in self.device_args if a.startswith("/drive:")]
            lines.append(f"USB 存储  {len(drives)} 个卷")
            changed = drives != mapped_drives()
        if request.get("usb") or request.get("camera"):
            try:
                changed |= usb_argument(request) not in self.device_args
            except ValueError:
                changed = True
        if changed:
            lines.append("外设已变化，请断开后重新连接")
        self.detail.setText("\n".join(lines))
        self._fit()

    def bind_session(self, handler):
        self.request = getattr(handler, "redirect_request", {})
        self.device_args = getattr(handler, "device_args", [])
        if self.manager:
            owner = self.manager.owner
            self.set_foreground(owner.busy and handler is owner.active_session)

    def set_foreground(self, active):
        self.foreground = active
        if active:
            self.poll.start(100)
        else:
            self.poll.stop()
            self.dismiss.stop()
            self._collapse()
            if self.overlay:
                self.overlay.hide()

    def apply_theme(self, light):
        self.light = light
        self.theme = colors(light)
        self.setStyleSheet(BAR_STYLE.substitute(self.theme))
        for item in self.findChildren(QPushButton):
            glyph = item.property("glyph")
            if glyph:
                item.setIcon(session_icon(glyph, light))
        self.update()

    def _size_controls(self):
        self.strip.setFixedWidth(self.strip.sizeHint().width())
        self.panel.setFixedWidth(self.strip.width())
        self.detail.setFixedWidth(self.strip.width() - 40)
        metrics = self.detail.fontMetrics()

        def wrap_name(match):
            word = match.group()
            if metrics.horizontalAdvance(word) <= self.detail.contentsRect().width():
                return word
            return "\u200b".join(word)

        self.details = re.sub(r"\S+", wrap_name, self.raw_details)
        self._close_panel()

    def _fit(self):
        bottom = self.strip.geometry().bottom() + 1
        if not self.panel.isHidden():
            if not self.detail.isHidden():
                self.detail.setFixedHeight(self.detail.heightForWidth(self.detail.width()))
            self.panel.setFixedHeight(self.panel.layout().sizeHint().height())
            bottom = self.panel.geometry().bottom() + 1
        self.setFixedSize(self.strip.width(), bottom)
        # Openbox can run without a compositor. Clip both paint and input to the two surfaces.
        shape = QPainterPath()
        shape.addRoundedRect(QRectF(self.strip.geometry()), 28, 28)
        if not self.panel.isHidden():
            shape.addRoundedRect(QRectF(self.panel.geometry()), 19, 19)
        self.setMask(QRegion(shape.toFillPolygon().toPolygon()))

    def paintEvent(self, event):
        with QPainter(self) as p:
            # X11 without a compositor displays unpainted mask pixels as black.
            p.setClipRegion(self.mask())
            p.fillRect(self.rect(), QColor(self.theme["border"]))
            p.setRenderHint(QPainter.Antialiasing)
            for surface, radius in ((self.strip, 28), (self.panel, 19)):
                if surface.isHidden():
                    continue
                rect = QRectF(surface.geometry()).adjusted(.5, .5, -.5, -.5)
                fill = QLinearGradient(rect.topLeft(), rect.bottomLeft())
                fill.setColorAt(0, QColor(self.theme["panel"]))
                fill.setColorAt(1, QColor(self.theme["sidebar"]))
                p.setBrush(fill)
                p.setPen(QColor(self.theme["border"]))
                p.drawRoundedRect(rect, radius, radius)
                p.setBrush(Qt.NoBrush)
                p.setPen(QColor(self.theme["panel"]))
                p.drawRoundedRect(rect.adjusted(1, 1, -1, -1), radius-1, radius-1)

    def set_monitor_allowed(self, enabled):
        self.monitor_allowed = enabled
        if not enabled and self.stats:
            self.stats = ""
            self.summary.setText("Moonlight")
            self.summary.setToolTip("")
            if self.overlay:
                self.overlay.hide()
            if self.showing_info:
                self.detail.setText(self.details)
                self._fit()

    def show_stats(self, fps, rtt, decoder, visible, micros=None, replaced=0, kbps=0):
        if not self.monitor_allowed:
            return
        delay = "—" if rtt < 0 else f"{rtt} ms"
        self.stats = f"{fps} FPS    RTT {delay}    {decoder}"
        if micros is not None:
            duration = "—" if micros < 0 else f"{micros / 1000:.2f} ms"
            self.stats += f"\n解码 {duration}    视频 {kbps / 1000:.2f} Mbps    替换 {replaced} 帧"
        summary = f"{fps} FPS  ·  {delay}"
        self.summary.ensurePolished()
        width = self.summary.contentsRect().width()
        visible_text = self.summary.fontMetrics().elidedText(summary, Qt.ElideRight, width)
        self.summary.setText(visible_text)
        self.summary.setToolTip(summary if visible_text != summary else decoder)
        if self.showing_info:
            self.detail.setText(self.details + "\n" + self.stats)
            self._fit()
        if not visible or not self.foreground:
            if self.overlay:
                self.overlay.hide()
            return
        if self.overlay is None:
            self.overlay = QLabel(self, self.windowFlags() | Qt.WindowTransparentForInput)
            self.overlay.setAttribute(Qt.WA_ShowWithoutActivating)
            self.overlay.setObjectName("stats")
        self.overlay.setText(self.stats)
        self.overlay.adjustSize()
        self.overlay.move(self.screen().geometry().topLeft())
        self.overlay.show()
        self.overlay.raise_()

    def _track(self):
        if self.manager and QApplication.activePopupWidget():
            self.dismiss.stop()
            return
        pos = QCursor.pos()
        screen = QApplication.screenAt(pos)
        if screen:
            self._follow(pos, screen.geometry())
        elif self.isVisible() and not self.dismiss.isActive():
            self.dismiss.start(700)

    def _follow(self, pos, rect):
        center = rect.center().x()
        if abs(pos.x() - center) <= 95 and 0 <= pos.y() - rect.top() < 5:
            self.dismiss.stop()
            target = QPoint(center - self.width() // 2, rect.top())
            if not self.isVisible():
                self.move(target)
                self.show()
                if QApplication.platformName() == "xcb":
                    self.slide.setStartValue(target - QPoint(0, 8))
                    self.slide.setEndValue(target)
                    self.slide.start()
                self._refresh_volume()
                self.refresh.start(2000)
                self.raise_()
            elif self.slide.state() == QPropertyAnimation.Stopped and self.pos() != target:
                self.move(target)
        elif self.isVisible():
            if self.geometry().contains(pos):
                self.dismiss.stop()
            elif not self.dismiss.isActive():
                self.dismiss.start(700)

    def _collapse(self):
        self.slide.stop()
        self.refresh.stop()
        self.hide()
        self._close_panel()

    def _close_panel(self):
        self.device_timer.stop()
        self.showing_info = False
        self._show_result = False
        self.panel.hide()
        self.confirm.hide()
        self.cancel.hide()
        self.detail.hide()
        self._fit()

    def _toggle_info(self):
        if self.showing_info:
            self._close_panel()
        else:
            self._message((self.details + "\n" + self.stats).rstrip())
            self.showing_info = True
            if self.request:
                self.device_info()
                if self.request.keys() & {"drive", "camera", "usb", "serial"}:
                    self.device_timer.start(2000)

    def _message(self, text):
        self._close_panel()
        self.detail.setText(text)
        self.detail.show()
        self.panel.show()
        self._fit()

    def _confirm_home(self):
        if self.manager:
            self.manager.home()
            return
        self._close_panel()
        self.confirm.show()
        self.cancel.show()
        self.panel.show()
        self._fit()

    def set_audio_allowed(self, allowed):
        if self.audio_allowed == allowed:
            return
        self.audio_allowed = allowed
        self.sound_group.setVisible(allowed)
        if hasattr(self, "panel"):
            self._size_controls()
        if not allowed and hasattr(self, "mixer"):
            self.mixer.kill()
            self.reader.kill()

    def _refresh_volume(self):
        if not self.audio_allowed:
            return
        if self.reader.state() != QProcess.NotRunning or self.mixer.state() != QProcess.NotRunning:
            return
        if os.access("/usr/bin/wpctl", os.X_OK):
            self._query("/usr/bin/wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@")
        elif os.access("/usr/bin/pactl", os.X_OK):
            self._query("/usr/bin/pactl", "get-sink-volume", "@DEFAULT_SINK@")

    def _query(self, program, action, sink):
        env = QProcessEnvironment.systemEnvironment()
        env.insert("LC_ALL", "C")
        self.reader.setProcessEnvironment(env)
        self.read_timeout.start(1500)
        self.reader.start(program, [action, sink])

    def _read_error(self, error):
        self.read_timeout.stop()
        self.level.setText("—")

    def _read_volume(self, code, status):
        self.read_timeout.stop()
        text = bytes(self.reader.readAllStandardOutput()).decode("utf-8", "replace")
        if not self.isVisible():
            return
        if code or status != QProcess.NormalExit:
            self.level.setText("—")
            return
        action = self.reader.arguments()[0]
        if action != "get-sink-mute":
            amount = volume_level(text)
            self.level.setText("—" if amount is None else f"{amount}%")
        if action == "get-sink-volume":
            self._query("/usr/bin/pactl", "get-sink-mute", "@DEFAULT_SINK@")
            return
        muted = "[MUTED]" in text or "Mute: yes" in text
        glyph = "muted" if muted else "sound"
        self.volume[1].setProperty("glyph", glyph)
        self.volume[1].setIcon(session_icon(glyph, self.light))
        title = "取消静音" if muted else "静音"
        self.volume[1].setToolTip(title)
        self.volume[1].setAccessibleName(title)

    def _adjust(self, action):
        if not self.audio_allowed:
            return
        command = volume_command(action)
        if not command:
            self._message("本机缺少音量工具，请安装 wpctl 或 pactl。")
            return
        if self.mixer.state() != QProcess.NotRunning:
            return
        for item in self.volume:
            item.setEnabled(False)
        self._show_result = True
        self.timeout.start(2500)
        self.mixer.start(*command)

    def _volume_error(self, error):
        if error == QProcess.FailedToStart:
            self._volume_done(-1, QProcess.CrashExit)

    def _volume_done(self, code, status):
        self.timeout.stop()
        for item in self.volume:
            item.setEnabled(True)
        if not self.isVisible():
            return
        if code or status != QProcess.NormalExit:
            if self._show_result:
                self._message("音量调整失败，请检查本机音频服务和输出设备。")
            return
        if self._show_result and self.detail.isVisible() and not self.showing_info:
            self._close_panel()
        self._show_result = False
        self._refresh_volume()

    def shutdown(self):
        self.device_timer.stop()
        if self.overlay:
            self.overlay.close()
        self.poll.stop()
        self.refresh.stop()
        self.slide.stop()
        self.read_timeout.stop()
        if self.reader.state() != QProcess.NotRunning:
            self.reader.kill()
        self.dismiss.stop()
        self.timeout.stop()
        self.hide()
        if self.mixer.state() != QProcess.NotRunning:
            self.mixer.kill()
        self.deleteLater()
