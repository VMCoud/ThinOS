import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication
from monitor import Monitor, counters, memory, temperature, rates


class MonitorTests(unittest.TestCase):
    def test_gateway_quality_below_one_ms(self):
        from monitor import NetworkQuality
        from unittest.mock import patch
        from PySide6.QtCore import QProcess
        app = QApplication.instance() or QApplication([])
        page = NetworkQuality([])
        self.addCleanup(app.sendPostedEvents, None, QEvent.DeferredDelete)
        self.addCleanup(page.deleteLater)
        page.host = "192.0.2.1"
        with patch.object(page.process, "readAllStandardOutput", return_value=b"time=0.234 ms"):
            page.received(0, QProcess.NormalExit)
        self.assertIn("0.23 ms", page.note.text())

    def test_quality_and_hardware(self):
        from monitor import quality, latency, hardware_metrics
        self.assertEqual(latency("64 bytes from 192.0.2.1: time=0.234 ms"), 0.234)
        self.assertEqual(quality([10, 14, None, 12]), (12, 25, 4))
        self.assertEqual(quality([None, None]), (None, 100, None))
        self.assertEqual(quality([]), (None, None, None))
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, value in [("drm/card0/gt_cur_freq_mhz", "350"), ("net/eth0/speed", "1000"),
                                ("net/eth0/statistics/rx_errors", "3"), ("net/eth0/statistics/tx_errors", "0")]:
                path = root/name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(value)
            values = hardware_metrics("eth0", root)
            self.assertIn("350 MHz", values[0])
            self.assertIn("1000 Mbps", values[1])
            self.assertEqual(values[2], "3 / 0")
            self.assertEqual(values[3], "—")

    def test_rates_and_resets(self):
        first = counters("cpu 1 1 1 7 0 0 0 0 1", "lo: 1 0 0 0 0 0 0 0 2\neth0: 4 0 0 0 0 0 0 0 8")
        second = counters("cpu 3 1 1 15 0 0 0 0 3", "eth0: 250004 0 0 0 0 0 0 0 125008")
        usage, down, up = rates(first, second, 2)
        self.assertAlmostEqual(usage, 20)
        self.assertEqual((down, up), (1, 0.5))
        self.assertEqual(rates(second, first, 1), (None, 0, 0))
        self.assertEqual(rates(first, counters("", ""), 0), (None, None, None))

    def test_memory_and_sensor(self):
        self.assertIsNone(memory(""))
        self.assertEqual(memory("MemTotal: 1024 kB\nMemAvailable: 100 kB"), (924*1024, 1024*1024))
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            zone = root / "thermal/thermal_zone0"
            zone.mkdir(parents=True)
            (zone / "type").write_text("x86_pkg_temp")
            (zone / "temp").write_text("42300")
            self.assertEqual(temperature(root), "42.3 °C")

    def test_monitor_stops_when_hidden(self):
        app = QApplication.instance() or QApplication([])
        panel = Monitor()
        panel.show()
        self.assertTrue(panel.timer.isActive())
        panel.refresh()
        panel.refresh()
        app.processEvents()
        self.assertEqual(len(panel.history.samples), 2)
        panel.hide()
        self.assertFalse(panel.timer.isActive())
        panel.deleteLater()
        app.sendPostedEvents(None, QEvent.DeferredDelete)
