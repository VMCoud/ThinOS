"""Device artwork and controls. All geometry is in Qt logical pixels."""
from __future__ import annotations

from html import escape
from string import Template

from PySide6.QtCore import QDateTime, QLocale, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor, QFont, QFontMetrics, QGuiApplication, QIcon, QLinearGradient, QPainter, QPainterPath,
    QPalette, QPen, QPixmap, QPolygonF, QRegion,
)
from PySide6.QtWidgets import QDialog, QLabel, QProxyStyle, QPushButton, QStyle, QWidget

ALIGN = Qt.AlignmentFlag
CENTER = ALIGN.AlignCenter
LEFT = ALIGN.AlignLeft | ALIGN.AlignVCenter
NONE = Qt.PenStyle.NoPen

LIGHT = dict(
    glass="rgba(251, 252, 255, 205)", rim="rgba(255, 255, 255, 190)",
    sidebar="#e9ecf2", base="#f5f5f7", panel="#ffffff", ink="#1d1d1f", muted="#53545c", rule="#d8d8df",
    control="#ffffff", field="#f7f8fa", border="#c6cad2", hover="#e9f2ff", pressed="#d7e8ff",
    accent="#0066cc", focus="#007aff", track="#c5c5cc", disabled="#81818a",
    danger="#bb2520", warning="#9b4200", danger_bg="#ffefee", danger_hover="#ffdad7",
    danger_pressed="#ffc5c2", selected="#0066d6", success="#08784b", teal="#008580",
)
DARK = dict(
    glass="rgba(34, 35, 42, 220)", rim="rgba(255, 255, 255, 42)",
    sidebar="#25262b", base="#1c1c1e", panel="#2c2c2e", ink="#f5f5f7", muted="#c2c2cb", rule="#454549",
    control="#3b3c40", field="#222326", border="#5e6067", hover="#313f54", pressed="#304e73",
    accent="#72b7ff", focus="#55aaff", track="#626267", disabled="#909097",
    danger="#ff938d", warning="#ffba74", danger_bg="#502f31", danger_hover="#703638",
    danger_pressed="#883f44", selected="#1264bf", success="#63db96", teal="#53d8ce",
)


# Dark text tints are too bright behind white labels. Keep the solid fill separate.
# Each entry holds a solid fill, dark-mode text and two pairs of surface tints.
ACCENTS = {
    "purple": ("#7832af", "#d5a3ff", ("#f4ecff", "#e9d9fa"), ("#42334f", "#553967")),
    "green": ("#087048", "#76e8b3", ("#e3f6ee", "#cbeedf"), ("#243f37", "#285544")),
    "orange": ("#a4440a", "#ffb26e", ("#fff0e4", "#ffdfc6"), ("#4b362b", "#653e28")),
}


def colors(light):
    theme = (LIGHT if light else DARK).copy()
    app = QGuiApplication.instance()
    accent = app.property("accent") if app else None
    if accent in ACCENTS:
        day, night, light_tints, dark_tints = ACCENTS[accent]
        color = day if light else night
        hover, pressed = light_tints if light else dark_tints
        theme.update(accent=color, focus=color, selected=day, hover=hover, pressed=pressed)
    fill = QColor(theme["selected"])
    theme.update(primary_top=fill.lighter(105).name(), primary_hover=fill.darker(109).name(),
                 primary_down=fill.darker(124).name(), primary_ring=fill.lighter(180).name())
    if app and app.property("contrast"):
        theme.update(ink="#000000" if light else "#ffffff", muted="#333333" if light else "#eeeeee",
                     rule="#666666" if light else "#aaaaaa", border="#515151" if light else "#cccccc")
    return theme


CONTROLS = Template("""
QWidget { color: $ink; font-size: 15px; }
QDialog, QMessageBox { background: $base; }
QFrame#menuBar { background: $glass; border-bottom: 1px solid $rim; }
QFrame#menuBar QPushButton {
    background: transparent; border: 1px solid transparent; padding: 0 10px;
}
QFrame#menuBar QPushButton:hover { background: $hover; }
QFrame#menuBar QPushButton:pressed { background: $pressed; }
QFrame#menuBar QPushButton:focus { border-color: $focus; }
QFrame#libraryRail { background: $sidebar; border: 1px solid $rule; border-radius: 15px; }
QListWidget#connections { background: transparent; padding: 2px; border: 1px solid transparent; }
QListWidget#connections:focus { border-color: $focus; border-radius: 10px; }
QListWidget#connections::item { min-height: 38px; padding: 0 6px; border-radius: 7px; }
QFrame#homeShelf { background: $glass; border: 1px solid $rim; border-radius: 20px; }
QFrame#homeShelf QLabel, QFrame#menuBar QLabel { font-size: 13px; }
QFrame#homeShelf QPushButton { border-radius: 15px; min-height: 30px; }
QPushButton#phoneEntry { background: $glass; color: $accent; border-color: $rim; border-radius: 16px; font-weight: 600; }
QPushButton#phoneEntry:hover { background: $hover; border-color: $focus; }
QPushButton#phoneEntry:pressed { background: $pressed; }
QPushButton#phoneEntry:disabled { color: $disabled; }
QDialog#phoneDialog { background: $base; border: 1px solid $border; border-radius: 15px; }
QFrame#phoneTitle { background: $glass; border-bottom: 1px solid $rule; }
QLabel#phoneHeading { font-size: 16px; font-weight: 600; }
QLabel#phoneBadge { background: qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 $primary_ring,stop:1 $selected); border-radius: 13px; }
QDialog#phoneDialog QFrame#deviceGroup QCheckBox { padding: 3px 0; }
QDialog#phoneDialog QPushButton#primary { min-width: 70px; }
QDialog#phoneDialog QComboBox#phoneSelector { font-size: 16px; font-weight: 600; }
QComboBox#nearbyPhones { background: $field; color: $accent; border: 1px solid $rule; border-radius: 8px; min-height: 28px; font-size: 13px; }
QComboBox#nearbyPhones:hover, QComboBox#nearbyPhones:focus { background: $hover; border-color: $focus; }
QComboBox#nearbyPhones:disabled { color: $muted; }
QComboBox#nearbyPhones QAbstractItemView::item { min-height: 34px; padding: 0 10px; }
QDialog#phoneDialog QLabel#online { color: $success; font-size: 13px; }
QFrame#adbModes { background: $base; border: 1px solid $rule; border-radius: 11px; }
QFrame#adbModes QPushButton { background: transparent; border: 1px solid transparent; min-height: 28px; border-radius: 7px; font-weight: 600; }
QFrame#adbModes QPushButton:hover { background: $hover; }
QFrame#adbModes QPushButton:checked { background: $control; color: $accent; border-color: $border; }
QFrame#adbModes QPushButton:pressed { background: $pressed; }
QFrame#adbModes QPushButton:focus, QPushButton#phoneEntry:focus { border-color: $focus; }
QPushButton#pager { background: $glass; border: 1px solid $rim; border-radius: 16px; padding: 0; }
QPushButton#pager:hover { background: $panel; }
QPushButton#pager:pressed { background: $pressed; }
QPushButton#pager:focus { border-color: $focus; }
QMenu { background: $panel; border: 1px solid $rule; padding: 5px; }
QMenu::item { padding: 6px 22px; border-radius: 7px; }
QMenu::item:selected { background: $selected; color: white; }
QMenu::item:disabled { color: $disabled; }
QMenu::separator { height: 1px; background: $rule; margin: 4px 8px; }
QFrame#panel, QListWidget { background: $panel; border: 1px solid $rule; border-radius: 14px; }
QScrollArea#settingsScroll, QWidget#settingsPage { background: transparent; }
QSlider::groove:horizontal { height: 5px; background: $track; border-radius: 2px; }
QSlider::sub-page:horizontal { background: $focus; border-radius: 2px; }
QSlider::handle:horizontal {
    width: 16px; margin: -7px 0; background: white; border: 1px solid $border; border-radius: 9px;
}
QSlider::handle:horizontal:hover, QSlider::handle:horizontal:focus { border-color: $focus; }
QSlider::handle:horizontal:pressed { background: $hover; border-color: $focus; }
QSlider::handle:horizontal:disabled { background: $base; border-color: $rule; }
QSlider::sub-page:horizontal:disabled { background: $disabled; }
QProgressBar { background: $track; border: none; border-radius: 3px; text-align: center; }
QProgressBar::chunk { background: $selected; border-radius: 3px; }
QLabel#muted { color: $muted; font-size: 14px; }
QLabel#error { color: $warning; font-size: 14px; }
QLabel#libraryTitle, QLabel#pageCount { color: $ink; font-weight: 600; }
QLabel#pageCount { background: $glass; border-radius: 10px; padding: 2px 9px; }
QLabel#libraryTitle { font-size: 22px; }
QLabel#title { font-size: 22px; font-weight: 600; }
QLabel#section { font-size: 17px; font-weight: 600; }
QLabel#online { color: $success; font-size: 14px; }
QLabel#health { color: $warning; background: $field; border-radius: 11px; padding: 12px 14px; font-size: 16px; font-weight: 600; }
QLabel#health[healthy="true"] { color: $success; }
QPushButton, QComboBox, QLineEdit, QSpinBox {
    background: $control; border: 1px solid $border; border-radius: 9px;
    padding: 0 11px; min-height: 32px; font-size: 14px;
}
QPushButton:hover, QComboBox:hover { background: $hover; border-color: $border; }
QPushButton:pressed { background: $pressed; }
QPushButton#primary {
    color: white; background: qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 $primary_top,stop:1 $selected);
    border: 1px solid $primary_hover; font-weight: 600;
}
QPushButton#primary:hover { background: $primary_hover; }
QPushButton#primary:pressed { background: $primary_down; }
QPushButton#danger { color: $danger; background: $danger_bg; border-color: $rule; }
QPushButton#danger:hover { background: $danger_hover; }
QPushButton#danger:pressed { background: $danger_pressed; }
/* Focus changes paint only. A thicker border changes Qt's size hint. */
QPushButton:focus, QPushButton#danger:focus, QListWidget:focus { border-color: $focus; }
QPushButton#primary:focus { border-color: $primary_ring; }
QLineEdit, QSpinBox, QComboBox {
    background: $field; selection-background-color: $selected; selection-color: white;
}
QLineEdit:hover, QSpinBox:hover { border-color: $muted; }
QLineEdit:focus, QSpinBox:focus, QComboBox:focus { background: $control; border-color: $focus; }
QPushButton:disabled, QPushButton#primary:disabled, QPushButton#danger:disabled,
QComboBox:disabled, QLineEdit:disabled, QSpinBox:disabled {
    color: $disabled; background: $base; border-color: $rule;
}
QListWidget { padding: 6px; outline: 0; }
QListWidget::item { min-height: 36px; padding: 0 10px; border-radius: 9px; }
QListWidget::item:hover { background: $hover; }
QListWidget::item:selected { background: $selected; color: white; }
QComboBox QAbstractItemView { outline: 0; padding: 4px; border: 1px solid $rule; background: $panel; selection-background-color: $selected; selection-color: white; }
QComboBox QAbstractItemView::item { min-height: 28px; padding: 0 6px; border-radius: 5px; }
QCheckBox { spacing: 9px; padding: 5px 2px; }
QCheckBox:focus { color: $accent; }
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
QDialog#deviceSettings, QDialog#overview { background: $base; border: 1px solid $border; border-radius: 15px; }
QFrame#deviceSidebar {
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 $base,stop:0.55 $sidebar);
    border-right: 1px solid $rule;
}
QFrame#deviceSidebar QLineEdit, QFrame#deviceSidebar QComboBox {
    min-height: 30px; border-radius: 9px; font-size: 13px;
}
QFrame#deviceHeader { background: $glass; border-bottom: 1px solid $rule; }
QLabel#networkStatus { background: $field; color: $muted; border-radius: 8px; padding: 8px 10px; font-size: 13px; }
QLabel#btStatus { color: $muted; font-size: 13px; }
QLabel#btStatus[connected="true"] { color: $success; }
QLabel#sidebarTitle { font-size: 17px; font-weight: 600; padding-left: 10px; }
QLabel#deviceTitle { font-size: 21px; font-weight: 600; }
QListWidget#deviceNav {
    background: transparent; border: none; padding: 0; font-size: 14px;
}
QListWidget#deviceNav::item {
    min-height: 34px; padding: 0 8px; border-radius: 9px;
}
QListWidget#deviceNav::item:hover { background: $hover; }
QListWidget#deviceNav::item:selected { background: $pressed; color: $ink; font-weight: 600; }
QListWidget#deviceNav::item:selected:focus { background: $selected; color: white; }
QDialog#serialDialog QScrollArea, QDialog#serialDialog QScrollArea > QWidget > QWidget { background: transparent; }
QDialog#serialDialog QLineEdit { color: $muted; background: transparent; border: none; font-size: 13px; min-height: 20px; padding: 0; }
QDialog#serialDialog QSpinBox { min-width: 78px; border-radius: 9px; font-weight: 600; }
QDialog#serialDialog QCheckBox:checked { color: $accent; }
QDialog#redirectDialog QComboBox { min-height: 30px; font-size: 14px; border-radius: 9px; }
QDialog#redirectDialog QComboBox QLineEdit { border: none; padding: 0; background: transparent; }
QDialog#redirectDialog QLabel#section { font-weight: 600; color: $muted; font-size: 14px; }
QFrame#deviceGroup { background: $panel; border: 1px solid $rule; border-radius: 15px; }
QFrame#deviceGroup QLabel#section { font-size: 16px; font-weight: 600; }
QFrame#deviceGroup QLabel#muted { font-size: 13px; }
QFrame#deviceGroup QListWidget { padding: 2px; border-radius: 8px; background: $field; }
QFrame#deviceGroup QListWidget:focus { border-color: $focus; }
QFrame#deviceGroup QListWidget::item { min-height: 32px; padding: 0 8px; border-radius: 6px; }
QComboBox, QSpinBox { padding-right: 26px; }
QDialog#deviceSettings QPushButton#primary { min-width: 66px; }
QFrame#deviceGroup QSlider:horizontal { min-height: 22px; }
QScrollBar:horizontal { background: transparent; height: 8px; }
QScrollBar::handle:horizontal { background: $track; border-radius: 4px; min-width: 24px; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QFrame#deviceGroup QCheckBox { padding: 6px 2px; font-size: 14px; spacing: 10px; }
QFrame#deviceFooter { background: $glass; border-top: 1px solid $rule; }
QScrollBar::handle:vertical:hover, QScrollBar::handle:horizontal:hover { background: $disabled; }
QToolTip { background: $panel; border: 1px solid $border; color: $ink; font-size: 13px; padding: 5px 8px; }
""")
class Sheet(QDialog):
    """Clip native dialog windows even on displays without compositing."""

    def resizeEvent(self, event):
        super().resizeEvent(event)
        outline = QPainterPath()
        outline.addRoundedRect(QRectF(self.rect()), 15, 15)
        self.setMask(QRegion(outline.toFillPolygon().toPolygon()))


class WindowDot(QPushButton):
    """Small title bar control with a larger click target."""

    def __init__(self, title, color, symbol, action):
        super().__init__()
        self.setAccessibleName(title)
        self.setToolTip(title)
        self.setStyleSheet("min-height: 0; padding: 0; border: none;")
        self.setFixedSize(21, 26)
        self.setAutoDefault(False)
        self.setCursor(Qt.PointingHandCursor)
        self.tint = QColor(color)
        self.symbol = symbol
        self.clicked.connect(action)

    def paintEvent(self, event):
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(QPen(self.tint.darker(115), 0.8))
            painter.setBrush(self.tint.darker(120) if self.isDown() else self.tint)
            painter.drawEllipse(QPointF(10.5, 13), 6.3, 6.3)
            if self.underMouse() or self.hasFocus():
                painter.setPen(stroke("#492b24", 1.3))
                painter.translate(10.5, 13)
                if self.symbol == "close":
                    painter.rotate(45)
                painter.drawLine(-3, 0, 3, 0)
                if self.symbol != "minimize":
                    painter.drawLine(0, -3, 0, 3)


class DesktopStyle(QProxyStyle):
    def drawPrimitive(self, element, option, painter, widget=None):
        if element != QStyle.PE_IndicatorCheckBox or option.state & QStyle.State_NoChange:
            return super().drawPrimitive(element, option, painter, widget)
        checked = bool(option.state & QStyle.State_On)
        theme = colors(option.palette.windowText().color().lightness() < 128)
        track = theme["selected"] if checked else theme["track"]
        bounds = QRectF(option.rect)
        radius = bounds.height() / 2
        center = bounds.right() - radius if checked else bounds.left() + radius
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        if not option.state & QStyle.State_Enabled:
            painter.setOpacity(.5)
        painter.setPen(NONE)
        if option.state & QStyle.State_HasFocus:
            painter.setPen(stroke(theme["focus"], 1.5))
            bounds.adjust(1, 1, -1, -1)
        painter.setBrush(QColor(track))
        painter.drawRoundedRect(bounds, radius, radius)
        painter.setPen(NONE)
        painter.setBrush(QColor(0, 0, 0, 38))
        painter.drawEllipse(QPointF(center, bounds.center().y() + .8), radius - 1.6, radius - 1.6)
        painter.setBrush(Qt.white)
        width = radius if option.state & QStyle.State_Sunken else radius - 2
        if width == radius:
            center += -2 if checked else 2
        painter.drawEllipse(QPointF(center, bounds.center().y()), width, radius - 2)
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
    palette.setColor(QPalette.Highlight, QColor(theme["selected"]))
    palette.setColor(QPalette.ToolTipBase, QColor(theme["panel"]))
    palette.setColor(QPalette.ToolTipText, QColor(theme["ink"]))
    palette.setColor(QPalette.HighlightedText, QColor("white"))
    palette.setColor(QPalette.PlaceholderText, QColor(theme["muted"]))
    app.setPalette(palette)
    size = app.property("textSize") or 15
    css = CONTROLS.substitute(theme)
    if size != 15:
        import re
        css = re.sub(r"font-size: (1[345])px", lambda m: f"font-size: {int(m[1]) + size - 15}px", css)
    app.setStyleSheet(css)
    # Icons are rasterized at creation, so repaints alone cannot recolor them.
    for widget in app.allWidgets():
        if isinstance(widget, QPushButton) and widget.property("accentGlyph"):
            widget.setIcon(icon(widget.property("accentGlyph"), theme["accent"]))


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
        if role == "primary":
            widget.setIcon(icon(glyph, "#ffffff"))
        else:
            widget.setProperty("accentGlyph", glyph)
            widget.setIcon(icon(glyph))
        widget.setIconSize(QSize(19, 19))
    widget.clicked.connect(action)
    return widget


def stroke(color, width):
    return QPen(QColor(color), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin)


def poly(points):
    return QPolygonF([QPointF(*p) for p in points])


def icon(kind, color=None):
    if color is None:
        light = QGuiApplication.palette().window().color().lightness() >= 128
        color = colors(light)["accent"]
    pic = QPixmap(48, 48)
    pic.fill(Qt.GlobalColor.transparent)
    with QPainter(pic) as p:
        p.scale(2, 2)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(stroke(color, 1.8))
        if kind == "copy":
            p.drawRoundedRect(QRectF(8, 8, 13, 13), 3, 3)
            p.drawPolyline(poly([(5, 16), (3, 16), (3, 3), (16, 3), (16, 5)]))
        elif kind == "refresh":
            p.drawArc(QRectF(4, 4, 16, 16), 28 * 16, 300 * 16)
            p.drawPolyline(poly([(19, 3), (19, 9), (13, 9)]))
        elif kind == "moon":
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
        elif kind == "phone":
            p.drawRoundedRect(QRectF(6, 2, 12, 20), 3, 3)
            p.drawLine(10, 18, 14, 18)
        elif kind == "desktop":
            p.drawRoundedRect(QRectF(2, 4, 20, 14), 2, 2)
            p.drawLine(12, 18, 12, 21)
            p.drawLine(7, 21, 17, 21)
    return QIcon(pic)


DEVICE_TINTS = {
    "通用": "#717682", "外观": "#8758db", "日期与时间": "#2482d9", "桌面与启动": "#2a8ee8",
    "辅助功能": "#137bf3", "存储空间": "#818795", "系统维护": "#da7825", "系统保护": "#138960", "关于本机": "#5a6980",
    "本机概览": "#697787", "网络": "#087df2", "声音": "#ed4261", "显示": "#326bea",
    "蓝牙": "#1479f3", "鼠标和键盘": "#687484", "电源": "#20a958", "外部设备": "#8061da",
    "USB 管理": "#e78013", "打印机": "#647689", "摄像头": "#17a969", "硬件信息": "#667588",
    "性能监控": "#0b999d", "安全策略": "#3574df", "用户权限": "#9460d6", "集中管理": "#177bbd",
}


def device_icon(title):
    pic = QPixmap(48, 48)
    pic.fill(Qt.transparent)
    with QPainter(pic) as p:
        p.scale(2, 2)
        p.setRenderHint(QPainter.Antialiasing)
        tint = QColor(DEVICE_TINTS[title])
        gradient = QLinearGradient(0, 1, 0, 23)
        gradient.setColorAt(0, tint.lighter(120))
        gradient.setColorAt(1, tint.darker(108))
        p.setPen(NONE)
        p.setBrush(gradient)
        p.drawRoundedRect(QRectF(0, 0, 24, 24), 5.5, 5.5)
        p.setBrush(Qt.NoBrush)
        p.setPen(stroke("#ffffff", 1.65))
        if title == "日期与时间":
            p.drawEllipse(QPointF(12, 12), 8, 8)
            p.drawPolyline(poly([(12, 6), (12, 12), (16, 14)]))
        elif title == "外观":
            p.drawEllipse(QPointF(12, 12), 8, 8)
            p.setBrush(QColor("white"))
            p.drawPie(QRectF(4, 4, 16, 16), 90*16, 180*16)
        elif title == "辅助功能":
            p.drawEllipse(QPointF(12, 6), 2, 2)
            p.drawLine(5, 9, 19, 9)
            p.drawLine(12, 9, 12, 13)
            p.drawPolyline(poly([(8, 20), (12, 13), (16, 20)]))
        elif title == "存储空间":
            for y in (5, 13):
                p.drawRoundedRect(QRectF(4, y, 16, 6), 2, 2)
                p.drawPoint(QPointF(16, y + 3))
        elif title == "桌面与启动":
            p.drawRoundedRect(QRectF(4, 5, 16, 12), 2, 2)
            p.drawLine(9, 20, 15, 20)
            p.drawPolygon(poly([(11, 9), (14, 11), (11, 13)]))
        elif title in ("通用", "系统维护"):
            p.translate(12, 12)
            p.drawEllipse(QPointF(0, 0), 5.5, 5.5)
            for _ in range(8):
                p.drawLine(0, 6, 0, 8)
                p.rotate(45)
            if title == "系统维护":
                p.drawPolyline(poly([(-3, 0), (-1, 2), (3, -2)]))
        elif title in ("本机概览", "关于本机"):
            p.drawEllipse(QPointF(12, 12), 7.4, 7.4)
            p.drawPoint(QPointF(12, 8))
            p.drawLine(12, 11, 12, 16)
        elif title == "网络":
            for radius in (5, 8.5, 12):
                p.drawArc(QRectF(12-radius, 18-radius, 2*radius, 2*radius), 48*16, 84*16)
            p.drawEllipse(QPointF(12, 18), .6, .6)
        elif title == "声音":
            p.drawPolygon(poly([(4, 10), (7, 10), (11, 6), (11, 18), (7, 14), (4, 14)]))
            for radius in (5, 8):
                p.drawArc(QRectF(11-radius, 12-radius, 2*radius, 2*radius), -40*16, 80*16)
        elif title == "显示":
            p.drawRoundedRect(QRectF(4, 6, 16, 11), 1.5, 1.5)
            p.drawLine(9, 19, 15, 19)
        elif title == "蓝牙":
            p.drawPolyline(poly([(7, 7), (17, 16), (12, 20), (12, 4), (17, 8), (7, 17)]))
        elif title == "鼠标和键盘":
            p.drawRoundedRect(QRectF(3, 6, 18, 12), 2, 2)
            for x in (6, 10, 14, 18):
                for y in (9, 12):
                    p.drawPoint(x, y)
            p.drawLine(9, 15, 15, 15)
        elif title == "电源":
            p.drawArc(QRectF(5, 5, 14, 14), 130*16, 280*16)
            p.drawLine(12, 4, 12, 11)
        elif title == "外部设备":
            p.drawRoundedRect(QRectF(6, 9, 12, 8), 3, 3)
            p.drawLine(9, 5, 9, 9)
            p.drawLine(15, 5, 15, 9)
            p.drawLine(12, 17, 12, 20)
        elif title == "USB 管理":
            p.drawRoundedRect(QRectF(4, 6, 16, 12), 2, 2)
            p.drawLine(4, 13, 20, 13)
            p.drawPoint(16, 16)
        elif title == "打印机":
            p.drawPolyline(poly([(7, 9), (7, 5), (17, 5), (17, 9)]))
            p.drawPolyline(poly([(7, 15), (4, 15), (4, 9), (20, 9), (20, 15), (17, 15)]))
            p.drawRect(7, 13, 10, 6)
        elif title == "摄像头":
            p.drawRoundedRect(QRectF(4, 7, 11, 10), 2, 2)
            p.drawPolygon(poly([(15, 11), (20, 8), (20, 16), (15, 13)]))
        elif title == "硬件信息":
            p.drawRoundedRect(QRectF(6, 6, 12, 12), 2, 2)
            p.drawRect(10, 10, 4, 4)
            p.translate(12, 12)
            for _ in range(4):
                for x in (-3, 0, 3):
                    p.drawLine(x, 6, x, 8)
                p.rotate(90)
        elif title == "性能监控":
            p.drawPolyline(poly([(3, 13), (7, 13), (10, 5), (14, 19), (17, 11), (21, 11)]))
        elif title in ("安全策略", "系统保护"):
            p.drawPolygon(poly([(12, 4), (19, 7), (18, 15), (12, 20), (6, 15), (5, 7)]))
            p.drawPolyline(poly([(9, 12), (11, 14), (15, 10)]))
        elif title == "用户权限":
            p.drawEllipse(QPointF(12, 8.5), 3.5, 3.5)
            p.drawArc(QRectF(5, 14, 14, 10), 0, 180*16)
        elif title == "集中管理":
            p.drawRect(9, 4, 6, 5)
            p.drawLine(12, 9, 12, 12)
            p.drawPolyline(poly([(6, 15), (6, 12), (18, 12), (18, 15)]))
            for x in (4, 16):
                p.drawRect(x, 15, 4, 4)
    result = QIcon(pic)
    result.addPixmap(pic, QIcon.Selected)
    return result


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
        elif kind == "switch":
            p.drawRoundedRect(QRectF(3, 4, 13, 11), 2, 2)
            p.setBrush(QColor(colors(light)["panel"]))
            p.drawRoundedRect(QRectF(8, 9, 13, 11), 2, 2)
        elif kind == "info":
            p.drawEllipse(QPointF(12, 12), 9, 9)
            p.drawLine(12, 11, 12, 16)
            p.drawPoint(QPointF(12, 7.7))
        elif kind == "back":
            p.drawPolyline(poly([(16, 4), (8, 12), (16, 20)]))
        elif kind == "recent":
            p.drawRoundedRect(QRectF(4, 4, 16, 16), 3, 3)
        elif kind == "sleep":
            p.drawRoundedRect(QRectF(6, 2, 12, 20), 3, 3)
            p.drawLine(3, 21, 21, 3)
        elif kind == "wake":
            p.drawEllipse(QPointF(12, 12), 5, 5)
            for x, y in ((1, 0), (0, 1), (-1, 0), (0, -1)):
                p.drawLine(12 + x * 8, 12 + y * 8, 12 + x * 10, 12 + y * 10)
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
        self.setFixedSize(119, 40)
        self.setAccessibleName("ThinOS")

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.translate(0, 3)
            p.scale(.72, .72)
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
        wallpaper = QGuiApplication.instance().property("wallpaper")
        if wallpaper == "plain":
            return pic
        stops = ("#94dcff", "#e3e4ff", "#ffd6bd") if light else ("#133c6a", "#261e53", "#521e45")
        if wallpaper == "ocean":
            stops = ("#bdeaff", "#94dadf", "#689cdf") if light else ("#081b35", "#114851", "#104278")
        elif wallpaper == "dusk":
            stops = ("#efceff", "#ffd7bb", "#e19bad") if light else ("#301838", "#562350", "#763737")
        for t, color in zip((0, .52, 1), stops):
            sky.setColorAt(t, QColor(color))
        p.fillRect(QRectF(0, 0, 1440, 900), sky)
        if wallpaper in ("ocean", "dusk"):
            return pic
        # Each ridge sweeps from the left edge to the right.
        ridges = [
            ((610, 510, 980, 830, 145, 1440, 48), "#ffc7e4", "#ff7954", "#642057", "#c54439"),
            ((750, 670, 870, 960, 200, 1440, 150), "#743ab6", "#f04b87", "#352073", "#9c2154"),
            ((80, 405, 758, 970, 135, 1440, 370), "#68ddff", "#7454eb", "#047aaa", "#4228a2"),
            ((274, 440, 752, 834, 210, 1440, 624), "#007ff3", "#725cff", "#0746a3", "#492bb1"),
            ((478, 570, 870, 968, 262, 1440, 762), "#1639ba", "#20c4ff", "#141d60", "#095699"),
            ((824, 390, 458, 898, 1120, 1440, 656), "#40cbff", "#294ce6", "#0872aa", "#1e2199"),
        ]
        for curve, left, right, night_left, night_right in ridges:
            path = QPainterPath(QPointF(0, curve[0]))
            path.cubicTo(*curve[1:])
            path.lineTo(1440, 900)
            path.lineTo(0, 900)
            gradient = QLinearGradient(180, 210, 1220, 840)
            start = QColor(left if light else night_left)
            gradient.setColorAt(0, start.lighter(125))
            gradient.setColorAt(.42, start)
            gradient.setColorAt(1, QColor(right if light else night_right))
            p.fillPath(path, gradient)
        veil = QColor(colors(light)["base"])
        veil.setAlpha(88 if light else 68)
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
        pattern = "h:mm" if self.property("twelve") else "HH:mm"
        if self.property("seconds"):
            pattern += ":ss"
        if self.property("twelve"):
            pattern += " AP"
        value = now.toString(pattern)
        date = self.locale_cn.toString(now.date(), "M月d日  dddd")
        if (value, date) != (self.value, getattr(self, "date", "")):
            self.value, self.date = value, date
            self.setAccessibleName(value + " " + date)
            self.update()

    def paintEvent(self, event):
        with QPainter(self) as p:
            h, w = self.height(), self.width()
            scale = min(1.42, max(.84, h/240))
            scale = min(scale, w / max(1, len(self.value) * 65))
            p.setFont(font(92*scale, QFont.Weight.Medium))
            p.setPen(self.palette().windowText().color())
            p.drawText(QRectF(0, h*.5 - 41*scale, w, 110*scale), CENTER, self.value)
            p.setFont(font(18*scale, QFont.Weight.Medium))
            p.setPen(QColor(colors(self.window().property("light"))["ink"]))
            p.drawText(QRectF(0, h*.5 - 69*scale, w, 32*scale), CENTER, self.date)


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


class PreviewTile(QPushButton):
    def __init__(self, entry, protocol, active):
        super().__init__()
        self.entry = entry
        self.protocol = protocol
        self.active = active
        self.live = False
        self.setFixedSize(268, 202)
        self.setCursor(Qt.PointingHandCursor)
        self.setAutoDefault(False)
        self.setAccessibleName(f"{entry.profile['name']} · {protocol}")
        self.setToolTip(self.accessibleName())

    def paintEvent(self, event):
        theme = colors(self.palette().windowText().color().lightness() < 128)
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            border = theme["focus"] if self.hasFocus() or self.active else theme["rule"]
            p.setPen(stroke(border, 2.5 if self.hasFocus() else 1))
            surface = "pressed" if self.isDown() else "hover" if self.underMouse() else "panel"
            p.setBrush(QColor(theme[surface]))
            p.drawRoundedRect(QRectF(2, 2, 264, 198), 14, 14)
            frame = QRectF(10, 10, 248, 139)
            clip = QPainterPath()
            clip.addRoundedRect(frame, 8, 8)
            p.save()
            p.setClipPath(clip)
            image = self.entry.preview
            if image is None:
                p.fillRect(frame, QColor(theme["control"]))
                icon("phone" if self.protocol == "Android" else "desktop", theme["accent"]).paint(
                    p, 114, 59, 40, 40)
            else:
                p.fillRect(frame, QColor("#141416"))
                target = QRectF(image.rect())
                target.setSize(target.size().scaled(frame.size(), Qt.KeepAspectRatio))
                target.moveCenter(frame.center())
                p.drawImage(target, image)
            p.restore()
            p.setFont(font(15, QFont.Weight.DemiBold))
            p.setPen(QColor(theme["ink"]))
            title = p.fontMetrics().elidedText(self.entry.profile["name"], Qt.ElideRight, 190)
            p.drawText(QRectF(14, 152, 192, 22), LEFT, title)
            p.setFont(font(12))
            p.setPen(QColor(theme["muted"]))
            p.drawText(QRectF(14, 174, 235, 20), LEFT, f"{self.protocol}  ·  {self.entry.state}")
            if self.active:
                p.setPen(QColor(theme["accent"]))
                p.drawText(QRectF(210, 152, 44, 22), ALIGN.AlignRight | ALIGN.AlignVCenter, "当前")
            if image is not None:
                p.setPen(NONE)
                p.setBrush(QColor(0, 0, 0, 165))
                badge = QRectF(18, 18, 46, 22)
                p.drawRoundedRect(badge, 11, 11)
                p.setPen(QColor("white"))
                p.drawText(badge, CENTER, "实时" if self.live else "快照")


class Card(QPushButton):
    moveRequested = Signal(int, int)

    def __init__(self, profile, default):
        super().__init__()
        self.probe = None
        self.host_status = ""
        self.streaming = False
        self.session_state = ""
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
        return self.session_state or ("串流中" if self.streaming else self.host_status)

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
            frame = QRectF(3, 3, w - 6, h - 9)
            p.setPen(NONE)
            for spread in (3, 2, 1):
                p.setBrush(QColor(14, 24, 70, 10))
                p.drawRoundedRect(frame.adjusted(-spread, 0, spread, spread + 2), 20, 20)
            top = QColor(theme["panel"])
            top.setAlpha(252 if active else 235)
            bg.setColorAt(0, top)
            surface = "pressed" if self.isDown() else "hover" if active else "base"
            bottom = QColor(theme[surface])
            bottom.setAlpha(234 if active else 206)
            bg.setColorAt(1, bottom)
            p.setBrush(bg)
            rim = QColor(255, 255, 255, 185 if self.window().property("light") else 54)
            p.setPen(stroke(theme["focus"] if active else rim, 2 if active else 1))
            p.drawRoundedRect(frame, 18, 18)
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
            status = self.status or ("Moonlight" if "moonlight" in self.profile else "RDP")
            status_width = w - pad - status_x - (64 if self.default else 0)
            color = theme["accent"]
            if self.session_state:
                color = theme["success" if status in ("已连接", "串流中") else "warning"]
                p.setBrush(QColor(color))
                p.setPen(NONE)
                p.drawEllipse(QPointF(status_x + 4, status_y + 12.5), 4, 4)
                status_x += 14
                status_width -= 14
            p.setPen(QColor(color))
            p.setFont(font(max(12, 14 * unit), QFont.Weight.DemiBold))
            p.drawText(QRectF(status_x, status_y, status_width, 25), LEFT,
                       p.fontMetrics().elidedText(status, Qt.ElideRight, int(status_width)))
            if self.default:
                badge = QRectF(w-pad-56, pad, 56, 25)
                p.setPen(NONE)
                p.setBrush(QColor(theme["hover"]))
                p.drawRoundedRect(badge, 12, 12)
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
            p.setBrush(QColor(theme["selected" if active else "hover"]))
            p.setPen(NONE)
            p.drawEllipse(QPointF(), 19, 19)
            p.setPen(stroke("white" if active else theme["accent"], 2))
            p.drawLine(-8, 0, 8, 0)
            p.drawPolyline(poly([(1, -7), (8, 0), (1, 7)]))
