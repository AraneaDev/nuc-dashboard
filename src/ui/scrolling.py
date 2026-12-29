"""
Scrolling that follows the finger, keeps going after a flick and gives a little at the ends.

TouchRouter calls these; they never look at mouse events themselves.
"""

import math
import time

from PyQt6.QtCore import QObject, QTimer
from PyQt6.QtWidgets import QAbstractScrollArea, QScrollArea

FRAME_MS = 16
FRICTION_S = 0.33     # A flick loses two thirds of its speed in this time
GIVE = 0.35           # How much of a pull past the end shows
SLOWEST = 25          # px/s


class Kinetic(QObject):
    """The movement of one scroll area. Get it with Kinetic.of(area)."""
    def __init__(self, area: QAbstractScrollArea):
        super().__init__(area)
        self._area, self._bar = area, area.verticalScrollBar()
        self._from = 0          # Where the bar was when the finger took hold
        self._pos = 0.0         # The bar's value, with fractions
        self._speed = 0.0       # px/s
        self._over = 0.0        # px the content is pulled past its end
        self._at = 0.0          # When the last step was
        self._timer = QTimer(self)
        self._timer.setInterval(FRAME_MS)
        self._timer.timeout.connect(self._step)

    @staticmethod
    def of(area: QAbstractScrollArea) -> 'Kinetic':
        """The one that belongs to this area; made on first use."""
        kinetic = getattr(area, '_kinetic', None)
        if kinetic is None:
            kinetic = area._kinetic = Kinetic(area)
        return kinetic

    @property
    def moving(self) -> bool:
        """Whether it still rolls after a flick."""
        return self._timer.isActive()

    def can_move(self, dy: float) -> bool:
        """Is there anything left in the direction of this drag?"""
        return self._bar.value() > self._bar.minimum() if dy > 0 else self._bar.value() < self._bar.maximum()

    def begin(self):
        """The finger takes hold; a running list stops."""
        self._timer.stop()
        self._from = self._bar.value()

    def drag(self, dy: float):
        """dy: how far the finger went since begin()."""
        wanted = self._from - dy
        inside = max(self._bar.minimum(), min(self._bar.maximum(), wanted))
        self._bar.setValue(round(inside))
        self._pull((inside - wanted) * GIVE)

    def end(self, speed: float):
        """speed: the finger's, in px/s."""
        self._speed = -speed if not self._over else 0.0
        self._pos = float(self._bar.value())
        self._at = time.monotonic()
        if self._over or abs(self._speed) > SLOWEST:
            self._timer.start()

    def _pull(self, over: float):
        self._over = over
        if isinstance(self._area, QScrollArea) and self._area.widget():
            page = self._area.widget()
            page.move(page.x(), round(-self._bar.value() + over))

    def _step(self):
        now = time.monotonic()
        dt, self._at = min(0.05, now - self._at), now
        if self._over:
            self._pull(self._over * math.exp(-dt / 0.07))
            if abs(self._over) < 0.6:
                self._pull(0.0)
        self._pos += self._speed * dt
        self._speed *= math.exp(-dt / FRICTION_S)
        if self._speed:
            self._bar.setValue(round(self._pos))
        if not self._bar.minimum() <= self._pos <= self._bar.maximum():
            self._speed = 0.0
        if abs(self._speed) < SLOWEST:
            self._speed = 0.0
        if not self._speed and not self._over:
            self._timer.stop()
