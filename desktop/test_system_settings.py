import gc
import json
import os
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication
from device import DevicePanel
from device_policy import DEFAULTS
from input_devices import Keyboard
from power import Power
import system_preferences as prefs
from maintenance import About, Maintenance
from system_settings import Appearance, Startup, Hostname, DateTime


class AuthorizationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kiosk = runpy.run_path(str(Path(__file__).resolve().parents[1] / "deploy/kiosk.py"))

    def test_reject_unsafe_operations(self):
        command = self.kiosk["settings_command"]
        for action, value in [("hostname", "-bad"), ("hostname", "host\nname"),
                              ("timezone", "../etc/passwd"), ("timezone", "Etc/Invalid"),
                              ("ntp", "on"), ("ntp", 1), ("reboot", "now")]:
            with self.assertRaises(ValueError):
                command(action, value)
        self.assertEqual(command("ntp", "true")[-2:], ["set-ntp", "true"])
        self.assertEqual(command("hostname", "desk-1")[-2:], ["set-hostname", "desk-1"])

    def test_service_is_private_and_bounded(self):
        units = self.kiosk["FILES"]
        service = units[self.kiosk["SETTINGS_SERVICE"]]
        listener = units[self.kiosk["SETTINGS_SOCKET"]]
        self.assertIn("SocketUser=thinos-seat", listener)
        self.assertIn("SocketMode=0600", listener)
        self.assertIn("RuntimeMaxSec=12", service)
        self.assertIn("ProtectSystem=strict", service)
        self.assertIn("settings-serve thinos-seat", service)

    def test_untrusted_server_never_receives_token(self):
        admin = self.kiosk["settings_admin"]
        with patch("http.client.HTTPConnection") as connection, patch("time.sleep"), \
                patch.dict(admin.__globals__, trusted_connection=lambda sock, seat: False):
            self.assertFalse(admin("session", "thinos"))
            connection.return_value.request.assert_not_called()

    def test_only_admin_can_write(self):
        apply = self.kiosk["apply_settings"]
        request = json.dumps(["test_session", "ntp", "false"])
        with patch("subprocess.run") as run:
            with patch.dict(apply.__globals__, settings_admin=lambda token, seat: False):
                self.assertEqual(apply(request, "thinos"), "denied")
                run.assert_not_called()
            with patch.dict(apply.__globals__, settings_admin=lambda token, seat: True):
                self.assertEqual(apply(request, "thinos"), "ok")
                self.assertEqual(run.call_args.args[0][-2:], ["set-ntp", "false"])
                self.assertNotIn("test_session", str(run.call_args))


class SystemTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        existing = set(self.app.topLevelWidgets())
        self.addCleanup(self.dispose_windows, existing)
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, THINOS_PREFS_DIR=folder))
        self.enterContext(patch("device.which", return_value=None))
        self.enterContext(patch("settings.which", return_value=None))
        self.enterContext(patch("settings.Controls.run"))

    def dispose_windows(self, existing):
        for widget in self.app.topLevelWidgets():
            if widget not in existing and widget.parent() is None:
                widget.deleteLater()
        self.app.sendPostedEvents(None, QEvent.DeferredDelete)
        gc.collect()

    def test_about_refresh_during_version_check(self):
        about = About()
        about.refresh()
        about.process = object()
        about.refresh()
        about.process = None
        self.assertEqual(len(about.queue), 2)

    def test_settings_use_admin_session_on_stdin(self):
        from unittest.mock import Mock
        owner = Mock(admin="test_session")
        with patch("system_settings.SETTINGS_SOCKET") as path:
            path.exists.return_value = True
            host = Hostname(owner)
            host.name.setText("desk-1")
            host.apply()
            args, options = host.run.call_args
            self.assertNotIn("test_session", str(args))
            self.assertEqual(json.loads(options["data"]), ["test_session", "hostname", "desk-1"])
            page = DateTime(owner)
            page.ntp.setChecked(True)
            page.set_ntp()
            self.assertEqual(json.loads(page.run.call_args.kwargs["data"]), ["test_session", "ntp", "true"])
            owner.admin = None
            page.run.reset_mock()
            page.set_ntp()
            page.run.assert_not_called()

    def test_keyboard_survives_reopen(self):
        keyboard = Keyboard()
        keyboard.layout_code.setCurrentIndex(2)
        with patch.object(keyboard, "run", side_effect=self.success):
            keyboard.set_layout()
        reopened = Keyboard()
        self.assertEqual(reopened.layout_code.currentData(), "de")

    @staticmethod
    def success(program, args, callback=None):
        if callback:
            callback(True, "")

    def test_idle_survives_reopen(self):
        policy = DEFAULTS | {"idle": True}
        power = Power(policy)
        power.minutes.setCurrentIndex(2)
        with patch.object(power, "run", side_effect=self.success):
            power.idle()
        reopened = Power(policy)
        self.assertEqual(reopened.minutes.currentData(), 10)

    def test_repair_records_result(self):
        from maintenance import Protection
        import protection
        prefs.write({"theme": "dark"})
        protection.configure(heal=False)
        (prefs.folder() / "system.json").write_bytes(b"{")
        page = Protection(None)
        with patch("maintenance.confirm", return_value=True), patch("maintenance.Disk.old_caches", return_value=[]):
            page.repair()
        self.assertEqual(prefs.validated("system.json"), {"theme": "dark"})
        self.assertIn("完成", protection.history()[-1])

    def test_protection_admin(self):
        from maintenance import Protection
        import protection
        panel = DevicePanel(None, draft={})
        self.addCleanup(panel.reject)
        panel.search.setText("系统保护")
        page = panel.findChild(Protection)
        self.assertIsNotNone(page)
        page.heal.click()
        self.assertFalse(protection.options()["heal"])
        viewer = DevicePanel(None, policy=DEFAULTS)
        self.addCleanup(viewer.reject)
        self.assertIsNone(viewer.findChild(Protection))

    def test_system_search(self):
        panel = DevicePanel(None, draft={})
        self.addCleanup(panel.reject)
        panel.search.setText("时区")
        self.assertEqual(panel.nav.currentItem().text(), "日期与时间")
        panel.search.setText("DNS")
        self.assertEqual(panel.nav.currentItem().text(), "网络")
        panel.search.clear()
        panel.category.setCurrentText("管理与维护")
        self.assertTrue(panel.nav.item(0).isHidden())

    def test_restricted_settings(self):
        panel = DevicePanel(None, policy=DEFAULTS)
        self.addCleanup(panel.reject)
        self.assertIsNone(panel.findChild(Maintenance))
        self.assertIsNone(panel.findChild(Appearance))
        self.assertIsNone(panel.findChild(Startup))

    def test_bad_backup_and_failed_keyboard_write_preserve_preferences(self):
        prefs.write({"layout": "gb"})
        (prefs.folder() / "backup.json").write_text('{"layout":"invalid"}')
        with patch("maintenance.confirm", return_value=True):
            Maintenance(None, {}).restore()
        keyboard = Keyboard()
        keyboard.layout_code.setCurrentIndex(3)
        with patch.object(keyboard, "run", side_effect=lambda cmd, args, callback: callback(False, "")):
            keyboard.set_layout()
        self.assertEqual(prefs.read(), {"layout": "gb"})
        for invalid in ({"idle": False}, {"lock": 0}, {"unknown": 1}, {"mouse": {"name": "mouse"}},
                        {"sink": "--help"}, {"screens": {"HDMI": {"args": "--off"}}}):
            with self.assertRaises(ValueError):
                prefs.write(invalid)

    def test_preferences_backup_and_restore(self):
        page = Maintenance(None, {})
        prefs.write({"theme": "dark", "seconds": True, "font": 16})
        with patch("maintenance.confirm", return_value=True):
            page.backup()
            page.reset()
            self.assertEqual(prefs.read(), {})
            page.restore()
        self.assertEqual(prefs.read()["seconds"], True)
        appearance = Appearance(None)
        self.assertEqual(appearance.fields["theme"].currentData(), "dark")

    def test_failed_preferences_save_keeps_startup_draft(self):
        draft = {"profiles": [], "delay": 0}
        page = Startup(None, None, draft)
        page.delay.setCurrentIndex(1)
        with patch("system_settings.remember", return_value=False):
            page.apply()
        self.assertEqual(draft, {"profiles": [], "delay": 0})

    def test_restore_matching_output_only(self):
        query = "HDMI-1 connected primary 1920x1080+0+0 (normal left right)\n   1920x1080 60.00*+\n"
        data = prefs.snapshot(query, query + "    Brightness: 0.8")
        self.assertTrue(prefs.valid("screens", data))
        self.assertEqual(data["HDMI-1"]["brightness"], "0.8")
        with patch("system_preferences.run", side_effect=[query, query, "", ""]) as command:
            prefs.restore_display(data)
            self.assertIn("--dryrun", command.call_args_list[-2].args)
            self.assertIn("0.8", command.call_args.args)
        with patch("system_preferences.run", return_value=query.replace("HDMI", "DP")) as command:
            prefs.restore_display(data)
            self.assertEqual(command.call_count, 2)

    def test_restore_input_and_sound(self):
        prefs.write({"layout": "de", "numlock": "off", "idle": 10, "sink": "analog",
                     "mouse": {"name": "Mouse", "properties": {"Accel Speed": ["0.1"]}}})
        with patch("system_preferences.run", return_value="Mouse id=17 [slave pointer (2)]") as command:
            prefs.restore()
        commands = [c.args for c in command.call_args_list]
        self.assertIn(("setxkbmap", "-layout", "de"), commands)
        self.assertIn(("xinput", "set-prop", "17", "libinput Accel Speed", "0.1"), commands)
        self.assertIn(("pactl", "set-default-sink", "analog"), commands)
        self.assertIn(("xset", *prefs.dpms(10)), commands)
