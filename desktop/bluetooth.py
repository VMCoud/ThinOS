"""BlueZ device discovery and pairing."""
import re

from PySide6.QtWidgets import QComboBox

from settings import Controls
from visual import button


def discovered(output):
    for line in output.splitlines():
        match = re.fullmatch(r"Device ((?:[a-fA-F0-9]{2}:){5}[a-fA-F0-9]{2}) (.+)", line)
        if match:
            yield match[2], match[1]


class Bluetooth(Controls):
    def __init__(self):
        super().__init__("蓝牙")
        self.actions(button("开启", lambda: self.run("bluetoothctl", ["power", "on"])),
                     button("关闭", lambda: self.run("bluetoothctl", ["power", "off"])),
                     button("扫描 8 秒", self.scan))
        self.devices = QComboBox()
        self.devices.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.form.addRow("附近及已配对设备", self.devices)
        self.actions(button("配对", lambda: self.action("pair")),
                     button("连接", lambda: self.action("connect")),
                     button("断开", lambda: self.action("disconnect")),
                     button("移除", lambda: self.action("remove")))
        self.devices.activated.connect(self.info)

    def scan(self):
        # BlueZ ends a timed scan with a nonzero exit code on some versions.
        self.run("bluetoothctl", ["--timeout", "8", "scan", "on"],
                 lambda *_: self.refresh(), 11000)

    def refresh(self):
        self.run("bluetoothctl", ["devices"], self.loaded)

    def loaded(self, ok, output):
        previous = self.devices.currentData()
        self.devices.clear()
        if ok:
            for name, addr in discovered(output):
                self.devices.addItem(f"{name}  ·  {addr}", addr)
            self.devices.setCurrentIndex(max(0, self.devices.findData(previous)))
            self.info()

    def info(self):
        if self.devices.currentData():
            self.run("bluetoothctl", ["info", self.devices.currentData()], self.show_info)
        else:
            self.note.setText("请开启蓝牙并扫描附近设备。")

    def show_info(self, ok, output):
        if ok:
            paired = "已配对" if "Paired: yes" in output else "未配对"
            connected = "已连接" if "Connected: yes" in output else "未连接"
            self.note.setText(f"{paired}  ·  {connected}")

    def action(self, operation):
        address = self.devices.currentData()
        if not address:
            self.note.setText("请先选择设备。")
            return
        options = ["--agent", "NoInputNoOutput"] if operation == "pair" else []
        self.run("bluetoothctl", [*options, operation, address],
                 lambda ok, _: self.refresh() if ok else None, 30000)
