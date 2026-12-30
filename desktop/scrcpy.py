"""A single Android session, bound to one explicitly selected ADB transport."""
from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, Signal

from scrcpy_devices import SERIAL, TOOLS, tool
from scrcpy_settings import preferences
from session_toolbar import make_toolbar


def arguments(serial, options):
    if not SERIAL.fullmatch(serial):
        raise ValueError("设备序列号无效")
    if options.get("idroid", False):
        return [
            f"--serial={serial}", "--new-display=2560x1152/420", "--start-app=dev.idroid.panel",
            "--no-vd-system-decorations", "--fullscreen", "--render-fit=stretched",
            "--keyboard=sdk", "--prefer-text", "--mouse=sdk",
            "--video-codec=h265", "--video-bit-rate=40M",
            "--video-codec-options=color-range=1,color-standard=1,color-transfer=3",
            "--shortcut-mod=rctrl", "--stay-awake",
        ]
    args = [f"--serial={serial}", "--window-title=ThinOS · Android",
            f"--max-fps={options['fps']}", f"--video-bit-rate={options['bitrate']}M",
            f"--render-fit={options['fit']}", f"--orientation={options['rotation']}", "--no-clipboard-autosync"]
    if options["size"]:
        args.append(f"--max-size={options['size']}")
    if options["fullscreen"]:
        args.append("--fullscreen")
    if not options["audio"]:
        args.append("--no-audio")
    if not options["control"]:
        args.append("--no-control")
    else:
        keyboard = options["keyboard"]
        if keyboard == "text":
            args.extend(["--keyboard=sdk", "--prefer-text"])
        else:
            args.append(f"--keyboard={keyboard}")
        if options["screen_off"]:
            args.append("--turn-screen-off")
    return args


class ScrcpySession(QObject):
    status = Signal(str)
    finished = Signal(str)

    def __init__(self, hub, parent=None):
        super().__init__(parent)
        self.hub = hub
        self.proc = self.toolbar = self.device = None
        self.commands = set()
        self.retry = QTimer(self)
        self.retry.setSingleShot(True)
        self.retry.timeout.connect(self.launch)

    def start(self, device, options=None):
        if self.device:
            return
        self.device = device
        self.options = (preferences() if options is None else options).copy()
        if self.options["idroid"]:
            # ADB keyevent targets the physical display, not the iDroid display.
            self.options["control"] = False
        self.stopped = False
        self.attempts = 0
        self.launch()

    def launch(self):
        if not self.device or self.stopped:
            return
        serial = self.device.serial
        current = self.hub.devices.get(serial)
        if not self.hub.allowed:
            self.finish("投屏权限已关闭")
            return
        if not current or current.state != "device" or self.hub.error:
            self.reconnect()
            return
        program, adb = tool("scrcpy"), tool("adb")
        if not program or not adb:
            self.finish("缺少 Scrcpy 或 ADB，请检查安装包")
            return
        proc = self.proc = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("ADB", adb)
        if (TOOLS / "scrcpy-server").is_file():
            env.insert("SCRCPY_SERVER_PATH", str(TOOLS / "scrcpy-server"))
        proc.setProcessEnvironment(env)
        proc.setStandardOutputFile(QProcess.nullDevice())
        proc.setStandardErrorFile(QProcess.nullDevice())
        proc.started.connect(self.started)
        proc.finished.connect(self.exited)
        proc.errorOccurred.connect(self.failed)
        options = self.options
        if options["fit"] == "auto" and program != str(TOOLS / "scrcpy"):
            # The distribution's stock client lacks ThinOS adaptive rendering.
            options = options | {"fit": "letterbox"}
        proc.start(program, arguments(serial, options))

    def started(self):
        if self.sender() is not self.proc:
            return
        if self.stopped:
            self.stop()
            return
        if self.options["idroid"]:
            self.status.emit("iDroid · 右 Ctrl+F 切换全屏")
            details = "iDroid  ·  2560 × 1152  ·  H.265  ·  40 Mbps"
        else:
            self.status.emit("Android 投屏中 · 左 Alt+F 切换全屏 · 左 Alt+←/→ 旋转")
            details = f"{self.options['fps']} FPS  ·  {self.options['bitrate']} Mbps"
        info = f"{self.device.name}  ·  {self.device.transport}\n{details}"
        try:
            self.toolbar = make_toolbar(self.parent(), info, "Scrcpy")
        except (RuntimeError, OSError):
            self.stop()
            return
        if self.toolbar:
            self.toolbar.bind_session(self)
            self.toolbar.leave.connect(self.stop)
            if self.options["control"]:
                self.toolbar.androidKey.connect(self.key)

    def key(self, code):
        if (not self.proc or self.stopped or not self.hub.allowed or not self.options["control"]
                or code not in (3, 4, 187, 223, 224, 24, 25) or len(self.commands) >= 4):
            return
        proc = QProcess(self)
        self.commands.add(proc)
        proc.finished.connect(self.key_done)
        proc.errorOccurred.connect(self.key_error)
        timer = QTimer(proc)
        timer.setSingleShot(True)
        timer.timeout.connect(proc.kill)
        timer.start(2500)
        proc.start(tool("adb"), ["-s", self.device.serial, "shell", "input", "keyevent", str(code)])

    def key_error(self, error):
        if error == QProcess.FailedToStart:
            self.key_done()

    def key_done(self):
        proc = self.sender()
        self.commands.discard(proc)
        proc.deleteLater()

    def failed(self, error):
        if error == QProcess.FailedToStart:
            self.exited(-1, QProcess.CrashExit)

    def exited(self, code, status):
        proc = self.sender()
        if proc is not self.proc:
            return
        self.proc = None
        proc.deleteLater()
        if self.toolbar:
            self.toolbar.shutdown()
            self.toolbar = None
        for cmd in tuple(self.commands):
            cmd.kill()
        if self.stopped or (status == QProcess.NormalExit and code == 0):
            self.finish("投屏已结束")
        elif status == QProcess.NormalExit and code == 2:
            self.reconnect()
        else:
            if self.options["idroid"]:
                self.finish("iDroid 启动失败，请检查应用安装、手机授权和 H.265 编码支持")
            else:
                self.finish("投屏启动失败，请检查手机授权和连接状态")

    def reconnect(self):
        if not self.options["retry"] or self.attempts >= 6:
            self.finish("手机连接已断开")
            return
        self.attempts += 1
        self.retry.start(min(8000, 2000 * self.attempts))
        self.status.emit(f"等待手机重新上线 · {self.attempts}/6")
        if self.device.transport == "无线" and ":" in self.device.serial and not self.hub.action:
            network = self.options["network_address"] == self.device.serial
            self.hub.wireless("connect", self.device.serial, network=network)
        self.hub.refresh()

    def stop(self):
        self.stopped = True
        self.retry.stop()
        if self.proc:
            timeout = QTimer(self.proc)
            timeout.setSingleShot(True)
            timeout.timeout.connect(self.proc.kill)
            timeout.start(2000)
            self.proc.terminate()
        elif self.device:
            self.finish("投屏已结束")

    def finish(self, message):
        self.device = None
        self.finished.emit(message)
