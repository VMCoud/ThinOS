import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent))
from PySide6.QtWidgets import QApplication
from settings import NetworkRow, DisplayRow, networks, modes
from device import DevicePanel
from rdp_performance import Performance, load_performance

XRANDR = """DP-1 connected primary 1920x1080+0+0
   1920x1080  59.94*+ 60.00
   1280x720   60.00
HDMI-2 disconnected
   1024x768 60.00
DP-2 connected 1280x720+1920+0
   1280x720 60.00*
"""
UID = "ad7c0619-5205-4ce2-a438-1aabbccddeef"


class SettingsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_performance_save_cancel_reset_and_lock(self):
        with TemporaryDirectory() as tmp, patch("rdp_performance.config_path",
                return_value=Path(tmp) / "preferences.json"), patch("settings.which", return_value=None), \
                patch("device.which", return_value=None):
            panel = DevicePanel(None)
            panel.open()
            panel.performance_button.click()
            dialog = panel.performance
            dialog.mode.setCurrentIndex(dialog.mode.findData("limited"))
            dialog.mode.activated.emit(dialog.mode.currentIndex())
            self.assertFalse(dialog.fonts.isChecked())
            dialog.fonts.setChecked(True)
            dialog.dynamic.setChecked(False)
            dialog.retries.setCurrentIndex(0)
            dialog.save.click()
            expected = Performance("limited", dynamic=False, wallpaper="off", retries=0)
            self.assertEqual(load_performance(), expected)
            panel.performance_button.click()
            dialog = panel.performance
            self.assertTrue(dialog.fonts.isChecked())
            self.assertEqual(dialog.mode.currentData(), "limited")
            self.assertEqual(dialog.retries.currentData(), 0)
            dialog.reset.click()
            dialog.reject()
            self.assertEqual(load_performance(), expected)
            panel.performance_button.click()
            dialog = panel.performance
            dialog.reset.click()
            with patch("settings.save_performance", side_effect=OSError):
                dialog.save.click()
                self.assertFalse(dialog.error.isHidden())
            self.assertEqual(load_performance(), expected)
            dialog.save.click()
            self.assertEqual(load_performance(), Performance())
            panel.performance_button.click()
            panel.reject()
            self.assertIsNone(panel.performance)
            self.assertIsNone(self.app.activeModalWidget())

    def test_network_selection(self):
        data = UID + r":802-11-wireless:yes:Office\:A" + "\ninvalid:wifi:no:bad\n"
        self.assertEqual(list(networks(data, wifi=False)), [])
        self.assertEqual(list(networks(data)), [("已激活 · Office:A", UID)])
        with patch("settings.which", return_value=None):
            row = NetworkRow()
        self.assertFalse(row.apply.isEnabled())
        row.combo.addItem("Office:A", UID)
        with patch.object(row, "run") as run:
            row.change()
            self.assertEqual(run.call_args.args[0][-4:], ["connection", "up", "uuid", UID])

    def test_preview_revert_and_keep(self):
        options = list(modes(XRANDR))
        self.assertEqual(len(options), 4)
        self.assertEqual(options[-1][1][1], ("DP-2", "1280x720", "60.00"))
        with patch("settings.which", return_value=None):
            row = DisplayRow()
        calls = []

        def execute(args, callback):
            calls.append(args)
            callback(True, "")

        with patch.object(row, "run", execute), patch.object(row, "refresh"):
            row.combo.addItem(*options[2])
            row.change()
            self.assertTrue(row.confirm.isActive())
            row.confirm.timeout.emit()
            self.assertEqual(calls[-1], ["--output", "DP-1", "--mode", "1920x1080", "--rate", "59.94"])
            row.change()
            row.change()
            self.assertFalse(row.confirm.isActive())
            self.assertIsNone(row.previous)
            self.assertEqual(len(calls), 3)
            row.change()
            with patch("settings.QProcess.startDetached") as restore:
                row.stop()
                restore.assert_called_once_with("xrandr", calls[1])
