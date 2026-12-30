"""Hardware inventory from procfs, sysfs and the VA-API driver."""
import os
from pathlib import Path
import re
from shutil import disk_usage

from monitor import capacity, memory, temperature
from peripherals import read
from settings import Controls
from visual import label


def inventory():
    cpu = read(Path("/proc/cpuinfo"))
    model = re.search(r"^(?:model name|Hardware)\s*:\s*(.+)$", cpu, re.M)
    yield "处理器", f"{model[1] if model else '—'} · {os.cpu_count() or '—'} 逻辑核心 · {temperature()}"
    yield "内存已用 / 总量", capacity(memory(read(Path("/proc/meminfo"))))
    for disk in sorted(Path("/sys/block").glob("*")):
        if not (disk / "device").exists():
            continue
        size = read(disk / "size")
        if size.isdecimal():
            yield disk.name, f"{read(disk / 'device/model', '—')} · {int(size)/2**21:.1f} GiB"
    try:
        disk = disk_usage("/")
        yield "系统盘可用 / 总量", capacity((disk.free, disk.total))
    except OSError:
        pass
    for node in sorted(Path("/sys/class/net").glob("*")):
        if node.name != "lo":
            speed = read(node / "speed")
            yield node.name, " · ".join([read(node / "address", "—"),
                                         node.joinpath("device/driver").resolve().name
                                         if (node / "device/driver").exists() else "虚拟接口",
                                         speed + " Mbps" if speed.isdecimal() else "—"])
    dmi = Path("/sys/class/dmi/id")
    yield "主板", read(dmi / "board_name", "—")
    yield "设备序列号", read(dmi / "product_serial", "不可用")
    system = re.search(r'^PRETTY_NAME="?([^"\n]+)', read(Path("/etc/os-release")), re.M)
    yield "系统", (system[1] if system else "—") + " · " + read(Path("/proc/sys/kernel/osrelease"), "—")
    seconds = read(Path("/proc/uptime")).partition(".")[0]
    if seconds.isdigit():
        minutes = int(seconds) // 60
        yield "已运行", f"{minutes//1440} 天 {minutes//60%24} 小时 {minutes%60} 分钟"


class Hardware(Controls):
    def __init__(self):
        super().__init__("硬件信息")
        self.info = label()
        self.info.setWordWrap(True)
        self.form.addRow(self.info)
        self.graphics = label()
        self.graphics.setWordWrap(True)
        self.form.addRow("显卡", self.graphics)
        self.adapters = label()
        self.adapters.setWordWrap(True)
        self.form.addRow("PCI 网卡", self.adapters)

    def refresh(self):
        if self.process:
            return
        self.info.setText("\n\n".join(f"{name}     {value}" for name, value in inventory()))
        self.run("lspci", ["-nn"], self.gpu)

    def gpu(self, ok, output):
        entries = [line for line in output.splitlines()
                   if any(tag in line for tag in ("[0300]", "[0302]", "[0380]"))]
        self.graphics.setText("\n".join(entries) or "不可用")
        network = [line for line in output.splitlines() if re.search(r"\[02[0-9a-fA-F]{2}\]", line)]
        self.adapters.setText("\n".join(network) or "不可用")
        self.run("vainfo", [], self.codecs)

    def codecs(self, ok, output):
        codecs = sorted(set(re.findall(r"VAProfile(\w+)\s*:\s*VAEntrypointVLD", output)))
        self.note.setText("VA-API 硬解    " + ("、".join(codecs) if ok and codecs else "未检测到"))
