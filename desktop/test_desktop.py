"""python -I -B test_desktop.py -v. No RDP client, no real credentials or config."""
import copy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
import threading
import time
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent))
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QFontDatabase
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit

from config_api import check, endpoint
from main import Launcher
from visual import apply_style


def fixture(n=3, auto=False, delay=5):
    names = ["办公电脑", "设计工作站", "研发环境", "财务桌面"]
    profiles = [
        dict(id=f"test{i:04}", name=names[i] if i < len(names) else f"桌面 {i+1}",
             host=f"pc{i+1}.example.test", port=3389, username="alice", domain="",
             audio=True, clipboard=False) for i in range(n)
    ]
    return dict(revision=1, profiles=profiles, defaultId=profiles[0]["id"] if n else "",
                autoConnect=auto, delay=delay)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, data):
        content = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(content)))
        if status == 200:
            role = "viewer" if self.headers.get("Authorization") == "Bearer read-only" else self.server.role
            if role is not None:
                self.send_header("X-ThinOS-Role", role)
        self.end_headers()
        try:
            self.wfile.write(content)
        except ConnectionError:
            pass  # A user action may cancel a pending poll.

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/api/logout" and self.headers.get("Authorization") == "Bearer admin-test":
            self.server.logged_out = True
            return self.reply(200, {})
        if self.path != "/api/login" or body != {"username": "admin", "password": "test-secret-42"}:
            return self.reply(401, {})
        self.reply(200, {"session": "admin-test", "config": self.server.data})

    def do_GET(self):
        self.server.gets += 1
        if self.path != "/api/config" or self.headers.get("Authorization") not in (
                "Bearer read-only", "Bearer admin-test"):
            return self.reply(401, {"error": "令牌无效"})
        self.reply(200, self.server.data)

    def do_PUT(self):
        if self.path != "/api/config" or self.headers.get("Authorization") != "Bearer admin-test":
            return self.reply(403, {})
        if self.headers.get("Content-Type") != "application/json":
            return self.reply(400, {})
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if data["revision"] != self.server.data["revision"]:
            return self.reply(409, {})
        check(data)
        data["revision"] += 1
        self.server.data = data
        self.reply(200, data)


class FakeSession(QObject):
    status = Signal(str)
    finished = Signal(str)

    def __init__(self, parent):
        super().__init__(parent)
        self.count = 0
        self.stops = 0

    def start(self, profile, secret):
        self.count += 1
        self.received = secret == "test-only" and profile["id"] == "test0001"
        self.status.emit("测试连接")

    def stop(self):
        self.stops += 1
        self.finished.emit("")


def application():
    app = QApplication.instance() or QApplication([])
    if not QFontDatabase.families() and sys.platform == "win32":
        for name in ("msyh.ttc", "msyhbd.ttc", "segoeui.ttf", "segoeuil.ttf", "segoeuib.ttf"):
            QFontDatabase.addApplicationFont(str(Path(os.environ["WINDIR"]) / "Fonts" / name))
    apply_style(app)
    return app


class LauncherTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, THINOS_PREFS_DIR=directory))

    @classmethod
    def setUpClass(cls):
        cls.app = application()
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.server.gets = 0
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.origin = "http://127.0.0.1:%d" % cls.server.server_port

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def wait_for(self, condition):
        deadline = time.monotonic()+4
        while not condition() and time.monotonic() < deadline:
            QTest.qWait(10)
        self.assertTrue(condition())
        self.app.processEvents()

    def show(self, data=None, windowed=True):
        self.server.role = "admin"
        self.server.logged_out = False
        self.server.data = fixture() if data is None else data
        self.w = Launcher("read-only", self.origin, FakeSession, windowed)
        self.w.resize(1024, 768)
        self.w.show()
        self.wait_for(lambda: self.w.online)
        QTest.qWait(20)
        return self.w

    def tearDown(self):
        if hasattr(self, "w"):
            self.w.windowed = True
            self.w.close()
            self.w.deleteLater()
            QTest.qWait(10)

    def unlock(self):
        self.w.unlock_button.click()
        box = self.w.unlock_box
        box.field.setText("test-secret-42")
        QTest.keyClick(box.field, Qt.Key.Key_Return)
        self.wait_for(lambda: self.w.editor is not None)
        QTest.qWait(10)
        return self.w.editor

    def test_focus_after_disconnect_and_paging(self):
        home = self.show(fixture(14)).home
        home.cards[2].setFocus()
        home.set_busy(True)
        home.set_busy(False)
        self.assertTrue(home.cards[2].hasFocus())
        home.turn(1)
        self.assertTrue(home.cards[2].hasFocus())
        home.turn(1)
        self.assertTrue(home.cards[-1].hasFocus())

    def test_wake_from_home(self):
        from network import WakeSettings
        w = self.show()
        self.assertTrue(w.home.wake_button.isHidden())
        editor = self.unlock()
        editor.device_button.click()
        panel = editor.device_panel
        page = panel.findChild(WakeSettings)
        page.mac.setText("22-aa-fe-11-00-88")
        page.save()
        panel.reject()
        w.lock()
        self.assertTrue(w.home.wake_button.isVisible())
        with patch("main.send_wake") as send:
            w.home.wake_button.menu().actions()[0].trigger()
            send.assert_called_once_with("22:AA:FE:11:00:88")
        changed = fixture()
        changed["profiles"][0]["host"] = "other.example.test"
        w.sync(changed)
        self.assertTrue(w.home.wake_button.isHidden())

    def test_reuse_cards_when_only_startup_changes(self):
        home = self.show().home
        original = list(home.cards)
        home.configure(fixture(delay=10))
        self.assertEqual(home.cards, original)
        changed = fixture()
        changed["profiles"][0]["name"] = "更新"
        home.configure(changed)
        self.assertEqual(home.cards[0].profile["name"], "更新")

    def test_background_revoked_on_admin_save(self):
        w = self.show()
        w.connect_profile(w.data["profiles"][1])
        w.password_box.field.setText("test-only")
        w.password_box.go.click()
        w.sessions.home()
        editor = self.unlock()
        draft = copy.deepcopy(w.data)
        draft["profiles"].pop(1)
        w.save(draft)
        self.wait_for(lambda: w.data["revision"] == 2)
        self.assertEqual(w.session.stops, 1)
        self.assertIs(w.editor, editor)

    def test_overview_switch_and_cleanup(self):
        w = self.show()
        manager = w.sessions
        self.assertTrue(w.home.overview.isHidden())
        first, second = w.data["profiles"][:2]
        manager.add(w.session, first)
        manager.add(w.stream, second)
        w.home.overview.click()
        self.app.processEvents()
        panel = manager.overview
        self.assertEqual(len(panel.tiles), 2)
        QTest.keyClick(panel, Qt.Key_Right)
        QTest.keyClick(panel, Qt.Key_Return)
        self.assertIs(w.active_session, w.stream)
        self.assertIsNone(manager.overview)
        manager.popup(w.home.overview)
        QTest.keyClick(manager.overview, Qt.Key_Escape)
        self.assertIs(w.active_session, w.stream)
        self.assertEqual(len(manager.entries), 2)
        manager.popup(w.home.overview)
        manager.remove(w.session)
        self.assertNotIn(w.session, manager.overview.tiles)
        manager.remove(w.stream)
        self.assertIsNone(manager.overview)
        self.assertTrue(w.home.overview.isHidden())

    def test_overview_scroll_to_last_session(self):
        w = self.show(fixture(15))
        for profile in w.data["profiles"]:
            w.sessions.add(FakeSession(w), profile)
        w.home.overview.click()
        QTest.qWait(20)
        panel = w.sessions.overview
        QTest.keyClick(panel, Qt.Key_Left)
        self.app.processEvents()
        tile = list(panel.tiles.values())[-1]
        self.assertIs(panel.focusWidget(), tile)
        view = panel.scroll.viewport()
        self.assertTrue(view.rect().contains(tile.mapTo(view, tile.rect().bottomRight())))
        self.assertEqual(panel.scroll.horizontalScrollBar().maximum(), 0)
        panel.reject()

    def test_parallel_desktops_and_background_exit(self):
        w = self.show()
        first, second = w.data["profiles"][:2]
        for profile in (first, second):
            w.connect_profile(profile)
            w.password_box.field.setText("test-only")
            w.password_box.go.click()
            self.assertTrue(w.home.gallery.isEnabled())
            w.sessions.home()
            self.assertTrue(w.home.gallery.isEnabled())
        self.assertEqual(len(w.sessions.entries), 2)
        self.assertEqual(w.session.stops, 0)
        w.home.cards[0].click()
        self.assertIsNone(w.password_box)
        self.assertIs(w.active_session, w.session)
        w.sessions.cycle(1)
        other = w.active_session
        self.assertIsNot(other, w.session)
        w.session.status.emit("后台更新")
        self.assertNotEqual(w.home.note.text(), "后台更新")
        updated = copy.deepcopy(w.data)
        updated["profiles"].pop(0)
        updated["defaultId"] = second["id"]
        w.sync(updated)
        self.assertEqual(w.session.stops, 1)
        self.assertTrue(w.busy)
        self.assertIs(w.active_session, other)
        w.cancel()
        self.assertFalse(w.sessions.entries)

    def test_serial_hotplug(self):
        from redirection import EMPTY, RedirectDialog, grants
        from device_policy import SECURITY
        w = self.show()
        device = "1a86-5523-pci_1-0"
        policy = SECURITY | {"usb": True}
        profile = dict(w.data["profiles"][0])
        ports = {device: "CH341 · ttyUSB0"}
        with patch("redirection.serial_ports", return_value=ports):
            dialog = RedirectDialog(w, profile, {"securityPolicy": policy})
            dialog.show()
            dialog.serial_button.click()
            panel = dialog.serial_panel
            enabled, port = panel.rows[device]
            enabled.setChecked(True)
            port.setValue(12)
            ports.clear()
            panel.refresh()
            self.assertTrue(panel.rows[device][0].isChecked())
            ports[device] = "CH341 · ttyUSB2"
            panel.refresh()
            self.assertEqual(panel.rows[device][1].value(), 12)
            panel.commit()
            dialog.commit()
        self.assertEqual(profile["redirect"]["serial"], ["COM12=" + device])
        w.sessions.add(w.session, profile, grants(profile, policy))
        self.assertIn("占用", w.sessions.device_conflict({"serial": ("COM2=" + device,)}))
        self.assertIn("占用", w.sessions.device_conflict({"usb": "1a86:5523"}))
        self.assertFalse(w.sessions.device_conflict({"serial": ("COM12=0403-6001-usb_2-0",)}))
        w.sessions.remove(w.session)

    def test_camera_conflict(self):
        from redirection import EMPTY
        from device_policy import SECURITY
        data = fixture()
        data["securityPolicy"] = SECURITY | {"camera": True}
        for profile in data["profiles"][:2]:
            profile["redirect"] = EMPTY | {"camera": True}
        w = self.show(data)
        first, second = w.data["profiles"][:2]
        w.connect_profile(first)
        w.password_box.field.setText("test-only")
        w.password_box.go.click()
        w.sessions.home()
        w.connect_profile(second)
        self.assertIn("占用", w.home.note.text())
        self.assertIsNone(w.password_box)
        w.session.finished.emit("")
        w.connect_profile(second)
        self.assertIsNotNone(w.password_box)
        w.password_box.reject()

    def test_revoke_only_active_rdp_channels(self):
        from device_policy import SECURITY
        from redirection import EMPTY
        data = fixture()
        data["securityPolicy"] = SECURITY | {"printer": True}
        data["profiles"][0]["redirect"] = EMPTY | {"printer": True}
        w = self.show(data)
        w.connect_profile(w.data["profiles"][0])
        w.password_box.field.setText("test-only")
        w.password_box.go.click()
        updated = copy.deepcopy(w.data)
        updated["securityPolicy"]["clipboard"] = False
        w.sync(updated)
        self.assertEqual(w.session.stops, 0)
        restricted = copy.deepcopy(updated)
        restricted["profiles"][0].pop("redirect")
        w.sync(restricted)
        self.assertEqual(w.session.stops, 1)

    def test_security_draft_and_redirect_lock(self):
        w = self.show()
        e = self.unlock()
        e.device_button.click()
        e.device_panel.security.boxes["printer"].setChecked(True)
        e.device_panel.reject()
        self.assertNotIn("securityPolicy", w.data)
        e.show_redirect()
        dialog = e.redirect_panel
        dialog.boxes["printer"].setChecked(True)
        dialog.usb.setText("auto")
        dialog.commit()
        self.assertTrue(dialog.isVisible())
        dialog.usb.clear()
        dialog.commit()
        e.save_button.click()
        self.wait_for(lambda: w.data["revision"] == 2)
        self.assertTrue(w.data["profiles"][0]["redirect"]["printer"])
        e.show_redirect()
        w.lock()
        self.assertIsNone(self.app.activeModalWidget())
        w.connect_profile(w.data["profiles"][0])
        w.password_box.field.setText("test-only")
        w.password_box.go.click()
        self.assertTrue(w.session.security["printer"])
        updated = copy.deepcopy(w.data)
        updated["securityPolicy"]["printer"] = False
        w.sync(updated)
        self.assertEqual(w.session.stops, 1)

    def test_policy_save_before_first_profile(self):
        w = self.show(fixture(0))
        e = self.unlock()
        e.device_button.click()
        e.device_panel.permissions["audio"].setChecked(False)
        e.device_panel.reject()
        e.save_button.click()
        self.assertTrue(w.api.pending, e.message.text())
        self.wait_for(lambda: w.data["revision"] == 2)
        self.assertEqual(w.data["profiles"], [])
        self.assertFalse(w.data["devicePolicy"]["audio"])

    def assert_centered(self, panel, screen):
        bounds = screen.availableGeometry()
        self.assertTrue(bounds.contains(panel.frameGeometry()), panel.frameGeometry())
        self.assertEqual(panel.frameGeometry().center(), bounds.center())
        self.assertEqual(panel.page_title.text(), "本机概览")
        self.assertTrue(panel.page_title.isVisible())

    def test_home_opens_device_settings_directly(self):
        from device import DevicePanel
        from scrcpy_settings import PhoneSettings
        w = self.show()
        w.home.device_button.click()
        panel = self.app.activeModalWidget()
        self.assertIsInstance(panel, DevicePanel)
        self.assertIs(panel.parentWidget(), w)
        self.assertIsNone(panel.findChild(PhoneSettings))
        self.assert_centered(panel, w.screen())
        panel.reject()

    def test_session_settings_do_not_raise_launcher(self):
        from PySide6.QtWidgets import QPushButton
        from session_toolbar import SessionToolbar

        w = self.show()
        w.showFullScreen()
        for session in (w.session, w.stream):
            with self.subTest(session=type(session).__name__):
                w.active_session = session
                w.begin_connection("测试会话")
                bar = SessionToolbar(w, "host")
                settings = next(b for b in bar.findChildren(QPushButton) if b.accessibleName() == "设备设置")
                settings.click()
                panel = w.device_panel
                try:
                    self.assertTrue(panel.isVisible())
                    self.assertIsNone(panel.windowHandle().transientParent())
                    with patch.object(panel, "activateWindow") as activate:
                        settings.click()
                        activate.assert_called_once()
                    self.assertIs(w.device_panel, panel)
                    self.assert_centered(panel, bar.screen())
                    self.assertFalse(panel.admin)
                    QTest.keyClick(panel, Qt.Key_Escape)
                    self.assertIsNone(w.device_panel)
                    self.assertTrue(w.busy)
                    self.assertEqual(w.session.stops, 0)
                finally:
                    w.session_finished("")
                    bar.shutdown()
                    QTest.qWait(10)

    def test_policy_draft_and_live_revocation(self):
        w = self.show()
        e = self.unlock()
        e.device_button.click()
        panel = e.device_panel
        panel.permissions["audio"].setChecked(False)
        panel.permissions["display"].setChecked(True)
        panel.reject()
        self.assertNotIn("devicePolicy", w.data)
        w.save(e.draft)
        self.wait_for(lambda: w.data["revision"] == 2)
        w.lock()
        w.home.device_button.click()
        self.assertFalse(w.device_panel.viewer_policy["audio"])
        self.assertTrue(w.device_panel.viewer_policy["display"])
        updated = copy.deepcopy(w.data)
        updated["devicePolicy"]["display"] = False
        w.sync(updated)
        self.assertIsNone(w.device_panel)

    def test_accent_follows_theme_on_primary_and_card(self):
        from visual import button, colors, set_theme

        self.addCleanup(set_theme, self.app, True)
        self.addCleanup(self.app.setProperty, "accent", self.app.property("accent"))
        w = self.show()
        card = w.home.cards[0]
        card.setFocus()
        primary = button("连接", lambda: None, "primary")
        self.addCleanup(primary.deleteLater)
        primary.resize(120, 36)
        for light in (True, False):
            for accent in ("blue", "purple", "green", "orange"):
                self.app.setProperty("accent", accent)
                w.show_theme(light)
                self.app.processEvents()
                expected = self.app.palette().highlight().color()
                self.assertEqual(expected.name(), colors(light)["selected"])
                with self.subTest(light=light, accent=accent, control="primary"):
                    image = primary.grab().toImage()
                    fill = image.pixelColor(image.width() // 6, image.height() // 2)
                    self.assertLessEqual(abs(fill.hue() - expected.hue()), 3)
                with self.subTest(light=light, accent=accent, control="card"):
                    self.assertTrue(card.hasFocus())
                    image = card.grab().toImage()
                    # Sample the solid fill around the arrow, excluding the focus border.
                    self.assertTrue(any(image.pixel(x, y) == expected.rgb()
                                        for x in range(image.width() * 3 // 4, image.width() - 8, 3)
                                        for y in range(image.height() // 3, image.height() - 10, 3)))

    def test_focus_preserves_control_metrics(self):
        from PySide6.QtWidgets import QComboBox, QHBoxLayout, QPushButton, QSpinBox, QWidget
        from visual import set_theme

        dialog = QWidget()
        self.addCleanup(set_theme, self.app, True)
        self.addCleanup(dialog.close)
        layout = QHBoxLayout(dialog)
        controls = [QPushButton("连接"), QLineEdit("ThinOS"), QComboBox(), QSpinBox()]
        for control in controls:
            layout.addWidget(control)
        dialog.show()
        for light in (True, False):
            set_theme(self.app, light)
            controls[0].setFocus()
            self.app.processEvents()
            expected = [item.sizeHint() for item in controls]
            for control in controls[1:]:
                control.setFocus()
                self.app.processEvents()
                self.assertTrue(control.hasFocus())
                self.assertEqual([item.sizeHint() for item in controls], expected)

    def test_desktop_surfaces_in_both_themes(self):
        w = self.show()
        for _ in range(2):
            self.assertLessEqual(w.theme_button.height(), 36)
            self.assertFalse(w.home.device_button.icon().isNull())
            w.unlock_button.click()
            prompt = w.unlock_box
            self.assertFalse(prompt.mask().isEmpty())
            self.assertFalse(prompt.mask().contains(prompt.rect().topLeft()))
            self.assertTrue(prompt.mask().contains(prompt.rect().center()))
            prompt.reject()
            w.theme_button.click()
            self.app.processEvents()
        editor = self.unlock()
        self.assertLessEqual(editor.items.sizeHintForRow(0), 40)
        self.assertTrue(editor.rect().contains(editor.content.geometry()))

    def test_system_preferences_and_shared_draft(self):
        from system_settings import Startup
        import system_preferences as prefs
        prefs.write({"theme": "dark", "twelve": True, "seconds": True, "lock": 60})
        w = self.show()
        self.assertFalse(w.property("light"))
        self.assertEqual(w.idle_seconds, 60)
        self.assertEqual(w.home.clock.value.count(":"), 2)
        editor = self.unlock()
        editor.device_button.click()
        panel = editor.device_panel
        page = panel.findChild(Startup)
        page.default.setCurrentIndex(2)
        page.auto.setChecked(True)
        page.delay.setCurrentIndex(3)
        page.apply()
        self.assertEqual(editor.draft["defaultId"], editor.default.itemData(2))
        self.assertEqual(editor.draft["delay"], 10)
        self.assertTrue(editor.draft["autoConnect"])
        self.assertFalse(w.data["autoConnect"])
        panel.reject()

    def test_theme_and_device_access(self):
        from device import DevicePanel
        w = self.show()
        self.assertIsNone(w.findChild(DevicePanel))
        self.assertTrue(w.property("light"))
        self.assertTrue(w.backdrop_key[-1])
        self.assertEqual(self.app.palette().buttonText().color().name(), "#1d1d1f")
        self.assertEqual(w.theme_button.text(), "深色模式")
        w.theme_button.click()
        self.app.processEvents()
        self.assertFalse(w.property("light"))
        self.assertFalse(w.backdrop_key[-1])
        self.assertEqual(self.app.palette().buttonText().color().name(), "#f5f5f7")
        self.assertEqual(w.theme_button.text(), "浅色模式")
        e = self.unlock()
        e.fields["name"].setText("保留草稿")
        w.theme_button.click()
        self.assertTrue(w.property("light"))
        self.assertEqual(e.fields["name"].text(), "保留草稿")
        with patch("device.which", return_value=None):
            e.device_button.click()
            panel = e.device_panel
            self.assertTrue(panel.isVisible())
            self.assert_centered(panel, w.screen())
            self.assertGreater(panel.info.count(), 0)
            self.assertFalse(panel.apply.isEnabled())
            self.assertFalse(panel.slider.isEnabled())
            w.deadline = time.monotonic() - 1
            w.tick()
            self.assertIsNone(self.app.activeModalWidget())
            self.assertIsNone(w.admin)

    def test_volume_read_apply_and_refresh(self):
        from device import volume_percent
        from PySide6.QtCore import QProcess
        self.assertEqual(volume_percent("pactl", "left: 123 / 42%, right: 123 / 43%"), 43)
        with self.assertRaises(ValueError):
            volume_percent("wpctl", "")
        w = self.show()
        e = self.unlock()
        calls = []

        def start(proc, tool, args):
            calls.append((tool, args))
            proc.finished[int, QProcess.ExitStatus].emit(0, QProcess.ExitStatus.NormalExit)

        with patch("settings.which", return_value=None), patch("device.which", return_value="wpctl"), \
                patch.object(QProcess, "start", start), \
                patch.object(QProcess, "readAllStandardOutput", side_effect=[
                    b"Volume: 0.35", b"Volume: 0.68 [MUTED]", b"Volume: 1.25", b"invalid"]):
            e.device_button.click()
            panel = e.device_panel
            self.assertEqual(panel.slider.value(), 35)
            panel.slider.setValue(68)
            panel.apply.click()
            self.assertEqual(calls[1], ("wpctl", ["set-volume", "@DEFAULT_AUDIO_SINK@", "68%"]))
            self.assertEqual(calls[0], calls[2])
            self.assertEqual(panel.level.text(), "68%")
            panel.refresh_button.click()
            self.assertEqual(panel.slider.value(), 100)
            self.assertEqual(panel.level.text(), "100%")
            self.assertIn("125%", panel.status.text())
            panel.refresh_button.click()
            self.assertFalse(panel.apply.isEnabled())
            panel.reject()
        self.assertEqual(w.data["revision"], 1)

    def test_drag_copy_save_and_lock(self):
        w = self.show(fixture(auto=True, delay=30))
        e = self.unlock()
        e.fields["name"].setText("甲" * 32)
        model = e.items.model()
        root = e.items.rootIndex()
        self.assertTrue(model.moveRows(root, 0, 1, root, 3))
        self.assertEqual(e.items.currentRow(), 2)
        self.assertEqual(e.default.currentData(), "test0000")
        self.assertEqual(e.default.currentIndex(), 3)
        self.assertTrue(e.auto.isChecked())
        e.copy_button.click()
        clone = e.draft["profiles"][-1]
        self.assertEqual(len(clone["name"]), 32)
        self.assertNotIn(clone["id"], [p["id"] for p in w.data["profiles"]])
        self.assertEqual(len(w.data["profiles"]), 3)
        e.fields["host"].setText("copy.example.test")
        self.assertEqual(e.draft["profiles"][2]["host"], "pc1.example.test")
        e.save_button.click()
        self.wait_for(lambda: w.data["revision"] == 2)
        w.lock()
        self.assertEqual([c.profile["id"] for c in w.home.cards],
                         ["test0001", "test0002", "test0000", clone["id"]])
        self.assertTrue(w.home.cards[2].default)
        self.assertIsNone(w.admin)

    def test_admin_requires_confirmed_role(self):
        w = self.show()
        w.unlock()
        for role in ("viewer", None):
            self.server.role = role
            box = w.unlock_box
            box.field.setText("test-secret-42")
            box.go.click()
            self.wait_for(lambda: w.api.pending is None)
            self.assertIsNone(w.admin)
            self.assertIsNone(w.editor)
            self.assertTrue(box.error.isVisible())
        box.reject()
        self.server.role = "admin"
        e = self.unlock()
        with patch("device.which", return_value=None):
            e.device_button.click()
            self.server.role = "viewer"
            w.poll()
            self.wait_for(lambda: w.api.pending is None)
            self.assertIsNone(w.admin)
            self.assertIsNone(self.app.activeModalWidget())

    def test_copy_limit(self):
        self.show(fixture(31))
        e = self.unlock()
        e.copy_button.click()
        self.assertFalse(e.copy_button.isEnabled())
        self.assertFalse(e.add_button.isEnabled())
        e.duplicate()
        self.assertEqual(len(e.draft["profiles"]), 32)

    def test_origin_and_invalid_config(self):
        self.assertEqual(endpoint(self.origin).path(), "/api/config")
        for url in ("https://example.test", "http://127.0.0.1@evil.test",
                    "http://127.0.0.1:0", "http://127.0.0.1/test",
                    "http://localhost:8765", "http://192.168.1.1", "http://127.1"):
            with self.assertRaises(ValueError):
                endpoint(url)
        for patch in (dict(host="12.3.555.1"), dict(username="-bad"), dict(port=True),
                      dict(domain="corp/"), dict(extra="unexpected"), dict(username="a:b")):
            data = fixture()
            data["profiles"][0].update(patch)
            with self.assertRaises(ValueError):
                check(data)

    def test_moonlight_draft_and_autostart(self):
        from moonlight_settings import defaults
        data = fixture(2)
        w = self.show(data)
        e = self.unlock()
        e.protocol.setCurrentIndex(1)
        self.assertTrue(e.fields["username"].isHidden())
        e.stream_button.click()
        panel = e.stream_panel
        panel.picker.setEditText("pc.test")
        panel.apps.setEditText("CAD")
        panel.save.click()
        e.protocol.setCurrentIndex(0)
        self.assertEqual(e.draft["profiles"][0], data["profiles"][0] | {"host": "pc.test"})
        e.protocol.setCurrentIndex(1)
        self.assertEqual(e.draft["profiles"][0]["moonlight"]["app"], "CAD")
        e.duplicate()
        self.assertIsNot(e.draft["profiles"][-1]["moonlight"], e.draft["profiles"][0]["moonlight"])
        e.stream_button.click()
        w.lock()
        self.assertIsNone(self.app.activeModalWidget())
        stream = dict(id="testmoon", host="pc.test", name="工作站", moonlight=defaults())
        updated = dict(data, profiles=[stream], revision=2, defaultId="testmoon", autoConnect=True, delay=0)
        self.server.data = updated
        w.first = True
        with patch.object(w.stream, "start") as launch:
            w.polled(200, updated, "")
            launch.assert_called_once_with(stream)
        self.assertTrue(w.busy)
        self.assertIsNone(w.password_box)
        self.assertEqual(w.session.count, 0)
        w.stream.finished.emit("")
        self.assertFalse(w.busy)

    def test_connection_keeps_home_and_card_content_still(self):
        import visual
        from PySide6.QtCore import QPointF

        w = self.show(fixture(1))
        home = w.home
        card = home.cards[0]
        draw_monitor = visual.monitor

        def snapshot():
            self.app.processEvents()
            positions = []

            def draw_icon(painter, x, y, width):
                positions.append(painter.worldTransform().map(QPointF(x, y)).y())
                draw_monitor(painter, x, y, width)

            with patch.object(visual, "monitor", draw_icon):
                card.grab()
            self.assertTrue(positions)
            widgets = (home.clock, card, home.note)
            return positions[-1], [(item.mapTo(w, item.rect().topLeft()).y(), item.height())
                                   for item in widgets]

        for size in ((1024, 768), (1920, 1080)):
            w.resize(*size)
            QTest.qWait(20)
            before = snapshot()
            QTest.mousePress(card, Qt.LeftButton)
            pressed = snapshot()
            QTest.mouseRelease(card, Qt.LeftButton)
            prompt = self.app.activeModalWidget()
            self.assertEqual(snapshot(), before)
            prompt.field.setText("test-only")
            QTest.mouseClick(prompt.go, Qt.LeftButton)
            self.assertTrue(w.busy)
            self.assertEqual(snapshot(), before)
            home.action.click()
            self.assertFalse(w.busy)
            self.assertEqual(snapshot(), before)
            with self.subTest(size=size):
                self.assertEqual(pressed, before)

    def test_navigation_session_and_disconnect(self):
        w = self.show()
        w.home.cards[0].setFocus()
        QTest.keyClick(w.home.cards[0], Qt.Key.Key_Right)
        self.assertTrue(w.home.cards[1].hasFocus())
        QTest.keyClick(w.home.cards[1], Qt.Key.Key_Return)
        box = w.password_box
        self.assertEqual(box.field.echoMode(), QLineEdit.EchoMode.Password)
        box.field.setText("test-only")
        box.go.click()
        self.assertEqual(box.field.text(), "")
        self.assertTrue(w.busy and w.session.received)
        self.assertFalse(w.unlock_button.isEnabled())
        self.assertEqual(w.home.note.text(), "测试连接")
        w.home.action.click()
        self.assertFalse(w.busy)
        self.assertEqual((w.session.count, w.session.stops), (1, 1))

    def test_paging_and_production_close(self):
        w = self.show(fixture(32), False)
        self.assertFalse(w.close())
        for width, height in ((1024, 768), (1280, 720), (1920, 1080), (2560, 1440), (3840, 2160)):
            w.resize(width, height)
            QTest.qWait(20)
            self.assertEqual((w.width(), w.height()), (width, height))
            w.home.render(0)
            self.app.processEvents()
            for card in w.home.cards:
                self.assertTrue(w.home.gallery.rect().contains(card.geometry()))
                self.assertGreaterEqual(card.width(), 260)
                self.assertGreaterEqual(card.height(), 135)
            while w.home.next.isEnabled():
                w.home.next.click()
            self.assertEqual(w.home.cards[-1].profile["id"], "test0031")
            while w.home.prev.isEnabled():
                w.home.prev.click()

    def test_countdown_cancel_does_not_rearm(self):
        w = self.show(fixture(auto=True, delay=30))
        self.assertIsNotNone(w.countdown)
        QTest.keyClick(w, Qt.Key.Key_Escape)
        self.assertIsNone(w.countdown)
        w.poll()
        self.wait_for(lambda: w.api.pending is None)
        self.assertIsNone(w.countdown)
        self.assertIsNone(w.password_box)

    def test_immediate_prompt_and_changed_host(self):
        w = self.show(fixture(auto=True, delay=0))
        self.assertIsNotNone(w.password_box)
        self.server.data["profiles"][0]["host"] = "changed.example.test"
        self.server.data["revision"] += 1
        w.poll()
        self.wait_for(lambda: w.password_box is None)
        self.assertEqual(w.session.count, 0)
        self.assertIsNone(w.countdown)

    def test_account_login(self):
        w = self.show()
        w.unlock()
        box = w.unlock_box
        self.assertEqual(box.username.text(), "admin")
        box.username.setText("wrong")
        box.field.setText("test-secret-42")
        box.go.click()
        self.wait_for(lambda: w.api.pending is None)
        self.assertTrue(box.error.isVisible())
        self.assertEqual(box.field.text(), "")
        self.assertIsNone(w.admin)
        box.username.setText("admin")
        box.field.setText("test-secret-42")
        box.go.click()
        self.wait_for(lambda: w.editor is not None)
        self.assertEqual(w.admin, "admin-test")
        w.lock()
        self.wait_for(lambda: self.server.logged_out)

    def test_invalid_credentials_and_idle_lock(self):
        w = self.show()
        w.unlock()
        box = w.unlock_box
        for token in ("read-only", "wrong-token"):
            box.field.setText(token)
            box.go.click()
            self.wait_for(lambda: w.api.pending is None)
            self.assertTrue(box.error.isVisible())
            self.assertFalse(box.field.text())
            self.assertIsNone(w.admin)
        QTest.keyClick(box, Qt.Key.Key_Escape)
        edit = self.unlock()
        edit.remove_button.click()
        self.assertIsNotNone(edit.confirm)
        w.deadline = time.monotonic()-1
        w.tick()
        self.assertIsNone(w.editor)
        self.assertIsNone(w.admin)
        self.assertIsNone(self.app.activeModalWidget())

    def test_crud_default_startup_and_lock(self):
        w = self.show(fixture(0))
        w.home.create.click()
        box = w.unlock_box
        box.field.setText("test-secret-42")
        box.go.click()
        self.wait_for(lambda: w.editor is not None)
        e = w.editor
        self.assertEqual(w.size().toTuple(), (1024, 768))
        for key, value in dict(name=" 开发 ", host="test.example.test", username="alice").items():
            e.fields[key].setText(value)
        e.default.setCurrentIndex(1)
        e.auto.click()
        e.delay.setCurrentIndex(e.delay.findData(10))
        e.save_button.click()
        self.wait_for(lambda: w.data["revision"] == 2)
        self.assertTrue(self.server.data["autoConnect"])
        self.assertEqual(self.server.data["delay"], 10)
        self.assertEqual(self.server.data["profiles"][0]["name"], "开发")
        e.fields["clipboard"].click()
        e.save_button.click()
        self.wait_for(lambda: w.data["revision"] == 3)
        self.assertTrue(self.server.data["profiles"][0]["clipboard"])
        e.remove_button.click()
        e.confirm.go.click()
        e.save_button.click()
        self.wait_for(lambda: w.data["revision"] == 4)
        self.assertFalse(self.server.data["autoConnect"])
        self.assertEqual(self.server.data["defaultId"], "")
        self.assertFalse(self.server.data["profiles"])
        e.lockRequested.emit()
        self.assertIsNone(w.admin)
        self.assertIsNone(w.countdown)

    def test_poll_and_conflict_do_not_overwrite_draft(self):
        w = self.show()
        e = self.unlock()
        e.fields["name"].setText("本机草稿")
        self.server.data = copy.deepcopy(self.server.data)
        self.server.data["revision"] += 1
        self.server.data["profiles"][0]["name"] = "新版本"
        e.save_button.click()
        self.wait_for(lambda: e.conflict)
        self.assertFalse(e.save_button.isEnabled())
        self.assertEqual(e.fields["name"].text(), "本机草稿")
        w.poll()
        self.wait_for(lambda: w.data["revision"] == 2)
        self.assertEqual(e.fields["name"].text(), "本机草稿")
        e.reload.click()
        e.confirm.go.click()
        self.wait_for(lambda: not e.conflict)
        self.assertEqual(e.fields["name"].text(), "新版本")
        QTest.keyClick(e.fields["name"], Qt.Key.Key_Escape)
        self.assertIsNone(w.admin)


if __name__ == "__main__":
    unittest.main()
