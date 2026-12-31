"""Local, device-wide FreeRDP preferences. No user-supplied command line options."""
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import sys

from PySide6.QtCore import QIODevice, QSaveFile, QStandardPaths


@dataclass(frozen=True)
class Performance:
    mode: str = "balanced"
    dynamic: bool = True
    fonts: bool = True
    wallpaper: str = "auto"
    animations: bool = False
    retries: int = 3
    multimon: bool = False
    scale: int = 100

    def __post_init__(self):
        if type(self.multimon) is not bool or type(self.scale) is not int or self.scale not in (100, 125, 150, 175, 200):
            raise ValueError("Invalid screen configuration")
        if self.mode not in ("balanced", "quality", "fast", "limited"):
            raise ValueError("Unknown performance mode")
        if self.wallpaper not in ("auto", "on", "off"):
            raise ValueError("Invalid wallpaper setting")
        if any(type(value) is not bool for value in (self.dynamic, self.fonts, self.animations)):
            raise ValueError("Invalid display option")
        if type(self.retries) is not int or not 0 <= self.retries <= 10:
            raise ValueError("Invalid reconnect limit")

    def arguments(self, audio, h264):
        # FreeRDP 3.15 applies /network after fonts and menu-anims. Omit it
        # for custom combinations so that the user's overrides survive.
        args = ["+compression", "+heartbeat", "/cache:bitmap:on"]
        if self.mode == "quality" and self.fonts and self.animations:
            args.append("/network:lan")
        elif self.mode == "limited" and not self.fonts and not self.animations:
            args.append("/network:broadband-low")

        # Without /network or /gfx, the client negotiates its built-in codecs.
        if self.mode != "balanced":
            codecs = ["RFX"]
            if h264:
                codecs.append("AVC420")
                if self.mode == "quality":
                    codecs.append("AVC444")
            args.append("/gfx:" + ",".join(codecs))

        if self.multimon:
            args.append("/multimon")
        if self.scale != 100:
            args.extend([f"/scale-desktop:{self.scale}", "/scale-device:100"])
        args.append("+dynamic-resolution" if self.dynamic and not self.multimon else "-dynamic-resolution")
        args.append("+fonts" if self.fonts else "-fonts")
        if self.wallpaper != "auto":
            args.append("+wallpaper" if self.wallpaper == "on" else "-wallpaper")
        args.append("+menu-anims" if self.animations else "-menu-anims")
        args.append("+window-drag" if self.animations else "-window-drag")
        if self.mode == "fast":
            args.append("/frame-ack:1")
        elif self.mode == "limited":
            args.extend(["-aero", "/timeout:15000"])

        if self.retries:
            args.extend(["+auto-reconnect", f"/auto-reconnect-max-retries:{self.retries}"])
        else:
            # FreeRDP interprets a numeric limit of zero as unlimited.
            args.append("-auto-reconnect")
        if audio:
            args.append(SOUND[self.mode])
        else:
            args.append("/audio-mode:2")
        return args


PRESETS = {
    "balanced": Performance(),
    "quality": Performance("quality", wallpaper="on", animations=True),
    "fast": Performance("fast", wallpaper="off"),
    "limited": Performance("limited", fonts=False, wallpaper="off"),
}
TITLES = {"balanced": "智能均衡", "quality": "高清画质", "fast": "极速响应", "limited": "低带宽"}
SOUND = {
    "balanced": "/sound:quality:dynamic",
    "quality": "/sound:quality:high",
    "fast": "/sound:quality:dynamic,latency:50",
    "limited": "/sound:quality:dynamic",
}


def config_path():
    # deploy/preview.sh passes a private, disposable viewer directory.
    for option, value in zip(sys.argv, sys.argv[1:]):
        if option == "--viewer-file":
            state = Path(value).parent
            if state.name.startswith("thinos-preview."):
                return state / "rdp-performance.json"
    base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericConfigLocation)
    return Path(base) / "thinos" / "rdp-performance.json"


def load_performance():
    try:
        data = json.loads(config_path().read_text(encoding="utf-8"))
        return Performance(**data)
    except (OSError, TypeError, ValueError, RecursionError):
        return Performance()


def save_performance(value):
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(asdict(value), sort_keys=True).encode("ascii")
    file = QSaveFile(str(path))
    if not file.open(QIODevice.OpenModeFlag.WriteOnly):
        raise OSError(file.errorString())
    if file.write(payload) != len(payload) or not file.commit():
        raise OSError(file.errorString())
