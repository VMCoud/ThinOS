import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QPushButton
from PySide6.QtCore import QProcess
from test_session import FakeProcess
from test_desktop import FakeSession, fixture
from main import Launcher
from visual import apply_style, set_theme
from session_toolbar import SessionToolbar
from config_api import check
from device_policy import SECURITY, security
from scrcpy_devices import parse_devices, address, DeviceHub
from scrcpy import arguments, ScrcpySession
from scrcpy_settings import DEFAULTS, PhoneSettings


class AndroidTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_policy(self):
        old = {k: v for k, v in SECURITY.items() if k != "scrcpy"}
        config = dict(revision=1, defaultId="", profiles=[], autoConnect=False, delay=0, securityPolicy=old)
        check(config)
        self.assertTrue(security(config)["scrcpy"])
        self.assertTrue(security({})["scrcpy"])
        self.assertFalse(security({"securityPolicy": old | {"scrcpy": False}})["scrcpy"])
        self.assertFalse(security(None)["scrcpy"])
        check(config | {"securityPolicy": old | {"scrcpy": True}})
        with self.assertRaises(ValueError):
            check(config | {"securityPolicy": old | {"scrcpy": 1}})

    def test_discovery(self):
        devices = parse_devices("""List of devices attached
ABC1 device usb:1-2 product:x model:Pixel_9 transport_id:1
192.168.1.2:33871 unauthorized transport_id:2
adb-X-ray._adb-tls-connect._tcp offline
ZY no permissions (missing udev rules)
--help device
""")
        self.assertEqual(len(devices), 4)
        self.assertEqual(devices["ABC1"].name, "Pixel 9")
        self.assertEqual([d.state for d in devices.values()], ["device", "unauthorized", "offline", "denied"])

    def test_wireless_services_and_selection(self):
        from scrcpy_devices import parse_services
        hub = DeviceHub()
        self.addCleanup(hub.deleteLater)
        hub.allowed = True
        run = self.enterContext(patch.object(hub, "run_adb"))
        page = PhoneSettings(hub)
        self.addCleanup(page.deleteLater)
        self.addCleanup(page.close)
        page.show()
        self.assertTrue(hub.browsing)
        hub.services = parse_services("""List of discovered mdns services
living room  _adb._tcp.  192.168.1.2:5555
living room  _adb._tcp.  192.168.1.2:5555
adb-ABC  _adb-tls-pairing._tcp  192.168.1.3:31001
adb-ABC  _adb-tls-connect._tcp.  192.168.1.3:42002
other  _http._tcp  192.168.1.4:80
bad  _adb._tcp  127.0.0.1:5555
bad  _adb._tcp  192.168.1.4:99999
bad  _adb._tcp  224.0.0.1:5555
""")
        self.assertEqual(len(hub.services), 3)
        hub.services_changed.emit()
        self.assertEqual(page.nearby.count(), 1)
        page.nearby.activated.emit(0)
        run.assert_called_with(["connect", "192.168.1.2:5555"], "")
        page.debug_mode.click()
        self.assertEqual(page.nearby.count(), 2)
        self.assertEqual(page.pair_address.text(), "192.168.1.3:31001")
        page.debug_address.setText("192.168.1.9:40000")
        page.code.setText("001234")
        hub.services_changed.emit()
        self.assertEqual(page.debug_address.text(), "192.168.1.9:40000")
        self.assertEqual(page.code.text(), "001234")
        hub.services = []
        hub.services_changed.emit()
        self.assertFalse(page.code.text())
        self.assertFalse(page.pair_address.text())
        page.usb_mode.click()
        self.assertFalse(hub.browsing)

    def test_discovery_does_not_connect_ambiguous_or_cancelled_pair(self):
        from time import monotonic
        hub = DeviceHub()
        self.addCleanup(hub.deleteLater)
        hub.allowed = True
        run = self.enterContext(patch.object(hub, "run_adb"))
        hub.pending_pair = ("adb-X", "192.168.1.3", monotonic() + 20)
        service = "adb-X _adb-tls-connect._tcp 192.168.1.3:"
        hub.discovered(True, service + "42001\n" + service + "42002")
        run.assert_not_called()
        hub.wireless("disconnect", "192.168.1.3:42001")
        run.reset_mock()
        hub.discovered(True, service + "42002")
        run.assert_not_called()
        hub.pending_pair = ("adb-X", "192.168.1.3", monotonic() - 1)
        hub.discovered(True, service + "42002")
        run.assert_not_called()
        hub.refresh()
        self.assertIsNone(hub.pending_pair)
        hub.devices = parse_devices("adb-X._adb-tls-connect._tcp device model:Pixel")
        hub.pending_pair = ("adb-X", "192.168.1.3", monotonic() + 20)
        connected = []
        hub.connected.connect(lambda endpoint, network: connected.append(endpoint))
        run.reset_mock()
        hub.discovered(True, service + "42002")
        run.assert_not_called()
        self.assertEqual(connected, ["192.168.1.3:42002"])

    def test_rotated_port_prefers_online_transport(self):
        from time import monotonic
        hub = DeviceHub()
        self.addCleanup(hub.deleteLater)
        hub.allowed = True
        run = self.enterContext(patch.object(hub, "run_adb"))
        hub.devices = parse_devices("192.168.1.3:43217 device model:Phone")
        hub.pending_pair = ("adb-X", "192.168.1.3", monotonic() + 20)
        connected = []
        hub.connected.connect(lambda target, network: connected.append(target))
        hub.discovered(True, """adb-X _adb-tls-connect._tcp 192.168.1.3:41845
adb-X (2) _adb-tls-connect._tcp 192.168.1.3:43217
adb-X _adb-tls-connect._tcp 192.168.1.4:41845
adb-Y _adb-tls-connect._tcp 192.168.1.3:41000""")
        self.assertEqual(connected, ["192.168.1.3:43217"])
        run.assert_not_called()
        self.assertEqual({s.endpoint for s in hub.services},
                         {"192.168.1.3:43217", "192.168.1.4:41845", "192.168.1.3:41000"})

    def test_pair_matches_renamed_service_only_on_same_host(self):
        from time import monotonic
        hub = DeviceHub()
        self.addCleanup(hub.deleteLater)
        hub.allowed = True
        run = self.enterContext(patch.object(hub, "run_adb"))
        hub.pending_pair = ("adb-X", "192.168.1.3", monotonic() + 20)
        hub.discovered(True, "adb-X (2) _adb-tls-connect._tcp 192.168.1.4:43217")
        run.assert_not_called()
        hub.discovered(True, "adb-X (12) _adb-tls-connect._tcp 192.168.1.3:43217")
        run.assert_called_once_with(["connect", "192.168.1.3:43217"], "")

    def test_renamed_mdns_transport_is_selectable(self):
        from scrcpy_devices import parse_services
        serial = "adb-X (2)._adb-tls-connect._tcp"
        devices = parse_devices(serial + "\tdevice model:Phone transport_id:2")
        service, = parse_services("adb-X (2) _adb-tls-connect._tcp 192.168.1.3:43217")
        device = service.device(devices)
        self.assertEqual(device.serial, serial)
        self.assertIn("--serial=" + serial, arguments(device.serial, DEFAULTS))

    def test_debug_reconnects_known_phone_and_respects_disconnect(self):
        from tempfile import TemporaryDirectory
        from PySide6.QtCore import QSettings
        from scrcpy_settings import save_connection
        settings = QSettings(self.enterContext(TemporaryDirectory()) + "/phone.ini", QSettings.IniFormat)
        self.enterContext(patch("scrcpy_settings.store", return_value=settings))
        hub = DeviceHub()
        self.addCleanup(hub.deleteLater)
        hub.allowed = True
        hub.connected.connect(save_connection)
        run = self.enterContext(patch.object(hub, "run_adb"))
        page = PhoneSettings(hub)
        self.addCleanup(page.deleteLater)
        self.addCleanup(page.close)
        page.show()
        page.debug_mode.click()
        old = "192.168.1.3:41845"
        new = "192.168.1.3:43217"
        hub.devices = parse_devices(old + " device model:Phone")
        hub.discovered(True, "adb-X _adb-tls-connect._tcp " + old)
        hub.connected.emit(old, False)
        hub.devices = {}
        run.reset_mock()
        hub.discovered(True, "adb-Y _adb-tls-connect._tcp " + new)
        run.assert_not_called()
        updated = "adb-X (2) _adb-tls-connect._tcp " + new
        hub.discovered(True, updated)
        hub.discovered(True, updated)
        run.assert_called_once_with(["connect", new], "")
        hub.connected.emit(new, False)
        page.disconnect_button.click()
        run.reset_mock()
        hub.discovered(True, updated)
        run.assert_not_called()

    def test_pair_waits_for_matching_connection(self):
        class Reply(FakeProcess):
            def arguments(self):
                return self.argv

            def readAllStandardOutput(self):
                return self.output

        hub = DeviceHub()
        self.addCleanup(hub.deleteLater)
        hub.allowed = True
        self.enterContext(patch("scrcpy_devices.QProcess", Reply))
        self.enterContext(patch("scrcpy_devices.tool", return_value="adb"))
        hub.wireless("pair", "192.168.1.3:31001", "000123")
        hub.action.output = b"Successfully paired to 192.168.1.3:31001 [guid=adb-ABC]"
        hub.action.exit()
        self.assertEqual(hub.discovery.argv, ["mdns", "services"])
        hub.discovery.output = b"adb-XYZ _adb-tls-connect._tcp 192.168.1.3:41001"
        hub.discovery.exit()
        self.assertIsNone(hub.action)
        hub.refresh()
        broadcast = (b"adb-ABC _adb-tls-connect._tcp 192.168.1.3:42002\n"
                     b"adb-ABC (2) _adb-tls-connect._tcp 192.168.1.3:41845")
        hub.discovery.output = broadcast
        hub.discovery.exit()
        self.assertEqual(hub.action.argv, ["connect", "192.168.1.3:41845"])
        hub.action.output = b"failed to connect to 192.168.1.3:41845: Connection refused"
        hub.action.exit()
        hub.discovery.output = broadcast
        hub.discovery.exit()
        self.assertEqual(hub.action.argv, ["connect", "192.168.1.3:42002"])
        hub.action.output = b"connected to 192.168.1.3:42002"
        hub.action.exit()
        self.assertIsNone(hub.pending_pair)
        hub.enable(False)
        self.assertFalse(hub.services)
        self.assertIsNone(hub.pending_pair)

    def test_pairing_endpoint(self):
        self.assertEqual(address(" 192.168.1.2:34001 "), "192.168.1.2:34001")
        for invalid in ("-s", "192.168.1.1:0", "a:1", "192.168.1.1:65536", "1.2.3.4:45;id"):
            with self.assertRaises(ValueError):
                address(invalid)

    def test_network_adb_and_wireless_debugging(self):
        hub = DeviceHub()
        self.addCleanup(hub.deleteLater)
        hub.allowed = True
        messages = []
        hub.message.connect(messages.append)
        run = self.enterContext(patch.object(hub, "run_adb"))
        hub.wireless("connect", " 192.168.1.2 ", network=True)
        run.assert_called_once_with(["connect", "192.168.1.2:5555"], "")
        run.reset_mock()
        hub.wireless("disconnect", "192.168.1.2:6000", network=True)
        run.assert_called_once_with(["disconnect", "192.168.1.2:6000"], "")
        run.reset_mock()
        for command in ("connect", "pair"):
            hub.wireless(command, "192.168.1.2", "012345")
        hub.wireless("pair", "192.168.1.2:33333", "1234")
        hub.wireless("connect", "192.168.1.2:", network=True)
        run.assert_not_called()
        self.assertEqual(len(messages), 4)
        page = PhoneSettings(hub)
        self.addCleanup(page.deleteLater)
        page.show()
        page.network_address.setText("192.168.1.2")
        page.connect_button.click()
        run.assert_called_with(["connect", "192.168.1.2:5555"], "")
        page.debug_mode.click()
        page.pair_address.setText("192.168.1.2:33333")
        page.debug_address.setText("192.168.1.2:42222")
        page.code.setText("012345")
        page.pair_button.click()
        run.assert_called_with(["pair", "192.168.1.2:33333"], "012345")
        self.assertEqual(page.code.text(), "")
        page.connect_button.click()
        run.assert_called_with(["connect", "192.168.1.2:42222"], "")
        page.network_mode.click()
        self.assertEqual(page.network_address.text(), "192.168.1.2")
        page.close()

    def test_reselecting_debug_preserves_pairing(self):
        hub = DeviceHub()
        self.addCleanup(hub.deleteLater)
        page = PhoneSettings(hub)
        self.addCleanup(page.deleteLater)
        page.debug_mode.click()
        page.code.setText("012345")
        page.show_message("等待配对")
        page.debug_mode.click()
        self.assertEqual(page.code.text(), "012345")
        self.assertEqual(page.note.text(), "等待配对")
        page.usb_mode.click()
        self.assertFalse(page.code.text())
        self.assertFalse(page.note.text())

    def test_saved_addresses_are_independent(self):
        from tempfile import TemporaryDirectory
        from PySide6.QtCore import QSettings
        from scrcpy_settings import save_connection

        class Reply(FakeProcess):
            def arguments(self):
                return self.argv

            def readAllStandardOutput(self):
                return self.output

        hub = DeviceHub()
        self.addCleanup(hub.deleteLater)
        hub.allowed = True
        tmp = self.enterContext(TemporaryDirectory())
        settings = QSettings(tmp + "/phone.ini", QSettings.IniFormat)
        self.enterContext(patch("scrcpy_settings.store", return_value=settings))
        self.enterContext(patch("scrcpy_devices.QProcess", Reply))
        self.enterContext(patch("scrcpy_devices.tool", return_value="adb"))
        self.enterContext(patch.object(hub, "refresh"))
        hub.connected.connect(save_connection)
        for address_text, network, output in (
                ("192.168.1.2", True, b"connected to 192.168.1.2:5555"),
                ("192.168.1.3:41321", False, b"already connected to 192.168.1.3:41321"),
                ("192.168.1.4", True, b"failed to connect to 192.168.1.4:5555")):
            hub.wireless("connect", address_text, network=network)
            hub.action.output = output
            hub.action.exit()
        page = PhoneSettings(hub)
        self.addCleanup(page.deleteLater)
        self.assertEqual(page.network_address.text(), "192.168.1.2:5555")
        self.assertEqual(page.debug_address.text(), "192.168.1.3:41321")
        self.assertEqual(page.code.text(), "")
        self.assertEqual(page.pair_address.text(), "")

    def test_idroid_profile(self):
        opts = DEFAULTS | dict(size=720, control=False, keyboard="text", bitrate=2, fullscreen=False)
        self.assertEqual(arguments("ABC1", opts), [
            "--serial=ABC1", "--new-display=2560x1152/420", "--start-app=dev.idroid.panel",
            "--no-vd-system-decorations", "--fullscreen", "--render-fit=stretched",
            "--keyboard=sdk", "--prefer-text", "--mouse=sdk",
            "--video-codec=h265", "--video-bit-rate=40M",
            "--video-codec-options=color-range=1,color-standard=1,color-transfer=3",
            "--shortcut-mod=rctrl", "--stay-awake",
        ])

    def test_keyboard_and_render_fit(self):
        mirror = DEFAULTS | dict(idroid=False)
        args = arguments("ABC1", mirror)
        self.assertFalse(any(a.startswith(("--start-app", "--new-display")) for a in args))
        self.assertIn("--keyboard=uhid", args)
        self.assertIn("--render-fit=auto", args)
        for mode in ("sdk", "text", "uhid"):
            for fit in ("auto", "letterbox", "stretched", "unscaled"):
                opts = mirror | dict(keyboard=mode, fit=fit, rotation=90)
                args = arguments("ABC1", opts)
                self.assertIn("--render-fit=" + fit, args)
                self.assertIn("--keyboard=" + ("sdk" if mode == "text" else mode), args)
                self.assertEqual("--prefer-text" in args, mode == "text")
                self.assertIn("--orientation=90", args)
        disabled = arguments("ABC1", mirror | dict(control=False, keyboard="text"))
        self.assertFalse(any(a.startswith("--keyboard=") or a == "--prefer-text" for a in disabled))

    def test_input_and_fit_preferences(self):
        from tempfile import TemporaryDirectory
        from PySide6.QtCore import QSettings
        from PySide6.QtWidgets import QComboBox
        from scrcpy_settings import preferences

        tmp = self.enterContext(TemporaryDirectory())
        settings = QSettings(tmp + "/phone.ini", QSettings.IniFormat)
        self.enterContext(patch("scrcpy_settings.store", return_value=settings))
        settings.setValue("keyboard", "unknown")
        settings.setValue("fit", "unknown")
        page = PhoneSettings()
        self.addCleanup(page.deleteLater)
        self.assertTrue(page.mode.currentData())
        page.mode.setCurrentIndex(page.mode.findData(False))
        self.assertFalse(preferences()["idroid"])
        reopened = PhoneSettings()
        self.addCleanup(reopened.deleteLater)
        self.assertFalse(reopened.mode.currentData())
        fit = next(box for box in page.findChildren(QComboBox) if box.accessibleName() == "显示模式")
        self.assertEqual(fit.currentData(), "auto")
        self.assertEqual(page.keyboard.currentData(), "uhid")
        page.keyboard.setCurrentIndex(page.keyboard.findData("text"))
        fit.setCurrentIndex(fit.findData("letterbox"))
        page.switches["control"].click()
        self.assertFalse(page.keyboard.isEnabled())
        page.switches["control"].click()
        self.assertTrue(page.keyboard.isEnabled())
        args = arguments("ABC1", preferences())
        self.assertIn("--prefer-text", args)
        self.assertIn("--render-fit=letterbox", args)

    def test_session_flags(self):
        opts = DEFAULTS | dict(idroid=False, control=False, audio=False, screen_off=True, fullscreen=False, rotation=90)
        args = arguments("ABC1", opts)
        for flag in ("--serial=ABC1", "--no-control", "--no-audio", "--orientation=90"):
            self.assertIn(flag, args)
        for flag in ("--turn-screen-off", "--fullscreen"):
            self.assertNotIn(flag, args)
        with self.assertRaises(ValueError):
            arguments("--help", DEFAULTS)

    def test_revoke(self):
        hub = DeviceHub()
        with patch.object(hub, "refresh"):
            hub.enable(True)
        hub.devices = parse_devices("ABC1 device model:Pixel")
        hub.enable(False)
        self.assertFalse(hub.devices)
        self.assertFalse(hub.timer.isActive())
        self.assertFalse(hub.allowed)
        hub.deleteLater()

    def test_session_lifecycle(self):
        hub = DeviceHub()
        hub.allowed = True
        hub.devices = parse_devices("ABC1 device model:Pixel")
        session = ScrcpySession(hub)
        self.addCleanup(session.deleteLater)
        self.addCleanup(hub.deleteLater)
        self.enterContext(patch("scrcpy.QProcess", FakeProcess))
        self.enterContext(patch("scrcpy.tool", side_effect=lambda name: name))
        self.enterContext(patch("scrcpy.preferences", return_value=DEFAULTS))
        self.enterContext(patch("scrcpy.make_toolbar", return_value=None))
        self.enterContext(patch.object(hub, "refresh"))
        session.start(hub.devices["ABC1"])
        first = session.proc
        self.assertTrue(DEFAULTS["control"])
        self.assertFalse(session.options["control"])
        first.launch()
        first.exit(2)
        self.assertTrue(session.retry.isActive())
        session.retry.stop()
        session.launch()
        second = session.proc
        self.assertIsNot(first, second)
        self.assertIn("--start-app=dev.idroid.panel", first.argv)
        self.assertIn("--prefer-text", first.argv)
        self.assertIn("--render-fit=stretched", first.argv)
        self.assertEqual(second.argv, first.argv)
        first.exit()
        self.assertIs(session.proc, second)
        second.launch()
        session.stop()
        self.assertIn("terminate", second.calls)
        second.exit(2)
        self.assertFalse(session.retry.isActive())
        session.start(hub.devices["ABC1"])
        session.proc.exit(2, QProcess.CrashExit)
        self.assertFalse(session.retry.isActive())
        self.assertIsNone(session.device)

    def test_pair_code_only_on_stdin(self):
        hub = DeviceHub()
        self.addCleanup(hub.deleteLater)
        hub.allowed = True
        self.enterContext(patch("scrcpy_devices.QProcess", FakeProcess))
        self.enterContext(patch("scrcpy_devices.tool", return_value="adb"))
        hub.wireless("pair", "192.168.1.2:33333", "012345")
        self.assertEqual(hub.action.argv, ["pair", "192.168.1.2:33333"])
        self.assertIn(b"012345\n", hub.action.calls)
        hub.enable(False)

    def test_launcher_and_toolbar(self):
        from tempfile import TemporaryDirectory
        from PySide6.QtCore import QSettings
        tmp = self.enterContext(TemporaryDirectory())
        settings = QSettings(tmp + "/phone.ini", QSettings.IniFormat)
        self.enterContext(patch("scrcpy_settings.store", return_value=settings))
        apply_style(self.app)
        self.addCleanup(set_theme, self.app, True)
        self.enterContext(patch.object(Launcher, "poll"))
        self.enterContext(patch.object(DeviceHub, "refresh"))
        self.enterContext(patch("scrcpy.QProcess", FakeProcess))
        self.enterContext(patch("scrcpy.tool", side_effect=lambda name: name))
        self.enterContext(patch("scrcpy.preferences", return_value=DEFAULTS))
        self.enterContext(patch("scrcpy.make_toolbar", return_value=None))
        w = Launcher("test", "http://127.0.0.1:8765", FakeSession, True)
        self.addCleanup(w.deleteLater)
        self.addCleanup(w.close)
        w.resize(1024, 768)
        w.show()
        w.sync(fixture())
        self.assertTrue(w.home.phone_button.isVisible())
        self.assertTrue(w.home.phone_button.isEnabled())
        w.home.device_button.click()
        self.assertIsNone(w.device_panel.findChild(PhoneSettings))
        w.device_panel.reject()
        self.assertTrue(w.home.phone_card.isHidden())
        w.home.phone_button.click()
        self.assertIsNone(w.device_panel)
        dialog = w.phone_dialog
        self.assertTrue(dialog.isWindow() and dialog.isVisible())
        self.assertEqual(dialog.windowTitle(), "手机投屏")
        self.assertTrue(dialog.page.usb_mode.isChecked())
        self.assertFalse(dialog.page.project.isEnabled())
        normal_size = dialog.size()
        dialog.zoom.click()
        self.assertGreaterEqual(dialog.width(), normal_size.width())
        dialog.zoom.click()
        self.assertEqual(dialog.size(), normal_size)
        dialog.page.debug_mode.click()
        dialog.page.code.setText("123456")
        dialog.minimize.click()
        self.assertFalse(dialog.isVisible())
        self.assertFalse(dialog.page.code.text())
        w.home.phone_button.click()
        self.assertIs(w.phone_dialog, dialog)
        self.assertTrue(dialog.isVisible())
        dialog.close_button.click()
        self.assertIsNone(w.phone_dialog)
        self.assertTrue(w.home.isVisible())
        w.home.phone_button.click()
        w.sync(fixture() | {"securityPolicy": SECURITY | {"scrcpy": False}})
        self.assertIsNone(w.phone_dialog)
        w.sync(fixture())
        w.phones.devices = parse_devices("ABC1 device model:Pixel_9")
        w.phones.changed.emit()
        self.assertTrue(w.home.phone_card.isVisible())
        with patch("main.preferences", return_value=DEFAULTS | {"preferred": "ABC1", "auto": True}):
            w.phone_arrived("NOT_SELECTED")
            self.assertFalse(w.busy)
            w.phone_arrived("ABC1")
            self.assertTrue(w.busy)
            active = w.phone.proc
            self.assertIn("--start-app=dev.idroid.panel", active.argv)
            w.phone_arrived("ABC1")
            self.assertIs(active, w.phone.proc)
            active.launch()
            w.sessions.home()
            w.connect_profile(w.data["profiles"][0])
            w.password_box.field.setText("test-only")
            w.password_box.go.click()
            self.assertIs(w.active_session, w.session)
            self.assertIs(active, w.phone.proc)
            active.exit()
            self.assertTrue(w.busy)
            w.cancel()
            self.assertFalse(w.busy)
        w.home.phone_button.click()
        panel = w.phone_dialog
        for light in (True, False):
            set_theme(self.app, light)
            self.app.processEvents()
            for idroid in (False, True):
                panel.page.mode.setCurrentIndex(panel.page.mode.findData(idroid))
                mode_size = panel.size()
                for mode in (panel.page.debug_mode, panel.page.network_mode, panel.page.usb_mode):
                    mode.click()
                    self.app.processEvents()
                    self.assertEqual(panel.size(), mode_size)
                    self.assertTrue(mode.isChecked())
                    self.assertGreaterEqual(mode.width(), mode.sizeHint().width())
                    self.assertGreaterEqual(mode.height(), mode.sizeHint().height())
                    self.assertEqual(panel.scroll.horizontalScrollBar().maximum(), 0)
                    if panel.screen().availableGeometry().height() >= 720:
                        self.assertEqual(panel.scroll.verticalScrollBar().maximum(), 0)
                    self.assertEqual(panel.page.preset.isVisible(), idroid)
                    self.assertEqual(panel.page.mirror.isVisible(), not idroid)
        self.assertIsNone(w.device_panel)
        self.assertTrue(panel.page.project.isEnabled())
        self.assertEqual(panel.page.project.text(), "启动 iDroid")
        panel.page.mode.setCurrentIndex(panel.page.mode.findData(False))
        self.assertEqual(panel.page.project.text(), "开始投屏")
        panel.page.project.click()
        self.assertIsNone(w.device_panel)
        self.assertTrue(w.busy)
        self.assertIs(w.active_session, w.phone)
        proc = w.phone.proc
        self.assertNotIn("--start-app=dev.idroid.panel", proc.argv)
        proc.launch()
        self.assertIsNone(w.phone_dialog)
        bar = SessionToolbar(w, "Pixel", "Scrcpy")
        keys = []
        bar.androidKey.connect(keys.append)
        next(b for b in bar.findChildren(QPushButton) if b.accessibleName() == "手机主页").click()
        self.assertEqual(keys, [3])
        self.assertLessEqual(bar.width(), 960)
        bar.shutdown()
        w.sync(fixture() | {"securityPolicy": SECURITY | {"scrcpy": False}})
        self.assertTrue(w.home.phone_button.isHidden())
        self.assertIn("terminate", proc.calls)
        proc.exit()
        self.assertFalse(w.busy)
        self.assertTrue(w.home.phone_card.isHidden())
