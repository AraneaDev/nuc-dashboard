"""
The pointer a phone moves over the screen when it is used as a trackpad.
"""

from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt, QTimer
from PyQt6.QtGui import QColor, QMouseEvent, QPainter, QPen
from PyQt6.QtWidgets import QAbstractScrollArea, QApplication, QWidget

from theme import BG_DEEP, MINT
from ui.board.draw import alpha
from ui.gestures import up_from
from ui.layers import TOAST, restack

SIZE = 56
STAYS_MS = 6000


class Pointer(QWidget):
    """A ring of light. It taps and scrolls what lies under it, the way a finger would."""

    layer = TOAST + 1

    def __init__(self, host: QWidget):
        super().__init__(host)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.resize(SIZE, SIZE)
        self._at = QPointF(host.rect().center())
        self._down = False
        self._away = QTimer(self)
        self._away.setSingleShot(True)
        self._away.setInterval(STAYS_MS)
        self._away.timeout.connect(self.hide)
        self.hide()

    @property
    def spot(self) -> QPoint:
        """Where it points."""
        return self._at.toPoint()

    @property
    def pressing(self) -> bool:
        """Whether the press that goes round now is a phone's."""
        return self._down

    def nudge(self, dx: float, dy: float):
        """Move, but not off the screen."""
        host = self.parentWidget()
        self._at = QPointF(min(max(self._at.x() + dx, 0), host.width() - 1), min(max(self._at.y() + dy, 0), host.height() - 1))
        self._show()

    def _show(self):
        self.move(self.spot - QPoint(SIZE // 2, SIZE // 2))
        if not self.isVisible():
            self.show()
            restack(self.parentWidget())
        self._away.start()

    def tap(self):
        """Press and release what is under it."""
        self._show()
        self._down = True
        self.update()
        QTimer.singleShot(140, self._lift)
        host, spot = self.parentWidget(), self.spot
        target = host.childAt(spot) or host
        for kind, buttons in ((QEvent.Type.MouseButtonPress, Qt.MouseButton.LeftButton),
                              (QEvent.Type.MouseButtonRelease, Qt.MouseButton.NoButton)):
            QApplication.postEvent(target, QMouseEvent(     # Posted: a sheet that opens would hold up whoever asked
                kind, QPointF(target.mapFrom(host, spot)), QPointF(host.mapToGlobal(spot)), Qt.MouseButton.LeftButton, buttons,
                Qt.KeyboardModifier.NoModifier))

    def _lift(self):
        self._down = False
        self.update()

    def wheel(self, dy: int):
        """Scroll the list under it. dy: positive to see what is further down."""
        self._show()
        area = next((w for w in up_from(self.parentWidget().childAt(self.spot)) if isinstance(w, QAbstractScrollArea)
                     and w.verticalScrollBar().maximum() > 0), None)
        if area:
            area.verticalScrollBar().setValue(area.verticalScrollBar().value() + dy)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        middle, big = QPointF(SIZE / 2, SIZE / 2), 15 if self._down else 21
        p.setPen(QPen(alpha(BG_DEEP, 0.55), 6))
        p.setBrush(alpha(MINT, 0.45 if self._down else 0.14))
        p.drawEllipse(middle, big, big)
        p.setPen(QPen(QColor(MINT), 2.5))
        p.drawEllipse(middle, big, big)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(MINT))
        p.drawEllipse(middle, 3, 3)
