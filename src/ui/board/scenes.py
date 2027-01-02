"""
Backgrounds the dashboard paints itself, in the colours and corners someone chose. Every time the same: chance has a fixed seed.

They keep dark and quiet at the left, where most of the words are. A scene paints on the ground, in a space 720 high.
"""

import math
import random

from PyQt6.QtCore import QLineF, QPointF, QRectF, QSize, Qt
from PyQt6.QtGui import QBrush, QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient

from look import BASE, Look

from .draw import alpha, cut_path

HIGH = 720
GROUND = "#050d0a"      # Our name of the colour behind everything


def _blend(along: QLinearGradient | QRadialGradient, *stops) -> QLinearGradient | QRadialGradient:
    """A gradient with these stops: where, which colour, and how strong."""
    for at, color, strength in stops:
        along.setColorAt(at, alpha(color, strength))
    return along


def plates(p: QPainter, wide: float, look: Look, one: str, two: str):
    """Large panes of glass beside and behind each other, with the corners of a sheet."""
    chance = random.Random(11)
    for depth, (unit, strength) in enumerate(((118, 0.45), (196, 1.0))):
        gap = 14 + 8 * depth
        x = -unit * 0.4
        while x < wide:
            w = unit * chance.choice((1, 1, 1.6))
            y = -unit * chance.uniform(0.1, 0.9)
            while y < HIGH:
                h = unit * chance.choice((0.7, 1, 1.5))
                area, shown = QRectF(x, y, w, h), strength * (0.2 + 0.8 * min(1.0, max(0.0, (x + w / 2) / wide)) ** 2)
                if chance.random() < (0.5 if depth else 0.75):
                    shape = cut_path(area, 30 if depth else 18, look)
                    p.fillPath(shape, _blend(QLinearGradient(area.topLeft(), area.bottomRight()), (0, one, 0.15 * shown), (1, two, 0.09 * shown)))
                    lit = chance.random() < 0.3
                    p.setPen(QPen(_brush(area, one, two, (0.85 if lit else 0.34) * shown), 1.8 if lit else 1.2))
                    p.drawPath(shape)
                y += h + gap
            x += w + gap


def _brush(area: QRectF, one: str, two: str, strength: float):
    """From one colour to the other, across a pane."""
    return QBrush(_blend(QLinearGradient(area.topLeft(), area.bottomRight()), (0, one, strength), (1, two, strength * 0.8)))


def contours(p: QPainter, wide: float, look: Look, one: str, two: str):
    """The lines of a map of hills."""
    chance, step = random.Random(5), 12
    hills = [(chance.uniform(0.15, 1.1) * wide, chance.uniform(-0.1, 1.1) * HIGH, chance.uniform(110, 270), chance.uniform(-0.7, 1)) for _ in range(15)]
    columns, rows = int(wide / step) + 2, HIGH // step + 2
    land = [[9 * sum(up * math.exp(-((x * step - hx) ** 2 + (y * step - hy) ** 2) / (2 * r * r)) for hx, hy, r, up in hills)
             for x in range(columns)] for y in range(rows)]
    thin, thick = [], []
    for y in range(rows - 1):
        for x in range(columns - 1):
            around = ((x, y, land[y][x]), (x + 1, y, land[y][x + 1]), (x + 1, y + 1, land[y + 1][x + 1]), (x, y + 1, land[y + 1][x]))
            low, high = min(v for *_, v in around), max(v for *_, v in around)
            for level in range(math.ceil(low), math.ceil(high)):
                ends = [QPointF((ax + (bx - ax) * (level - a) / (b - a)) * step, (ay + (by - ay) * (level - a) / (b - a)) * step)
                        for (ax, ay, a), (bx, by, b) in zip(around, (*around[1:], around[0]), strict=True) if (a < level) != (b < level)]
                (thick if level % 4 == 0 else thin).extend(QLineF(*ends[i:i + 2]) for i in range(0, len(ends) - 1, 2))
    for lines, strength, width in ((thin, 0.26, 1.1), (thick, 0.55, 1.7)):
        across = _blend(QLinearGradient(0, HIGH * 0.2, wide, HIGH * 0.8), (0, one, 0.10 * strength), (0.4, one, 0.45 * strength),
                        (0.75, one, strength), (1, two, strength))
        p.setPen(QPen(QBrush(across), width, cap=Qt.PenCapStyle.FlatCap))
        p.drawLines(lines)


def aurora(p: QPainter, wide: float, look: Look, one: str, two: str):
    """Northern lights over dark hills."""
    chance = random.Random(3)
    p.setPen(Qt.PenStyle.NoPen)
    for _ in range(150):
        at, size = QPointF(chance.uniform(0, wide), chance.uniform(0, HIGH * 0.7)), chance.uniform(0.5, 1.3)
        p.setBrush(alpha(look.of("#edf3f6"), chance.uniform(0.12, 0.5)))
        p.drawEllipse(at, size, size)
    for foot, tall, phase, strength in ((0.44, 330, 0.4, 0.30), (0.56, 290, 2.1, 0.44), (0.66, 210, 4.0, 0.34)):
        for x in range(0, int(wide) + 4, 4):
            s = x / wide
            low = HIGH * foot + 58 * math.sin(4.4 * s + phase) + 20 * math.sin(11 * s + 2 * phase)
            ray = 0.66 + 0.2 * math.sin(41 * s + phase) + 0.14 * math.sin(97 * s + 3 * phase)
            high, shown = low - tall * (0.75 + 0.35 * ray), strength * ray * min(1.0, 0.14 + 1.15 * s ** 1.5)
            curtain = _blend(QLinearGradient(0, high, 0, low + 22), (0, two, 0), (0.45, two, 0.55 * shown), (0.86, one, shown), (1, one, 0))
            p.fillRect(QRectF(x, high, 4, low + 22 - high), curtain)
    for depth, (base, swell) in enumerate(((0.74, 46), (0.83, 36), (0.92, 26))):
        hill = QPainterPath(QPointF(0, HIGH))
        for x in range(0, int(wide) + 16, 8):
            hill.lineTo(x, HIGH * base - swell * (math.sin(x / (210 - 40 * depth) + depth * 2) + 0.4 * math.sin(x / 67 + depth)))
        hill.lineTo(wide + 16, HIGH)
        p.fillPath(hill, QColor(look.of(GROUND)).darker(100 + 25 * depth))
        p.strokePath(hill, QPen(QBrush(_blend(QLinearGradient(0, 0, wide, 0), (0, one, 0.03), (1, one, 0.22 - 0.06 * depth))), 1.2))


def web(p: QPainter, wide: float, look: Look, one: str, two: str):
    """A large web with drops in it, lit from its middle."""
    chance, middle, far = random.Random(8), QPointF(wide * 0.79, HIGH * 0.40), wide * 0.86
    spokes = [(i + chance.uniform(-0.24, 0.24)) * math.tau / 17 for i in range(17)]

    def at(spoke: int, reach: float) -> QPointF:
        angle = spokes[spoke % len(spokes)]
        return QPointF(middle.x() + reach * math.cos(angle), middle.y() + reach * math.sin(angle))
    glow = _blend(QRadialGradient(middle, far * 0.55), (0, one, 0.13), (0.5, two, 0.07), (1, two, 0))
    p.fillRect(QRectF(0, 0, wide, HIGH), QBrush(glow))
    light = QBrush(_blend(QRadialGradient(middle, far), (0, one, 0.60), (0.35, one, 0.36), (0.65, two, 0.26), (1, two, 0.05)))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(light, 1.3))
    for i in range(len(spokes)):
        p.drawLine(middle, at(i, far * 1.3))
    drops, reach = [], 26.0
    while reach < far:
        p.setPen(QPen(light, 1.0))
        for i in range(len(spokes)):
            if chance.random() < 0.04:          # A thread that broke
                continue
            begin, end = at(i, reach * chance.uniform(0.985, 1.015)), at(i + 1, reach * chance.uniform(0.985, 1.015))
            half = (begin + end) / 2
            thread = QPainterPath(begin)
            thread.quadTo(half + (middle - half) * 0.17, end)
            p.drawPath(thread)
            if chance.random() < 0.13:
                drops.append((begin, chance.uniform(1.4, 3.0), max(0.15, 1 - reach / far)))
        reach *= 1.19
        reach += 7
    p.setPen(Qt.PenStyle.NoPen)
    for place, size, strength in drops:
        p.fillRect(QRectF(place.x() - 5 * size, place.y() - 5 * size, 10 * size, 10 * size),
                   QBrush(_blend(QRadialGradient(place, 5 * size), (0, one, 0.4 * strength), (1, one, 0))))
        p.setBrush(alpha(look.of("#edf3f6"), 0.75 * strength))
        p.drawEllipse(place, size * 0.6, size * 0.6)


SCENES = {'plates': plates, 'contours': contours, 'aurora': aurora, 'web': web}


def paint(name: str, look: Look, size: QSize) -> QImage:
    """One of them, at this size."""
    image = QImage(size, QImage.Format.Format_RGB32)
    image.fill(QColor(look.of(GROUND)))
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    scale = size.height() / HIGH
    p.scale(scale, scale)
    SCENES[name](p, size.width() / scale, look, look.of(BASE['accent']), look.of(BASE['second']))
    p.end()
    return image
