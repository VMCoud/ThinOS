import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication
from monitor import Monitor, counters, memory, temperature, rates


class MonitorTests(unittest.TestCase):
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
