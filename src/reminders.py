"""
Reminders: what someone wants to hear at a certain time, and a word before an appointment.

A reminder that is due stays on the screen until someone says Done or Later. They live outside the repository, in a file
only this user can read. Appointments come from the calendars and are never written down here, nor told to an agent.
"""

import hashlib
import json
import logging
import re
import time
from calendar import monthrange
from datetime import date, datetime, timedelta

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from calendars import day_name
from files import kept, write_private
from pagebook import Refused

logger = logging.getLogger(__name__)

REMINDERS_FILE = kept("reminders.json")
LONGEST_TEXT, MOST = 200, 60
FARTHEST_DAYS = 3 * 366
EVERY = {'day': "every day", 'weekday': "every weekday", 'week': "every week", 'month': "every month"}
DAYS = ('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday')
MONTHS = ('jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec')
MORNING, EVENING = (9, 0), (20, 0)      # What a day without a time means, and "tonight"
AFTER_START_S = 600                     # An appointment that began this long ago needs no word any more
USE = "Say when and then what: “remind tomorrow 8:00 Bins out”, “remind in 20m Tea”, “remind every thursday 19:00 Bins out”."


# ------------------------------------------------------------------------- reading times
def _clock(word: str) -> tuple[int, int] | None:
    """ "8:00", "20.30", "8am" and "8:30pm"; None when it is no time."""
    m = re.fullmatch(r"([0-9]{1,2})(?:[:.]([0-5][0-9]))?(am|pm)?", word)
    if not m or not (m[2] or m[3]):
        return None
    hour = int(m[1])
    if m[3]:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + 12 * (m[3] == 'pm')
    return (hour, int(m[2] or 0)) if hour < 24 else None


def _span(words: list[str]) -> tuple[int, int] | None:
    """Seconds, and how many words said so: "20m", "1h30m", "2 hours", "an hour"."""
    units = {'m': 60, 'h': 3600, 'd': 86400}
    if words and re.fullmatch(r"(?:[0-9]{1,4}(?:min|m|h|d))+", words[0]):
        return sum(int(n) * units[u[0]] for n, u in re.findall(r"([0-9]+)(min|m|h|d)", words[0])), 1
    if len(words) > 1 and re.fullmatch(r"[0-9]{1,4}|an?", words[0]) and re.fullmatch(r"(min(ute)?|hour|day|week)s?", words[1]):
        return (int(words[0]) if words[0].isdecimal() else 1) * (604800 if words[1][0] == 'w' else units[words[1][0]]), 2
    return None


def _weekday(word: str) -> int | None:
    return next((i for i, d in enumerate(DAYS) if word in (d, d[:3], d + 's')), None)


def _date(words: list[str], today: date) -> tuple[date, int] | None:
    """2027-01-03, "3 january" and "january 3", this year or else the next."""
    with_year = re.fullmatch(r"([0-9]{4})-([0-9]{1,2})-([0-9]{1,2})", words[0])
    try:
        if with_year:
            return date(*map(int, with_year.groups())), 1
        if len(words) > 1:
            number, month = (words[0], words[1]) if words[0].isdecimal() else (words[1], words[0])
            if number.isdecimal() and month[:3] in MONTHS and month.isalpha():
                found = date(today.year, MONTHS.index(month[:3]) + 1, int(number))
                return (found if found >= today else found.replace(year=today.year + 1)), 2
    except ValueError:
        raise Refused(f"“{' '.join(words[:2])}” is not a date.") from None
    return None


def read_when(words: list[str], now: float) -> tuple[float, str, list[str]]:
    """The time at the start of these words: when, how often ('' for once) and the words after it."""
    words = " ".join(words).split()
    low, here = [w.lower().rstrip(",") for w in words], datetime.fromtimestamp(now)
    at, day, clock, every = 0, None, None, ""
    if low[:1] == ['in'] or _span(low[:1]):
        skip = low[0] == 'in'
        found = _span(low[skip:])
        if not found or not found[0]:
            raise Refused(USE)
        return now + found[0], "", words[skip + found[1]:]
    while at < len(low):
        word, rest = low[at], low[at:]
        if word in ('at', 'on') and at + 1 < len(low) and (clock is None or day is None) \
                and (_clock(rest[1]) or _weekday(rest[1]) is not None or word == 'at' and re.fullmatch(r"[0-9]{1,2}", rest[1])
                     or _date(rest[1:], here.date())):
            at += 1
            if word == 'at' and re.fullmatch(r"[0-9]{1,2}", rest[1]) and int(rest[1]) < 24 and not _date(rest[1:], here.date()):
                clock = (int(rest[1]), 0)
                at += 1
        elif word == 'every' and not every and len(rest) > 1 and (rest[1] in EVERY or _weekday(rest[1]) is not None):
            every = rest[1] if rest[1] in EVERY else 'week'
            if every == 'week' and rest[1] != 'week':
                day = _weekday(rest[1])
            at += 2
        elif word in ('daily', 'weekdays') and not every:
            every, at = 'day' if word == 'daily' else 'weekday', at + 1
        elif word in ('today', 'tonight', 'tomorrow') and day is None:
            day = here.date() + timedelta(days=word == 'tomorrow')
            if word == 'tonight' and clock is None:
                clock = EVENING
                if len(rest) > 1 and _clock(rest[1]):       # "tonight 21:00"
                    clock = None
            at += 1
        elif _weekday(word) is not None and day is None:
            day, at = _weekday(word), at + 1
        elif clock is None and _clock(word):
            clock, at = _clock(word), at + 1
        elif day is None and _date(rest, here.date()):
            day, used = _date(rest, here.date())
            at += used
        else:
            break
    if day is None and clock is None and not every:
        raise Refused(USE)
    hour, minute = clock or MORNING
    if isinstance(day, int):
        when = datetime.combine(here.date() + timedelta(days=(day - here.weekday()) % 7), datetime.min.time())
        when = when.replace(hour=hour, minute=minute)
        if when <= here:
            when += timedelta(days=7)
    else:
        when = datetime.combine(day or here.date(), datetime.min.time()).replace(hour=hour, minute=minute)
        if when <= here and day is None:
            when += timedelta(days=1)
        while every == 'weekday' and when.weekday() > 4:
            when += timedelta(days=1)
    return when.timestamp(), every, words[at:]


def following(planned: float, every: str, now: float) -> float:
    """The first time after now that something planned then comes round again. The clock time stays, also in summer."""
    first = datetime.fromtimestamp(planned)
    if every == 'month':
        months = max(0, (datetime.fromtimestamp(now).year - first.year) * 12 + datetime.fromtimestamp(now).month - first.month)
        while True:
            year, month = divmod(first.year * 12 + first.month - 1 + months, 12)
            when = first.replace(year=year, month=month + 1, day=min(first.day, monthrange(year, month + 1)[1]))
            if when.timestamp() > now and when > first:
                return when.timestamp()
            months += 1
    step = 7 if every == 'week' else 1
    days = max(step, int((now - planned) // 86400 // step) * step)
    while True:
        when = first + timedelta(days=days)
        if when.timestamp() > now and not (every == 'weekday' and when.weekday() > 4):
            return when.timestamp()
        days += step


def when_words(at: float, now: float, every: str = "") -> str:
    """ "20:00", "Tomorrow 08:00" or "Thu 31 Dec 19:00", and how often."""
    when, today = datetime.fromtimestamp(at), date.fromtimestamp(now)
    day = "" if when.date() == today else day_name(when.date(), today) + " "
    often = f", every {when:%A}" if every == 'week' else f", {EVERY[every]}" if every else ""
    return f"{day}{when:%H:%M}{often}"


# ------------------------------------------------------------------------------ keeping them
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
