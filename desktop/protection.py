"""Local preference recovery and desktop supervision. No GUI dependencies."""
from datetime import datetime
import http.client
import os
from pathlib import Path
import shutil
import socket
import time

import system_preferences as prefs

DEFAULTS = {"heal": True, "backup": True}
TIMEOUT = 45


def options():
    try:
        data = prefs.load_json("protection.json")
        if isinstance(data, dict) and data.keys() == DEFAULTS.keys() and all(
                type(value) is bool for value in data.values()):
            return data
    except (ValueError, OSError):
        pass
    return DEFAULTS.copy()


def configure(**changes):
    if not changes.keys() <= DEFAULTS.keys() or any(type(v) is not bool for v in changes.values()):
        raise ValueError("系统保护选项无效")
    if changes.get("backup"):
        try:
            data = prefs.validated("system.json")
        except (ValueError, FileNotFoundError):
            pass
        else:
            prefs.atomic_json("automatic.json", data)
    prefs.atomic_json("protection.json", options() | changes)


def history():
    try:
        rows = prefs.load_json("protection-log.json")
        if isinstance(rows, list):
            return [s for s in rows[-30:] if isinstance(s, str) and len(s) <= 200]
    except (ValueError, OSError):
        pass
    return []


def record(message):
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        root = prefs.folder()
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (root / "protection.lock").open("a") as lock:
            if os.name == "posix":
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            prefs.atomic_json("protection-log.json", history()[-29:] + [f"{stamp}  {message}"])
    except (ValueError, OSError):
        print("无法写入系统保护记录", flush=True)


def snapshot(data):
    try:
        prefs.atomic_json("automatic.json", data)
        return True
    except (OSError, ValueError):
        record("自动备份写入失败")
        return False


def restore_preferences():
    try:
        data = prefs.validated("automatic.json")
    except (ValueError, OSError):
        return None
    try:
        prefs.atomic_json("system.json", data)
        record("桌面偏好缺失或损坏，已恢复自动备份")
    except (OSError, ValueError):
        record("已读取自动备份，写回桌面偏好失败")
    return data


def repair_on_start():
    try:
        current = prefs.validated("system.json")
    except (OSError, ValueError):
        if options()["heal"]:
            restore_preferences()
        return
    try:
        if prefs.validated("automatic.json") == current:
            return
    except (OSError, ValueError):
        pass
    snapshot(current)


def repair():
    if not any((prefs.folder() / key).exists() for key in ("system.json", "automatic.json")):
        prefs.atomic_json("system.json", {})
        return snapshot({}) if options()["backup"] else True
    try:
        data = prefs.validated("system.json")
    except (ValueError, OSError):
        if restore_preferences() is None:
            return False
        try:
            prefs.validated("system.json")
        except (ValueError, OSError):
            return False
        return True
    return snapshot(data) if options()["backup"] else True


def disk_status():
    total, _, free = shutil.disk_usage(Path.home())
    return free, free < min(total // 10, 1024 ** 3)


def reset_preferences(keep_network):
    current = prefs.validated("system.json") if (prefs.folder() / "system.json").exists() else {}
    if current:
        prefs.write(current, "backup.json")
    retained = {k: current[k] for k in ("wake", "recovery") if keep_network and k in current}
    prefs.write(retained)
    record("已还原本机桌面偏好")


def boot_id():
    try:
        return Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    except OSError:
        return ""


def failures():
    try:
        state = prefs.load_json("startup.json")
        if (isinstance(state, dict) and state.get("boot") == boot_id() and type(state.get("count")) is int
                and 0 <= state["count"] <= 6 and type(state.get("time")) is int
                and 0 <= time.monotonic() - state["time"] < 900):
            return state["count"]
    except (OSError, ValueError):
        pass
    return 0


def failure(reason):
    count = min(failures() + 1, 6)
    delay = (2, 5, 15, 30, 60, 300)[count - 1]
    try:
        prefs.atomic_json("startup.json", {"boot": boot_id(), "count": count, "time": int(time.monotonic())})
    except OSError:
        delay = 60
    record(f"{reason} · 连续 {count} 次 · {delay} 秒后重试")
    return delay


def safe_mode():
    return failures() >= 3 and options()["heal"]


def stable():
    try:
        (prefs.folder() / "startup.json").unlink()
    except OSError:
        return
    record("桌面与配置服务已持续正常运行 60 秒")


def server_responds():
    # A remote management job can temporarily pause /api/seat. Only check
    # the HTTP service here. Qt has an independent, local heartbeat.
    conn = http.client.HTTPConnection("127.0.0.1", 8765, timeout=1)
    try:
        conn.request("GET", "/api/health")
        return conn.getresponse().status == 200
    except (OSError, http.client.HTTPException):
        return False
    finally:
        conn.close()


class Watchdog:
    def __init__(self):
        self.reader, self.writer = socket.socketpair()
        self.reader.setblocking(False)
        self.last = time.monotonic()
        self.healthy_since = None
        self.recovered = False

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.writer.close()
        self.reader.close()

    def launch(self):
        fd = self.writer.fileno()
        return dict(pass_fds=(fd,), env=os.environ | {
            "THINOS_WATCH_FD": str(fd), "THINOS_SAFE_MODE": "1" if safe_mode() else "0"})

    def check(self, now):
        try:
            data = self.reader.recv(4096)
        except BlockingIOError:
            data = b""
        if data:
            if now - self.last > 6 or b"0" in data:
                self.healthy_since = None
            self.last = now
            if data.endswith(b"1"):
                if self.healthy_since is None:
                    self.healthy_since = now
                if not self.recovered and now - self.healthy_since >= 60:
                    stable()
                    self.recovered = True
            else:
                self.healthy_since = None
        if now - self.last >= TIMEOUT and options()["heal"]:
            return "桌面心跳超时"
        return ""


class ServiceWatch:
    def __init__(self):
        self.last = time.monotonic()
        self.next_probe = self.last + 5

    def stalled(self, now):
        if now < self.next_probe:
            return False
        self.next_probe = now + 5
        if server_responds():
            self.last = now
            return False
        return now - self.last >= TIMEOUT
