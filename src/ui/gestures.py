"""
What a finger on the screen means.

TouchRouter sees every mouse event of the main window before the widgets do. A press
goes to the widget under it as usual. Once the finger moves further than SLIP the router
decides what the drag is for, takes the press back from the widget and moves something
along with the finger until it lifts:

    a page        sideways, on a page
    the shade     down from the top bar
    a sheet       toward the edge it came from
    a list        up or down
    a lifted item after holding still on something that can be moved

Widgets take part through plain attributes, looked up from the pressed widget outwards:

    owns_drag = True    drags are the widget's own (a volume bar)
    is_slab = True      a layer with drag_begin/drag_to/drag_end and `closes` (+1 down, -1 up)
    on_hold(point)      called when the finger rests; returns an object with carry(point) and
                        drop() to carry something around, True when it handled the hold itself
"""

import time

from PyQt6 import sip
from PyQt6.QtCore import QEvent, QObject, QPointF, QRect, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QEventPoint, QMouseEvent, QWindow
from PyQt6.QtWidgets import QAbstractScrollArea, QApplication, QLineEdit, QSlider, QTextEdit, QWidget

from .scrolling import Kinetic

SLIP = 18            # A finger that moved further wasn't tapping
HOLD_MS = 450
TWO_SLIP, TWO_S = 40, 0.45      # Two fingers land less neatly than one
TOUCHES = (QEvent.Type.TouchBegin, QEvent.Type.TouchUpdate, QEvent.Type.TouchEnd, QEvent.Type.TouchCancel)
TOP_EDGE = 64        # The shade is pulled from the top bar
SPEED_WINDOW_S = 0.09
PRESSES = (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick)
INPUT = frozenset((*TOUCHES, *PRESSES, QEvent.Type.MouseMove, QEvent.Type.MouseButtonRelease, QEvent.Type.KeyPress))    # What a person does
AWAY = QPointF(-9999, -9999)


def up_from(widget):
    """The widget and everything it is in, from the inside out."""
    while widget is not None:
        yield widget
        widget = widget.parentWidget()


def nearest(widget, attribute: str):
    """The first one going outwards where the attribute is there and true, or None."""
    return next((w for w in up_from(widget) if getattr(w, attribute, None)), None)


def text_field(widget):
    """The text input a tap landed on, or None."""
    return next((w for w in up_from(widget) if isinstance(w, (QLineEdit, QTextEdit))), None)


class TwoFingers:
    """Recognises a short tap with two fingers in what the screen reports, before that becomes mouse events."""

    def __init__(self):
        self._starts: dict[int, QPointF] = {}
        self._since = 0.0
        self._good = False
        self.down = False           # Two or more fingers were down in this touch

    def follow(self, kind, points) -> bool:
        """points: (number, place, whether it was lifted). True at the end of such a tap."""
        if kind == QEvent.Type.TouchBegin:
            self._starts, self._since, self._good, self.down = {}, time.monotonic(), True, False
        for number, place, _lifted in points:
            start = self._starts.setdefault(number, place)
            if max(abs(place.x() - start.x()), abs(place.y() - start.y())) > TWO_SLIP:
                self._good = False
        self.down = self.down or len(self._starts) >= 2
        if kind == QEvent.Type.TouchCancel:
            self._good = False
        if kind in (QEvent.Type.TouchEnd, QEvent.Type.TouchCancel):
            tapped = self._good and len(self._starts) == 2 and time.monotonic() - self._since < TWO_S
            self._starts, self._good = {}, False
            return tapped
        return False


class TouchRouter(QObject):
    """Gets every event of the window through handle() and decides once per touch what it moves; see the top of this file."""

    touched = pyqtSignal()          # Any press
    field_tapped = pyqtSignal(object)    # The QLineEdit or QTextEdit
    two_tapped = pyqtSignal()       # A tap with two fingers, wherever
    left_field = pyqtSignal()       # A press somewhere else than in a text field or on the keys

    def __init__(self, window: QWidget, pager=None, shade=None):
        super().__init__(window)
        self._window, self._pager, self._shade = window, pager, shade
        self._chain: list[QWidget] = []
        self._start = QPointF()
        self._mode = None            # None while it can still be a tap; 'own', 'dead' or what is being moved
        self._down = False
        self._faking = False
        self._two = TwoFingers()
        self._moving = None
        self._track: list[tuple[float, QPointF]] = []
        self._last_tap = (0.0, QRect())
        self._hold = QTimer(self)
        self._hold.setSingleShot(True)
        self._hold.setInterval(HOLD_MS)
        self._hold.timeout.connect(self._on_hold)

    def tapped_rect(self) -> QRect | None:
        """Where the tap was that just happened, for things that grow out of it."""
        at, rect = self._last_tap
        return rect if time.monotonic() - at < 0.5 and rect.isValid() else None

    # -- events ----------------------------------------------------------------
    def handle(self, obj, event) -> bool:
        """True when the event is used up."""
        kind = event.type()
        if kind in TOUCHES:
            if isinstance(obj, QWindow) and obj is self._window.windowHandle():      # Not again for the widgets in it
                self._touch(kind, event.points())
            return False
        if kind not in PRESSES and kind not in (QEvent.Type.MouseMove, QEvent.Type.MouseButtonRelease):
            return False
        if self._faking or not isinstance(obj, QWidget) or obj.window() is not self._window:
            return False
        if kind in PRESSES:
            return event.button() == Qt.MouseButton.LeftButton and self._press(obj, event.globalPosition())
        if not self._down:
            return False
        if kind == QEvent.Type.MouseMove:
            return self._move(event.globalPosition())
        return event.button() == Qt.MouseButton.LeftButton and self._release(event.globalPosition())

    def _touch(self, kind, points):
        tapped = self._two.follow(kind, [(p.id(), p.globalPosition(), p.state() == QEventPoint.State.Released) for p in points])
        if self._two.down and self._down and self._mode is None and self._chain:
            self._claim('dead')         # The first finger wasn't tapping what is under it
        if tapped:
            # After the release that is still to come
            QTimer.singleShot(0, self.two_tapped.emit)

    def _press(self, obj, pos) -> bool:
        if self._down and pos == self._start and self._chain and not sip.isdeleted(self._chain[-1]) \
                and obj.isAncestorOf(self._chain[-1]):
            self._chain.append(obj)  # The same press, passed on to the parent
            return False
        self._chain, self._start, self._mode, self._down = [obj], pos, None, True
        self._track = [(time.monotonic(), pos)]
        self.touched.emit()
        if self._two.down:              # Both fingers landed at once
            self._mode = 'dead'
            return True
        if not nearest(obj, 'is_keyboard') and not text_field(obj):
            self.left_field.emit()
        area = self._scroll_area(obj)
        if area and Kinetic.of(area).moving:  # A finger on a running list stops it and does nothing else
            Kinetic.of(area).begin()
            self._claim('dead')
            return True
        self._hold.start()
        return False

    def _move(self, pos) -> bool:
        if self._mode == 'own':
            return False
        self._track.append((time.monotonic(), pos))
        del self._track[:-12]
        delta = pos - self._start
        if self._mode is None:
            if max(abs(delta.x()), abs(delta.y())) <= SLIP:
                return False
            self._hold.stop()
            self._decide(delta)
            if self._mode == 'own':
                return False
            self._start, delta = pos, QPointF()  # What moves starts from here, without a jump
        self._follow(pos, delta)
        return True

    def _release(self, pos) -> bool:
        self._hold.stop()
        self._down = False
        mode, self._mode = self._mode, None
        moving, self._moving = self._moving, None
        if mode == 'own':
            return False
        if mode is None:
            self._tapped()
            return False
        speed = self._speed()
        if moving is not None and not (isinstance(moving, QObject) and sip.isdeleted(moving)):
            if mode == 'page':
                moving.drag_end(speed.x())
            elif mode == 'lift':
                moving.drop()
            elif mode in ('slab', 'scroll'):
                (moving.drag_end if mode == 'slab' else moving.end)(speed.y())
        return True

    # -- deciding ----------------------------------------------------------------
    @staticmethod
    def _scroll_area(widget):
        return next((w for w in up_from(widget) if isinstance(w, QAbstractScrollArea)
                     and not isinstance(w, QLineEdit) and w.verticalScrollBar().maximum() > 0), None)

    def _decide(self, delta: QPointF):
        target = self._chain[0]
        if sip.isdeleted(target):
            self._claim('dead')
            return
        sideways = abs(delta.x()) > abs(delta.y())
        if nearest(target, 'owns_drag') or any(isinstance(w, QSlider) for w in up_from(target)) \
                or (sideways and text_field(target)):
            self._mode = 'own'
            return
        slab, area = nearest(target, 'is_slab'), self._scroll_area(target)
        if slab:
            closing = not sideways and delta.y() * slab.closes > 0
            gone = not slab.is_open and not slab.keep       # Closed, and only still sliding out: it can't come back
            if sideways or gone:
                self._claim('dead')
            elif area and (Kinetic.of(area).can_move(delta.y()) or not closing):
                self._claim('scroll', Kinetic.of(area))
            else:
                self._claim('slab', slab)
        elif sideways:
            self._claim('page' if self._pager else 'dead', self._pager)
        elif self._shade and delta.y() > 0 and self._window.mapFromGlobal(self._start).y() <= TOP_EDGE:
            self._claim('slab', self._shade)
        elif area:
            self._claim('scroll', Kinetic.of(area))
        else:
            self._claim('dead')

    def _claim(self, mode: str, moving=None):
        self._take_back()
        self._hold.stop()
        self._mode, self._moving = mode, moving
        if mode in ('page', 'slab'):
            moving.drag_begin()
        elif mode == 'scroll':
            moving.begin()

    def _follow(self, pos, delta):
        if self._moving is None:
            return
        if self._mode == 'page':
            self._moving.drag_to(delta.x())
        elif self._mode == 'slab':
            self._moving.drag_to(delta.y())
        elif self._mode == 'scroll':
            self._moving.drag(delta.y())
        elif self._mode == 'lift':
            self._moving.carry(pos)

    def _on_hold(self):
        if not self._down or self._mode is not None or sip.isdeleted(self._chain[0]):
            return
        holder = nearest(self._chain[0], 'on_hold')
        answer = holder.on_hold(self._start) if holder else None
        if answer is True:
            self._claim('dead')
        elif answer:
            self._claim('lift', answer)

    def _take_back(self):
        """Release the pressed widgets with the finger far away, which none of them takes for a tap."""
        self._faking = True
        try:
            for widget in self._chain:
                if not sip.isdeleted(widget):
                    QApplication.sendEvent(widget, QMouseEvent(
                        QEvent.Type.MouseButtonRelease, AWAY, AWAY, Qt.MouseButton.LeftButton,
                        Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))
        finally:
            self._faking = False

    def _tapped(self):
        target = self._chain[0]
        if sip.isdeleted(target):
            return
        item = next((w for w in up_from(target) if hasattr(w, 'clicked')), None)
        self._last_tap = (time.monotonic(),
                          QRect(item.mapTo(self._window, item.rect().topLeft()), item.size()) if item else QRect())
        field = text_field(target)
        if field and not field.isReadOnly() and not nearest(target, 'is_keyboard'):
            QTimer.singleShot(0, lambda: None if sip.isdeleted(field) else self.field_tapped.emit(field))

    def _speed(self) -> QPointF:
        """px/s over the last moments; 0 when the finger rested before lifting."""
        now, last = time.monotonic(), self._track[-1]
        if now - last[0] > 0.1:
            return QPointF(0, 0)
        first = next(s for s in self._track if last[0] - s[0] <= SPEED_WINDOW_S)
        dt = last[0] - first[0]
        return (last[1] - first[1]) / dt if dt > 0.004 else QPointF(0, 0)
