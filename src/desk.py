"""
The timer and the note: small things people leave on the dashboard.

They live outside the repository, in a file only this user can read, and survive a restart.
"""

import json
import logging
import time

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from files import kept, write_private
from pagebook import time_text
from refusal import Refused

logger = logging.getLogger(__name__)

DESK_FILE = kept("desk.json")
LONGEST_NOTE = 400           # Characters
SHORTEST, LONGEST = 5, 24 * 3600
STILL_NEWS = 3600            # A timer that ended while the dashboard was off is worth a message this long

IDLE, RUNNING, PAUSED, OVER = 'idle', 'running', 'paused', 'over'


def left_of(timer: dict, now: float) -> float:
    """Seconds a timer still has to go."""
    if timer['state'] == RUNNING:
        return max(0.0, timer['ends'] - now)
    return timer['left'] if timer['state'] == PAUSED else 0.0


class Desk(QObject):
    """One timer and one note, the same on the screen, the phone and the command line."""

    changed = pyqtSignal()
    over = pyqtSignal(str)       # The timer went off; what to say

    def __init__(self, path: str = DESK_FILE, parent=None, clock=time.time):
        super().__init__(parent)
        self._path, self._clock = path, clock
        self.note = ""
        self._timer = {'state': IDLE, 'length': 0, 'ends': 0.0, 'left': 0.0}
        self._load()
        self._tick = QTimer(self)
        self._tick.timeout.connect(self._look)

    def start(self):
        """Once there is someone to hear about a timer that ends."""
        if self._timer['state'] == RUNNING:
            self._tick.start(500)
            self._look()

    # -- storage -------------------------------------------------------------------
    def _load(self):
        try:
            with open(self._path) as f:
                found = json.load(f)
            self.note = str(found.get('note') or "")[:LONGEST_NOTE]
            timer = found.get('timer') or {}
            state, length = timer.get('state'), timer.get('length')
            ends, left = float(timer.get('ends') or 0), float(timer.get('left') or 0)
            if state == RUNNING and self._clock() - ends < STILL_NEWS and 0 < length <= LONGEST and ends - self._clock() <= LONGEST \
                    or state == PAUSED and 0 < left <= LONGEST and 0 < length <= LONGEST:
                self._timer = {'state': state, 'length': length, 'ends': ends, 'left': left}
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, AttributeError) as e:
            logger.error(f"Could not read the timer and the note: {e}")

    def _save(self) -> bool:
        try:
            write_private(self._path, self.snapshot())
            return True
        except OSError as e:
            logger.error(f"Could not keep the timer and the note: {e}")
            return False

    def snapshot(self) -> dict:
        """For left_of(): a timer that runs has 'ends' (unix time), one on pause has 'left' (seconds)."""
        return {'note': self.note, 'timer': dict(self._timer)}

    # -- the note --------------------------------------------------------------------
    def write(self, text: str):
        """Replace the note; an empty text clears it."""
        text = text.strip()
        if len(text) > LONGEST_NOTE:
            raise Refused(f"A note can have {LONGEST_NOTE} characters; this has {len(text)}.")
        if text == self.note:
            return
        before, self.note = self.note, text
        if not self._save():
            self.note = before
            raise Refused("The note couldn't be saved. The log says why.")
        self.changed.emit()

    # -- the timer ---------------------------------------------------------------------
    @property
    def left(self) -> float:
        """Seconds."""
        return left_of(self._timer, self._clock())

    @property
    def state(self) -> str:
        """IDLE, RUNNING or PAUSED."""
        return self._timer['state']

    def _set(self, state: str, length: float = 0, left: float = 0.0):
        self._timer = {'state': state, 'length': int(length), 'ends': self._clock() + left if state == RUNNING else 0.0,
                       'left': float(left) if state == PAUSED else 0.0}
        if state == RUNNING:
            self._tick.start(500)
        else:
            self._tick.stop()
        self._save()
        self.changed.emit()

    def run_timer(self, seconds: int):
        """From the start, whatever it was doing."""
        if not SHORTEST <= seconds <= LONGEST:
            raise Refused(f"A timer can run from {time_text(SHORTEST)} to {time_text(LONGEST)}.")
        self._set(RUNNING, seconds, seconds)

    def add_time(self, seconds: int):
        """More time for a timer that runs or waits; without one, a new timer."""
        if self.state not in (RUNNING, PAUSED):
            self.run_timer(seconds)
            return
        left = self.left + seconds
        if seconds <= 0 or left > LONGEST:
            raise Refused(f"A timer can run from {time_text(SHORTEST)} to {time_text(LONGEST)}.")
        self._set(self.state, max(self._timer['length'], left), left)

    def pause(self):
        """Refused when no timer runs."""
        if self.state != RUNNING:
            raise Refused("There is no timer running.")
        self._set(PAUSED, self._timer['length'], max(1.0, self.left))

    def resume(self):
        """Refused when no timer waits."""
        if self.state != PAUSED:
            raise Refused("There is no timer on pause.")
        self._set(RUNNING, self._timer['length'], self._timer['left'])

    def stop_timer(self):
        """Forget it, without a message."""
        if self.state != IDLE:
            self._set(IDLE)

    def _look(self):
        if self.state == RUNNING and self.left <= 0:
            length = self._timer['length']
            self._set(OVER, length)
            self.over.emit(f"The timer is over: {time_text(length)}")
