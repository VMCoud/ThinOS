"""ThinOS native stream settings. Generate only fixed, typed switches."""
from pathlib import Path
import os
import sys
import unicodedata

from PySide6.QtCore import QProcessEnvironment

PRESETS = {
    "节能模式": (1280, 720, 30, 5000, "H.264"),
    "办公桌面": (1920, 1080, 30, 10000, "H.264"),
    "智能均衡": (1920, 1080, 60, 20000, "auto"),
    "极速响应": (1920, 1080, 120, 40000, "auto"),
    "高清流畅": (2560, 1440, 60, 35000, "auto"),
    "极致画质": (3840, 2160, 60, 80000, "HEVC"),
}
CODECS = ("auto", "H.264", "HEVC", "AV1")
DECODERS = ("auto", "hardware", "software")
LIMITS = {"width": (640, 7680), "height": (360, 4320), "fps": (15, 240), "bitrate": (500, 150000)}
TOGGLES = {
    "vsync": "vsync", "pacing": "frame-pacing", "stats": "performance-overlay",
    "absoluteMouse": "absolute-mouse", "multiController": "multi-controller",
    "hdr": "hdr", "yuv444": "yuv444",
}
FLAGS = {*TOGGLES, "audio", "reconnect"}


def preset(name):
    width, height, fps, bitrate, codec = PRESETS[name]
    return dict(width=width, height=height, fps=fps, bitrate=bitrate, codec=codec,
                vsync=name != "极速响应", pacing=name != "极速响应", hdr=False, yuv444=False)


def defaults():
    return dict(app="Desktop", decoder="auto", stats=False, absoluteMouse=True,
                multiController=True, audio=True, reconnect=True, **preset("智能均衡"))


def valid_app(name):
    return (isinstance(name, str) and 1 <= len(name) <= 128 and name == name.strip()
            and not name.startswith("-") and not any(
                unicodedata.category(c) in {"Cc", "Cs", "Zl", "Zp"} or
                c in "\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"
                for c in name))


def validate(options):
    if not isinstance(options, dict) or options.keys() != defaults().keys():
        raise ValueError("Moonlight 设置字段无效")
    if not valid_app(options["app"]):
        raise ValueError("请填写有效的串流应用名称")
    for key, (low, high) in LIMITS.items():
        value = options[key]
        if type(value) is not int or not low <= value <= high:
            raise ValueError("请检查串流分辨率、帧率和码率")
    if options["width"] % 2 or options["height"] % 2:
        raise ValueError("串流宽度和高度必须为偶数")
    if options["codec"] not in CODECS or options["decoder"] not in DECODERS:
        raise ValueError("串流编码或解码方式无效")
    if any(type(options[k]) is not bool for k in FLAGS):
        raise ValueError("串流开关无效")
    if options["hdr"] and options["codec"] == "H.264":
        raise ValueError("HDR 需要 HEVC、AV1 或自动编码")


def arguments(host, options):
    validate(options)
    args = ["stream", host, options["app"], "--audio" if options["audio"] else "--no-audio",
            "--resolution", f"{options['width']}x{options['height']}", "--fps", str(options["fps"]),
            "--bitrate", str(options["bitrate"]), "--video-codec", options["codec"],
            "--video-decoder", options["decoder"]]
    for key, name in TOGGLES.items():
        args.append(("--" if options[key] else "--no-") + name)
    return args


def client():
    path = Path(__file__).resolve().parents[1] / "thinos-stream"
    if path.is_file() and os.access(path, os.X_OK):
        return str(path)
    raise ValueError("未找到 ThinOS 串流引擎，请检查发布包和执行权限。")


ERRORS = {
    64: "串流参数无效。",
    65: "配对验证失败，请核对主机地址并重新配对。",
    66: "主机未发布该应用，请重新读取应用列表。",
    67: "主机正在运行其他应用，请在主机上结束后重试。",
    68: "视频格式或解码器不兼容，请尝试自动解码或 H.264。",
    69: "Sunshine 拒绝了请求，请检查主机状态。",
    71: "无法初始化显示或音频设备，请检查驱动。",
    72: "当前 X11 串流仅支持 SDR，请关闭 HDR 后连接。",
    73: "无法读写本机配对身份，请检查账户目录权限。",
    75: "连接中断，请检查网络及 Sunshine 主机状态。",
}


def environment():
    env = QProcessEnvironment.systemEnvironment()
    # The same identity must be used for pair, list and stream.
    for option, value in zip(sys.argv, sys.argv[1:]):
        if option == "--viewer-file" and Path(value).parent.name.startswith("thinos-preview."):
            env.insert("XDG_CONFIG_HOME", str(Path(value).parent / "moonlight"))
    return env
