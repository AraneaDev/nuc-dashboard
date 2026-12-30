"""
The pages side by side. They follow the finger, and a flick or the timer turns them.

While they move, two pictures of the pages slide and the pages themselves stand aside, so
a frame costs two blits however much is on them. A new drag takes over a running turn.
"""

from PyQt6.QtCore import QEasingCurve, QSize, QVariantAnimation, pyqtSignal
from PyQt6.QtGui import QPainter, QRegion
from PyQt6.QtWidgets import QStackedWidget, QWidget

from ui.utils import picture_of

TURN_MS = 320
FLICK = 450        # px/s from which a flick turns the page
FAR = 0.28         # Part of the width from which letting go turns it


class _Film(QWidget):
    """Paints the page being left and the one coming in."""

    def __init__(self, pager):
        super().__init__(pager)
        self.offset = 0.0    # px the page being left has moved; to the right is positive
        self.here = None
        self.sides = {}      # The picture left (1) and right (-1) of it
        self.hide()

    def paintEvent(self, event):
        p, x, w = QPainter(self), round(self.offset), self.width()
        if self.here:
            p.drawPixmap(x, 0, self.here)
        side = 1 if x > 0 else -1
        if x and self.sides.get(side):
            p.drawPixmap(x - side * w, 0, self.sides[side])


class Pager(QStackedWidget):
    """Pages keep their number; `order` says which ones show and in what order."""

    about_to_show = pyqtSignal(int)             # Time to bring this page up to date
    travelling = pyqtSignal(int, int, float)    # From, to, and how far along (0 to 1)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.order: list[int] = []
        self._film = _Film(self)
        self._target = None         # The page coming in
        self._sign = 0              # -1: it comes from the right, +1: from the left
        self._base = 0.0            # The offset at which the finger took hold
        self._forced = None         # slide_to names its own target; a drag goes to a neighbour
        self._turn = QVariantAnimation(self)
        self._turn.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._turn.valueChanged.connect(lambda x: self._place(x))
        self._turn.finished.connect(self._arrived)

    def minimumSizeHint(self) -> QSize:
        """Nothing: pages fit the screen. A window grows for a page that asks for more, and never shrinks back."""
        return QSize(0, 0)

    # -- which page --------------------------------------------------------------
    def pages(self) -> list[int]:
        """The numbers of the pages that show, in their order; all of them without an `order`."""
        return [i for i in self.order if 0 <= i < self.count()] or list(range(self.count()))

    def neighbour(self, step: int) -> int | None:
        """The page before (-1) or after (+1); the last one is followed by the first."""
        pages, current = self.pages(), self.currentIndex()
        if current not in pages:
            return pages[0]
        after = pages[(pages.index(current) + step) % len(pages)]
        return None if after == current else after

    @property
    def moving(self) -> bool:
        """Whether a page is turning, by a finger or by itself."""
        return self._film.isVisible()

    # -- turning by itself ---------------------------------------------------------
    def slide_to(self, index: int, direction: str | None = None):
        """direction: 'left' brings the page in from the right. Left out, it follows the order."""
        self._finish()
        current = self.currentIndex()
        if index == current or not 0 <= index < self.count():
            return
        if direction is None:
            pages = self.pages()
            later = pages.index(index) > pages.index(current) if index in pages and current in pages else index > current
            direction = 'left' if later else 'right'
        if not self.isVisible():
            self.setCurrentIndex(index)
            return
        self._start_film()
        self._forced = index
        self._aim(-1 if direction == 'left' else 1)
        self._run(self._sign * self.width(), TURN_MS)

    def slide_next(self):
        """To the next page in the order; after the last comes the first."""
        following = self.neighbour(1)
        if following is not None:
            self.slide_to(following, 'left')

    def slide_prev(self):
        """To the page before this one; before the first comes the last."""
        previous = self.neighbour(-1)
        if previous is not None:
            self.slide_to(previous, 'right')

    # -- following a finger ----------------------------------------------------------
    def drag_begin(self):
        """The finger takes hold of the page, also of one that is still turning."""
        offset = 0.0
        if self.moving:
            # Take the running turn over where it is: its target becomes the page being left
            self._turn.stop()
            offset, sign, left = self._film.offset, self._sign, self._film.here
            if self._target is not None and self._turn.endValue():
                came_from = self.currentIndex()
                offset = max(-self.width(), min(self.width(), offset - sign * self.width()))
                self._settle_on(self._target)
                self._start_film()
                self._target, self._sign, self._film.sides = came_from, -sign, {-sign: left}
        else:
            self._start_film()
        self._forced = None
        self._turn.setEndValue(0.0)
        self._base = offset
        self._place(offset)

    def drag_to(self, dx: float):
        """dx: px since drag_begin(), to the right is positive."""
        offset = self._base + dx
        limit = self.width()
        offset = max(-limit, min(limit, offset))
        sign = (offset > 0) - (offset < 0)
        if sign and sign != self._sign:
            self._aim(sign)
        if self._target is None:
            offset *= 0.25  # Nothing there: give a little
        self._place(offset)

    def drag_end(self, speed: float):
        """speed: px/s, to the right is positive. A flick turns the page, else the nearest one wins."""
        offset, w = self._film.offset, self.width()
        if self._base and speed * self._sign < -FLICK and self.neighbour(self._sign) is not None:
            # A second flick before the first turn was over: go one further
            self._aim(-self._sign)
            self._run(self._sign * w, TURN_MS)
            return
        onwards = speed * self._sign > FLICK or (abs(offset) > w * FAR and speed * self._sign > -FLICK)
        end = self._sign * w if onwards and self._target is not None else 0
        left = abs(end - offset)
        # As fast as the finger went, within reason
        self._run(end, int(max(140, min(TURN_MS, 2.2 * left / max(abs(speed), 1) * 1000))))

    # -- film -------------------------------------------------------------------------
    def _start_film(self):
        page = self.currentWidget()
        film = self._film
        film.setGeometry(self.rect())
        film.here, film.sides, film.offset = picture_of(page), {}, 0.0
        page.setMask(QRegion(0, 0, 1, 1))  # Out of sight, but not hidden: it keeps its state
        film.show()
        film.raise_()
        self._target, self._sign = None, 0

    def _aim(self, sign: int):
        """Choose the page that comes in from this side and have its picture ready."""
        self._sign = sign
        self._target = self._forced if self._forced is not None else self.neighbour(-sign)
        if self._target is None or sign in self._film.sides:
            return
        self.about_to_show.emit(self._target)
        page = self.widget(self._target)
        page.resize(self.size())
        self._film.sides[sign] = picture_of(page)

    def _place(self, offset: float):
        self._film.offset = offset
        self._film.update()
        if self._target is not None:
            self.travelling.emit(self.currentIndex(), self._target, max(0.0, min(1.0, offset * self._sign / max(1, self.width()))))

    def _run(self, end: float, ms: int):
        self._turn.stop()
        self._turn.setStartValue(float(self._film.offset))
        self._turn.setEndValue(float(end))
        self._turn.setDuration(ms)
        self._turn.start()

    def settle(self):
        """Stand still, for when pages come or go."""
        self._finish()

    def _finish(self):
        """Jump to the end of a running turn."""
        if self.moving:
            self._turn.stop()
            self._arrived()

    def _arrived(self):
        self._settle_on(self._target if self._turn.endValue() and self._target is not None else self.currentIndex())

    def _settle_on(self, index: int):
        """Put the pictures away and show this page itself."""
        leaving = self.currentWidget()
        self._film.hide()
        self._film.here, self._film.sides = None, {}
        self._target, self._sign = None, 0
        leaving.clearMask()
        if index != self.currentIndex():
            self.setCurrentIndex(index)
        self.currentWidget().setGeometry(self.rect())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._film.setGeometry(self.rect())
