"""CUPS queues available to the local seat."""
import re
from PySide6.QtWidgets import QComboBox
from settings import Controls
from visual import button


def queues(output):
    for name in re.findall(r"^printer ([\w.][\w.-]*)\s", output, re.M):
        yield name


def printer_choices(output):
    default = re.search(r"system default destination: (\S+)", output)
    return {name: name + (" · 默认" if default and name == default[1] else "")
            for name in queues(output)}


class Printers(Controls):
    def __init__(self):
        super().__init__("本机打印机")
        self.queues = QComboBox()
        self.queues.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.form.addRow("CUPS 队列", self.queues)
        self.default = button("设为默认", self.set_default)
        self.test = button("打印测试页", self.print_test)
        self.actions(self.default, self.test)

    def refresh(self):
        if self.process:
            return
        self.queues.clear()
        self.default.setEnabled(False)
        self.test.setEnabled(False)
        self.run("lpstat", ["-p", "-d"], self.loaded)

    def loaded(self, ok, output):
        names = list(queues(output))
        if not names:
            self.note.setText("未检测到打印队列，请检查 CUPS 服务。")
            return
        self.queues.addItems(names)
        self.default.setEnabled(True)
        self.test.setEnabled(True)
        match = re.search(r"system default destination: (\S+)", output)
        if match:
            self.queues.setCurrentText(match[1])
        self.note.setText("默认打印机    " + (match[1] if match else "未设置"))

    def set_default(self):
        self.run("lpoptions", ["-d", self.queues.currentText()],
                 lambda ok, _: self.refresh() if ok else None)

    def print_test(self):
        self.run("lp", ["-d", self.queues.currentText(), "-t", "ThinOS"],
                 data=b"ThinOS - Printer test\n\nABCDEFGHIJKLMNOPQRSTUVWXYZ\n0123456789\n")
