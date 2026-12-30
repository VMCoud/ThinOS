"""NetworkManager Wi-Fi and reversible IPv4 changes."""
from ipaddress import IPv4Address, IPv4Interface
from pathlib import Path
from time import monotonic
import re

from PySide6.QtCore import QProcess, QTimer, Signal
from PySide6.QtWidgets import QComboBox, QLineEdit

from settings import Controls
from visual import button

NM = "org.freedesktop.NetworkManager"
BUS = ["call", NM, "/org/freedesktop/NetworkManager", NM]
DEVICE_PATH = r"/org/freedesktop/NetworkManager/Devices/\d+"
MAC = r"(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}"


def access_points(output):
    for line in output.splitlines():
        match = re.fullmatch(f"({MAC}):([0-9]+):([^:]*):(.+)", line)
        if match:
            address, signal, security, name = match.groups()
            yield f"{name}  ·  {signal}%  ·  {security or '开放'}", address


class Wired(Controls):
    def __init__(self):
        super().__init__("有线网络")
        self.interfaces = QComboBox()
        self.form.addRow("网卡", self.interfaces)
        self.connect_button = button("连接", lambda: self.switch("connect"))
        self.disconnect_button = button("断开", lambda: self.switch("disconnect"))
        self.actions(self.connect_button, self.disconnect_button)
        self.interfaces.activated.connect(self.info)

    def refresh(self):
        if self.process:
            return
        self.interfaces.clear()
        self.connect_button.setEnabled(False)
        self.disconnect_button.setEnabled(False)
        self.run("nmcli", ["-t", "-e", "no", "-f", "DEVICE,TYPE,STATE", "device", "status"], self.loaded)

    def loaded(self, ok, output):
        if not ok:
            return
        for line in output.splitlines():
            match = re.fullmatch(r"([\w.][\w.-]*):ethernet:(.+)", line)
            if match and match[1] not in (".", ".."):
                active = match[2].startswith("connected")
                state = "已连接" if active else "未连接"
                self.interfaces.addItem(f"{match[1]}  ·  {state}", (match[1], active))
        if self.interfaces.count():
            self.info()
        else:
            self.note.setText("没有检测到有线网卡。")

    def info(self):
        name, active = self.interfaces.currentData()
        self.connect_button.setEnabled(not active)
        self.disconnect_button.setEnabled(active)
        self.run("nmcli", ["-t", "-e", "no", "-f", "GENERAL.HWADDR,IP4", "device", "show", name],
                 self.details)

    def details(self, ok, output):
        if not ok:
            return
        name, active = self.interfaces.currentData()
        lines = []
        if active:
            try:
                speed = int((Path("/sys/class/net") / name / "speed").read_text())
                if speed > 0:
                    lines.append(f"{speed} Mbps")
            except (OSError, ValueError):
                pass
        titles = {"GENERAL.HWADDR": "MAC", "IP4.ADDRESS": "IPv4", "IP4.GATEWAY": "网关", "IP4.DNS": "DNS"}
        for line in output.splitlines():
            key, _, value = line.partition(":")
            key = key.split("[")[0]
            if key in titles and value:
                lines.append(f"{titles[key]}  {value}")
        self.note.setText("    ".join(lines))

    def switch(self, operation):
        name, _ = self.interfaces.currentData()
        self.run("nmcli", ["-w", "25", "device", operation, name],
                 lambda ok, _: self.refresh() if ok else None, 30000)


class Wireless(Controls):
    def __init__(self, manage):
        super().__init__("Wi-Fi")
        self.points = QComboBox()
        self.points.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.Password)
        self.key.setPlaceholderText("开放网络或已保存的连接可留空")
        self.points.currentIndexChanged.connect(self.key.clear)
        self.join = button("连接", self.connect_wifi, "primary")
        self.join.setEnabled(False)
        self.form.addRow("附近网络", self.points)
        self.form.addRow("密码", self.key)
        self.actions(button("扫描", self.scan), self.join)
        if manage:
            self.actions(button("开启 Wi-Fi", lambda: self.radio("on")),
                         button("关闭 Wi-Fi", lambda: self.radio("off")))

    def radio(self, mode):
        self.points.clear()
        self.join.setEnabled(False)
        self.run("nmcli", ["radio", "wifi", mode])

    def scan(self):
        self.points.clear()
        self.join.setEnabled(False)

        def loaded(ok, output):
            if ok:
                for title, bssid in access_points(output):
                    self.points.addItem(title, bssid)
                self.join.setEnabled(self.points.count() > 0)
                self.note.setText("" if self.points.count() else "未发现网络，请检查无线开关。")

        self.run("nmcli", ["-t", "-e", "no", "-f", "BSSID,SIGNAL,SECURITY,SSID",
                           "device", "wifi", "list", "--rescan", "yes"], loaded, 18000)

    def connect_wifi(self):
        address = self.points.currentData()
        if address:
            secret = self.key.text()
            self.key.clear()
            self.run("nmcli", ["--ask", "-w", "25", "device", "wifi", "connect", address],
                     timeout=30000, data=(secret + "\n").encode() if secret else None)


def settings_args(manual, address, gateway, dns):
    servers = [str(IPv4Address(value)) for value in dns.replace(",", " ").split()]
    if manual:
        if "/" not in address:
            raise ValueError
        interface = IPv4Interface(address)
        if interface.ip.is_multicast or interface.ip.is_unspecified:
            raise ValueError
        address = str(interface)
        gateway = str(IPv4Address(gateway)) if gateway else ""
    return ["ipv4.method", "manual" if manual else "auto",
            "ipv4.addresses", address if manual else "", "ipv4.gateway", gateway if manual else "",
            "ipv4.dns", ",".join(servers), "ipv4.ignore-auto-dns", "yes" if servers else "no"]


def active_interfaces(output):
    for line in output.splitlines():
        parts = line.split(":")
        if len(parts) != 4:
            continue
        name, kind, uid, path = parts
        if (kind in ("ethernet", "wifi") and re.fullmatch(r"[\w.][\w.-]*", name)
                and re.fullmatch(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", uid)
                and re.fullmatch(DEVICE_PATH, path)):
            yield name, (name, uid, path)


class IPSettings(Controls):
    trialActive = Signal(bool)

    def __init__(self, peers=()):
        super().__init__("IPv4 与 DNS")
        self.peers = peers
        for peer in peers:
            self.trialActive.connect(peer.setDisabled)
        self.supported = False
        self.checkpoint = None
        self.clock = QTimer(self)
        self.clock.timeout.connect(self.tick)
        self.adapters = QComboBox()
        self.mode = QComboBox()
        self.mode.addItems(["自动获取 (DHCP)", "静态地址"])
        self.address, self.gateway, self.dns = QLineEdit(), QLineEdit(), QLineEdit()
        self.address.setPlaceholderText("192.168.1.20/24")
        self.gateway.setPlaceholderText("可选")
        self.dns.setPlaceholderText("多个地址以逗号分隔，留空使用自动 DNS")
        self.fields = (self.adapters, self.mode, self.address, self.gateway, self.dns)
        for title, field in zip(("活动网卡", "地址模式", "地址 / 前缀", "网关", "DNS"), self.fields):
            self.form.addRow(title, field)
        self.mode.currentIndexChanged.connect(self.enable_fields)
        self.read = button("读取网卡", self.load)
        self.preview = button("试用 30 秒", self.start_trial, "primary")
        self.keep = button("保留配置", self.save, "primary")
        self.revert = button("恢复", self.rollback)
        self.actions(self.read, self.preview, self.keep, self.revert)
        self.adapters.currentIndexChanged.connect(self.read_profile)
        self.enable_fields()

    def enable_fields(self):
        trial = bool(self.checkpoint)
        for item in self.fields:
            item.setEnabled(not trial)
        self.address.setEnabled(not trial and self.mode.currentIndex() == 1)
        self.gateway.setEnabled(self.address.isEnabled())
        self.preview.setEnabled(self.supported and self.adapters.currentIndex() >= 0)
        self.read.setVisible(not trial)
        self.preview.setVisible(not trial)
        self.keep.setVisible(trial)
        self.revert.setVisible(trial)

    def load(self):
        self.supported = False
        self.adapters.clear()
        self.preview.setEnabled(False)

        def loaded(ok, output):
            if ok:
                self.adapters.blockSignals(True)
                for name, item in active_interfaces(output):
                    self.adapters.addItem(name, item)
                self.adapters.blockSignals(False)
                if self.adapters.count():
                    self.read_profile()
                else:
                    self.note.setText("没有由 NetworkManager 管理的活动网卡。")

        self.run("nmcli", ["-t", "-e", "no", "-f", "DEVICE,TYPE,CON-UUID,DBUS-PATH",
                           "device", "status"], loaded)

    def read_profile(self):
        self.supported = False
        self.preview.setEnabled(False)
        item = self.adapters.currentData()
        if not item:
            return

        def loaded(ok, output):
            if not ok:
                self.preview.setEnabled(False)
                return
            fields = dict(line.split(":", 1) for line in output.splitlines() if ":" in line)
            method = fields.get("ipv4.method")
            address = fields.get("ipv4.addresses", "")
            self.mode.setCurrentIndex(int(method == "manual"))
            self.address.setText(address)
            self.gateway.setText(fields.get("ipv4.gateway", ""))
            self.dns.setText(fields.get("ipv4.dns", ""))
            self.supported = method in ("manual", "auto") and "," not in address and not (
                method == "auto" and (address or self.gateway.text()))
            self.preview.setEnabled(self.supported)
            self.note.setText("试用可能中断当前连接，超时自动回退。" if self.supported else "此连接使用高级配置，请由维护人员修改。")

        self.run("nmcli", ["-t", "-f", "ipv4.method,ipv4.addresses,ipv4.gateway,ipv4.dns",
                           "connection", "show", "uuid", item[1]], loaded)

    def start_trial(self):
        if self.checkpoint or not self.supported or not self.adapters.currentData():
            return
        try:
            self.values = settings_args(self.mode.currentIndex(), self.address.text().strip(),
                                        self.gateway.text().strip(), self.dns.text())
        except ValueError:
            self.note.setText("请检查 IPv4 地址、前缀长度、网关和 DNS。")
            return
        if any(peer.process for peer in self.peers):
            self.note.setText("请等待当前网络操作完成。")
            return
        self.trialActive.emit(True)
        self.adapter, self.uid, path = self.adapters.currentData()
        def checked(ok, output):
            if not ok or self.adapters.currentData() not in [item for _, item in active_interfaces(output)]:
                self.trialActive.emit(False)
                self.note.setText("活动连接已变化，请重新读取网卡。")
                return
            self.create_checkpoint(path)

        self.run("nmcli", ["-t", "-e", "no", "-f", "DEVICE,TYPE,CON-UUID,DBUS-PATH",
                           "device", "status"], checked)

    def create_checkpoint(self, path):
        # NetworkManager owns the fallback even if the launcher exits during preview.
        self.run("busctl", BUS + ["CheckpointCreate", "aouu", "1", path, "60", "0"], self.created)

    def created(self, ok, output):
        match = re.fullmatch(r'o "(/org/freedesktop/NetworkManager/Checkpoint/\d+)"', output.strip())
        if not ok or not match:
            self.trialActive.emit(False)
            self.note.setText("无法创建网络恢复点，请检查 NetworkManager 权限。")
            return
        self.checkpoint = match[1]
        self.enable_fields()
        self.run("nmcli", ["device", "modify", self.adapter, *self.values], self.applied)

    def applied(self, ok, _):
        if not ok:
            self.rollback()
            return
        self.deadline = monotonic() + 30
        self.clock.start(500)
        self.tick()

    def tick(self):
        remaining = self.deadline - monotonic()
        if remaining <= 0:
            self.rollback()
        else:
            self.note.setText(f"请验证连接，{int(remaining) + 1} 秒后自动恢复。")

    def save(self):
        self.clock.stop()
        if monotonic() >= self.deadline:
            self.rollback()
            return

        def verified(ok, output):
            if not ok or output.strip() != self.uid:
                self.rollback()
                return
            self.run("nmcli", ["connection", "modify", "uuid", self.uid, *self.values], self.saved)

        self.run("nmcli", ["-g", "GENERAL.CON-UUID", "device", "show", self.adapter], verified)

    def saved(self, ok, _):
        if not ok:
            self.rollback()
            return
        self.run("busctl", BUS + ["CheckpointDestroy", "o", self.checkpoint],
                 lambda success, _: self.finish(success, "已保存配置。"))

    def rollback(self):
        self.clock.stop()
        if self.checkpoint:
            self.run("busctl", BUS + ["CheckpointRollback", "o", self.checkpoint],
                     lambda ok, result: self.finish(ok and result.strip().endswith(" 0"), "已恢复原配置。"))

    def finish(self, ok, text):
        self.trialActive.emit(False)
        self.checkpoint = None
        self.adapters.clear()
        self.enable_fields()
        self.note.setText(text if ok else "未能确认网络恢复点状态，请重新读取网卡并核对连接。")

    def stop(self):
        self.clock.stop()
        super().stop()
        if self.checkpoint:
            QProcess.startDetached("busctl", BUS + ["CheckpointRollback", "o", self.checkpoint])
            self.checkpoint = None
