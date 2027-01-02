"""
The dark screen of night mode: a faint clock, how the server is doing, and what waits for someone.

Everything moves a little every minute so nothing burns in. Something urgent lights up for a few seconds and then stays,
dim and red, until it is over. The touch that wakes the screen does nothing else here.
"""

from dataclasses import dataclass, field, replace
from datetime import datetime

from PyQt6.QtCore import QEasingCurve, QPointF, QRectF, Qt, QTimer, QVariantAnimation, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetricsF, QPainter
from PyQt6.QtWidgets import QWidget

from theme import FAULT, FONT, MINT, TEXT, WARN

from .controls import paint_sign
from .draw import alpha

INK = {None: TEXT, 'warn': WARN, 'fault': FAULT, 'live': MINT}
WIDE = 960                      # The room for the lines under the clock
RISE_MS, STAY_MS, FALL_MS = 500, 6000, 5000


@dataclass(frozen=True)
class NightNews:
    """What stands under the clock."""

    verdict: str = ""
    tone: str | None = None                     # 'warn' or 'fault'; None when all is well
    under: str = ""
    figures: tuple = ()                         # (value, tone, name)
    reminders: tuple = ()                       # What waits for a Done
    missed: tuple = field(default=())           # What went wrong and is over: "02:31  Processor load was high"


class NightScreen(QWidget):
    """Covers its parent until it is touched."""

    woken = pyqtSignal()
    owns_drag = True  # A swipe wakes it and turns nothing
    layer = 60       # ui.layers.NIGHT: over everything but the boot screen

    def __init__(self, parent):
        super().__init__(parent)
        self.setGeometry(parent.rect())
        self.news = NightNews()
        self._minute = ""
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._look)
        self._timer.start(1000)
        total = RISE_MS + STAY_MS + FALL_MS
        self._light = QVariantAnimation(self)
        self._light.setDuration(total)
        self._light.setStartValue(0.0)
        self._light.setKeyValueAt(RISE_MS / total, 1.0)
        self._light.setKeyValueAt((RISE_MS + STAY_MS) / total, 1.0)
        self._light.setEndValue(0.0)
        self._light.setEasingCurve(QEasingCurve.Type.Linear)
        self._light.valueChanged.connect(lambda _: self.update())

    def show_news(self, news: NightNews):
        """Put this under the clock. Figures that only move a little wait for the next minute, when everything is drawn anyway."""
        before, self.news = self.news, news
        if self._without_values(news) != self._without_values(before):
            self.update()

    @staticmethod
    def _without_values(news: NightNews) -> NightNews:
        return replace(news, figures=tuple((tone, name) for _, tone, name in news.figures))

    def flare(self):
        """Something urgent, or a reminder: light up for a moment."""
        self._light.stop()
        self._light.start()

    @property
    def lit(self) -> bool:
        """Whether it is brighter than usual now."""
        return self._light.state() == QVariantAnimation.State.Running

    def _look(self):
        minute = f"{datetime.now():%H:%M}"
        if minute != self._minute:
            self._minute = minute
            self.update()

    def mousePressEvent(self, event):
        event.accept()

    def mouseReleaseEvent(self, event):
        event.accept()
        self.woken.emit()

    # -- painting ------------------------------------------------------------------
    def _ink(self, tone: str | None, dim: float) -> QColor:
        """What is wrong is always a little brighter, and only that and reminders light up."""
        base = dim if tone is None else max(dim, 0.42)
        lit = float(self._light.currentValue() or 0) if self.lit else 0.0
        return alpha(INK[tone], base + (0.95 - base) * lit * (0.25 if tone is None else 1))

    @staticmethod
    def _font(size: int, weight=QFont.Weight.Medium) -> QFont:
        font = QFont(FONT)
        font.setPixelSize(size)
        font.setWeight(weight)
        return font

    def _line(self, p, y: float, text: str, size: int, ink: QColor, weight=QFont.Weight.Medium, sign: str = "") -> float:
        """One centred line, with a dot or a sign in front of it. Gives back where the next one begins."""
        font = self._font(size, weight)
        p.setFont(font)
        lead = size * 1.25 if sign else 0
        text = p.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, int(WIDE - lead))
        across = QFontMetricsF(font).horizontalAdvance(text) + lead
        x, high = (self.width() - across) / 2, size * 1.45
        if sign == 'dot':
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(ink)
            p.drawEllipse(QPointF(x + size * 0.35, y + high / 2), size * 0.2, size * 0.2)
        elif sign:
            paint_sign(p, sign, QPointF(x + size * 0.42, y + high / 2), size * 0.85, ink)
        p.setPen(ink)
        p.drawText(QRectF(x + lead, y, across + 8, high), Qt.AlignmentFlag.AlignVCenter, text)
        return y + high

    def _figures(self, p, y: float):
        cell = 170
        x = (self.width() - cell * len(self.news.figures)) / 2
        for value, tone, name in self.news.figures:
            middle = Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter
            p.setFont(self._font(32, QFont.Weight.DemiBold))
            p.setPen(self._ink(tone, 0.24))
            p.drawText(QRectF(x, y, cell, 42), middle, value)
            p.setFont(self._font(20))
            p.setPen(self._ink(None, 0.18))
            p.drawText(QRectF(x, y + 42, cell, 28), middle, name)
            x += cell

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor(0, 0, 0))
        now, news = datetime.now(), self.news
        minute = now.hour * 60 + now.minute
        lines = 44 * bool(news.verdict) + 32 * bool(news.under) + 48 * len(news.reminders) + 32 * len(news.missed)
        high = 150 + lines + (118 if news.figures else 0)
        # As far as it can go without leaving the screen
        up = max(10, min(80, (self.height() - high) / 2 - 24))
        p.translate((minute * 37) % 240 - 120, ((minute * 23) % 160 - 80) * up / 80)
        y = (self.height() - high) / 2
        p.setFont(self._font(120, QFont.Weight.DemiBold))
        p.setPen(self._ink('live', 0.20) if self.lit and news.reminders and not news.tone else alpha(MINT, 0.20))
        p.drawText(QRectF(0, y, self.width(), 130), Qt.AlignmentFlag.AlignCenter, now.strftime("%H:%M"))
        y += 150
        for text in news.reminders:
            y = self._line(p, y, text, 32, self._ink('live', 0.42), QFont.Weight.DemiBold, 'bell') + 2
        if news.verdict:
            y = self._line(p, y, news.verdict, 28, self._ink(news.tone, 0.26), sign='dot' if news.tone else "")
        if news.under:
            y = self._line(p, y + 2, news.under, 20, self._ink(None, 0.20))
        for text in news.missed:
            y = self._line(p, y + 2, text, 20, alpha(WARN, 0.34))
        if news.figures:
            self._figures(p, y + 40)
