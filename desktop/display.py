"""X11 placement and software dimming using the mode preview timer."""
import re

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QCheckBox, QComboBox, QSlider

from settings import Controls, DisplayRow
from visual import button, label


def outputs(text):
    current = None
    for line in text.splitlines():
        if not line.startswith((" ", "\t")):
            match = re.match(r"^([\w.-]+) connected (?:primary )?\d+x\d+([+-]\d+)([+-]\d+) "
                             r"(?:\(0x[\da-fA-F]+\) )?(normal|left|right|inverted)?", line)
            current = None
            if match:
                name, x, y, rotation = match.groups()
                current = [f"{int(x)}x{int(y)}", rotation or "normal", None]
                yield name, current
        elif current and line.strip().startswith("Brightness:"):
            value = line.split(":", 1)[1].strip()
            if re.fullmatch(r"\d+(?:\.\d+)?", value):
                current[2] = value


class Layout(Controls):
    def __init__(self, row: DisplayRow):
        super().__init__("屏幕排列和亮度")
        self.row = row
        self.screen = QComboBox()
        self.rotation = QComboBox()
        for title, value in (("正常", "normal"), ("向左", "left"), ("向右", "right"), ("倒置", "inverted")):
            self.rotation.addItem(title, value)
        self.location = QComboBox()
        self.brightness = QSlider(Qt.Horizontal)
        self.brightness.setRange(20, 100)
        self.level = label("—")
        self.brightness.valueChanged.connect(lambda n: self.level.setText(f"{n}%"))
        self.form.addRow("显示器", self.screen)
        self.form.addRow("方向", self.rotation)
        self.form.addRow("位置", self.location)
        self.primary = QCheckBox("设为主显示器")
        self.form.addRow(self.primary)
        self.actions(label("软件亮度"), self.brightness, self.level)
        self.actions(button("读取布局", self.refresh), button("试用布局", self.preview))
        self.screen.currentTextChanged.connect(self.select)
        self.hotplug = QTimer(self)
        self.hotplug.setSingleShot(True)
        self.hotplug.timeout.connect(self.refresh)
        for event in (QGuiApplication.instance().screenAdded, QGuiApplication.instance().screenRemoved):
            event.connect(self.screens_changed)

    def screens_changed(self, screen):
        if self.isVisible():
            self.hotplug.start(750)

    def refresh(self):
        if not self.row.previous:
            self.run("xrandr", ["--verbose"], self.loaded)

    def loaded(self, ok, output):
        self.screen.clear()
        self.screens = dict(outputs(output)) if ok else {}
        primary = re.search(r"^([\w.-]+) connected primary ", output, re.M)
        self.original = primary[1] if primary else None
        self.screen.addItems(list(self.screens))
        if ok:
            self.note.setText("试用后请在上方确认保留。" if self.screens else "没有活动显示器。")

    def select(self, name):
        self.location.clear()
        if not name:
            return
        _, rotation, brightness = self.screens[name]
        self.primary.setChecked(name == self.original)
        self.primary.setEnabled(name != self.original)
        self.rotation.setCurrentIndex(self.rotation.findData(rotation))
        self.brightness.setEnabled(brightness is not None)
        self.brightness.setValue(round(float(brightness or 1) * 100))
        self.level.setText(f"{self.brightness.value()}%" if brightness else "—")
        self.location.addItem("保持位置", [])
        for other in self.screens:
            if other != name:
                for title, flag in (("右侧", "--right-of"), ("左侧", "--left-of"), ("上方", "--above"),
                                    ("下方", "--below"), ("镜像", "--same-as")):
                    self.location.addItem(f"{other} · {title}", [flag, other])

    def preview(self):
        name = self.screen.currentText()
        if not name or self.row.previous or self.row.process:
            self.note.setText("请读取布局并先完成上方的显示模式试用。")
            return
        args = ["--output", name, "--rotate", self.rotation.currentData(), *self.location.currentData()]
        restore = []
        if self.primary.isChecked() and name != self.original:
            args.append("--primary")
            if not self.original:
                restore.append("--noprimary")
        for screen, (position, rotation, brightness) in self.screens.items():
            restore.extend(["--output", screen, "--pos", position, "--rotate", rotation])
            if screen == self.original:
                restore.append("--primary")
            if screen == name and brightness:
                args.extend(["--brightness", str(self.brightness.value() / 100)])
                restore.extend(["--brightness", brightness])
        self.screen.clear()
        self.row.preview(args, restore)
