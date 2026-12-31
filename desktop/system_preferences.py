"""Validated local settings. Never replay arbitrary commands from a backup."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

CHOICES = {
    "theme": ("light", "dark", "auto"), "accent": ("blue", "purple", "green", "orange"),
    "wallpaper": ("waves", "ocean", "dusk", "plain"), "font": (15, 16, 17),
    "cursor": (0, 24, 28, 32, 40, 48), "lock": (120, 60, 300, 600),
    "idle": (0, 5, 10, 15, 30, 60), "suspend": (0, 15, 30, 60, 120),
    "layout": ("us", "gb", "de", "fr", "jp", "cn"),
    "delay": (500, 250, 300, 650, 750, 1000), "rate": (30, 15, 45),
    "numlock": ("on", "off"), "clock": (True, False), "seconds": (False, True),
    "twelve": (False, True), "contrast": (False, True), "motion": (False, True),
    "adaptive": (True, False), "economy": (False, True), "dynamicSky": (False, True),
    "awake": (False, True),
}


def folder():
    return Path(os.environ.get("THINOS_PREFS_DIR") or Path.home() / ".config/thinos")


def valid_mac(value):
    return (isinstance(value, str) and re.fullmatch(r"(?:[0-9A-F]{2}:){5}[0-9A-F]{2}", value)
            and not int(value[:2], 16) & 1 and value != "00:00:00:00:00:00")


def valid(key, value):
    if key == "recovery":
        return value is None or (isinstance(value, dict) and set(value) == {"adapter", "uuid"}
                and isinstance(value["adapter"], str) and re.fullmatch(r"[\w][\w.-]{0,14}", value["adapter"])
                and isinstance(value["uuid"], str)
                and re.fullmatch(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", value["uuid"]))
    if key == "wake":
        return isinstance(value, dict) and len(value) <= 32 and all(
            re.fullmatch(r"[a-z0-9-]{8,40}", pid) and isinstance(item, dict)
            and set(item) == {"host", "mac"} and isinstance(item["host"], str)
            and 0 < len(item["host"]) <= 253 and valid_mac(item["mac"])
            for pid, item in value.items())
    if key in CHOICES:
        return type(value) is type(CHOICES[key][0]) and value in CHOICES[key]
    if key in ("sink", "source"):
        return isinstance(value, str) and re.fullmatch(r"[\w][\w.:-]{0,255}", value)
    if key == "mouse":
        return (isinstance(value, dict) and set(value) == {"name", "properties"}
                and isinstance(value["name"], str) and 0 < len(value["name"]) <= 256
                and isinstance(value["properties"], dict)
                and all(valid_property(k, v) for k, v in value["properties"].items()))
    if key == "screens":
        return isinstance(value, dict) and 0 < len(value) <= 32 and all(
            re.fullmatch(r"[\w.-]+", name) and isinstance(data, dict)
            and set(data) == {"mode", "rate", "position", "rotation", "brightness", "primary"}
            and all(isinstance(data[k], str) for k in data if k != "primary")
            and type(data["primary"]) is bool and data["rotation"] in ("left", "right", "normal", "inverted")
            and re.fullmatch(r"\d+x\d+", data["mode"]) and re.fullmatch(r"\d+(\.\d+)?", data["rate"])
            and re.fullmatch(r"-?\d+x-?\d+", data["position"])
            and re.fullmatch(r"\d+(\.\d+)?", data["brightness"]) and .2 <= float(data["brightness"]) <= 1
            for name, data in value.items())
    return False


def valid_property(name, values):
    if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
        return False
    if name == "Accel Speed":
        return len(values) == 1 and re.fullmatch(r"-?\d+(\.\d+)?", values[0]) and abs(float(values[0])) <= 1
    if name == "Accel Profile Enabled":
        return values in (["1", "0"], ["0", "1"], ["1", "0", "0"], ["0", "1", "0"])
    return name in ("Left Handed Enabled", "Natural Scrolling Enabled") and values in (["1"], ["0"])


def load_json(name):
    path = folder() / name
    try:
        if path.stat().st_size > 65536:
            raise ValueError("文件过大")
        return json.loads(path.read_text("utf8"))
    except RecursionError:
        raise ValueError("配置嵌套过深") from None


def validated(name):
    data = load_json(name)
    if not isinstance(data, dict) or not all(valid(k, v) for k, v in data.items()):
        raise ValueError("设置值无效")
    return data


def read(name="system.json"):
    try:
        return validated(name)
    except (ValueError, OSError):
        if name != "system.json":
            raise ValueError("备份不可用") from None
    if not (folder() / "automatic.json").exists():
        return {}
    import protection
    if not all(protection.options().values()):
        return {}
    return protection.restore_preferences() or {}


def atomic_json(name, data):
    payload = json.dumps(data, ensure_ascii=False, indent=2).encode("utf8")
    if len(payload) > 65536:
        raise ValueError("设置文件过大")
    root = folder()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=root, delete=False) as tmp:
        path = Path(tmp.name)
        try:
            tmp.write(payload)
            tmp.flush()
            os.fsync(tmp.fileno())
        except OSError:
            tmp.close()
            path.unlink(missing_ok=True)
            raise
    try:
        path.replace(root / name)
        if hasattr(os, "O_DIRECTORY"):
            fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
    finally:
        path.unlink(missing_ok=True)


def write(data, name="system.json"):
    if not isinstance(data, dict) or not all(valid(k, v) for k, v in data.items()):
        raise ValueError("设置值无效")
    atomic_json(name, data)
    if name == "system.json":
        import protection
        if protection.options()["backup"]:
            protection.snapshot(data)


def remember(widget, **values):
    try:
        write(read() | values)
        return True
    except (OSError, ValueError):
        widget.note.setText("无法保存设置，请检查配置目录或可用空间。")
        return False


def dpms(minutes):
    return ["s", "off", "+dpms", "dpms", "0", "0", str(minutes * 60)]


def run(*args):
    result = subprocess.run(args, capture_output=True, timeout=4, check=True,
                            env=os.environ | {"LC_ALL": "C.UTF-8"})
    return result.stdout.decode(errors="replace")


def snapshot(query, verbose):
    from settings import modes
    from display import outputs
    active = {old[0]: old for _, (_, old) in modes(query)}
    primary = re.findall(r"^([\w.-]+) connected primary ", query, re.M)
    return {name: dict(mode=active[name][1], rate=active[name][2], position=pos,
                       rotation=rotation, brightness=brightness or "1", primary=name in primary)
            for name, (pos, rotation, brightness) in dict(outputs(verbose)).items() if name in active}


def screen_args(screens):
    args = []
    for name, data in screens.items():
        args.extend(["--output", name, "--mode", data["mode"], "--rate", data["rate"],
                     "--pos", data["position"], "--rotate", data["rotation"],
                     "--brightness", data["brightness"]])
        if data["primary"]:
            args.append("--primary")
    return args


def restore_display(screens):
    from settings import modes
    query = run("xrandr", "--query")
    old = snapshot(query, run("xrandr", "--verbose"))
    supported = {mode for _, (mode, _) in modes(query)}
    if old == screens or old.keys() != screens.keys() or any(
            (name, d["mode"], d["rate"]) not in supported for name, d in screens.items()):
        return
    args = screen_args(screens)
    run("xrandr", "--dryrun", *args)
    try:
        run("xrandr", *args)
    except (OSError, subprocess.SubprocessError):
        run("xrandr", *screen_args(old))
        raise


def restore():
    from input_devices import pointers
    prefs = read()
    commands = []
    if "layout" in prefs:
        commands.append(["setxkbmap", "-layout", prefs["layout"]])
    if "rate" in prefs:
        commands.append(["xset", "r", "rate", str(prefs.get("delay", 500)), str(prefs["rate"])])
    if "numlock" in prefs:
        commands.append(["numlockx", prefs["numlock"]])
    if "idle" in prefs:
        commands.append(["xset", *dpms(prefs["idle"])])
    for kind in ("sink", "source"):
        if kind in prefs:
            commands.append(["pactl", "set-default-" + kind, prefs[kind]])
    errors = (OSError, subprocess.SubprocessError)
    if "mouse" in prefs:
        mouse = prefs["mouse"]
        try:
            ids = [i for name, i in pointers(run("xinput", "list", "--short")) if name == mouse["name"]]
            if len(ids) == 1:
                for prop, values in mouse["properties"].items():
                    commands.append(["xinput", "set-prop", ids[0], "libinput " + prop, *values])
        except errors:
            print("鼠标读取失败")
    for command in commands:
        try:
            run(*command)
        except errors:
            print(command[0], "设置恢复失败")
    if "screens" in prefs:
        try:
            restore_display(prefs["screens"])
        except errors:
            print("显示设置恢复失败")


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    restore()
