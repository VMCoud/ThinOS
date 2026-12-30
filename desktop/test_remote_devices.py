import unittest
from unittest.mock import patch

import remote_devices as remote


class RemoteDeviceTests(unittest.TestCase):
    def test_unavailable_targets(self):
        with patch.object(remote, "volumes", return_value=[("/dev/sda", 9, "/")]), patch.object(remote, "run") as run:
            with self.assertRaises(ValueError):
                remote.execute(dict(Kind="storage", Params=dict(target="/dev/sda", action="unmount")))
            run.assert_not_called()

    def test_input_level(self):
        with patch.object(remote, "audio_list", return_value=[["mic", "mic"]]), patch.object(remote, "run") as run:
            remote.execute(dict(Kind="sound", Value=42, Params=dict(type="source", target="mic", action="volume")))
            run.assert_called_once_with("pactl", "set-source-volume", "mic", "42%")

    def test_display_timeout(self):
        mode = "DP-1 connected 1920x1080+0+0 normal\n   1920x1080 60.00* 50.00\n"
        with patch.object(remote, "run", return_value=mode) as run, patch.object(remote, "confirmed", return_value=False):
            self.assertFalse(remote.screen(dict(target="DP-1", size="1920x1080", rate="50.00", rotate="left")))
            self.assertIn("60.00", run.call_args.args)
            self.assertIn("normal", run.call_args.args)

    def test_network_trial(self):
        active = {"eth0": ("eth0", "uid", "/org/freedesktop/NetworkManager/Devices/1")}
        for keep in (True, False):
            with patch.object(remote, "interfaces", return_value=(active, {})), \
                    patch.object(remote, "confirmed", return_value=keep), \
                    patch.object(remote, "run", side_effect=['o "/org/freedesktop/NetworkManager/Checkpoint/1"',
                                                           "", "uid", "", ""]) as run:
                self.assertEqual(remote.network("ipv4", dict(target="eth0", action="auto"), ""), keep)
                self.assertIn("CheckpointDestroy" if keep else "CheckpointRollback", run.call_args.args)
                self.assertEqual(any("connection" in c.args for c in run.call_args_list), keep)
