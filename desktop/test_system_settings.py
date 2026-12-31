import os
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
from system_settings import Appearance, Startup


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

    def test_about_refresh_during_version_check(self):
        about = About()
        about.refresh()
        about.process = object()
        about.refresh()
        about.process = None
        self.assertEqual(len(about.queue), 2)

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
