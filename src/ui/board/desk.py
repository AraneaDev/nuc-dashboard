"""
How the timer and the note look, on a widget and on their sheets.
"""

import time
from datetime import datetime

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QFontMetricsF, QPainter
from PyQt6.QtWidgets import QSizePolicy

from desk import IDLE, OVER, PAUSED, RUNNING, left_of
from pagebook import time_text
from theme import FONT, LIGHT, TEXT, WARN, px

from .draw import alpha, edge_gradient
from .kit import Drawing, display, tabular
from .news import fit_lines


def clock_text(seconds: float) -> str:
    """ "4:59" or "1:04:59"; a second that has begun still counts."""
    seconds = int(-(-seconds // 1))
    hours, rest = divmod(seconds, 3600)
    return f"{hours}:{rest // 60:02}:{rest % 60:02}" if hours else f"{rest // 60}:{rest % 60:02}"


def timer_words(timer: dict, now: float) -> str:
    """What stands under the clock."""
    if timer['state'] == RUNNING:
        return f"Until {datetime.fromtimestamp(timer['ends']).strftime('%H:%M')}, of {time_text(timer['length'])}"
    return {IDLE: "Tap to set a timer", PAUSED: "On pause", OVER: "The time is over"}[timer['state']]


class TimerFace(Drawing):
    """What is left, as large as it fits, with a bar that empties."""

    LARGEST = 230

    def __init__(self, hint: bool = True, parent=None):
        super().__init__(parent)
        self._timer = {'state': IDLE, 'length': 0, 'ends': 0, 'left': 0}
        self._hint = hint          # Say that a tap opens it
        self._shown = None
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._tick = QTimer(self)
        self._tick.timeout.connect(self._step)
        self._tick.start(250)

    def show_timer(self, timer: dict):
        """The timer of Desk; it counts on by itself."""
        self._timer = timer
        self._step()

    def _step(self):
        shown = clock_text(left_of(self._timer, time.time())), self._timer['state'], self._timer['length']
        if shown != self._shown:
            self._shown = shown
            self.redraw()

    def text(self) -> str:
        """What is left at this moment."""
        return clock_text(left_of(self._timer, time.time()))

    def draw(self, p: QPainter):
        w, h, state, text = float(self.width()), float(self.height()), self._timer['state'], self.text()
        words = QFont(FONT)
        words.setPixelSize(px(22))
        words.setWeight(QFont.Weight.Medium)
        foot = QFontMetricsF(words).height() + 34
        font = display(QFont(FONT))
        font.setWeight(QFont.Weight.DemiBold)
        font.setPixelSize(100)
        # Measured with wide digits, so the size only changes with the number of them
        across = QFontMetricsF(tabular(font)).horizontalAdvance("".join("8" if c.isdigit() else c for c in text))
        font.setPixelSize(int(max(30, min(self.LARGEST, 100 * w / across, (h - foot) / 0.76))))
        metrics = QFontMetricsF(font)
        y = metrics.capHeight() + 2
        p.setFont(font)
        p.setPen(QColor(WARN) if state == OVER else alpha(TEXT, 0.45) if state in (IDLE, PAUSED) else QColor(TEXT))
        p.drawText(QPointF(-metrics.leftBearing(text[0]), y), text)
        y += 20
        p.fillRect(QRectF(0, y, w, 6), alpha(TEXT, 0.13))
        if state in (RUNNING, PAUSED) and self._timer['length']:
            part = min(1.0, left_of(self._timer, time.time()) / self._timer['length'])
            p.fillRect(QRectF(0, y, max(6.0, w * part), 6), edge_gradient(0, w) if state == RUNNING else alpha(TEXT, 0.45))
        said = timer_words(self._timer, time.time())
        if state != IDLE or self._hint:
            p.setFont(words)
            p.setPen(QColor(WARN) if state == OVER else QColor(LIGHT))
            p.drawText(QRectF(0, y + 14, w, foot), Qt.AlignmentFlag.AlignLeft,
                       p.fontMetrics().elidedText(said, Qt.TextElideMode.ElideRight, int(w)))


class NoteFace(Drawing):
    """The note, in the largest type that holds all of it."""

    SIZES = (52, 44, 37, 31, 26, 22)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._note = ""
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def show_note(self, note: str):
        """The letters get as large as the note allows."""
        if note != self._note:
            self._note = note
            self.redraw()

    def lines(self) -> tuple[QFont, list[str]]:
        """The type and the lines that fit; the last one ends in "…" when there is more."""
        note = self._note or "Tap to write a note"
        for size in self.SIZES if self._note else (26,):
            font = QFont(FONT)
            font.setPixelSize(px(size))
            font.setWeight(QFont.Weight.DemiBold if size > 30 else QFont.Weight.Medium)
            metrics = QFontMetricsF(font)
            room = max(1, int(self.height() / metrics.lineSpacing()))
            out = [line for part in note.split("\n") for line in fit_lines(font, part, self.width(), 40) or [""]]
            # A word wider than the widget would be cut off
            wide = max(metrics.horizontalAdvance(word) for word in (note.split() or [""]))
            if len(out) <= room and (wide <= self.width() or size == self.SIZES[-1]):
                return font, out
        out = out[:room]
        out[-1] = metrics.elidedText(out[-1] + " …", Qt.TextElideMode.ElideRight, self.width())
        return font, out

    def draw(self, p: QPainter):
        font, lines = self.lines()
        p.setFont(font)
        p.setPen(QColor(TEXT if self._note else LIGHT))
        metrics = QFontMetricsF(font)
        for i, line in enumerate(lines):
            p.drawText(QPointF(0, metrics.ascent() + i * metrics.lineSpacing()), line)
