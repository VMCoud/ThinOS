"""NetworkManager Wi-Fi and reversible IPv4 changes."""
from ipaddress import IPv4Address, IPv4Interface
from pathlib import Path
from time import monotonic
import re
import socket

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, Signal
from PySide6.QtNetwork import QNetworkInterface
from PySide6.QtWidgets import QComboBox, QLineEdit, QHBoxLayout, QSpinBox

from settings import Controls
import system_preferences as prefs
from visual import button, label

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


class Recovery(QObject):
    """Retry only the administrator's saved connection on an idle adapter."""
    status = Signal(str)

    def __init__(self, parent):
        super().__init__(parent)
        self.paused = set()
        self.retry_at = 0
        self.delay = 10
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.check)
        self.job = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("LC_ALL", "C")
        self.job.setProcessEnvironment(env)
        self.job.finished.connect(self.finished)
        self.job.errorOccurred.connect(self.failed)
        self.limit = QTimer(self)
        self.limit.setSingleShot(True)
        self.limit.timeout.connect(self.job.kill)
        self.querying = False
        self.sections = []

    def panel_closed(self):
        if self.sections and self.sections[0].checkpoint:
            self.retry_at = monotonic() + 60
        self.sections = []

    @property
    def blocked(self):
        return any(item.process or getattr(item, "checkpoint", None) for item in self.sections)

    def reset(self):
        self.retry_at = 0
        self.delay = 10

    def check(self):
        if self.blocked or self.job.state() != QProcess.NotRunning or monotonic() < self.retry_at:
            return
        target = prefs.read().get("recovery")
        if target and target["adapter"] not in self.paused:
            self.start_job(["-t", "-e", "no", "-f", "DEVICE,TYPE,STATE", "device", "status"], True)

    def start_job(self, args, query=False):
        self.querying = query
        self.limit.start(5000 if query else 25000)
        self.job.start("nmcli", args)

    def failed(self, error):
        if error == QProcess.FailedToStart:
            self.limit.stop()
            self.status.emit("无法启动 NetworkManager 客户端。")

    def finished(self, code, exit_status):
        self.limit.stop()
        output = bytes(self.job.readAllStandardOutput()).decode(errors="replace")
        if self.blocked or not self.timer.isActive():
            return
        if code or exit_status != QProcess.NormalExit:
            self.status.emit("网络检查或恢复失败，将稍后重试。")
        elif self.querying:
            self.checked(output)
        else:
            self.reset()
            self.status.emit("连接已恢复。")

    def checked(self, output):
        target = prefs.read().get("recovery")
        if not target or self.blocked or monotonic() < self.retry_at:
            return
        name = target["adapter"]
        if name in self.paused:
            return
        for line in output.splitlines():
            fields = line.split(":", 2)
            if len(fields) != 3 or fields[0] != name or fields[1] not in ("wifi", "ethernet"):
                continue
            if fields[2] == "connected":
                self.reset()
                self.status.emit(f"{name} 已连接。")
            elif fields[2] == "disconnected":
                self.retry_at = monotonic() + self.delay
                self.delay = min(120, self.delay * 2)
                self.status.emit(f"正在恢复 {name}…")
                self.start_job(["-w", "20", "connection", "up", "uuid", target["uuid"], "ifname", name])
            return

    def stop(self):
        self.timer.stop()
        self.limit.stop()
        if self.job.state() != QProcess.NotRunning:
            self.job.kill()
            self.job.waitForFinished(1000)


class RecoverySettings(Controls):
    def __init__(self, recovery):
        super().__init__("断网自动恢复")
        self.recovery = recovery
        self.target = QComboBox()
        self.target.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.actions(self.target, button("应用恢复策略", self.save))
        if recovery:
            recovery.status.connect(self.note.setText)

    def refresh(self):
        self.run("nmcli", ["-t", "-e", "no", "-f", "DEVICE,TYPE,CON-UUID,DBUS-PATH",
                           "device", "status"], self.loaded)

    def loaded(self, ok, output):
        saved = prefs.read().get("recovery")
        self.target.clear()
        self.target.addItem("仅使用系统自动连接", None)
        selected = 0
        for name, (_, uid, _) in active_interfaces(output if ok else ""):
            item = {"adapter": name, "uuid": uid}
            self.target.addItem(f"{name} · 恢复当前连接", item)
            if item == saved:
                selected = self.target.count() - 1
        if saved and not selected:
            self.target.addItem(saved["adapter"] + " · 已保存的连接", saved)
            selected = self.target.count() - 1
        self.target.setCurrentIndex(selected)
        if ok:
            self.note.setText("手动断开后暂停重试，重新连接或重新应用策略可恢复。")

    def save(self):
        if self.target.currentIndex() < 0:
            return
        target = self.target.currentData()
        if prefs.remember(self, recovery=target):
            if self.recovery:
                self.recovery.reset()
                self.recovery.paused.clear()
            self.note.setText("已开启断网重试。" if target else "已切换为系统自动连接。")


def magic_packet(mac):
    if not prefs.valid_mac(mac):
        raise ValueError("无效的唤醒地址")
    return b"\xff" * 6 + bytes.fromhex(mac.replace(":", "")) * 16


def send_wake(mac):
    packet = magic_packet(mac)
    flags = QNetworkInterface.InterfaceFlag
    destinations = set()
    for interface in QNetworkInterface.allInterfaces():
        state = interface.flags()
        if not state & flags.IsRunning or not state & flags.CanBroadcast or state & flags.IsLoopBack:
            continue
        for address in interface.addressEntries():
            if 0 < address.prefixLength() <= 30 and not address.broadcast().isNull():
                destinations.add(address.broadcast().toString())
    sent = False
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.setblocking(False)
        for destination in destinations:
            try:
                sock.sendto(packet, (destination, 9))
                sent = True
            except OSError:
                continue
    if not sent:
        raise OSError("没有可用的局域网广播地址")


class WakeSettings(Controls):
    def __init__(self, profiles):
        super().__init__("局域网唤醒")
        self.profiles = profiles
        self.desktop = QComboBox()
        self.desktop.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        for profile in profiles:
            self.desktop.addItem(f"{profile['name']} · {profile['host']}", profile["id"])
        self.mac = QLineEdit()
        self.mac.setPlaceholderText("网卡 MAC 地址，留空移除")
        self.form.addRow("远程电脑", self.desktop)
        self.actions(self.mac, button("保存唤醒地址", self.save))
        self.desktop.currentIndexChanged.connect(self.refresh)
        self.body.setEnabled(bool(profiles))
        self.refresh()

    def refresh(self):
        if not self.profiles:
            self.note.setText("请先添加远程桌面。")
            return
        profile = self.profiles[self.desktop.currentIndex()]
        item = prefs.read().get("wake", {}).get(profile["id"], {})
        self.mac.setText(item["mac"] if item.get("host") == profile["host"] else "")
        self.note.setText("远程电脑需开启 Wake-on-LAN。保存后可从主页发送唤醒包。")

    def save(self):
        address = self.mac.text().strip().upper().replace("-", ":")
        if address and not prefs.valid_mac(address):
            self.note.setText("请输入有效的单播 MAC 地址，例如 02:11:22:33:44:55。")
            return
        profile = self.profiles[self.desktop.currentIndex()]
        saved = prefs.read().get("wake", {})
        targets = {p["id"]: saved[p["id"]] for p in self.profiles if p["id"] in saved}
        if address:
            targets[profile["id"]] = {"host": profile["host"], "mac": address}
        else:
            targets.pop(profile["id"], None)
        if prefs.remember(self, wake=targets):
            self.mac.setText(address)
            self.note.setText("已保存到本机。" if address else "已移除唤醒地址。")


class Wired(Controls):
    def __init__(self, recovery=None):
        super().__init__("有线网络")
        self.recovery = recovery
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
        was_paused = self.recovery and name in self.recovery.paused
        if self.recovery and operation == "disconnect":
            self.recovery.paused.add(name)

        def switched(ok, output):
            if not ok:
                if self.recovery and not was_paused:
                    self.recovery.paused.discard(name)
                return
            if self.recovery:
                if operation == "disconnect":
                    self.recovery.status.emit(f"{name} 已手动断开，重试已暂停。")
                else:
                    self.recovery.paused.discard(name)
                    self.recovery.reset()
            self.refresh()

        self.run("nmcli", ["-w", "25", "device", operation, name], switched, 30000)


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
        super().__init__("网卡与 IPv4")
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
        self.current = label("", "networkStatus")
        self.current.setWordWrap(True)
        self.current.hide()
        self.address, self.mask, self.gateway = QLineEdit(), QLineEdit(), QLineEdit()
        self.dns, self.secondary = QLineEdit(), QLineEdit()
        self.address.setPlaceholderText("192.168.1.20")
        self.mask.setPlaceholderText("255.255.255.0 或 24")
        self.gateway.setPlaceholderText("可选")
        self.dns.setPlaceholderText("首选 DNS")
        self.secondary.setPlaceholderText("备用 DNS，可用逗号分隔")
        self.fields = (self.adapters, self.mode, self.address, self.mask, self.gateway, self.dns, self.secondary)
        for field, title in zip(self.fields, ("活动网卡", "配置 IPv4", "IP 地址", "子网掩码", "网关", "首选 DNS", "备用 DNS")):
            field.setAccessibleName(title)
        self.form.addRow("活动网卡", self.adapters)
        self.form.addRow(self.current)
        self.form.addRow("配置 IPv4", self.mode)
        self.form.addRow("IP 地址", self.address)
        self.form.addRow("子网掩码", self.mask)
        self.form.addRow("网关", self.gateway)
        servers = QHBoxLayout()
        servers.setSpacing(10)
        servers.addWidget(self.dns)
        servers.addWidget(self.secondary)
        self.form.addRow("DNS 服务器", servers)
        self.route_metric = QSpinBox()
        self.route_metric.setRange(-1, 2147483647)
        self.route_metric.setSpecialValueText("自动")
        self.route_metric.setValue(-1)
        self.metric_editable = False
        self.form.addRow("路由跃点数（越小越优先）", self.route_metric)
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
        self.route_metric.setEnabled(not trial and self.metric_editable)
        manual = self.mode.currentIndex() == 1
        for field in (self.address, self.mask, self.gateway):
            self.form.setRowVisible(field, manual)
            field.setEnabled(manual and not trial)
        self.preview.setEnabled(self.supported and self.adapters.currentIndex() >= 0)
        self.read.setVisible(not trial)
        self.preview.setVisible(not trial)
        self.keep.setVisible(trial)
        self.revert.setVisible(trial)

    def refresh(self):
        if not self.adapters.count():
            self.load()

    def load(self):
        if self.process or self.checkpoint:
            return
        self.supported = False
        previous = self.adapters.currentData()
        self.adapters.clear()
        self.preview.setEnabled(False)

        def loaded(ok, output):
            if ok:
                self.adapters.blockSignals(True)
                for name, item in active_interfaces(output):
                    self.adapters.addItem(name, item)
                if self.adapters.count() and previous:
                    self.adapters.setCurrentIndex(max(0, self.adapters.findData(previous)))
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
        self.current.hide()
        self.current.clear()
        for field in (self.address, self.mask, self.gateway, self.dns, self.secondary):
            field.clear()
        item = self.adapters.currentData()
        if not item:
            return

        def loaded(ok, output):
            if not ok:
                self.preview.setEnabled(False)
                return
            fields = dict(line.split(":", 1) for line in output.splitlines() if ":" in line)
            method = fields.get("ipv4.method")
            value = fields.get("ipv4.route-metric", "-1")
            self.route_metric.setValue(int(value) if value.isdecimal() and int(value) <= 2147483647 else -1)
            self.metric_editable = value == "-1" or self.route_metric.value() >= 0
            self.route_metric.setEnabled(self.metric_editable)
            self.route_metric.setSpecialValueText("自动" if self.metric_editable else "保留原值")
            address = fields.get("ipv4.addresses", "")
            self.mode.setCurrentIndex(int(method == "manual"))
            ip, _, prefix = address.partition("/")
            self.address.setText(ip)
            if prefix.isdecimal() and int(prefix) <= 32:
                self.mask.setText(str(IPv4Interface("0.0.0.0/" + prefix).netmask))
            self.gateway.setText(fields.get("ipv4.gateway", ""))
            servers = fields.get("ipv4.dns", "").replace(",", " ").split()
            self.dns.setText(servers[0] if servers else "")
            self.secondary.setText(", ".join(servers[1:]))
            self.supported = method in ("manual", "auto") and "," not in address and not (
                method == "auto" and (address or self.gateway.text()))
            self.preview.setEnabled(self.supported)
            self.run("nmcli", ["-t", "-e", "no", "-f", "IP4", "device", "show", item[0]], self.show_current)

        self.run("nmcli", ["-t", "-f", "ipv4.method,ipv4.addresses,ipv4.gateway,ipv4.dns,ipv4.route-metric",
                           "connection", "show", "uuid", item[1]], loaded)

    def show_current(self, ok, output):
        values = {}
        for line in output.splitlines():
            key, _, value = line.partition(":")
            if ok and value:
                values.setdefault(key.split("[")[0], []).append(value)
        try:
            address = IPv4Interface(values["IP4.ADDRESS"][0])
        except (KeyError, ValueError):
            self.current.setText("暂未获取到 IPv4 地址")
        else:
            gateway = values.get("IP4.GATEWAY", ["—"])[0]
            dns = "、".join(values.get("IP4.DNS", [])) or "—"
            self.current.setText(f"当前 IP  {address.ip}     子网掩码  {address.netmask}\n网关  {gateway}     DNS  {dns}")
        self.current.show()
        self.note.setText("DHCP 下两项 DNS 留空即自动获取。试用期间连接可能中断，超时自动恢复。"
                          if self.supported else "此连接使用高级配置，请由维护人员修改。")

    def start_trial(self):
        if self.checkpoint or not self.supported or not self.adapters.currentData():
            return
        try:
            address = self.address.text().strip()
            if self.mode.currentIndex():
                mask = self.mask.text().strip()
                if "/" in address or not mask:
                    raise ValueError
                address += "/" + mask
                if "." in mask and str(IPv4Interface(address).netmask) != mask:
                    raise ValueError
            dns = self.dns.text() + "," + self.secondary.text()
            self.values = settings_args(self.mode.currentIndex(), address, self.gateway.text().strip(), dns)
            if self.metric_editable:
                self.values += ["ipv4.route-metric", str(self.route_metric.value())]
        except ValueError:
            self.note.setText("请检查 IP 地址、子网掩码、网关和 DNS。")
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
