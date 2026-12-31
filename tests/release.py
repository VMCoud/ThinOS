"""Exercise the release CLI under -O, using only disposable fixtures."""
from pathlib import Path
import hashlib
import io
import runpy
import subprocess
import sys
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ReleaseTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "release"
        self.archive = self.out / "ThinOS-linux-amd64.tar.gz"
        for f in ("deploy/protect.sh", "deploy/manager.py", "deploy/update.py", "deploy/device-policy.py", "README.md", "deploy/start", "deploy/preview.sh", "deploy/smoke.py",
                  "deploy/ROLLBACK.sh", "deploy/package.py", "deploy/kiosk.py", "deploy/admin.py"):
            self.write(f, (ROOT / f).read_bytes())
        for source in (ROOT / "deploy/plymouth").iterdir():
            self.write("deploy/plymouth/" + source.name, source.read_bytes())
        self.write("deploy/boot.sh", (ROOT / "deploy/boot.sh").read_bytes())
        self.write("deploy/build-stream.sh", (ROOT / "deploy/build-stream.sh").read_bytes())
        for source in (ROOT / "stream").iterdir():
            if source.is_file():
                self.write("stream/" + source.name, source.read_bytes())
        for source in (ROOT / "desktop").glob("*.py"):
            self.write("desktop/" + source.name, source.read_bytes())
        self.write("web/dist/index.html", b'<script src="/assets/main.js"></script>'
                   b'<link rel="stylesheet" href="/assets/main.css">')
        for asset in ("main.js", "main.css", "unused.js", "admin.token"):
            self.write("web/dist/assets/" + asset, b"fixture")
        self.elf(62)
        self.write("release/thinos-stream", (self.out / "thinosd").read_bytes())
        self.write("release/scrcpy", (self.out / "thinosd").read_bytes() + b"auto-fit")
        script = self.root / "deploy/package.py"
        source = script.read_bytes()
        for name, digest in runpy.run_path(str(script))["MOONLIGHT"].items():
            data = name.encode()
            self.write("release/" + name, data)
            source = source.replace(digest.encode(), hashlib.sha256(data).hexdigest().encode())
        settings = runpy.run_path(str(script))
        name = settings["ANDROID"]
        self.bundle = self.out / (name + ".tar.gz")
        with tarfile.open(self.bundle, "w:gz") as bundle:
            for part in ("scrcpy", "adb", "scrcpy-server", "scrcpy.png", "disconnected.png", "LICENSE", "scrcpy.1"):
                item = tarfile.TarInfo(name + "/" + part)
                item.size = len(part)
                bundle.addfile(item, io.BytesIO(part.encode()))
        source = source.replace(settings["ANDROID_SHA256"].encode(),
                                hashlib.sha256(self.bundle.read_bytes()).hexdigest().encode())
        script.write_bytes(source)

    def write(self, name, data):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def elf(self, machine):
        header = bytearray(64)
        header[:6] = b"\x7fELF\x02\x01"
        header[18:20] = machine.to_bytes(2, "little")
        self.write("release/thinosd", header)

    def invoke(self):
        return subprocess.run([sys.executable, "-I", "-O", self.root / "deploy/package.py",
                               self.out], capture_output=True)

    def reject(self):
        self.assertNotEqual(self.invoke().returncode, 0)
        self.assertEqual({p.name for p in self.out.iterdir()}, {"thinosd", "thinos-stream", "scrcpy", "MoonlightSrc.tar.gz", self.bundle.name})

    def test_scrcpy_integrity(self):
        self.write("release/scrcpy", b"unexpected")
        self.reject()

    def test_android_integrity(self):
        self.bundle.write_bytes(b"unexpected")
        self.reject()

    def test_client_integrity(self):
        self.write("release/thinos-stream", b"unexpected")
        self.reject()

    def test_source_integrity(self):
        self.write("release/MoonlightSrc.tar.gz", b"unexpected")
        self.reject()

    def test_architecture(self):
        self.elf(183)
        self.reject()

    def test_missing_main(self):
        (self.root / "desktop/main.py").unlink()
        self.reject()

    def test_missing_referenced_js(self):
        (self.root / "web/dist/assets/main.js").unlink()
        self.reject()

    def test_failed_validation_then_retry_and_no_overwrite(self):
        self.write("deploy/start", b"# bad\r\n")
        self.reject()
        self.write("deploy/start", b"syntax error!\n")
        self.reject()
        self.write("deploy/start", (ROOT / "deploy/start").read_bytes())
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stderr)
        original = self.archive.read_bytes()
        with tarfile.open(self.archive) as tar:
            self.assertIn("ThinOS-linux/desktop/software.py", tar.getnames())
            self.assertIn("ThinOS-linux/deploy/boot.sh", tar.getnames())
            for name in ("thinos.script", "thinos.plymouth", "logo.png", "dot.png", "track.png", "white.png"):
                self.assertIn("ThinOS-linux/deploy/plymouth/" + name, tar.getnames())
            self.assertIn("ThinOS-linux/deploy/protect.sh", tar.getnames())
            self.assertIn("ThinOS-linux/desktop/protection.py", tar.getnames())
            self.assertEqual(tar.getmember("ThinOS-linux/deploy/start").mode, 0o755)
            self.assertEqual(tar.getmember("ThinOS-linux/deploy/kiosk.py").mode, 0o755)
            self.assertEqual(tar.getmember("ThinOS-linux/thinos-stream").mode, 0o755)
            self.assertEqual(tar.getmember("ThinOS-linux/android/scrcpy").mode, 0o755)
            self.assertEqual(tar.extractfile("ThinOS-linux/android/scrcpy").read(),
                             (self.out / "scrcpy").read_bytes())
            self.assertEqual(tar.getmember("ThinOS-linux/android/adb").mode, 0o755)
            self.assertTrue(tar.getmember("ThinOS-linux/android/scrcpy-server").isfile())
            self.assertTrue(tar.getmember("ThinOS-linux/stream/host.cpp").isfile())
            self.assertNotIn("ThinOS-linux/Moonlight.AppImage", tar.getnames())
            self.assertTrue(tar.getmember("ThinOS-linux/deploy/device-policy.py").isfile())
            self.assertEqual(tar.getnames()[0], "ThinOS-linux/VERSION")
            self.assertTrue(tar.getmember("ThinOS-linux/deploy/update.py").isfile())
            for module in ("remote_devices", "telemetry", "diagnostics", "remote_control", "peripherals", "usb", "printer", "camera", "hardware", "monitor",
                           "security", "redirection", "quick_panel", "network", "audio", "display", "bluetooth", "input_devices",
                           "system_settings", "system_preferences", "maintenance",
                           "power", "device_policy", "moonlight", "moonlight_pair", "moonlight_settings", "moonlight_host",
                           "moonlight_discovery", "moonlight_library", "scrcpy", "scrcpy_settings", "scrcpy_devices",
                           "cursor_theme", "session_manager"):
                self.assertTrue(tar.getmember(f"ThinOS-linux/desktop/{module}.py").isfile())
            self.assertTrue(tar.getmember("ThinOS-linux/deploy/admin.py").isfile())
            self.assertTrue(tar.getmember("ThinOS-linux/desktop/settings.py").isfile())
            self.assertTrue(tar.getmember("ThinOS-linux/desktop/rdp_performance.py").isfile())
            self.assertFalse(any(n.endswith(("unused.js", ".token")) or "/test_" in n
                                 for n in tar.getnames()))
        self.assertNotEqual(self.invoke().returncode, 0)
        self.assertEqual(original, self.archive.read_bytes())


if __name__ == "__main__":
    unittest.main()
