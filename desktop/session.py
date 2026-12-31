"""One independently switchable FreeRDP 3 client."""

from ipaddress import IPv4Address
import re
from uuid import uuid4

from PySide6.QtCore import (QObject, QProcess, QProcessEnvironment, QTemporaryDir,
                            QTimer, Signal)
from PySide6.QtWidgets import QApplication, QWidget

from redirection import capabilities, check_usb_access, grants, redirect_args
from device_policy import SECURITY
from session_toolbar import make_toolbar
from rdp_performance import TITLES, load_performance


_DNS_LABEL = re.compile(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?")
_LAUNCH_ERROR = "无法启动远程桌面，请检查是否已安装 freerdp3-x11，且有权运行 xfreerdp3。"
_PIPE_ERROR = "未能将密码交给远程桌面客户端，请检查 FreeRDP 3 版本后重新连接。"


def _valid_host(host):
    if not isinstance(host, str) or not 1 <= len(host) <= 253:
        return False
    if re.fullmatch(r"[0-9.]+", host):
        try:
            IPv4Address(host)
        except ValueError:
            return False
        return True
    return all(_DNS_LABEL.fullmatch(part) for part in host.split("."))


def _arguments(profile, performance, h264, policy, channels):
    if not isinstance(profile, dict):
        raise ValueError("连接配置无效，请重新选择远程桌面。")
    host, port = profile.get("host"), profile.get("port")
    user, domain = profile.get("username"), profile.get("domain", "")
    audio, clipboard = profile.get("audio"), profile.get("clipboard")
    if not _valid_host(host):
        raise ValueError("服务器地址无效，请填写 IPv4 地址或英文主机名，不要附加端口。")
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("端口无效，请填写 1 到 65535 之间的整数。")
    if (not isinstance(user, str) or not 1 <= len(user) <= 128 or not user.isprintable()
            or user.startswith(("/", "-")) or re.search(r"[\s/\\,:]", user)):
        raise ValueError("用户名无效，请检查空格、分隔符和长度，域名请单独填写。")
    if not isinstance(domain, str) or not re.fullmatch(r"[a-zA-Z0-9._-]{0,64}", domain):
        raise ValueError("域名无效，请使用字母、数字、点、下划线或短横线，最多 64 个字符。")
    if type(audio) is not bool or type(clipboard) is not bool:
        raise ValueError("音频或剪贴板设置无效，请重新保存连接配置。")

    # NLA requires TLS. Do not fall back to legacy RDP or retry a failed login.
    args = [f"/v:{host}:{port}", f"/u:{user}", "/f", "/sec:nla", "/cert:deny",
            "/from-stdin:force", "/log-level:OFF"]
    args.extend(redirect_args(profile, policy, channels))
    options = performance.arguments(audio, h264)
    sink = profile.get("redirect", {}).get("sink")
    if audio and sink:
        if "pulse" not in channels:
            raise ValueError("指定扬声器需要 PulseAudio 支持。")
        options = [arg.replace("/sound:", f"/sound:sys:pulse,dev:{sink},") for arg in options]
    args.extend(options)
    if domain:
        args.append(f"/d:{domain}")
    return args


def _password_line(password):
    if not isinstance(password, str) or not password or re.search(r"[\x00\r\n]", password):
        raise ValueError("请输入非空密码，不能包含换行符或空字符。")
    try:
        data = password.encode("utf-8")
    except UnicodeEncodeError:
        raise ValueError("密码包含无效字符，请重新输入。") from None
    # FreeRDP 3.15 client/common/cmdline.c reads up to 512 bytes in force mode.
    if len(data) > 512:
        raise ValueError("密码过长，请检查输入（UTF-8 编码最多 512 字节）。")
    return data + b"\n"


def _exit_message(code):
    # FreeRDP 3.15 client/X11/xfreerdp.h, enum XF_EXIT_CODE. Never show raw logs.
    if code in (0, 1, 2, 11, 145):
        return ""
    if code in (10, 132, 134, 154, 159):
        return "登录失败，请核对用户名、域和密码后手动重试。"
    if code == 135:
        return "账户已锁定，请联系管理员解锁。"
    if code in (148, 149, 152):
        return "密码已过期或需要更改，请先更新密码。"
    if code in (7, 8, 9, 144, 151, 153, 155, 156, 157, 158):
        return "服务器拒绝登录，请联系管理员检查账户状态和远程桌面权限。"
    if code in (139, 140):
        return "无法解析服务器地址，请检查主机名和 DNS 设置。"
    if code in (133, 143):
        return "安全连接失败，请检查服务器证书、主机名、系统时间和 NLA 设置。"
    if code in (131, 141, 147):
        return "远程桌面连接失败或已中断，请检查网络、服务器地址、端口和证书。"
    if code in (3, 4, 5):
        return "会话超时或已被其他登录替代，请重新连接。"
    if code in (128, 136, 138):
        return "客户端初始化失败，请检查 FreeRDP 3 版本和 X11 图形环境。"
    return f"远程桌面退出（代码 {code}），请检查网络和服务器设置，或联系管理员。"


class Session(QObject):
    status = Signal(str)
    finished = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._proc = None
        self._config = None
        self._pending = b""
        self._cancelled = False
        self._failure = ""
        self._toolbar = None
        self._home = False
        self._finishing = False
        self._kill_timer = QTimer(self)
        self._kill_timer.setSingleShot(True)
        self._kill_timer.timeout.connect(self._force_stop)
        self._h264 = False
        self.security = SECURITY.copy()
        self.channels = set()
        first = getattr(parent, "session", None)
        if isinstance(first, Session):
            self.channels = first.channels.copy()
            self._h264 = first._h264
        elif QApplication.instance() and QApplication.platformName() == "xcb":
            self._probe_codecs()

    @property
    def proc(self):
        return self._proc

    @property
    def toolbar(self):
        return self._toolbar

    def _probe_codecs(self):
        # Probe once before login. No server address, credentials or retries.
        probe = QProcess(self)
        probe.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        timeout = QTimer(probe)
        timeout.setSingleShot(True)
        timeout.timeout.connect(probe.kill)

        def complete(code, status):
            timeout.stop()
            output = bytes(probe.readAllStandardOutput())
            if status == QProcess.NormalExit and code == 0:
                self.channels = capabilities(output.decode(errors="replace"))
            self._h264 = (status == QProcess.ExitStatus.NormalExit and code == 0
                          and b"WITH_GFX_H264=ON" in output.split())
            probe.deleteLater()

        probe.finished.connect(complete)
        probe.errorOccurred.connect(lambda error: probe.deleteLater()
                                    if error == QProcess.ProcessError.FailedToStart else None)
        timeout.start(3000)
        probe.start("/usr/bin/xfreerdp3", ["/buildconfig"])

    def start(self, profile: dict, password: str):
        if self._proc is not None:
            self.status.emit("已有远程桌面会话，请先断开。")
            return
        try:
            performance = load_performance()
            args = _arguments(profile, performance, self._h264, self.security, self.channels)
            check_usb_access(args)
            if hasattr(self.parent(), "sessions"):
                self.window_title = "ThinOS-RDP-" + uuid4().hex
                args.extend(["/t:" + self.window_title, "-grab-keyboard"])
            line = _password_line(password)
        except ValueError as error:
            self.finished.emit(str(error))
            return

        # /cert:deny alone can still trust a previously accepted known_hosts entry.
        # Give the child a private, empty config root, not the user's trust cache.
        config = QTemporaryDir()
        if not config.isValid():
            self.finished.emit("无法创建独立的证书配置目录，请检查临时目录权限和可用空间。")
            return
        env = QProcessEnvironment.systemEnvironment()
        env.insert("XDG_CONFIG_HOME", config.path())
        # FreeRDP checks this helper before stdin, even with /from-stdin:force.
        env.remove("FREERDP_ASKPASS")

        proc = QProcess(self)
        proc.setProcessEnvironment(env)
        proc.setStandardOutputFile(QProcess.nullDevice())
        proc.setStandardErrorFile(QProcess.nullDevice())
        proc.started.connect(self._started)
        proc.errorOccurred.connect(self._error)
        proc.finished.connect(self._exited)
        self._proc, self._config, self._pending = proc, config, line
        self._cancelled, self._failure = False, ""
        self._home = False
        self.redirect_request = grants(profile, self.security)
        self.device_args = [a for a in args if a.startswith(("/drive:", "/usb:"))]
        self._mode = TITLES[performance.mode]
        self._endpoint = (f"服务器  {profile['host']}:{profile['port']}\n"
                          f"断线重连  {performance.retries} 次    "
                          f"屏幕  {'多屏' if performance.multimon else '单屏'} · {performance.scale}%    动态分辨率  {'开启' if performance.dynamic and not performance.multimon else '关闭'}\n"
                          f"音频播放  {'开启' if profile['audio'] else '关闭'}    "
                          f"剪贴板  {'开启' if '-clipboard' not in args else '关闭'}")
        self.status.emit("正在启动远程桌面…")
        if self._proc is not proc:
            return
        if self._cancelled:
            self._finish("")
        else:
            try:
                proc.start("/usr/bin/xfreerdp3", args)
            except (OSError, RuntimeError, ValueError):
                if self._proc is proc:
                    self._abort(_LAUNCH_ERROR)

    def stop(self):
        if self._proc is None or self._cancelled or self._finishing:
            return
        proc = self._proc
        self._cancelled = True
        self._pending = b""
        self._close_toolbar()
        if self._proc is not proc:
            return
        self.status.emit("正在断开远程桌面…")
        # A status listener may have dispatched exit and even started another session.
        if self._proc is not proc:
            return
        if proc.state() == QProcess.ProcessState.Running:
            self._terminate()
        elif proc.state() == QProcess.ProcessState.Starting:
            self._kill_timer.start(2000)

    def _leave(self, home):
        if self._toolbar is not None and self.sender() is self._toolbar:
            self._home = home
            self.stop()

    def _close_toolbar(self):
        toolbar, self._toolbar = self._toolbar, None
        if toolbar is not None:
            toolbar.shutdown()

    def _terminate(self):
        self._kill_timer.start(2000)
        self._proc.terminate()

    def _force_stop(self):
        if self._proc is not None and self._cancelled:
            self._proc.kill()

    def _abort(self, reason):
        proc = self._proc
        self._failure = reason
        self._pending = b""
        self._close_toolbar()
        if self._proc is not proc:
            return
        if proc.state() == QProcess.ProcessState.NotRunning:
            self._finish(reason)
        else:
            self._proc.kill()

    def _started(self):
        proc = self._proc
        if proc is None or self.sender() is not proc:
            return
        if self._cancelled:
            self._terminate()
            return
        if not self._pending:
            return
        line, self._pending = self._pending, b""
        try:
            written = proc.write(line)
            if self._proc is not proc or self._failure or self._cancelled:
                return
            if written != len(line):
                self._abort(_PIPE_ERROR)
                return
            proc.closeWriteChannel()
        except (OSError, RuntimeError):
            if self._proc is proc and not self._cancelled:
                self._abort(_PIPE_ERROR)
            return
        if self._proc is not proc or self._failure or self._cancelled:
            return
        # QProcess.started proves only that the client launched, not that login succeeded.
        try:
            toolbar = make_toolbar(self.parent(), self._endpoint, self._mode)
        except (OSError, RuntimeError):
            if self._proc is proc and not self._cancelled and not self._failure:
                self._abort("无法显示会话工具栏，已停止远程桌面，请检查 X11 图形环境。")
            return
        if self._proc is not proc or self._cancelled or self._failure:
            if toolbar is not None:
                toolbar.shutdown()
            return
        self._toolbar = toolbar
        message = "远程桌面客户端已启动，正在处理连接。"
        if self._toolbar is not None:
            self._toolbar.bind_session(self)
            self._toolbar.leave.connect(self._leave)
            self.destroyed.connect(self._toolbar.deleteLater)
            message += "将鼠标移到屏幕顶部中央可显示工具栏。"
        self.status.emit(message)

    def _error(self, error):
        if self._proc is None or self.sender() is not self._proc:
            return
        if error == QProcess.ProcessError.FailedToStart:
            self._finish(_LAUNCH_ERROR)
        elif error == QProcess.ProcessError.WriteError and not self._cancelled:
            self._abort(_PIPE_ERROR)
        # Qt also emits finished after Crashed; only that signal completes the session.

    def _exited(self, code, exit_status):
        if self._proc is None or self.sender() is not self._proc:
            return
        if exit_status == QProcess.ExitStatus.CrashExit:
            message = "远程桌面客户端异常退出，请检查客户端和图形环境。"
        else:
            message = _exit_message(code)
        self._finish(self._failure or message)

    def _finish(self, message):
        # Widget callbacks must not stop or replace a session during teardown.
        if self._finishing:
            return
        self._finishing = True
        self._kill_timer.stop()
        self._close_toolbar()
        self._pending = b""
        self._config = None
        owner = self.parent()
        if self._home and isinstance(owner, QWidget):
            owner.show()
            owner.raise_()
            owner.activateWindow()
        self._proc.deleteLater()
        self._proc = None
        self._finishing = False
        self.finished.emit("" if self._cancelled else message)
