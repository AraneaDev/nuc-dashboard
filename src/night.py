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

    def at_night(self) -> bool:
        """Whether these are the hours of the dark screen, also just after a start."""
        s = {**DEFAULTS, **(self._settings() or {})}
        return in_window(time.localtime(self._clock()).tm_hour, s['start'], s['end'])

    def bedtime(self) -> bool:
        """From two hours before the night until it ends, and not while the screen is dark already."""
        s = {**DEFAULTS, **(self._settings() or {})}
        return not self._asked and in_window(time.localtime(self._clock()).tm_hour, (s['start'] - 2) % 24, s['end'])

    def is_dark(self) -> bool:
        """Whether the screen should be dark now."""
        return self._asked or {**DEFAULTS, **(self._settings() or {})}['enabled'] and self.nobody_up()

    def nobody_up(self) -> bool:
        """The same hours and the same wait, also for people who keep the screen lit at night."""
        s = {**DEFAULTS, **(self._settings() or {})}
        now = self._clock()
        return self._asked or in_window(time.localtime(now).tm_hour, s['start'], s['end']) and now - self._touched >= s['idle_minutes'] * 60
