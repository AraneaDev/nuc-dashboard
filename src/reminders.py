"""
Reminders: what someone wants to hear at a certain time, and a word before an appointment.

A reminder that is due stays on the screen until someone says Done or Later. They live outside the repository, in a file
only this user can read. Appointments come from the calendars and are never written down here, nor told to an agent.
"""

import hashlib
import json
import logging
import time

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from files import kept, write_private
from moments import EVERY, following
from pagebook import Refused

logger = logging.getLogger(__name__)

REMINDERS_FILE = kept("reminders.json")
LONGEST_TEXT, MOST = 200, 60
FARTHEST_DAYS = 3 * 366
AFTER_START_S = 600                     # An appointment that began this long ago needs no word any more


class Reminders(QObject):
    """All reminders, and which of them are due. Runs on the thread of the screen."""

    changed = pyqtSignal()
    came = pyqtSignal(dict)         # One just became due

    def __init__(self, path: str = REMINDERS_FILE, before=lambda: 30, parent=None, clock=time.time):
        """before: minutes an appointment is told ahead; 0 for not at all."""
        super().__init__(parent)
        self._path, self._before, self._clock = path, before, clock
        self._list: list[dict] = []         # id, text, at, planned (this time), first (the very first time), every, due
        self._last = 0              # The highest number ever given: one that is gone doesn't come back as something else
        self._events: list[dict] = []       # The calendar as it was read last
        self._seen: dict[str, float] = {}   # Appointments someone put away, and when those begin
        self._told: set = set()             # Appointments that are on the screen
        self._load()
        self._tick = QTimer(self)
        self._tick.timeout.connect(self.look)

    def start(self):
        """Once there is someone to hear about them."""
        self._tick.start(1000)
        self.look()

    # -- storage ------------------------------------------------------------------------------
    def _load(self):
        try:
            with open(self._path) as f:
                found = json.load(f)
            for r in found['reminders'][:MOST]:
                if r['every'] in ('', *EVERY) and str(r['text']).strip():
                    self._list.append({'id': int(r['id']), 'text': str(r['text'])[:LONGEST_TEXT], 'at': float(r['at']),
                                       'planned': float(r['planned']), 'first': float(r.get('first', r['planned'])), 'every': r['every'], 'due': bool(r['due'])})
            self._seen = {str(k): float(v) for k, v in (found.get('seen') or {}).items()}
            self._last = max([int(found.get('last') or 0), *(r['id'] for r in self._list)])
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            logger.error(f"Could not read the reminders: {type(e).__name__}")

    def _keep(self, reminders: list[dict]):
        """Refused when they can't be saved; then nothing changed."""
        try:
            write_private(self._path, {'reminders': reminders, 'seen': self._seen, 'last': self._last})
        except OSError as e:
            logger.error(f"Could not keep the reminders: {e}")
            raise Refused("The reminder couldn't be saved. The log says why.") from None
        self._list = reminders
        self.changed.emit()

    # -- looking --------------------------------------------------------------------------------
    def all(self) -> list[dict]:
        """What someone asked for, the first one first. Appointments are not in here."""
        return [dict(r) for r in sorted(self._list, key=lambda r: (not r['due'], r['at']))]

    def due(self) -> list[dict]:
        """What should be on the screen now, appointments first. Theirs have a text for an id."""
        now, soon = self._clock(), []
        for e in self._events:
            # A mark of it, because the file mustn't say what is in someone's calendar
            key = "e" + hashlib.sha256(f"{e['calendar']}|{e['start']:.0f}|{e['title']}".encode()).hexdigest()[:16]
            if not e['whole'] and key not in self._seen and e['start'] - self._before() * 60 <= now < e['start'] + AFTER_START_S \
                    and self._before():
                soon.append({'id': key, 'text': e['title'], 'at': e['start'], 'every': "", 'place': e['place'], 'event': True})
        return soon + [{**r, 'place': "", 'event': False} for r in self.all() if r['due']]

    def _find(self, number) -> dict:
        found = next((r for r in self._list if str(r['id']) == str(number)), None)
        if not found:
            raise Refused(f"There is no reminder {number}." + (" “nucdash reminders” lists them." if self._list else ""))
        return found

    # -- changing ---------------------------------------------------------------------------------
    def add(self, text: str, at: float, every: str = "") -> dict:
        """at: unix time; every: '' or a key of EVERY."""
        text, now = " ".join(text.split()), self._clock()
        if not text:
            raise Refused("Say what to remind you of.")
        if len(text) > LONGEST_TEXT:
            raise Refused(f"A reminder can have {LONGEST_TEXT} characters; this has {len(text)}.")
        if every not in ('', *EVERY):
            raise Refused(f"Choose from {', '.join(EVERY)}.")
        if at <= now:
            raise Refused("That time is already over.")
        if at > now + FARTHEST_DAYS * 86400:
            raise Refused("That is too far away: three years is the most.")
        if len(self._list) >= MOST:
            raise Refused(f"There are {MOST} reminders already. Remove some first.")
        self._last += 1
        new = {'id': self._last, 'text': text, 'at': at, 'planned': at, 'first': at, 'every': every, 'due': False}
        self._keep([*self._list, new])
        return dict(new)

    def put_back(self, reminder: dict):
        """One that was removed, as it was."""
        self._keep([*[r for r in self._list if r['id'] != reminder['id']], dict(reminder)])

    def remove(self, number) -> dict:
        """For good, also one that repeats. Gives back what it was."""
        gone = self._find(number)
        self._keep([r for r in self._list if r is not gone])
        return dict(gone)

    def done(self, number):
        """It goes from the screen; one that repeats waits for its next time."""
        if self._put_away(number):
            return
        r = self._find(number)
        rest = [x for x in self._list if x is not r]
        if r['every']:
            # From the very first time: the 31st stays the 31st after a February
            at = following(r['first'], r['every'], max(self._clock(), r['planned']))
            rest.append({**r, 'at': at, 'planned': at, 'due': False})
        self._keep(rest)

    def later(self, number, seconds: float):
        """Once more after this long. An appointment just goes: it won't wait."""
        if self._put_away(number):
            return
        r = self._find(number)
        if not 60 <= seconds <= 31 * 86400:
            raise Refused("Later can be from a minute to a month.")
        self._keep([{**x, 'at': self._clock() + seconds, 'due': False} if x is r else x for x in self._list])

    def _put_away(self, key) -> bool:
        event = next((e for e in self.due() if e['event'] and e['id'] == key), None)
        if not event:
            return False
        now = self._clock()
        self._seen = {**{k: at for k, at in self._seen.items() if at > now - 86400}, key: event['at']}
        self._keep(self._list)
        return True

    # -- the time -------------------------------------------------------------------------------------
    def read_events(self, events: list[dict]):
        """The calendar's events, each time it was read."""
        if events != self._events:
            self._events = events
            self.look()

    def look(self):
        """Whether something became due."""
        now = self._clock()
        ripe = [r for r in self._list if not r['due'] and r['at'] <= now]
        if ripe:
            try:
                self._keep([{**r, 'due': True} if r in ripe else r for r in self._list])
            except Refused:
                for r in ripe:          # A full disk is no reason to stay silent
                    r['due'] = True
                self.changed.emit()
            for r in ripe:
                self.came.emit({**r, 'place': "", 'event': False})
        events = [e for e in self.due() if e['event']]
        keys = {e['id'] for e in events}
        if keys != self._told:
            fresh, self._told = [e for e in events if e['id'] not in self._told], keys
            self.changed.emit()
            for e in fresh:
                self.came.emit(e)
