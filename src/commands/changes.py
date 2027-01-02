"""
Changes made with a command, and taking them back: only what the command itself changed.
"""

from collections import deque, namedtuple

from pagebook import Refused

# changes: {(section, key): (before, after)} in the config; back: for what lives elsewhere, takes it back itself
# asks: an agent may not take it back, as doing the opposite needs a yes
Undo = namedtuple('Undo', "number what changes back asks", defaults=(None, False))
MOST_UNDO = 30


def differences(before: dict, after: dict) -> dict:
    """What changed between two configs, per section and key. None stands for not there."""
    found = {}
    for section in {**before, **after}:
        old, new = before.get(section) or {}, after.get(section) or {}
        if isinstance(old, dict) and isinstance(new, dict):
            found.update({(section, k): (old.get(k), new.get(k)) for k in {**old, **new} if old.get(k) != new.get(k)})
    return found


class Changes:
    """The last ones, the newest at the end."""

    def __init__(self, app):
        """app: the main window."""
        self._app, self._config = app, app.config
        self._kept: deque[Undo] = deque(maxlen=MOST_UNDO)
        self._count = 0

    @property
    def last(self) -> Undo | None:
        """The one that undo would take back."""
        return self._kept[-1] if self._kept else None

    def change(self, what: str, change):
        """Do something to the config, put it on the screen and remember how it was."""
        before = self._config.snapshot()
        try:
            change()
        except Refused:         # Maybe halfway
            self._put_back(differences(before, self._config.snapshot()))
            raise
        changes = differences(before, self._config.snapshot())
        if not changes:
            return f"Nothing to change. {what}", None
        self._store(changes)
        return self._remember(what, changes)

    def did(self, what: str, back, asks: bool = False) -> tuple[str, None]:
        """Remember how to take this back. It isn't in the config."""
        return self._remember(what, {}, back, asks)

    def _remember(self, what: str, *more) -> tuple[str, None]:
        self._count += 1
        self._kept.append(Undo(self._count, what, *more))
        return what, None

    def _put_back(self, changes: dict):
        for (section, key), (old, _) in changes.items():
            self._config.put_back(section, key, old)

    def _store(self, changes: dict):
        if not self._config.save():
            self._put_back(changes)
            raise Refused("The settings couldn't be saved, so nothing changed. The log says why.")
        self._app.apply_settings()

    def take_back(self):
        """Undo the last one, unless somebody changed the same thing since."""
        last = self.last
        if not last:
            raise Refused("There is nothing to undo. Only changes made with a command since the dashboard started can be.")
        if last.back:
            self._kept.pop()
            last.back()
            return f"Undone: {last.what}", None
        now = self._config.snapshot()
        if any((now.get(section) or {}).get(key) != after for (section, key), (_, after) in last.changes.items()):
            self._kept.pop()
            raise Refused(f"Not undone, because it was changed again on the screen since: {last.what}")
        self._put_back(last.changes)
        self._store({place: (after, old) for place, (old, after) in last.changes.items()})
        self._kept.pop()
        return f"Undone: {last.what}", None
