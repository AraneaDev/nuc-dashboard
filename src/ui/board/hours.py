"""
The coming 24 hours of weather as a small chart.
"""

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QWidget

from theme import FONT, LIGHT, MINT, MUTED, VIOLET, px
from wording import degrees

from .draw import alpha, edge_gradient


class HourChart(QWidget):
    """The next 24 hours: temperature as a line, chance of rain as bars."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._temps, self._rain, self._start = [], [], 0
        self.setMinimumHeight(84)

    def set_hours(self, temps, rain, start_hour: int):
        """Degrees and percentages per hour, from start_hour on."""
        known = [t for t in temps if t is not None]
        # An hour without a temperature gets the one before it, so the rain stays under its own hour
        self._temps = []
        for t in temps if known else ():
            self._temps.append(t if t is not None else self._temps[-1] if self._temps else known[0])
        self._rain, self._start = list(rain), start_hour
        self.update()

    def paintEvent(self, event):
        temps = self._temps
        if len(temps) < 2:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = QFont(FONT)
        font.setPixelSize(px(19))
        p.setFont(font)
        w, bottom, top = self.width(), self.height() - 32, 34
        n = len(temps) - 1
        lo, hi = min(temps), max(temps)
        span = max(hi - lo, 4)

        slot = w / (n + 1)
        for i, chance in enumerate(self._rain[:n + 1]):
            if chance:
                h = (bottom - top) * 0.62 * chance / 100
                p.fillRect(QRectF(i * slot + 2, bottom - h, slot - 4, h), alpha(VIOLET, 0.42))
        p.fillRect(QRectF(0, bottom, w, 1), alpha(MINT, 0.18))

        points = [QPointF((i + 0.5) * slot, bottom - 26 - (t - lo) / span * (bottom - top - 26)) for i, t in enumerate(temps)]
        self._line(p, points, w, top, bottom)
        self._ends(p, points, w)
        p.setPen(QColor(MUTED))
        for i in range(0, n + 1, 6):
            text = "now" if i == 0 else f"{(self._start + i) % 24:02d}"
            align = Qt.AlignmentFlag.AlignLeft if i == 0 else Qt.AlignmentFlag.AlignHCenter
            x = 0 if i == 0 else points[i].x() - 30
            p.drawText(QRectF(x, bottom + 5, 60, 26), align, text)

    @staticmethod
    def _line(p: QPainter, points: list[QPointF], w: int, top: int, bottom: int):
        line = QPainterPath(points[0])
        for pt in points[1:]:
            line.lineTo(pt)
        area = QPainterPath(line)
        area.lineTo(points[-1].x(), bottom)
        area.lineTo(points[0].x(), bottom)
        area.closeSubpath()
        fade = QLinearGradient(0, top, 0, bottom)
        fade.setColorAt(0, alpha(MINT, 0.16))
        fade.setColorAt(1, alpha(MINT, 0))
        p.fillPath(area, fade)
        p.setPen(QPen(QBrush(edge_gradient(0, w)), 2.2, cap=Qt.PenCapStyle.RoundCap, join=Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(line)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(MINT))
        p.drawEllipse(points[0], 3.5, 3.5)

    def _ends(self, p: QPainter, points: list[QPointF], w: int):
        """The warmest and the coldest hour, or one of them when it stays the same."""
        temps, lo, hi = self._temps, min(self._temps), max(self._temps)
        p.setPen(QColor(LIGHT))
        for i in dict.fromkeys((temps.index(hi), temps.index(lo))) if f"{lo:.0f}" != f"{hi:.0f}" else (temps.index(hi),):
            text = degrees(temps[i])
            wide = p.fontMetrics().horizontalAdvance(text)
            x = max(0.0, min(w - wide, points[i].x() - wide / 2))
            y = points[i].y() - 32 if i == temps.index(hi) else points[i].y() + 2
            p.drawText(QRectF(x, y, wide + 2, 26), Qt.AlignmentFlag.AlignVCenter, text)
