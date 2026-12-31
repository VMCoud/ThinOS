"""Permissions for the local launcher. Linux still authorizes device operations."""

LABELS = {
    "wifi": "连接 Wi-Fi", "network": "管理网络、网卡和 IP",
    "audio": "扬声器和音量", "microphone": "麦克风",
    "display": "显示设置", "bluetooth": "蓝牙",
    "input": "鼠标和键盘", "idle": "自动息屏与保持唤醒",
    "shutdown": "关机", "reboot": "重启", "suspend": "挂起", "hibernate": "休眠",
}
DEFAULTS = {key: key in {"wifi", "audio", "microphone", "display", "shutdown", "reboot"}
            for key in LABELS}


SECURITY_LABELS = {
    "scrcpy": "Android 投屏与控制",
    "peripherals": "查看外部设备", "storage": "使用 USB 存储",
    "printing": "管理本机打印机", "preview": "预览本机摄像头",
    "hardware": "查看硬件信息", "monitor": "查看性能监控",
    "clipboard": "共享 RDP 剪贴板", "files": "RDP 文件传输",
    "microphone": "重定向麦克风", "printer": "重定向打印机",
    "camera": "重定向 USB 摄像头", "usb": "重定向指定 USB 外设",
}
SECURITY = {key: key in {"hardware", "monitor", "clipboard", "peripherals", "scrcpy"}
            for key in SECURITY_LABELS}


def security(config):
    if config is None:
        return dict.fromkeys(SECURITY, False)
    return SECURITY | config.get("securityPolicy", {})


def viewer_policy(config):
    return permissions(config) | {"security": security(config)}


def permissions(config):
    if config is None:
        return dict.fromkeys(LABELS, False)
    return config.get("devicePolicy", DEFAULTS).copy()
