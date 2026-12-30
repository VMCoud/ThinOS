"""One allowlisted operation per child. Only stdin carries Wi-Fi credentials."""
import json
import os
from pathlib import Path
import re
import select
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from audio import devices
from bluetooth import discovered
from display import outputs
from network import BUS, DEVICE_PATH, MAC, access_points, active_interfaces, settings_args
from peripherals import connected
from printer import queues
from settings import display_args, modes
from usb import volumes


def run(*args, data="", timeout=6):
    result = subprocess.run(args, input=data.encode(), capture_output=True, check=True,
                            timeout=timeout, env=os.environ | {"LC_ALL": "C"})
    return result.stdout.decode(errors="replace")


def interfaces():
    text = run("nmcli", "-t", "-e", "no", "-f", "DEVICE,TYPE,CON-UUID,DBUS-PATH", "device", "status")
    radios = {}
    for line in text.splitlines():
        fields = line.split(":")
        if len(fields) == 4 and fields[1] == "wifi" and re.fullmatch(DEVICE_PATH, fields[3]):
            radios[fields[0]] = fields[3]
    return dict(active_interfaces(text)), radios


def audio_list(kind):
    text = run("pactl", "--format=json", "list", kind + "s")
    return [[name, f"{label} · {value}%{' · 静音' if mute else ''}"]
            for label, (name, value, mute) in devices(text, kind == "source")]


def inventory():
    result = {"usb": [f"{p.name} · {p.identifier}" for p in connected()],
              "storage": [[path, f"{path} · {size / 2**30:.1f} GiB", bool(mount)]
                          for path, size, mount in volumes()]}
    checks = {
        "sink": lambda: audio_list("sink"),
        "source": lambda: audio_list("source"),
        "printer": lambda: list(queues(run("lpstat", "-p"))),
        "bluetooth": lambda: [[addr, name] for name, addr in discovered(run("bluetoothctl", "devices"))],
        "modes": lambda: [[*mode, label] for label, (mode, _) in modes(run("xrandr", "--query"))],
        "interfaces": lambda: [list(items) for items in interfaces()],
        "wifi": lambda: [[addr, label] for label, addr in access_points(run(
            "nmcli", "-t", "-e", "no", "-f", "BSSID,SIGNAL,SECURITY,SSID",
            "device", "wifi", "list", "--rescan", "yes", timeout=18))],
    }
    for key, check in checks.items():
        try:
            result[key] = check()
        except (OSError, ValueError, subprocess.SubprocessError):
            result[key] = []
    while len(json.dumps(result, ensure_ascii=False).encode()) > 15000:
        longest = max(result, key=lambda k: len(json.dumps(result[k])))
        result[longest].pop()
    return result


def confirmed():
    print("试用至 " + str(int(time.time()) + 45), flush=True)
    ready, _, _ = select.select([sys.stdin], [], [], 45)
    return bool(ready) and sys.stdin.readline().strip() == "confirm"


def screen(a):
    target = a["target"]
    chosen = (target, a["size"], a["rate"])
    available = dict(pair for _, pair in modes(run("xrandr", "--query")))
    screens = dict(outputs(run("xrandr", "--verbose")))
    if chosen not in available or target not in screens or a["rotate"] not in ("normal", "left", "right", "inverted"):
        raise ValueError
    args = display_args(chosen) + ["--rotate", a["rotate"]]
    if a.get("relative"):
        if a["relative"] not in ("right-of", "left-of", "above", "below", "same-as"):
            raise ValueError
        if a["other"] == target or a["other"] not in screens:
            raise ValueError
        args += ["--" + a["relative"], a["other"]]
    restore = []
    for name, (pos, rotation, _) in screens.items():
        old = next(mode for mode in available.values() if mode[0] == name)
        restore += display_args(old) + ["--pos", pos, "--rotate", rotation]
    keep = False
    try:
        run("xrandr", *args)
        keep = confirmed()
    finally:
        if not keep:
            run("xrandr", *restore)
    return keep


def network(kind, a, password):
    active, radios = interfaces()
    name = a["target"]
    if kind == "ipv4":
        _, uid, path = active[name]
        values = settings_args(a["action"] == "manual", a.get("address", ""), a.get("gateway", ""), a.get("dns", ""))
        command = ["device", "modify", name, *values]
    else:
        path = radios[name]
        if kind == "wifi":
            if not re.fullmatch(MAC, a["address"]) or any(c in password for c in "\r\n\0"):
                raise ValueError
            command = ["--ask", "-w", "20", "device", "wifi", "connect", a["address"], "ifname", name]
        else:
            command = ["device", "disconnect", name]
    raw = run("busctl", *BUS, "CheckpointCreate", "aouu", "1", path, "100", "2")
    checkpoint = re.fullmatch(r'o "(/org/freedesktop/NetworkManager/Checkpoint/\d+)"', raw.strip())
    if not checkpoint:
        raise ValueError
    keep = False
    try:
        run("nmcli", *command, data=password + "\n" if password else "", timeout=25)
        if confirmed():
            if kind == "ipv4":
                if run("nmcli", "-g", "GENERAL.CON-UUID", "device", "show", name).strip() != uid:
                    raise ValueError
                run("nmcli", "connection", "modify", "uuid", uid, *values)
            run("busctl", *BUS, "CheckpointDestroy", "o", checkpoint[1])
            keep = True
    finally:
        if not keep:
            run("busctl", *BUS, "CheckpointRollback", "o", checkpoint[1])
    return keep


def execute(job):
    kind = job["Kind"]
    if kind == "inventory":
        return json.dumps(inventory(), ensure_ascii=False)
    a = job["Params"]
    target = a["target"]
    action = a.get("action")
    if not target or target.startswith("-"):
        raise ValueError
    if kind in ("wifi", "wifiOff", "ipv4"):
        return "网络已保留" if network(kind, a, job.get("Password", "")) else "已请求回退网络"
    if kind == "display":
        return "显示已保留" if screen(a) else "显示已回退"
    if kind == "sound":
        device = a["type"]
        if device not in ("sink", "source") or target not in dict(audio_list(device)):
            raise ValueError
        if action == "default":
            run("pactl", "set-default-" + device, target)
        elif action in ("mute", "unmute"):
            run("pactl", "set-" + device + "-mute", target, "1" if action == "mute" else "0")
        elif action == "volume" and type(job["Value"]) is int and 0 <= job["Value"] <= 100:
            run("pactl", "set-" + device + "-volume", target, str(job["Value"]) + "%")
        else:
            raise ValueError
    elif kind == "printer" and target in queues(run("lpstat", "-p")):
        if action == "default":
            run("lpoptions", "-d", target)
        elif action == "test":
            run("lp", "-d", target, "-t", "ThinOS", data="ThinOS - Printer test\n0123456789\n")
        else:
            raise ValueError
    elif kind == "bluetooth" and action in ("connect", "disconnect") and re.fullmatch(MAC, target):
        if target not in dict((addr, label) for label, addr in discovered(run("bluetoothctl", "devices"))):
            raise ValueError
        run("bluetoothctl", action, target, timeout=30)
    elif kind == "storage":
        mount = {path: directory for path, _, directory in volumes()}[target]
        if not ((action == "mount" and not mount) or
                (action == "unmount" and mount.startswith(("/media/", "/run/media/")))):
            raise ValueError
        run("udisksctl", action, "--no-user-interaction", "-b", target, timeout=20)
    else:
        raise ValueError
    return "操作完成"


if __name__ == "__main__":
    try:
        print(execute(json.loads(sys.stdin.readline())))
    except (ValueError, KeyError, OSError, subprocess.SubprocessError, StopIteration):
        sys.exit(1)
