"""Offline tests. Even the real QProcess checks use only local test executables."""

import os
import sys
import unittest
from unittest.mock import patch

from PySide6.QtCore import QEventLoop, QPoint, QProcess, QRect, QTimer
from PySide6.QtWidgets import QApplication, QWidget

import session
import session_toolbar
from rdp_performance import Performance, PRESETS

PROFILE = dict(id="d1aa68ef", name="办公电脑", host="pc.example.test", port=3389,
               username="alice", domain="", audio=True, clipboard=False)
SECRET = " 测试 /cert:ignore $ ! "


class FakeProcess(QProcess):
    """Keep the actual Qt signal and ownership model without launching anything."""

    def __init__(self, parent):
        super().__init__(parent)
        self.calls = []
        self.phase = self.ProcessState.NotRunning

    def setStandardOutputFile(self, path):
        self.stdout_path = path

    def setStandardErrorFile(self, path):
        self.stderr_path = path

    def state(self):
        return self.phase

    def start(self, program, args):
        self.program_path, self.argv = program, args
        self.phase = self.ProcessState.Starting
        self.calls.append("start")

    def launch(self):
        self.phase = self.ProcessState.Running
        self.started.emit()

    def write(self, data):
        self.calls.append(bytes(data))
        return len(data)

    def closeWriteChannel(self):
        self.calls.append("close")

    def terminate(self):
        self.calls.append("terminate")

    def kill(self):
        self.calls.append("kill")

    def exit(self, code=0, status=QProcess.ExitStatus.NormalExit):
        self.phase = self.ProcessState.NotRunning
        self.finished.emit(code, status)


class SessionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.session = session.Session()
        self.messages, self.results = [], []
        self.session.status.connect(self.messages.append)
        self.session.finished.connect(self.results.append)
        self.enterContext(patch.object(session, "QProcess", FakeProcess))
        self.performance = self.enterContext(patch.object(session, "load_performance",
                                                          return_value=Performance()))
        # Only toolbar tests should create windows, even on an X11 host.
        self.enterContext(patch.object(session, "make_toolbar", return_value=None))

    def start(self, **changes):
        self.session.start(PROFILE | changes, SECRET)
        return self.session.findChildren(FakeProcess)[-1]

    def tearDown(self):
        self.assertNotIn(SECRET, repr(self.messages + self.results))
        self.session.deleteLater()

    def test_password_only_once_through_stdin(self):
        with patch.dict(os.environ, FREERDP_ASKPASS="unused"):
            proc = self.start()
        self.assertEqual(proc.program_path, "/usr/bin/xfreerdp3")
        self.assertFalse(proc.processEnvironment().contains("FREERDP_ASKPASS"))
        self.assertEqual(proc.stdout_path, QProcess.nullDevice())
        self.assertEqual(proc.stderr_path, QProcess.nullDevice())
        self.assertEqual(proc.calls, ["start"])
        self.assertNotIn(SECRET, " ".join(proc.argv))
        self.assertFalse(any(a.startswith(("/p:", "/d:", "/microphone")) for a in proc.argv))
        for arg in ("/v:pc.example.test:3389", "/u:alice", "/cert:deny", "/sec:nla",
                    "/from-stdin:force", "+auto-reconnect", "/auto-reconnect-max-retries:3",
                    "-clipboard", "/sound:quality:dynamic", "/f"):
            self.assertIn(arg, proc.argv)
        proc.launch()
        self.assertEqual(proc.calls, ["start", SECRET.encode() + b"\n", "close"])
        self.assertTrue(self.messages)
        self.assertFalse(self.results)
        proc.exit()
        self.assertEqual(self.results, [""])

    def test_usb_permission_and_removal(self):
        from peripherals import Peripheral
        from redirection import EMPTY
        self.session.security["usb"] = True
        self.session.channels = {"usb"}
        options = EMPTY | {"usb": "1234:abcd"}
        device = Peripheral("1-2", "USB", options["usb"], {"ff"}, "01:11")
        with patch("redirection.connected", return_value=[device]), patch("os.access", return_value=False):
            self.session.start(PROFILE | {"redirect": options}, SECRET)
            self.assertIsNone(self.session.proc)
            self.assertIn("权限", self.results[-1])
        with patch("redirection.connected", return_value=[device]), patch("os.access", return_value=True), \
                patch.object(session, "make_toolbar", session_toolbar.SessionToolbar):
            proc = self.start(redirect=options)
            proc.launch()
            bar = self.session.toolbar
            bar.info.click()
            self.assertNotIn("已变化", bar.detail.text())
            self.assertTrue(bar.device_timer.isActive())
        with patch("redirection.connected", return_value=[]):
            bar.device_timer.timeout.emit()
            self.assertIn("已变化", bar.detail.text())
        proc.exit()
        self.assertFalse(bar.device_timer.isActive())

    def test_named_audio(self):
        from redirection import EMPTY
        self.session.security["microphone"] = True
        self.session.channels = {"microphone", "pulse"}
        proc = self.start(redirect=EMPTY | dict(sink="hdmi", microphone=True, source="mic"))
        self.assertIn("/sound:sys:pulse,dev:hdmi,quality:dynamic", proc.argv)
        self.assertIn("/microphone:sys:pulse,dev:mic", proc.argv)
        proc.exit()

    def test_clipboard_file_policy(self):
        from device_policy import SECURITY
        self.session.security = SECURITY
        proc = self.start(clipboard=True)
        self.assertIn("/clipboard:files-to:off", proc.argv)
        self.assertNotIn("+clipboard", proc.argv)
        proc.exit()

    def test_domain_and_redirection(self):
        proc = self.start(host="192.0.2.10", port=65535, username="张三", domain="ACME",
                          audio=False, clipboard=True)
        for arg in ("/v:192.0.2.10:65535", "/u:张三", "/d:ACME", "/clipboard:files-to:off", "/audio-mode:2"):
            self.assertIn(arg, proc.argv)
        self.assertFalse(any(arg.startswith("/sound") for arg in proc.argv))
        proc.launch()
        proc.exit()

    def test_invalid_input_never_launches(self):
        cases = {
            "host": ["", "bad..test", "x" * 64, "a." * 127 + "x", "-pc", "pc-",
                     "例子.test", "pc:3389", "[::1]", "pc /cert:ignore", "pc\n", "pc,port",
                     "127.0.0.256", "010.0.0.1", "127.1", None],
            "port": [True, 0, -1, 65536, "3389", 1.2],
            "username": [None, "", "/cert:ignore", "-clipboard", "a,b", "a/b", "a\\b",
                         "a:b", "a b", "a\x00", "a\x7f", "u" * 129],
            "domain": ["/cert:ignore", "A,B", "A\n", "a" * 65, False],
            "audio": ["false"], "clipboard": [1],
        }
        for key, values in cases.items():
            for value in values:
                with self.subTest(key=key, value=value):
                    self.session.start(PROFILE | {key: value}, SECRET)
                    self.assertEqual(len(self.results), 1)
                    self.assertTrue(self.results.pop())
        for password in ("", "a\nb", "a\rb", "\x00", "\ud800", "字" * 200, None):
            self.session.start(PROFILE, password)
            self.assertEqual(len(self.results), 1)
            self.assertTrue(self.results.pop())
        self.assertFalse(self.session.findChildren(FakeProcess))

    def test_launch_error_then_reuse_ignores_stale_events(self):
        first = self.start()
        first.errorOccurred.emit(QProcess.ProcessError.FailedToStart)
        self.assertIn("freerdp3-x11", self.results[0])
        self.assertEqual(first.calls, ["start"])
        second = self.start(username="user@dept.test")
        first.exit(1)
        second.launch()
        second.exit()
        self.assertEqual(self.results[1:], [""])

    def test_stop_while_starting_never_writes(self):
        proc = self.start()
        self.session.stop()
        proc.launch()
        self.assertIn("terminate", proc.calls)
        self.assertFalse(any(isinstance(c, bytes) for c in proc.calls))
        proc.exit(15, QProcess.ExitStatus.CrashExit)
        self.assertEqual(self.results, [""])

    def test_cancel_busy_and_force_kill(self):
        proc = self.start()
        proc.launch()
        self.session.start(PROFILE, "never used")
        self.assertEqual(self.session.findChildren(FakeProcess), [proc])
        self.session.stop()
        self.session.stop()
        self.assertEqual(proc.calls.count("terminate"), 1)
        timer = self.session.findChild(QTimer)
        self.assertTrue(timer.isActive())
        timer.timeout.emit()
        self.assertEqual(proc.calls.count("kill"), 1)
        proc.errorOccurred.emit(QProcess.ProcessError.Crashed)
        proc.exit(9, QProcess.ExitStatus.CrashExit)
        self.assertFalse(timer.isActive())
        self.session.stop()
        self.assertEqual(self.results, [""])

    def test_write_failure_aborts_without_retry(self):
        proc = self.start()
        proc.write = lambda data: -1
        proc.launch()
        self.assertIn("kill", proc.calls)
        proc.exit(9, QProcess.ExitStatus.CrashExit)
        self.assertIn("密码", self.results[0])
        self.assertEqual(len(self.results), 1)

    def test_exit_mapping_and_no_auto_retry(self):
        for code, hint in ((0, ""), (1, ""), (2, ""), (11, ""), (132, "密码"), (135, "锁定"),
                           (140, "地址"), (143, "证书"), (147, "网络"), (154, "密码"), (255, "255")):
            with self.subTest(code=code):
                proc = self.start()
                proc.launch()
                proc.exit(code)
                self.assertEqual(len(self.results), 1)
                result = self.results.pop()
                if hint:
                    self.assertIn(hint, result)
                else:
                    self.assertEqual(result, "")
                self.assertEqual(proc.calls.count("start"), 1)
                self.assertFalse(any(t.isActive() for t in self.session.findChildren(QTimer)))

    def test_crash_completes_once(self):
        proc = self.start()
        proc.launch()
        proc.errorOccurred.emit(QProcess.ProcessError.Crashed)
        proc.exit(1, QProcess.ExitStatus.CrashExit)
        self.assertEqual(len(self.results), 1)
        self.assertIn("异常", self.results[0])

    def launch_toolbar(self):
        with patch.object(session, "make_toolbar", session_toolbar.SessionToolbar):
            proc = self.start()
            proc.launch()
        return proc, self.session._toolbar

    def test_codec_probe_and_mode_at_launch(self):
        with patch.object(FakeProcess, "readAllStandardOutput",
                          return_value=b"Build configuration: WITH_GFX_H264=ON WITH_FFMPEG=ON"):
            self.session._probe_codecs()
            probe = self.session.findChildren(FakeProcess)[-1]
            self.assertEqual(probe.argv, ["/buildconfig"])
            probe.exit()
        self.performance.return_value = PRESETS["quality"]
        proc, bar = self.launch_toolbar()
        self.assertIn("/gfx:RFX,AVC420,AVC444", proc.argv)
        bar.info.click()
        self.assertIn("高清画质", bar.detail.text())
        proc.exit()
        self.performance.return_value = Performance(retries=0, dynamic=False)
        proc = self.start()
        self.assertIn("-dynamic-resolution", proc.argv)
        self.assertIn("-auto-reconnect", proc.argv)
        proc.launch()
        proc.exit(132)
        self.assertEqual(proc.calls.count("start"), 1)

    def test_session_bar_controls_and_panels(self):
        proc, bar = self.launch_toolbar()
        rect = QRect(-960, 0, 960, 704)
        bar._follow(QPoint(rect.center().x(), 0), rect)
        self.assertLessEqual(bar.width(), 540)
        self.assertLessEqual(bar.height(), 70)
        for item in [bar.home, bar.info, bar.disconnect, *bar.volume]:
            self.assertEqual(item.focusPolicy(), session_toolbar.Qt.NoFocus)
            self.assertTrue(item.accessibleName() and item.toolTip())
            self.assertFalse(item.icon().isNull())
        initial = bar.width()
        bar.info.click()
        self.assertTrue(bar.detail.isVisible())
        for light in (False, True):
            bar.apply_theme(light)
            self.assertTrue(bar.detail.isVisible())
            self.assertEqual(bar.width(), initial)
            self.assertTrue(bar.mask().contains(bar.panel.geometry().center()))
        bar.info.click()
        self.assertTrue(bar.detail.isHidden())
        bar.home.click()
        self.assertTrue(bar.confirm.isVisible())
        self.assertGreaterEqual(bar.confirm.height(), 34)
        bar.cancel.click()
        self.assertTrue(bar.confirm.isHidden())
        self.assertNotIn("terminate", proc.calls)
        proc.exit()

    def test_preview_invalidated_on_reconnect(self):
        from session_manager import Entry
        entry = Entry({"name": "test"})
        entry.window = 41
        entry.preview = object()
        entry.set_window(0)
        self.assertIsNone(entry.preview)

    def test_confirmation_uses_current_accent(self):
        from PySide6.QtGui import QColor
        from visual import colors

        self.addCleanup(self.app.setProperty, "accent", self.app.property("accent"))
        bar = session_toolbar.SessionToolbar(None, "host")
        self.addCleanup(bar.shutdown)
        for light in (True, False):
            for accent in ("purple", "green", "orange", "blue"):
                self.app.setProperty("accent", accent)
                bar.apply_theme(light)
                image = bar.confirm.grab().toImage()
                fill = image.pixelColor(image.width() // 2, round(5 * image.devicePixelRatio()))
                self.assertEqual(fill.hue(), QColor(colors(light)["selected"]).hue())

    def test_background_toolbar_ignores_hot_edge(self):
        bar = session_toolbar.SessionToolbar(None, "host", "Moonlight")
        self.addCleanup(bar.shutdown)
        bar.set_foreground(False)
        bar.show_stats(60, 1, "CPU", True)
        self.assertFalse(bar.poll.isActive())
        self.assertFalse(bar.overlay and bar.overlay.isVisible())
        bar.set_foreground(True)
        self.assertTrue(bar.poll.isActive())

    def test_toolbar_mask_has_opaque_edges(self):
        bar = session_toolbar.SessionToolbar(None, "host", "Moonlight")
        self.addCleanup(bar.shutdown)
        bar.show()
        for expanded in (False, True):
            if expanded:
                bar.info.click()
            image = bar.grab().toImage()
            mask = bar.mask()
            self.assertFalse(mask.contains(QPoint(0, 0)))
            for surface in ([bar.strip, bar.panel] if expanded else [bar.strip]):
                rect = surface.geometry()
                self.assertFalse(mask.contains(rect.topLeft()))
                for y in range(rect.top(), rect.bottom() + 1):
                    x = next(x for x in range(rect.left(), rect.right()) if mask.contains(QPoint(x, y)))
                    pixel = image.pixelColor(x, y)
                    self.assertEqual(pixel.alpha(), 255, (x, y))
                    self.assertGreater(pixel.lightness(), 140, (x, y))

    def test_long_stats_fit_and_clear_on_revocation(self):
        bar = session_toolbar.SessionToolbar(None, "host", "Moonlight")
        self.addCleanup(bar.shutdown)
        bar.set_monitor_allowed(True)
        width = bar.width()
        bar.show_stats(144, 2147483647, "CPU", False)
        summary = bar.summary
        self.assertLessEqual(summary.fontMetrics().horizontalAdvance(summary.text()), summary.contentsRect().width())
        self.assertEqual(summary.toolTip(), "144 FPS  ·  2147483647 ms")
        self.assertEqual(bar.width(), width)
        bar.set_monitor_allowed(False)
        self.assertFalse(summary.toolTip())
        self.assertEqual(summary.text(), "Moonlight")

    def test_long_session_name_fits_detail(self):
        host = "x" * 253
        bar = session_toolbar.SessionToolbar(None, host, "Moonlight")
        self.addCleanup(bar.shutdown)
        bar.show()
        bar.info.click()
        metrics = bar.detail.fontMetrics()
        lines = metrics.horizontalAdvance(host) // bar.detail.width() + 1
        self.assertGreaterEqual(bar.detail.height(), lines * metrics.lineSpacing())

    def test_volume_retry_clears_error_and_reads_level(self):
        with patch.object(session_toolbar, "QProcess", FakeProcess):
            proc, bar = self.launch_toolbar()
        bar.show()
        with patch.object(session_toolbar.os, "access", return_value=True):
            bar.volume[0].click()
            bar.mixer.exit(1)
            self.assertTrue(bar.detail.isVisible())
            bar.volume[0].click()
            bar.mixer.exit()
            self.assertTrue(bar.panel.isHidden())
            self.assertEqual(bar.reader.argv[0], "get-volume")
        proc.exit()

    def test_toolbar_live_audio_grant(self):
        from PySide6.QtWidgets import QWidget
        from device_policy import DEFAULTS
        owner = QWidget()
        self.addCleanup(owner.deleteLater)
        owner.open_device = lambda: None
        owner.data = {"devicePolicy": DEFAULTS | {"audio": False}}
        bar = session_toolbar.SessionToolbar(owner, "host")
        self.addCleanup(bar.shutdown)
        bar.show()
        bar.set_audio_allowed(True)
        bar.strip.layout().activate()
        self.assertGreaterEqual(bar.strip.width(), bar.strip.sizeHint().width())

    def test_toolbar_denied_audio(self):
        bar = session_toolbar.SessionToolbar(None, "host")
        self.addCleanup(bar.shutdown)
        bar.set_audio_allowed(False)
        self.assertTrue(bar.sound_group.isHidden())
        with patch.object(session_toolbar, "volume_command") as command:
            bar.volume[1].click()
            command.assert_not_called()
        bar.set_audio_allowed(True)
        self.assertFalse(bar.sound_group.isHidden())

    def test_volume_levels_and_mute(self):
        self.assertEqual(session_toolbar.volume_level("Volume: 0.52 [MUTED]"), 52)
        self.assertEqual(session_toolbar.volume_level("Volume: 1.05"), 105)
        self.assertEqual(session_toolbar.volume_level("front-left: 32768 / 50% / -18 dB"), 50)
        self.assertIsNone(session_toolbar.volume_level("device offline"))

    def test_hidden_hotspot_and_info(self):
        proc, bar = self.launch_toolbar()
        rect = QRect(-1280, -100, 1280, 800)
        self.assertFalse(bar.isVisible())
        bar._follow(rect.topLeft(), rect)
        self.assertFalse(bar.isVisible())
        bar._follow(QPoint(rect.center().x(), rect.top()), rect)
        self.assertTrue(bar.isVisible())
        self.assertEqual(bar.y(), rect.top())
        self.assertLessEqual(abs(bar.geometry().center().x() - rect.center().x()), 1)
        bar.info.click()
        self.assertIn("pc.example.test:3389", bar.detail.text())
        self.assertNotIn(SECRET, bar.detail.text())
        bar._follow(rect.bottomRight(), rect)
        self.assertTrue(bar.dismiss.isActive())
        bar._follow(bar.geometry().center(), rect)
        self.assertFalse(bar.dismiss.isActive())
        bar._follow(rect.bottomRight(), rect)
        bar.dismiss.timeout.emit()
        self.assertFalse(bar.isVisible())
        proc.exit(147)
        self.assertFalse(bar.poll.isActive())
        self.assertIn("网络", self.results[0])

    def test_home_waits_for_exit(self):
        owner = QWidget()
        self.session.setParent(owner)
        proc, bar = self.launch_toolbar()
        bar.home.click()
        self.assertFalse(bar.confirm.isHidden())
        self.assertNotIn("terminate", proc.calls)
        bar.confirm.click()
        self.assertEqual(proc.calls.count("terminate"), 1)
        self.assertFalse(owner.isVisible())
        self.assertFalse(self.results)
        proc.exit(15, QProcess.CrashExit)
        self.assertTrue(owner.isVisible())
        self.assertEqual(self.results, [""])
        owner.close()
        self.session.setParent(None)

    def test_disconnect_and_stale_toolbar(self):
        proc, bar = self.launch_toolbar()
        bar.disconnect.click()
        bar.disconnect.click()
        self.assertEqual(proc.calls.count("terminate"), 1)
        self.assertFalse(bar.poll.isActive())
        self.assertFalse(self.results)
        proc.exit(147)
        second, new_bar = self.launch_toolbar()
        bar.leave.emit(True)
        self.assertNotIn("terminate", second.calls)
        self.assertTrue(new_bar.poll.isActive())
        second.exit()
        self.assertEqual(self.results, ["", ""])

    def test_mixer_errors_do_not_end_session(self):
        with patch.object(session_toolbar, "QProcess", FakeProcess):
            proc, bar = self.launch_toolbar()
        bar.show()
        with patch.object(session_toolbar.os, "access", return_value=False):
            bar.volume[0].click()
            self.assertIn("缺少", bar.detail.text())
        with patch.object(session_toolbar.os, "access", return_value=True):
            bar.volume[2].click()
            self.assertEqual(bar.mixer.program_path, "/usr/bin/wpctl")
            self.assertEqual(bar.mixer.argv[-1], "5%+")
            bar.mixer.errorOccurred.emit(QProcess.FailedToStart)
            self.assertTrue(bar.volume[2].isEnabled())
            self.assertIn("失败", bar.detail.text())
        bar.mixer.phase = QProcess.NotRunning
        with patch.object(session_toolbar.os, "access", side_effect=[False, True]):
            bar.volume[1].click()
            self.assertEqual(bar.mixer.program_path, "/usr/bin/pactl")
            self.assertEqual(bar.mixer.argv, ["set-sink-mute", "@DEFAULT_SINK@", "toggle"])
            bar.timeout.timeout.emit()
            self.assertIn("kill", bar.mixer.calls)
            bar.mixer.exit(9, QProcess.CrashExit)
        self.assertFalse(self.results)
        proc.exit()

    def test_toolbar_creation_cancelled(self):
        proc = self.start()
        bar = session_toolbar.SessionToolbar(None, "test")

        def create(*args):
            self.session.stop()
            return bar

        with patch.object(session, "make_toolbar", create):
            proc.launch()
        self.assertFalse(bar.poll.isActive())
        self.assertIsNone(self.session._toolbar)
        self.assertIn("断开", self.messages[-1])
        proc.exit()

    def test_abort_does_not_kill_replacement_during_hide(self):
        first, bar = self.launch_toolbar()
        shutdown = bar.shutdown

        def replace():
            shutdown()
            first.exit()
            self.start().launch()

        with patch.object(bar, "shutdown", replace):
            first.errorOccurred.emit(QProcess.WriteError)
        second = self.session._proc
        self.assertNotIn("kill", second.calls)
        second.exit()

    def test_volume_completion_preserves_newer_controls(self):
        with patch.object(session_toolbar, "QProcess", FakeProcess):
            proc, bar = self.launch_toolbar()
        bar.show()
        with patch.object(session_toolbar.os, "access", return_value=True):
            for button in (bar.home, bar.info):
                bar.volume[0].click()
                button.click()
                bar.mixer.exit()
                self.assertTrue(bar.volume[0].isEnabled())
                if button is bar.home:
                    self.assertTrue(bar.confirm.isVisible())
                else:
                    self.assertIn(PROFILE["host"], bar.detail.text())
        proc.exit()

    def test_cursor_outside_screens_dismisses_toolbar(self):
        proc, bar = self.launch_toolbar()
        bar.show()
        with patch.object(session_toolbar, "QApplication") as app:
            app.screenAt.return_value = None
            bar._track()
        self.assertTrue(bar.dismiss.isActive())
        proc.exit()

    def test_stop_during_start_timeout_then_failure(self):
        proc = self.start()
        self.session.stop()
        self.assertTrue(self.session._kill_timer.isActive())
        self.session._kill_timer.timeout.emit()
        self.assertIn("kill", proc.calls)
        proc.errorOccurred.emit(QProcess.FailedToStart)
        self.assertEqual(self.results, [""])
        self.assertFalse(self.session._kill_timer.isActive())

    def test_stop_status_reentry_never_terminates_new_session(self):
        first = self.start()
        first.launch()

        def replace(message):
            if "正在断开" in message:
                first.exit()
                self.start().launch()

        self.session.status.connect(replace)
        self.session.stop()
        second = self.session._proc
        self.assertNotIn("terminate", second.calls)
        second.exit()
        self.assertEqual(self.results, ["", ""])

    def test_sync_launch_exception_clears_session(self):
        with patch.object(FakeProcess, "start", side_effect=OSError(SECRET)):
            self.session.start(PROFILE, SECRET)
        self.assertEqual(self.results, [session._LAUNCH_ERROR])
        self.assertFalse(self.session._pending)
        proc = self.start()
        proc.launch()
        proc.exit()
        self.assertEqual(self.results[-1], "")

    def test_toolbar_failure_aborts_once(self):
        proc = self.start()
        with patch.object(session, "make_toolbar", side_effect=RuntimeError(SECRET)):
            proc.launch()
        self.assertIn("kill", proc.calls)
        self.assertFalse(self.results)
        proc.exit(9, QProcess.CrashExit)
        self.assertEqual(len(self.results), 1)
        self.assertIn("工具栏", self.results[0])

    def test_asynchronous_pipe_error_removes_toolbar(self):
        proc, bar = self.launch_toolbar()
        proc.errorOccurred.emit(QProcess.WriteError)
        self.assertFalse(bar.poll.isActive())
        self.assertIn("kill", proc.calls)
        proc.exit(9, QProcess.CrashExit)
        self.assertEqual(self.results, [session._PIPE_ERROR])

    def test_real_qprocess_pipe_and_eof(self):
        class Reader(QProcess):
            def start(self, program, args):
                # No remote client, no secret in the test command line either.
                code = ("import sys; data=sys.stdin.buffer.read(); "
                        "sys.exit(0 if len(data)>1 and data.endswith(b'\\n') "
                        "and data.count(b'\\n')==1 else 42)")
                super().start(sys.executable, ["-I", "-B", "-c", code])

        with patch.object(session, "QProcess", Reader):
            self.run_local()
        self.assertEqual(self.results, [""])

    def test_real_qprocess_failed_start(self):
        class Missing(QProcess):
            def start(self, program, args):
                super().start(os.path.join(sys.executable, "not-a-program"), [])

        with patch.object(session, "QProcess", Missing):
            self.run_local()
        self.assertEqual(len(self.results), 1)
        self.assertIn("freerdp3-x11", self.results[0])

    def run_local(self):
        loop = QEventLoop()
        watchdog = QTimer(loop)
        watchdog.setSingleShot(True)
        watchdog.timeout.connect(loop.quit)
        self.session.finished.connect(loop.quit)
        watchdog.start(5000)
        self.session.start(PROFILE, SECRET)
        if not self.results:
            loop.exec()
        self.assertTrue(watchdog.isActive(), "QProcess did not complete")
        watchdog.stop()


if __name__ == "__main__":
    unittest.main()
