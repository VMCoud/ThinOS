"""Local device controls and remote desktop preferences."""
import re
from shutil import which

from PySide6.QtCore import QProcess, QProcessEnvironment, Qt, QTimer
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFormLayout, QFrame, QHBoxLayout,
                               QVBoxLayout, QWidget)

from rdp_performance import PRESETS, TITLES, Performance, load_performance, save_performance
from visual import Sheet, button, label


class PerformanceDialog(Sheet):
    def __init__(self, parent):
        super().__init__(parent, Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setWindowTitle("远程桌面性能")
        self.setObjectName("deviceSettings")
        self.setMinimumWidth(480)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 22, 26, 22)
        layout.setSpacing(14)
        layout.addWidget(label("远程桌面性能", "title"))
        layout.addWidget(label("应用于本机的所有远程桌面，下次连接时生效。", "muted"))
        self.mode = QComboBox()
        for key, title in TITLES.items():
            self.mode.addItem(title, key)
        self.hint = label("", "muted")
        self.dynamic = QCheckBox("动态分辨率")
        self.multimon = QCheckBox("所有显示器全屏")
        self.multimon.toggled.connect(self.dynamic.setDisabled)
        self.scale = QComboBox()
        for scale in (100, 125, 150, 175, 200):
            self.scale.addItem(f"{scale}%", scale)
        self.fonts = QCheckBox("字体平滑")
        self.animations = QCheckBox("菜单动画和拖动时显示窗口内容")
        self.wallpaper = QComboBox()
        for key, title in (("auto", "自动"), ("on", "开启"), ("off", "关闭")):
            self.wallpaper.addItem(title, key)
        self.retries = QComboBox()
        self.retries.addItem("关闭", 0)
        for limit in range(1, 11):
            self.retries.addItem(f"{limit} 次", limit)
        group = QFrame()
        group.setObjectName("deviceGroup")
        form = QFormLayout(group)
        form.setContentsMargins(18, 16, 18, 16)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setHorizontalSpacing(24)
        form.setVerticalSpacing(10)
        form.addRow("性能模式", self.mode)
        form.addRow("", self.hint)
        form.addRow("桌面壁纸", self.wallpaper)
        form.addRow("远程缩放", self.scale)
        form.addRow("显示选项", self.multimon)
        form.addRow("", self.dynamic)
        form.addRow("", self.fonts)
        form.addRow("", self.animations)
        form.addRow("断线重连", self.retries)
        layout.addWidget(group)
        self.error = label("", "muted")
        self.error.hide()
        layout.addWidget(self.error)
        actions = QHBoxLayout()
        self.reset = button("恢复默认", lambda: self.populate(Performance()))
        self.save = button("保存设置", self.commit, "primary")
        self.save.setDefault(True)
        actions.addWidget(self.reset)
        actions.addStretch()
        actions.addWidget(button("取消", self.reject))
        actions.addWidget(self.save)
        layout.addLayout(actions)
        self.mode.activated.connect(self.select_mode)
        self.populate(load_performance())

    def select_mode(self):
        self.effects(PRESETS[self.mode.currentData()])

    def effects(self, value):
        hints = {
            "balanced": "自动协商图形编码，适合日常办公。",
            "quality": "优先文字和画面细节，适合高速网络。",
            "fast": "减少画面排队，优先操作响应。",
            "limited": "减少桌面特效，适合带宽有限的网络。",
        }
        self.hint.setText(hints[value.mode])
        self.wallpaper.setCurrentIndex(self.wallpaper.findData(value.wallpaper))
        self.fonts.setChecked(value.fonts)
        self.animations.setChecked(value.animations)

    def populate(self, value):
        self.mode.setCurrentIndex(self.mode.findData(value.mode))
        self.effects(value)
        self.dynamic.setChecked(value.dynamic)
        self.multimon.setChecked(value.multimon)
        self.scale.setCurrentIndex(self.scale.findData(value.scale))
        self.retries.setCurrentIndex(self.retries.findData(value.retries))
        self.error.hide()

    def commit(self):
        value = Performance(mode=self.mode.currentData(), dynamic=self.dynamic.isChecked(),
                            multimon=self.multimon.isChecked(), scale=self.scale.currentData(),
                            fonts=self.fonts.isChecked(), wallpaper=self.wallpaper.currentData(),
                            animations=self.animations.isChecked(), retries=self.retries.currentData())
        try:
            save_performance(value)
        except OSError:
            self.error.setText("保存失败，请检查本机配置目录权限和剩余空间。")
            self.error.show()
            return
        self.accept()


def networks(output, wifi=True):
    for line in output.splitlines():
        parts = line.split(":", 3)
        if len(parts) != 4:
            continue
        uid, kind, active, name = parts
        if kind not in {"802-3-ethernet", "ethernet"} and not (wifi and kind in {"802-11-wireless", "wifi"}):
            continue
        if not re.fullmatch(r"[\da-fA-F]{8}(?:-[\da-fA-F]{4}){3}-[\da-fA-F]{12}", uid):
            continue
        name = re.sub(r"\\([:\\])", r"\1", name)
        yield ("已激活 · " if active == "yes" else "") + name, uid


def modes(output):
    screen = None
    choices = []
    current = {}
    for line in output.splitlines():
        if not line.startswith(" "):
            match = re.match(r"^([\w.-]+) connected (?:primary )?\d+x\d+[+-]\d+[+-]\d+", line)
            screen = match[1] if match else None
        elif screen:
            fields = line.split()
            if not fields or not re.fullmatch(r"\d+x\d+", fields[0]):
                continue
            for value in fields[1:]:
                rate = value.rstrip("*+")
                if not re.fullmatch(r"\d+(?:\.\d+)?", rate):
                    continue
                mode = (screen, fields[0], rate)
                if "*" in value:
                    current[screen] = mode
                choices.append(mode)
    for mode in choices:
        screen, size, rate = mode
        if screen in current:
            old = current[screen]
            prefix = "当前 · " if old == mode else ""
            yield f"{prefix}{screen}  {size}  {rate} Hz", (mode, old)


def display_args(mode):
    screen, size, rate = mode
    return ["--output", screen, "--mode", size, "--rate", rate]


class Controls(QWidget):
    """Serialize device commands within one form and cancel them on dismissal."""

    def __init__(self, title):
        super().__init__()
        self.process = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        self.heading = label(title, "section")
        layout.addWidget(self.heading)
        self.body = QWidget()
        self.form = QFormLayout(self.body)
        self.form.setContentsMargins(0, 0, 0, 0)
        self.form.setVerticalSpacing(12)
        self.form.setHorizontalSpacing(18)
        self.form.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.note = label("", "muted")
        self.note.setWordWrap(True)
        layout.addWidget(self.body)
        layout.addWidget(self.note)

    def actions(self, *items):
        row = QHBoxLayout()
        row.setSpacing(10)
        for item in items:
            row.addWidget(item)
        self.form.addRow(row)

    def run(self, program, args, callback=None, timeout=6000, data=None):
        if self.process is not None:
            return
        self.body.setEnabled(False)
        self.note.setText("正在处理…")
        proc = self.process = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("LC_ALL", "C.UTF-8")
        proc.setProcessEnvironment(env)
        proc.setStandardErrorFile(QProcess.nullDevice())
        timer = QTimer(proc)
        timer.setSingleShot(True)
        timer.timeout.connect(proc.kill)

        def complete(ok):
            if self.process is not proc:
                return
            timer.stop()
            self.process = None
            self.body.setEnabled(True)
            result = bytes(proc.readAllStandardOutput()).decode(errors="replace")
            proc.deleteLater()
            self.note.setText("已完成" if ok else f"{program} 操作失败，请检查设备、服务和权限。")
            if callback:
                callback(ok, result)

        proc.finished.connect(lambda code, status: complete(code == 0 and status == QProcess.NormalExit))
        proc.errorOccurred.connect(lambda error: complete(False) if error == QProcess.FailedToStart else None)
        timer.start(timeout)
        proc.start(program, args)
        if self.process is proc:
            if data:
                proc.write(data)
            proc.closeWriteChannel()

    def stop(self):
        proc, self.process = self.process, None
        if proc is not None:
            proc.kill()
            proc.waitForFinished(1000)
            proc.deleteLater()


class SettingRow(QWidget):
    def __init__(self, title, action, command, query, parse):
        super().__init__()
        self.command = command
        self.query = query
        self.parse = parse
        self.process = None
        self.combo = QComboBox()
        self.combo.setAccessibleName(title)
        self.combo.setMinimumWidth(160)
        self.apply = button(action, self.change)
        self.note = label("", "muted")
        self.note.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        row.addWidget(label(title))
        row.addWidget(self.combo, 1)
        row.addWidget(self.apply)
        layout.addLayout(row)
        layout.addWidget(self.note)
        self.refresh()

    def refresh(self, message="", after=None):
        if self.process:
            return
        self.combo.clear()
        self.apply.setEnabled(False)
        if not which(self.command):
            self.note.setText(f"未安装 {self.command}")
            return

        def loaded(ok, output):
            if not ok:
                self.note.setText(message or f"{self.command} 查询失败，请检查服务和权限。")
                return
            for name, item in self.parse(output):
                self.combo.addItem(name, item)
            self.apply.setEnabled(self.combo.count() > 0)
            self.note.setText(message or (self.hint if self.combo.count() else "没有可用选项"))
            if after:
                after(output)

        self.run(self.query, loaded)

    def run(self, args, callback, timeout=5000):
        self.apply.setEnabled(False)
        self.combo.setEnabled(False)
        self.note.setText("正在处理…")
        proc = self.process = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("LC_ALL", "C")
        proc.setProcessEnvironment(env)
        watchdog = QTimer(proc)
        watchdog.setSingleShot(True)
        watchdog.timeout.connect(proc.kill)

        def complete(ok):
            if proc is not self.process:
                return
            watchdog.stop()
            self.process = None
            self.combo.setEnabled(True)
            output = bytes(proc.readAllStandardOutput()).decode(errors="replace")
            proc.deleteLater()
            callback(ok, output)

        proc.finished.connect(lambda code, status: complete(
            code == 0 and status == QProcess.ExitStatus.NormalExit))
        proc.errorOccurred.connect(lambda error: complete(False)
                                   if error == QProcess.ProcessError.FailedToStart else None)
        watchdog.start(timeout)
        proc.start(self.command, args)

    def stop(self):
        proc, self.process = self.process, None
        if proc is not None:
            proc.kill()
            proc.waitForFinished(1000)


class NetworkRow(SettingRow):
    hint = "切换已有连接可能中断远程管理。"

    def __init__(self, wifi=True):
        super().__init__("已保存的连接", "激活连接", "nmcli",
                         ["-t", "-e", "yes", "-f", "UUID,TYPE,ACTIVE,NAME", "connection", "show"],
                         lambda output: networks(output, wifi))

    def change(self):
        uid = self.combo.currentData()
        if uid and not self.process:
            self.run(["-w", "25", "connection", "up", "uuid", uid],
                     lambda ok, _: self.refresh("连接已激活" if ok else "激活失败，请检查权限和连接配置。"),
                     30000)


class DisplayRow(SettingRow):
    hint = "切换后请在 15 秒内确认，保留的设置将在相同显示器布局下恢复。"

    def __init__(self):
        self.previous = None
        self.confirm = QTimer()
        self.confirm.setSingleShot(True)
        self.confirm.timeout.connect(self.restore)
        super().__init__("显示", "试用模式", "xrandr", ["--query"], modes)
        self.confirm.setParent(self)

    def refresh(self, message="", after=None):
        if self.previous is None:
            super().refresh(message, after)

    def change(self):
        if self.process:
            return
        if self.previous:
            self.confirm.stop()
            self.previous = None
            self.apply.setText("试用模式")
            self.refresh(after=self.capture_mode)
            return
        mode, old = self.combo.currentData()
        if mode == old:
            self.note.setText("已是当前显示模式。")
            return
        self.preview(display_args(mode), display_args(old))

    def capture_mode(self, query):
        from system_preferences import snapshot, remember

        def captured(success, verbose):
            screens = snapshot(query, verbose) if success else {}
            saved = screens and remember(self, screens=screens)
            self.apply.setEnabled(self.combo.count() > 0)
            self.note.setText("已保存显示设置。" if saved else "已应用，无法保存显示设置。")

        self.run(["--verbose"], captured)

    def preview(self, args, restore):
        self.previous = restore

        def applied(ok, _):
            if not ok:
                self.restore()
                return
            self.combo.setEnabled(False)
            self.apply.setText("保留模式")
            self.apply.setEnabled(True)
            self.note.setText("请在 15 秒内确认，否则自动恢复。")
            self.confirm.start(15000)

        self.run(args, applied)

    def restore(self):
        self.confirm.stop()
        self.apply.setText("试用模式")

        def restored(ok, _):
            self.previous = None
            self.refresh("已恢复原显示模式。" if ok else "恢复失败，请检查显示器并刷新。")

        self.run(self.previous, restored)

    def stop(self):
        self.confirm.stop()
        super().stop()
        if self.previous:
            QProcess.startDetached(self.command, self.previous)
            self.previous = None
