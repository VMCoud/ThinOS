"""Local counter deltas. Never treat host traffic as per-session throughput."""
from collections import deque
from pathlib import Path
from shutil import disk_usage
from time import monotonic

from PySide6.QtCore import QTimer, QPointF
from PySide6.QtGui import QPainter, QColor, QPolygonF
from PySide6.QtWidgets import QWidget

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


class Monitor(Controls):
    def __init__(self):
        super().__init__("本机性能")
        self.history = Trend()
        self.form.addRow(label("蓝色 CPU  ·  绿色内存  ·  最近 60 次采样", "muted"))
        self.form.addRow(self.history)
        self.values = []
        for title in ("CPU", "内存", "系统盘", "下载 / 上传", "CPU 温度"):
            value = label("—")
            self.form.addRow(title, value)
            self.values.append(value)
        self.previous = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)

    def showEvent(self, event):
        super().showEvent(event)
        self.previous = None
        self.history.samples.clear()
        self.timer.start(1000)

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
        for widget, value in zip(self.values, values):
            widget.setText(value)
        self.note.setText("网络速率为本机非回环接口合计。")

    def stop(self):
        self.timer.stop()
        super().stop()
