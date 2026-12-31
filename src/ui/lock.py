"""
The lock screen, and typing the PIN.
"""

from datetime import datetime

from PyQt6.QtCore import QRect, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QGridLayout, QHBoxLayout, QVBoxLayout, QWidget

from lock import LENGTH, PinStore
from theme import MINT, TEXT
from ui.base import TouchDialog
from ui.board.backdrop import Backdrop
from ui.board.draw import alpha
from ui.board.kit import ClockFace, button, lbl, set_tone
from ui.layers import LOCK, SCREEN, Slab

UNUSED_MS = 30_000      # An open pad on the lock screen gives way to the clock after this


class _Dots(QWidget):
    """How many digits are in, not which ones."""
    def __init__(self):
        super().__init__()
        self._filled = 0
        self.setFixedSize(LENGTH * 40, 28)

    def fill(self, count: int):
        self._filled = count
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        for i in range(LENGTH):
            p.setPen(QColor(MINT) if i < self._filled else alpha(TEXT, 0.5))
            p.setBrush(QColor(MINT) if i < self._filled else Qt.BrushStyle.NoBrush)
            p.drawEllipse(QRectF(i * 40 + 1, 5, 18, 18))


class PinPad(QWidget):
    """Digits and what was typed. `typed` carries a full PIN."""

    typed = pyqtSignal(str)

    def __init__(self, title: str):
        super().__init__()
        self._pin = ""
        across = QHBoxLayout(self)
        across.setContentsMargins(0, 0, 0, 0)
        across.setSpacing(64)
        words = QVBoxLayout()
        words.addStretch()
        self.title = lbl(title, "headline")
        self.note = lbl("", "text")
        self.dots = _Dots()
        words.addWidget(self.title)
        words.addSpacing(18)
        words.addWidget(self.dots)
        words.addSpacing(18)
        words.addWidget(self.note)
        words.addStretch()
        across.addLayout(words, 1)
        grid = QGridLayout()
        grid.setSpacing(12)
        for i, sign in enumerate("123456789"):
            grid.addWidget(self._key(sign), i // 3, i % 3)
        grid.addWidget(self._key("0"), 3, 1)
        erase = self._key("⌫")
        grid.addWidget(erase, 3, 2)
        pad = QVBoxLayout()
        pad.addStretch()
        pad.addLayout(grid)
        pad.addStretch()
        across.addLayout(pad)

    def _key(self, sign: str):
        b = button(sign, height=84)
        b.setFixedWidth(112)
        b.setStyleSheet("font-size: 34px;")
        b.clicked.connect(lambda: self._press(sign))
        return b

    def _press(self, sign: str):
        if len(self._pin) == LENGTH:
            return          # Full, and about to be handed over: once is enough
        self._pin = self._pin[:-1] if sign == "⌫" else (self._pin + sign)[:LENGTH]
        self.dots.fill(len(self._pin))
        if len(self._pin) == LENGTH:
            pin = self._pin
            QTimer.singleShot(120, lambda: self._done(pin))  # Long enough to see the last dot

    def _done(self, pin: str):
        self.start_over()
        self.typed.emit(pin)

    def start_over(self, title: str | None = None, note: str = "", wrong: bool = False):
        """Empty it. note: what goes under the dots, in amber when something was wrong. Without a title the old one stays."""
        self._pin = ""
        self.dots.fill(0)
        if title:
            self.title.setText(title)
        self.note.setText(note)
        set_tone(self.note, 'warn' if wrong else None)


def refusal(store: PinStore) -> str:
    """Why the PIN wasn't taken."""
    wait = store.wait_s()
    return f"Too many tries. Wait {wait} seconds." if wait else "That's not the PIN."


class PinDialog(TouchDialog):
    """Asks for the PIN, or for a new one twice."""

    private = True      # The assistant stays closed over it

    def __init__(self, store: PinStore, parent=None, new: bool = False):
        super().__init__(parent, 860, 500, title="PIN", area="Dashboard")
        self._store, self._new, self._first = store, new, ""
        self.pad = PinPad("Choose a PIN" if new else "Enter the PIN")
        self.replace_body(self.pad)
        self.pad.typed.connect(self._typed)

    def _typed(self, pin: str):
        if not self._new:
            if self._store.check(pin):
                self.accept()
            else:
                self.pad.start_over(note=refusal(self._store), wrong=True)
        elif not self._first:
            self._first = pin
            self.pad.start_over("Type it again")
        elif pin == self._first:
            self._store.set(pin)
            self.accept()
        else:
            self._first = ""
            self.pad.start_over("Choose a PIN", "Those two weren't the same.", wrong=True)


def ask_pin(store: PinStore, parent=None) -> bool:
    """True when there is no PIN or the right one was typed."""
    return not store.is_set or bool(PinDialog(store, parent).exec())


class LockScreen(Slab):
    """The wallpaper with the time. Push it up to get in, with the PIN when there is one."""

    layer = LOCK
    closes = -1
    dim = 0.0
    keep = True

    locked = pyqtSignal()

    def __init__(self, store: PinStore, parent=None):
        panel = Backdrop()
        super().__init__(parent, panel, QRect(SCREEN))
        self._store = store
        col = QVBoxLayout(panel)
        col.setContentsMargins(64, 0, 64, 40)
        self.front = QWidget()
        front = QVBoxLayout(self.front)
        front.setContentsMargins(0, 0, 0, 0)
        self.clock = ClockFace(264)
        self.date = lbl("", "lead")
        self.hint = lbl("Swipe up to unlock", "text")
        front.addStretch(3)
        front.addWidget(self.clock)
        front.addSpacing(34)
        front.addWidget(self.date)
        front.addStretch(3)
        front.addWidget(self.hint, 0, Qt.AlignmentFlag.AlignHCenter)
        self.pad = PinPad("Enter the PIN")
        self.pad.typed.connect(self._typed)
        col.addWidget(self.front)
        col.addWidget(self.pad)
        self.pad.hide()
        self._tick = QTimer(self)
        self._tick.timeout.connect(self._show_time)
        self._back = QTimer(self)
        self._back.setSingleShot(True)
        self._back.setInterval(UNUSED_MS)
        self._back.timeout.connect(self._show_front)

    def lock(self):
        """Cover the screen, with the clock running."""
        self.locked.emit()
        self._show_front()
        self._show_time()
        self._tick.start(1000)
        self.open()

    def _show_time(self):
        now = datetime.now()
        self.clock.setText(now.strftime("%H:%M"))
        self.date.setText(f"{now:%A %-d %B}")

    def _show_front(self):
        self.pad.hide()
        self.front.show()

    def _ask(self):
        if self.pad.isHidden():
            self.pad.start_over()
            self.front.hide()
            self.pad.show()
        self._back.start()

    def _typed(self, pin: str):
        if self._store.check(pin):
            self._leave()
        else:
            self._back.start()
            self.pad.start_over(note=refusal(self._store), wrong=True)

    def _leave(self):
        self._tick.stop()
        self._back.stop()
        self.accept()

    # With a PIN the screen stays put and nothing behind it shows
    def drag_begin(self):
        if self._store.is_set:
            self._ask()
        else:
            super().drag_begin()

    def drag_to(self, dy: float):
        if not self._store.is_set:
            super().drag_to(dy)

    def drag_end(self, speed: float):
        if not self._store.is_set:
            super().drag_end(speed)

    def dismiss(self):
        if self._store.is_set:
            self._ask()
        else:
            self._leave()

    def mouseReleaseEvent(self, event):
        """A tap asks for the PIN, when there is one."""
        event.accept()
        if self._store.is_set and self.pad.isHidden():
            self._ask()
