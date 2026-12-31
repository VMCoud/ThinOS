#!/usr/bin/python3 -I
"""Install the dedicated Debian console session or run its restricted login shell."""
from pathlib import Path
import http.client
import json
import os
import re
import socket
import subprocess
import sys
import time

ROOT = Path("/opt/ThinOS-linux")
SCRIPT = ROOT / "deploy/kiosk.py"
UNIT = Path("/etc/systemd/system/thinos.service")
GETTY = Path("/etc/systemd/system/getty@tty1.service.d/90-thinos.conf")
XORG = Path("/etc/X11/thinos.conf")
WM = Path("/etc/xdg/thinos/openbox.xml")
STATE = Path("/var/lib/thinos")
VIEWER = Path("/run/thinos/viewer.token")
PANEL = "thinos-seat"
SERVER = "thinos-config"

SERVICE = f"""[Unit]
Description=ThinOS local configuration
After=local-fs.target

[Service]
User={SERVER}
Group={PANEL}
StateDirectory=thinos
StateDirectoryMode=0700
RuntimeDirectory=thinos
RuntimeDirectoryMode=0750
UMask=0077
ExecStartPre={ROOT}/thinosd -state {STATE} -init
ExecStartPre=/usr/bin/install -m 0640 {STATE}/viewer.token {VIEWER}
ExecStartPre=/usr/bin/install -m 0640 {STATE}/seat.token /run/thinos/seat.token
ExecStart={ROOT}/thinosd -state {STATE} -web {ROOT}/web/dist
Restart=always
RestartSec=3
NoNewPrivileges=yes
PrivateTmp=yes
ProtectHome=yes
ProtectSystem=strict

[Install]
WantedBy=multi-user.target
"""
AUTOLOGIN = f"""[Unit]
Wants=thinos.service
After=thinos.service
StartLimitIntervalSec=0

[Service]
ExecStart=
ExecStart=-/sbin/agetty --autologin {PANEL} --noclear %I $TERM
RestartSec=6s
"""
POLICY_SOCKET = Path("/etc/systemd/system/thinos-policy.socket")
POLICY_SERVICE = POLICY_SOCKET.with_name("thinos-policy@.service")
SETTINGS_SOCKET = UNIT.with_name("thinos-settings.socket")
SETTINGS_SERVICE = UNIT.with_name("thinos-settings@.service")
SETTINGS_PATH = "/run/thinos-settings.sock"
POLICY_RULE = Path("/etc/polkit-1/rules.d/10-thinos-storage.rules")
UPDATE_PATH = Path("/etc/systemd/system/thinos-update.path")
UPDATE_UNIT = UPDATE_PATH.with_suffix(".service")
SERIAL_RULE = Path("/etc/udev/rules.d/70-thinos-serial.rules")
WATCH_SERVICE = UNIT.with_name("thinos.service.d") / "50-watchdog.conf"
FILES = {
    WATCH_SERVICE: f"""[Service]
ExecStart=
ExecStart=/usr/bin/python3 -I -B {SCRIPT} watch-server
RestartSteps=5
RestartMaxDelaySec=300
""",
    SERIAL_RULE: (
        'ACTION!="remove", SUBSYSTEM=="tty", KERNEL=="ttyUSB[0-9]*", '
        'ENV{ID_USB_DRIVER}=="ch341|cp210x|ftdi_sio|pl2303", '
        'ENV{ID_PATH_TAG}=="?*", ENV{.ID_PORT}=="?*", TAG+="uaccess", '
        'SYMLINK+="serial/thinos/$env{ID_VENDOR_ID}-$env{ID_MODEL_ID}-$env{ID_PATH_TAG}-$env{.ID_PORT}"\n'
    ),
    SETTINGS_SOCKET: f"""[Socket]
ListenStream={SETTINGS_PATH}
SocketUser={PANEL}
SocketMode=0600
Accept=yes
MaxConnections=4
RemoveOnStop=yes

[Install]
WantedBy=sockets.target
""",
    SETTINGS_SERVICE: f"""[Service]
ExecStart=/usr/bin/python3 -I -B {SCRIPT} settings-serve {PANEL}
StandardInput=socket
StandardOutput=socket
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
RestrictAddressFamilies=AF_UNIX AF_INET
RuntimeMaxSec=12
""",
    UPDATE_PATH: """[Path]
PathExists=/var/lib/thinos/upgrade.ready

[Install]
WantedBy=multi-user.target
""",
    UPDATE_UNIT: """[Service]
Type=oneshot
ExecStart=/usr/bin/python3 -I /opt/ThinOS-linux/deploy/update.py kiosk
TimeoutStartSec=240
""",
    POLICY_SOCKET: """[Socket]
ListenStream=/run/thinos-policy.sock
SocketUser=polkitd
SocketMode=0600
Accept=yes
RemoveOnStop=yes

[Install]
WantedBy=sockets.target
""",
    POLICY_SERVICE: f"""[Service]
User={SERVER}
ExecStart=/usr/bin/python3 -I {ROOT}/deploy/device-policy.py serve
StandardInput=socket
StandardOutput=socket
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
RuntimeMaxSec=3
""",
    POLICY_RULE: """polkit.addRule(function(action, subject) {
    if (subject.user !== "thinos-seat" ||
        action.id.indexOf("org.freedesktop.udisks2.filesystem-mount") !== 0) return;
    var bus = action.lookup("drive.removable.bus");
    if (bus && bus !== "usb") return;
    try {
        var result = polkit.spawn(["/usr/bin/python3", "-I", "/opt/ThinOS-linux/deploy/device-policy.py", "check"]);
        if (result.trim() === "allow") return;
    } catch (error) {}
    return polkit.Result.NO;
});
""",
    UNIT: SERVICE,
    XORG: """Section "ServerFlags"
    Option "DontVTSwitch" "true"
    Option "DontZap" "true"
    Option "DontZoom" "true"
EndSection
""",
    WM: """<openbox_config xmlns="http://openbox.org/3.4/rc">
  <desktops><number>1</number></desktops>
  <keyboard><keybind key="A-F4"><action name="Unfocus"/></keybind></keyboard>
  <mouse><context name="Root"/></mouse>
</openbox_config>
""",
    GETTY: AUTOLOGIN,
}


def account(name):
    import pwd
    try:
        return pwd.getpwnam(name)
    except KeyError:
        return None


def settings_command(action, value):
    if not isinstance(value, str):
        raise ValueError
    if action == "hostname" and re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", value):
        return ["/usr/bin/hostnamectl", "--no-ask-password", "set-hostname", value]
    if action == "ntp" and value in ("true", "false"):
        return ["/usr/bin/timedatectl", "--no-ask-password", "set-ntp", value]
    if action == "timezone" and re.fullmatch(r"[A-Za-z0-9_+][A-Za-z0-9_+-]*(?:/[A-Za-z0-9_+-]+)*", value):
        path = Path("/usr/share/zoneinfo") / value
        if path.is_file() and path.resolve().is_relative_to("/usr/share/zoneinfo"):
            with path.open("rb") as zone:
                if zone.read(4) == b"TZif":
                    return ["/usr/bin/timedatectl", "--no-ask-password", "set-timezone", value]
    raise ValueError


def trusted_connection(sock, seat):
    # Check the accepted connection before sending a session to a loopback port.
    kiosk = seat == PANEL
    user = account(SERVER if kiosk else seat)
    if not user:
        return False
    state = STATE if kiosk else Path(user.pw_dir) / ".local/share/thinos"
    web = ROOT / "web/dist" if kiosk else Path("web/dist")
    expected = [b"-state", os.fsencode(state), b"-web", os.fsencode(web), b""]
    remote = "0100007F:%04X" % sock.getsockname()[1]
    for line in Path("/proc/net/tcp").read_text().splitlines()[1:]:
        row = line.split()
        if (row[1] == "0100007F:223D" and row[2] == remote and row[3] == "01"
                and int(row[7]) == user.pw_uid and row[9] != "0"):
            target = f"socket:[{row[9]}]"
            break
    else:
        return False
    for proc in Path("/proc").glob("[0-9]*"):
        try:
            if proc.stat().st_uid != user.pw_uid or not (proc / "exe").samefile(ROOT / "thinosd"):
                continue
            args = (proc / "cmdline").read_bytes().split(b"\0")
            if args[1:] != expected:
                continue
            for fd in (proc / "fd").iterdir():
                if os.readlink(fd) == target:
                    return True
        except OSError:
            continue
    return False


def settings_admin(token, seat):
    conn = http.client.HTTPConnection("127.0.0.1", 8765, timeout=2)
    try:
        conn.connect()
        for _ in range(10):
            if trusted_connection(conn.sock, seat):
                break
            time.sleep(.025)
        else:
            return False
        conn.request("GET", "/api/config", headers={"Authorization": "Bearer " + token})
        response = conn.getresponse()
        return response.status == 200 and response.getheader("X-ThinOS-Role") == "admin"
    finally:
        conn.close()


def apply_settings(raw, seat):
    request = json.loads(raw)
    if not isinstance(request, list) or len(request) != 3:
        raise ValueError
    token, action, value = request
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,4096}", token):
        return "denied"
    if action == "software" and isinstance(value, str) and re.fullmatch(r"rollback|[0-9a-f]{64}", value):
        command = ["/usr/bin/systemd-run", "--collect", "--unit=thinos-local-update",
                   "/usr/bin/python3", "-I", "-B", str(ROOT / "deploy/update.py"),
                   "managed", seat, value]
    else:
        command = settings_command(action, value)
    if not settings_admin(token, seat):
        return "denied"
    subprocess.run(command, timeout=6, check=True, stdin=subprocess.DEVNULL,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return "ok"


def serve_settings(seat):
    import struct
    with socket.socket(fileno=0) as client:
        client.settimeout(2)
        peer = client.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
        if struct.unpack("3i", peer)[1] != account(seat).pw_uid:
            return
        try:
            raw = client.makefile("rb").readline(8192)
            if not raw.endswith(b"\n"):
                raise ValueError
            result = apply_settings(raw, seat)
        except (OSError, ValueError, RecursionError, subprocess.SubprocessError, http.client.HTTPException):
            result = "failed"
        client.sendall(result.encode())


def settings_client():
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(12)
        client.connect(SETTINGS_PATH)
        client.sendall(sys.stdin.buffer.read(8192) + b"\n")
        result = client.makefile("rb").read(16)
        if result != b"ok":
            print("denied" if result == b"denied" else "failed")
            sys.exit(1)


def verify_installation():
    for path in (ROOT, *ROOT.rglob("*")):
        if path.is_symlink() or path.stat().st_uid != 0 or path.stat().st_mode & 0o022:
            sys.exit(f"Unsafe installation ownership or permissions: {path}")


def configure(enable):
    if os.getuid() != 0 or Path(__file__).resolve() != SCRIPT:
        sys.exit(f"Run as root from {SCRIPT}")
    for path, content in FILES.items():
        if path.is_symlink() or (path.exists() and path.read_text() != content):
            sys.exit(f"Conflicting file: {path}")
    if not enable:
        GETTY.unlink(missing_ok=True)
        if SETTINGS_SOCKET in FILES and SETTINGS_SOCKET.exists():
            subprocess.run(["systemctl", "disable", "--now", SETTINGS_SOCKET.name], check=True)
        if UPDATE_PATH in FILES and UPDATE_PATH.exists():
            subprocess.run(["systemctl", "disable", "--now", UPDATE_PATH.name], check=True)
        if POLICY_SOCKET in FILES and POLICY_SOCKET.exists():
            subprocess.run(["systemctl", "disable", "--now", POLICY_SOCKET.name], check=True)
        if UNIT.exists():
            subprocess.run(["systemctl", "disable", UNIT.name], check=True)
        for path in FILES:
            path.unlink(missing_ok=True)
        print("Disabled. Reboot to return to console login. User data retained.")
        return
    if os.path.lexists("/etc/systemd/system/display-manager.service"):
        sys.exit("A display manager is already configured.")
    for path in (ROOT / "thinosd", ROOT / "thinos-stream", SCRIPT, Path("/usr/bin/startx"), Path("/usr/bin/Xorg"),
                 Path("/usr/bin/openbox"), Path("/usr/bin/xfreerdp3")):
        if not os.access(path, os.X_OK):
            sys.exit(f"Missing executable: {path}")
    verify_installation()

    for name, shell in ((SERVER, "/usr/sbin/nologin"), (PANEL, str(SCRIPT))):
        user = account(name)
        home = f"/home/{name}" if name == PANEL else "/nonexistent"
        if user:
            if user.pw_shell != shell or user.pw_dir != home or user.pw_gecos != "ThinOS managed":
                sys.exit(f"Conflicting account: {name}")
        else:
            if name == PANEL and os.path.lexists(home):
                sys.exit(f"Existing home directory: {home}")
            subprocess.run(["useradd", "--system", "--user-group", "--comment", "ThinOS managed",
                            "-m" if name == PANEL else "-M", "-d", home, "-s", shell, name], check=True)
    for path, content in FILES.items():
        if path != GETTY and not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("x") as handle:
                handle.write(content)
            path.chmod(0o644)
    units = [UNIT.name, "getty@tty1.service"]
    if SETTINGS_SOCKET in FILES:
        units.append(SETTINGS_SOCKET.name)
    if UPDATE_PATH in FILES:
        units.append(UPDATE_PATH.name)
    if POLICY_SOCKET in FILES:
        units.append(POLICY_SOCKET.name)
    subprocess.run(["systemctl", "enable", *units], check=True)
    GETTY.parent.mkdir(parents=True, exist_ok=True)
    if not GETTY.exists():
        with GETTY.open("x") as handle:
            handle.write(AUTOLOGIN)
        GETTY.chmod(0o644)
    print("ThinOS enabled on tty1 for next boot.")


def server_ready():
    user = account(SERVER)
    if not user or not VIEWER.is_file() or VIEWER.stat().st_uid != user.pw_uid:
        return False
    for line in Path("/proc/net/tcp").read_text().splitlines()[1:]:
        fields = line.split()
        if fields[1] == f"0100007F:{8765:04X}" and fields[3] == "0A":
            return int(fields[7]) == user.pw_uid
    return False


def stop_child(child):
    if child.poll() is None:
        child.terminate()
        try:
            child.wait(3)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()


def watch_server():
    # Run as the configuration account. systemd owns restart and rate limits.
    sys.path.insert(0, str(ROOT / "desktop"))
    from protection import ServiceWatch
    watch = ServiceWatch()
    with subprocess.Popen([ROOT / "thinosd", "-state", STATE, "-web", ROOT / "web/dist"]) as server:
        try:
            while server.poll() is None:
                if watch.stalled(time.monotonic()):
                    sys.exit("配置服务无响应")
                time.sleep(1)
        finally:
            stop_child(server)


def session():
    import runpy
    sys.path.insert(0, str(ROOT / "desktop"))
    import protection
    runpy.run_path(str(ROOT / "desktop/cursor_theme.py"))["configure"](True)
    os.environ["QT_QPA_PLATFORM"] = "xcb"
    if Path("/usr/share/plymouth/themes/thinos/logo.png").is_file():
        runpy.run_path(str(ROOT / "deploy/start"))["show_boot_background"]()
    reason = ""
    with subprocess.Popen(["/usr/bin/openbox", "--sm-disable", "--config-file", WM]) as wm:
        try:
            with protection.Watchdog() as watch:
                qt = subprocess.Popen([sys.executable, "-I", "-B", ROOT / "desktop/main.py",
                                       "--viewer-file", VIEWER], **watch.launch())
                watch.writer.close()
                try:
                    while qt.poll() is None and wm.poll() is None and server_ready():
                        reason = watch.check(time.monotonic())
                        if reason:
                            break
                        time.sleep(1)
                    if not reason and qt.poll() != 0:
                        reason = "桌面异常退出" if qt.poll() is not None else "窗口管理器或配置服务退出"
                finally:
                    stop_child(qt)
        finally:
            stop_child(wm)
    if reason and protection.options()["heal"]:
        time.sleep(protection.failure(reason))


def main():
    if sys.argv[1:] == ["watch-server"]:
        user = account(SERVER)
        if not user or os.getuid() != user.pw_uid:
            sys.exit("Dedicated configuration account required.")
        watch_server()
        return
    if sys.argv[1:] == ["settings-client"]:
        settings_client()
        return
    if sys.argv[1:2] == ["settings-serve"] and len(sys.argv) == 3 and os.getuid() == 0:
        serve_settings(sys.argv[2])
        return
    if sys.argv[1:] in (["enable"], ["disable"]):
        configure(sys.argv[1] == "enable")
        return
    seat = account(PANEL)
    if not seat or os.getuid() != seat.pw_uid or not GETTY.exists():
        sys.exit("Dedicated ThinOS session required.")
    os.umask(0o077)
    os.environ["PATH"] = "/usr/bin:/bin"
    os.chdir(seat.pw_dir)
    if sys.argv[1:] == ["session"]:
        session()
    elif len(sys.argv) == 1 and os.isatty(0) and os.ttyname(0) == "/dev/tty1":
        while not server_ready():
            time.sleep(2)
        os.execl("/usr/bin/startx", "startx", str(SCRIPT), "session", "--",
                 "/usr/bin/Xorg", ":0", "vt1", "-keeptty", "-nolisten", "tcp",
                 "-background", "none", "-config", "thinos.conf")
    else:
        sys.exit("Login only on tty1.")


if __name__ == "__main__":
    main()
