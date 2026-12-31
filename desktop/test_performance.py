"""Validate FreeRDP policies without opening a network connection."""
from dataclasses import replace
from itertools import product
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rdp_performance import PRESETS, Performance, config_path, load_performance


class PerformanceTests(unittest.TestCase):
    def test_multimon_and_scale(self):
        args = Performance(multimon=True, scale=150).arguments(True, True)
        self.assertIn("/multimon", args)
        self.assertIn("-dynamic-resolution", args)
        self.assertIn("/scale-desktop:150", args)
        with self.assertRaises(ValueError):
            Performance(scale=123)

    def test_stream_backoff(self):
        from moonlight import retry_settings
        original = {"bitrate": 40000, "fps": 120}
        self.assertEqual(retry_settings(original, 0), original)
        self.assertEqual(retry_settings(original, 2)["bitrate"], 10000)
        self.assertEqual(retry_settings({"bitrate": 500}, 3)["bitrate"], 500)
        self.assertEqual(original["bitrate"], 40000)

    def test_preview_config_location(self):
        state = Path("temp/thinos-preview.Abc12345")
        with patch.object(sys, "argv", ["main.py", "--viewer-file", str(state / "viewer.token"),
                                        "--windowed"]):
            self.assertEqual(config_path(), state / "rdp-performance.json")

    def test_defaults_and_profiles(self):
        balanced = Performance().arguments(True, True)
        self.assertFalse(any(arg.startswith(("/network:", "/gfx:")) for arg in balanced))
        self.assertIn("+dynamic-resolution", balanced)
        self.assertIn("-menu-anims", balanced)
        high = PRESETS["quality"].arguments(True, True)
        self.assertIn("/network:lan", high)
        self.assertIn("/gfx:RFX,AVC420,AVC444", high)
        self.assertIn("/sound:quality:high", high)
        fast = PRESETS["fast"].arguments(True, True)
        self.assertIn("/frame-ack:1", fast)
        self.assertIn("/gfx:RFX,AVC420", fast)
        self.assertIn("/sound:quality:dynamic,latency:50", fast)
        low = PRESETS["limited"].arguments(True, True)
        for flag in ("/network:broadband-low", "-fonts", "-wallpaper", "-menu-anims", "/timeout:15000"):
            self.assertIn(flag, low)

    def test_overrides_and_reconnect_limits(self):
        for preset, audio, h264, fonts, animations, retries in product(
                PRESETS.values(), (True, False), (True, False), (True, False), (True, False), (0, 3, 10)):
            value = replace(preset, fonts=fonts, animations=animations, retries=retries)
            args = value.arguments(audio, h264)
            self.assertEqual(len(set(args)), len(args))
            self.assertEqual(any(arg.startswith("/sound") for arg in args), audio)
            self.assertEqual("/audio-mode:2" in args, not audio)
            self.assertIn("+fonts" if fonts else "-fonts", args)
            self.assertIn("+menu-anims" if animations else "-menu-anims", args)
            if (fonts, animations) != (preset.fonts, preset.animations):
                self.assertFalse(any(arg.startswith("/network:") for arg in args))
            if not h264:
                self.assertNotIn("AVC", " ".join(args))
            self.assertEqual("+auto-reconnect" in args, retries > 0)
            self.assertEqual("-auto-reconnect" in args, retries == 0)
            limits = [arg for arg in args if arg.startswith("/auto-reconnect-max-retries:")]
            self.assertEqual(limits, [f"/auto-reconnect-max-retries:{retries}"] if retries else [])

    def test_invalid_local_settings_fall_back(self):
        with patch("rdp_performance.config_path") as path:
            for data in ("", "null", "[]", '{"mode":"x"}', '{"retries":true}', '{"retries":11}',
                         '{"retries":-1}', '{"dynamic":1}', '{"wallpaper":"/cert:ignore"}',
                         '{"extra":"-clipboard"}'):
                path.return_value.read_text.return_value = data
                self.assertEqual(load_performance(), Performance())
