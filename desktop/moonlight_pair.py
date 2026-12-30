"""Local Moonlight pairing, application selection and stream preferences."""
import re

from PySide6.QtCore import QProcess, QTimer, Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout,
                               QSizePolicy, QSpinBox, QVBoxLayout)

from config_api import valid_host
from moonlight_discovery import HostPicker
from moonlight_library import Library
from moonlight_settings import (CODECS, DECODERS, ERRORS, LIMITS, PRESETS, client, environment,
                                preset, valid_app, validate)
from visual import Sheet, button, label


def applications(output):
    names = output.decode("utf-8").splitlines()
    if len(names) > 1024 or any(not valid_app(name) for name in names):
        raise ValueError("应用列表格式无效")
    return list(dict.fromkeys(names))


class StreamDialog(Sheet):
    def __init__(self, parent, host, options):
        super().__init__(parent, Qt.Dialog | Qt.FramelessWindowHint)
        self.setWindowTitle("Moonlight 串流")
        self.setMinimumWidth(610)
        self.host = host
        self.proc = None
        self.result_options = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(12)
        layout.addWidget(label("Moonlight 串流", "title"))
        host_row = QHBoxLayout()
        self.picker = HostPicker(host, self)
        self.discover = button("发现主机", self.picker.discover)
        host_row.addWidget(label("主机"))
        host_row.addWidget(self.picker, 1)
        host_row.addWidget(self.discover)
        layout.addLayout(host_row)
        self.note = label("首次连接请配对，在 Sunshine 的 PIN 页面输入此处显示的四位码。", "muted")
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        row = QHBoxLayout()
        self.apps = Library()
        self.apps.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.apps.setEditText(options["app"])
        self.picker.editTextChanged.connect(self.address_changed)
        self.pair = button("配对主机", lambda: self.run("pair"))
        self.refresh = button("读取应用", lambda: self.run("list"))
        row.addWidget(label("应用"))
        row.addWidget(self.apps, 1)
        row.addWidget(self.pair)
        row.addWidget(self.refresh)
        layout.addLayout(row)
        group = QFrame()
        group.setObjectName("deviceGroup")
        layout.addWidget(group)
        grid = QGridLayout(group)
        grid.setContentsMargins(14, 12, 14, 12)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(9)
        self.preset = QComboBox()
        self.preset.addItems([*PRESETS, "自定义"])
        grid.addWidget(label("性能模式"), 0, 0)
        grid.addWidget(self.preset, 0, 1, 1, 3)
        self.values = {}
        for i, (key, title) in enumerate((("width", "宽度"), ("height", "高度"),
                                         ("fps", "帧率"), ("bitrate", "码率 Kbps"),
                                         ("codec", "视频编码"), ("decoder", "解码方式"))):
            if key in LIMITS:
                field = QSpinBox()
                field.setRange(*LIMITS[key])
                field.setSingleStep(2 if key in ("width", "height") else 1)
                field.setValue(options[key])
                field.valueChanged.connect(self.match_preset)
            else:
                field = QComboBox()
                for value in CODECS if key == "codec" else DECODERS:
                    field.addItem({"auto": "自动", "hardware": "硬件", "software": "软件"}.get(value, value), value)
                field.setCurrentIndex(field.findData(options[key]))
                field.currentIndexChanged.connect(self.match_preset)
            self.values[key] = field
            field.setAccessibleName(title)
            grid.addWidget(label(title), 1+i//2, 2*(i%2))
            grid.addWidget(field, 1+i//2, 2*(i%2)+1)
        self.flags = {}
        flags = QGridLayout()
        layout.addLayout(flags)
        for i, (key, title) in enumerate((("audio", "播放声音"), ("vsync", "垂直同步"),
                                         ("pacing", "帧同步"), ("absoluteMouse", "桌面鼠标模式"),
                                         ("multiController", "多手柄"), ("stats", "性能统计"),
                                         ("hdr", "HDR"), ("yuv444", "YUV 4:4:4"),
                                         ("reconnect", "断线重连"))):
            field = QCheckBox(title)
            field.setChecked(options[key])
            field.toggled.connect(self.match_preset)
            self.flags[key] = field
            flags.addWidget(field, i//3, i%3)
        self.flags["hdr"].setEnabled(options["hdr"])
        self.flags["hdr"].setToolTip(ERRORS[72])
        self.match_preset()
        self.preset.activated.connect(self.apply_preset)
        footer = QHBoxLayout()
        footer.addStretch()
        footer.addWidget(button("取消", self.reject))
        self.save = button("应用到草稿", self.commit, "primary")
        self.save.setDefault(True)
        footer.addWidget(self.save)
        layout.addLayout(footer)
        if not host:
            self.picker.discover(show_results=False)

    def address_changed(self, address):
        if self.apps.host and self.apps.host != address.strip():
            self.apps.stop()
            name = self.apps.currentText()
            self.apps.clear()
            self.apps.setEditText(name)
            self.apps.host = ""
            self.note.setText("主机已更改，请重新读取应用。")

    def options(self):
        result = {"app": self.apps.currentText().strip()}
        for key, field in self.values.items():
            result[key] = field.value() if isinstance(field, QSpinBox) else field.currentData()
        result.update({key: field.isChecked() for key, field in self.flags.items()})
        return result

    def match_preset(self):
        values = self.options()
        name = next((key for key in PRESETS if preset(key).items() <= values.items()), "自定义")
        self.preset.setCurrentText(name)

    def apply_preset(self):
        name = self.preset.currentText()
        if name not in PRESETS:
            return
        for key, value in preset(name).items():
            if key in self.flags:
                self.flags[key].setChecked(value)
            elif key == "codec":
                self.values[key].setCurrentIndex(self.values[key].findData(value))
            else:
                self.values[key].setValue(value)

    def commit(self):
        options = self.options()
        try:
            validate(options)
        except ValueError as exc:
            self.note.setText(str(exc))
            return
        if options["hdr"]:
            self.note.setText(ERRORS[72])
            return
        self.host = self.picker.currentText().strip()
        if not valid_host(self.host):
            self.note.setText("请填写有效的主机地址。")
            return
        self.result_options = options
        self.accept()

    def run(self, action):
        if self.proc is not None:
            return
        self.picker.stop()
        self.apps.stop()
        self.host = self.picker.currentText().strip()
        if not valid_host(self.host):
            self.note.setText("请先填写有效的主机地址。")
            return
        try:
            program = client()
        except ValueError as exc:
            self.note.setText(str(exc))
            return
        pairing = action == "pair"
        self.note.setText("正在请求配对…" if pairing
                          else "正在读取已配对主机的应用列表…")
        proc = self.proc = QProcess(self)
        proc.setProcessEnvironment(environment())
        proc.setStandardErrorFile(QProcess.nullDevice())
        for widget in (self.pair, self.refresh, self.save, self.apps, self.picker, self.discover):
            widget.setEnabled(False)
        timer = QTimer(proc)
        timer.setSingleShot(True)
        timer.timeout.connect(proc.kill)

        if pairing:
            self.pin_buffer = b""
            proc.readyReadStandardOutput.connect(self.show_pin)

        def finished(ok, code=None):
            if self.proc is not proc:
                return
            timer.stop()
            self.pin_buffer = b""
            self.proc = None
            proc.deleteLater()
            for widget in (self.pair, self.refresh, self.save, self.apps, self.picker, self.discover):
                widget.setEnabled(True)
            if not ok:
                self.note.setText(ERRORS.get(code, "操作失败，请检查串流引擎、主机地址及配对状态。"))
            elif pairing:
                self.run("list")
            else:
                try:
                    names = applications(bytes(proc.readAllStandardOutput()))
                except ValueError:
                    self.note.setText("应用列表无效，请核对应用名称。")
                    return
                self.apps.populate(self.host, names)
                self.note.setText(f"已配对，读取到 {len(names)} 个应用。请选择要串流的应用。")

        proc.finished.connect(lambda code, status: finished(code == 0 and status == QProcess.NormalExit, code))
        proc.errorOccurred.connect(lambda error: finished(False) if error == QProcess.FailedToStart else None)
        timer.start(100000 if pairing else 40000)
        proc.start(program, [action, self.host])

    def show_pin(self):
        proc = self.sender()
        if proc is not self.proc:
            return
        self.pin_buffer += bytes(proc.readAllStandardOutput())
        if re.fullmatch(rb"PIN [0-9]{4}\n", self.pin_buffer):
            self.note.setText("请在 Sunshine 中输入 PIN  " + self.pin_buffer[4:8].decode("ascii"))
            self.pin_buffer = b""

    def done(self, result):
        self.note.clear()
        self.pin_buffer = b""
        self.apps.stop()
        self.picker.stop()
        proc, self.proc = self.proc, None
        if proc:
            proc.kill()
            proc.waitForFinished(1000)
        super().done(result)
