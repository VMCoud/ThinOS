"""Read the kernel USB topology, including each function of composite devices."""
from pathlib import Path
from dataclasses import dataclass
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QListWidget

from settings import Controls


def read(path, fallback=""):
    try:
        return path.read_text(errors="replace").strip() or fallback
    except OSError:
        return fallback


@dataclass(frozen=True)
class Peripheral:
    port: str
    name: str
    identifier: str
    classes: frozenset
    address: str

    @property
    def camera_id(self):
        return f"{self.identifier}@{self.port}"


def connected(root=Path("/sys/bus/usb/devices")):
    for node in sorted(root.glob("*-*")):
        if ":" in node.name or read(node / "authorized") == "0":
            continue
        try:
            vendor = int(read(node / "idVendor"), 16)
            product = int(read(node / "idProduct"), 16)
            bus = int(read(node / "busnum"))
            number = int(read(node / "devnum"))
        except ValueError:
            continue
        classes = frozenset(read(interface / "bInterfaceClass").lower()
                            for interface in node.glob("*:*"))
        name = read(node / "manufacturer") + " " + read(node / "product", "USB 设备")
        yield Peripheral(node.name, name.strip(), f"{vendor:04x}:{product:04x}",
                         classes, f"{bus:02x}:{number:02x}")


class Peripherals(Controls):
    def __init__(self):
        super().__init__("已连接的 USB 外设")
        self.listing = QListWidget()
        self.listing.setMinimumHeight(270)
        self.form.addRow(self.listing)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.last = None

    def showEvent(self, event):
        super().showEvent(event)
        self.timer.start(2000)

    def hideEvent(self, event):
        self.stop()
        super().hideEvent(event)

    def refresh(self):
        devices = list(connected())
        if devices == self.last:
            return
        self.last = devices
        self.listing.clear()
        for device in devices:
            self.listing.addItem(f"{device.name}   ·   {device.identifier}   ·   端口 {device.port}")
        self.note.setText(f"已连接 {len(devices)} 台设备，每 2 秒刷新")

    def stop(self):
        self.timer.stop()
        super().stop()
