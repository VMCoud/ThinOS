"""Local-only Moonlight fixtures. Never launch a client or access a paired host."""
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent))
from PySide6.QtCore import QCoreApplication, QEvent, QProcess
from PySide6.QtWidgets import QApplication

from config_api import check
from moonlight import MoonlightSession
from moonlight_settings import PRESETS, arguments, defaults, preset
from moonlight_pair import StreamDialog, applications
from test_session import FakeProcess


class Client(FakeProcess):
    output = b""

    def readAllStandardOutput(self):
        output, self.output = self.output, b""
        return output


class MoonlightTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        if sys.platform == "win32":
            from PySide6.QtGui import QFontDatabase
            if not QFontDatabase.families():
                from test_desktop import application
                cls.app = application()

    def setUp(self):
        self.profile = dict(id="testmoon", host="pc.test", name="工作站", moonlight=defaults())
        for module in ("moonlight", "moonlight_pair"):
            self.enterContext(patch(module + ".QProcess", Client))
            self.enterContext(patch(module + ".client", return_value="fixture"))
        self.enterContext(patch("moonlight.make_toolbar", return_value=None))

    def tearDown(self):
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)

    def test_options_and_strict_fields(self):
        for name in PRESETS:
            options = defaults() | preset(name) | {"app": "Office Desktop"}
            args = arguments("pc.test", options)
            self.assertEqual(args[:3], ["stream", "pc.test", "Office Desktop"])
            self.assertNotIn("--no-quit-after", args)
            self.assertIn("--no-vsync" if name == "极速响应" else "--vsync", args)
            self.assertEqual(args[args.index("--bitrate")+1], str(options["bitrate"]))
        for invalid in (dict(app="-v"), dict(app="a\nb"), dict(width=721), dict(fps=True),
                        dict(bitrate=10), dict(hdr=True, codec="H.264"), dict(pin="1234")):
            with self.assertRaises(ValueError):
                arguments("pc.test", defaults() | invalid)
        config = dict(profiles=[self.profile], revision=1, autoConnect=True, delay=0, defaultId="testmoon")
        check(config)
        self.profile["username"] = "a"
        with self.assertRaises(ValueError):
            check(config)

    def test_pair_list_and_cancel(self):
        dialog = StreamDialog(None, "pc.test", defaults())
        dialog.pair.click()
        pair = dialog.proc
        self.assertEqual(pair.argv, ["pair", "pc.test"])
        pair.launch()
        pair.output = b"PIN 0427\n"
        pair.readyReadStandardOutput.emit()
        self.assertIn("0427", dialog.note.text())
        pair.exit()
        self.assertNotIn("0427", dialog.note.text())
        query = dialog.proc
        self.assertEqual(query.argv, ["list", "pc.test"])
        query.launch()
        query.output = "桌面\nDesign Studio\n".encode()
        query.exit()
        self.assertEqual(dialog.apps.count(), 2)
        dialog.apps.setCurrentIndex(1)
        dialog.preset.setCurrentText("极速响应")
        dialog.apply_preset()
        self.assertEqual(dialog.options()["fps"], 120)
        self.assertEqual(dialog.options()["app"], "Design Studio")
        dialog.picker.setEditText("other.test")
        self.assertEqual(dialog.apps.count(), 0)
        self.assertEqual(dialog.apps.currentText(), "Design Studio")
        dialog.refresh.click()
        proc = dialog.proc
        dialog.reject()
        self.assertIn("kill", proc.calls)
        self.assertIsNone(dialog.proc)
        with self.assertRaises(ValueError):
            applications(b"--bad\n")

    def test_bad_pin_and_cancel(self):
        dialog = StreamDialog(None, "pc.test", defaults())
        dialog.pair.click()
        proc = dialog.proc
        proc.launch()
        proc.output = b"PIN 0427!"
        proc.readyReadStandardOutput.emit()
        text = dialog.note.text()
        dialog.reject()
        self.assertNotIn("0427", text)
        self.assertIn("kill", proc.calls)
        self.assertFalse(dialog.note.text())
        self.assertFalse(dialog.pin_buffer)

    def test_card_state_during_stream(self):
        from home import Home
        home = Home()
        with patch("moonlight_host.client", side_effect=ValueError):
            home.configure(dict(profiles=[self.profile], defaultId="testmoon"))
        card = home.cards[0]
        session = MoonlightSession()
        session.streaming.connect(home.set_streaming)
        session.start(self.profile)
        proc = session.proc
        proc.launch()
        proc.output = b"CONNECTED\n"
        proc.readyReadStandardOutput.emit()
        card.probe.changed.emit("已配对")
        self.assertEqual(card.status, "串流中")
        proc.exit(75)
        self.assertEqual(card.status, "已配对")
        session.stop()

    def test_live_toolbar_metrics(self):
        from session_toolbar import SessionToolbar
        endpoint = ("pc.test · Desktop\n请求  1920×1080  60 FPS  20 Mbps\n"
                    "编码  auto    解码  auto    性能统计  Ctrl+Alt+Shift+S")
        bar = SessionToolbar(None, endpoint, "Moonlight")
        session = MoonlightSession()
        with patch("moonlight.make_toolbar", return_value=bar):
            session.start(self.profile)
            proc = session.proc
            proc.launch()
            proc.output = b"CONNECTED\nSTATS 60 3 VA-API 0\n"
            proc.readyReadStandardOutput.emit()
        bar.show()
        self.assertEqual(bar.summary.text(), "60 FPS  ·  3 ms")
        self.assertIn("VA-API", bar.summary.toolTip())
        self.assertIsNone(bar.overlay)
        bar.info.click()
        self.assertIn("VA-API", bar.detail.text())
        self.assertLessEqual(bar.panel.height(), 155)
        width = bar.width()
        proc.output = b"STATS 119 -1 CPU 1\n"
        proc.readyReadStandardOutput.emit()
        self.assertIn("119 FPS", bar.summary.text())
        self.assertIn("CPU", bar.detail.text())
        self.assertTrue(bar.overlay.isVisible())
        self.assertEqual(bar.width(), width)
        proc.output = b"STATS 59 2 CPU 1 2300 4 21000\n"
        proc.readyReadStandardOutput.emit()
        self.assertIn("2.30 ms", bar.detail.text())
        self.assertIn("21.00 Mbps", bar.detail.text())
        bar.set_monitor_allowed(False)
        self.assertFalse(bar.overlay.isVisible())
        self.assertNotIn("Mbps    替换", bar.detail.text())
        bar.show_stats(90, 1, "CPU", True)
        self.assertFalse(bar.overlay.isVisible())
        bar.set_monitor_allowed(True)
        bar.home.click()
        proc.output = b"STATS 59 1 CPU 0\n"
        proc.readyReadStandardOutput.emit()
        self.assertTrue(bar.confirm.isVisible())
        self.assertFalse(bar.overlay.isVisible())
        proc.exit()

    def test_two_streams_retry_independently(self):
        from main import Launcher
        from test_desktop import FakeSession, fixture
        with patch.object(Launcher, "poll"):
            w = Launcher("test", "http://127.0.0.1:8765", FakeSession, True)
        self.addCleanup(w.deleteLater)
        self.addCleanup(w.close)
        other = self.profile | {"id": "testmoon2", "host": "other.test"}
        self.profile["moonlight"]["reconnect"] = True
        w.sync(fixture() | {"profiles": [self.profile, other], "defaultId": self.profile["id"]})
        w.connect_profile(self.profile)
        first = w.active_session
        first.proc.launch()
        first.connected()
        w.sessions.home()
        w.connect_profile(other)
        second = w.active_session
        self.assertIsNot(first, second)
        second.proc.launch()
        second.connected()
        first.proc.exit(75)
        self.assertEqual(w.home.cards[0].status, "重连中")
        self.assertEqual(w.home.cards[1].status, "串流中")
        self.assertIs(w.active_session, second)
        second.proc.exit()
        first.stop()

    def test_native_status_and_pairing_errors(self):
        session = MoonlightSession()
        done = []
        status = []
        session.finished.connect(done.append)
        session.status.connect(status.append)
        session.start(self.profile)
        proc = session.proc
        proc.launch()
        for part in (b"CONNE", b"CTED\n"):
            proc.output = part
            proc.readyReadStandardOutput.emit()
        self.assertIn("串流中", status[-1])
        proc.exit(65)
        self.assertIn("配对", done[-1])
        self.assertFalse(session.timer.isActive())

    def test_retry_then_cancel(self):
        session = MoonlightSession()
        done = []
        session.finished.connect(done.append)
        session.start(self.profile)
        for attempt in range(4):
            proc = session.proc
            proc.launch()
            proc.exit(75)
            if attempt < 3:
                self.assertEqual(session.timer.interval(), 2000 << attempt)
                session.timer.stop()
                session.timer.timeout.emit()
        self.assertEqual(len(done), 1)
        session.start(self.profile)
        session.proc.launch()
        session.proc.exit(75)
        self.assertTrue(session.timer.isActive())
        session.stop()
        self.assertFalse(session.timer.isActive())
        self.assertEqual(done[-1], "")

    def test_disabled_audio_and_reconnect(self):
        self.profile["moonlight"].update(audio=False, reconnect=False)
        session = MoonlightSession()
        session.start(self.profile)
        proc = session.proc
        self.assertIn("--no-audio", proc.argv)
        proc.launch()
        proc.exit(75)
        self.assertFalse(session.timer.isActive())
        self.assertIsNone(session.profile)

    def test_crash_does_not_trigger_transport_retry(self):
        session = MoonlightSession()
        session.start(self.profile)
        session.proc.launch()
        session.proc.exit(75, QProcess.CrashExit)
        self.assertFalse(session.timer.isActive())
        self.assertIsNone(session.profile)

    def test_normal_exit_and_missing_client(self):
        session = MoonlightSession()
        done = []
        session.finished.connect(done.append)
        session.start(self.profile)
        session.proc.launch()
        session.proc.exit()
        self.assertFalse(session.timer.isActive())
        with patch("moonlight.client", side_effect=ValueError("missing")):
            session.start(self.profile)
        self.assertEqual(done, ["串流已结束", "missing"])
