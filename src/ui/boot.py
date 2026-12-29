"""
What the screen shows from the start until the first figures are in.
"""

from datetime import datetime

from PyQt6.QtCore import QEventLoop, QRectF, Qt, QTimer, QVariantAnimation
from PyQt6.QtGui import QColor, QFont, QPainter
from PyQt6.QtWidgets import QApplication, QWidget

from theme import BG_DEEP, FONT, LIGHT, TEXT
from ui.board.draw import alpha, edge_gradient
from ui.layers import BOOT

LONGEST_MS = 8000
FADE_MS = 450


def greeting(hour: int) -> str:
    """hour: 0 to 23."""
    return ("Good night" if hour < 6 else "Good morning" if hour < 12 else
            "Good afternoon" if hour < 18 else "Good evening")


class BootScreen(QWidget):
    """A greeting with a bar, over everything. finish() fades it out; without that it goes by itself after LONGEST_MS."""
    layer = BOOT
    owns_drag = True

    def __init__(self, host: QWidget):
        super().__init__(host)
        self.setGeometry(host.rect())
        self._progress, self._shown, self._note = 0.0, 1.0, "Starting"
        self._fade = QVariantAnimation(self)
        self._fade.setDuration(FADE_MS)
        self._fade.setStartValue(1.0)
        self._fade.setEndValue(0.0)
        self._fade.valueChanged.connect(self._set_shown)
        self._fade.finished.connect(self._gone)
        self._leaving = False
        QTimer.singleShot(LONGEST_MS, self.finish)

    def step(self, progress: float, note: str):
        """Called between the parts of starting up, when no event loop runs yet."""
        self._progress, self._note = progress, note
        self.raise_()
        self.update()
        QApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)

    def finish(self):
        """The first figures are in: fade away."""
        if not self._leaving:
            self._leaving = True
            self._progress = 1.0
            self._fade.start()

    def _set_shown(self, value):
        self._shown = value
        self.update()

    def _gone(self):
        self.hide()
        self.deleteLater()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setOpacity(self._shown)
        p.fillRect(self.rect(), QColor(BG_DEEP))
        font = QFont(FONT)
        w, middle = self.width(), self.height() / 2
        for text, size, weight, color, y in ((greeting(datetime.now().hour), 72, QFont.Weight.DemiBold, TEXT, middle - 90),
                                             (self._note, 22, QFont.Weight.Normal, LIGHT, middle + 58)):
            font.setPixelSize(size)
            font.setWeight(weight)
            p.setFont(font)
            p.setPen(QColor(color))
            p.drawText(QRectF(0, y, w, 100 if size > 40 else 40), Qt.AlignmentFlag.AlignCenter, text)
        bar = QRectF(w / 2 - 160, middle + 36, 320, 4)
        p.fillRect(bar, alpha(TEXT, 0.15))
        p.fillRect(QRectF(bar.left(), bar.top(), bar.width() * self._progress, 4), edge_gradient(bar.left(), bar.right()))
