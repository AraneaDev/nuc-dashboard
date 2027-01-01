"""
Painted charts and meters, and Drawing, the base of what keeps a picture of itself.
"""

import math
import re

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PyQt6.QtWidgets import QSizePolicy, QWidget

from theme import FONT, MINT, MUTED, TEXT, px

from .draw import TONES, alpha, edge_gradient, tabular


def _nice_step(span: float, target_lines: int = 3) -> float:
    """The distance between two rules: 1, 2, 2.5 or 5 times a power of ten."""
    if span <= 0:
        return 1
    raw = span / target_lines
    mag = 10 ** math.floor(math.log10(raw))
    for m in (1, 2, 2.5, 5, 10):
        if raw <= m * mag:
            return m * mag
    return 10 * mag


def _short(labels: list[str]) -> list[str]:
    """Without decimals when none of them says anything: 4 MB/s, not 4.0 MB/s. Beside 2.5 they stay."""
    bare = [re.sub(r"\.0+(?!\d)", "", label) for label in labels]
    return labels if any("." in label for label in bare) else bare


def draw_line(p: QPainter, points: list, pen: QPen):
    """A long line in short pieces: Qt needs several times longer for the whole of it at once."""
    p.setPen(pen)
    for i in range(0, len(points) - 1, 12):
        p.drawPolyline(QPolygonF(points[i:i + 13]))


def fill_under(p: QPainter, area: QPainterPath, color, strength: float, top: float, bottom: float):
    """The fading colour between a line and the foot of its chart."""
    fade = QLinearGradient(0, top, 0, bottom)
    fade.setColorAt(0, alpha(color, strength))
    fade.setColorAt(1, alpha(color, 0))
    p.setRenderHint(QPainter.RenderHint.Antialiasing, False)  # The line covers its edge
    p.fillPath(area, fade)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)


class Drawing(QWidget):
    """A widget that keeps what it drew, for pages that slide and layers that move over them.

    Subclasses paint in draw() and call redraw(), not update(), when something changed.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._picture = None

    def redraw(self):
        """Throw the kept picture away and paint a new one."""
        self._picture = None
        self.update()

    def changeEvent(self, event):
        super().changeEvent(event)
        self._picture = None  # The text size may have changed

    def paintEvent(self, event):
        ratio = self.devicePixelRatioF()
        if self._picture is None or self._picture.size() != self.size() * ratio:
            self._picture = QPixmap(self.size() * ratio)
            self._picture.setDevicePixelRatio(ratio)
            self._picture.fill(Qt.GlobalColor.transparent)
            painter = QPainter(self._picture)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            self.draw(painter)
            painter.end()
        QPainter(self).drawPixmap(0, 0, self._picture)

    def draw(self, p: QPainter):
        """Paint everything; p is smooth already and the ground transparent."""
        raise NotImplementedError


class Sparkline(Drawing):
    """Compact line with a fading fill; no axes. Without a color it runs mint into violet."""

    def __init__(self, color: str | None = None, fill: bool = True, parent=None):
        super().__init__(parent)
        self._values: list[float] = []
        self._color = QColor(color) if color else None
        self._fill = fill
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_values(self, values):
        """Oldest first; None is left out."""
        values = [float(v) for v in (values or []) if v is not None]
        if values != self._values:
            self._values = values
            self.redraw()

    def draw(self, p: QPainter):
        vals = self._values
        if len(vals) < 2:
            return
        dot = 5
        w, h = self.width() - dot, self.height()        # The line ends in the middle of its dot
        lo, hi = min(vals), max(vals)
        span = (hi - lo) or 1
        pad = 6
        n = len(vals) - 1
        pts = [QPointF(i / n * w, pad + (1 - (v - lo) / span) * (h - 2 * pad)) for i, v in enumerate(vals)]
        path = QPainterPath(pts[0])
        for pt in pts[1:]:
            path.lineTo(pt)
        if self._fill:
            area = QPainterPath(path)
            area.lineTo(w, h)
            area.lineTo(0, h)
            area.closeSubpath()
            fill_under(p, area, self._color or MINT, 0.18, 0, h)
        ink = QBrush(self._color) if self._color else QBrush(edge_gradient(0, w))
        draw_line(p, pts, QPen(ink, 3, cap=Qt.PenCapStyle.RoundCap, join=Qt.PenJoinStyle.RoundJoin))
        # Mark the latest value
        p.setBrush(self._color or QColor(MINT))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(pts[-1], dot, dot)


class LineChart(Drawing):
    """Time-series chart: rules at nice steps, labels on the right, newest at the right edge.

    y_max fixes the top; without it the highest value decides, but never under y_least. y_format turns a value into its label.
    """

    def __init__(self, y_max: float | None = None, y_format=None, y_least: float = 1,
                 left_caption: str = "", right_caption: str = "now", parent=None):
        super().__init__(parent)
        self._series = []
        self._y_max, self._y_least = y_max, y_least
        self._fmt = y_format or (lambda v: f"{v:g}")
        self._left_caption = left_caption
        self._right_caption = right_caption
        self._message = ""
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_captions(self, left: str, right: str = "now"):
        """What stands under both ends."""
        if (left, right) != (self._left_caption, self._right_caption):
            self._left_caption, self._right_caption = left, right
            self.redraw()

    def set_message(self, text: str):
        """Shown instead of lines while there is nothing to draw."""
        if text != self._message:
            self._message = text
            self.redraw()

    def set_series(self, series):
        """Lines as (values, color, filled), the front one first. None in the values is a gap."""
        series = [(list(v or []), QColor(c), f) for v, c, f in series]
        if series != self._series:
            self._series = series
            self.redraw()

    def draw(self, p: QPainter):
        font = tabular(QFont(FONT))
        font.setPixelSize(px(19))
        p.setFont(font)
        fm = p.fontMetrics()

        all_vals = [v for s, _, _ in self._series for v in s if v is not None]
        top_val = self._y_max if self._y_max else max([self._y_least, *all_vals])
        step = _nice_step(top_val or 1)
        top_val = step * math.ceil((top_val or 1) / step)

        steps = [i * step for i in range(round(top_val / step) + 1)]
        labels = _short([self._fmt(v) for v in steps])
        # Any label can be the widest ("500 KB/s" beats "1 MB/s")
        label_w = max([30, *map(fm.horizontalAdvance, labels)]) + 14
        caption_h = fm.height() + 6
        plot = QRectF(0, 8, self.width() - label_w, self.height() - 8 - caption_h)

        # Rules and labels
        for v, label in zip(steps, labels, strict=True):
            y = plot.bottom() - v / top_val * plot.height()
            p.setPen(QPen(alpha(TEXT, 0.12), 1))
            p.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            p.setPen(QColor(MUTED))
            p.drawText(QRectF(plot.right() + 10, y - 14, label_w, 28),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, label)

        p.setPen(QColor(MUTED))
        cap_rect = QRectF(plot.left(), plot.bottom() + 6, plot.width(), caption_h)
        p.drawText(cap_rect, Qt.AlignmentFlag.AlignLeft, self._left_caption)
        p.drawText(cap_rect, Qt.AlignmentFlag.AlignRight, self._right_caption)

        if not any(sum(v is not None for v in s) > 1 for s, _, _ in self._series):
            font.setPixelSize(px(23))
            p.setFont(font)
            p.drawText(plot, Qt.AlignmentFlag.AlignCenter, self._message)
            return

        # Series, drawn back to front so the first series sits on top
        for values, color, filled in reversed(self._series):
            if len(values) < 2:
                continue
            n = len(values) - 1
            runs, area, start, last = [], QPainterPath(), None, None
            for i, val in enumerate([*values, None]):
                if val is None:  # A gap: the dashboard wasn't recording
                    if start is not None and last.x() > start:
                        area.lineTo(last.x(), plot.bottom())
                        area.lineTo(start, plot.bottom())
                        area.closeSubpath()
                    start = None
                    continue
                pt = QPointF(plot.left() + i / n * plot.width(),
                             plot.bottom() - min(val, top_val) / top_val * plot.height())
                if start is None:
                    start = pt.x()
                    runs.append([pt])
                    area.moveTo(pt)
                else:
                    runs[-1].append(pt)
                    area.lineTo(pt)
                last = pt
            if filled:
                fill_under(p, area, color, 0.22, plot.top(), plot.bottom())
            pen = QPen(color, 3, cap=Qt.PenCapStyle.RoundCap, join=Qt.PenJoinStyle.RoundJoin)
            for run in runs:
                draw_line(p, run, pen)


class Meter(QWidget):
    """A thin horizontal fill bar, mint into violet; a tone makes it solid."""

    def __init__(self, height: int = 6, parent=None):
        super().__init__(parent)
        self._frac = 0.0
        self._tone = None
        self.setFixedHeight(height)

    def set_value(self, percent: float, tone: str | None = None):
        """How full it is, 0 to 100."""
        self._frac = max(0.0, min(1.0, (percent or 0) / 100))
        self._tone = tone if tone in TONES else None
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), alpha(TEXT, 0.13))
        if self._frac > 0:
            w = max(float(self.height()), self.width() * self._frac)
            p.fillRect(QRectF(0, 0, w, self.height()),
                       QBrush(QColor(TONES[self._tone])) if self._tone else QBrush(edge_gradient(0, w)))
