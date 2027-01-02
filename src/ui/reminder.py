"""
The card along the foot of the screen when a reminder is due. It stays until someone answers it.
"""

import time
from datetime import datetime

from PyQt6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter
from PyQt6.QtWidgets import QHBoxLayout, QWidget

from theme import LIGHT, MINT, TEXT, px
from ui.board.controls import type_of
from ui.board.draw import alpha, paint_glass, plate, typeset
from ui.board.kit import button
from ui.board.news import fit_lines
from ui.board.signs import paint_sign
from ui.layers import CARD, restack


def due_words(reminder: dict, now: float) -> str:
    """What stands under a reminder that is due: when it was for, and for an appointment how long that still takes."""
    if not reminder['event']:
        late = now - reminder['at']
        when = datetime.fromtimestamp(reminder['at'])
        return "Now" if late < 120 else f"Since {when:%H:%M}" if late < 43200 else f"Since {when:%A %H:%M}"
    minutes = round((reminder['at'] - now) / 60)
    start = f"{datetime.fromtimestamp(reminder['at']):%H:%M}"
    soon = f"In {minutes} min, at {start}" if minutes > 0 else f"Now, at {start}" if minutes > -2 else f"Began at {start}"
    return f"{soon}   {reminder['place']}" if reminder['place'] else soon


class ReminderCard(QWidget):
    """Shows the first of the reminders that are due, and how many wait behind it."""

    layer = CARD
    owns_drag = True        # Nothing slides along with a finger on it
    done = pyqtSignal(object)       # The id of a reminder
    later = pyqtSignal(object)
    HEIGHT, SIDE, FOOT = 124, 36, 22

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self._due: list[dict] = []
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 26, 0)
        row.setSpacing(12)
        row.addStretch(1)
        self.wait, self.ok = button("Later"), button("Done", 'signal')
        for b, signal, width in ((self.wait, self.later, 120), (self.ok, self.done, 140)):
            b.setFixedWidth(width)
            b.clicked.connect(lambda _on=False, s=signal: self._due and s.emit(self._due[0]['id']))
            row.addWidget(b)
        self._slide = QPropertyAnimation(self, b"pos", self)
        self._slide.setDuration(320)
        self._slide.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._slide.finished.connect(lambda: self._due or self.hide())
        self._tick = QTimer(self)           # "In 25 min" becomes 24
        self._tick.timeout.connect(self.update)
        self.resize(parent.width() - 2 * self.SIDE, self.HEIGHT)
        self.hide()

    @property
    def shown(self) -> dict | None:
        """The reminder on the card."""
        return self._due[0] if self._due else None

    def show_due(self, due: list[dict]):
        """due: from Reminders.due(). An empty list puts the card away."""
        if due == self._due:
            return
        came, self._due = not self._due, due
        host = self.parentWidget()
        away, place = QPoint(self.SIDE, host.height() + 4), QPoint(self.SIDE, host.height() - self.HEIGHT - self.FOOT)
        if due:
            self.wait.setVisible(not due[0]['event'])
            self.ok.setText("OK" if due[0]['event'] else "Done")
            self._tick.start(10_000)
            if came:
                self.move(away)
                self.show()
                restack(host)
                self._go(place)
        else:
            self._tick.stop()
            self._go(away)
        self.update()

    def _go(self, place: QPoint):
        self._slide.stop()
        self._slide.setStartValue(self.pos())
        self._slide.setEndValue(place)
        self._slide.start()

    def mousePressEvent(self, event):
        event.accept()

    def mouseReleaseEvent(self, event):
        event.accept()

    def paintEvent(self, event):
        if not self._due:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        area = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        paint_glass(p, area, 20)
        badge = QRectF(28, area.center().y() - 32, 64, 64)
        plate(p, badge, alpha(MINT, 0.14), alpha(MINT, 0.45), 11)
        paint_sign(p, 'bell', badge.center(), 34, QColor(MINT))
        r, left = self._due[0], 116
        room = (self.ok if r['event'] else self.wait).x() - left - 24
        font = type_of(px(28))
        lines = fit_lines(font, r['text'], room, 2)
        step, small = round(px(28) * 1.2), px(20)
        y = (self.height() - len(lines) * step - small * 1.4) / 2
        p.setFont(font)
        p.setPen(QColor(TEXT))
        for i, line in enumerate(lines):
            p.drawText(QRectF(left, y + i * step, room + 4, step), Qt.AlignmentFlag.AlignVCenter, line)
        p.setFont(type_of(small, QFont.Weight.Medium))
        p.setPen(QColor(LIGHT))
        more = len(self._due) - 1
        words = due_words(r, time.time()) + (f"   and {more} more" if more else "")
        p.drawText(QRectF(left, y + len(lines) * step + 2, room, small * 1.4), Qt.AlignmentFlag.AlignVCenter,
                   p.fontMetrics().elidedText(typeset(words), Qt.TextElideMode.ElideRight, int(room)))
