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
