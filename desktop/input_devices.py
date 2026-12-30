"""X11 libinput pointing devices and keyboard preferences."""
import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QComboBox, QSlider

from settings import Controls
from visual import button, label


def pointers(output):
    for line in output.splitlines():
        match = re.search(r"(.+?)\s+id=(\d+)\s+\[\s*slave\s+pointer", line)
        if match and "XTEST" not in line:
            yield match[1].strip(" ⎜↳⎡⎣"), match[2]


class Mouse(Controls):
    def __init__(self):
        super().__init__("鼠标")
        self.pointer = QComboBox()
        self.pointer.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.form.addRow("设备", self.pointer)
        self.speed = QSlider(Qt.Horizontal)
        self.speed.setRange(-100, 100)
        self.level = label("0")
        self.speed.valueChanged.connect(lambda value: self.level.setText(str(value)))
        self.actions(label("移动速度"), self.speed, self.level)
        self.adaptive = QCheckBox("启用自适应加速")
        self.swap = QCheckBox("交换左右键")
        self.reverse = QCheckBox("反向滚动")
        self.actions(self.adaptive, self.swap, self.reverse)
        self.apply = button("应用鼠标设置", self.write)
        self.apply.setEnabled(False)
        self.form.addRow(self.apply)
        self.pointer.currentIndexChanged.connect(self.read)

    def refresh(self):
        self.pointer.clear()
        self.apply.setEnabled(False)
        self.run("xinput", ["list", "--short"], self.loaded)

    def loaded(self, ok, output):
        if ok:
            for name, ident in pointers(output):
                self.pointer.addItem(name, ident)
            if not self.pointer.count():
                self.note.setText("没有检测到指针设备。")

    def read(self):
        self.apply.setEnabled(False)
        if self.pointer.currentData():
            self.run("xinput", ["list-props", self.pointer.currentData()], self.properties)

    def properties(self, ok, output):
        if not ok:
            return
        props = dict(re.findall(r"libinput (.+?) \(\d+\):\s*([^\n]+)", output))
        self.flags = {"Left Handed Enabled": self.swap, "Natural Scrolling Enabled": self.reverse}
        for name, widget in self.flags.items():
            widget.setEnabled(name in props)
            widget.setChecked(props.get(name) == "1")
        self.speed.setEnabled("Accel Speed" in props)
        self.speed.setValue(round(float(props.get("Accel Speed", 0)) * 100))
        self.profiles = props.get("Accel Profile Enabled", "").split(",")
        self.adaptive.setEnabled(len(self.profiles) in (2, 3))
        self.adaptive.setChecked(self.profiles[0].strip() == "1")
        self.apply.setEnabled(bool(props))
        self.note.setText("" if props else "该设备不支持 libinput 设置。")

    def write(self):
        pending = [(name, str(int(widget.isChecked()))) for name, widget in self.flags.items()
                   if widget.isEnabled()]
        if self.speed.isEnabled():
            pending.append(("Accel Speed", str(self.speed.value() / 100)))
        if self.adaptive.isEnabled():
            values = ["1", "0"] if self.adaptive.isChecked() else ["0", "1"]
            pending.append(("Accel Profile Enabled", *values, *(["0"] if len(self.profiles) == 3 else [])))

        def apply_next(ok, _):
            if ok and pending:
                name, *values = pending.pop(0)
                self.run("xinput", ["set-prop", self.pointer.currentData(), "libinput " + name, *values],
                         apply_next)
            elif not ok:
                self.note.setText("部分选项可能已生效，请刷新核对。")

        apply_next(True, "")


class Keyboard(Controls):
    def __init__(self):
        super().__init__("键盘")
        self.layout_code = QComboBox()
        for name, code in (("美式", "us"), ("英式", "gb"), ("德语", "de"), ("法语", "fr"),
                           ("日语", "jp"), ("中文", "cn")):
            self.layout_code.addItem(name, code)
        self.actions(self.layout_code, button("应用布局", self.set_layout))
        self.rate = QComboBox()
        for name, values in (("慢速", ["650", "15"]), ("标准", ["500", "30"]), ("快速", ["300", "45"])):
            self.rate.addItem(name, values)
        self.actions(self.rate, button("应用重复速度", self.set_rate))
        self.actions(button("开启数字锁定", lambda: self.run("numlockx", ["on"])),
                     button("关闭数字锁定", lambda: self.run("numlockx", ["off"])))

    def set_layout(self):
        self.run("setxkbmap", ["-layout", self.layout_code.currentData()])

    def set_rate(self):
        self.run("xset", ["r", "rate", *self.rate.currentData()])
