"""PulseAudio and PipeWire-Pulse device selection, levels and mute."""
import json
from array import array
import re
from pathlib import Path

from PySide6.QtCore import QProcess, Qt, QTimer
from PySide6.QtWidgets import QComboBox, QSlider, QProgressBar

from settings import Controls
from visual import button, label


def device_title(item, name):
    # pactl JSON may contain a literal "(null)" for localized descriptions.
    props = item.get("properties")
    if not isinstance(props, dict):
        props = {}
    for title in (item.get("description"), props.get("device.description"),
                  props.get("node.description"), props.get("node.nick"),
                  props.get("device.product.name"), props.get("alsa.card_name")):
        if isinstance(title, str) and title.strip().lower() not in ("", "(null)", "null"):
            if "hdmi" in name.lower() and "hdmi" not in title.lower():
                return f"HDMI · {title.strip()}"
            return title.strip()
    return name


def devices(output, microphone):
    records = json.loads(output)
    if not isinstance(records, list):
        raise ValueError
    for item in records:
        if not isinstance(item, dict):
            continue
        name = item.get("name")
        if not isinstance(name, str) or not name or name.startswith("-"):
            continue
        if microphone and name.endswith(".monitor"):
            continue
        volume = item.get("volume")
        if not isinstance(volume, dict):
            continue
        levels = [int(channel["value_percent"][:-1]) for channel in volume.values()
                  if isinstance(channel, dict) and re.fullmatch(r"\d+%", str(channel.get("value_percent")))]
        if levels:
            yield device_title(item, name), (name, max(levels), bool(item.get("mute")))


def audio_choices(output, microphone):
    return {name: title for title, (name, _, _) in devices(output, microphone)}


class Mixer(Controls):
    def __init__(self, microphone=False):
        super().__init__("麦克风" if microphone else "扬声器")
        self.kind = "source" if microphone else "sink"
        self.selector = QComboBox()
        self.selector.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.selector.activated.connect(self.choose)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, 100)
        self.slider.setAccessibleName("输入音量" if microphone else "输出音量")
        self.level = label("—")
        self.level.setMinimumWidth(50)
        self.slider.valueChanged.connect(self.changed)
        self.delay = QTimer(self)
        self.delay.setSingleShot(True)
        self.delay.timeout.connect(self.write_volume)
        self.mute = button("静音", lambda: self.set_value("mute", "toggle"))
        self.form.addRow("默认设备", self.selector)
        self.actions(self.slider, self.level, self.mute)
        self.test = None
        if not microphone:
            self.test = button("播放测试音", self.play)
            self.form.addRow(self.test)
        self.capture = None
        if microphone:
            self.meter = QProgressBar()
            self.meter.setRange(0, 100)
            self.meter.setAccessibleName("麦克风实时电平")
            self.meter.setValue(0)
            self.test = button("测试麦克风", self.toggle_meter)
            self.actions(self.meter, self.test)
        self.available(False)

    def toggle_meter(self):
        if self.capture:
            self.stop_meter()
            return
        self.test.setText("停止测试")
        proc = self.capture = QProcess(self)
        proc.setStandardErrorFile(QProcess.nullDevice())
        proc.readyReadStandardOutput.connect(self.level_changed)
        proc.finished.connect(self.capture_error)
        proc.errorOccurred.connect(self.capture_error)
        proc.start("parec", ["--raw", "--format=s16le", "--channels=1", "--rate=16000",
                            "--latency-msec=60", "--device", self.default])

    def level_changed(self):
        if self.sender() is self.capture:
            raw = bytes(self.capture.readAllStandardOutput())
            peak = max(map(abs, array("h", raw[:len(raw)//2*2])), default=0)
            self.meter.setValue(round(100 * peak / 32768))

    def capture_error(self):
        if self.sender() is self.capture:
            self.stop_meter()
            self.note.setText("无法读取麦克风，请检查录音权限和 parec。")

    def stop_meter(self):
        proc, self.capture = self.capture, None
        if proc:
            proc.kill()
            proc.waitForFinished(1000)
            proc.deleteLater()
            self.test.setText("测试麦克风")
            self.meter.setValue(0)

    def hideEvent(self, event):
        self.stop_meter()
        super().hideEvent(event)

    def available(self, enabled):
        for item in (self.slider, self.selector, self.mute, self.test):
            if item:
                item.setEnabled(enabled)

    def refresh(self):
        if self.capture or self.process or self.delay.isActive() or self.slider.isSliderDown():
            return
        self.run("pactl", ["get-default-" + self.kind], self.load_devices)

    def load_devices(self, ok, output):
        if not ok:
            self.available(False)
            return
        self.default = output.strip()
        self.run("pactl", ["--format=json", "list", self.kind + "s"], self.loaded)

    def loaded(self, ok, output):
        self.available(False)
        self.selector.clear()
        self.level.setText("—")
        if not ok:
            return
        try:
            items = list(devices(output, self.kind == "source"))
        except ValueError:
            self.note.setText("无法读取音频设备，请检查 pactl 版本。")
            return
        for title, item in items:
            self.selector.addItem(title, item[0])
        index = self.selector.findData(self.default)
        # A playback monitor cannot be a microphone. Target the physical source
        # explicitly without changing the system default during enumeration.
        fallback = self.kind == "source" and self.default.endswith(".monitor") and bool(items)
        if fallback:
            index = 0
            self.default = items[index][1][0]
        self.form.labelForField(self.selector).setText("当前输入" if fallback else "默认设备")
        self.selector.setEnabled(bool(items))
        self.selector.setCurrentIndex(index)
        if index < 0:
            self.note.setText("请选择默认设备。" if items else "未检测到设备。")
            return
        _, level, muted = items[index][1]
        self.slider.blockSignals(True)
        self.slider.setValue(min(100, level))
        self.slider.blockSignals(False)
        self.level.setText(f"{level}%")
        self.mute.setText("取消静音" if muted else "静音")
        self.available(True)
        notes = ["已静音"] if muted else []
        if fallback:
            notes.append("系统默认输入为监听源，选择麦克风可设为默认。")
        self.note.setText(" · ".join(notes))

    def choose(self):
        self.stop_meter()
        self.delay.stop()
        from system_preferences import remember
        target = self.selector.currentData()

        def selected(ok, output):
            if ok:
                remember(self, **{self.kind: target})
            self.written(ok, output)

        self.run("pactl", ["set-default-" + self.kind, target], selected)

    def changed(self, value):
        self.level.setText(f"{value}%")
        self.delay.start(180)

    def write_volume(self):
        if self.slider.isSliderDown():
            self.delay.start(180)
        else:
            self.set_value("volume", f"{self.slider.value()}%")

    def set_value(self, action, value):
        self.run("pactl", [f"set-{self.kind}-{action}", self.default, value], self.written)

    def written(self, ok, _):
        if ok:
            self.refresh()
        else:
            self.selector.setCurrentIndex(self.selector.findData(self.default))

    def play(self):
        sound = Path("/usr/share/sounds/freedesktop/stereo/audio-test-signal.oga")
        if not sound.is_file():
            sound = sound.with_name("bell.oga")
        self.run("paplay", ["--device", self.default, str(sound)])

    def stop(self):
        self.stop_meter()
        self.delay.stop()
        super().stop()
