"""Render the ThinOS Xcursor theme at the resolution of this X11 session."""
import hashlib
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPainterPathStroker, QPen, QTransform


def size_for_screen(width, height):
    short = min(width, height)
    return 56 if short >= 2000 else 36 if short >= 1400 else 28


# Coordinates and hotspots share a 28-unit canvas. First name is canonical.
SHAPES = {
    "left_ptr default arrow top_left_arrow left-arrow": (2, 2),
    "hand2 pointer hand hand1 pointing_hand pointinghand link": (10, 3),
    "xterm text ibeam vertical-text": (14, 14),
    "watch wait": (14, 14),
    "left_ptr_watch progress busy half-busy": (2, 2),
    "forbidden not-allowed no-drop crossed_circle circle dnd-none": (14, 14),
    "openhand open_hand grab dnd-move": (14, 14),
    "closedhand closed_hand grabbing": (14, 14),
    "size_hor sb_h_double_arrow h_double_arrow ew-resize col-resize split_h": (14, 14),
    "size_ver sb_v_double_arrow v_double_arrow ns-resize row-resize split_v": (14, 14),
    "size_fdiag bd_double_arrow nwse-resize": (14, 14),
    "size_bdiag fd_double_arrow nesw-resize": (14, 14),
    "left_side w-resize": (3, 14),
    "right_side e-resize": (25, 14),
    "top_side n-resize": (14, 3),
    "bottom_side s-resize": (14, 25),
    "top_left_corner nw-resize": (6, 6),
    "top_right_corner ne-resize": (22, 6),
    "bottom_left_corner sw-resize": (6, 22),
    "bottom_right_corner se-resize": (22, 22),
    "crosshair cross tcross plus": (14, 14),
    "fleur move size_all all-scroll": (14, 14),
    "help question_arrow whats_this left_ptr_help": (2, 2),
    "copy dnd-copy drag-copy": (2, 2),
    "alias dnd-link drag-link": (2, 2),
}
ANGLES = {
    "size_hor": 0, "size_ver": 90, "size_fdiag": 45, "size_bdiag": -45,
    "left_side": 0, "right_side": 0, "top_side": 90, "bottom_side": 90,
    "top_left_corner": 45, "bottom_right_corner": 45,
    "top_right_corner": -45, "bottom_left_corner": -45,
}


def polygon(*points):
    path = QPainterPath(QPointF(*points[0]))
    for point in points[1:]:
        path.lineTo(*point)
    path.closeSubpath()
    return path


def hand(name):
    pointing = name == "hand2"
    tops = {"hand2": (2, 9, 10, 12), "openhand": (4, 2, 3, 6),
            "closedhand": (9, 8, 9, 11)}[name]
    path = QPainterPath(QPointF(8, 15))
    for i, y in enumerate(tops):
        x = 8 + 4 * i
        path.lineTo(x, y + 2)
        path.cubicTo(x, y - .7, x + 4, y - .7, x + 4, y + 2)
        if i < 3:
            path.lineTo(x + 4, max(tops[i + 1] + 3, 12 if pointing else 10))
    path.cubicTo(24, 19, 23, 20, 21, 23)
    path.lineTo(21, 25)
    path.lineTo(11, 25)
    path.cubicTo(10, 21, 6, 20, 3, 14)
    path.cubicTo(1.5, 11, 5, 10, 8, 15)
    path.closeSubpath()
    return path


def outline(painter, path, fill="#111114", edge="#ffffff", width=1.45):
    painter.setBrush(QColor(fill))
    for dx, dy, extra, alpha in ((.3, 1.1, 1.5, 32), (.2, .8, .6, 78), (0, 0, 0, 255)):
        color = QColor(0, 0, 0, alpha) if extra else QColor(edge)
        painter.setPen(QPen(color, width + extra, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.drawPath(path.translated(dx, dy))


def spinner(painter, center, radius, frame):
    painter.save()
    painter.translate(center, center)
    painter.rotate(frame * 30)
    painter.setPen(Qt.NoPen)
    for i in range(12):
        painter.setBrush(QColor.fromHsv(i * 30, 210, 245))
        painter.drawPie(QRectF(-radius, -radius, 2 * radius, 2 * radius), i * 480, 496)
    painter.setPen(QPen(QColor("white"), 1))
    painter.setBrush(Qt.NoBrush)
    painter.drawEllipse(QPointF(), radius, radius)
    painter.restore()


def draw(painter, name, frame):
    if name in ("left_ptr", "left_ptr_watch", "help", "copy", "alias"):
        outline(painter, polygon((2, 2), (2, 22), (7.3, 16.9), (11, 25.2),
                                 (15, 23.4), (11.3, 15.3), (19, 15.3)))
        if name == "left_ptr_watch":
            spinner(painter, 19, 7, frame)
        elif name != "left_ptr":
            badge = QPainterPath()
            badge.addEllipse(QPointF(20, 20), 6, 6)
            outline(painter, badge, "#198553" if name == "copy" else "#1467d8", width=1)
            painter.setPen(QPen(Qt.white, 1.5, Qt.SolidLine, Qt.RoundCap))
            if name == "help":
                mark = QPainterPath(QPointF(18, 18.5))
                mark.cubicTo(18, 15, 24, 16, 21, 19.5)
                mark.lineTo(20, 21)
                painter.setBrush(Qt.NoBrush)
                painter.drawPath(mark)
                painter.drawPoint(20, 23)
            else:
                if name == "alias":
                    painter.drawLine(17, 23, 23, 17)
                start = 23 if name == "alias" else 20
                painter.drawLine(17, 40 - start, 23, 40 - start)
                painter.drawLine(start, 17, start, 23)
    elif name == "watch":
        spinner(painter, 14, 11, frame)
    elif name in ("hand2", "openhand", "closedhand"):
        outline(painter, hand(name), "#ffffff", "#161619", 1.5)
        painter.setPen(QPen(QColor("#38383a"), 1, Qt.SolidLine, Qt.RoundCap))
        for x in (12, 16, 20):
            painter.drawLine(x, 16, x, 20)
    elif name == "forbidden":
        ring = QPainterPath()
        ring.addEllipse(QPointF(14, 14), 11, 11)
        ring.addEllipse(QPointF(14, 14), 7.5, 7.5)
        slash = polygon((6, 8.5), (8.5, 6), (22, 19.5), (19.5, 22))
        outline(painter, ring.united(slash), "#eb3434", width=1.15)
    elif name in ANGLES or name == "fleur":
        arrow = polygon((2, 14), (8, 8.5), (8, 12.5), (20, 12.5), (20, 8.5),
                        (26, 14), (20, 19.5), (20, 15.5), (8, 15.5), (8, 19.5))
        rotation = QTransform().translate(14, 14).rotate(ANGLES.get(name, 90)).translate(-14, -14)
        rotated = rotation.map(arrow)
        outline(painter, arrow.united(rotated) if name == "fleur" else rotated)
    else:
        path = QPainterPath()
        path.moveTo(14, 4)
        path.lineTo(14, 24)
        if name == "xterm":
            for y in (4, 24):
                path.moveTo(10, y)
                path.lineTo(18, y)
        else:
            path.moveTo(4, 14)
            path.lineTo(24, 14)
        outline(painter, QPainterPathStroker(QPen(Qt.black, 2.8)).createStroke(path).simplified(), width=1.2)


def render(name, size, frame):
    image = QImage(size * 3, size * 3, QImage.Format_ARGB32_Premultiplied)
    image.fill(Qt.transparent)
    with QPainter(image) as painter:
        painter.setRenderHint(QPainter.Antialiasing)
        painter.scale(image.width() / 28, image.height() / 28)
        draw(painter, name, frame)
    scaled = image.scaled(size, size, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    return bytes(scaled.constBits())


def build(folder, size):
    folder.mkdir(parents=True)
    # Xcursor TOC entries point to image headers followed by premultiplied ARGB.
    kind = 0xfffd0002
    for names, (x, y) in SHAPES.items():
        name, *aliases = names.split()
        count = 12 if name in ("watch", "left_ptr_watch") else 1
        data = bytearray(struct.pack("<4I", 0x72756358, 16, 0x10000, count))
        for i in range(count):
            offset = 16 + count * 12 + i * (36 + 4 * size * size)
            data.extend(struct.pack("<3I", kind, size, offset))
        for i in range(count):
            data.extend(struct.pack("<9I", 36, kind, size, 1, size, size,
                                    round(x * size / 28), round(y * size / 28), 65))
            data.extend(render(name, size, i))
        (folder / name).write_bytes(data)
        for alias in aliases:
            (folder / alias).write_bytes(data)


def configure(own_display):
    try:
        size = 28
        if os.path.exists("/usr/bin/xdpyinfo"):
            info = subprocess.run(["xdpyinfo"], capture_output=True, timeout=2)
            match = re.search(rb"dimensions:\s+(\d+)x(\d+)", info.stdout)
            if match:
                size = size_for_screen(*map(int, match.groups()))
        import runpy
        prefs = runpy.run_path(str(Path(__file__).with_name("system_preferences.py")))["read"]()
        size = prefs.get("cursor") or size
        revision = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]
        cache = Path.home() / ".cache/thinos/cursors"
        base = cache / f"{revision}-{size}"
        if not base.exists():
            cache.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=cache) as tmp:
                theme = Path(tmp) / "theme"
                build(theme / "ThinOS/cursors", size)
                try:
                    theme.rename(base)
                except OSError:
                    if not base.is_dir():
                        raise
        paths = os.environ.get("XCURSOR_PATH", "~/.icons:/usr/share/icons:/usr/share/pixmaps")
        os.environ.update(XCURSOR_PATH=f"{base}:{paths}", XCURSOR_THEME="ThinOS", XCURSOR_SIZE=str(size))
        if own_display:
            resources = f"Xcursor.theme: ThinOS\nXcursor.size: {size}\n"
            subprocess.run(["xrdb", "-merge", "-nocpp"], input=resources.encode(), check=True, timeout=2)
            subprocess.run(["xsetroot", "-xcf", base / "ThinOS/cursors/left_ptr", str(size)],
                           check=True, timeout=2)
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"Cursor theme: {exc}", file=sys.stderr)
