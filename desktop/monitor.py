"""Local counter deltas. Never treat host traffic as per-session throughput."""
from collections import deque
from ipaddress import IPv4Address
from pathlib import Path
import re
from shutil import disk_usage
from time import monotonic

from PySide6.QtCore import QProcess, QProcessEnvironment, QTimer, QPointF
from PySide6.QtGui import QPainter, QColor, QPolygonF
from PySide6.QtWidgets import QComboBox, QWidget

from config_api import valid_host
from peripherals import read
from settings import Controls
from visual import colors, label, stroke


def memory(text):
    values = {}
    for line in text.splitlines():
        key, _, value = line.partition(":")
        fields = value.split()
        if fields and fields[0].isdigit():
            values[key] = int(fields[0]) * 1024
    total = values.get("MemTotal")
    if total and "MemAvailable" in values:
        return total - values["MemAvailable"], total


def counters(cpu, net):
    fields = cpu.partition("\n")[0].split()[1:9]
    usage = None
    if len(fields) >= 4 and all(s.isdecimal() for s in fields):
        values = list(map(int, fields))
        usage = (sum(values), sum(values[3:5]))
    traffic = {}
    for line in net.splitlines():
        name, _, data = line.partition(":")
        parts = data.split()
        if name.strip() != "lo" and len(parts) >= 9 and parts[0].isdigit() and parts[8].isdigit():
            traffic[name.strip()] = int(parts[0]), int(parts[8])
    return usage, traffic


def rates(previous, current, elapsed):
    old, before = previous
    new, after = current
    load = None
    if old and new and new[0] > old[0] and new[1] >= old[1]:
        load = max(0, 100 * (1 - (new[1] - old[1]) / (new[0] - old[0])))
    common = before.keys() & after.keys()
    if not common or elapsed <= 0:
        return load, None, None
    speeds = [sum(max(0, after[k][i] - before[k][i]) for k in common) * 8 / elapsed / 1e6
              for i in (0, 1)]
    return load, *speeds


def temperature(root=Path("/sys/class")):
    for zone in root.glob("thermal/thermal_zone*"):
        kind = read(zone / "type").lower()
        if "cpu" in kind or "x86_pkg" in kind:
            value = read(zone / "temp")
            if value.isdigit():
                return f"{int(value)/1000:.1f} °C"
    for chip in root.glob("hwmon/hwmon*"):
        if read(chip / "name") in ("coretemp", "k10temp", "zenpower"):
            value = read(chip / "temp1_input")
            if value.isdigit():
                return f"{int(value)/1000:.1f} °C"
    return "—"


def default_route():
    routes = []
    for line in read(Path("/proc/net/route")).splitlines()[1:]:
        fields = line.split()
        if len(fields) < 8 or fields[1] != "00000000" or fields[7] != "00000000":
            continue
        try:
            if int(fields[3], 16) & 1:
                gateway = IPv4Address(bytes.fromhex(fields[2])[::-1])
                routes.append((int(fields[6]), fields[0], str(gateway) if int(gateway) else ""))
        except ValueError:
            continue
    return min(routes)[1:] if routes else ("", "")


def hardware_metrics(adapter, root=Path("/sys/class")):
    gpu = []
    fans = []
    for card in sorted(root.glob("drm/card[0-9]*")):
        if not re.fullmatch(r"card\d+", card.name):
            continue
        freq = read(card / "gt_cur_freq_mhz")
        busy = read(card / "device/gpu_busy_percent")
        if freq.isdecimal():
            gpu.append(f"{freq} MHz")
        if busy.isdecimal() and int(busy) <= 100:
            gpu.append(f"{busy}%")
    for fan in sorted(root.glob("hwmon/hwmon*/fan*_input")):
        rpm = read(fan)
        if rpm.isdecimal():
            fans.append(f"{rpm} RPM")
    device = root / "net" / adapter
    speed = read(device / "speed")
    link = [adapter] if adapter else []
    if speed.isdecimal() and int(speed) > 0:
        link.append(f"{speed} Mbps")
    duplex = {"full": "全双工", "half": "半双工"}.get(read(device / "duplex"))
    if duplex:
        link.append(duplex)
    errors = [read(device / "statistics" / name, "—") for name in ("rx_errors", "tx_errors")]
    return (" · ".join(gpu) or "—", " · ".join(link) or "—", " / ".join(errors), " · ".join(fans) or "—")


def latency(output):
    match = re.search(r"time[=<]([0-9]+(?:\.[0-9]+)?)\s*ms", output)
    return float(match[1]) if match else None


def quality(samples):
    if not samples:
        return None, None, None
    replies = [value for value in samples if value is not None]
    changes = [abs(b - a) for a, b in zip(samples, list(samples)[1:]) if a is not None and b is not None]
    mean = sum(replies) / len(replies) if replies else None
    lost = (len(samples) - len(replies)) * 100 / len(samples)
    return mean, lost, sum(changes) / len(changes) if changes else None


def capacity(pair):
    return f"{pair[0]/2**30:.1f} / {pair[1]/2**30:.1f} GiB" if pair else "—"


class Trend(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumHeight(92)
        self.samples = deque(maxlen=60)

    def paintEvent(self, event):
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.Antialiasing)
            theme = colors(self.palette().windowText().color().lightness() < 128)
            painter.setPen(QColor(theme["rule"]))
            painter.setBrush(QColor(theme["field"]))
            painter.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 8, 8)
            painter.translate(8, 7)
            painter.setBrush(QColor("transparent"))
            width, height = self.width() - 16, self.height() - 14
            for i in range(5):
                y = (height - 2) * i // 4
                painter.drawLine(0, y, width, y)
            for index, color in enumerate((theme["accent"], theme["teal"])):
                painter.setPen(stroke(color, 2))
                points = QPolygonF()
                for i, sample in enumerate(self.samples):
                    if sample[index] is None:
                        painter.drawPolyline(points)
                        points.clear()
                        continue
                    points.append(QPointF(i * width / 59,
                                          1 + (height - 3) * (1 - sample[index] / 100)))
                painter.drawPolyline(points)


class NetworkQuality(Controls):
    def __init__(self, profiles):
        super().__init__("网络质量")
        self.target = QComboBox()
        self.target.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.target.addItem("默认网关", "")
        for profile in profiles:
            if valid_host(profile["host"]):
                self.target.addItem(f"{profile['name']} · {profile['host']}", profile["host"])
        self.form.addRow("检测目标", self.target)
        self.result = label("等待采样")
        self.result.setWordWrap(True)
        self.form.addRow(self.result)
        self.history = Trend()
        self.form.addRow(self.history)
        self.samples = deque(maxlen=60)
        self.host = ""
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.probe)
        self.limit = QTimer(self)
        self.limit.setSingleShot(True)
        self.process = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("LC_ALL", "C")
        self.process.setProcessEnvironment(env)
        self.limit.timeout.connect(self.process.kill)
        self.process.finished.connect(self.received)
        self.process.errorOccurred.connect(self.failed)
        self.target.currentIndexChanged.connect(self.reset)

    def showEvent(self, event):
        super().showEvent(event)
        self.timer.start(1000)
        self.reset()

    def hideEvent(self, event):
        self.stop()
        super().hideEvent(event)

    def stop(self):
        self.timer.stop()
        self.cancel()

    def cancel(self):
        self.host = ""
        self.limit.stop()
        if self.process.state() != QProcess.NotRunning:
            self.process.kill()
            self.process.waitForFinished(500)

    def reset(self):
        self.cancel()
        self.clear_samples()
        self.probe()

    def clear_samples(self):
        self.samples.clear()
        self.history.samples.clear()
        self.history.update()
        self.result.setText("等待采样")
        self.note.clear()

    def probe(self):
        if not self.timer.isActive() or self.process.state() != QProcess.NotRunning:
            return
        host = self.target.currentData() or default_route()[1]
        if self.host != host:
            self.clear_samples()
            self.host = host
        if not host:
            self.result.setText("未发现 IPv4 网关")
            return
        self.limit.start(2500)
        self.process.start("ping", ["-4", "-n", "-c", "1", "-W", "1", host])

    def failed(self, error):
        if error == QProcess.FailedToStart:
            self.limit.stop()
            self.timer.stop()
            self.result.setText("无法启动 ping")

    def received(self, code, status):
        self.limit.stop()
        output = bytes(self.process.readAllStandardOutput()).decode(errors="replace")
        if not self.host:
            return
        value = latency(output)
        if status != QProcess.NormalExit or code not in (0, 1) or (code == 0 and value is None):
            self.result.setText("检测失败，请检查网络、域名和 ping 权限")
            return
        self.samples.append(value)
        mean, loss, jitter = quality(self.samples)
        def ms(number):
            return "—" if number is None else f"{number:.2f} ms"

        self.result.setText(f"平均延迟 {ms(mean)}    ·    丢包 {loss:.1f}%    ·    抖动 {ms(jitter)}")
        peak = max((v for v in self.samples if v is not None), default=0)
        self.history.samples.clear()
        for v in self.samples:
            self.history.samples.append((100 * v / (peak or 1) if v is not None else None, 100 if v is None else 0))
        self.history.update()
        self.note.setText(f"最近 {len(self.samples)} 次 ICMP 检测   ·   延迟峰值 {ms(peak)}   ·   绿色尖峰表示未响应"
                          if mean is not None else "目标未响应 ICMP，可能禁用了 ping。")


class Monitor(Controls):
    def __init__(self):
        super().__init__("本机性能")
        self.history = Trend()
        self.form.addRow(label("强调色 CPU  ·  绿色内存  ·  最近 60 次采样", "muted"))
        self.form.addRow(self.history)
        self.values = []
        for title in ("CPU", "内存", "系统盘", "下载 / 上传", "CPU 温度",
                      "GPU", "默认网卡", "累计接收 / 发送错误", "风扇转速"):
            value = label("—")
            value.setWordWrap(True)
            self.form.addRow(title, value)
            self.values.append(value)
        self.previous = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)

    def showEvent(self, event):
        super().showEvent(event)
        self.previous = None
        self.history.samples.clear()
        from system_preferences import read as preferences
        self.timer.start(3000 if preferences().get("economy") else 1000)

    def hideEvent(self, event):
        self.stop()
        super().hideEvent(event)

    def refresh(self):
        now = monotonic()
        current = counters(read(Path("/proc/stat")), read(Path("/proc/net/dev")))
        load = down = up = None
        if self.previous:
            load, down, up = rates(self.previous, current, now - self.last_time)
        self.previous, self.last_time = current, now
        mem = memory(read(Path("/proc/meminfo")))
        self.history.samples.append((load, 100 * mem[0] / mem[1] if mem else None))
        self.history.update()
        try:
            disk = disk_usage("/")
            space = capacity((disk.used, disk.total))
        except OSError:
            space = "—"
        values = ["—" if load is None else f"{load:.1f}%", capacity(mem), space,
                  "—" if down is None else f"{down:.2f} / {up:.2f} Mbps", temperature()]
        values.extend(hardware_metrics(default_route()[0]))
        for widget, value in zip(self.values, values):
            widget.setText(value)
        self.note.setText("网络速率为本机非回环接口合计。")

    def stop(self):
        self.timer.stop()
        super().stop()
