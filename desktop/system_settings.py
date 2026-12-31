"""Local administrator pages and the shared startup draft."""
import json
import platform
import re
import socket
import sys
from pathlib import Path

from PySide6.QtCore import QTimeZone
from PySide6.QtWidgets import QCheckBox, QComboBox, QLineEdit

from config_api import DELAYS
from settings import Controls
from system_preferences import CHOICES, read, remember
from visual import button, label


class Preferences(Controls):
    def __init__(self, title, launcher):
        super().__init__(title)
        self.launcher = launcher
        self.fields = {}

    def choice(self, key, title, labels):
        box = QComboBox()
        box.setAccessibleName(title)
        for text, value in zip(labels, CHOICES[key], strict=True):
            box.addItem(text, value)
        self.form.addRow(title, box)
        self.fields[key] = box

    def switch(self, key, title):
        box = QCheckBox(title)
        self.form.addRow(box)
        self.fields[key] = box

    def finish(self):
        self.form.addRow(button("应用设置", self.apply, "primary"))
        self.refresh()

    def refresh(self):
        values = read()
        for key, box in self.fields.items():
            value = values.get(key, CHOICES[key][0])
            if isinstance(box, QCheckBox):
                box.setChecked(value)
            else:
                box.setCurrentIndex(box.findData(value))

    def apply(self):
        values = {key: box.isChecked() if isinstance(box, QCheckBox) else box.currentData()
                  for key, box in self.fields.items()}
        if not remember(self, **values):
            return False
        if self.launcher:
            self.launcher.apply_preferences()
        self.note.setText("已保存。指针大小在下次桌面启动时生效。" if "cursor" in values else "已保存并应用。")
        return True


class Appearance(Preferences):
    def __init__(self, launcher):
        super().__init__("外观", launcher)
        self.choice("theme", "显示模式", ["浅色", "深色", "自动（07:00–19:00 浅色）"])
        self.choice("accent", "强调色", ["蓝色", "紫色", "绿色", "橙色"])
        self.choice("wallpaper", "桌面背景", ["层峦", "海湾", "暮色", "纯色"])
        self.switch("dynamicSky", "随时间切换背景 · 清晨海湾、白天层峦、夜间暮色")
        self.finish()


class Accessibility(Preferences):
    def __init__(self, launcher):
        super().__init__("辅助功能", launcher)
        self.choice("font", "界面文字", ["标准", "较大", "大"])
        self.choice("cursor", "鼠标指针", ["自动"] + [f"{n} px" for n in CHOICES["cursor"][1:]])
        self.switch("contrast", "增强文字和边框对比度")
        self.switch("motion", "减少会话悬浮栏动画")
        self.finish()


class General(Preferences):
    def __init__(self, launcher):
        super().__init__("通用", launcher)
        self.form.addRow("系统架构", label(platform.machine() or "—"))
        self.uptime = label()
        self.form.addRow("已运行", self.uptime)
        self.switch("adaptive", "Moonlight 断线重试时逐级降低码率")
        self.choice("lock", "管理员闲置锁定", [f"{s // 60} 分钟" for s in CHOICES["lock"]])
        self.finish()

    def refresh(self):
        super().refresh()
        try:
            minutes = int(float(Path("/proc/uptime").read_text().split()[0])) // 60
            self.uptime.setText(f"{minutes // 1440} 天 {(minutes // 60) % 24} 小时 {minutes % 60} 分钟")
        except (OSError, ValueError, IndexError):
            self.uptime.setText("—")


class Startup(Preferences):
    def __init__(self, launcher, editor, draft):
        super().__init__("桌面与启动", launcher)
        self.editor = editor
        self.draft = draft
        self.switch("clock", "主页显示日期和时间")
        self.switch("seconds", "显示秒数")
        self.switch("twelve", "使用 12 小时制")
        if draft is not None:
            self.default = QComboBox()
            self.default.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            self.default.addItem("不指定", "")
            for profile in draft.get("profiles", []):
                self.default.addItem(profile["name"] or "未命名桌面", profile["id"])
            self.default.setCurrentIndex(max(0, self.default.findData(draft.get("defaultId", ""))))
            self.auto = QCheckBox("启动后自动连接默认桌面")
            self.auto.setChecked(bool(draft.get("autoConnect")))
            self.delay = QComboBox()
            for delay in DELAYS:
                self.delay.addItem(f"{delay} 秒" if delay else "立即", delay)
            self.delay.setCurrentIndex(self.delay.findData(draft.get("delay", 0)))
            self.form.addRow("默认桌面", self.default)
            self.form.addRow(self.auto)
            self.form.addRow("连接倒计时", self.delay)
            self.default.currentIndexChanged.connect(self.sync)
            self.auto.toggled.connect(self.delay.setEnabled)
            self.sync()
        self.finish()

    def sync(self):
        self.auto.setEnabled(bool(self.default.currentData()))
        if not self.auto.isEnabled():
            self.auto.setChecked(False)
        self.delay.setEnabled(self.auto.isChecked())

    def apply(self):
        if super().apply() and self.draft is not None:
            if hasattr(self.editor, "set_default"):
                self.editor.default.setCurrentIndex(self.default.currentIndex())
                self.editor.auto.setChecked(self.auto.isChecked())
                self.editor.delay.setCurrentIndex(self.delay.currentIndex())
            else:
                self.draft.update(defaultId=self.default.currentData(), autoConnect=self.auto.isChecked(),
                                  delay=self.delay.currentData())
            self.note.setText(self.note.text() + " 启动连接选项需返回管理员页面保存配置。")


SETTINGS_SOCKET = Path("/run/thinos-settings.sock")


class SystemControl(Controls):
    def __init__(self, title, launcher):
        super().__init__(title)
        self.launcher = launcher

    def change(self, action, value):
        if SETTINGS_SOCKET.exists():
            token = getattr(self.launcher, "admin", None)
            if not token:
                self.note.setText("请重新解锁管理员设置。")
                return
            script = Path(__file__).resolve().parents[1] / "deploy/kiosk.py"
            self.run(sys.executable, ["-I", "-B", str(script), "settings-client"], self.applied,
                     timeout=14000, data=json.dumps([token, action, value]).encode())
            return
        program, option = {"hostname": ("hostnamectl", "set-hostname"),
                           "timezone": ("timedatectl", "set-timezone"),
                           "ntp": ("timedatectl", "set-ntp")}[action]
        self.run(program, [option, value], self.applied)

    def applied(self, ok, output):
        if ok:
            self.refresh()
        elif output.strip() == "denied":
            self.note.setText("管理员授权已失效，请重新解锁。")
        else:
            self.note.setText("操作失败，请检查系统服务和授权。")


class Hostname(SystemControl):
    def __init__(self, launcher=None):
        super().__init__("设备名称", launcher)
        self.name = QLineEdit(socket.gethostname())
        self.name.setMaxLength(63)
        self.actions(self.name, button("更改主机名", self.apply))

    def refresh(self):
        self.name.setText(socket.gethostname())

    def apply(self):
        value = self.name.text().strip()
        if not re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", value):
            self.note.setText("请输入字母、数字和连字符，以字母或数字开头和结尾。")
            return
        self.change("hostname", value)


class DateTime(SystemControl):
    def __init__(self, launcher=None):
        super().__init__("日期与时间", launcher)
        self.zone = QComboBox()
        self.zone.setEditable(True)
        self.zone.setInsertPolicy(QComboBox.NoInsert)
        self.zone.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.zone.addItems([bytes(z).decode() for z in QTimeZone.availableTimeZoneIds()])
        self.status = label("正在读取…", "networkStatus")
        self.ntp = QCheckBox("自动同步网络时间")
        self.form.addRow(self.status)
        self.actions(self.zone, button("应用时区", self.set_zone))
        self.actions(self.ntp, button("应用校时设置", self.set_ntp))
        self.body.setEnabled(False)

    def refresh(self):
        self.run("timedatectl", ["show", "-p", "Timezone", "-p", "NTP", "-p", "NTPSynchronized"], self.loaded)

    def loaded(self, ok, output):
        fields = dict(line.split("=", 1) for line in output.splitlines() if "=" in line)
        if not ok or "Timezone" not in fields:
            self.status.setText("当前系统无法读取时间服务")
            self.body.setEnabled(False)
            return
        zone = fields["Timezone"]
        self.zone.setCurrentText(zone)
        self.ntp.setChecked(fields.get("NTP") == "yes")
        state = "已同步" if fields.get("NTPSynchronized") == "yes" else "尚未同步"
        self.status.setText(f"{zone}    ·    {state}")
        self.note.setText("更改时区后，部分应用需重新启动。")

    def set_zone(self):
        zone = self.zone.currentText()
        if self.zone.findText(zone) < 0:
            self.note.setText("请从列表选择有效时区。")
            return
        self.change("timezone", zone)

    def set_ntp(self):
        self.change("ntp", "true" if self.ntp.isChecked() else "false")
