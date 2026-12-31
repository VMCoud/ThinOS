"""Apply server policy before constructing any FreeRDP channel argument."""
import ctypes
import os
import re
import subprocess

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal, Slot
from PySide6.QtWidgets import QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout, QVBoxLayout

from audio import audio_choices
from device_policy import security
from peripherals import connected
from printer import printer_choices
from usb import mapped_drives
from visual import Sheet, button, label

SWITCHES = {"microphone": "麦克风", "printer": "打印机", "drive": "已挂载的 USB 存储",
            "camera": "USB 摄像头"}
EMPTY = dict.fromkeys(SWITCHES, False) | {"usb": ""}


TARGETS = {"source": "microphone", "queue": "printer", "cameraId": "camera", "sink": "audio"}
NAMES = {"sink": "扬声器", "source": "麦克风", "queue": "打印队列", "cameraId": "摄像头"}
DEVICE_NAME = r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,254}"
CAMERA_ID = r"[0-9a-f]{4}:[0-9a-f]{4}@[0-9]+-[0-9]+(?:\.[0-9]+)*"


def valid_target(key, name):
    pattern = CAMERA_ID if key == "cameraId" else DEVICE_NAME
    return (isinstance(name, str) and len(name) <= 255 and re.fullmatch(pattern, name)
            and not (key == "source" and name.endswith(".monitor")))


def validate_redirect(value):
    if (not isinstance(value, dict) or not EMPTY.keys() <= value.keys() <= EMPTY.keys() | TARGETS.keys()
            or any(not valid_target(k, value[k]) for k in TARGETS.keys() & value.keys())
            or any(type(value[k]) is not bool for k in SWITCHES)
            or not isinstance(value["usb"], str)
            or not re.fullmatch(r"(?:[a-fA-F0-9]{4}:[a-fA-F0-9]{4})?", value["usb"])):
        raise ValueError("外设设置无效，USB 标识应为四位厂商号和四位产品号。")


def static_usb():
    # Debian 13 omits WITH_LIBUSB from /buildconfig for built-in channels.
    try:
        load = ctypes.CDLL("libfreerdp-client3.so.3").freerdp_channels_load_static_addin_entry
        load.argtypes = [ctypes.c_char_p] * 3 + [ctypes.c_uint]
        load.restype = ctypes.c_void_p
        return all(load(b"urbdrc", backend, None, 0) for backend in (None, b"libusb"))
    except (AttributeError, OSError):
        return False


def capabilities(build):
    flags = set(build.split())
    result = set()
    if flags & {"WITH_CHANNELS=OFF", "WITH_CLIENT_CHANNELS=OFF", "WITH_CLIENT=OFF"}:
        return result
    if "WITH_PULSE=ON" in flags and "CHANNEL_RDPSND=OFF" not in flags:
        result.add("pulse")
    if ("WITH_CLIENT_CHANNELS=ON" in flags and "CHANNEL_URBDRC=OFF" not in flags
            and not flags & {"WITH_LIBUSB=OFF", "WITH_LIBUSB_1_0=OFF"} and static_usb()):
        result.add("usb")
    for name, channel, backends in (
            ("microphone", "AUDIN", ("WITH_PULSE", "WITH_ALSA")),
            ("printer", "PRINTER", ("WITH_CUPS",)),
            ("usb", "URBDRC", ("WITH_LIBUSB", "WITH_LIBUSB_1_0")),
            ("drive", "DRIVE", ("WITH_CLIENT", "WITH_CHANNELS"))):
        if f"CHANNEL_{channel}=OFF" in flags:
            continue
        if f"CHANNEL_{channel}=ON" in flags or any(k + "=ON" in flags for k in backends):
            result.add(name)
    return result


def permitted(key, policy):
    if key == "drive":
        return policy["storage"] and policy["files"]
    return policy[key]


def grants(profile, policy):
    request = profile.get("redirect", EMPTY)
    validate_redirect(request)
    result = {key: request[key] for key in EMPTY if request[key] and permitted(key, policy)}
    for key, channel in TARGETS.items():
        # A new selection also revokes an existing unrestricted channel.
        if channel in result or (channel == "audio" and profile.get("audio")):
            result[key] = request.get(key, "")
    if profile["clipboard"] and policy["clipboard"]:
        result["clipboard"] = True
        if policy["files"]:
            result["files"] = True
    return result


def redirect_args(profile, policy, channels):
    request = grants(profile, policy)
    args = ["-clipboard"]
    if "clipboard" in request:
        args = ["+clipboard" if "files" in request else "/clipboard:files-to:off"]
    active = request.keys() & EMPTY.keys()
    for key in active:
        if ("usb" if key == "camera" else key) not in channels:
            raise ValueError("FreeRDP 未确认支持所选外设，请检查客户端编译选项。")
    if "microphone" in active:
        source = request.get("source")
        if source and "pulse" not in channels:
            raise ValueError("指定麦克风需要 PulseAudio 支持。")
        args.append(f"/microphone:sys:pulse,dev:{source}" if source else "/microphone")
    if "printer" in active:
        queue = request.get("queue")
        args.append(f"/printer:{queue}" if queue else "/printer")
    if "drive" in active:
        args.extend(mapped_drives())
    if active & {"camera", "usb"}:
        args.append(usb_argument(request))
    return args


def usb_argument(request):
    devices = list(connected())
    addresses = []
    if "camera" in request:
        target = request.get("cameraId")
        cameras = [d for d in devices if "0e" in d.classes and (not target or d.camera_id == target)]
        if len(cameras) != 1:
            raise ValueError("请连接指定的 USB 摄像头，或在外设重定向中选择唯一设备。")
        allowed = {"0e", "01"} if "microphone" in request else {"0e"}
        if not cameras[0].classes <= allowed:
            raise ValueError("摄像头包含其他功能，请检查麦克风授权和设备类型。")
        addresses.append(cameras[0].address)
    if "usb" in request:
        matches = [d for d in devices if d.identifier == request["usb"].lower()]
        if len(matches) != 1 or matches[0].classes != {"ff"}:
            raise ValueError("请选择唯一的厂商专用 USB 外设，禁止透传输入、存储或复合设备。")
        addresses.append(matches[0].address)
    return "/usb:addr:" + "#".join(addresses)


def check_usb_access(args):
    for arg in args:
        if arg.startswith("/usb:addr:"):
            for address in arg.removeprefix("/usb:addr:").split("#"):
                bus, number = (int(part, 16) for part in address.split(":"))
                node = f"/dev/bus/usb/{bus:03d}/{number:03d}"
                if not os.access(node, os.R_OK | os.W_OK):
                    raise ValueError("USB 设备已离线或缺少读写权限，请检查连接和本机授权。")


def local_choices(key):
    if key == "queue":
        command = ["lpstat", "-p", "-d"]
    else:
        command = ["pactl", "--format=json", "list", key + "s"]
    try:
        result = subprocess.run(command, capture_output=True, timeout=2,
                                env=os.environ | {"LC_ALL": "C.UTF-8"})
        output = result.stdout.decode(errors="replace")
        choices = printer_choices(output) if key == "queue" else audio_choices(output, key == "source")
        return {name: title for name, title in choices.items() if valid_target(key, name)}
    except (OSError, subprocess.TimeoutExpired, ValueError, TypeError):
        return {}


class Results(QObject):
    ready = Signal(str, dict)


class DeviceQuery(QRunnable):
    """Keep CUPS and PipeWire timeouts off the GUI thread."""
    def __init__(self, key, callback):
        super().__init__()
        self.key = key
        self.results = Results()
        self.results.ready.connect(callback)

    def run(self):
        self.results.ready.emit(self.key, local_choices(self.key))


class TargetCheck(QObject):
    def __init__(self, box, request):
        super().__init__(box)
        self.pending = {key: request[key] for key in ("queue", "source", "sink") if request.get(key)}
        if self.pending:
            box.go.setEnabled(False)
            box.go.setText("检查外设…")
            self.missing = []
            for key in self.pending:
                QThreadPool.globalInstance().start(DeviceQuery(key, self.loaded))

    @Slot(str, dict)
    def loaded(self, key, choices):
        if self.pending.pop(key) not in choices:
            self.missing.append(NAMES[key])
        if self.pending:
            return
        box = self.parent()
        box.go.setText("连接")
        if self.missing:
            box.error.setText("找不到指定的" + "、".join(self.missing) + "，请检查设备后重新连接。")
            box.error.show()
        else:
            box.go.setEnabled(True)


class RedirectDialog(Sheet):
    def __init__(self, parent, profile, draft):
        super().__init__(parent, Qt.Dialog | Qt.FramelessWindowHint)
        self.setObjectName("redirectDialog")
        self.setWindowTitle("外设重定向")
        self.profile = profile
        self.setFixedWidth(540)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)
        heading = QHBoxLayout()
        heading.addWidget(label("外设重定向", "title"))
        heading.addStretch()
        self.refresh_button = button("刷新设备", self.refresh)
        heading.addWidget(self.refresh_button)
        layout.addLayout(heading)
        values = profile.get("redirect", EMPTY)
        policy = security(draft)
        self.boxes = {}
        self.selectors = {}
        defaults = {"sink": "系统默认输出", "source": "系统默认输入",
                    "queue": "全部打印队列", "cameraId": "自动选择单台摄像头"}
        for title, keys in (("声音", ["sink", "source"]), ("设备与存储", ["queue", "cameraId", "drive", "usb"])):
            layout.addWidget(label(title, "section"))
            group = QFrame()
            group.setObjectName("deviceGroup")
            grid = QGridLayout(group)
            grid.setContentsMargins(16, 12, 16, 12)
            grid.setSpacing(10)
            grid.setColumnStretch(1, 1)
            layout.addWidget(group)
            for row, key in enumerate(keys):
                channel = TARGETS.get(key, key)
                if channel in SWITCHES:
                    box = self.boxes[channel] = QCheckBox(SWITCHES[channel])
                    box.setChecked(values[channel])
                    grid.addWidget(box, row, 0)
                else:
                    grid.addWidget(label("扬声器" if key == "sink" else "指定 USB 外设"), row, 0)
                enabled = profile["audio"] if key == "sink" else permitted(channel, policy)
                if key == "drive":
                    self.storage = label("", "muted")
                    grid.addWidget(self.storage, row, 1)
                    self.show_storage = enabled
                else:
                    combo = self.selectors[key] = QComboBox()
                    combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
                    combo.setMinimumContentsLength(8)
                    combo.setAccessibleName(NAMES.get(key, "指定 USB 外设"))
                    grid.addWidget(combo, row, 1)
                    if key == "usb":
                        combo.setEditable(True)
                        combo.setInsertPolicy(QComboBox.NoInsert)
                        self.usb = combo.lineEdit()
                        self.usb.setPlaceholderText("厂商号:产品号，留空关闭")
                        self.usb.setText(values["usb"])
                    else:
                        combo.addItem(defaults[key], "")
                        if values.get(key):
                            combo.addItem(values[key], values[key])
                            combo.setCurrentIndex(1)
                        if channel in self.boxes:
                            combo.setEnabled(self.boxes[channel].isChecked())
                            self.boxes[channel].toggled.connect(combo.setEnabled)
                        else:
                            combo.setEnabled(enabled)
                if not enabled:
                    grid.addWidget(label("播放已关闭" if key == "sink" else "策略已禁用", "muted"), row, 2)
        self.note = label("保存后重新连接生效。带音频接口的摄像头还需允许麦克风。", "muted")
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        actions = QHBoxLayout()
        actions.addStretch()
        actions.addWidget(button("取消", self.reject))
        actions.addWidget(button("确定", self.commit, "primary"))
        layout.addLayout(actions)
        self.refresh()

    def refresh(self):
        devices = list(connected())
        usb = self.selectors["usb"]
        current = self.usb.text()
        usb.clear()
        usb.addItem("")
        for device in devices:
            if device.classes == {"ff"}:
                usb.addItem(device.identifier)
                usb.setItemData(usb.count() - 1, device.name, Qt.ToolTipRole)
        self.usb.setText(current)
        self.usb.setCursorPosition(0)
        self.storage.setText(f"可映射 {len(mapped_drives())} 个卷" if self.show_storage else "")
        self.pending = {"sink", "source", "queue"}
        self.refresh_button.setEnabled(False)
        self.loaded("cameraId", {d.camera_id: f"{d.name} · {d.port}" for d in devices
                                 if "0e" in d.classes and d.classes <= {"0e", "01"}})
        for key in self.pending:
            QThreadPool.globalInstance().start(DeviceQuery(key, self.loaded))

    @Slot(str, dict)
    def loaded(self, key, choices):
        combo = self.selectors[key]
        current = combo.currentData()
        default = combo.itemText(0)
        combo.clear()
        combo.addItem(default, "")
        if current and current not in choices:
            combo.addItem("未连接 · " + current, current)
        for name, title in choices.items():
            combo.addItem(title, name)
            combo.setItemData(combo.count() - 1, name, Qt.ToolTipRole)
        combo.setCurrentIndex(combo.findData(current))
        self.pending.discard(key)
        self.refresh_button.setEnabled(not self.pending)

    def commit(self):
        values = {key: box.isChecked() for key, box in self.boxes.items()}
        values["usb"] = self.usb.text().strip().lower()
        for key in TARGETS:
            selected = self.selectors[key].currentData()
            if selected:
                values[key] = selected
        try:
            validate_redirect(values)
        except ValueError as error:
            self.note.setText(str(error))
            return
        if values == EMPTY:
            self.profile.pop("redirect", None)
        else:
            self.profile["redirect"] = values
        self.accept()
