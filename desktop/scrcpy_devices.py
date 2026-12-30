"""Asynchronous Android discovery and explicit wireless pairing."""
from dataclasses import dataclass
import ipaddress
from pathlib import Path
import re
import shutil
from time import monotonic

from PySide6.QtCore import QObject, QProcess, QTimer, Signal


TOOLS = Path(__file__).resolve().parents[1] / "android"
SERIAL = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.:\-\[\]%]{0,254}(?: \([0-9]+\)\._adb-tls-connect\._tcp\.?)?")
STATES = {"device": "在线", "unauthorized": "请在手机上允许调试",
          "offline": "离线", "denied": "缺少 USB 权限，请重新插入"}


@dataclass(frozen=True)
class Device:
    serial: str
    name: str
    state: str

    @property
    def transport(self):
        return "无线" if ":" in self.serial or "._adb-tls-connect" in self.serial else "USB"


def tool(name):
    path = TOOLS / name
    return str(path) if path.is_file() else shutil.which(name)


def parse_devices(output):
    devices = {}
    for line in output.splitlines():
        fields = line.split()
        if len(fields) >= 3 and fields[1].startswith("("):
            fields[:2] = [" ".join(fields[:2])]
        if len(fields) < 2 or not SERIAL.fullmatch(fields[0]):
            continue
        serial, state = fields[:2]
        if fields[1:3] == ["no", "permissions"]:
            state = "denied"
        if state not in STATES:
            continue
        model = next((s[6:] for s in fields[2:] if s.startswith("model:")), "")
        devices[serial] = Device(serial, model.replace("_", " ") or serial, state)
    return devices


def address(text, *, network=False):
    host, separator, port = text.strip().partition(":")
    if network and not separator:
        port = "5555"
    try:
        ip = ipaddress.IPv4Address(host)
        if port.isascii() and port.isdigit() and 1 <= int(port) <= 65535:
            return f"{ip}:{int(port)}"
    except ValueError:
        pass
    if network:
        raise ValueError("请输入 IPv4 地址或 IPv4:端口，端口范围为 1–65535")
    raise ValueError("请输入手机显示的 IPv4 地址和端口，例如 192.168.1.8:37123")


@dataclass(frozen=True, order=True)
class Service:
    kind: str
    name: str
    endpoint: str

    @property
    def identity(self):
        # Android may rename a conflicting mDNS instance to "GUID (2)".
        return re.sub(r" \([0-9]+\)$", "", self.name), self.endpoint.partition(":")[0]

    @property
    def instance(self):
        suffix = re.search(r" \(([0-9]+)\)$", self.name)
        return int(suffix[1]) if suffix else 1

    def device(self, devices):
        serial = f"{self.name}.{self.kind}._tcp"
        return devices.get(self.endpoint) or devices.get(serial) or devices.get(serial + ".")


def parse_services(output):
    services = set()
    for line in output.splitlines():
        fields = line.rsplit(None, 2)
        if len(fields) != 3:
            continue
        name, service, endpoint = fields
        kind = service.removesuffix(".")
        if kind not in ("_adb._tcp", "_adb-tls-pairing._tcp", "_adb-tls-connect._tcp"):
            continue
        if not name.isprintable() or len(name) > 255:
            continue
        try:
            endpoint = address(endpoint)
            ip = ipaddress.IPv4Address(endpoint.partition(":")[0])
        except ValueError:
            continue
        if ip.is_unspecified or ip.is_loopback or ip.is_multicast or ip.is_reserved:
            continue
        services.add(Service(kind.removesuffix("._tcp"), name, endpoint))
    return sorted(services)


class DeviceHub(QObject):
    changed = Signal()
    services_changed = Signal()
    message = Signal(str)
    arrived = Signal(str)
    connected = Signal(str, bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.devices = {}
        self.allowed = False
        self.scan = self.action = None
        self.discovery = None
        self.browsing = False
        self.services = []
        self.discovery_note = ""
        self.pending_pair = None
        self.refused = {}
        self.error = ""
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)

    def enable(self, allowed):
        if allowed == self.allowed:
            return
        self.allowed = allowed
        if allowed:
            self.timer.start(3000)
            self.refresh()
            return
        self.timer.stop()
        self.pending_pair = None
        self.browse(False)
        pending = (self.scan, self.action)
        self.scan = self.action = None
        self.error = ""
        for proc in pending:
            if proc:
                proc.kill()
                proc.waitForFinished(250)
        self.devices = {}
        self.changed.emit()

    def refresh(self):
        if self.allowed and not self.scan and not self.action:
            self.run_adb(["devices", "-l"])
        if self.pending_pair and monotonic() >= self.pending_pair[2]:
            self.pending_pair = None
            self.message.emit("已配对，未发现连接服务。请手动输入无线调试主页的连接地址。")
        if self.allowed and (self.browsing or self.pending_pair) and not self.discovery and not self.action:
            self.run_adb(["mdns", "services"])

    def browse(self, enabled):
        self.browsing = enabled and self.allowed
        if self.browsing:
            self.refresh()
        elif not self.pending_pair:
            self.refused.clear()
            proc, self.discovery = self.discovery, None
            if proc:
                proc.kill()
            self.services = []
            self.discovery_note = ""
            self.services_changed.emit()

    def discovered(self, ok, output):
        services = parse_services(output) if ok else []
        self.discovery_note = "附近暂无设备，可手动输入地址" if ok else "自动发现不可用，可手动输入地址"
        self.refused = {s: until for s, until in self.refused.items() if until > monotonic()}
        groups = {}
        for service in services:
            if service.kind == "_adb-tls-connect":
                groups.setdefault(service.identity, []).append(service)
        hidden = set()
        for group in groups.values():
            online = [s for s in group if (d := s.device(self.devices)) and d.state == "device"]
            candidates = online or [s for s in group if s not in self.refused]
            if not online and len(candidates) > 1:
                # A collision suffix is only a hint. ADB confirms the transport.
                # Keep tied ports visible for manual selection.
                highest = max(s.instance for s in candidates)
                newest = [s for s in candidates if s.instance == highest]
                if len(newest) == 1:
                    candidates = newest
            hidden.update(set(group) - set(candidates))
        self.services = [s for s in services if s not in hidden]
        self.services_changed.emit()
        if not self.pending_pair or self.action:
            return
        guid, host, deadline = self.pending_pair
        matches = [s for s in self.services if s.kind == "_adb-tls-connect"
                   and s.identity == (guid, host)]
        if len(matches) != 1 or monotonic() >= deadline:
            return
        self.pending_pair = None
        service = matches[0]
        device = service.device(self.devices)
        if device and device.state == "device":
            self.connected.emit(service.endpoint, False)
            self.message.emit("配对成功，设备已连接")
        else:
            self.wireless("connect", service.endpoint)
            if self.action:
                self.pending_pair = (guid, host, deadline)

    def wireless(self, command, endpoint, code="", *, network=False):
        if not self.allowed:
            return
        if self.action:
            self.message.emit("请等待上一次无线调试请求完成")
            return
        try:
            target = address(endpoint, network=network and command != "pair")
        except ValueError as exc:
            self.message.emit(str(exc))
            return
        if command == "pair" and not re.fullmatch(r"[0-9]{6}", code):
            self.message.emit("请输入手机上显示的六位配对码")
            return
        if command in ("pair", "connect", "disconnect"):
            self.pending_pair = None
            self.network = network
            self.run_adb([command, target], code if command == "pair" else "")

    def run_adb(self, args, code=""):
        program = tool("adb")
        if not program:
            if args[0] == "mdns":
                self.discovered(False, "")
                return
            self.error = "未安装 ADB"
            self.changed.emit()
            self.message.emit(self.error)
            return
        proc = QProcess(self)
        if args[0] == "devices":
            self.scan = proc
        elif args[0] == "mdns":
            self.discovery = proc
        else:
            self.action = proc
            self.message.emit("正在处理连接请求…")
        if args[0] == "connect":
            proc.setProcessChannelMode(QProcess.MergedChannels)
        else:
            proc.setStandardErrorFile(QProcess.nullDevice())
        proc.finished.connect(self.completed)
        proc.errorOccurred.connect(self.failed)
        timeout = QTimer(proc)
        timeout.setSingleShot(True)
        timeout.timeout.connect(proc.kill)
        timeout.start(15000 if proc is self.action else 6000)
        proc.start(program, args)
        if code:
            proc.write((code + "\n").encode("ascii"))
        proc.closeWriteChannel()

    def failed(self, error):
        if error == QProcess.FailedToStart:
            self.completed(-1, QProcess.CrashExit)

    def completed(self, code, status):
        proc = self.sender()
        proc.deleteLater()
        if not self.allowed or proc not in (self.scan, self.action, self.discovery):
            return
        ok = status == QProcess.NormalExit and code == 0
        text = bytes(proc.readAllStandardOutput()).decode(errors="replace")
        if proc is self.discovery:
            self.discovery = None
            self.discovered(ok, text)
            return
        if proc is self.action:
            self.action = None
            command, target = proc.arguments()
            if command == "pair":
                success = ok and "successfully paired" in text.lower()
                note = "配对成功，请改用无线调试主页的连接端口" if success else "配对失败，请检查配对端口和配对码"
                guid = re.search(r"\[guid=([a-zA-Z0-9_.-]+)\]", text)
                if success and guid:
                    self.pending_pair = (guid[1], target.partition(":")[0], monotonic() + 20)
                    note = "配对成功，正在查找这台手机的连接端口…"
                    # A query started before pairing may still contain an old port.
                    if self.discovery:
                        self.discovery.kill()
                        self.discovery = None
            elif command == "connect":
                if "connection refused" not in text.lower():
                    self.pending_pair = None
                if ok and any(line.lower().startswith(("connected to ", "already connected to "))
                              for line in text.splitlines()):
                    self.connected.emit(target, self.network)
                    note = f"已连接 {target}，请在手机上确认调试授权"
                elif self.network:
                    note = "连接失败，请确认手机已开启网络 ADB，并核对 IP 和端口"
                elif "connection refused" in text.lower():
                    note = "手机拒绝连接，请核对无线调试主页的最新连接端口"
                    for service in self.services:
                        if service.kind == "_adb-tls-connect" and service.endpoint == target:
                            self.refused[service] = monotonic() + 30
                elif "authenticate" in text.lower():
                    note = "无线调试认证失败，请在手机上重新配对"
                else:
                    note = "连接失败，请使用无线调试主页的连接端口并检查配对状态"
            else:
                success = ok and text.strip().lower().startswith("disconnected")
                note = f"已断开 {target}" if success else "无法断开，请核对已连接的设备地址"
            self.message.emit(note)
            self.refresh()
            return
        self.scan = None
        previous = self.devices
        self.error = "" if ok else "ADB 读取失败，请刷新重试"
        if ok:
            self.devices = parse_devices(text)
        self.changed.emit()
        if ok:
            for serial, device in self.devices.items():
                old = previous.get(serial)
                if device.state == "device" and (not old or old.state != "device"):
                    self.arrived.emit(serial)
