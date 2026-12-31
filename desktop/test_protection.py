"""Exercise the watchdog without a live service or desktop."""
import os
import tempfile
import unittest
from unittest.mock import patch

import system_preferences as prefs


class ProtectionTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, THINOS_PREFS_DIR=directory))
        self.path = prefs.folder() / "system.json"

    def test_corrupt_preferences(self):
        prefs.write({"theme": "light"}, "backup.json")
        prefs.write({"theme": "dark"})
        self.path.write_bytes(b"{")
        self.assertEqual(prefs.read(), {"theme": "dark"})
        self.assertEqual(prefs.read("backup.json"), {"theme": "light"})

    def test_backup_disabled_and_missing(self):
        import protection as guard
        guard.configure(backup=False)
        prefs.write({"theme": "dark"})
        self.assertFalse((prefs.folder() / "automatic.json").exists())
        guard.configure(backup=True)
        guard.repair()
        self.path.unlink()
        self.assertEqual(prefs.read(), {"theme": "dark"})
        self.assertTrue(self.path.is_file())

    def test_preserve_invalid_and_manual(self):
        import protection as guard
        prefs.write({"layout": "gb"})
        guard.configure(heal=False)
        self.path.write_bytes(b"{")
        self.assertEqual(prefs.read(), {})
        self.assertEqual(self.path.read_bytes(), b"{")
        guard.repair()
        self.assertEqual(prefs.read(), {"layout": "gb"})
        self.assertTrue(guard.history())

    def test_invalid_backup(self):
        import protection as guard
        self.path.write_bytes(b"{")
        (prefs.folder() / "automatic.json").write_text('{"layout":"unsafe"}')
        self.assertEqual(prefs.read(), {})
        self.assertFalse(guard.repair())
        self.assertEqual(self.path.read_bytes(), b"{")

    def test_full_disk(self):
        import protection as guard
        prefs.write({"theme": "light"})
        with patch("os.fsync", side_effect=OSError("full")):
            with self.assertRaises(OSError):
                prefs.write({"theme": "dark"})
        self.assertEqual(prefs.read(), {"theme": "light"})
        with patch("shutil.disk_usage", return_value=(1000, 980, 20)):
            self.assertTrue(guard.disk_status()[1])

    def test_watchdog(self):
        import protection as guard
        with guard.Watchdog() as watch:
            start = watch.last
            self.assertFalse(watch.check(start + 44))
            watch.writer.send(b"1")
            self.assertFalse(watch.check(start + 45))
            self.assertIn("桌面", watch.check(start + 91))
            guard.configure(heal=False)
            self.assertFalse(watch.check(start + 95))

    def test_stability_requires_continuous_heartbeats(self):
        import protection as guard
        guard.failure("桌面异常退出")
        with guard.Watchdog() as watch:
            start = watch.last
            for elapsed in (0, 35, 62):
                watch.writer.send(b"1")
                watch.check(start + elapsed)
            self.assertEqual(guard.failures(), 1)
            for elapsed in range(64, 126, 2):
                watch.writer.send(b"1")
                watch.check(start + elapsed)
            self.assertEqual(guard.failures(), 0)

    def test_service_timeout(self):
        import protection as guard
        watch = guard.ServiceWatch()
        start = watch.last
        with patch("protection.server_responds", side_effect=[False, True, False, False]):
            self.assertFalse(watch.stalled(start + 10))
            self.assertFalse(watch.stalled(start + 40))
            self.assertFalse(watch.stalled(start + 50))
            self.assertTrue(watch.stalled(start + 85))

    def test_backoff_and_history(self):
        import protection as guard
        delays = [guard.failure("测试故障") for _ in range(6)]
        self.assertEqual(delays, sorted(delays))
        self.assertTrue(guard.safe_mode())
        guard.stable()
        self.assertFalse(guard.safe_mode())
        for _ in range(40):
            guard.record("测试")
        self.assertLessEqual(len(guard.history()), 30)

    def test_reset_keeps_network_and_backup(self):
        import protection
        values = {"theme": "dark", "wake": {}, "recovery": None}
        prefs.write(values)
        protection.reset_preferences(True)
        self.assertEqual(prefs.read(), {"wake": {}, "recovery": None})
        self.assertEqual(prefs.read("backup.json"), values)

    def test_failure_count_does_not_cross_boot(self):
        import protection
        with patch("protection.boot_id", return_value="first"):
            protection.failure("failure")
            self.assertEqual(protection.failures(), 1)
        with patch("protection.boot_id", return_value="next"):
            self.assertEqual(protection.failures(), 0)
