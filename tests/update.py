"""Isolated signed package and rollback fixtures. No system service changes."""
from pathlib import Path
import io
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch
from cryptography.exceptions import InvalidSignature

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "deploy"))
import update


class UpdateTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        update.generate(self.root)
        self.public = (self.root / "release.pub").read_bytes()

    def archive(self, extra=None):
        archive = self.root / "test.tar.gz"
        with tarfile.open(archive, "w:gz") as output:
            files = ["VERSION", "desktop/main.py", "web/dist/index.html", "deploy/start",
                     "deploy/kiosk.py", "deploy/update.py", "thinosd", "thinos-stream"]
            if extra:
                files.append(extra)
            for name in files:
                item = tarfile.TarInfo("ThinOS-linux/" + name)
                item.size = 2
                output.addfile(item, io.BytesIO(b"v2"))
        target = self.root / "upgrade.ready"
        update.sign(self.root / "release.key", archive, target)
        return target.read_bytes()

    def test_official_release(self):
        version = "a" * 40
        archive = self.root / "release.tar.gz"
        with tarfile.open(archive, "w:gz") as target:
            entry = tarfile.TarInfo("ThinOS-linux/VERSION")
            entry.size = len(version)
            target.addfile(entry, io.BytesIO(version.encode()))
        signed = self.root / "signed"
        update.sign(self.root / "release.key", archive, signed)
        with self.assertRaises(InvalidSignature):
            update.signed_version(signed.read_bytes())
        with patch.object(update, "OFFICIAL", self.public):
            self.assertEqual(update.signed_version(signed.read_bytes()), version)

    def test_signature(self):
        data = self.archive()
        self.assertEqual(update.extract(data, self.public, self.root / "new"), "v2")
        with self.assertRaises(InvalidSignature):
            update.extract(data + b"x", self.public, self.root / "bad")
        self.assertFalse((self.root / "bad").exists())

    def test_traversal(self):
        with self.assertRaises(ValueError):
            update.extract(self.archive("../escape"), self.public, self.root / "new")
        self.assertFalse((self.root / "escape").exists())

    def test_preserve_previous_installation(self):
        app = self.root / "app"
        app.mkdir()
        (app / "VERSION").write_text("old")
        self.archive()

        def simulate_swap(left, right):
            temporary = self.root / "intermediate"
            left.rename(temporary)
            right.rename(left)
            temporary.rename(right)

        with patch.object(update, "exchange", side_effect=simulate_swap), \
                patch.object(update, "wait_ready", return_value=True), \
                patch.object(update.os, "O_NOFOLLOW", 0, create=True), \
                patch.object(update.os, "O_NONBLOCK", 0, create=True):
            update.install(app, self.root, self.root / "release.pub", lambda: None)
        self.assertEqual((app / "VERSION").read_text(), "v2")
        backups = list(self.root.glob(".app-previous-*/candidate/VERSION"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_text(), "old")

    def test_health_failure(self):
        calls = []
        with patch.object(update, "exchange", side_effect=lambda a,b: calls.append("swap")):
            self.assertFalse(update.activate("old", "candidate", lambda: calls.append("start"), lambda: False))
        self.assertEqual(calls, ["swap", "start", "swap", "start"])

    @unittest.skipUnless(sys.platform == "linux", "Linux renameat2")
    def test_real_swap(self):
        app = self.root / "app"
        app.mkdir()
        (app / "VERSION").write_text("old")
        self.archive()
        with patch.object(update, "wait_ready", return_value=False):
            update.install(app, self.root, self.root / "release.pub", lambda: None)
        self.assertEqual((app / "VERSION").read_text(), "old")


if __name__ == "__main__":
    unittest.main()
