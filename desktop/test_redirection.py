"""Offline FreeRDP policy and configuration tests."""
import unittest
from unittest.mock import patch

from device_policy import SECURITY
from config_api import check
from peripherals import Peripheral
from redirection import EMPTY, capabilities, redirect_args

ALL = dict.fromkeys(SECURITY, True)
CHANNELS = {"usb", "drive", "microphone", "printer"}
PROFILE = dict(id="office01", name="办公", host="pc", port=3389, username="user", domain="",
               audio=True, clipboard=True)


class RedirectionTests(unittest.TestCase):
    def test_validate(self):
        config = dict(revision=1, defaultId="", autoConnect=False, delay=5, profiles=[PROFILE])
        check(config)
        check(config | {"securityPolicy": SECURITY})
        for bad in (None, {}, SECURITY | {"storage": 1}, SECURITY | {"unknown": True}):
            with self.assertRaises(ValueError):
                check(config | {"securityPolicy": bad})
        for bad in (None, {}, EMPTY | {"drive": 1}, EMPTY | {"usb": "auto"},
                    EMPTY | {"usb": "1234:abcd,addr:01:02"}, EMPTY | {"usb": None}):
            with self.assertRaises(ValueError):
                check(config | {"profiles": [PROFILE | {"redirect": bad}]})

    def test_restrictions(self):
        profile = PROFILE | {"redirect": dict(microphone=True, printer=True, camera=True,
                                             drive=True, usb="0123:abcd")}
        self.assertEqual(redirect_args(profile, SECURITY, set()), ["/clipboard:files-to:off"])
        self.assertEqual(redirect_args(profile, SECURITY | {"clipboard": False}, set()), ["-clipboard"])
        with self.assertRaises(ValueError):
            redirect_args(profile, ALL, set())
        camera = Peripheral("1-1", "Cam", "1111:2222", {"0e", "01"}, "01:0a")
        vendor = Peripheral("1-2", "Device", "0123:abcd", {"ff"}, "01:0b")
        with patch("redirection.connected", return_value=[camera, vendor]), \
                patch("usb.shared_paths", return_value=["/media/user/USB"]):
            self.assertEqual(redirect_args(profile, ALL, CHANNELS),
                             ["+clipboard", "/microphone", "/printer", "/drive:USB1,/media/user/USB",
                              "/usb:addr:01:0a#01:0b"])
            with self.assertRaises(ValueError):
                redirect_args(profile, ALL | {"microphone": False}, CHANNELS)
            self.assertFalse(any(a.startswith("/drive") for a in
                                 redirect_args(profile, ALL | {"files": False}, CHANNELS)))

    def test_no_raw_storage_or_hid(self):
        profile = PROFILE | {"redirect": EMPTY | {"usb": "0123:abcd"}}
        for classes in ({"03"}, {"08"}, {"ff", "03"}, set()):
            device = Peripheral("1-2", "Device", "0123:abcd", classes, "01:0b")
            with patch("redirection.connected", return_value=[device]), self.assertRaises(ValueError):
                redirect_args(profile, ALL, CHANNELS)

    def test_build_flags(self):
        self.assertEqual(capabilities("WITH_PULSE=ON WITH_CUPS=ON WITH_LIBUSB=ON WITH_CLIENT=ON"), CHANNELS | {"pulse"})
        self.assertNotIn("microphone", capabilities("WITH_PULSE=ON CHANNEL_AUDIN=OFF WITH_CUPS=OFF"))

    def test_debian_static_usb(self):
        flags = "WITH_CLIENT_CHANNELS=ON WITH_CHANNELS=ON"
        with patch("redirection.static_usb", return_value=True):
            self.assertIn("usb", capabilities(flags))
            self.assertNotIn("usb", capabilities(flags + " CHANNEL_URBDRC=OFF"))

    def test_named_devices_respect_policy(self):
        from redirection import grants
        options = EMPTY | {"source": "mic", "queue": "Office", "microphone": True, "printer": True,
                           "cameraId": "1234:abcd@1-2", "camera": True, "sink": "hdmi"}
        profile = PROFILE | {"redirect": options, "audio": False}
        self.assertEqual(grants(profile, SECURITY), {"clipboard": True})
        self.assertEqual(redirect_args(profile, SECURITY, set()), ["/clipboard:files-to:off"])
        old = grants(PROFILE | {"redirect": EMPTY | {"printer": True}}, ALL)
        self.assertFalse(old.items() <= grants(profile | {'audio': True}, ALL).items())

    def test_selected_devices(self):
        cameras = [Peripheral("1-1", "Front", "abab:1234", {"0e"}, "01:02"),
                   Peripheral("1-2", "Back", "abab:1234", {"0e"}, "01:03")]
        options = EMPTY | dict(camera=True, cameraId="abab:1234@1-2", printer=True, queue="Office")
        profile = PROFILE | {"redirect": options}
        with patch("redirection.connected", return_value=cameras):
            args = redirect_args(profile, ALL, CHANNELS)
            self.assertIn("/usb:addr:01:03", args)
            self.assertIn("/printer:Office", args)
            cameras.pop()
            with self.assertRaises(ValueError):
                redirect_args(profile, ALL, CHANNELS)
        for bad in ({"queue": "Office,default"}, {"source": "output.monitor"},
                    {"sink": "abc,dev:x"}, {"cameraId": "abab:1234@*"}):
            with self.assertRaises(ValueError):
                redirect_args(PROFILE | {"redirect": EMPTY | bad}, ALL, CHANNELS)

    def test_serial_mapping(self):
        from redirection import grants
        device = "1a86-5523-pci_1-0"
        other = "0403-6001-pci_2-0"
        serial = ["COM3=" + device, "COM99=" + other]
        profile = PROFILE | {"redirect": EMPTY | {"serial": serial}}
        self.assertNotIn("serial", grants(profile, SECURITY))
        self.assertEqual(redirect_args(profile, ALL, {"serial"})[-2:], [
            "/serial:COM3,/dev/serial/thinos/" + device,
            "/serial:COM99,/dev/serial/thinos/" + other])
        with self.assertRaises(ValueError):
            redirect_args(profile, ALL, set())
        for bad in (None, 1, [serial[0], "COM5=" + device], [serial[0], "COM3=" + other],
                    ["COM0=" + device], ["COM100=" + device], ["COM1=../../ttyS0"], [None]):
            with self.assertRaises(ValueError):
                grants(PROFILE | {"redirect": EMPTY | {"serial": bad}}, ALL)
        with self.assertRaises(ValueError):
            grants(profile | {"redirect": profile["redirect"] | {"usb": "1A86:5523"}}, ALL)

    def test_serial_summary(self):
        from session_toolbar import serial_summary
        mappings = tuple(f"COM{i}=1a86-5523-usb_{i}-0" for i in range(1, 100))
        ports = {"1a86-5523-usb_1-0": "CH341 · ttyUSB0"}
        lines = serial_summary(mappings, ports)
        self.assertLessEqual(len(lines), 5)
        self.assertIn("CH341", lines[0])
        self.assertIn("99", lines[-1])
        self.assertIn("等待插入", serial_summary(mappings[:1], {})[0])

    def test_serial_access(self):
        profile = PROFILE | {"redirect": EMPTY | {"serial": ["COM3=1a86-5523-pci_1-0"]}}
        with patch("pathlib.Path.exists", return_value=True), patch("os.access", return_value=False):
            with self.assertRaisesRegex(ValueError, "权限"):
                redirect_args(profile, ALL, {"serial"})

    def test_serial_channel(self):
        with patch("redirection.static_serial", return_value=True):
            self.assertIn("serial", capabilities("WITH_CLIENT_CHANNELS=ON"))
            self.assertNotIn("serial", capabilities("WITH_CLIENT_CHANNELS=ON CHANNEL_SERIAL=OFF"))
