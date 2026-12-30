import unittest
from unittest.mock import patch
import telemetry


class TelemetryTests(unittest.TestCase):
    def test_missing_and_valid(self):
        with patch.object(telemetry, "temperature", return_value="86.0 °C"), \
                patch.object(telemetry, "memory", return_value=(1, 4)), \
                patch.object(telemetry, "disk_usage", side_effect=OSError):
            sample = telemetry.sample()
            self.assertEqual(sample["温度"], "86.0")
            self.assertEqual(sample["内存占用"], "25.0%")
            self.assertNotIn("系统盘占用", sample)
