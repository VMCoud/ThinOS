"""BlueZ device discovery and pairing."""
import re

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QSettings, QTimer, Signal
from PySide6.QtWidgets import QCheckBox, QComboBox, QHBoxLayout

from settings import Controls
from visual import button, label

ADDRESS = r"(?:[a-fA-F0-9]{2}:){5}[a-fA-F0-9]{2}"


def discovered(output):
    for line in output.splitlines():
        match = re.fullmatch(rf"Device ({ADDRESS}) (.+)", line)
        if match:
            yield match[2], match[1]


class Reconnect(QObject):
    """One bounded BlueZ request at a time, independent of the settings dialog."""

    changed = Signal(str)

    def __init__(self, parent, settings=None):
        super().__init__(parent)
        self.settings = settings or QSettings("ThinOS", "Bluetooth")
        self.addresses = [addr for addr in self.settings.value("auto", [], type=list)
                          if isinstance(addr, str) and re.fullmatch(ADDRESS, addr)]
        self.paused = set()
        self.allowed = False
        self.active = ""
        self.process = None
        self.timer = QTimer(self)
        self.timer.setInterval(20000)
        self.timer.timeout.connect(self.check)

    def wanted(self, address):
        return address in self.addresses

    def select(self, address, enabled):
        if not address or not re.fullmatch(ADDRESS, address):
            return
        self.pause(address)
        if address in self.addresses:
            self.addresses.remove(address)
        if enabled:
            self.addresses.append(address)
        self.paused.discard(address)
        self.settings.setValue("auto", self.addresses)
        if enabled and self.timer.isActive():
            self.check()
        else:
            self.enable(self.allowed)

    def pause(self, address):
        self.paused.add(address)
        if address == self.active:
            self.cancel()

    def enable(self, enabled):
        self.allowed = enabled
        if not enabled or not self.addresses:
            self.timer.stop()
            self.cancel()
        elif not self.timer.isActive():
            self.timer.start()
            self.check()

    def stop(self):
        self.enable(False)

    def cancel(self):
        self.active = ""
        proc, self.process = self.process, None
        if proc:
            proc.kill()
            proc.waitForFinished(1000)
            proc.deleteLater()

    def check(self):
        if not self.timer.isActive() or self.process:
            return
        for _ in range(len(self.addresses)):
            address = self.addresses.pop(0)
            self.addresses.append(address)
            if address not in self.paused:
                self.active = address
                self.command(["info", address], self.inspected)
                break

    def inspected(self, ok, output):
        flags = {line.strip() for line in output.splitlines()}
        if (ok and self.active and {"Paired: yes", "Connected: no", "Blocked: no"} <= flags):
            self.command(["connect", self.active], self.completed)
        else:
            self.active = ""

    def completed(self, ok, _):
        address, self.active = self.active, ""
        if ok:
            self.changed.emit(address)

    def command(self, args, callback):
        proc = self.process = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("LC_ALL", "C.UTF-8")
        proc.setProcessEnvironment(env)
        timeout = QTimer(proc)
        timeout.setSingleShot(True)
        timeout.timeout.connect(proc.kill)

        def finish(ok):
            if self.process is not proc:
                return
            timeout.stop()
            self.process = None
            output = bytes(proc.readAllStandardOutput()).decode(errors="replace")
            proc.deleteLater()
            callback(ok, output)

        proc.finished.connect(lambda code, status: finish(code == 0 and status == QProcess.NormalExit))
        proc.errorOccurred.connect(lambda error: finish(False) if error == QProcess.FailedToStart else None)
        timeout.start(15000)
        proc.start("bluetoothctl", args)
        proc.closeWriteChannel()


class Bluetooth(Controls):
    def __init__(self, reconnect=None):
        super().__init__("蓝牙")
        self.reconnect = reconnect
        self.pending_pause = None
        if reconnect:
            reconnect.changed.connect(self.updated)
        self.power = QCheckBox("蓝牙")
        self.power.clicked.connect(self.set_power)
        self.scan_button = button("扫描附近设备", self.scan, glyph="refresh")
        self.scan_button.setToolTip("扫描 8 秒")
        top = QHBoxLayout()
        top.addWidget(self.power)
        top.addStretch()
        top.addWidget(self.scan_button)
        self.form.addRow(top)
        self.devices = QComboBox()
        self.devices.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.devices.setAccessibleName("附近及已配对设备")
        self.form.addRow("选择设备", self.devices)
        self.status = label("", "btStatus")
        self.form.addRow("状态", self.status)
        self.auto = QCheckBox("自动连接此设备")
        self.auto.setEnabled(False)
        self.auto.clicked.connect(self.toggle_auto)
        self.form.addRow(self.auto)
        self.pair = button("配对", lambda: self.action("pair"))
        self.connect_button = button("连接", lambda: self.action("connect"), "primary")
        self.disconnect_button = button("断开", lambda: self.action("disconnect"))
        self.remove = button("移除", lambda: self.action("remove"), "danger")
        self.actions(self.pair, self.connect_button, self.disconnect_button, self.remove)
        self.devices.activated.connect(self.info)
        self.reset()

    def reset(self):
        self.status.setText("—")
        self.auto.setChecked(False)
        for control in (self.auto, self.pair, self.connect_button, self.disconnect_button, self.remove):
            control.setEnabled(False)

    def stop(self):
        super().stop()
        if self.pending_pause:
            self.reconnect.paused.discard(self.pending_pause)
            self.pending_pause = None

    def updated(self, address):
        if self.isVisible() and address == self.devices.currentData() and not self.process:
            self.info()

    def toggle_auto(self, enabled):
        self.reconnect.select(self.devices.currentData(), enabled)
        self.note.setText("启动桌面或意外断开时自动连接。" if enabled else "已关闭自动连接。")

    def scan(self):
        # BlueZ ends a timed scan with a nonzero exit code on some versions.
        self.run("bluetoothctl", ["--timeout", "8", "scan", "on"],
                 lambda *_: self.refresh(), 11000)

    def set_power(self, enabled):
        self.run("bluetoothctl", ["power", "on" if enabled else "off"], self.power_done)

    def power_done(self, ok, _):
        if ok:
            self.refresh()
        else:
            self.power.setChecked(not self.power.isChecked())

    def refresh(self):
        if self.process:
            return
        self.reset()
        self.power.setEnabled(False)
        self.scan_button.setEnabled(False)
        self.devices.setEnabled(False)
        self.run("bluetoothctl", ["show"], self.controller)

    def controller(self, ok, output):
        powered = ok and "Powered: yes" in output
        self.power.setChecked(powered)
        self.power.setEnabled(ok)
        self.scan_button.setEnabled(powered)
        self.devices.setEnabled(powered)
        if not powered:
            self.devices.clear()
            self.note.setText("蓝牙已关闭。" if ok else "未检测到可用的蓝牙适配器。")
            return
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
        self.reset()
        if self.devices.currentData():
            self.run("bluetoothctl", ["info", self.devices.currentData()], self.show_info)
        else:
            self.note.setText("请开启蓝牙并扫描附近设备。")

    def show_info(self, ok, output):
        if ok:
            address = self.devices.currentData()
            paired = "Paired: yes" in output
            connected = "Connected: yes" in output
            blocked = "Blocked: yes" in output
            self.status.setText(("已配对" if paired else "未配对") + "  ·  " + ("已连接" if connected else "未连接"))
            battery = re.search(r"Battery Percentage: .*?\((\d{1,3})\)", output)
            if battery and int(battery[1]) <= 100:
                self.status.setText(self.status.text() + f"  ·  电量 {battery[1]}%")
            self.status.setProperty("connected", connected)
            self.status.style().unpolish(self.status)
            self.status.style().polish(self.status)
            self.auto.setEnabled(paired and not blocked and self.reconnect is not None)
            self.auto.setChecked(bool(paired and self.reconnect and self.reconnect.wanted(address)))
            self.pair.setVisible(not paired)
            self.connect_button.setVisible(not connected)
            self.disconnect_button.setVisible(connected)
            self.pair.setEnabled(not paired and not blocked)
            self.connect_button.setEnabled(not connected and not blocked)
            self.disconnect_button.setEnabled(connected)
            self.remove.setEnabled(True)
            if self.auto.isChecked() and address in self.reconnect.paused:
                self.note.setText("已暂停自动连接，点击连接或重启桌面后恢复。")
            else:
                self.note.setText("仅已配对的设备支持自动连接。" if not paired else
                                  "开启自动连接后，桌面启动或连接意外中断时会尝试重新连接。")

    def action(self, operation):
        address = self.devices.currentData()
        if not address:
            self.note.setText("请先选择设备。")
            return
        options = ["--agent", "NoInputNoOutput"] if operation == "pair" else []
        if self.process:
            return
        worker = self.reconnect
        was_paused = worker and address in worker.paused
        if worker and worker.wanted(address):
            worker.pause(address)
            if not was_paused and operation != "disconnect":
                self.pending_pause = address

        def done(ok, _):
            self.pending_pause = None
            if worker:
                if ok and operation == "remove":
                    worker.select(address, False)
                elif (ok and operation != "disconnect") or (not ok and not was_paused):
                    worker.paused.discard(address)
            if ok:
                self.refresh()

        self.run("bluetoothctl", [*options, operation, address], done, 30000)
