"""Read-only seat checks. Report summaries and counts, never raw journals or credentials."""
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hardware import inventory
from peripherals import connected, read


def query(*args):
    try:
        result = subprocess.run(args, capture_output=True, timeout=3, env=os.environ | {"LC_ALL": "C"})
        if result.returncode == 0:
            return result.stdout.decode(errors="replace")
    except (OSError, subprocess.TimeoutExpired):
        pass
    return None


def snapshot():
    info = dict(inventory())
    info["主机名"] = socket.gethostname()
    info["IP"] = " ".join(re.findall(r"\binet ([0-9.]+)", query("ip", "-4", "-o", "addr", "show", "scope", "global") or "")) or "—"
    info["MAC"] = " · ".join(read(p) for p in Path("/sys/class/net").glob("*/address") if p.parent.name != "lo")
    return {k: v[:180] for k, v in list(info.items())[:48]}


def diagnose(host, port):
    lines = []
    route = query("ip", "-4", "route", "show", "default") or ""
    match = re.search(r"via ([0-9.]+)", route)
    if match:
        ok = query("ping", "-c", "1", "-W", "1", match[1]) is not None
        lines.append("网关  " + ("可达" if ok else "未响应 ICMP"))
    else:
        lines.append("网关  未发现 IPv4 默认网关")
    if host:
        try:
            address = socket.gethostbyname(host)
            lines.append("主机地址解析  成功")
            if port:
                try:
                    with socket.create_connection((address, port), timeout=2):
                        lines.append("远程端口  可达")
                except OSError:
                    lines.append("远程端口  无响应")
        except OSError:
            lines.append("主机地址解析  失败")
    else:
        lines.append("远程主机  无默认桌面")
    for name, args in (("音频服务", ["pactl", "info"]), ("显示", ["xrandr", "--query"]),
                       ("FreeRDP", ["xfreerdp3", "/version"])):
        lines.append(f"{name}  " + ("可用" if query(*args) is not None else "不可用"))
    engine = Path(__file__).resolve().parents[1] / "thinos-stream"
    lines.append("Moonlight  " + ("已安装" if os.access(engine, os.X_OK) else "不可用"))
    lines.append(f"USB  {len(list(connected()))} 台")
    log = query("journalctl", "-u", "thinos.service", "-n", "50", "--no-pager", "-o", "cat")
    if log and "No entries" not in log:
        for line in log.splitlines()[-8:]:
            category = next((name for marker, name in (
                ("error", "服务错误"), ("failed", "操作失败"), ("Started", "服务启动"),
                ("Stopped", "服务停止"), ("ThinOS Manager", "监听就绪"))
                if marker.lower() in line.lower()), "其他事件")
            lines.append("服务日志  " + category)
    else:
        lines.append("服务日志  无可读记录")
    return "\n".join(lines)


if __name__ == "__main__":
    if sys.argv[1] == "info":
        print(json.dumps(snapshot(), ensure_ascii=False))
    else:
        print(diagnose(sys.argv[2], int(sys.argv[3])))
