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
                patch("redirection.shared_paths", return_value=["/media/user/USB"]):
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
        self.assertEqual(capabilities("WITH_PULSE=ON WITH_CUPS=ON WITH_LIBUSB=ON WITH_CLIENT=ON"), CHANNELS)
        self.assertFalse(capabilities("WITH_PULSE=ON CHANNEL_AUDIN=OFF WITH_CUPS=OFF"))
