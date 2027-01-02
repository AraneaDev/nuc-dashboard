"""
The shade behind the top bar: quick switches, the volume of what plays, and past messages.
"""

import time
from collections.abc import Callable
from datetime import datetime

from PyQt6.QtCore import QPointF, QRect, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPen
from PyQt6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QVBoxLayout, QWidget

from theme import LOOK, MINT, SHEET, SHEET_LOW, TEXT, TOUCH
from ui.board.controls import SignButton, Tile, VolumeBar
from ui.board.draw import EmptyState, alpha, corner_size, cut_path, edge_gradient, paint_web
from ui.board.kit import BoardRow, Dot, Rule, TouchScroll, button, fmt_ago, lbl
from ui.layers import SHADE, Slab
from ui.utils import clear_layout

HEIGHT = 580
MOST_NOTICES = 30      # More than anyone reads back; each one costs a few widgets
WHY_S = 3 * 86400      # Programs are kept no longer than that


class _Panel(QFrame):
    """The surface of the shade: it hangs from the top edge."""

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        *_, right, left = LOOK.shapes
        out = 60 if left == 'square' else 0        # Its outline at the left only shows when that corner has a shape
        area = QRectF(-out, -60, w + out, h + 58)
        shape, c = cut_path(area, 34), corner_size(area, 34)
        glass = QLinearGradient(0, 0, 0, h)
        glass.setColorAt(0, QColor(SHEET_LOW))
        glass.setColorAt(1, QColor(SHEET))
        p.fillPath(shape, glass)
        p.setClipPath(shape)
        paint_web(p, QPointF(w, 0), 230)
        p.setClipping(False)
        p.setPen(QPen(alpha(MINT, 0.55), 1.5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(shape)
        begin, end = 0 if left == 'square' else c, w if right == 'square' else w - c
        p.fillRect(QRectF(begin, h - 4, end - begin, 3), edge_gradient(0, w))   # Lit where it hangs over the page
        p.fillRect(QRectF(w / 2 - 30, h - 16, 60, 4), alpha(TEXT, 0.30))


class Shade(Slab):
    """
    Pulled down from the top bar. It decides nothing: its signals ask the dashboard, which calls refresh() on `opening`.
    """

    layer = SHADE
    called = "The shade"      # On a phone
    closes = -1
    keep = True

    opening = pyqtSignal()       # Time to call refresh()
    dark_wanted = pyqtSignal()
    pause_changed = pyqtSignal(bool)     # True: pages no longer turn
    large_changed = pyqtSignal(bool)
    lock_wanted = pyqtSignal()
    chat_wanted = pyqtSignal()
    reminders_wanted = pyqtSignal()
    arrange_wanted = pyqtSignal()
    settings_wanted = pyqtSignal()
    controls_wanted = pyqtSignal()
    why_wanted = pyqtSignal(object)  # A Notice: why was that?
    mute_wanted = pyqtSignal()       # The voice silent, or not any more

    def __init__(self, host, hub, notices):
        panel = _Panel()
        super().__init__(host, panel, QRect(0, 0, 1280, HEIGHT))
        self._hub, self._notices = hub, notices
        self._device = None
        self.can_ask: Callable[[], bool] = lambda: False        # Whether someone can find out why
        across = QHBoxLayout(panel)
        across.setContentsMargins(48, 26, 48, 34)
        across.setSpacing(48)
        across.addLayout(self._switches(), 11)
        across.addLayout(self._messages(), 9)
        hub.changed.connect(self.show_volume)
        notices.changed.connect(self.show_notices)
        self.show_volume()
        self.show_notices()

    # -- building ----------------------------------------------------------------
    def _switches(self):
        col = QVBoxLayout()
        col.setSpacing(16)
        self.date = lbl("", "headline")
        self.date.setFixedHeight(TOUCH)      # As high as the buttons across from it
        head = QHBoxLayout()
        head.addWidget(self.date, 1)
        self.reminders = button("Reminders")
        self.reminders.clicked.connect(lambda: self._leave(self.reminders_wanted))
        head.addWidget(self.reminders)
        self.chat = button("Assistant", 'signal')
        self.chat.clicked.connect(lambda: self._leave(self.chat_wanted))
        head.addWidget(self.chat)
        col.addLayout(head)
        grid = QGridLayout()
        grid.setSpacing(14)
        self.dark = Tile('moon', "Dark now")
        self.pause = Tile('pause', "Stay on page", switch=True)
        self.large = Tile('letters', "Large text", switch=True)
        self.lock = Tile('lock', "Lock")
        self.arrange = Tile('grid', "Arrange")
        self.settings = Tile('sliders', "Settings")
        for i, tile in enumerate((self.dark, self.pause, self.large, self.lock, self.arrange, self.settings)):
            grid.addWidget(tile, i // 3, i % 3)
        col.addLayout(grid)
        self.pause.clicked.connect(self.pause_changed.emit)
        self.large.clicked.connect(self.large_changed.emit)
        for tile, signal in ((self.dark, self.dark_wanted), (self.lock, self.lock_wanted),
                             (self.arrange, self.arrange_wanted), (self.settings, self.settings_wanted)):
            tile.clicked.connect(lambda _=False, s=signal: self._leave(s))
        col.addStretch()
        self.sound_name = lbl("", "note", elided=True)
        col.addWidget(self.sound_name)
        row = QHBoxLayout()
        row.setSpacing(16)
        self.play = SignButton('pause', "Play or pause", 64)
        self.play.clicked.connect(self._play)
        self.volume = VolumeBar()
        self.volume.moved.connect(lambda level: self._device and self._hub.set_volume(self._device, level))
        row.addWidget(self.play)
        row.addWidget(self.volume, 1)
        self.voice = button("Mute voice")
        self.voice.clicked.connect(self.mute_wanted.emit)
        self.voice.hide()
        row.addWidget(self.voice)
        col.addLayout(row)
        return col

    def _messages(self):
        col = QVBoxLayout()
        col.setSpacing(10)
        head = QHBoxLayout()
        head.setSpacing(12)
        head.addWidget(lbl("Messages", "headline"))
        head.addStretch()
        self.clear = button("Clear")
        self.clear.clicked.connect(self._notices.clear)
        self.controls = button("Controls")
        self.controls.clicked.connect(lambda: self._leave(self.controls_wanted))
        head.addWidget(self.clear)
        head.addWidget(self.controls)
        col.addLayout(head)
        self.scroll = TouchScroll()
        body = QWidget()
        self.list = QVBoxLayout(body)
        self.list.setContentsMargins(0, 0, 10, 0)
        self.list.setSpacing(0)
        self.scroll.setWidget(body)
        col.addWidget(self.scroll, 1)
        self.empty = EmptyState("No messages")
        col.addWidget(self.empty, 1)
        return col

    # -- what it shows -------------------------------------------------------------
    def refresh(self, paused: bool, large: bool):
        """paused: pages don't turn by themselves. large: large text is on."""
        self.date.setText(f"{datetime.now():%a %-d %b}")
        self.pause.setChecked(paused)
        self.large.setChecked(large)
        self.show_volume()
        self.show_notices()
        self.scroll.verticalScrollBar().setValue(0)

    def show_volume(self):
        """The device that plays; else the one from before, one that is in use, or any."""
        devices = self._hub.devices()
        d = next((x for x in devices if x.playing), None) or next((x for x in devices if x.id == self._device), None) \
            or next((x for x in devices if x.busy), None) or next(iter(devices), None)
        self._device = d.id if d else None
        self.volume.setVisible(d is not None)
        self.play.setVisible(bool(d and d.state))
        if d is None:
            self.sound_name.setText("No TV or speaker is on")
            return
        what = d.title or (d.app if d.busy else "")
        self.sound_name.setText(f"{d.name}: {what}" if what else d.name)
        self.play.set_sign(('pause' if d.can_pause else 'stop') if d.playing else 'play')
        self.volume.setEnabled(not d.fixed_volume)
        self.volume.set_value(0 if d.muted else d.volume)

    def show_voice(self, there: bool, muted: bool):
        """there: someone wants a voice at all."""
        self.voice.setVisible(there)
        self.voice.setText("Unmute voice" if muted else "Mute voice")

    def _play(self):
        if self._device:
            (self._hub.stop if self.play.sign == 'stop' else self._hub.play_pause)(self._device)

    def show_notices(self):
        """The latest messages, newest first."""
        notices = self._notices.all()
        self.empty.setVisible(not notices)
        self.scroll.setVisible(bool(notices))
        self.clear.setVisible(bool(notices))
        clear_layout(self.list)
        for notice in notices[:MOST_NOTICES]:
            self.list.addWidget(self._notice(notice))
            self.list.addWidget(Rule())
        self.list.addStretch()

    def _notice(self, notice) -> QWidget:
        asks = bool(notice.key) and time.time() - notice.at < WHY_S and self.can_ask()
        box = BoardRow(ruled=False) if asks else QWidget()
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 12, 0, 12)
        h.setSpacing(16)
        dot = Dot(10)
        dot.set_tone('fault' if notice.alarm else 'rise')
        h.addWidget(dot, 0, Qt.AlignmentFlag.AlignVCenter)
        words = QVBoxLayout()
        words.setSpacing(2)
        text = lbl(notice.text, "body")
        text.setWordWrap(True)
        words.addWidget(text)
        words.addWidget(lbl(fmt_ago(notice.at), "meta"))
        h.addLayout(words, 1)
        if asks:
            h.addWidget(lbl("Why?", "body", "live"), 0, Qt.AlignmentFlag.AlignVCenter)
            box.clicked.connect(lambda: self._ask_why(notice))
        return box

    def _ask_why(self, notice):
        self.accept()
        self.why_wanted.emit(notice)

    def _prepare(self):
        self.opening.emit()
        super()._prepare()

    # -- leaving ------------------------------------------------------------------------
    def _leave(self, signal):
        """Close first: what the signal opens comes over the page, not over the shade."""
        self.accept()
        signal.emit()

    def done(self, code: int):
        if self.is_open:
            self._notices.mark_read()
        super().done(code)
