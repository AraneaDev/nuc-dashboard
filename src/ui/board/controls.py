"""
Painted controls: signs, buttons with a sign, action tiles, the volume bar, the arrow
ring, station tiles and device tabs.
"""

import math

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetricsF,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
)
from PyQt6.QtWidgets import QPushButton, QWidget

from theme import FAULT, FAULT_TEXT, FONT, FONT_MONO, LIGHT, MINT, MUTED, SHEET, TEXT, TOUCH, VIOLET, px

from .draw import INK, alpha, button_look, cut_path, plate


def type_of(size: int, weight=QFont.Weight.DemiBold) -> QFont:
    """Inter at a size in pixels: px() is up to the caller."""
    font = QFont(FONT)
    font.setPixelSize(size)
    font.setWeight(weight)
    return font


def mono_of(size: int, tracking: float = 1.0) -> QFont:
    """The technical face, for names of surfaces and readouts. tracking: 1.2 gives a fifth more room."""
    font = QFont(FONT_MONO)
    font.setPixelSize(size)
    font.setWeight(QFont.Weight.DemiBold)
    font.setLetterSpacing(QFont.SpacingType.PercentageSpacing, tracking * 100)
    return font


def paint_sign(p: QPainter, sign: str, center: QPointF, size: float, ink: QColor):
    """A sign drawn in a square of about `size` around center."""
    p.save()
    p.translate(center)
    p.scale(size / 2, size / 2)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(ink)
    line = QPen(ink, 0.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    soft = QPen(ink, 0.22, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)

    def strokes(pen=line):
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)

    if sign == 'play':
        p.setPen(soft)
        p.drawPolygon(QPolygonF([QPointF(-0.5, -0.72), QPointF(0.78, 0), QPointF(-0.5, 0.72)]))
    elif sign == 'pause':
        p.drawRoundedRect(QRectF(-0.68, -0.8, 0.46, 1.6), 0.12, 0.12)
        p.drawRoundedRect(QRectF(0.22, -0.8, 0.46, 1.6), 0.12, 0.12)
    elif sign == 'stop':
        p.drawRoundedRect(QRectF(-0.66, -0.66, 1.32, 1.32), 0.16, 0.16)
    elif sign in ('next', 'previous'):
        if sign == 'previous':
            p.scale(-1, 1)
        p.setPen(QPen(ink, 0.16, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPolygon(QPolygonF([QPointF(-0.72, -0.66), QPointF(0.36, 0), QPointF(-0.72, 0.66)]))
        p.drawRoundedRect(QRectF(0.58, -0.7, 0.12, 1.4), 0.05, 0.05)
    elif sign in ('plus', 'minus'):
        strokes()
        p.drawLine(QPointF(-0.75, 0), QPointF(0.75, 0))
        if sign == 'plus':
            p.drawLine(QPointF(0, -0.75), QPointF(0, 0.75))
    elif sign in ('up', 'down', 'left', 'right'):
        p.rotate({'right': 0, 'down': 90, 'left': 180, 'up': 270}[sign])
        strokes()
        p.drawPolyline(QPolygonF([QPointF(-0.3, -0.62), QPointF(0.32, 0), QPointF(-0.3, 0.62)]))
    elif sign == 'power':
        strokes()
        p.drawArc(QRectF(-0.78, -0.7, 1.56, 1.56), -235 * 16, 290 * 16)
        p.drawLine(QPointF(0, -0.95), QPointF(0, -0.1))
    elif sign == 'back':
        strokes()
        path = QPainterPath(QPointF(-0.35, -0.8))
        path.lineTo(-0.85, -0.3)
        path.lineTo(-0.35, 0.2)
        path.moveTo(-0.85, -0.3)
        path.lineTo(0.3, -0.3)
        path.arcTo(QRectF(-0.22, -0.3, 1.04, 1.04), 90, -180)
        path.lineTo(-0.3, 0.74)
        p.drawPath(path)
    elif sign == 'mic':
        p.drawRoundedRect(QRectF(-0.3, -0.95, 0.6, 1.1), 0.3, 0.3)
        strokes(QPen(ink, 0.17, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(QRectF(-0.6, -0.75, 1.2, 1.2), 180 * 16, 180 * 16)
        p.drawLine(QPointF(0, 0.45), QPointF(0, 0.85))
        p.drawLine(QPointF(-0.35, 0.85), QPointF(0.35, 0.85))
    elif sign == 'home':
        strokes()
        path = QPainterPath(QPointF(-0.9, -0.05))
        path.lineTo(0, -0.82)
        path.lineTo(0.9, -0.05)
        path.moveTo(-0.62, -0.25)
        path.lineTo(-0.62, 0.8)
        path.lineTo(0.62, 0.8)
        path.lineTo(0.62, -0.25)
        p.drawPath(path)
    elif sign in ('sound', 'mute'):
        p.drawPolygon(QPolygonF([QPointF(-0.92, -0.3), QPointF(-0.55, -0.3), QPointF(-0.08, -0.72),
                                 QPointF(-0.08, 0.72), QPointF(-0.55, 0.3), QPointF(-0.92, 0.3)]))
        strokes(QPen(ink, 0.17, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        if sign == 'mute':
            p.drawLine(QPointF(0.28, -0.3), QPointF(0.88, 0.3))
            p.drawLine(QPointF(0.88, -0.3), QPointF(0.28, 0.3))
        else:
            for r in (0.36, 0.74):
                p.drawArc(QRectF(0.02 - r, -r, 2 * r, 2 * r), -45 * 16, 90 * 16)
    elif sign == 'moon':
        moon = QPainterPath()
        moon.addEllipse(QPointF(0, 0), 85, 85)
        bite = QPainterPath()
        bite.addEllipse(QPointF(42, -32), 72, 72)
        p.scale(0.01, 0.01)  # Cutting shapes out of each other is only smooth at a large size
        p.drawPath(moon.subtracted(bite))
    elif sign == 'lock':
        p.drawRoundedRect(QRectF(-0.66, -0.1, 1.32, 0.98), 0.16, 0.16)
        strokes(QPen(ink, 0.2))
        path = QPainterPath(QPointF(-0.4, -0.1))
        path.lineTo(-0.4, -0.45)
        path.arcTo(QRectF(-0.4, -0.88, 0.8, 0.8), 180, -180)
        path.lineTo(0.4, -0.1)
        p.drawPath(path)
    elif sign == 'grid':
        for x in (-0.82, 0.12):
            for y in (-0.82, 0.12):
                p.drawRoundedRect(QRectF(x, y, 0.7, 0.7), 0.14, 0.14)
    elif sign == 'sliders':
        strokes(QPen(ink, 0.16, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for y in (-0.6, 0, 0.6):
            p.drawLine(QPointF(-0.85, y), QPointF(0.85, y))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(ink)
        for x, y in ((0.35, -0.6), (-0.4, 0), (0.1, 0.6)):
            p.drawEllipse(QPointF(x, y), 0.24, 0.24)
    elif sign == 'letters':
        for text, size, x in (("A", 1.7, -1.02), ("a", 1.25, 0.2)):
            font = type_of(100, QFont.Weight.Bold)
            glyph = QPainterPath()
            glyph.addText(0, 0, font, text)
            box = glyph.boundingRect()
            p.save()
            p.translate(x, 0.62)
            p.scale(size / 100, size / 100)
            p.translate(-box.left(), 0)
            p.drawPath(glyph)
            p.restore()
    elif sign == 'bell':
        path = QPainterPath(QPointF(-0.72, 0.46))
        path.cubicTo(-0.42, 0.2, -0.5, -0.1, -0.46, -0.3)
        path.cubicTo(-0.4, -0.95, 0.4, -0.95, 0.46, -0.3)
        path.cubicTo(0.5, -0.1, 0.42, 0.2, 0.72, 0.46)
        path.closeSubpath()
        p.setPen(QPen(ink, 0.12, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPath(path)
        p.drawEllipse(QPointF(0, 0.76), 0.15, 0.11)
    elif sign == 'close':
        strokes()
        p.drawLine(QPointF(-0.6, -0.6), QPointF(0.6, 0.6))
        p.drawLine(QPointF(0.6, -0.6), QPointF(-0.6, 0.6))
    elif sign == 'refresh':
        strokes()
        p.drawArc(QRectF(-0.74, -0.74, 1.48, 1.48), 50 * 16, 285 * 16)
        p.drawPolyline(QPolygonF([QPointF(0.14, -0.62), QPointF(0.56, -0.56), QPointF(0.62, -0.98)]))
    elif sign == 'download':
        strokes()
        p.drawLine(QPointF(0, -0.85), QPointF(0, 0.3))
        p.drawPolyline(QPolygonF([QPointF(-0.46, -0.14), QPointF(0, 0.34), QPointF(0.46, -0.14)]))
        p.drawPolyline(QPolygonF([QPointF(-0.82, 0.42), QPointF(-0.82, 0.82), QPointF(0.82, 0.82), QPointF(0.82, 0.42)]))
    elif sign == 'network':
        strokes(QPen(ink, 0.16, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawPolyline(QPolygonF([QPointF(-0.62, 0.5), QPointF(-0.62, 0), QPointF(0.62, 0), QPointF(0.62, 0.5)]))
        p.drawLine(QPointF(0, -0.4), QPointF(0, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(ink)
        for x, y in ((0, -0.62), (-0.62, 0.62), (0.62, 0.62)):
            p.drawRect(QRectF(x - 0.27, y - 0.27, 0.54, 0.54))
    elif sign == 'box':
        strokes(QPen(ink, 0.15, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPolygon(QPolygonF([QPointF(0, -0.9), QPointF(0.8, -0.45), QPointF(0.8, 0.45), QPointF(0, 0.9),
                                 QPointF(-0.8, 0.45), QPointF(-0.8, -0.45)]))
        p.drawPolyline(QPolygonF([QPointF(-0.8, -0.45), QPointF(0, 0), QPointF(0.8, -0.45)]))
        p.drawLine(QPointF(0, 0), QPointF(0, 0.9))
    elif sign == 'list':
        strokes(QPen(ink, 0.17, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for y in (-0.6, 0, 0.6):
            p.drawLine(QPointF(-0.35, y), QPointF(0.85, y))
            p.drawPoint(QPointF(-0.8, y))
    elif sign == 'tv':
        strokes(QPen(ink, 0.15, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawRoundedRect(QRectF(-0.95, -0.7, 1.9, 1.2), 0.14, 0.14)
        p.drawLine(QPointF(-0.4, 0.8), QPointF(0.4, 0.8))
    elif sign == 'search':
        strokes(QPen(ink, 0.18, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawEllipse(QPointF(-0.15, -0.15), 0.62, 0.62)
        p.drawLine(QPointF(0.32, 0.32), QPointF(0.85, 0.85))
    elif sign == 'shuffle':
        strokes(QPen(ink, 0.17, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        for y in (0.5, -0.5):
            p.drawPolyline(QPolygonF([QPointF(-0.9, y), QPointF(-0.45, y), QPointF(0.3, -y), QPointF(0.85, -y)]))
            p.drawPolyline(QPolygonF([QPointF(0.6, -y - 0.25), QPointF(0.88, -y), QPointF(0.6, -y + 0.25)]))
    elif sign == 'speaker':
        strokes(QPen(ink, 0.15))
        p.drawRoundedRect(QRectF(-0.58, -0.95, 1.16, 1.9), 0.18, 0.18)
        p.drawEllipse(QPointF(0, 0.3), 0.3, 0.3)
        p.drawEllipse(QPointF(0, -0.5), 0.06, 0.06)
    p.restore()


class SignButton(QPushButton):
    """A square cut plate with a sign. tone: None, 'signal' or 'fault'."""

    def __init__(self, sign: str, name: str, size: int = 76, tone: str | None = None, held: bool = False):
        super().__init__()
        self.sign, self.tone = sign, tone
        self.setAccessibleName(name)
        self.setFixedSize(size, size)
        if held:
            repeat(self)

    def set_sign(self, sign: str):
        """Show another sign, such as pause in place of play."""
        if sign != self.sign:
            self.sign = sign
            self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        fill, border, ink = button_look(self.isEnabled(), self.isDown(), self.tone, None, self.width())
        area = QRectF(self.rect())
        plate(p, area, QBrush(fill), border, self.width() * 0.17)
        paint_sign(p, self.sign, area.center(), self.width() * 0.34, ink)


class Tile(QPushButton):
    """An action or a switch: a sign on its own plate, a name, and a word on what it does or how it stands."""

    def __init__(self, sign: str, name: str, switch: bool = False, detail: str = "", tone: str | None = None,
                 height: int = 130):
        super().__init__()
        self.sign, self.name, self.detail, self.tone = sign, name, detail, tone
        self.setCheckable(switch)
        self.setAccessibleName(name)
        self.setFixedHeight(height)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        area, on = QRectF(self.rect()), self.isChecked()
        accent = FAULT_TEXT if self.tone == 'fault' else MINT
        glow = QLinearGradient(area.topLeft(), area.bottomRight())
        more = 0.16 if on or self.isDown() else 0.0
        glow.setColorAt(0, alpha(FAULT if self.tone == 'fault' else MINT, 0.10 + more))
        glow.setColorAt(1, alpha(FAULT if self.tone == 'fault' else VIOLET, 0.09 + more))
        border = QColor(MINT) if on else alpha(accent, 0.9 if self.isDown() else 0.30)
        plate(p, area, QBrush(glow), border, 16)
        middle = Qt.AlignmentFlag.AlignVCenter
        badge = QRectF(16, 16, 48, 48)
        plate(p, badge, QColor(MINT) if on else alpha(accent, 0.12), None if on else alpha(accent, 0.30), 9)
        paint_sign(p, self.sign, badge.center(), 25, QColor(INK if on else accent))
        if self.isCheckable():
            p.setPen(QColor(MINT if on else LIGHT))
            p.setFont(mono_of(18, 1.12))
            p.drawText(QRectF(0, 16, area.width() - 20, 48), Qt.AlignmentFlag.AlignRight | middle, "ON" if on else "OFF")
        room = area.width() - 36
        p.setPen(QColor(FAULT_TEXT if self.tone == 'fault' else TEXT))
        p.setFont(type_of(px(21)))
        foot = 62 if self.detail else 44
        p.drawText(QRectF(18, area.height() - foot, room + 4, 32), middle,
                   p.fontMetrics().elidedText(self.name, Qt.TextElideMode.ElideRight, int(room)))
        if self.detail:
            p.setPen(QColor(LIGHT))
            p.setFont(type_of(px(18), QFont.Weight.Normal))
            p.drawText(QRectF(18, area.height() - 35, room + 4, 26), middle,
                       p.fontMetrics().elidedText(self.detail, Qt.TextElideMode.ElideRight, int(room)))


def repeat(button: QPushButton):
    """Keeps going while the finger stays down."""
    button.setAutoRepeat(True)
    button.setAutoRepeatDelay(450)
    button.setAutoRepeatInterval(150)


class VolumeBar(QWidget):
    """Drag or tap to set the volume."""

    moved = pyqtSignal(int)      # 0 to 100, a few times a second while the finger moves
    owns_drag = True  # The page mustn't take a drag here for a swipe

    def __init__(self):
        super().__init__()
        self._value, self._held, self._sent = 0, False, None
        self.setFixedHeight(TOUCH)
        self._pace = QTimer(self)
        self._pace.setInterval(120)
        self._pace.timeout.connect(self._send)

    def set_value(self, value: int):
        """What the device says; a finger on the bar goes first."""
        if not self._held and value != self._value:
            self._value = value
            self.update()

    def _send(self):
        if self._value != self._sent:
            self._sent = self._value
            self.moved.emit(self._value)

    def _follow(self, x: float):
        r = self.height() / 2
        self._value = round(max(0.0, min(1.0, (x - r) / (self.width() - 2 * r))) * 100)
        self.update()

    def mousePressEvent(self, event):
        if self.isEnabled():
            self._held, self._sent = True, None
            self._follow(event.position().x())
            self._pace.start()

    def mouseMoveEvent(self, event):
        if self._held:
            self._follow(event.position().x())

    def mouseReleaseEvent(self, event):
        if self._held:
            self._let_go()
            self._send()

    def _let_go(self):
        self._held = False
        self._pace.stop()
        self.update()

    # The device can go away under the finger; then the release never gets here
    def hideEvent(self, event):
        self._let_go()

    def changeEvent(self, event):
        super().changeEvent(event)
        if not self.isEnabled() and self._held:
            self._let_go()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        r = h / 2
        x = r + (w - 2 * r) * self._value / 100
        track = QRectF(0, 0, w, h)
        plate(p, track, alpha(TEXT, 0.05), alpha(MINT, 0.38) if self.isEnabled() else alpha(TEXT, 0.12), 14)
        if self.isEnabled():
            glow = QLinearGradient(0, 0, w, 0)
            glow.setColorAt(0, alpha(MINT, 0.50))
            glow.setColorAt(1, alpha(VIOLET, 0.80))
            p.save()
            p.setClipRect(QRectF(0, 0, x, h))
            p.fillPath(cut_path(track.adjusted(5, 5, -5, -5), 11), glow)
            p.restore()
            grow = 4 if self._held else 7
            p.fillPath(cut_path(QRectF(x - r + grow, grow, h - 2 * grow, h - 2 * grow), 10), QColor(MINT))
            p.setPen(QColor(INK))
            p.setFont(type_of(20, QFont.Weight.Bold))
            p.drawText(QRectF(x - r, 0, h, h), Qt.AlignmentFlag.AlignCenter, str(self._value))
        else:
            p.setPen(QColor(LIGHT))
            p.setFont(type_of(px(20), QFont.Weight.Medium))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "This device sets its own volume")


class _Keys(QWidget):
    """A few keys in one drawing. A key repeats while the finger stays down."""

    pressed = pyqtSignal(str)
    owns_drag = True

    def __init__(self, width: int, height: int):
        super().__init__()
        self.setFixedSize(width, height)
        self._down = None
        self._again = QTimer(self)
        self._again.timeout.connect(self._repeat)

    def _press(self, key: str | None, repeats: bool = True):
        self._down = key
        self.update()
        if key and repeats:
            self._again.start(450)
        if key:
            self.pressed.emit(key)

    def _repeat(self):
        self._again.setInterval(150)
        self.pressed.emit(self._down)

    def _let_go(self):
        self._again.stop()
        self._down = None
        self.update()

    def mouseReleaseEvent(self, event):
        self._let_go()

    def hideEvent(self, event):
        self._let_go()


class ArrowRing(_Keys):
    """The arrows and OK of a TV remote, as one large ring: up, down, left, right or ok."""

    def __init__(self, size: int = 384):
        super().__init__(size, size)

    def part_at(self, pos: QPointF) -> str | None:
        """The key under this spot; None outside the ring."""
        dx, dy = pos.x() - self.width() / 2, pos.y() - self.height() / 2
        far = math.hypot(dx, dy) / (self.width() / 2)
        if far > 1:
            return None
        if far < 0.40:
            return 'ok'
        if abs(dx) > abs(dy):
            return 'right' if dx > 0 else 'left'
        return 'down' if dy > 0 else 'up'

    def mousePressEvent(self, event):
        key = self.part_at(event.position())
        self._press(key, repeats=key != 'ok')

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        s = self.width()
        c = QPointF(s / 2, s / 2)
        ring = QPainterPath()
        ring.addEllipse(c, s / 2 - 1, s / 2 - 1)
        hole = QPainterPath()
        hole.addEllipse(c, s * 0.205, s * 0.205)
        shade = QRadialGradient(c, s / 2)
        shade.setColorAt(0.4, alpha(TEXT, 0.07))
        shade.setColorAt(1, alpha(TEXT, 0.17))
        p.fillPath(ring.subtracted(hole), shade)
        p.setPen(QPen(alpha(TEXT, 0.16), 1.5))
        p.drawEllipse(c, s / 2 - 1.5, s / 2 - 1.5)
        if self._down and self._down != 'ok':
            wedge = QPainterPath(c)
            wedge.arcTo(QRectF(1, 1, s - 2, s - 2), {'right': -45, 'up': 45, 'left': 135, 'down': 225}[self._down], 90)
            p.fillPath(wedge.subtracted(hole), alpha(MINT, 0.35))
        for sign, dx, dy in (('up', 0, -1), ('down', 0, 1), ('left', -1, 0), ('right', 1, 0)):
            paint_sign(p, sign, c + QPointF(dx, dy) * s * 0.355, s * 0.085, QColor(TEXT))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(MINT).darker(118 if self._down == 'ok' else 100))
        p.drawEllipse(c, s * 0.175, s * 0.175)
        p.setPen(QColor(INK))
        p.setFont(type_of(28, QFont.Weight.Bold))
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "OK")


class VolumeRocker(_Keys):
    """Louder above (plus), quieter below (minus), as on the side of a remote."""

    def __init__(self, width: int = 108, height: int = 292):
        super().__init__(width, height)

    def mousePressEvent(self, event):
        self._press('plus' if event.position().y() < self.height() / 2 else 'minus')

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        area = QRectF(self.rect())
        plate(p, area, alpha(TEXT, 0.07), alpha(MINT, 0.38), 20)
        body = cut_path(area.adjusted(1.5, 1.5, -1.5, -1.5), 19)
        if self._down:
            half = QPainterPath()
            half.addRect(QRectF(0, 0 if self._down == 'plus' else h / 2, w, h / 2))
            p.fillPath(body.intersected(half), alpha(MINT, 0.35))
        paint_sign(p, 'plus', QPointF(w / 2, w * 0.55), 28, QColor(TEXT))
        paint_sign(p, 'minus', QPointF(w / 2, h - w * 0.55), 28, QColor(TEXT))
        paint_sign(p, 'sound', QPointF(w / 2, h / 2), 28, alpha(TEXT, 0.6))


class Artwork(QWidget):
    """A picture that fills its square, with two corners cut; letters or a sign until there is one."""

    clicked = pyqtSignal()

    def __init__(self, size: int, cut: int = 12):
        super().__init__()
        self.setFixedSize(size, size)
        self._cut = cut
        self._content = (None, "", "", "")
        self._lit = self._down = False

    def show_art(self, photo: QPixmap | None, letters: str = "", paper: str = SHEET, ink: str = LIGHT):
        """letters can also be 'sign:tv' and the like."""
        content = (photo, letters, paper, ink)
        if content != self._content:
            self._content = content
            self.update()

    def set_lit(self, lit: bool):
        """A mint line around it, for what is on now."""
        if lit != self._lit:
            self._lit = lit
            self.update()

    def mousePressEvent(self, event):
        self._down = True
        self.update()

    def mouseReleaseEvent(self, event):
        was, self._down = self._down, False
        self.update()
        if was and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()

    def leaveEvent(self, event):
        self._down = False
        self.update()

    def paintEvent(self, event):
        photo, letters, paper, ink = self._content
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        inset = 5 if self._lit else 2 if self._down else 0
        area = QRectF(self.rect()).adjusted(inset, inset, -inset, -inset)
        shape = cut_path(area, self._cut)
        p.save()
        p.setClipPath(shape)
        if photo:
            side = min(photo.width(), photo.height())
            p.fillRect(area, QColor("white"))
            p.drawPixmap(area, photo, QRectF((photo.width() - side) / 2, (photo.height() - side) / 2, side, side))
        else:
            shade = QLinearGradient(area.topLeft(), area.bottomRight())
            shade.setColorAt(0, QColor(paper).lighter(125 if letters.startswith("sign:") else 108))
            shade.setColorAt(1, QColor(paper).darker(112))
            p.fillRect(area, shade)
            if letters.startswith("sign:"):
                paint_sign(p, letters[5:], area.center(), area.width() * 0.36, QColor(ink))
            elif letters:
                p.setPen(QColor(ink))
                p.setFont(type_of(int(area.width() * (0.34 if len(letters) < 4 else 0.22)), QFont.Weight.Bold))
                p.drawText(area, Qt.AlignmentFlag.AlignCenter, letters)
        if self._down:
            p.fillRect(area, alpha(INK, 0.35))
        p.restore()
        if self._lit:
            p.setPen(QPen(QColor(MINT), 3))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(cut_path(QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5), self._cut + 2))


class Tab(QPushButton):
    """A tab with a sign, a name and optionally a second line."""

    def __init__(self, sign: str, name: str):
        super().__init__()
        self.sign, self.name, self.note = sign, name, ""
        self.setAccessibleName(name)
        self.setCheckable(True)
        self.setFixedHeight(TOUCH)
        self._fit()

    def set_note(self, note: str):
        """The second line; the tab grows with it."""
        if note != self.note:
            self.note = note
            self._fit()
            self.update()

    def _fit(self):
        name = QFontMetricsF(type_of(px(20))).horizontalAdvance(self.name)
        note = QFontMetricsF(type_of(px(18), QFont.Weight.Medium)).horizontalAdvance(self.note)
        self.setFixedWidth(int(min(280, max(name, note) + (80 if self.sign else 44))))

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        on = self.isChecked()
        fill, border, _ = button_look(True, self.isDown(), None, on, self.width())
        plate(p, QRectF(self.rect()), QBrush(fill), border)
        left = 22.0
        if self.sign:
            paint_sign(p, self.sign, QPointF(34, 32), 26, QColor(MINT if on else LIGHT))
            left = 60.0
        room = self.width() - left - 16
        p.setPen(QColor(TEXT if on else LIGHT))
        p.setFont(type_of(px(20)))
        flags = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        text = p.fontMetrics().elidedText(self.name, Qt.TextElideMode.ElideRight, int(room))
        p.drawText(QRectF(left, 6 if self.note else 0, room, 28 if self.note else 64), flags, text)
        if self.note:
            p.setFont(type_of(px(18), QFont.Weight.Medium))
            p.setPen(QColor(LIGHT if on else MUTED))
            p.drawText(QRectF(left, 33, room, 26), flags,
                       p.fontMetrics().elidedText(self.note, Qt.TextElideMode.ElideRight, int(room)))


class AppTile(QPushButton):
    """An app on the TV, in its own colours."""

    def __init__(self, name: str, paper: str, ink: str):
        super().__init__()
        self.name, self.paper, self.ink = name, paper, ink
        self.setAccessibleName(name)
        self.setFixedHeight(74)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        area = QRectF(self.rect())
        body = cut_path(area, 14)
        shade = QLinearGradient(area.topLeft(), area.bottomRight())
        shade.setColorAt(0, QColor(self.paper).lighter(112))
        shade.setColorAt(1, QColor(self.paper).darker(118))
        p.fillPath(body, shade)
        if self.isDown():
            p.fillPath(body, alpha(INK, 0.35))
        p.setPen(QColor(self.ink))
        p.setFont(type_of(23, QFont.Weight.Bold))
        p.drawText(area, Qt.AlignmentFlag.AlignCenter, self.name)
