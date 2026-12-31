"""Native ThinOS remote desktop launcher. Run with python -I main.py --viewer-file PATH."""
from __future__ import annotations

import argparse
import os
import socket
from pathlib import Path
import sys
from time import monotonic

sys.path.insert(0, str(Path(__file__).resolve().parent))

from PySide6.QtCore import QEvent, QProcess, QTime, Qt, QTimer
import system_preferences as prefs
import protection
from power import Energy
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QStackedWidget, QVBoxLayout, QWidget

from config_api import ConfigAPI, endpoint, valid_token
from editor import Editor, Prompt
from home import Home
from network import Recovery, send_wake
from bluetooth import Reconnect
from device_policy import security, viewer_policy
from device import DevicePanel
from remote_control import RemoteControl
from redirection import TargetCheck, grants
from session_toolbar import SessionToolbar
from session_manager import SessionManager
from moonlight import MoonlightSession
from scrcpy import ScrcpySession
from scrcpy_devices import DeviceHub
from scrcpy_settings import PhoneDialog, preferences, save_connection
from visual import Brand, apply_style, background, button, icon, label, set_theme

IDLE_SECONDS = 120
ORIGIN = "http://127.0.0.1:8765"


class Launcher(QWidget):
    def __init__(self, viewer, origin, session_factory, windowed=False):
        super().__init__()
        self.setWindowTitle("ThinOS · 远程桌面")
        self.windowed = windowed
        self.safe_mode = os.environ.get("THINOS_SAFE_MODE") == "1"
        self.heartbeat_at = None
        self.disk_check = 0
        self.low_space = False
        if not windowed:
            self.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        self.setMinimumSize(960, 704)
        self.viewer = viewer
        self.api = ConfigAPI(origin, self)
        self.session_factory = session_factory
        self.sessions = SessionManager(self)
        self.session = session_factory(self)
        self.stream = MoonlightSession(self)
        self.active_session = self.session
        self.phones = DeviceHub(self)
        self.reconnect = Reconnect(self)
        self.recovery = Recovery(self)
        self.phone = ScrcpySession(self.phones, self)
        for handler in (self.session, self.stream, self.phone):
            self.bind_session(handler)
        self.data = None
        self.online = False
        self.busy = self.stopping = False
        self.admin = None
        self.editor = None
        self.unlock_box = self.password_box = None
        self.destination = None
        self.first = True
        self.countdown = None
        self.backdrop_key = None
        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(0, 0, 0, 0)
        self.root.setSpacing(0)
        menu = QFrame()
        menu.setObjectName("menuBar")
        header = QHBoxLayout(menu)
        header.setContentsMargins(22, 3, 16, 3)
        header.setSpacing(6)
        header.addWidget(Brand())
        header.addStretch()
        self.service = label("正在同步…", "muted")
        header.addWidget(self.service)
        header.addSpacing(15)
        self.setProperty("light", True)
        self.theme_button = button("深色模式", self.toggle_theme, glyph="moon")
        header.addWidget(self.theme_button)
        self.unlock_button = button("管理员", self.unlock, glyph="lock")
        header.addWidget(self.unlock_button)
        self.root.addWidget(menu)
        self.stack = QStackedWidget()
        self.home = Home()
        self.phones.changed.connect(self.show_phones)
        self.phones.connected.connect(save_connection)
        self.phones.arrived.connect(self.phone_arrived)
        self.phone_dialog = None
        self.home.phoneRequested.connect(self.open_phone)
        self.device_panel = None
        self.home.device_button.clicked.connect(self.open_device)
        self.home.device_button.setEnabled(False)
        self.stack.addWidget(self.home)
        self.root.addWidget(self.stack, 1)
        self.home.openRequested.connect(self.connect_profile)
        self.home.wakeRequested.connect(self.wake_profile)
        self.home.overviewRequested.connect(self.show_overview)
        self.home.adminRequested.connect(self.unlock)
        self.home.cancelRequested.connect(self.cancel)
        self.poll_timer = QTimer(self)
        self.poll_timer.timeout.connect(self.poll)
        self.poll_timer.start(3000)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(250)
        QApplication.instance().installEventFilter(self)
        self.apply_preferences()
        self.schedule = QTimer(self)
        self.schedule.timeout.connect(self.scheduled_theme)
        self.schedule.start(self.schedule_interval)
        self.poll()

    def bind_session(self, handler):
        handler.status.connect(self.session_status)
        handler.finished.connect(self.session_finished)
        if isinstance(handler, MoonlightSession):
            handler.streaming.connect(self.stream_changed)

    def stream_changed(self, profile_id):
        self.sessions.set_state(self.sender(), "串流中" if profile_id else "重连中")

    def available_session(self, first, factory):
        if first not in self.sessions.entries:
            return first
        handler = factory(self)
        self.bind_session(handler)
        return handler

    def show_phones(self):
        devices = () if self.phones.error else self.phones.devices.values()
        self.home.show_phones(self.phones.allowed, devices, preferences()["preferred"])

    def phone_arrived(self, serial):
        options = preferences()
        if (not self.safe_mode and not self.busy and self.phone not in self.sessions.entries
                and options["auto"] and options["preferred"] == serial and not self.device_panel
                and self.countdown is None and not QApplication.activeModalWidget()):
            self.open_phone(serial)

    def open_phone(self, serial):
        if (not self.phones.allowed or self.editor or self.unlock_box
                or self.password_box or not self.online):
            return
        if self.phone in self.sessions.entries:
            self.sessions.switch(self.phone)
            return
        if self.busy:
            self.sessions.home()
        if not serial:
            self.cancel_countdown()
            if not self.phone_dialog:
                dialog = self.phone_dialog = PhoneDialog(self.phones, self)
                dialog.page.requested.connect(self.open_phone)
                dialog.finished.connect(self.phone_closed)
                dialog.finished.connect(dialog.deleteLater)
            self.phone_dialog.open()
            self.phone_dialog.raise_()
            self.phone_dialog.activateWindow()
            return
        device = self.phones.devices.get(serial)
        if not device or device.state != "device" or self.phones.error:
            self.home.message("请确认手机已连接并授权调试")
            return
        self.cancel_countdown()
        if self.device_panel:
            self.device_panel.accept()
        self.active_session = self.phone
        options = preferences()
        self.sessions.add(self.phone, {"id": "@phone", "name": "iDroid" if options["idroid"] else "手机投屏"})
        self.begin_connection("正在启动 iDroid…" if options["idroid"] else "正在启动 Android 投屏…")
        self.phone.start(device, options)

    def phone_closed(self):
        if self.sender() is self.phone_dialog:
            self.phone_dialog = None

    def open_device(self):
        if self.phone_dialog:
            self.phone_dialog.reject()
        if self.device_panel:
            self.device_panel.raise_()
            self.device_panel.activateWindow()
            return
        if self.editor or self.data is None:
            return
        self.cancel_countdown()
        # Openbox raises a transient dialog's full-screen parent with it.
        panel = self.device_panel = DevicePanel(None if self.busy else self, policy=viewer_policy(self.data),
                                                reconnect=self.reconnect, recovery=self.recovery,
                                                profiles=self.data["profiles"])
        if self.busy:
            panel.setScreen(self.screen())

        panel.finished.connect(self.device_closed)
        panel.finished.connect(panel.deleteLater)
        panel.open()

    def device_closed(self):
        self.device_panel = None
        self.home.device_button.refresh()

    def update_policy(self):
        current = viewer_policy(self.data)
        allowed = current["security"]["scrcpy"]
        if not allowed:
            self.sessions.stop(self.phone)
        if not allowed and self.phone_dialog:
            self.phone_dialog.reject()
        self.phones.enable(allowed)
        self.reconnect.enable(current["bluetooth"])
        self.show_phones()
        if self.device_panel and self.device_panel.viewer_policy != current:
            self.device_panel.reject()
        status = self.home.device_button
        status.setEnabled(self.data is not None)
        status.allowed = current["audio"]
        status.sound = ""
        status.refresh()
        for bar in self.findChildren(SessionToolbar):
            bar.set_audio_allowed(current["audio"])
            bar.set_monitor_allowed(current["security"]["monitor"])

    def toggle_theme(self):
        light = not self.property("light")
        try:
            prefs.write(prefs.read() | {"theme": "light" if light else "dark"})
        except (OSError, ValueError):
            self.home.message("暂时无法保存外观设置")
        self.theme = "light" if light else "dark"
        self.show_theme(light)

    def apply_preferences(self):
        values = prefs.read()
        self.idle_seconds = values.get("lock", IDLE_SECONDS)
        if self.editor:
            self.deadline = monotonic() + self.idle_seconds
        self.home.configure_clock(values)
        self.theme = values.get("theme", "light")
        app = QApplication.instance()
        app.setProperty("accent", values.get("accent", "blue"))
        app.setProperty("contrast", values.get("contrast", False))
        app.setProperty("textSize", values.get("font", 15))
        self.dynamic_sky = values.get("dynamicSky", False)
        app.setProperty("wallpaper", self.sky() if self.dynamic_sky else values.get("wallpaper", "waves"))
        economy = values.get("economy", False)
        self.home.device_button.timer.setInterval(30000 if economy else 8000)
        self.schedule_interval = 60000 if economy else 15000
        if hasattr(self, "schedule"):
            self.schedule.setInterval(self.schedule_interval)
        app.setProperty("motion", values.get("motion", False))
        self.backdrop_key = None
        self.show_theme(self.daylight() if self.theme == "auto" else self.theme == "light")

    @staticmethod
    def daylight():
        return 7 <= QTime.currentTime().hour() < 19

    @staticmethod
    def sky():
        hour = QTime.currentTime().hour()
        if 6 <= hour < 10:
            return "ocean"
        return "waves" if 10 <= hour < 18 else "dusk"

    def scheduled_theme(self):
        app = QApplication.instance()
        if self.dynamic_sky and app.property("wallpaper") != self.sky():
            app.setProperty("wallpaper", self.sky())
            self.backdrop_key = None
            self.update()
        if self.theme == "auto" and self.property("light") != self.daylight():
            self.show_theme(self.daylight())

    def show_theme(self, light):
        self.setProperty("light", light)
        set_theme(QApplication.instance(), light)
        for bar in self.findChildren(SessionToolbar):
            bar.apply_theme(light)
        self.theme_button.setIcon(icon("moon" if light else "sun"))
        self.theme_button.setText("深色模式" if light else "浅色模式")
        self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        margin = max(38, int(self.width()*.061), (self.width()-1560)//2)
        self.stack.setContentsMargins(margin, min(26, self.height() // 48), margin, 16)

    def paintEvent(self, event):
        key = (self.size(), self.devicePixelRatioF(), self.editor is None, bool(self.property("light")))
        if key != self.backdrop_key:
            self.backdrop_key = key
            self.backdrop = background(*key)
        with QPainter(self) as painter:
            painter.drawPixmap(0, 0, self.backdrop)

    def eventFilter(self, obj, event):
        kind = event.type()
        if kind == QEvent.Show and isinstance(obj, SessionToolbar) and hasattr(obj, "slide"):
            obj.slide.setDuration(0 if QApplication.instance().property("motion") else 190)
        if kind in (QEvent.Type.KeyPress, QEvent.Type.MouseButtonPress, QEvent.Type.TouchBegin,
                    QEvent.Type.Wheel):
            self.first = False
            if self.countdown is not None:
                self.cancel_countdown()
            if self.editor:
                if monotonic() >= self.deadline:
                    self.lock("管理已超时，已锁定")
                    return True
                self.deadline = monotonic() + self.idle_seconds
        if kind == QEvent.Type.KeyPress and self.sessions.overview:
            return False
        if kind == QEvent.Type.KeyPress and not QApplication.activeModalWidget():
            if event.key() == Qt.Key.Key_Escape:
                self.cancel()
                return True
            if not self.editor and event.key() in (Qt.Key.Key_PageUp, Qt.Key.Key_PageDown):
                self.home.turn(-1 if event.key() == Qt.Key.Key_PageUp else 1)
                return True
        return super().eventFilter(obj, event)

    def closeEvent(self, event):
        if not self.windowed:
            event.ignore()
            return
        if self.device_panel:
            self.device_panel.reject()
        if self.editor and self.editor.device_panel:
            self.editor.device_panel.reject()
        if self.phone_dialog:
            self.phone_dialog.reject()
        self.phones.enable(False)
        self.reconnect.stop()
        self.recovery.stop()
        self.home.device_button.reader.kill()
        QApplication.instance().removeEventFilter(self)
        self.poll_timer.stop()
        self.timer.stop()
        self.api.cancel()
        self.api.logout(self.admin)
        self.admin = None
        self.sessions.stop_all()
        super().closeEvent(event)

    def admin_request(self, token, callback, config=None):
        # GET also accepts viewers. Check the role on this exact reply before
        # ConfigAPI's deferred deletion, including during admin polling.
        def checked(code, data, error):
            if not error:
                roles = [bytes(value) for key, value in reply.rawHeaderPairs()
                         if bytes(key).lower() == b"x-thinos-role"]
                if roles != [b"admin"]:
                    callback(403, None, "未确认管理员权限，请重新解锁。")
                    return
            callback(code, data, error)

        self.api.request(token, checked, config)
        reply = self.api.pending

    def poll(self):
        if self.api.pending is None:
            if self.admin:
                self.admin_request(self.admin, self.polled)
            else:
                self.api.request(self.viewer, self.polled)

    def polled(self, code, data, error):
        if error:
            self.online = False
            self.service.setText(error)
            self.cancel_countdown()
            if self.password_box:
                self.password_box.reject()
            if self.data is None:
                self.home.empty(error)
            if self.editor and code in (401, 403):
                self.lock(error)
            return
        self.sync(data)
        if self.first:
            self.first = False
            if self.safe_mode:
                self.home.message("安全模式 · 已暂停自动连接和硬件偏好恢复，请在系统保护中检查。")
            elif data["autoConnect"]:
                self.countdown = monotonic() + data["delay"]
                self.tick()

    def sync(self, data):
        self.online = True
        if monotonic() >= self.disk_check:
            self.disk_check = monotonic() + 60
            try:
                _, self.low_space = protection.disk_status()
            except OSError:
                self.low_space = False
        self.service.setText("存储空间不足" if self.low_space else "配置已同步")
        if data == self.data:
            return
        self.cancel_countdown()
        if self.password_box and self.destination not in data["profiles"]:
            self.password_box.reject()
            self.home.message("桌面配置已更改，请重新选择。")
        self.sessions.sync(data)
        self.data = data
        self.update_policy()
        if self.editor:
            self.editor.stale()
        else:
            self.home.configure(data)
            if not self.busy and not self.password_box:
                self.home.message()
            self.update()

    def tick(self):
        if self.editor:
            remaining = self.deadline - monotonic()
            if remaining <= 0:
                self.lock("管理已超时，已锁定")
                return
            self.editor.remaining.setText(f"闲置 {int(remaining)+1} 秒后自动锁定")
        elif self.countdown is not None:
            remaining = self.countdown - monotonic()
            profile = next(p for p in self.data["profiles"] if p["id"] == self.data["defaultId"])
            if remaining <= 0:
                self.cancel_countdown()
                self.connect_profile(profile)
            else:
                self.home.message(f"{int(remaining)+1} 秒后连接「{profile['name']}」    Esc 取消", "取消")

    def cancel_countdown(self):
        if self.countdown is not None:
            self.countdown = None
            self.home.message()

    def cancel(self):
        if self.editor:
            self.lock()
        elif self.busy and not self.stopping:
            self.stopping = True
            self.home.message("正在断开…")
            self.sessions.stop(self.active_session)
        else:
            self.cancel_countdown()

    def unlock(self):
        if self.busy or self.editor or self.password_box or self.unlock_box:
            return
        self.first = False
        self.cancel_countdown()
        box = Prompt(self, "管理员解锁", "解锁后可管理远程桌面和启动设置。", "解锁", "管理员密码", account=True)
        self.unlock_box = box

        def authenticate(secret):
            username = box.username.text().strip()
            if not username:
                box.fail("请输入管理员用户名")
                box.username.setFocus()
                return

            def verified(code, result, error):
                if self.unlock_box is not box:
                    return
                if error:
                    box.fail(error)
                    return
                box.accept()
                data = result["config"]
                self.sync(data)
                self.admin = result["session"]
                self.deadline = monotonic() + self.idle_seconds
                self.editor = Editor()
                self.editor.saveRequested.connect(self.save)
                self.editor.reloadRequested.connect(self.reload)
                self.editor.lockRequested.connect(self.lock)
                self.stack.addWidget(self.editor)
                self.stack.setCurrentWidget(self.editor)
                self.unlock_button.hide()
                self.editor.load(data)
                if not data["profiles"]:
                    self.editor.add_placeholder()
                self.tick()
                self.update()

            self.api.login(username, secret, verified)

        def dismissed(result):
            self.unlock_box = None
            if not result:
                self.api.cancel()
            box.deleteLater()

        box.submitted.connect(authenticate)
        box.finished.connect(dismissed)
        box.open()

    def reload(self):
        self.editor.set_busy(True, "正在重新载入…")

        def loaded(code, data, error):
            if code in (401, 403):
                self.lock(error)
            elif error:
                self.editor.set_busy(False, error)
            else:
                self.sync(data)
                self.editor.load(data)

        self.admin_request(self.admin, loaded)

    def save(self, draft):
        self.editor.set_busy(True, "正在保存…")

        def saved(code, data, error):
            if code in (401, 403):
                self.lock(error)
            elif code == 409:
                self.editor.stale()
            elif error:
                self.editor.set_busy(False, error)
            else:
                self.sync(data)
                self.editor.load(data)
                self.editor.message.setText("配置已保存。")

        self.admin_request(self.admin, saved, draft)

    def lock(self, message=""):
        self.api.logout(self.admin)
        self.admin = None
        self.api.cancel()
        editor, self.editor = self.editor, None
        if editor.redirect_panel:
            editor.redirect_panel.reject()
        if editor.stream_panel:
            editor.stream_panel.reject()
        if editor.device_panel:
            editor.device_panel.reject()
        if editor.confirm:
            editor.confirm.reject()
        self.stack.setCurrentWidget(self.home)
        self.stack.removeWidget(editor)
        editor.deleteLater()
        self.unlock_button.show()
        self.update_policy()
        self.home.configure(self.data)
        self.home.message(message)
        self.update()
        self.poll()

    def show_overview(self):
        self.cancel_countdown()
        self.sessions.popup(self.home.overview)

    def wake_profile(self, pid):
        self.cancel_countdown()
        target = prefs.read().get("wake", {}).get(pid)
        profile = next((p for p in self.data["profiles"] if p["id"] == pid), None)
        if not target or not profile or target["host"] != profile["host"]:
            self.home.message("唤醒地址已变更，请重新选择。")
            return
        try:
            send_wake(target["mac"])
        except (OSError, ValueError):
            self.home.message("发送失败，请检查本地网络和唤醒地址。")
        else:
            self.home.message(f"已向「{profile['name']}」发送唤醒包，请稍后连接。")

    def connect_profile(self, profile):
        if self.editor or self.password_box or self.unlock_box or self.device_panel:
            return
        self.cancel_countdown()
        existing = self.sessions.find(profile["id"])
        if existing:
            self.sessions.switch(existing)
            return
        if not self.online or not self.data or profile not in self.data["profiles"]:
            self.home.message("请等待配置同步后再连接。")
            return
        if self.busy:
            self.sessions.home()
        if "moonlight" in profile:
            stream = self.available_session(self.stream, MoonlightSession)
            self.active_session = stream
            self.sessions.add(stream, profile)
            self.begin_connection("正在连接 Sunshine 主机…")
            stream.start(profile)
            return
        request = grants(profile, security(self.data))
        conflict = self.sessions.device_conflict(request)
        if conflict:
            self.home.message(conflict)
            return
        self.destination = profile
        account = (profile["domain"] + "\\" if profile["domain"] else "") + profile["username"]
        box = Prompt(self, "连接远程桌面",
                     f"{profile['name']}\n{profile['host']}:{profile['port']}\n{account}",
                     "连接", "远程密码")
        self.password_box = box

        box.targets = TargetCheck(box, request)

        def start(secret):
            if not self.online or request != grants(profile, security(self.data)):
                box.reject()
                self.home.message("配置已更改，请重新选择桌面。")
                return
            box.accept()
            session = self.available_session(self.session, self.session_factory)
            self.active_session = session
            session.security = security(self.data)
            self.sessions.add(session, profile, request)
            self.begin_connection("正在连接…")
            try:
                session.start(dict(profile), secret)
            except (ValueError, RuntimeError, OSError):
                session.finished.emit("无法启动远程桌面，请检查配置和客户端。")

        def dismissed():
            self.password_box = None
            self.destination = None
            box.deleteLater()

        box.submitted.connect(start)
        box.finished.connect(dismissed)
        box.open()

    def begin_connection(self, message):
        if self.phone_dialog:
            if self.active_session is self.phone:
                self.phone_dialog.page.setEnabled(False)
                self.phone_dialog.footer.setEnabled(False)
            else:
                self.phone_dialog.reject()
        self.busy = True
        self.stopping = False
        self.home.message(message, "断开连接")
        self.unlock_button.setEnabled(False)

    def session_status(self, text):
        handler = self.sender()
        if handler is self.phone and self.phone.retry.isActive():
            self.sessions.set_state(handler, "重连中")
        if handler is not self.active_session:
            return
        if self.busy and not self.stopping:
            if self.phone_dialog and self.sender() is self.phone and self.phone.proc:
                self.phone_dialog.accept()
            self.home.message(text, "断开连接")

    def session_finished(self, text):
        handler = self.sender() or self.active_session
        self.sessions.remove(handler)
        if handler is not self.active_session or not self.busy:
            return
        if self.phone_dialog and handler is self.phone:
            self.phone_dialog.page.setEnabled(True)
            self.phone_dialog.footer.setEnabled(True)
            self.phone_dialog.page.detail.setText(text)
        if self.device_panel:
            self.device_panel.reject()
        self.busy = self.stopping = False
        self.home.set_busy(False)
        self.unlock_button.setEnabled(True)
        self.home.message(text or "连接已结束")


def main():
    parser = argparse.ArgumentParser(description="ThinOS 远程桌面")
    parser.add_argument("--viewer-file", type=Path, required=True)
    parser.add_argument("--windowed", action="store_true")
    parser.add_argument("--url", default=ORIGIN)
    args = parser.parse_args()
    try:
        endpoint(args.url)
        viewer = args.viewer_file.read_text(encoding="ascii").strip()
        if not valid_token(viewer):
            raise ValueError()
    except (OSError, ValueError):
        parser.error("请检查本机回环地址与只读令牌文件。")

    from session import Session
    if protection.options()["backup"]:
        protection.repair_on_start()
    app = QApplication([sys.argv[0]])
    apply_style(app)
    window = Launcher(viewer, args.url, Session, args.windowed)
    descriptor = os.environ.pop("THINOS_WATCH_FD", None)
    if descriptor is not None:
        channel = socket.socket(fileno=int(descriptor))
        channel.set_inheritable(False)
        channel.setblocking(False)

        def heartbeat():
            try:
                channel.send(b"1" if window.online else b"0")
                window.heartbeat_at = monotonic()
            except OSError:
                window.heartbeat_at = None

        window.pulse = QTimer(window)
        window.pulse.timeout.connect(heartbeat)
        window.pulse.start(2000)
        heartbeat()
    if not args.windowed and app.platformName() == "xcb" and not window.safe_mode:
        window.recovery.timer.start(5000)
        window.energy = Energy(window)
        window.restore = QProcess(window)
        window.restore.setProcessChannelMode(QProcess.ForwardedChannels)
        window.restore.start(sys.executable, ["-I", "-B", prefs.__file__])
    try:
        seat = args.viewer_file.with_name("seat.token").read_text(encoding="ascii").strip()
    except (OSError, UnicodeError):
        seat = ""
    if valid_token(seat):
        window.remote = RemoteControl(window, seat)
    if args.windowed:
        window.resize(1200, 800)
        window.show()
    else:
        window.showFullScreen()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
