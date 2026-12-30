"""Local power operations with explicit confirmation."""
from PySide6.QtWidgets import QComboBox, QMessageBox

from settings import Controls
from visual import button, device_icon

ACTIONS = {"suspend": ("挂起", "suspend"), "reboot": ("重启", "reboot"),
           "shutdown": ("关机", "poweroff"), "hibernate": ("休眠", "hibernate")}


class Power(Controls):
    def __init__(self, permissions):
        super().__init__("电源")
        self.confirm = None
        self.permissions = permissions
        if permissions["idle"]:
            self.minutes = QComboBox()
            for minutes in (0, 5, 10, 15, 30, 60):
                self.minutes.addItem(f"{minutes} 分钟" if minutes else "从不", minutes)
            self.form.addRow("本次会话自动息屏", self.minutes)
            self.form.addRow(button("应用息屏设置", self.idle))
        for key, (title, _) in ACTIONS.items():
            if permissions[key]:
                self.form.addRow(button(title, lambda checked=False, op=key: self.ask(op),
                                        "danger" if key == "shutdown" else ""))

    def idle(self):
        seconds = str(self.minutes.currentData() * 60)
        self.run("xset", ["s", "off", "+dpms", "dpms", "0", "0", seconds])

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
