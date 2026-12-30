"""Offline Linux device fixtures. Never change the test host's device state."""
import json
import os
from pathlib import Path
import sys
import time
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent))

from PySide6.QtCore import QEvent, QProcess
from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton
from audio import Mixer, devices
from bluetooth import discovered
from config_api import check
from device import DevicePanel
from device_policy import DEFAULTS, permissions
from display import Layout
from input_devices import Mouse, pointers
from network import IPSettings, Wired, Wireless, active_interfaces, settings_args
from power import Power
from quick_panel import QuickPanel
from settings import Controls, DisplayRow

UID = "ad7c0619-5205-4ce2-a438-1aabbccddeef"
PATH = "/org/freedesktop/NetworkManager/Devices/2"
POINT = "/org/freedesktop/NetworkManager/Checkpoint/2"
MAC = "22:AA:FE:11:00:88"


class DeviceControlsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.addCleanup(self.app.sendPostedEvents, None, QEvent.DeferredDelete)
        self.enterContext(patch("settings.which", return_value=None))
        self.enterContext(patch("device.which", return_value=None))
        self.enterContext(patch("quick_panel.which", return_value=None))
        self.run_command = self.enterContext(patch.object(Controls, "run", autospec=True))

    def test_strict_viewer_policy(self):
        config = dict(revision=1, defaultId="", autoConnect=False, delay=5, profiles=[])
        check(config)
        self.assertEqual(permissions(config), DEFAULTS)
        check(config | {"devicePolicy": DEFAULTS})
        for value in ({}, None, DEFAULTS | {"audio": 1}, DEFAULTS | {"admin": True}):
            with self.assertRaises(ValueError):
                check(config | {"devicePolicy": value})

    def test_restricted_quick_center(self):
        panel = QuickPanel(None, permissions(None))
        self.addCleanup(panel.deleteLater)
        panel.open()
        panel.open_center()
        self.assertEqual(panel.center.nav.count(), 1)
        self.assertFalse(panel.center.output)
        self.assertFalse(hasattr(panel.center, "performance_button"))
        panel.reject()
        self.assertIsNone(panel.center)
        self.assertIsNone(self.app.activeModalWidget())

    def test_each_page_and_policy(self):
        panel = DevicePanel(None, draft={})
        panel.open()
        self.addCleanup(panel.deleteLater)
        self.addCleanup(panel.reject)
        self.assertEqual(panel.nav.count(), 15)
        for index in range(panel.nav.count()):
            panel.nav.setCurrentRow(index)
            self.assertEqual(panel.pages.currentIndex(), index)
            self.assertLessEqual(panel.pages.currentWidget().widget().minimumSizeHint().width(),
                                 panel.pages.width())
        self.assertEqual(set(panel.permissions), set(DEFAULTS))

    def test_wired_state_and_address(self):
        wired = Wired()
        self.addCleanup(wired.deleteLater)
        wired.loaded(True, "lo:loopback:connected\neth0:ethernet:connected\nwlan0:wifi:connected")
        self.assertEqual(wired.interfaces.count(), 1)
        wired.details(True, f"GENERAL.HWADDR:{MAC}\nIP4.ADDRESS[1]:10.0.0.2/24")
        self.assertIn(MAC, wired.note.text())
        self.assertIn("10.0.0.2/24", wired.note.text())
        wired.disconnect_button.click()
        self.assertEqual(self.run_command.call_args.args[2][-3:], ["device", "disconnect", "eth0"])

    def test_stale_interface_aborts_before_trial(self):
        page = IPSettings()
        self.addCleanup(page.deleteLater)
        page.adapters.addItem("eth0", ("eth0", UID, PATH))
        page.read_profile()
        self.run_command.call_args.args[3](True, "ipv4.method:shared")
        page.mode.setCurrentIndex(1)
        self.assertFalse(page.preview.isEnabled())
        page.read_profile()
        self.run_command.call_args.args[3](True, "ipv4.method:auto")
        page.start_trial()
        self.run_command.call_args.args[3](True, "")
        self.assertIn("重新读取", page.note.text())
        self.assertIsNone(page.checkpoint)

    def test_wifi_uses_bssid_and_stdin(self):
        wifi = Wireless(False)
        self.addCleanup(wifi.deleteLater)
        wifi.scan()
        self.run_command.call_args.args[3](True, f"{MAC}:91:WPA2:Office:Guest\nbad")
        self.assertEqual(wifi.points.count(), 1)
        self.assertIn("Office:Guest", wifi.points.currentText())
        wifi.key.setText("sample key")
        wifi.join.click()
        self.assertEqual(self.run_command.call_args.args[2][-1], MAC)
        self.assertNotIn("sample key", self.run_command.call_args.args[2])
        self.assertEqual(self.run_command.call_args.kwargs["data"], b"sample key\n")
        self.assertEqual(wifi.key.text(), "")

    def test_ipv4_validation_and_dhcp_reset(self):
        for address in ("bad", "10.0.0.1", "10.0.0.1/42", "0.0.0.0/16", "::1/64"):
            with self.assertRaises(ValueError):
                settings_args(True, address, "", "")
        for gateway, dns in (("::1", ""), ("", "1.1.1.1,invalid")):
            with self.assertRaises(ValueError):
                settings_args(True, "10.0.0.1/24", gateway, dns)
        auto = settings_args(False, "unused", "unused", "")
        self.assertEqual(auto[1::2], ["auto", "", "", "", "no"])
        static = settings_args(True, "10.0.0.1/24", "10.0.0.254", "1.1.1.1, 8.8.8.8")
        self.assertEqual(static[-3:], ["1.1.1.1,8.8.8.8", "ipv4.ignore-auto-dns", "yes"])

    def trial(self):
        addresses = list(active_interfaces(f"eth0:ethernet:{UID}:{PATH}\nlo:loopback:{UID}:{PATH}"))
        self.assertEqual(len(addresses), 1)
        page = IPSettings()
        self.addCleanup(page.deleteLater)
        page.adapters.addItem(*addresses[0])
        self.run_command.call_args.args[3](True, "ipv4.method:auto\nipv4.dns:\n")
        page.start_trial()
        self.run_command.call_args.args[3](True, f"eth0:ethernet:{UID}:{PATH}")
        self.assertIn("CheckpointCreate", self.run_command.call_args.args[2])
        self.run_command.call_args.args[3](True, f'o "{POINT}"\n')
        self.assertEqual(self.run_command.call_args.args[2][:3], ["device", "modify", "eth0"])
        self.run_command.call_args.args[3](True, "")
        self.assertTrue(page.clock.isActive())
        return page

    def test_trial_excludes_other_network_actions(self):
        panel = DevicePanel(None)
        self.addCleanup(panel.deleteLater)
        self.addCleanup(panel.reject)
        page = panel.findChild(IPSettings)
        wifi = panel.findChild(Wireless)
        page.adapters.addItem("eth0", ("eth0", UID, PATH))
        self.run_command.call_args.args[3](True, "ipv4.method:auto")
        page.start_trial()
        self.assertFalse(panel.network.isEnabled())
        self.assertFalse(wifi.isEnabled())
        page.created(False, "")
        self.assertTrue(panel.network.isEnabled())
        self.assertTrue(wifi.isEnabled())

    def test_trial_timeout_and_close(self):
        page = self.trial()
        page.deadline = time.monotonic() - 1
        page.tick()
        self.assertEqual(self.run_command.call_args.args[2][-3:], ["CheckpointRollback", "o", POINT])
        self.run_command.call_args.args[3](True, 'a{su} 1 "device" 0')
        self.assertIsNone(page.checkpoint)
        page = self.trial()
        with patch.object(QProcess, "startDetached") as detached:
            page.stop()
            self.assertEqual(detached.call_args.args[1][-3:], ["CheckpointRollback", "o", POINT])

    def test_trial_confirmation_rechecks_profile(self):
        page = self.trial()
        page.save()
        self.run_command.call_args.args[3](True, "other")
        self.assertIn("CheckpointRollback", self.run_command.call_args.args[2])
        page = self.trial()
        page.save()
        self.run_command.call_args.args[3](True, UID)
        self.assertEqual(self.run_command.call_args.args[2][:4], ["connection", "modify", "uuid", UID])
        self.run_command.call_args.args[3](True, "")
        self.assertIn("CheckpointDestroy", self.run_command.call_args.args[2])
        self.run_command.call_args.args[3](True, "")
        self.assertIsNone(page.checkpoint)

    def test_quick_bluetooth_permission(self):
        for allowed in (False, True):
            panel = QuickPanel(None, DEFAULTS | {"bluetooth": allowed})
            self.addCleanup(panel.deleteLater)
            panel.open()
            try:
                buttons = [b for b in panel.findChildren(QPushButton) if b.text() == "蓝牙管理"]
                self.assertEqual(len(buttons), int(allowed))
                if allowed:
                    buttons[0].click()
                    self.assertEqual(panel.center.nav.currentItem().text(), "蓝牙")
            finally:
                panel.reject()

    def test_pipewire_null_description(self):
        item = dict(name="alsa_output.pci.hdmi-stereo", description="(null)",
                    properties={"device.description": "(null)", "node.nick": "AG322F1WG4"},
                    volume={"left": {"value_percent": "40%"}})
        title, values = next(devices(json.dumps([item]), False))
        self.assertIn("AG322F1WG4", title)
        self.assertIn("HDMI", title)
        self.assertEqual(values[0], item["name"])
        item["properties"] = None
        self.assertEqual(next(devices(json.dumps([item]), False))[0], item["name"])

    def test_monitor_default_controls_real_microphone(self):
        item = dict(name="alsa_input.pci.analog-stereo", description="(null)",
                    properties={"node.nick": "ALC662 rev1 Analog"},
                    volume={"mono": {"value_percent": "65%"}})
        monitor = item | {"name": "hdmi.monitor"}
        mixer = Mixer(True)
        self.addCleanup(mixer.deleteLater)
        mixer.load_devices(True, monitor["name"])
        mixer.loaded(True, json.dumps([monitor, item]))
        self.assertEqual(mixer.selector.currentData(), item["name"])
        self.assertEqual(mixer.selector.count(), 1)
        self.assertIn("ALC662", mixer.selector.currentText())
        self.assertTrue(mixer.slider.isEnabled())
        self.assertEqual(self.run_command.call_count, 1)
        mixer.mute.click()
        self.assertEqual(self.run_command.call_args.args[2], ["set-source-mute", item["name"], "toggle"])
        mixer.load_devices(True, monitor["name"])
        mixer.loaded(True, json.dumps([monitor]))
        self.assertFalse(mixer.test.isEnabled())

    def test_mixer_sources_and_mute(self):
        item = dict(name="mic", description="USB", mute=True,
                    volume={"mono": {"value_percent": "43%"}})
        data = json.dumps([item, item | {"name": "speaker.monitor"}])
        self.assertEqual(len(list(devices(data, True))), 1)
        mixer = Mixer(True)
        self.addCleanup(mixer.deleteLater)
        mixer.load_devices(True, "mic\n")
        mixer.loaded(True, data)
        self.assertEqual(mixer.slider.value(), 43)
        mixer.mute.click()
        self.assertEqual(self.run_command.call_args.args[2], ["set-source-mute", "mic", "toggle"])
        mixer.slider.setValue(82)
        mixer.delay.timeout.emit()
        self.assertEqual(self.run_command.call_args.args[2], ["set-source-volume", "mic", "82%"])
        mixer.stop()
        mixer.loaded(True, "[]")
        self.assertFalse(mixer.mute.isEnabled())

    def test_display_layout_undo(self):
        row = DisplayRow()
        self.addCleanup(row.deleteLater)
        layout = Layout(row)
        self.addCleanup(layout.deleteLater)
        layout.loaded(True, """DP-1 connected primary 1920x1080+0+0 (0x41) normal (normal left)
    Brightness: 0.85
HDMI-1 connected 1080x1920+1920+0 (0x60) right (normal left)
    Brightness: 1.0""")
        layout.rotation.setCurrentIndex(1)
        layout.location.setCurrentIndex(1)
        with patch.object(row, "preview") as preview:
            layout.preview()
            args, restore = preview.call_args.args
        self.assertIn("--right-of", args)
        self.assertIn("1920x0", restore)
        self.assertIn("0.85", restore)
        self.assertIn("right", restore)

    def test_bluetooth_and_input(self):
        self.assertEqual(list(discovered(f"Device {MAC} USB Audio\nDevice --foo Test")), [("USB Audio", MAC)])
        outputs = list(pointers("⎜   ↳ USB Mouse   id=10  [slave  pointer  (2)]"))
        self.assertEqual(outputs, [("USB Mouse", "10")])
        mouse = Mouse()
        self.addCleanup(mouse.deleteLater)
        mouse.pointer.addItem(*outputs[0])
        mouse.properties(True, "libinput Accel Speed (281): 0.34\nlibinput Left Handed Enabled (282): 0")
        self.assertEqual(mouse.speed.value(), 34)
        self.assertFalse(mouse.reverse.isEnabled())
        mouse.swap.setChecked(True)
        mouse.write()
        self.assertEqual(self.run_command.call_args.args[2], ["set-prop", "10", "libinput Left Handed Enabled", "1"])

    def test_power_requires_permission_and_confirmation(self):
        power = Power(DEFAULTS)
        self.addCleanup(power.deleteLater)
        power.show()
        power.ask("suspend")
        self.assertIsNone(power.confirm)
        power.ask("shutdown")
        power.confirm.reject()
        self.run_command.assert_not_called()
        power.ask("reboot")
        box = power.confirm
        next(b for b in box.buttons() if box.buttonRole(b) == QMessageBox.AcceptRole).click()
        self.assertEqual(self.run_command.call_args.args[2][-1], "reboot")
        power.close()


if __name__ == "__main__":
    unittest.main()
