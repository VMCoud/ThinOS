"""Device artwork and controls. All geometry is in Qt logical pixels."""
from __future__ import annotations

from html import escape
import random

from PySide6.QtCore import QDateTime, QLocale, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor, QFont, QFontMetrics, QIcon, QLinearGradient, QPainter, QPainterPath,
    QPen, QPixmap, QPolygonF, QRadialGradient,
)
from PySide6.QtWidgets import QLabel, QPushButton, QWidget

ACCENT = "#478cff"
INK = "#f1f6ff"
SOFT = "#abc0e2"
BASE = "#070e20"
ALIGN = Qt.AlignmentFlag
CENTER = ALIGN.AlignCenter
LEFT = ALIGN.AlignLeft | ALIGN.AlignVCenter
NONE = Qt.PenStyle.NoPen

STYLE = """
QWidget { color: #f1f6ff; font-size: 15px; }
QDialog, QMessageBox { background: #0e1b34; }
QFrame#panel, QListWidget { background: #0e1b34; border: 1px solid #233755; border-radius: 16px; }
QLabel#muted { color: #abc0e2; font-size: 14px; }
QLabel#error { color: #ffc28d; font-size: 14px; }
QLabel#title { font-size: 24px; font-weight: 600; }
QLabel#section { font-size: 18px; font-weight: 600; }
QLabel#online { color: #a8dacf; font-size: 14px; }
QPushButton, QComboBox, QLineEdit, QSpinBox {
    background: #142644; border: 1px solid #324c70; border-radius: 9px;
    padding: 0px 13px; min-height: 40px;
}
QPushButton:hover, QComboBox:hover { background: #20395e; border-color: #6199ed; }
QPushButton:pressed { background: #0b1a35; }
QPushButton#primary { color: white; background: #2464d7; border: 1px solid #478cff; font-weight: 600; }
QPushButton#primary:hover { background: #2d73ed; }
QPushButton#primary:pressed { background: #1e52ae; }
QPushButton#danger { color: #ffadaf; background: #2a1e32; border-color: #613545; }
QPushButton#danger:hover { background: #462334; }
QPushButton:focus, QComboBox:focus, QLineEdit:focus, QSpinBox:focus,
QPushButton#primary:focus, QPushButton#danger:focus, QListWidget:focus {
    border: 2px solid #9bcaff;
}
QPushButton:disabled, QPushButton#primary:disabled, QComboBox:disabled,
QCheckBox:disabled { color: #7b91b2; background: #101d34; border-color: #1e3455; }
QLineEdit, QSpinBox, QComboBox { background: #09152c; selection-background-color: #24549a; }
QListWidget { padding: 6px; outline: 0; }
QListWidget::item { min-height: 46px; padding: 0 10px; border-radius: 8px; }
QListWidget::item:hover { background: #1a2d4d; }
QListWidget::item:selected { background: #214780; color: white; }
QComboBox QAbstractItemView { background: #132543; selection-background-color: #234780; }
QCheckBox { spacing: 9px; padding: 5px 2px; }
QCheckBox:focus { color: #90caff; text-decoration: underline; }
QScrollBar:vertical { background: #0e1b34; width: 9px; }
QScrollBar::handle:vertical { background: #37527d; border-radius: 4px; min-height: 28px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QToolTip { background: #132749; border: 1px solid #34527a; color: white; }
"""


LIGHT_STYLE = STYLE + """
QWidget { color: #142a50; }
QDialog, QMessageBox, QFrame#panel, QListWidget { background: #ffffff; border-color: #c1d4ed; }
QLabel#muted { color: #435e80; }
QLabel#error { color: #9c3b13; }
QLabel#online { color: #09634d; }
QPushButton, QComboBox, QLineEdit, QSpinBox {
    background: #f6faff; border-color: #a5bddb; selection-color: white;
}
QPushButton:hover, QComboBox:hover, QListWidget::item:hover { background: #dfedff; }
QPushButton:pressed { background: #c5ddff; }
QPushButton#danger { color: #a01e31; background: #fff2f3; border-color: #efb9c3; }
QPushButton#danger:hover { background: #ffdee3; }
QPushButton:focus, QComboBox:focus, QLineEdit:focus, QSpinBox:focus,
QPushButton#primary:focus, QPushButton#danger:focus, QListWidget:focus { border-color: #1655b9; }
QPushButton:disabled, QPushButton#primary:disabled, QComboBox:disabled,
QCheckBox:disabled { color: #647591; background: #edf2fa; border-color: #d6e0ef; }
QComboBox QAbstractItemView { background: white; selection-color: white; }
QCheckBox:focus { color: #164ca6; }
QScrollBar:vertical { background: #f0f5fc; }
QScrollBar::handle:vertical { background: #7791b7; }
"""


def label(text="", role=""):
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setObjectName(role)
    return widget


def font(size, weight=QFont.Weight.Normal):
    f = QFont()
    f.setFamilies(["Segoe UI", "Noto Sans CJK SC", "Microsoft YaHei UI", "DejaVu Sans"])
    f.setPixelSize(round(size))
    f.setWeight(weight)
    return f


def button(text, action, role="", glyph=""):
    widget = QPushButton(text)
    widget.setObjectName(role)
    widget.setCursor(Qt.CursorShape.PointingHandCursor)
    if glyph:
        widget.setIcon(icon(glyph))
        widget.setIconSize(QSize(19, 19))
    widget.clicked.connect(action)
    return widget


def stroke(color, width):
    return QPen(QColor(color), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin)


def poly(points):
    return QPolygonF([QPointF(*p) for p in points])


def icon(kind):
    pic = QPixmap(48, 48)
    pic.fill(Qt.GlobalColor.transparent)
    with QPainter(pic) as p:
        p.scale(2, 2)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(stroke("#5793dc", 1.8))
        if kind == "lock":
            p.drawRoundedRect(QRectF(4, 10, 16, 12), 3, 3)
            p.drawArc(QRectF(7, 2, 10, 12), 0, 180 * 16)
            p.drawLine(7, 8, 7, 10)
            p.drawLine(17, 8, 17, 10)
            p.drawLine(12, 15, 12, 17)
        elif kind == "add":
            p.drawLine(4, 12, 20, 12)
            p.drawLine(12, 4, 12, 20)
        elif kind in ("prev", "next"):
            x = 15 if kind == "prev" else 9
            p.drawPolyline(poly([(x, 5), (24-x, 12), (x, 19)]))
        elif kind == "desktop":
            p.drawRoundedRect(QRectF(2, 4, 20, 14), 2, 2)
            p.drawLine(12, 18, 12, 21)
            p.drawLine(7, 21, 17, 21)
    return QIcon(pic)


def draw_brand_mark(p):
    p.setPen(NONE)
    for coords, a, b in [
        ([(1, 10), (15, 10), (24, 26), (17, 38)], "#9ae8ff", "#3186ff"),
        ([(17, 38), (24, 26), (40, 26), (33, 38)], "#2455c3", "#102c95"),
        ([(14, 24), (25, 5), (40, 5), (28, 24)], "#80caff", "#2967fa"),
    ]:
        grad = QLinearGradient(15, 5, 26, 35)
        grad.setColorAt(0, QColor(a))
        grad.setColorAt(1, QColor(b))
        p.setBrush(grad)
        p.drawPolygon(poly(coords))


def session_icon(kind):
    """Draw at twice the logical size so fractional display scales stay sharp."""
    pic = QPixmap(48, 48)
    pic.fill(Qt.transparent)
    with QPainter(pic) as p:
        p.setRenderHint(QPainter.Antialiasing)
        if kind == "brand":
            p.scale(1.15, 1.15)
            draw_brand_mark(p)
            return QIcon(pic)
        p.scale(2, 2)
        p.setPen(stroke("#d83241" if kind == "power" else "#24344a", 1.85))
        if kind in ("minus", "plus"):
            p.drawLine(5, 12, 19, 12)
            if kind == "plus":
                p.drawLine(12, 5, 12, 19)
        elif kind in ("sound", "muted"):
            p.drawPolygon(poly([(2, 9), (6, 9), (11, 5), (11, 19), (6, 15), (2, 15)]))
            if kind == "muted":
                p.drawLine(16, 10, 21, 15)
                p.drawLine(16, 15, 21, 10)
            else:
                for r in (6, 10):
                    p.drawArc(QRectF(11-r, 12-r, 2*r, 2*r), -40*16, 80*16)
        elif kind == "info":
            p.drawEllipse(QPointF(12, 12), 9, 9)
            p.drawLine(12, 11, 12, 16)
            p.drawPoint(QPointF(12, 7.7))
        elif kind == "home":
            p.drawPolygon(poly([(3, 10), (12, 3), (21, 10), (21, 20), (14.5, 20),
                                (14.5, 14), (9.5, 14), (9.5, 20), (3, 20)]))
        elif kind == "power":
            p.drawArc(QRectF(3.5, 4, 17, 17), 132*16, 276*16)
            p.drawLine(12, 2, 12, 11)
    return QIcon(pic)


class Brand(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(162, 48)
        self.setAccessibleName("ThinOS")

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            draw_brand_mark(p)
            p.setFont(font(28, QFont.Weight.DemiBold))
            p.setPen(self.palette().windowText().color())
            p.drawText(QRectF(51, 0, 111, 48), LEFT, "ThinOS")


def background(size, dpr, horizon, light=False):
    """Cache the atmosphere rather than re-rendering it on every clock tick."""
    w, h = size.width(), size.height()
    pic = QPixmap(size * dpr)
    pic.setDevicePixelRatio(dpr)
    base = QColor("#eaf3ff" if light else BASE)
    pic.fill(base)
    with QPainter(pic) as p:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not horizon:
            return pic

        def glow(x, y, rx, ry, rgb, intensity):
            if light:
                intensity //= 4
            p.save()
            p.translate(x, y)
            p.scale(rx, ry)
            g = QRadialGradient(0, 0, 1)
            for t, a in [(0, intensity), (.42, int(intensity * .51)), (1, 0)]:
                g.setColorAt(t, QColor(*rgb, a))
            p.fillRect(QRectF(-1, -1, 2, 2), g)
            p.restore()

        glow(.49*w, horizon, .75*w, 1.28*horizon, (17, 67, 149), 156)
        glow(.72*w, horizon, .42*w, .76*horizon, (34, 79, 211), 88)
        rng = random.Random(27)
        p.setPen(NONE)
        for _ in range(int(w * horizon / 2300)):
            x, y = rng.random()*w, rng.random()*horizon
            radius = rng.uniform(.35, 1.12)
            p.setBrush(QColor(196, 221, 255, rng.randrange(38, 145)))
            p.drawEllipse(QPointF(x, y), radius, radius)

        rise = min(horizon*.41, w*.087)
        # Fine strands of the aurora lift away from the horizon at the edges.
        for side in (0, 1):
            p.save()
            if side:
                p.translate(w, 0)
                p.scale(-1, 1)
            for j in range(52):
                t = j / 51
                path = QPainterPath(QPointF(-5, horizon - rise*(1.56 + t*.92 - side*.68)))
                path.cubicTo(w*.16, horizon + rise*(.79 - 1.23*t),
                             w*.23, horizon - rise*(.52 - t*.46), w*.44, horizon)
                p.setPen(stroke(QColor(61, 151, 255, int(4 + 17*t**5)), 1.1))
                p.drawPath(path)
            p.restore()

        glow(.5*w, horizon, .44*w, .36*horizon, (18, 99, 255), 164)
        edge = QPainterPath(QPointF(0, horizon + rise))
        edge.quadTo(w*.5, horizon - rise, w, horizon + rise)
        for width, alpha in [(76, 9), (40, 17), (19, 35), (8, 54), (3, 95)]:
            p.setPen(stroke(QColor(65, 146, 255, alpha), width))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(edge)
        ground = QPainterPath(edge)
        ground.lineTo(w, h)
        ground.lineTo(0, h)
        g = QLinearGradient(0, horizon, 0, horizon + rise*1.65)
        g.setColorAt(0, QColor("#bfdcff" if light else "#11336b"))
        g.setColorAt(.24, QColor("#d6eaff" if light else "#0b1c3c"))
        g.setColorAt(1, base)
        p.fillPath(ground, g)
        rim = QLinearGradient(0, 0, w, 0)
        for pos, color in [(0, "#163378"), (.25, "#4387f8"), (.5, "#ceefff"),
                           (.75, "#4387f8"), (1, "#163378")]:
            rim.setColorAt(pos, QColor(color))
        p.setPen(QPen(rim, 1.45))
        p.drawPath(edge)
        glow(.5*w, horizon, .25*w, 11, (138, 212, 255), 130)
    return pic


class Clock(QWidget):
    def __init__(self):
        super().__init__()
        self.locale_cn = QLocale(QLocale.Language.Chinese)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(1000)
        self.value = ""
        self.tick()

    def tick(self):
        now = QDateTime.currentDateTime()
        value = now.toString("HH:mm")
        date = self.locale_cn.toString(now.date(), "M月d日  dddd")
        if (value, date) != (self.value, getattr(self, "date", "")):
            self.value, self.date = value, date
            self.setAccessibleName(value + " " + date)
            self.update()

    def paintEvent(self, event):
        with QPainter(self) as p:
            h, w = self.height(), self.width()
            scale = min(1.42, max(.84, h/240))
            p.setFont(font(98*scale, QFont.Weight.Light))
            p.setPen(self.palette().windowText().color())
            p.drawText(QRectF(0, h*.46 - 66*scale, w, 110*scale), CENTER, self.value)
            p.setFont(font(17*scale))
            p.setPen(QColor("#324e75" if self.window().property("light") else "#c7defe"))
            p.drawText(QRectF(0, h*.46 + 39*scale, w, 32*scale), CENTER, self.date)


def monitor(p, x, y, width):
    p.save()
    p.translate(x, y)
    p.scale(width/72, width/72)
    p.setPen(NONE)
    p.setBrush(QColor("#6195e5"))
    p.drawRoundedRect(QRectF(32, 41, 8, 10), 1, 1)
    p.setBrush(QColor("#a2cbff"))
    p.drawRoundedRect(QRectF(21, 50, 30, 3), 1.5, 1.5)
    g = QLinearGradient(0, 0, 65, 42)
    g.setColorAt(0, QColor("#2255ca"))
    g.setColorAt(1, QColor("#0c205a"))
    p.setBrush(g)
    p.setPen(stroke("#97ceff", 2))
    p.drawRoundedRect(QRectF(1, 1, 70, 42), 5, 5)
    p.setPen(NONE)
    for shift, c1, c2 in [(3, "#6cdbff", "#3477ff"), (9, "#499fff", "#214ed2")]:
        path = QPainterPath(QPointF(3, 28+shift))
        path.cubicTo(31, 39+shift, 40, 2+shift, 69, 7+shift)
        path.lineTo(69, 38)
        path.quadTo(69, 41, 65, 41)
        path.lineTo(7, 41)
        path.quadTo(3, 41, 3, 37)
        path.closeSubpath()
        g = QLinearGradient(0, 12, 68, 41)
        g.setColorAt(0, QColor(c1))
        g.setColorAt(1, QColor(c2))
        p.fillPath(path, g)
    p.restore()


class EmptyArt(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(158, 115)

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setOpacity(.48)
            monitor(p, 55, 4, 98)
            p.setOpacity(1)
            monitor(p, 5, 26, 110)


class Card(QPushButton):
    moveRequested = Signal(int, int)

    def __init__(self, profile, default):
        super().__init__()
        self.probe = None
        self.host_status = ""
        self.streaming = False
        self.profile = profile
        self.default = default
        self.host = (f"{profile['host']}  ·  {profile['moonlight']['app']}" if "moonlight" in profile
                     else f"{profile['host']}:{profile['port']}")
        name = profile["name"] + ("，默认桌面" if default else "")
        self.setAccessibleName("连接 " + name + "，" + self.host)
        self.setToolTip(f"<qt>{escape(profile['name'])}<br>{escape(self.host)}</qt>")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumHeight(135)

    @property
    def status(self):
        return "串流中" if self.streaming else self.host_status

    def set_status(self, text):
        self.host_status = text
        self.update()

    def keyPressEvent(self, event):
        key = event.key()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
            return
        offsets = {Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0),
                   Qt.Key.Key_Up: (0, -1), Qt.Key.Key_Down: (0, 1)}
        if key in offsets:
            self.moveRequested.emit(*offsets[key])
            return
        super().keyPressEvent(event)

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            w, h = self.width(), self.height()
            if not self.isEnabled():
                p.setOpacity(.53)
            active = self.isEnabled() and (self.hasFocus() or self.underMouse())
            bg = QLinearGradient(0, 0, w, h)
            if self.window().property("light"):
                top, bottom = ("#ffffff", "#dbeaff") if active else ("#ffffff", "#f6faff")
                border = "#2464d7" if active else "#b3c9e6"
                ink, soft = "#142a50", "#435e80"
            else:
                top, bottom = ("#1a4079", "#102449") if active else ("#142746", "#0d1a33")
                border = "#7abaff" if active else "#283d60"
                ink, soft = INK, SOFT
            bg.setColorAt(0, QColor(top))
            bg.setColorAt(1, QColor(bottom))
            p.setBrush(bg)
            p.setPen(stroke(border, 2 if active else 1))
            p.drawRoundedRect(QRectF(2, 2, w-4, h-4), 17, 17)
            if self.isDown():
                p.translate(0, 2)
            unit = min(1.35, h/175, w/317)
            pad = round(24*unit)
            monitor(p, pad, pad, 54*unit)
            p.setPen(QColor(soft))
            p.setFont(font(max(12, 14*unit), QFont.Weight.DemiBold))
            p.drawText(QRectF(pad+66*unit, pad, w-2*pad-66*unit, 25), LEFT,
                       (self.status or "Moonlight") if "moonlight" in self.profile else "RDP")
            if self.default:
                badge = QRectF(w-pad-56, pad, 56, 25)
                p.setPen(NONE)
                p.setBrush(QColor("#1b4784"))
                p.drawRoundedRect(badge, 7, 7)
                p.setPen(QColor("#c4e4ff"))
                p.setFont(font(13, QFont.Weight.DemiBold))
                p.drawText(badge, CENTER, "默认")
            for text, size, color, offset, weight in [
                (self.profile["name"], max(18, 22*unit), ink, 59, QFont.Weight.DemiBold),
                (self.host, max(14, 15*unit), soft, 29, QFont.Weight.Normal),
            ]:
                f = font(size, weight)
                p.setFont(f)
                p.setPen(QColor(color))
                rect = QRectF(pad, h-pad-offset*unit, w-2*pad-49*unit, 31*unit)
                p.drawText(rect, LEFT, QFontMetrics(f).elidedText(
                    text, Qt.TextElideMode.ElideRight, int(rect.width())))
            p.translate(w-pad-19*unit, h-pad-24*unit)
            p.scale(unit, unit)
            p.setBrush(QColor(ACCENT if active else "#1d3355"))
            p.setPen(NONE)
            p.drawEllipse(QPointF(), 19, 19)
            p.setPen(stroke(INK if active else "#adcbfa", 2))
            p.drawLine(-8, 0, 8, 0)
            p.drawPolyline(poly([(1, -7), (8, 0), (1, 7)]))
