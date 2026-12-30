import unittest
from remote_control import operation


class RemoteTests(unittest.TestCase):
    def test_allowlist(self):
        for kind, value in (("shell", 0), ("volume", 101), ("volume", -1), ("volume", True)):
            with self.assertRaises(ValueError):
                operation(kind, value, {})
        self.assertEqual(operation("volume", 38, {})[1][-1], "38%")
        self.assertEqual(operation("shutdown", 0, {})[1][-1], "poweroff")
        self.assertEqual(operation("diagnose", 0, {"host":"pc", "port":3389})[1][-2:], ["pc", "3389"])
