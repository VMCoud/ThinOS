"""Local power operations with explicit confirmation."""
import ctypes as ct

from PySide6.QtCore import QProcess, QTimer
from PySide6.QtWidgets import QApplication, QCheckBox, QComboBox, QMessageBox
from system_preferences import dpms, read, remember

from settings import Controls
from visual import button, device_icon

ACTIONS = {"suspend": ("挂起", "suspend"), "reboot": ("重启", "reboot"),
           "shutdown": ("关机", "poweroff"), "hibernate": ("休眠", "hibernate")}


class ScreenInfo(ct.Structure):
    _fields_ = [("window", ct.c_ulong), ("state", ct.c_int), ("kind", ct.c_int),
                ("until", ct.c_ulong), ("idle", ct.c_ulong), ("mask", ct.c_ulong)]


class Energy(QTimer):
    """Use X11 idle time across all windows, including remote desktops."""
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.triggered = False
        try:
            self.x = ct.CDLL("libX11.so.6")
            self.ss = ct.CDLL("libXss.so.1")
        except OSError:
            return
        self.x.XOpenDisplay.restype = ct.c_void_p
        self.x.XDefaultRootWindow.restype = ct.c_ulong
        self.display = ct.c_void_p(self.x.XOpenDisplay(None))
        if self.display:
            self.root = ct.c_ulong(self.x.XDefaultRootWindow(self.display))
            QApplication.instance().aboutToQuit.connect(self.close)
            self.timeout.connect(self.check_idle)
            self.start(10000)

    def close(self):
        self.stop()
        self.x.XCloseDisplay(self.display)

    def check_idle(self):
        values = read()
        if values.get("awake") and self.owner.sessions.entries:
            self.x.XResetScreenSaver(self.display)
            self.x.XFlush(self.display)
            self.triggered = False
            return
        limit = values.get("suspend", 0)
        if not limit or self.owner.editor or QApplication.activeModalWidget():
            return
        info = ScreenInfo()
        if not self.ss.XScreenSaverQueryInfo(self.display, self.root, ct.byref(info)):
            return
        if info.idle < limit * 60000:
            self.triggered = False
        elif not self.triggered:
            self.triggered = True
            QProcess.startDetached("systemctl", ["suspend"])


class Power(Controls):
    def __init__(self, permissions):
        super().__init__("电源")
        self.confirm = None
        self.permissions = permissions
        if permissions["idle"]:
            self.minutes = QComboBox()
            for minutes in (0, 5, 10, 15, 30, 60):
                self.minutes.addItem(f"{minutes} 分钟" if minutes else "从不", minutes)
            prefs = read()
            self.minutes.setCurrentIndex(self.minutes.findData(prefs.get("idle", 0)))
            self.form.addRow("自动息屏", self.minutes)
            if permissions["suspend"]:
                self.sleep = QComboBox()
                for minutes in (0, 15, 30, 60, 120):
                    self.sleep.addItem(f"{minutes} 分钟" if minutes else "从不", minutes)
                self.sleep.setCurrentIndex(self.sleep.findData(prefs.get("suspend", 0)))
                self.form.addRow("闲置后自动挂起", self.sleep)
            self.awake = QCheckBox("远程连接期间保持唤醒")
            self.awake.setChecked(prefs.get("awake", False))
            self.form.addRow(self.awake)
            self.economy = QCheckBox("低功耗 · 降低状态栏、主题与性能采样频率")
            self.economy.setChecked(prefs.get("economy", False))
            self.form.addRow(self.economy)
            self.form.addRow(button("应用节能设置", self.idle))
        for key, (title, _) in ACTIONS.items():
            if permissions[key]:
                self.form.addRow(button(title, lambda checked=False, op=key: self.ask(op),
                                        "danger" if key == "shutdown" else ""))

    def idle(self):
        values = dict(economy=self.economy.isChecked(), idle=self.minutes.currentData(), awake=self.awake.isChecked())
        if self.permissions["suspend"]:
            values["suspend"] = self.sleep.currentData()
        def saved(ok, _):
            if ok and remember(self, **values):
                for window in QApplication.topLevelWidgets():
                    if hasattr(window, "apply_preferences"):
                        window.apply_preferences()

        self.run("xset", dpms(values["idle"]), saved)

    def ask(self, key):
        if self.confirm or not self.permissions[key]:
            return
        title, command = ACTIONS[key]
        box = self.confirm = QMessageBox(self)
        box.setWindowTitle(title)
        box.setIconPixmap(device_icon("电源").pixmap(38, 38))
        box.setText(f"确认{title}本机？当前远程连接可能中断。")
        accept = box.addButton(title, QMessageBox.AcceptRole)
        accept.setObjectName("danger")
        cancel = box.addButton("取消", QMessageBox.RejectRole)
        box.setDefaultButton(cancel)

        def finished():
            self.confirm = None
            if box.clickedButton() is accept and self.isVisible():
                self.run("systemctl", ["--no-ask-password", command])
            box.deleteLater()

        box.finished.connect(finished)
        box.open()

    def stop(self):
        if self.confirm:
            self.confirm.reject()
        super().stop()
