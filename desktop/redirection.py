"""Apply server policy before constructing any FreeRDP channel argument."""
import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QFrame, QLineEdit, QVBoxLayout, QHBoxLayout

from device_policy import security
from peripherals import connected
from usb import shared_paths
from visual import Sheet, button, label

SWITCHES = {"microphone": "麦克风", "printer": "打印机", "drive": "已挂载的 USB 存储",
            "camera": "USB 摄像头（单台）"}
EMPTY = dict.fromkeys(SWITCHES, False) | {"usb": ""}


def validate_redirect(value):
    if (not isinstance(value, dict) or value.keys() != EMPTY.keys()
            or any(type(value[k]) is not bool for k in SWITCHES)
            or not isinstance(value["usb"], str)
            or not re.fullmatch(r"(?:[a-fA-F0-9]{4}:[a-fA-F0-9]{4})?", value["usb"])):
        raise ValueError("外设设置无效，USB 标识应为四位厂商号和四位产品号。")


def capabilities(build):
    flags = set(build.split())
    result = set()
    for name, channel, backends in (
            ("microphone", "AUDIN", ("WITH_PULSE", "WITH_ALSA")),
            ("printer", "PRINTER", ("WITH_CUPS",)),
            ("usb", "URBDRC", ("WITH_LIBUSB", "WITH_LIBUSB_1_0")),
            ("drive", "DRIVE", ("WITH_CLIENT", "WITH_CHANNELS"))):
        if f"CHANNEL_{channel}=OFF" in flags or "WITH_CHANNELS=OFF" in flags:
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
    result = {key: value for key, value in request.items() if value and permitted(key, policy)}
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
    active = request.keys() - {"clipboard", "files"}
    for key in active:
        if ("usb" if key == "camera" else key) not in channels:
            raise ValueError("FreeRDP 未确认支持所选外设，请检查客户端编译选项。")
    if "microphone" in active:
        args.append("/microphone")
    if "printer" in active:
        args.append("/printer")
    if "drive" in active:
        for index, path in enumerate(shared_paths(), 1):
            args.append(f"/drive:USB{index},{path}")
    if active & {"camera", "usb"}:
        devices = list(connected())
        addresses = []
        if "camera" in active:
            cameras = [d for d in devices if "0e" in d.classes]
            if len(cameras) != 1:
                raise ValueError("摄像头重定向需要连接一台 USB 摄像头。")
            allowed = {"0e", "01"} if "microphone" in active else {"0e"}
            if not cameras[0].classes <= allowed:
                raise ValueError("摄像头包含其他功能，请检查麦克风授权和设备类型。")
            addresses.append(cameras[0].address)
        if "usb" in active:
            matches = [d for d in devices if d.identifier == request["usb"].lower()]
            if len(matches) != 1 or matches[0].classes != {"ff"}:
                raise ValueError("请选择唯一的厂商专用 USB 外设，禁止透传输入、存储或复合设备。")
            addresses.append(matches[0].address)
        args.append("/usb:addr:" + "#".join(addresses))
    return args


class RedirectDialog(Sheet):
    def __init__(self, parent, profile, draft):
        super().__init__(parent, Qt.Dialog | Qt.FramelessWindowHint)
        self.profile = profile
        self.setMinimumWidth(430)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)
        layout.addWidget(label("外设重定向", "title"))
        group = QFrame()
        group.setObjectName("deviceGroup")
        switches = QVBoxLayout(group)
        switches.setContentsMargins(14, 8, 14, 8)
        layout.addWidget(group)
        values = profile.get("redirect", EMPTY)
        policy = security(draft)
        self.boxes = {}
        for key, name in SWITCHES.items():
            suffix = "" if permitted(key, policy) else "  ·  策略已禁用"
            box = self.boxes[key] = QCheckBox(name + suffix)
            box.setChecked(values[key])
            switches.addWidget(box)
        layout.addWidget(label("指定 USB 外设" + ("" if policy["usb"] else "  ·  策略已禁用")))
        self.usb = QLineEdit(values["usb"])
        self.usb.setPlaceholderText("厂商号:产品号，留空关闭")
        layout.addWidget(self.usb)
        self.note = label("保存配置后，允许的选项将在下次连接时生效。", "muted")
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        actions = QHBoxLayout()
        actions.addWidget(button("取消", self.reject))
        actions.addWidget(button("确定", self.commit, "primary"))
        layout.addLayout(actions)

    def commit(self):
        values = {key: box.isChecked() for key, box in self.boxes.items()}
        values["usb"] = self.usb.text().strip().lower()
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
