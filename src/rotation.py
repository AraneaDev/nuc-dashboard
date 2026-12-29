"""
Pages turning by themselves: each stays its own time, a touch holds the page, and then the main page comes back.
Which page follows is up to PageBook.following().
"""

from collections.abc import Callable

from PyQt6.QtCore import QObject, QTimer

from options import value_of
from pagebook import PageBook


class Rotation(QObject):
    """Moves the pager. start() once the window is there."""

    def __init__(self, book: PageBook, config, pager, busy: Callable[[], bool], parent=None):
        """busy: whether something lies over the pages, so they should wait."""
        super().__init__(parent)
        self._book, self._config, self._pager, self._busy = book, config, pager, busy
        self.held = False                 # Someone touched the screen
        self._came_from = None            # The page before the main one, when that comes back between all others
        self.paused = bool(value_of(config, 'display.paused'))
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.turn)

    @property
    def hold_ms(self) -> int:
        """How long a touch holds the page."""
        return value_of(self._config, 'display.hold_minutes') * 60_000

    @property
    def progress(self) -> float:
        """How much of its time the page has had, from 0 to 1. Stays 0 while the pages wait for someone."""
        left, whole = self.timer.remainingTime(), self.timer.interval()
        return 1 - left / whole if whole and left >= 0 and not self.held and not self.paused else 0

    def page_ms(self, number: int) -> int:
        """How long a page stays. One that was opened by hand stays as long as any other."""
        return (self._book.seconds(self._book.ids[number]) or value_of(self._config, 'display.rotation_interval')) * 1000

    def start(self):
        """The page that shows gets its full time."""
        self.timer.start(self.page_ms(self._pager.currentIndex()))

    def restart(self):
        """The same after the pages or their times changed, unless a touch holds the page."""
        if not self.held:
            self.start()

    def hold(self):
        """Someone used the screen: stay on what they picked before turning pages again."""
        self.held = True
        self.timer.start(self.hold_ms)

    def pause(self, on: bool):
        """Pages stay where they are until someone turns them."""
        self.paused = on
        self._config.set_nested('display', 'paused', value=on)
        self._config.save()
        if not on:
            self.held = False
            self.start()

    def turn(self):
        """To the next page, or back to the main one after a touch."""
        if self.paused or self._busy():
            self.start()
            return
        current = self._book.ids[self._pager.currentIndex()]
        if current != self._book.main:
            self._came_from = current
        following = self._book.number(self._book.following(current, self._came_from, self.held))
        self.held = False
        self.timer.start(self.page_ms(following))
        self._pager.slide_to(following, 'left')
