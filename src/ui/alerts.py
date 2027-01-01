"""
Messages: toasts that wait their turn at the top of the screen, and the list of past ones.
"""

import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field

from PyQt6.QtCore import QEasingCurve, QObject, QPoint, QPropertyAnimation, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPainter
from PyQt6.QtWidgets import QWidget

from theme import FAULT, FONT, MINT, TEXT, px
from ui.board.draw import paint_glass
from ui.layers import TOAST, restack

ALERT_WORDING = {
    "HIGH CPU LOAD": "Processor load is high",
    "HIGH MEMORY": "Memory use is high",
    "DISK FULL": "The system disk is nearly full",
    "HIGH CPU TEMP": "The processor is running hot",
}
CAUSED = {"HIGH CPU LOAD": 'cpu', "HIGH MEMORY": 'ram', "DISK FULL": 'disk', "HIGH CPU TEMP": 'temp'}      # What finder.py can look into
SAY_MS, ALARM_MS = 3500, 7000


def low_disk(about: str) -> str:
    """The name of the disk in what follows "DISK LOW:"."""
    return about.strip().rpartition(", ")[0]


def friendly_alert(message: str) -> str:
    """Rewrite the alert service's shouted messages as plain sentences."""
    head, _, value = message.partition(":")
    value = value.strip()
    if head == "SERVICE DOWN":
        return f"{value[:1].upper()}{value[1:]} has stopped"
    if head == "ORDER":
        return value
    if head == "DISK LOW":
        return f"{low_disk(value)} is nearly full: {value.rpartition(', ')[2]}"
    if head in ALERT_WORDING:
        value = value.replace("C", " °C") if head == "HIGH CPU TEMP" else value
        return f"{ALERT_WORDING[head]}: {value}"
    return message.capitalize() if message.isupper() else message


def is_urgent(message: str) -> bool:
    """Worth lighting up a dark bedroom for: a stopped service, a full disk, overheating or a standing order."""
    return message.partition(":")[0] in ("SERVICE DOWN", "DISK FULL", "DISK LOW", "HIGH CPU TEMP", "ORDER")


@dataclass(frozen=True)
class Notice:
    """One message as it was shown. `at` is unix time."""
    text: str
    alarm: bool = False
    at: float = field(default_factory=time.time)
    order: bool = False         # A standing order, which may be private for an agent
    key: str = ""               # What to look into when someone asks why


class Notices(QObject):
    """What was said lately, newest first. `unread` counts alarms nobody has looked at."""

    changed = pyqtSignal()
    MOST = 60

    def __init__(self, parent=None):
        super().__init__(parent)
        self._all: deque[Notice] = deque(maxlen=self.MOST)
        self.unread = 0

    def all(self) -> list[Notice]:
        """Newest first."""
        return list(self._all)

    def add(self, text: str, alarm: bool = False):
        """text: as the alert service or anyone else words it; it is made friendly here."""
        self._all.appendleft(Notice(friendly_alert(text), alarm, order=text.startswith("ORDER:"), key=CAUSED.get(text.partition(":")[0], "")))
        self.unread += alarm
        self.changed.emit()

    def preload(self, rows):
        """rows: (message, unix time) of alerts from before a restart, newest first."""
        for text, at in rows:
            if len(self._all) < self.MOST:
                self._all.append(Notice(friendly_alert(text), True, at, key=CAUSED.get(text.partition(":")[0], "")))
        self.changed.emit()

    def mark_read(self):
        """Someone opened the shade."""
        if self.unread:
            self.unread = 0
            self.changed.emit()

    def clear(self):
        """Forget them, read or not."""
        self._all.clear()
        self.unread = 0
        self.changed.emit()


class AlertOverlay(QWidget):
    """
    One toast at a time, over everything else. Each gets its full time; the next one waits.

    say()      a message that goes by itself
    busy()     work in progress, there until settle() with the same key; others go before it
    """

    layer = TOAST
    TOP, HEIGHT = 10, 64

    def __init__(self, parent=None, notices: Notices | None = None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.notices = notices
        self._waiting: deque[tuple[str, bool, int, Callable | None]] = deque()   # Text, alarm, ms (0 stays until touched), what a tap does
        self._now: tuple[str, bool, int, Callable | None] | None = None
        self._busy: dict[str, str] = {}
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._next)
        self._slide = QPropertyAnimation(self, b"pos", self)
        self._slide.setDuration(240)
        self._slide.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.hide()

    # -- what others say ------------------------------------------------------------
    def say(self, text: str, alarm: bool = False, ms: int | None = None, instead: str = "", tap: Callable | None = None):
        """ms: how long it shows; 0 stays until it is touched. instead: what shows when the text itself only goes with the notices.
        tap: what a touch does, besides putting it away. A message that is already up or waiting isn't repeated."""
        toast = (instead or friendly_alert(str(text)), alarm, (ALARM_MS if alarm else SAY_MS) if ms is None else ms, tap)
        if self.notices is not None:
            self.notices.add(str(text), alarm)
        if toast[0] in [t[0] for t in (self._now, *self._waiting) if t]:
            return  # Already up or on its way
        self._waiting.append(toast)
        if self._now is None:
            self._next()

    def busy(self, text: str, key: str = ""):
        """The same key again only changes the text."""
        self._busy.pop(key, None)
        self._busy[key] = text
        if self._now is None:
            self._next()

    def settle(self, text: str = "", key: str = "", alarm: bool = False):
        """The work is over; text says how it went."""
        self._busy.pop(key, None)
        if text:
            self.say(text, alarm)
        elif self._now is None:
            self._next()

    def hide_alert(self):
        """Put everything away."""
        self._waiting.clear()
        self._busy.clear()
        self._next()

    @property
    def showing(self) -> bool:
        """Whether any message is up, about work that goes on as well."""
        return bool(self._now or self._busy)

    @property
    def message(self) -> str:
        """What the toast says now; empty without one."""
        return self._now[0] if self._now else next(reversed(self._busy.values()), "")

    # -- showing ------------------------------------------------------------------------
    def _next(self):
        self._timer.stop()
        self._now = self._waiting.popleft() if self._waiting else None
        if self._now and self._now[2]:
            self._timer.start(self._now[2])
        if not self.showing:
            self.hide()
            return
        self._fit()

    @staticmethod
    def _font() -> QFont:
        font = QFont(FONT)
        font.setPixelSize(px(22))
        font.setWeight(QFont.Weight.Medium)
        return font

    def _fit(self):
        across = self.parentWidget().width() if self.parentWidget() else 1280
        width = min(QFontMetrics(self._font()).horizontalAdvance(self.message) + 72, across - 120)
        came = self.isHidden()
        self.resize(width, self.HEIGHT)
        place = QPoint((across - width) // 2, self.TOP)
        self._slide.stop()
        self.show()
        if self.parentWidget():
            restack(self.parentWidget())
        if came:
            self._slide.setStartValue(QPoint(place.x(), -self.HEIGHT))
            self._slide.setEndValue(place)
            self._slide.start()
        else:
            self.move(place)
        self.update()

    def mousePressEvent(self, event):
        event.accept()

    def mouseReleaseEvent(self, event):
        event.accept()
        if self.rect().contains(event.position().toPoint()) and self._now:
            tap = self._now[3]
            self._next()
            if tap:
                tap()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        area = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        alarm = bool(self._now and self._now[1])
        paint_glass(p, area, 16, alert=alarm)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(FAULT if alarm else MINT))
        p.drawEllipse(QRectF(26, area.center().y() - 5, 10, 10))
        p.setPen(QColor(TEXT))
        p.setFont(self._font())
        room = QRectF(50, 0, self.width() - 72, self.height())
        p.drawText(room, Qt.AlignmentFlag.AlignVCenter,
                   p.fontMetrics().elidedText(self.message, Qt.TextElideMode.ElideRight, int(room.width()) + 2))
