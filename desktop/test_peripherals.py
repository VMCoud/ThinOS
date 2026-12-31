import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication

from peripherals import connected
from printer import queues
from camera import cameras
from usb import Storage, shared_paths, volumes


class PeripheralTests(unittest.TestCase):
    def test_usb_topology_and_removal(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            device = root / "2-1"
            # Windows cannot create sysfs interface names such as 2-1:1.0.
            iface = device / "interface"
            glob = Path.glob

            def interfaces(path, pattern):
                if path == device and pattern == "*:*":
                    return iter([iface])
                return glob(path, pattern)

            self.enterContext(patch.object(Path, "glob", interfaces))
            iface.mkdir(parents=True)
            (iface / "bInterfaceClass").write_text("0e")
            for key, value in dict(idVendor="A001", idProduct="0001", busnum="2", devnum="17").items():
                (device / key).write_text(value)
            item, = connected(root)
            self.assertEqual(item.camera_id, "a001:0001@2-1")
            self.assertEqual(item.address, "02:11")
            self.assertEqual(item.identifier, "a001:0001")
            self.assertEqual(item.classes, {"0e"})
            (device / "authorized").write_text("0")
            self.assertFalse(list(connected(root)))

    def test_mount_paths(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "usb1/block"
            node = root / "sda1"
            node.mkdir(parents=True)
            (node / "dev").write_text("8:1")
            (node / "size").write_text("2048")
            mounts = root / "mountinfo"
            mounts.write_text(r"23 3 8:1 / /media/seat/U\040Disk rw - ext4 /dev/sda1 rw")
            volume, = volumes(root, mounts)
            self.assertEqual(volume, ("/dev/sda1", 1048576, "/media/seat/U Disk"))
            with patch("usb.volumes", return_value=[volume, ("x", 1, "/"), ("y", 1, "/media/a,b")]), \
                    patch("usb.os.path.ismount", return_value=True), \
                    patch("usb.os.path.realpath", side_effect=lambda p: p):
                self.assertEqual(list(shared_paths()), [volume[2]])

    def test_removed_volume(self):
        app = QApplication.instance() or QApplication([])
        widget = Storage()
        with patch("usb.volumes", return_value=[("/dev/sda1", 1024, "")]):
            widget.refresh()
        with patch("usb.volumes", return_value=[]), patch.object(widget, "run") as run:
            widget.mount.click()
            run.assert_not_called()
        widget.deleteLater()
        app.sendPostedEvents(None, QEvent.DeferredDelete)

    def test_camera_and_printer_selection(self):
        self.assertEqual(list(queues("printer Office is idle.\nprinter -x bad")), ["Office"])
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for i in range(2):
                node = root / f"video{i}"
                node.mkdir()
                (node / "index").write_text(str(i))
            self.assertEqual(list(cameras(root)), [("video0", "/dev/video0")])
