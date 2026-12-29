"""
Layers over the pages, all inside the main window: sheets, the shade, the keyboard, toasts.

A Slab is a panel that slides in from an edge, follows the finger and goes back to that
edge. While it moves, the window behind it and the panel itself are pictures, so a frame
costs next to nothing; at rest it is an ordinary widget.
"""

from PyQt6.QtCore import QEasingCurve, QEventLoop, QRect, QRectF, Qt, QVariantAnimation, pyqtSignal
from PyQt6.QtGui import QPainter
from PyQt6.QtWidgets import QDialog, QWidget

from theme import BG
from ui.board.draw import alpha
from ui.utils import picture_of

# What lies on top of what
CARD, SHEET, SHADE, KEYS, LOCK, TOAST, NIGHT, BOOT = 5, 10, 20, 30, 40, 50, 60, 70
SCREEN = QRect(0, 0, 1280, 720)
OPEN_MS, CLOSE_MS = 280, 220
FLICK = 600        # px/s toward the edge that closes a slab
FAR = 0.30         # Part of its height from which letting go closes it


def restack(host: QWidget):
    """Put every layer of the window back in its order."""
    layers = [w for w in host.children() if isinstance(w, QWidget) and hasattr(w, 'layer')]
    for w in sorted(layers, key=lambda w: w.layer):  # Stable: the newest of a kind stays on top
        w.raise_()


def open_slabs(host: QWidget) -> list:
    """The slabs that are open, the top one of a kind last. One that is sliding out no longer counts."""
    return [w for w in host.children() if getattr(w, 'is_slab', False) and w.is_open]


class Slab(QWidget):
    """Give `panel` its size and place through `rest`; the slab does the moving."""

    accepted = pyqtSignal()
    rejected = pyqtSignal()
    finished = pyqtSignal(int)      # The code of done(), before the slab has slid out

    is_slab = True
    layer = SHEET
    closes = 1          # +1 leaves over the bottom edge, -1 over the top
    dim = 0.72          # How dark the page behind it gets
    keep = False        # Used again after closing

    def __init__(self, parent: QWidget | None, panel: QWidget, rest: QRect):
        host = parent.window() if parent else None
        super().__init__(host)
        self.host = host
        self.hide()
        self.panel = panel
        panel.setParent(self)
        self.rest = rest
        self.is_open = False
        self.setGeometry(host.rect() if host else SCREEN)
        panel.setGeometry(rest)
        self._result = 0
        self._loop = None         # Runs while exec() waits
        self._gap = 0.0           # How far the panel is from its place
        self._behind = self._picture = None     # What is painted while it moves: the window and the panel
        self._from_rect = None    # Opening out of the thing that was tapped
        self._start_gap = 0.0     # Where the gap was when the finger took hold
        self._closing = False
        self._raised = 0          # Moved up to make room for the keyboard
        self._move = QVariantAnimation(self)
        self._move.valueChanged.connect(self._place)
        self._move.finished.connect(self._landed)

    # -- opening and closing ----------------------------------------------------------
    @property
    def travel(self) -> int:
        """How far the panel goes until it is out of sight."""
        return self.height() - self.rest.top() if self.closes > 0 else self.rest.bottom() + 1

    @property
    def moving(self) -> bool:
        """Whether it slides now, as a picture of itself."""
        return self._picture is not None

    def show(self):
        self.open()

    def open(self):
        """Slide in, out of the thing that was tapped if there is one. exec() also waits for the answer."""
        if self.is_open:
            return
        self._prepare()
        if self.host and self.host.isVisible():
            touch = getattr(self.host, 'touch', None)
            self._from_rect = touch.tapped_rect() if touch and self.closes > 0 else None
            self._gap = float(self.travel)
            self._animate(0, OPEN_MS)
        else:
            self._thaw()

    def _prepare(self):
        """On screen, with everything still at the edge."""
        if self.host:
            for slab in self.host.children():  # One still on its way out would end up in the picture
                if getattr(slab, 'is_slab', False) and slab is not self and slab._closing:
                    slab._landed()
            if self.isVisible():                 # And so would this one, opened again while it slid out
                super().hide()
            self.setGeometry(self.host.rect())
        self.is_open, self._closing, self._raised = True, False, 0
        self.panel.setGeometry(self.rest)
        if self.host and self.host.isVisible():
            self._freeze(self.host.grab())
        super().show()
        if self.host:
            restack(self.host)

    def exec(self) -> int:
        """Open and wait for an answer."""
        self._result = 0
        self._loop = QEventLoop()
        self.open()
        self._loop.exec()
        self._loop = None
        return self._result

    def result(self) -> int:
        """How it was closed, as with a QDialog."""
        return self._result

    def done(self, code: int):
        """Close with this result. It slides out by itself afterwards, and is deleted unless `keep` is set."""
        if not self.is_open:
            return
        self.is_open, self._result = False, code
        self._forget_keyboard()
        if self.host and self.host.isVisible():
            self._closing = True
            if not self.moving:
                self._freeze()
            left = max(1.0, self.travel - self._gap)
            self._animate(self.travel, int(max(110, CLOSE_MS * left / self.travel)), QEasingCurve.Type.InQuad)
        else:
            self._gone()
        self.finished.emit(code)
        (self.accepted if code else self.rejected).emit()
        if self._loop:
            self._loop.quit()

    def accept(self):
        """Close it with a yes."""
        self.done(QDialog.DialogCode.Accepted.value)

    def reject(self):
        """Close it without one."""
        self.done(QDialog.DialogCode.Rejected.value)

    def dismiss(self):
        """Pushed away, or a touch next to the panel."""
        self.reject()

    def closeEvent(self, event):
        if self.is_open:
            self.reject()
        event.accept()

    def _gone(self):
        super().hide()
        self._thaw()
        if not self.keep and self.host:
            self.deleteLater()

    # -- keyboard -----------------------------------------------------------------------
    def _forget_keyboard(self):
        keys = getattr(self.host, 'keyboard', None)
        if keys and keys.field and self.isAncestorOf(keys.field):
            keys.close_keys()

    def make_room(self, top: int, bottom: int, floor: int):
        """Move the panel so the part from top to bottom (in the window) stays above `floor`."""
        top, bottom = top + self._raised, bottom + self._raised
        self._raised = max(0, min(bottom + 16 - floor, top - 8))
        if not self.moving:
            self.panel.setGeometry(self.rest.translated(0, -self._raised))

    def end_room(self):
        """The keyboard is gone: back to its own place."""
        self.make_room(0, 0, self.height())

    # -- following a finger ----------------------------------------------------------------
    def drag_begin(self):
        """The finger takes hold: of an open slab, or of a closed one that is pulled in from its edge."""
        self._move.stop()
        if not self.is_open:         # Pulled in from its edge
            self._closing = False
            self._prepare()
            self._gap = float(self.travel)
        elif not self.moving:
            self._freeze()
            self._gap = 0.0
        self._from_rect = None
        self._start_gap = self._gap
        self._place(self._gap)

    def drag_to(self, dy: float):
        """dy: px since drag_begin(), down is positive. Past its place it gives only a little."""
        gap = self._start_gap + dy * self.closes
        self._place(gap if gap >= 0 else gap * 0.15)

    def drag_end(self, speed: float):
        """speed: px/s, down is positive. Goes on in the direction of a flick, else to the nearest end."""
        speed *= self.closes
        if speed > FLICK or (self._gap > self.travel * FAR and speed > -FLICK and self._start_gap == 0) \
                or (self._start_gap > 0 and self._gap > self.travel * (1 - FAR) and speed > -FLICK):
            self.dismiss()
        else:
            self._animate(0, 200)

    def _settle_back(self):
        """Stay open after all: a question about closing goes over the panel in its place."""
        self._landed()

    # -- moving ---------------------------------------------------------------------------
    def _freeze(self, behind=None):
        """Swap the live window and panel for pictures of them."""
        self._forget_keyboard()
        self._picture = picture_of(self.panel)
        if behind is None and self.host:
            self.move(0, self.height() * 3)
            behind = self.host.grab()
            self.move(0, 0)
        self._behind = behind
        self.panel.move(self.panel.x(), self.height() * 3)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)

    def _thaw(self):
        """The live window and panel again, at rest."""
        self._behind = self._picture = self._from_rect = None
        self._gap = 0.0
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, False)
        self.panel.setGeometry(self.rest.translated(0, -self._raised))
        self.update()

    def _animate(self, gap: float, ms: int, curve=QEasingCurve.Type.OutCubic):
        self._move.stop()
        self._move.setStartValue(float(self._gap))
        self._move.setEndValue(float(gap))
        self._move.setDuration(ms)
        self._move.setEasingCurve(curve)
        self._move.start()

    def _place(self, gap):
        self._gap = float(gap)
        self.update()

    def _landed(self):
        """The movement is over, or has to be: be where it was going."""
        self._move.stop()
        if self._closing:
            self._closing = False
            self._gone()
        else:
            self._thaw()

    # -- painting and touches ------------------------------------------------------------------
    def paintEvent(self, event):
        p = QPainter(self)
        if not self.moving:
            p.fillRect(self.rect(), alpha(BG, self.dim))
            return
        open_part = max(0.0, min(1.0, 1 - self._gap / self.travel))
        p.drawPixmap(0, 0, self._behind)
        p.fillRect(self.rect(), alpha(BG, self.dim * open_part))
        rest = QRectF(self.rest)
        if self._from_rect:
            start, t = QRectF(self._from_rect), open_part
            now = QRectF(start.left() + (rest.left() - start.left()) * t, start.top() + (rest.top() - start.top()) * t,
                         start.width() + (rest.width() - start.width()) * t,
                         start.height() + (rest.height() - start.height()) * t)
            p.setOpacity(min(1.0, 0.25 + t * 1.5))
            p.drawPixmap(now, self._picture, QRectF(self._picture.rect()))
        else:
            p.drawPixmap(self.rest.left(), round(rest.top() + self._gap * self.closes), self._picture)

    def mousePressEvent(self, event):
        event.accept()

    def mouseReleaseEvent(self, event):
        event.accept()
        where = event.position().toPoint()
        if self.is_open and not self.moving and self.rect().contains(where) and not self.panel.geometry().contains(where):
            self.dismiss()
