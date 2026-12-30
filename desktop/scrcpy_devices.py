"""Asynchronous Android discovery and explicit wireless pairing."""
from dataclasses import dataclass
import ipaddress
from pathlib import Path
import re
import shutil

from PySide6.QtCore import QObject, QProcess, QTimer, Signal


TOOLS = Path(__file__).resolve().parents[1] / "android"
SERIAL = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.:\-\[\]%]{0,254}")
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


class DeviceHub(QObject):
    changed = Signal()
    message = Signal(str)
    arrived = Signal(str)
    connected = Signal(str, bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.devices = {}
        self.allowed = False
        self.scan = self.action = None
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
            self.network = network
            self.run_adb([command, target], code if command == "pair" else "")

    def run_adb(self, args, code=""):
        program = tool("adb")
        if not program:
            self.error = "未安装 ADB"
            self.changed.emit()
            self.message.emit(self.error)
            return
        proc = QProcess(self)
        if args[0] == "devices":
            self.scan = proc
        else:
            self.action = proc
            self.message.emit("正在处理连接请求…")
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
        if not self.allowed or proc not in (self.scan, self.action):
            return
        ok = status == QProcess.NormalExit and code == 0
        text = bytes(proc.readAllStandardOutput()).decode(errors="replace")
        if proc is self.action:
            self.action = None
            command, target = proc.arguments()
            if command == "pair":
                success = ok and "successfully paired" in text.lower()
                note = "配对成功，请改用无线调试主页的连接端口" if success else "配对失败，请检查配对端口和配对码"
            elif command == "connect":
                if ok and text.strip().lower().startswith(("connected to ", "already connected to ")):
                    self.connected.emit(target, self.network)
                    note = f"已连接 {target}，请在手机上确认调试授权"
                elif self.network:
                    note = "连接失败，请确认手机已开启网络 ADB，并核对 IP 和端口"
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
