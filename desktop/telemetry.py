"""Numeric samples for the fleet history."""
from pathlib import Path
from shutil import disk_usage

from monitor import memory, temperature
from peripherals import read


def sample():
    result = {}
    mem = memory(read(Path("/proc/meminfo")))
    if mem and mem[1]:
        result["内存占用"] = f"{100 * mem[0] / mem[1]:.1f}%"
    try:
        disk = disk_usage("/")
        if disk.total:
            result["系统盘占用"] = f"{100 * disk.used / disk.total:.1f}%"
    except OSError:
        pass
    value = temperature()
    if value.endswith(" °C"):
        result["温度"] = value.split()[0]
    for nic in sorted(Path("/sys/class/net").glob("*")):
        if (nic / "device").exists() and not (nic / "wireless").exists():
            result["唤醒地址"] = read(nic / "address")
            break
    return result
