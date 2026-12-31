"""Verify installer inputs and kiosk policy without touching the host OS."""
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "deploy"))
import image
import kiosk


class ImageTests(unittest.TestCase):
    def test_menus_and_integrity(self):
        with TemporaryDirectory() as directory:
            work = Path(directory)
            (work / "grub.cfg").write_text("menuentry 'Install' {}\n")
            (work / "grub.cfg").chmod(0o444)
            (work / "txt.cfg").write_text("label install\n")
            (work / "md5sum.txt").write_text("0" * 32 + "  ./boot/grub/grub.cfg\n")
            archive = work / "release.tgz"
            archive.write_bytes(b"release")
            files = image.customize(work, archive)
            manifest = files["md5sum.txt"].read_text()
            self.assertEqual(manifest.count("./boot/grub/grub.cfg"), 1)
            for name in ("boot/grub/grub.cfg", "isolinux/txt.cfg"):
                self.assertIn("file=/cdrom/thinos.cfg", files[name].read_text())
                self.assertIn(image.digest(files[name], "md5"), manifest)
            self.assertIn("label install", files["isolinux/txt.cfg"].read_text())
            self.assertIn("menuentry 'Install'", files["boot/grub/grub.cfg"].read_text())
            self.assertIn("/cdrom/thinos.tgz", image.PRESEED)
            for dependency in ("avahi-utils", "libsdl2-2.0-0", "libavcodec61", "libopus0", "libtinyxml2-11", "mesa-va-drivers"):
                self.assertIn(dependency, image.PRESEED)
            self.assertNotIn("partman", image.PRESEED)
            self.assertNotIn("passwd/", image.PRESEED)

    def test_graphical_offline(self):
        for menu in (image.BIOS, image.UEFI):
            self.assertIn("locale=zh_CN.UTF-8", menu)
            self.assertIn("/gtk/initrd.gz", menu)
        self.assertIn("use_mirror boolean false", image.OFFLINE)
        self.assertNotIn("partman", image.OFFLINE)

    def test_boot_theme(self):
        self.assertIn("plymouth", image.PACKAGES.split())
        for config in (image.PRESEED, image.OFFLINE):
            self.assertIn("deploy/boot.sh", config)
            self.assertNotIn("partman-auto", config)

    def test_separate_identities(self):
        self.assertNotEqual(kiosk.SERVER, kiosk.PANEL)
        self.assertIn("StateDirectoryMode=0700", kiosk.SERVICE)
        self.assertIn("User=" + kiosk.SERVER, kiosk.SERVICE)
        self.assertNotIn("admin.token", kiosk.SERVICE)
        self.assertIn("/run/thinos/seat.token", kiosk.SERVICE)
        self.assertIn("--autologin " + kiosk.PANEL, kiosk.AUTOLOGIN)

    def test_storage_policy(self):
        import runpy
        import sqlite3
        from contextlib import closing
        enabled = runpy.run_path(str(Path(kiosk.__file__).with_name("device-policy.py")))["storage_enabled"]
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.db"
            self.assertFalse(enabled(path))
            self.assertFalse(path.exists())
            with closing(sqlite3.connect(path)) as db:
                db.execute("CREATE TABLE settings (id INTEGER PRIMARY KEY, document BLOB)")
                for source, expected in [('{}', False), ('bad', False),
                                         ('{"securityPolicy":{"storage":1}}', False),
                                         ('{"securityPolicy":{"storage":true}}', True),
                                         ('{"securityPolicy":{"storage":false}}', False)]:
                    db.execute("INSERT OR REPLACE INTO settings VALUES (1,?)", (source,))
                    db.commit()
                    self.assertIs(enabled(path), expected)
        self.assertIn("polkit.Result.NO", kiosk.FILES[kiosk.POLICY_RULE])
        self.assertIn("SocketMode=0600", kiosk.FILES[kiosk.POLICY_SOCKET])
        self.assertIn("User=" + kiosk.SERVER, kiosk.FILES[kiosk.POLICY_SERVICE])

    def test_wrong_media_rejected(self):
        with TemporaryDirectory() as tmp:
            directory = Path(tmp)
            base = directory / "other.iso"
            base.write_bytes(b"wrong")
            with self.assertRaises(ValueError):
                image.build(base, directory, "unused")
            self.assertFalse((directory / image.ISO).exists())

    def test_kiosk_watchdog(self):
        self.assertIn("watch-server", kiosk.FILES[kiosk.WATCH_SERVICE])
        self.assertIn("Restart=always", kiosk.SERVICE)

    def test_enable_and_disable_in_fixture(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            unit, getty = root / "thinos.service", root / "autologin.conf"
            watch = root / "thinos-update.path"
            policy = root / "thinos-policy.socket"
            rule = root / "10-thinos-storage.rules"
            files = {watch: kiosk.FILES[kiosk.UPDATE_PATH], unit: kiosk.SERVICE, getty: kiosk.AUTOLOGIN, policy: kiosk.FILES[kiosk.POLICY_SOCKET],
                     rule: kiosk.FILES[kiosk.POLICY_RULE]}
            with patch.multiple(kiosk, ROOT=root, SCRIPT=Path(kiosk.__file__).resolve(),
                                UNIT=unit, GETTY=getty, POLICY_SOCKET=policy, UPDATE_PATH=watch, FILES=files), \
                    patch.object(os, "getuid", return_value=0, create=True), \
                    patch.object(os.path, "lexists", return_value=False), \
                    patch.object(os, "access", return_value=True), \
                    patch.object(kiosk, "account", return_value=None), \
                    patch.object(kiosk.subprocess, "run") as run, \
                    patch.object(kiosk, "verify_installation"):

                kiosk.configure(True)
                self.assertEqual(getty.read_text(), kiosk.AUTOLOGIN)
                self.assertIn(policy.name, run.call_args.args[0])
                self.assertIn(watch.name, run.call_args.args[0])
                self.assertTrue(rule.exists())
                with self.assertRaises(SystemExit):
                    getty.write_text("different")
                    kiosk.configure(False)
                self.assertTrue(unit.exists())
                getty.write_text(kiosk.AUTOLOGIN)
                kiosk.configure(False)
                self.assertFalse(getty.exists())
                self.assertFalse(rule.exists())
                self.assertFalse(policy.exists())
                self.assertFalse(watch.exists())
                run.assert_any_call(["systemctl", "disable", "--now", policy.name], check=True)
                self.assertFalse(unit.exists())
                self.assertTrue(run.called)


if __name__ == "__main__":
    unittest.main()
