"""One fullscreen Moonlight process. Retry only explicit transport losses."""
import re

from PySide6.QtCore import QObject, QProcess, QTimer, Signal

from config_api import valid_host
from moonlight_settings import ERRORS, arguments, client, environment
from session_toolbar import make_toolbar


def retry_settings(settings, attempts):
    bitrate = settings["bitrate"]
    return settings | {"bitrate": min(bitrate, max(500, bitrate // (2 ** attempts)))}


class MoonlightSession(QObject):
    status = Signal(str)
    streaming = Signal(str)
    finished = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.proc = None
        self.toolbar = None
        self.profile = None
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.launch)

    def start(self, profile):
        if self.profile is not None:
            return
        self.profile = profile
        self.retries = 0
        self.stopped = False
        self.failure = ""
        self.launch()

    def launch(self):
        if self.profile is None or self.stopped:
            return
        host = self.profile["host"]
        from system_preferences import read
        attempts = self.retries if read().get("adaptive", True) else 0
        settings = self.negotiated = retry_settings(self.profile["moonlight"], attempts)
        try:
            if not valid_host(host):
                raise ValueError("串流主机地址无效")
            args = arguments(host, settings)
            program = client()
        except ValueError as exc:
            self.finish(str(exc))
            return
        self.tail = b""
        proc = self.proc = QProcess(self)
        proc.setProcessEnvironment(environment())
        proc.setStandardErrorFile(QProcess.nullDevice())
        proc.readyReadStandardOutput.connect(self.read_status)
        proc.started.connect(self.started)
        proc.finished.connect(self.exited)
        proc.errorOccurred.connect(self.failed)
        proc.start(program, args)

    def started(self):
        proc = self.sender()
        if self.proc is not proc:
            return
        if self.stopped:
            self.terminate(proc)
            return
        self.status.emit("正在与 Sunshine 协商串流…")

    def connected(self):
        if self.toolbar or self.stopped:
            return
        s = self.negotiated
        info = (f"{self.profile['host']}  ·  {s['app']}\n"
                f"请求  {s['width']}×{s['height']}  {s['fps']} FPS  {s['bitrate']/1000:g} Mbps\n"
                f"编码  {s['codec']}    解码  {s['decoder']}    性能统计  Ctrl+Alt+Shift+S")
        try:
            self.toolbar = make_toolbar(self.parent(), info, "Moonlight")
        except (RuntimeError, OSError):
            self.failure = "会话工具栏启动失败，请检查 X11 环境。"
            self.stop()
            return
        if self.toolbar:
            self.toolbar.bind_session(self)
            self.toolbar.leave.connect(self.leave)
        self.streaming.emit(self.profile["id"])
        self.status.emit("Moonlight 串流中。按 Ctrl+Alt+Shift+Q 可结束串流。")

    def leave(self, home):
        if self.sender() is self.toolbar:
            if home and self.parent():
                self.parent().raise_()
                self.parent().activateWindow()
            self.stop()

    def read_status(self):
        proc = self.sender()
        if self.proc is not proc or self.stopped:
            return
        lines = (self.tail + bytes(proc.readAllStandardOutput())).split(b"\n")
        self.tail = lines.pop()[-128:]
        for line in lines:
            if line == b"CONNECTED":
                self.connected()
            match = re.fullmatch(rb"STATS (\d{1,5}) (-?\d{1,10}) (VA-API|CPU) ([01])"
                                 rb"(?: (-?\d{1,12}) (\d{1,10}) (\d{1,12}))?", line)
            if match and self.toolbar:
                fps, rtt, decoder, visible, micros, replaced, kbps = match.groups()
                extra = (int(micros), int(replaced), int(kbps)) if micros else ()
                self.toolbar.show_stats(int(fps), int(rtt), decoder.decode(), visible == b"1", *extra)

    def terminate(self, proc):
        if proc.state() == QProcess.Running:
            proc.terminate()
        watchdog = QTimer(proc)
        watchdog.setSingleShot(True)
        watchdog.timeout.connect(proc.kill)
        watchdog.start(2500)

    def stop(self):
        if self.profile is None or self.stopped:
            return
        self.stopped = True
        self.timer.stop()
        if self.proc:
            self.terminate(self.proc)
        else:
            self.finish("")

    def failed(self, error):
        proc = self.sender()
        if self.proc is proc and error == QProcess.FailedToStart:
            self.finish("无法启动串流引擎，请检查动态依赖和执行权限。")

    def exited(self, code, status):
        proc = self.sender()
        if self.proc is not proc:
            return
        lost = status == QProcess.NormalExit and code == 75
        self.cleanup()
        if self.stopped:
            self.finish("")
        elif lost and self.profile["moonlight"]["reconnect"] and self.retries < 3:
            delay = 2 ** (self.retries + 1)
            self.retries += 1
            self.timer.start(delay * 1000)
            self.status.emit(f"串流中断，{delay} 秒后重连（{self.retries}/3），可取消。")
        elif lost:
            self.finish("串流中断，请检查网络和主机状态。")
        elif code or status != QProcess.NormalExit:
            self.finish(ERRORS.get(code, "串流引擎异常退出，请检查主机状态和设备驱动。"))
        else:
            self.finish("串流已结束")

    def cleanup(self):
        if self.proc:
            self.streaming.emit("")
            self.proc.deleteLater()
            self.proc = None
        if self.toolbar:
            toolbar, self.toolbar = self.toolbar, None
            toolbar.shutdown()

    def finish(self, message):
        self.cleanup()
        self.profile = None
        self.timer.stop()
        self.finished.emit(self.failure or message)
