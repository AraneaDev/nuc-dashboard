"""
Night mode: between two hours, the screen goes dark once nobody has touched it for a while.
"""

import time

DEFAULTS = {'enabled': True, 'start': 23, 'end': 7, 'idle_minutes': 10}


def in_window(hour: int, start: int, end: int) -> bool:
    """True inside [start, end). The window may run past midnight; equal hours mean never."""
    if start <= end:
        return start <= hour < end
    return hour >= start or hour < end


class NightWatch:
    """Decides when the screen should be dark. Touches go in, is_dark() comes out."""

    def __init__(self, settings, clock=time.time):
        """settings: callable returning the config's 'night' section."""
        self._settings = settings
        self._clock = clock
        self._touched = clock()
        self._asked = False      # Someone wants it dark now, whatever the time

    def touch(self):
        """Someone used the screen: light, and the waiting starts again."""
        self._touched = self._clock()
        self._asked = False

    def darken(self):
        """Dark until the next touch."""
        self._asked = True

    def is_dark(self) -> bool:
        """Whether the screen should be dark now."""
        if self._asked:
            return True
        s = {**DEFAULTS, **(self._settings() or {})}
        now = self._clock()
        if not s['enabled'] or not in_window(time.localtime(now).tm_hour, s['start'], s['end']):
            return False
        return now - self._touched >= s['idle_minutes'] * 60
