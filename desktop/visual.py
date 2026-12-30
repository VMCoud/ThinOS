"""Device artwork and controls. All geometry is in Qt logical pixels."""
from __future__ import annotations

from html import escape
from string import Template

from PySide6.QtCore import QDateTime, QLocale, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor, QFont, QFontMetrics, QIcon, QLinearGradient, QPainter, QPainterPath,
    QPalette, QPen, QPixmap, QPolygonF,
)
from PySide6.QtWidgets import QLabel, QProxyStyle, QPushButton, QStyle, QWidget

ALIGN = Qt.AlignmentFlag
CENTER = ALIGN.AlignCenter
LEFT = ALIGN.AlignLeft | ALIGN.AlignVCenter
NONE = Qt.PenStyle.NoPen

LIGHT = dict(
    base="#f5f5f7", panel="#ffffff", ink="#1d1d1f", muted="#53545c", rule="#d8d8df",
    control="#ffffff", field="#f8f8fa", border="#c8c8ce", hover="#e8f2ff", pressed="#d5e7ff",
    accent="#0066cc", focus="#007aff", track="#c5c5cc", disabled="#81818a",
    danger="#bb2520", warning="#9b4200", danger_bg="#ffefee", danger_hover="#ffdad7",
    success="#08784b", teal="#008580",
)
DARK = dict(
    base="#1c1c1e", panel="#2c2c2e", ink="#f5f5f7", muted="#c2c2cb", rule="#454549",
    control="#3a3a3c", field="#222224", border="#59595e", hover="#394c67", pressed="#285080",
    accent="#72b7ff", focus="#55aaff", track="#626267", disabled="#909097",
    danger="#ff938d", warning="#ffba74", danger_bg="#502f31", danger_hover="#703638",
    success="#63db96", teal="#53d8ce",
)


def colors(light):
    return LIGHT if light else DARK


CONTROLS = Template("""
QWidget { color: $ink; font-size: 15px; }
QDialog, QMessageBox { background: $base; }
QFrame#panel, QListWidget { background: $panel; border: 1px solid $rule; border-radius: 17px; }
QScrollArea#settingsScroll, QWidget#settingsPage { background: transparent; }
QSlider::groove:horizontal { height: 5px; background: $track; border-radius: 2px; }
QSlider::sub-page:horizontal { background: $focus; border-radius: 2px; }
QSlider::handle:horizontal {
    width: 16px; margin: -7px 0; background: white; border: 1px solid $border; border-radius: 9px;
}
QSlider::sub-page:horizontal:disabled { background: $disabled; }
QProgressBar { background: $track; border: none; border-radius: 3px; text-align: center; }
QProgressBar::chunk { background: $teal; border-radius: 3px; }
QLabel#muted { color: $muted; font-size: 14px; }
QLabel#error { color: $warning; font-size: 14px; }
QLabel#title { font-size: 24px; font-weight: 600; }
QLabel#section { font-size: 18px; font-weight: 600; }
QLabel#online { color: $success; font-size: 14px; }
QPushButton, QComboBox, QLineEdit, QSpinBox {
    background: $control; border: 1px solid $border; border-radius: 10px;
    padding: 0px 13px; min-height: 40px;
}
QPushButton:hover, QComboBox:hover { background: $hover; border-color: $focus; }
QPushButton:pressed { background: $pressed; }
QPushButton#primary {
    color: white; background: qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #0879ed,stop:1 #0063d1);
    border: 1px solid #0066d6; font-weight: 600;
}
QPushButton#primary:hover { background: #0064ce; }
QPushButton#primary:pressed { background: #0055b3; }
QPushButton#danger { color: $danger; background: $danger_bg; border-color: $rule; }
QPushButton#danger:hover { background: $danger_hover; }
QPushButton:focus, QComboBox:focus, QLineEdit:focus, QSpinBox:focus,
QPushButton#danger:focus, QListWidget:focus { border: 2px solid $focus; }
QPushButton#primary:focus { border: 2px solid #89c9ff; }
QLineEdit, QSpinBox, QComboBox {
    background: $field; selection-background-color: #0066d6; selection-color: white;
}
QPushButton:disabled, QPushButton#primary:disabled, QPushButton#danger:disabled,
QComboBox:disabled, QLineEdit:disabled, QSpinBox:disabled {
    color: $disabled; background: $base; border-color: $rule;
}
QListWidget { padding: 6px; outline: 0; }
QListWidget::item { min-height: 46px; padding: 0 10px; border-radius: 9px; }
QListWidget::item:hover { background: $hover; }
QListWidget::item:selected { background: #0066d6; color: white; }
QComboBox QAbstractItemView { background: $panel; selection-background-color: #0066d6; selection-color: white; }
QCheckBox { spacing: 9px; padding: 5px 2px; }
QCheckBox:focus { color: $accent; text-decoration: underline; }
QCheckBox:disabled { color: $disabled; }
QCheckBox::indicator { width: 34px; height: 20px; }
QComboBox::drop-down, QSpinBox::up-button, QSpinBox::down-button {
    border: none; width: 22px; margin-right: 3px;
}
/* A quarter turn at the tip draws an arrow in the current theme. */
QComboBox::down-arrow, QSpinBox::down-arrow {
    width: 10px; height: 5px;
    background: qconicalgradient(cx:0.5, cy:1, angle:45, stop:0 $muted, stop:0.25 $muted,
                                stop:0.251 transparent, stop:0.999 transparent);
}
QSpinBox::up-arrow {
    width: 10px; height: 5px;
    background: qconicalgradient(cx:0.5, cy:0, angle:225, stop:0 $muted, stop:0.25 $muted,
                                stop:0.251 transparent, stop:0.999 transparent);
}
QScrollBar:vertical { background: transparent; width: 9px; }
QScrollBar::handle:vertical { background: $track; border-radius: 4px; min-height: 28px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QToolTip { background: $panel; border: 1px solid $border; color: $ink; padding: 4px; }
""")
STYLE = CONTROLS.substitute(LIGHT)
DARK_STYLE = CONTROLS.substitute(DARK)


class DesktopStyle(QProxyStyle):
    def drawPrimitive(self, element, option, painter, widget=None):
        if element != QStyle.PE_IndicatorCheckBox or option.state & QStyle.State_NoChange:
            return super().drawPrimitive(element, option, painter, widget)
        checked = bool(option.state & QStyle.State_On)
        theme = colors(option.palette.windowText().color().lightness() < 128)
        track = "#007aff" if checked else theme["track"]
        bounds = QRectF(option.rect)
        radius = bounds.height() / 2
        center = bounds.right() - radius if checked else bounds.left() + radius
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        if not option.state & QStyle.State_Enabled:
            painter.setOpacity(.5)
        painter.setPen(NONE)
        painter.setBrush(QColor(track))
        painter.drawRoundedRect(bounds, radius, radius)
        painter.setBrush(Qt.white)
        painter.drawEllipse(QPointF(center, bounds.center().y()), radius - 2, radius - 2)
        painter.restore()


def apply_style(app):
    app.setStyle(DesktopStyle("Fusion"))
    app.setFont(font(15))
    set_theme(app, True)


def set_theme(app, light):
    theme = colors(light)
    palette = QPalette()
    for role in (QPalette.WindowText, QPalette.ButtonText, QPalette.Text):
        palette.setColor(role, QColor(theme["ink"]))
        palette.setColor(QPalette.Disabled, role, QColor(theme["disabled"]))
    palette.setColor(QPalette.Window, QColor(theme["base"]))
    palette.setColor(QPalette.Button, QColor(theme["control"]))
    palette.setColor(QPalette.Base, QColor(theme["field"]))
    palette.setColor(QPalette.Highlight, QColor("#0066d6"))
    palette.setColor(QPalette.HighlightedText, QColor("white"))
    palette.setColor(QPalette.PlaceholderText, QColor(theme["muted"]))
    app.setPalette(palette)
    app.setStyleSheet(STYLE if light else DARK_STYLE)


def label(text="", role=""):
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setObjectName(role)
    return widget


def font(size, weight=QFont.Weight.Normal):
    f = QFont()
    f.setFamilies(["SF Pro Text", "PingFang SC", "Segoe UI", "Noto Sans CJK SC", "Microsoft YaHei UI", "DejaVu Sans"])
    f.setPixelSize(round(size))
    f.setWeight(weight)
    return f


def button(text, action, role="", glyph=""):
    widget = QPushButton(text)
    widget.setObjectName(role)
    widget.setCursor(Qt.CursorShape.PointingHandCursor)
    if glyph:
        widget.setIcon(icon(glyph, "#ffffff" if role == "primary" else "#3285dc"))
        widget.setIconSize(QSize(19, 19))
    widget.clicked.connect(action)
    return widget


def stroke(color, width):
    return QPen(QColor(color), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin)


def poly(points):
    return QPolygonF([QPointF(*p) for p in points])


def icon(kind, color="#3285dc"):
    pic = QPixmap(48, 48)
    pic.fill(Qt.GlobalColor.transparent)
    with QPainter(pic) as p:
        p.scale(2, 2)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(stroke(color, 1.8))
        if kind == "moon":
            path = QPainterPath(QPointF(21, 14))
            path.cubicTo(13, 17, 7, 10, 10, 3)
            path.cubicTo(-2, 6, 2, 23, 14, 21)
            path.quadTo(19, 20, 21, 14)
            p.drawPath(path)
        elif kind == "sun":
            p.drawEllipse(QPointF(12, 12), 4.5, 4.5)
            p.translate(12, 12)
            for _ in range(8):
                p.drawLine(0, 8, 0, 10)
                p.rotate(45)
        elif kind == "lock":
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


def session_icon(kind, light=True):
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
        p.setPen(stroke(colors(light)["danger" if kind == "power" else "ink"], 1.85))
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
        elif kind == "settings":
            for y, x in ((6, 8), (12, 16), (18, 10)):
                p.drawLine(3, y, x - 2, y)
                p.drawLine(x + 2, y, 21, y)
                p.drawEllipse(QPointF(x, y), 2, 2)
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


def background(size, dpr, home, light=True):
    """Draw the same layered curves as the Web wallpaper at the display scale."""
    pic = QPixmap(size * dpr)
    pic.setDevicePixelRatio(dpr)
    pic.fill(QColor(colors(light)["base"]))
    with QPainter(pic) as p:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(size.width() / 1440, size.height() / 900)
        if not home:
            p.setOpacity(.23)
        sky = QLinearGradient(0, 0, 1280, 900)
        stops = ("#c6e6ff", "#f1efff", "#ffe4d4") if light else ("#162a47", "#282340", "#442934")
        for t, color in zip((0, .52, 1), stops):
            sky.setColorAt(t, QColor(color))
        p.fillRect(QRectF(0, 0, 1440, 900), sky)
        # Each ridge sweeps from the left edge to the right.
        ridges = [
            ((690, 560, 870, 920, 170, 1440, 108), "#f7daff", "#ff967c", "#51377a", "#ac4151"),
            ((146, 355, 755, 930, 290, 1440, 379), "#70bdff", "#d6a1ff", "#095fba", "#67378a"),
            ((391, 422, 322, 737, 1050, 1440, 464), "#a1edff", "#6588ff", "#13818e", "#243b99"),
            ((796, 660, 468, 908, 902, 1440, 645), "#709aff", "#a0e2ff", "#293796", "#116392"),
        ]
        for curve, left, right, night_left, night_right in ridges:
            path = QPainterPath(QPointF(0, curve[0]))
            path.cubicTo(*curve[1:])
            path.lineTo(1440, 900)
            path.lineTo(0, 900)
            gradient = QLinearGradient(0, 400, 1440, 700)
            gradient.setColorAt(0, QColor(left if light else night_left))
            gradient.setColorAt(1, QColor(right if light else night_right))
            p.fillPath(path, gradient)
        # Soften the wallpaper behind labels outside the cards.
        veil = QColor(colors(light)["base"])
        veil.setAlpha(96 if light else 108)
        p.fillRect(QRectF(0, 0, 1440, 900), veil)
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
            p.setPen(QColor(colors(self.window().property("light"))["ink"]))
            p.drawText(QRectF(0, h*.46 + 39*scale, w, 32*scale), CENTER, self.date)


def monitor(p, x, y, width):
    p.save()
    p.translate(x, y)
    p.scale(width/72, width/72)
    p.setPen(NONE)
    p.setBrush(QColor("#9295a0"))
    p.drawRoundedRect(QRectF(32, 41, 8, 10), 1, 1)
    p.setBrush(QColor("#bdbfc8"))
    p.drawRoundedRect(QRectF(21, 50, 30, 3), 1.5, 1.5)
    g = QLinearGradient(0, 0, 65, 42)
    g.setColorAt(0, QColor("#ff976c"))
    g.setColorAt(1, QColor("#cf66ce"))
    p.setBrush(g)
    p.setPen(stroke("#41424b", 2))
    p.drawRoundedRect(QRectF(1, 1, 70, 42), 5, 5)
    p.setPen(NONE)
    for shift, c1, c2 in [(3, "#73edff", "#8459ff"), (9, "#499fff", "#214ed2")]:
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
            theme = colors(self.window().property("light"))
            ink, soft = theme["ink"], theme["muted"]
            border = theme["focus"] if active else theme["rule"]
            bg.setColorAt(0, QColor(theme["panel"]))
            bottom = QColor(theme["hover" if active else "base"])
            bottom.setAlpha(230)
            bg.setColorAt(1, bottom)
            p.setBrush(bg)
            p.setPen(stroke(border, 2 if active else 1))
            p.drawRoundedRect(QRectF(2, 2, w-4, h-4), 17, 17)
            if self.isDown():
                p.translate(0, 2)
            unit = min(1.35, h/175, w/317)
            pad = round(24*unit)
            wide = w >= 540 and h >= 184
            if wide:
                screen = min(w * .30, h * .83, 340)
                monitor(p, pad, (h - screen * 53 / 72) / 2, screen)
                text_x = pad * 2 + screen
                text_bottom = h / 2 + 45 * unit
                status_x, status_y = text_x, h / 2 - 45 * unit
            else:
                monitor(p, pad, pad, 54 * unit)
                text_x, text_bottom = pad, h - pad
                status_x, status_y = pad + 66 * unit, pad
            status = (self.status or "Moonlight") if "moonlight" in self.profile else "RDP"
            status_width = w - pad - status_x - (64 if self.default else 0)
            p.setPen(QColor(theme["accent"]))
            p.setFont(font(max(12, 14 * unit), QFont.Weight.DemiBold))
            p.drawText(QRectF(status_x, status_y, status_width, 25), LEFT,
                       p.fontMetrics().elidedText(status, Qt.ElideRight, int(status_width)))
            if self.default:
                badge = QRectF(w-pad-56, pad, 56, 25)
                p.setPen(NONE)
                p.setBrush(QColor(theme["hover"]))
                p.drawRoundedRect(badge, 7, 7)
                p.setPen(QColor(theme["accent"]))
                p.setFont(font(13, QFont.Weight.DemiBold))
                p.drawText(badge, CENTER, "默认")
            for text, size, color, offset, weight in [
                (self.profile["name"], max(18, 22*unit), ink, 59, QFont.Weight.DemiBold),
                (self.host, max(14, 15*unit), soft, 29, QFont.Weight.Normal),
            ]:
                f = font(size, weight)
                p.setFont(f)
                p.setPen(QColor(color))
                rect = QRectF(text_x, text_bottom - offset * unit, w - pad - text_x - 49 * unit, 31 * unit)
                p.drawText(rect, LEFT, QFontMetrics(f).elidedText(
                    text, Qt.TextElideMode.ElideRight, int(rect.width())))
            p.translate(w - pad - 19 * unit, h / 2 if wide else h - pad - 24 * unit)
            p.scale(unit, unit)
            p.setBrush(QColor("#0066d6" if active else theme["hover"]))
            p.setPen(NONE)
            p.drawEllipse(QPointF(), 19, 19)
            p.setPen(stroke("white" if active else theme["accent"], 2))
            p.drawLine(-8, 0, 8, 0)
            p.drawPolyline(poly([(1, -7), (8, 0), (1, 7)]))
