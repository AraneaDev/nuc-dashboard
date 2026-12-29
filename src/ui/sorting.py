"""
Things you can put in another order: hold one until it lifts, carry it, let go.
"""

from PyQt6.QtCore import QEasingCurve, QPoint, QPointF, QPropertyAnimation, QRect, QRectF, QSize, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QScrollArea, QSizePolicy, QWidget

from theme import HIGHLIGHT, MINT
from ui.board.draw import alpha, plate
from ui.utils import picture_of

GLIDE_MS = 180
EDGE = 60          # Carrying something this close to the end of a list scrolls it


class _Lifted(QWidget):
    """A picture of the item under the finger."""

    MARGIN = 6

    def __init__(self, parent, picture, size: QSize):
        super().__init__(parent)
        self._picture = picture
        self.resize(size.width() + 2 * self.MARGIN, size.height() + 2 * self.MARGIN)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        area = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        plate(p, area, alpha(HIGHLIGHT, 0.96), QColor(MINT), width=2)
        p.drawPixmap(self.MARGIN, self.MARGIN, self._picture)


class SortGrid(QWidget):
    """Widgets in rows of `columns`, each with a key."""

    reordered = pyqtSignal(list)    # The keys in their new order
    rested = pyqtSignal(object)     # Held and let go in the same place

    def __init__(self, columns: int, row_height: int, gap: tuple[int, int] = (0, 0), cell_width: int | None = None,
                 parent=None, fixed: int = 0):
        """fixed: this many at the start stay where they are."""
        super().__init__(parent)
        self._fixed = fixed
        self._columns, self._row, self._gap, self._cell = columns, row_height, gap, cell_width
        self._widgets: dict = {}
        self.keys: list = []
        self._held = None          # Key of the item in the air
        self._lifted = None        # Its picture, under the finger
        self._grip = QPoint()      # Where on the picture the finger holds it
        self._finger = None        # Where the finger is, on the screen
        self._before: list = []    # The keys before it was picked up
        self._glides: dict = {}    # Widget: its running animation
        self.setSizePolicy(QSizePolicy.Policy.Fixed if cell_width else QSizePolicy.Policy.Expanding,
                           QSizePolicy.Policy.Fixed)
        self._scroll = QTimer(self)
        self._scroll.setInterval(16)
        self._scroll.timeout.connect(self._scroll_along)

    # -- content -----------------------------------------------------------------
    @property
    def carrying(self) -> bool:
        """True until the item lies still again; set_items() does nothing meanwhile."""
        return self._held is not None

    def set_items(self, items):
        """items: (key, widget) pairs. Widgets that are no longer in it are only hidden; deleting them is up to whoever made them."""
        items = list(items)
        fresh, keys = dict(items), [k for k, _ in items]
        if self.carrying or (keys == self.keys and all(self._widgets.get(k) is w for k, w in items)):
            return
        for key, widget in self._widgets.items():
            if fresh.get(key) is not widget:
                widget.hide()
        self._widgets, self.keys = fresh, keys
        for widget in self._widgets.values():
            widget.setParent(self)
            widget.show()
        rows = -(-len(keys) // self._columns)
        self.setFixedHeight(max(0, rows * (self._row + self._gap[1]) - self._gap[1]))
        if self._cell:
            across = min(self._columns, max(1, len(keys)))
            self.setFixedWidth(across * (self._cell + self._gap[0]) - self._gap[0])
        self._place()

    def _slot(self, index: int) -> QRect:
        row, column = divmod(index, self._columns)
        width = self._cell or (self.width() - (self._columns - 1) * self._gap[0]) // self._columns
        return QRect(column * (width + self._gap[0]), row * (self._row + self._gap[1]), width, self._row)

    def _place(self, glide: bool = False):
        for i, key in enumerate(self.keys):
            if key == self._held:
                continue
            widget, slot = self._widgets[key], self._slot(i)
            if glide and widget.pos() != slot.topLeft():
                self._glide(widget, slot.topLeft())
            elif not glide:
                widget.setGeometry(slot)

    def _glide(self, widget, to: QPoint, then=None):
        old = self._glides.pop(widget, None)
        if old:
            old.stop()
            old.deleteLater()
        move = self._glides[widget] = QPropertyAnimation(widget, b"pos", self)
        move.setDuration(GLIDE_MS)
        move.setEasingCurve(QEasingCurve.Type.OutCubic)
        move.setEndValue(to)
        if then:
            move.finished.connect(then)
        move.start()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place()

    # -- carrying ----------------------------------------------------------------
    def on_hold(self, point):
        """TouchRouter: the finger rests on us."""
        if self.carrying or len(self.keys) < 2:
            return None
        spot = self.mapFromGlobal(point).toPoint()
        key = next((k for i, k in enumerate(self.keys) if self._slot(i).contains(spot)), None)
        if key is None or self.keys.index(key) < self._fixed:
            return None
        widget, slot = self._widgets[key], self._slot(self.keys.index(key))
        self._held, self._before = key, list(self.keys)
        QTimer.singleShot(0, lambda: self._pick_up(widget, slot, spot))
        return self

    def _pick_up(self, widget, slot, spot):
        """After the press was taken back, so the picture doesn't show it."""
        if not self.carrying or self._lifted:
            return
        margin = _Lifted.MARGIN
        self._lifted = _Lifted(self, picture_of(widget), slot.size())
        self._grip = spot - slot.topLeft() + QPoint(margin, margin)
        self._lifted.move(spot - self._grip)
        self._lifted.show()
        self._lifted.raise_()
        widget.move(slot.x(), -10_000)

    def carry(self, point: QPointF):
        """TouchRouter: the finger is here now."""
        self._finger = point
        self._carry()
        if self._area():
            self._scroll.start()

    def _carry(self):
        if not self._lifted or self._finger is None:
            return
        spot = self.mapFromGlobal(self._finger).toPoint()
        self._lifted.move(spot - self._grip)
        middle = self._lifted.geometry().center()
        near = min(range(self._fixed, len(self.keys)),
                   key=lambda i: (self._slot(i).center() - middle).manhattanLength())
        if self.keys[near] != self._held:
            self.keys.remove(self._held)
            self.keys.insert(near, self._held)
            self._place(glide=True)

    def drop(self):
        """TouchRouter: the finger lifted. The item glides to its place, then `reordered` or `rested` follows."""
        self._scroll.stop()
        self._finger = None
        if not self._lifted:      # Let go before it was up
            self._held = None
            return
        slot = self._slot(self.keys.index(self._held))
        margin = _Lifted.MARGIN
        self._glide(self._lifted, slot.topLeft() - QPoint(margin, margin), self._put_down)

    def _put_down(self):
        key, self._held = self._held, None
        lifted, self._lifted = self._lifted, None
        if lifted:
            lifted.hide()
            lifted.deleteLater()
        for glide in self._glides.values():
            glide.stop()
            glide.deleteLater()
        self._glides.clear()
        self._place()
        if self.keys != self._before:
            self.reordered.emit(list(self.keys))
        else:
            self.rested.emit(key)

    def _area(self) -> QScrollArea | None:
        """The list this grid scrolls in, if any."""
        above = self.parentWidget()
        while above is not None and not isinstance(above, QScrollArea):
            above = above.parentWidget()
        return above

    def _scroll_along(self):
        area = self._area()
        if not area or self._finger is None:
            self._scroll.stop()
            return
        y, height, bar = area.mapFromGlobal(self._finger).y(), area.height(), area.verticalScrollBar()
        step = -10 if y < EDGE else 10 if y > height - EDGE else 0
        if step:
            bar.setValue(bar.value() + step)
            self._carry()
