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


def circuit(p: QPainter, wide: float, look: Look, one: str, two: str):
    """Traces over a circuit board, that bend the way the corners do, to a chip at the right."""
    chance, step, bend = random.Random(21), 18, look.shapes[0]
    chip = QRectF(wide * 0.80, HIGH * 0.70, 150, 150)
    across = QBrush(_blend(QLinearGradient(0, 0, wide, 0), (0, one, 0.07), (0.5, one, 0.24), (0.85, one, 0.60), (1, two, 0.60)))
    p.setBrush(Qt.BrushStyle.NoBrush)
    ends = []
    for side in range(4):
        for i in range(7):
            out = (i + 0.9) * 150 / 7.8
            if side < 2:        # To the left and to the right
                here, way = QPointF(chip.right() if side else chip.left(), chip.top() + out), QPointF(1 if side else -1, 0)
            else:
                here, way = QPointF(chip.left() + out, chip.bottom() if side == 3 else chip.top()), QPointF(0, 1 if side == 3 else -1)
            line, turned = QPainterPath(here), way
            far = abs(i - 3) * step + 2 * step      # Longer than the largest bend
            for leg in range(chance.choice((3, 5, 5, 7))):
                size = 16 * look.size
                there = here + turned * (far if not leg else step * chance.randint(4, 17))
                aside = QPointF(turned.y(), turned.x()) * (chance.choice((1, -1)) if i == 3 else 1 if i > 3 else -1) if turned == way else way
                line.lineTo(there - turned * size)
                if bend == 'round':
                    line.quadTo(there, there + aside * size)
                elif bend == 'square':
                    line.lineTo(there)
                line.lineTo(there + aside * size)
                here, turned = there + aside * size, aside
            here += turned * step * 2
            line.lineTo(here)
            p.setPen(QPen(across, 2.2 if i % 3 == 0 else 1.3))
            p.drawPath(line)
            ends.append(here)
    for end in ends:
        p.setPen(QPen(across, 1.6))
        p.drawEllipse(end, 5, 5)
    p.fillPath(cut_path(chip, 20, look), _blend(QLinearGradient(chip.topLeft(), chip.bottomRight()), (0, one, 0.20), (1, two, 0.16)))
    p.setPen(QPen(_brush(chip, one, two, 0.9), 2))
    p.drawPath(cut_path(chip, 20, look))
    p.setPen(QPen(_brush(chip, one, two, 0.4), 1.2))
    p.drawPath(cut_path(chip.adjusted(26, 26, -26, -26), 14, look))


def racks(p: QPainter, wide: float, look: Look, one: str, two: str):
    """Cabinets with servers and their lights, one row behind the other."""
    chance = random.Random(4)
    floor = HIGH * 0.985
    for depth, (w, h, strength) in enumerate(((120, 400, 0.50), (176, 590, 1.0))):
        x = wide + 30 - depth * 46
        while x > -w:
            x -= w + 16 + 12 * depth
            shown = strength * (0.12 + 0.88 * min(1.0, max(0.0, x / wide)) ** 1.4)
            body = QRectF(x, floor - h - (1 - depth) * 34, w, h)
            p.fillPath(cut_path(body, 20, look), alpha(look.of(GROUND), 0.9))
            p.fillPath(cut_path(body, 20, look), _blend(QLinearGradient(body.topLeft(), body.bottomRight()), (0, one, 0.13 * shown), (1, two, 0.10 * shown)))
            p.setPen(QPen(_brush(body, one, two, 0.60 * shown), 1.4))
            p.drawPath(cut_path(body, 20, look))
            y, unit = body.top() + 24, w / 7
            while y < body.bottom() - 30:
                high = unit * chance.choice((0.9, 0.9, 1.9))
                area = QRectF(x + 12, y, w - 24, high)
                p.setPen(QPen(alpha(one, 0.22 * shown), 1))
                p.drawPath(cut_path(area, 6, look))
                p.setPen(Qt.PenStyle.NoPen)
                for n in range(chance.randint(1, 4)):
                    lamp, ink = QPointF(area.right() - 10 - 9 * n, y + unit * 0.45), two if chance.random() < 0.25 else one
                    p.fillRect(QRectF(lamp.x() - 9, lamp.y() - 9, 18, 18), QBrush(_blend(QRadialGradient(lamp, 9), (0, ink, 0.5 * shown), (1, ink, 0))))
                    p.fillRect(QRectF(lamp.x() - 2, lamp.y() - 2, 4, 4), alpha(ink, min(1, 1.3 * shown)))
                for n in range(int((w - 80) / 7)):
                    p.fillRect(QRectF(area.left() + 8 + 7 * n, y + unit * 0.28, 3, unit * 0.34), alpha(one, 0.13 * shown))
                y += high + 5


def horizon(p: QPainter, wide: float, look: Look, one: str, two: str):
    """A plain of lines up to a low sun."""
    line, sun = HIGH * 0.70, QPointF(wide * 0.80, HIGH * 0.70)
    p.save()
    p.setClipRect(QRectF(0, 0, wide, line))
    p.fillRect(QRectF(0, 0, wide, line), QBrush(_blend(QRadialGradient(sun, wide * 0.5), (0, two, 0.42), (0.45, two, 0.15), (1, two, 0))))
    disc = QPainterPath()
    disc.addEllipse(sun, 168, 168)
    for i in range(7):          # Bars through it, closer together further up
        bars = QPainterPath()
        bars.addRect(QRectF(sun.x() - 170, line - 16 - 21 * i, 340, 9 - i))
        disc = disc.subtracted(bars)
    p.fillPath(disc, _blend(QLinearGradient(0, line - 168, 0, line), (0, one, 0.50), (1, two, 0.50)))
    p.restore()
    across = QBrush(_blend(QLinearGradient(0, 0, wide, 0), (0, one, 0.10), (0.8, one, 0.55), (1, one, 0.42)))
    p.setPen(QPen(across, 1.2))
    for i in range(-34, 35):
        p.drawLine(QPointF(sun.x() + i * 26, line), QPointF(sun.x() + i * 210, HIGH))
    deep = 1.0
    while line + 300 / deep > line + 4:
        if 300 / deep < HIGH - line:
            p.drawLine(QPointF(0, line + 300 / deep), QPointF(wide, line + 300 / deep))
        deep *= 1.24
    p.setPen(QPen(across, 2.2))
    p.drawLine(QPointF(0, line), QPointF(wide, line))


def pulse(p: QPainter, wide: float, look: Look, one: str, two: str):
    """Measurements, line behind line, with a mountain in them."""
    chance = random.Random(16)
    for row in range(26):
        base, shown = HIGH * 0.30 + row * 19.5, (row + 7) / 33
        bumps = [(chance.gauss(0.77, 0.10) * wide, chance.uniform(12, 60), chance.uniform(10, 62)) for _ in range(9)]
        bumps += [(chance.uniform(0, 0.5) * wide, chance.uniform(20, 70), chance.uniform(2, 11)) for _ in range(5)]
        points = [QPointF(x, base - sum(up * math.exp(-((x - at) / w) ** 2) for at, w, up in bumps if abs(x - at) < 3 * w) - chance.uniform(0, 1.6))
                  for x in range(0, int(wide) + 10, 9)]
        under = QPainterPath(points[0])
        for point in points[1:]:
            under.lineTo(point)
        edge = QPainterPath(under)
        under.lineTo(wide + 8, base + 60)
        under.lineTo(0, base + 60)
        p.fillPath(under, QColor(look.of(GROUND)))
        ink = _blend(QLinearGradient(0, 0, wide, 0), (0, one, 0.08 * shown), (0.45, one, 0.30 * shown),
                     (0.75, one, 0.80 * shown), (1, two, 0.60 * shown))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.strokePath(edge, QPen(QBrush(ink), 1.5))


def skyline(p: QPainter, wide: float, look: Look, one: str, two: str):
    """A city at night over water, with a light here and there."""
    chance, water = random.Random(9), HIGH * 0.80
    glow = QPointF(wide * 0.78, water)
    p.fillRect(QRectF(0, 0, wide, water), QBrush(_blend(QRadialGradient(glow, wide * 0.55), (0, two, 0.34), (0.5, two, 0.10), (1, two, 0))))
    for depth, strength in enumerate((0.35, 0.65, 1.0)):
        x = -20.0
        while x < wide:
            w = chance.uniform(34, 84) * (0.7 + 0.25 * depth)
            near = math.exp(-((x + w / 2 - glow.x()) / (wide * 0.27)) ** 2)
            h = (70 + chance.uniform(0, 120) + near * chance.uniform(90, 330)) * (1.15 - 0.24 * depth)
            body, shown = QRectF(x, water - h, w, h + 40), strength * (0.16 + 0.84 * min(1.0, x / wide if x > 0 else 0) ** 1.4)
            p.save()
            p.setClipRect(QRectF(0, 0, wide, water))
            shape = cut_path(body, 12, look)
            p.fillPath(shape, QColor(look.of(GROUND)))
            p.fillPath(shape, _blend(QLinearGradient(0, body.top(), 0, water), (0, one, 0.13 * shown), (1, two, 0.10 * shown)))
            p.setPen(QPen(alpha(one, 0.34 * shown), 1.1))
            p.drawPath(shape)
            p.restore()
            for wy in range(int(body.top()) + 18, int(water) - 8, 13):
                for wx in range(int(x) + 8, int(x + w) - 8, 10):
                    if chance.random() < 0.16:
                        p.fillRect(QRectF(wx, wy, 4, 6), alpha(two if chance.random() < 0.3 else one, 0.75 * shown))
            x += w + chance.uniform(-6, 14)
    p.fillRect(QRectF(0, water, wide, HIGH - water), QBrush(_blend(QLinearGradient(0, water, 0, HIGH), (0, two, 0.16), (1, two, 0.02))))
    for _ in range(170):        # What the water gives back
        x, y = chance.gauss(0.74, 0.22) * wide, water + 4 + (HIGH - water) * chance.random() ** 1.4
        p.fillRect(QRectF(x, y, chance.uniform(14, 70), 1.6), alpha(two if chance.random() < 0.4 else one, chance.uniform(0.06, 0.34)))
    p.fillRect(QRectF(0, water - 0.8, wide, 1.6), QBrush(_blend(QLinearGradient(0, 0, wide, 0), (0, one, 0.10), (0.8, one, 0.7), (1, one, 0.4))))


def orbits(p: QPainter, wide: float, look: Look, one: str, two: str):
    """Rings around a planet, with what goes along them."""
    chance, middle = random.Random(12), QPointF(wide * 0.97, HIGH * 0.93)
    p.setPen(Qt.PenStyle.NoPen)
    for _ in range(190):
        size = chance.uniform(0.5, 1.4)
        p.setBrush(alpha(look.of("#edf3f6"), chance.uniform(0.10, 0.5)))
        p.drawEllipse(QPointF(chance.uniform(0, wide), chance.uniform(0, HIGH)), size, size)
    p.setBrush(QBrush(_blend(QRadialGradient(middle, 420), (0, two, 0.30), (1, two, 0))))
    p.drawEllipse(middle, 420, 420)
    for i, far in enumerate((270, 340, 395, 500, 590, 720, 835, 1010, 1190)):
        shown = 0.85 - 0.085 * i
        round_it = QRectF(middle.x() - far, middle.y() - far, 2 * far, 2 * far)
        p.setBrush(Qt.BrushStyle.NoBrush)
        pen = QPen(alpha(one if i % 3 else two, 0.55 * shown), 2.4 if i % 3 == 0 else 1.2)
        if i % 4 == 2:
            pen.setDashPattern([2, 7])
        p.setPen(pen)
        p.drawEllipse(round_it)
        start = chance.uniform(95, 165)
        p.setPen(QPen(alpha(one, 0.9 * shown), 5))
        p.drawArc(round_it, round(start * 16), round(chance.uniform(5, 16) * 16))
        angle = math.radians(chance.uniform(98, 172))
        place = QPointF(middle.x() + far * math.cos(angle), middle.y() - far * math.sin(angle))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(_blend(QRadialGradient(place, 22), (0, one, 0.5 * shown), (1, one, 0))))
        p.drawEllipse(place, 22, 22)
        p.setBrush(alpha(look.of("#edf3f6"), 0.85 * shown))
        p.drawEllipse(place, 3.6, 3.6)
    planet = QPointF(middle.x() - 70, middle.y() - 60)
    p.setBrush(QColor(look.of(GROUND)))
    p.drawEllipse(middle, 200, 200)
    p.setPen(QPen(alpha(one, 0.7), 1.6))
    p.setBrush(QBrush(_blend(QRadialGradient(planet, 260), (0, one, 0.34), (0.6, two, 0.24), (1, two, 0.05))))
    p.drawEllipse(middle, 200, 200)


def _quiet(p: QPainter, wide: float, look: Look):
    """Darker where Home has its weather and its row of figures, so small words don't lie on lines."""
    ground = look.of(GROUND)
    for place, reach, strength in ((QPointF(wide * 0.76, HIGH * 0.46), HIGH * 0.42, 0.55), (QPointF(wide * 0.60, HIGH * 0.90), HIGH * 0.5, 0.40)):
        dark = _blend(QRadialGradient(place, reach), (0, ground, strength), (0.6, ground, strength * 0.7), (1, ground, 0))
        p.fillRect(QRectF(0, 0, wide, HIGH), QBrush(dark))


SCENES = {'plates': plates, 'contours': contours, 'aurora': aurora, 'web': web, 'circuit': circuit, 'racks': racks, 'horizon': horizon,
          'pulse': pulse, 'skyline': skyline, 'orbits': orbits}


def paint(name: str, look: Look, size: QSize, quiet: bool = True) -> QImage:
    """One of them, at this size. quiet leaves room for words on it."""
    image = QImage(size, QImage.Format.Format_RGB32)
    image.fill(QColor(look.of(GROUND)))
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    scale = size.height() / HIGH
    p.scale(scale, scale)
    SCENES[name](p, size.width() / scale, look, look.of(BASE['accent']), look.of(BASE['second']))
    if quiet:
        _quiet(p, size.width() / scale, look)
    p.end()
    return image
