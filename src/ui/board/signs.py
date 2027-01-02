"""
The signs on buttons: play, lock, search and so on. Each is a few strokes in a square from -1 to 1, drawn at any size.
"""

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF

from theme import FONT

SOLID, ROUND = Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap


class _Pencil:
    """A painter that takes plain numbers. It begins with filled shapes without an outline."""

    def __init__(self, p: QPainter, ink: QColor):
        self.p, self._ink = p, ink
        self.fill()

    def fill(self, outline: float = 0):
        """Filled shapes. outline: a line around them of this width, which makes their corners round."""
        self.p.setBrush(self._ink)
        self.p.setPen(QPen(self._ink, outline, SOLID, ROUND, Qt.PenJoinStyle.RoundJoin) if outline else Qt.PenStyle.NoPen)

    def stroke(self, width: float = 0.2, join=Qt.PenJoinStyle.RoundJoin, cap=ROUND):
        """Only lines from here on."""
        self.p.setBrush(Qt.BrushStyle.NoBrush)
        self.p.setPen(QPen(self._ink, width, SOLID, cap, join))

    def line(self, *numbers: float):
        """Along these points."""
        self.p.drawPolyline(self.points(*numbers))

    def shape(self, *numbers: float):
        """The same, closed."""
        self.p.drawPolygon(self.points(*numbers))

    @staticmethod
    def points(*numbers: float) -> QPolygonF:
        """x and y of each, one after the other."""
        return QPolygonF([QPointF(x, y) for x, y in zip(numbers[::2], numbers[1::2], strict=True)])

    def box(self, x: float, y: float, wide: float, high: float, corner: float = 0):
        """corner: the radius of its corners."""
        self.p.drawRoundedRect(QRectF(x, y, wide, high), corner, corner)

    def dot(self, x: float, y: float, wide: float, high: float = 0):
        """Around a point. wide and high: from there to the edge."""
        self.p.drawEllipse(QPointF(x, y), wide, high or wide)

    def arc(self, x: float, y: float, size: float, start: int, span: int):
        """Part of the circle in this square, in degrees against the clock from three o'clock."""
        self.p.drawArc(QRectF(x, y, size, size), start * 16, span * 16)


BEVEL, SQUARE = Qt.PenJoinStyle.BevelJoin, Qt.PenCapStyle.SquareCap


def _play(d: _Pencil):
    d.fill(0.22)
    d.shape(-0.5, -0.72, 0.78, 0, -0.5, 0.72)


def _pause(d: _Pencil):
    d.box(-0.68, -0.8, 0.46, 1.6, 0.12)
    d.box(0.22, -0.8, 0.46, 1.6, 0.12)


def _stop(d: _Pencil):
    d.box(-0.66, -0.66, 1.32, 1.32, 0.16)


def _next(d: _Pencil):
    d.fill(0.16)
    d.shape(-0.72, -0.66, 0.36, 0, -0.72, 0.66)
    d.box(0.58, -0.7, 0.12, 1.4, 0.05)


def _previous(d: _Pencil):
    d.p.scale(-1, 1)
    _next(d)


def _minus(d: _Pencil):
    d.stroke()
    d.line(-0.75, 0, 0.75, 0)


def _plus(d: _Pencil):
    _minus(d)
    d.line(0, -0.75, 0, 0.75)


def _arrow(degrees: int):
    def arrow(d: _Pencil):
        d.p.rotate(degrees)
        d.stroke()
        d.line(-0.3, -0.62, 0.32, 0, -0.3, 0.62)
    return arrow


def _power(d: _Pencil):
    d.stroke()
    d.arc(-0.78, -0.7, 1.56, -235, 290)
    d.line(0, -0.95, 0, -0.1)


def _back(d: _Pencil):
    d.stroke()
    path = QPainterPath(QPointF(-0.35, -0.8))
    path.lineTo(-0.85, -0.3)
    path.lineTo(-0.35, 0.2)
    path.moveTo(-0.85, -0.3)
    path.lineTo(0.3, -0.3)
    path.arcTo(QRectF(-0.22, -0.3, 1.04, 1.04), 90, -180)
    path.lineTo(-0.3, 0.74)
    d.p.drawPath(path)


def _mic(d: _Pencil):
    d.box(-0.3, -0.95, 0.6, 1.1, 0.3)
    d.stroke(0.17)
    d.arc(-0.6, -0.75, 1.2, 180, 180)
    d.line(0, 0.45, 0, 0.85)
    d.line(-0.35, 0.85, 0.35, 0.85)


def _home(d: _Pencil):
    d.stroke()
    path = QPainterPath()       # In one go, as the roof and the walls cross
    path.addPolygon(d.points(-0.9, -0.05, 0, -0.82, 0.9, -0.05))
    path.addPolygon(d.points(-0.62, -0.25, -0.62, 0.8, 0.62, 0.8, 0.62, -0.25))
    d.p.drawPath(path)


def _horn(d: _Pencil):
    d.shape(-0.92, -0.3, -0.55, -0.3, -0.08, -0.72, -0.08, 0.72, -0.55, 0.3, -0.92, 0.3)
    d.stroke(0.17)


def _sound(d: _Pencil):
    _horn(d)
    for r in (0.36, 0.74):
        d.arc(0.02 - r, -r, 2 * r, -45, 90)


def _mute(d: _Pencil):
    _horn(d)
    d.line(0.28, -0.3, 0.88, 0.3)
    d.line(0.88, -0.3, 0.28, 0.3)


def _moon(d: _Pencil):
    moon, bite = QPainterPath(), QPainterPath()
    moon.addEllipse(QPointF(0, 0), 85, 85)
    bite.addEllipse(QPointF(42, -32), 72, 72)
    d.p.scale(0.01, 0.01)       # Cutting shapes out of each other is only smooth at a large size
    d.p.drawPath(moon.subtracted(bite))


def _lock(d: _Pencil):
    d.box(-0.66, -0.1, 1.32, 0.98, 0.16)
    d.stroke(0.2, BEVEL, SQUARE)
    path = QPainterPath(QPointF(-0.4, -0.1))
    path.lineTo(-0.4, -0.45)
    path.arcTo(QRectF(-0.4, -0.88, 0.8, 0.8), 180, -180)
    path.lineTo(0.4, -0.1)
    d.p.drawPath(path)


def _grid(d: _Pencil):
    for x in (-0.82, 0.12):
        for y in (-0.82, 0.12):
            d.box(x, y, 0.7, 0.7, 0.14)


def _sliders(d: _Pencil):
    d.stroke(0.16)
    for y in (-0.6, 0, 0.6):
        d.line(-0.85, y, 0.85, y)
    d.fill()
    for x, y in ((0.35, -0.6), (-0.4, 0), (0.1, 0.6)):
        d.dot(x, y, 0.24)


def _letters(d: _Pencil):
    font = QFont(FONT)
    font.setPixelSize(100)
    font.setWeight(QFont.Weight.Bold)
    for text, size, x in (("A", 1.7, -1.02), ("a", 1.25, 0.2)):
        glyph = QPainterPath()
        glyph.addText(0, 0, font, text)
        d.p.save()
        d.p.translate(x, 0.62)
        d.p.scale(size / 100, size / 100)
        d.p.translate(-glyph.boundingRect().left(), 0)
        d.p.drawPath(glyph)
        d.p.restore()


def _bell(d: _Pencil):
    d.fill(0.12)
    path = QPainterPath(QPointF(-0.72, 0.46))
    path.cubicTo(-0.42, 0.2, -0.5, -0.1, -0.46, -0.3)
    path.cubicTo(-0.4, -0.95, 0.4, -0.95, 0.46, -0.3)
    path.cubicTo(0.5, -0.1, 0.42, 0.2, 0.72, 0.46)
    path.closeSubpath()
    d.p.drawPath(path)
    d.dot(0, 0.76, 0.15, 0.11)


def _close(d: _Pencil):
    d.stroke()
    d.line(-0.6, -0.6, 0.6, 0.6)
    d.line(0.6, -0.6, -0.6, 0.6)


def _refresh(d: _Pencil):
    d.stroke()
    d.arc(-0.74, -0.74, 1.48, 50, 285)
    d.line(0.14, -0.62, 0.56, -0.56, 0.62, -0.98)


def _download(d: _Pencil):
    d.stroke()
    d.line(0, -0.85, 0, 0.3)
    d.line(-0.46, -0.14, 0, 0.34, 0.46, -0.14)
    d.line(-0.82, 0.42, -0.82, 0.82, 0.82, 0.82, 0.82, 0.42)


def _network(d: _Pencil):
    d.stroke(0.16, BEVEL)
    d.line(-0.62, 0.5, -0.62, 0, 0.62, 0, 0.62, 0.5)
    d.line(0, -0.4, 0, 0)
    d.fill()
    for x, y in ((0, -0.62), (-0.62, 0.62), (0.62, 0.62)):
        d.box(x - 0.27, y - 0.27, 0.54, 0.54)


def _box(d: _Pencil):
    d.stroke(0.15)
    d.shape(0, -0.9, 0.8, -0.45, 0.8, 0.45, 0, 0.9, -0.8, 0.45, -0.8, -0.45)
    d.line(-0.8, -0.45, 0, 0, 0.8, -0.45)
    d.line(0, 0, 0, 0.9)


def _list(d: _Pencil):
    d.stroke(0.17)
    for y in (-0.6, 0, 0.6):
        d.line(-0.35, y, 0.85, y)
        d.p.drawPoint(QPointF(-0.8, y))


def _tv(d: _Pencil):
    d.stroke(0.15)
    d.box(-0.95, -0.7, 1.9, 1.2, 0.14)
    d.line(-0.4, 0.8, 0.4, 0.8)


def _search(d: _Pencil):
    d.stroke(0.18)
    d.dot(-0.15, -0.15, 0.62)
    d.line(0.32, 0.32, 0.85, 0.85)


def _shuffle(d: _Pencil):
    d.stroke(0.17)
    for y in (0.5, -0.5):
        d.line(-0.9, y, -0.45, y, 0.3, -y, 0.85, -y)
        d.line(0.6, -y - 0.25, 0.88, -y, 0.6, -y + 0.25)


def _speaker(d: _Pencil):
    d.stroke(0.15, BEVEL, SQUARE)
    d.box(-0.58, -0.95, 1.16, 1.9, 0.18)
    d.dot(0, 0.3, 0.3)
    d.dot(0, -0.5, 0.06)


SIGNS = {
    'play': _play, 'pause': _pause, 'stop': _stop, 'next': _next, 'previous': _previous, 'plus': _plus, 'minus': _minus,
    'right': _arrow(0), 'down': _arrow(90), 'left': _arrow(180), 'up': _arrow(270), 'power': _power, 'back': _back, 'mic': _mic,
    'home': _home, 'sound': _sound, 'mute': _mute, 'moon': _moon, 'lock': _lock, 'grid': _grid, 'sliders': _sliders, 'letters': _letters,
    'bell': _bell, 'close': _close, 'refresh': _refresh, 'download': _download, 'network': _network, 'box': _box, 'list': _list,
    'tv': _tv, 'search': _search, 'shuffle': _shuffle, 'speaker': _speaker,
}


def paint_sign(p: QPainter, sign: str, center: QPointF, size: float, ink: QColor):
    """One of SIGNS in a square of about `size` around center; nothing for "" and the like."""
    if sign not in SIGNS:
        return
    p.save()
    p.translate(center)
    p.scale(size / 2, size / 2)
    SIGNS[sign](_Pencil(p, ink))
    p.restore()
