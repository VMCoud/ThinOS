"""Local seat bridge for explicitly supported operations."""
import json
from pathlib import Path
import sys
import time

from PySide6.QtCore import QObject, QProcess, QTimer
from PySide6.QtWidgets import QLineEdit
from settings import Controls
from visual import button
from monitor import counters, rates
from telemetry import sample

CONTROLS = {"inventory", "wifi", "wifiOff", "ipv4", "display", "sound", "bluetooth", "storage", "printer"}
TRIALS = {"wifi", "wifiOff", "ipv4", "display"}


def operation(kind, value, profile):
    if kind == "diagnose":
        host = profile.get("host", "")
        port = profile.get("port", 47989 if host else 0)
        return sys.executable, ["-I", "-B", "-X", "utf8", str(Path(__file__).with_name("diagnostics.py")),
                                 "check", host, str(port)]
    if kind in ("shutdown", "reboot", "suspend"):
        return "systemctl", ["--no-ask-password", "poweroff" if kind == "shutdown" else kind]
    if kind in ("mute", "unmute"):
        return "pactl", ["set-sink-mute", "@DEFAULT_SINK@", "1" if kind == "mute" else "0"]
    if kind == "volume" and type(value) is int and 0 <= value <= 100:
        return "pactl", ["set-sink-volume", "@DEFAULT_SINK@", f"{value}%"]
    raise ValueError("任务参数无效")


class Binding(Controls):
    def __init__(self, owner):
        super().__init__("集中管理")
        self.owner = owner
        self.address = QLineEdit()
        self.address.setPlaceholderText("https://管理中心域名:端口")
        self.name = QLineEdit()
        self.code = QLineEdit()
        self.code.setEchoMode(QLineEdit.Password)
        self.form.addRow("中心地址", self.address)
        self.form.addRow("设备名称", self.name)
        self.form.addRow("一次性注册码", self.code)
        self.bind = button("申请注册", self.join, "primary")
        self.leave = button("解除绑定", lambda: self.send("DELETE"))
        self.actions(self.bind, self.leave)
        self.reply = None

    def join(self):
        data = dict(URL=self.address.text().strip().rstrip("/"), Name=self.name.text().strip(),
                    Code=self.code.text().strip())
        self.code.clear()
        self.send("POST", data)

    def refresh(self):
        self.send("GET")

    def send(self, method, data=None):
        if self.reply or not self.owner.admin:
            return
        self.body.setEnabled(False)
        self.reply = self.owner.api.local("/api/bind", self.owner.admin, method, data)
        self.reply.finished.connect(self.loaded)

    def loaded(self):
        if self.sender() is not self.reply:
            return
        reply, self.reply = self.reply, None
        reply.deleteLater()
        self.body.setEnabled(True)
        try:
            data = json.loads(bytes(reply.readAll()))
        except ValueError:
            data = {}
        if "state" not in data:
            self.note.setText(data.get("error", "无法访问配置服务"))
            return
        bound = bool(data["url"])
        self.address.setText(data["url"])
        self.name.setText(data["name"])
        self.leave.setEnabled(bound)
        for field in (self.address, self.name, self.code, self.bind):
            field.setEnabled(not bound)
        self.note.setText(data["state"] + " · 刷新查看审批结果。审批后将同步本机配置、硬件与会话状态。")

    def stop(self):
        reply, self.reply = self.reply, None
        if reply:
            reply.abort()
            reply.deleteLater()


class RemoteControl(QObject):
    def __init__(self, owner, seat):
        super().__init__(owner)
        self.seat = seat
        self.owner = owner
        self.reply = self.result = self.job = None
        self.info = {}
        self.previous = None
        self.next_sample = 0
        self.proc = QProcess(self)
        self.proc.setStandardErrorFile(QProcess.nullDevice())
        self.trial = False
        self.proc.readyReadStandardOutput.connect(self.progress)
        self.proc.finished.connect(self.completed)
        self.proc.errorOccurred.connect(self.error)
        self.timeout = QTimer(self)
        self.timeout.setSingleShot(True)
        self.timeout.timeout.connect(self.proc.kill)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(2000)
        self.connected = False

    def poll(self):
        if self.reply or (self.job and not self.trial) or not self.owner.online:
            return
        if self.connected and time.monotonic() >= self.next_sample and self.proc.state() == QProcess.NotRunning:
            self.next_sample = time.monotonic() + 20
            self.timeout.start(10000)
            self.proc.start(sys.executable, ["-I", "-B", "-X", "utf8", str(Path(__file__).with_name("diagnostics.py")), "info"])
            return
        if not self.trial and self.proc.state() != QProcess.NotRunning:
            return
        session = "空闲"
        if self.owner.busy:
            session = "Moonlight" if self.owner.active_session is self.owner.stream else "RDP"
        info = self.info | {"会话": session}
        if self.connected:
            info.update(sample())
            try:
                now = time.monotonic()
                current = counters(Path("/proc/stat").read_text(), Path("/proc/net/dev").read_text())
                if self.previous:
                    load, down, up = rates(self.previous, current, now - self.last)
                    if load is not None:
                        info["CPU"] = f"{load:.1f}%"
                    if down is not None:
                        info["下载"], info["上传"] = f"{down:.2f}", f"{up:.2f}"
                        info["下载 / 上传"] = f"{down:.2f} / {up:.2f} Mbps"
                self.previous, self.last = current, now
            except OSError:
                pass
        self.sent = self.result
        self.reply = self.owner.api.local("/api/seat", self.seat, "POST",
                                          {"Info": info, "Result": self.result, "Busy": self.trial})
        self.reply.finished.connect(self.received)

    def received(self):
        reply, self.reply = self.reply, None
        reply.deleteLater()
        try:
            data = json.loads(bytes(reply.readAll()))
        except ValueError:
            return
        if not isinstance(data, dict) or "job" not in data:
            return
        if self.sent is self.result:
            self.result = None
        self.connected = data["state"] == "已连接"
        if self.trial and data.get("confirm") == self.job["ID"] and self.connected:
            self.proc.write(b"confirm\n")
            self.trial = False
        job = data["job"]
        if not job:
            return
        self.job = job
        if time.time() >= job["Expires"]:
            self.finish(False, "任务已过期")
            return
        if job["Kind"] == "disconnect":
            if self.owner.busy:
                self.owner.cancel()
            self.finish(True, "已请求断开" if self.owner.busy else "会话已结束")
            return
        if job["Kind"] in CONTROLS:
            self.timeout.start(110000)
            self.proc.start(sys.executable, ["-I", "-B", "-X", "utf8", str(Path(__file__).with_name("remote_devices.py"))])
            self.proc.write(json.dumps(job).encode() + b"\n")
            job.pop("Password", None)
            return
        cfg = self.owner.data or {}
        profile = next((p for p in cfg.get("profiles", []) if p["id"] == cfg["defaultId"]), {})
        try:
            program, args = operation(job["Kind"], job["Value"], profile)
        except ValueError:
            self.finish(False, "任务无效")
            return
        self.timeout.start(25000)
        self.proc.start(program, args)

    def progress(self):
        if self.job and self.job["Kind"] in TRIALS and self.proc.canReadLine():
            line = bytes(self.proc.peek(100)).decode(errors="replace")
            if line.startswith("试用至 "):
                detail = bytes(self.proc.readLine()).decode().strip()
                self.result = dict(ID=self.job["ID"], State="running", Detail=detail)
                self.trial = True
                self.poll()

    def error(self, error):
        if error == QProcess.FailedToStart:
            self.completed(-1, QProcess.CrashExit)

    def completed(self, code, status):
        self.timeout.stop()
        text = bytes(self.proc.readAllStandardOutput()).decode(errors="replace")
        ok = code == 0 and status == QProcess.NormalExit
        if not self.job:
            try:
                self.info = json.loads(text) if ok else {}
            except ValueError:
                self.info = {}
            return
        self.trial = False
        detail = "操作已提交"
        if self.job["Kind"] in CONTROLS:
            detail = text.strip()
            if "回退" in detail and self.job["Kind"] in TRIALS:
                self.finish(False, detail)
                return
        elif self.job["Kind"] == "diagnose":
            detail = text[:4000]
        self.finish(ok, detail if ok else "操作失败，请检查终端权限或服务")

    def finish(self, ok, detail):
        self.result = dict(ID=self.job["ID"], State="done" if ok else "failed", Detail=detail)
        self.job = None
        self.poll()
