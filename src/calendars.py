"""
Calendars from Outlook, Google and others, read through their private iCal links.

Such a link opens the whole calendar to whoever has it. So the links stay in a file only this user can read, never go to a
phone, an agent or the log, and are only asked for over https. Agents may look at the events only when a person said so.
"""

import hashlib
import json
import logging
import re
import secrets
import threading
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from urllib.parse import urlsplit

import requests

from files import kept, write_private
from pagebook import Refused

logger = logging.getLogger(__name__)

CALENDARS_FILE = kept("calendars.json")
COLORS = {'mint': "#3bff9e", 'violet': "#b3a1ff", 'sky': "#5cc8ff", 'pink': "#ff8ad1", 'sand': "#e8c48a", 'lime': "#c6f24e"}
MOST, LONGEST_NAME, LONGEST_LINK = 6, 20, 2000
EVERY, PATIENCE = 600, 25      # Seconds
LARGEST = 20_000_000           # Bytes
DAYS = 32                      # How far ahead the sheet with days goes, today included
MONTHS_BACK, MONTHS_AHEAD = 1, 6      # What is read, next to this month
MOST_EVENTS = 2000             # Of one calendar
ONLY_BUSY = "this link only says “Busy”. Use the secret address"
HEADERS = {'User-Agent': "Mozilla/5.0 (X11; Linux x86_64) calendar reader", 'Accept': "text/calendar, */*"}


class CalendarBook:
    """Which calendars there are and which agents may read them. Any thread may ask."""

    def __init__(self, path: str = CALENDARS_FILE):
        self._path, self._lock = path, threading.RLock()
        self._calendars: list[dict] = []
        self._agents: list[str] = []
        self._load()

    def _load(self):
        try:
            with open(self._path) as f:
                found = json.load(f)
            self._calendars = [{k: str(c[k]) for k in ('id', 'name', 'color', 'url')} for c in found['calendars']][:MOST]
            self._agents = [a for a in found.get('agents') or [] if isinstance(a, str)]
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            logger.error(f"Could not read the list of calendars: {type(e).__name__}")

    def _save(self, calendars: list[dict], agents: list[str]):
        try:
            write_private(self._path, {'calendars': calendars, 'agents': agents})
        except OSError as e:
            logger.error(f"Could not keep the list of calendars: {type(e).__name__}")
            raise Refused("The calendars couldn't be saved. The log says why.") from None
        self._calendars, self._agents = calendars, agents

    # -- asking --------------------------------------------------------------------
    def links(self) -> dict[str, str]:
        """Only for fetching."""
        with self._lock:
            return {c['id']: c['url'] for c in self._calendars}

    def all(self) -> list[dict]:
        """Without the links."""
        with self._lock:
            return [{k: c[k] for k in ('id', 'name', 'color')} for c in self._calendars]

    def may_read(self, agent: str) -> bool:
        """Off until a person allows it."""
        with self._lock:
            return agent in self._agents

    # -- changing --------------------------------------------------------------------
    def add(self, name: str, url: str, color: str = "") -> str:
        """Gives its id. Without a color it gets one that no other calendar has."""
        name, url = " ".join(str(name).split()), str(url).strip()
        if url.lower().startswith(("webcal://", "webcals://")):       # What Apple and Outlook call the same link
            url = "https://" + url.split("://", 1)[1]
        try:
            parts = urlsplit(url)
            good = parts.scheme == 'https' and parts.hostname and len(url) <= LONGEST_LINK and not any(c.isspace() for c in url)
        except ValueError:
            good = False
        if not name:
            raise Refused("Give the calendar a name.")
        if len(name) > LONGEST_NAME:
            raise Refused(f"A name can have {LONGEST_NAME} characters.")
        if not good:
            raise Refused("That isn't an iCal link. It starts with https:// or webcal://.")
        with self._lock:
            if len(self._calendars) >= MOST:
                raise Refused(f"{MOST} calendars is the most. Remove one first.")
            if url in [c['url'] for c in self._calendars]:
                raise Refused("That calendar is on the list already.")
            used = [c['color'] for c in self._calendars]
            if color not in COLORS:
                color = next(c for c in [*(c for c in COLORS if c not in used), *COLORS])
            key = secrets.token_hex(4)
            self._save([*self._calendars, {'id': key, 'name': name, 'color': color, 'url': url}], self._agents)
            return key

    def _find(self, key: str) -> dict:
        found = next((c for c in self._calendars if c['id'] == key), None)
        if not found:
            raise Refused("That calendar is gone already.")
        return found

    def remove(self, key: str):
        """Forget a calendar and its link."""
        with self._lock:
            gone = self._find(key)
            self._save([c for c in self._calendars if c is not gone], self._agents)

    def paint(self, key: str, color: str):
        """color: a key of COLORS."""
        if color not in COLORS:
            raise Refused(f"Choose from {', '.join(COLORS)}.")
        with self._lock:
            found = self._find(key)
            self._save([{**c, 'color': color} if c is found else c for c in self._calendars], self._agents)

    def allow(self, agent: str, on: bool):
        """Whether this agent may read the events."""
        with self._lock:
            self._save(self._calendars, [a for a in self._agents if a != agent] + [agent] * bool(on))


# ============================================================================
# Reading
# ============================================================================

@dataclass(frozen=True)
class Event:
    """One appointment; one that repeats gives an Event each time."""

    calendar: str
    title: str
    start: float            # Unix time; for a whole day: its midnight here
    end: float
    whole: bool = False     # Takes whole days
    place: str = ""


class Unreadable(Exception):
    """Why a calendar can't be shown, in plain words and without its link."""


def _moment(value) -> float:
    if isinstance(value, datetime):
        return value.timestamp()          # Without a time zone it means the time here
    return datetime(value.year, value.month, value.day).timestamp()


def month_after(day: date, by: int) -> date:
    """The first day of the month so many months on, or back."""
    year, month = divmod(day.year * 12 + day.month - 1 + by, 12)
    return date(year, month + 1, 1)


def read_span(today: date) -> tuple[date, int]:
    """The first day to read and how many: every square the calendar page can show."""
    first = month_after(today, -MONTHS_BACK) - timedelta(days=6)
    return first, (month_after(today, MONTHS_AHEAD + 1) + timedelta(days=6) - first).days


def only_busy(events: list[Event]) -> bool:
    """Whether a link hides what is on, as Google's public address does."""
    return bool(events) and all(e.title.lower() == "busy" for e in events)


def read_calendar(data: bytes, key: str, first: date, days: int = DAYS) -> list[Event]:
    """The events in these days, with every repeat written out."""
    import icalendar
    import recurring_ical_events
    if b"BEGIN:VCALENDAR" not in data[:2000].upper():
        raise Unreadable("the link gives something that isn't a calendar")
    begin = datetime(first.year, first.month, first.day).astimezone()
    last = first + timedelta(days=days)
    end = datetime(last.year, last.month, last.day).astimezone()
    try:
        found = recurring_ical_events.of(icalendar.Calendar.from_ical(data), skip_bad_series=True).between(begin, end)
    except Exception as e:      # Anything can be in there
        logger.warning("A calendar can't be read: %s", type(e).__name__)
        raise Unreadable("the calendar can't be read") from None
    events = []
    for e in found:
        try:
            if str(e.get('STATUS') or "").upper() == 'CANCELLED':
                continue
            start, stop = e.start, e.end
            whole = not isinstance(start, datetime)
            a, b = _moment(start), _moment(stop)
            if whole and b <= a:
                b = _moment(start + timedelta(days=1))
            title = " ".join(str(e.get('SUMMARY') or "Busy").split())
            place = " ".join(str(e.get('LOCATION') or "").split())
            events.append(Event(key, title[:200], a, max(a, b), whole, place[:200]))
        except Exception as problem:
            logger.warning("Skipped an event: %s", type(problem).__name__)
    return sorted(events, key=lambda e: (e.start, not e.whole, e.title))[:MOST_EVENTS]


def fetch(url: str) -> bytes:
    """What a link gives. Never lets the link itself into a message: exceptions of requests carry it."""
    try:
        with requests.get(url, headers=HEADERS, timeout=PATIENCE, stream=True) as answer:
            if not answer.url.startswith("https://"):
                raise Unreadable("the link leads to a page without encryption")
            if answer.status_code in (401, 403, 404, 410):
                raise Unreadable("the link doesn't work any more")
            if answer.status_code >= 400:
                raise Unreadable(f"it gives error {answer.status_code}")
            data = bytearray()
            for piece in answer.iter_content(65536):
                data += piece
                if len(data) > LARGEST:
                    raise Unreadable("the calendar is too large")
            return bytes(data)
    except requests.exceptions.RequestException as e:
        logger.warning("A calendar can't be reached: %s", type(e).__name__)
        raise Unreadable("it can't be reached") from None


class CalendarMonitor:
    """Fetches every calendar now and then, and keeps the events around today."""

    def __init__(self, book: CalendarBook, fetch=fetch, clock=time.time):
        self._book, self._fetch, self._clock = book, fetch, clock
        self._events: dict[str, list[Event]] = {}
        self._why: dict[str, str] = {}
        self._at: dict[str, float] = {}
        self._marks: dict[str, tuple] = {}        # Id -> what was read, and for which day
        self._asked: dict[str, tuple] = {}        # Id -> when, and for which day

    def _late(self) -> list[str]:
        """Calendars whose time has come. A new day also needs a look, for what comes into view."""
        now, today = self._clock(), date.fromtimestamp(self._clock())
        return [key for key in self._book.links()
                if key not in self._asked or now - self._asked[key][0] >= EVERY or self._asked[key][1] != today]

    @property
    def due(self) -> bool:
        """Whether any calendar should be read again."""
        return bool(self._late())

    def refresh(self):
        """Fetch the ones whose time has come. Takes as long as the slowest link."""
        links = self._book.links()
        for key in self._late():
            now = self._clock()
            today = date.fromtimestamp(now)
            self._asked[key] = now, today
            try:
                data = self._fetch(links[key])
                # Writing out every repeat takes seconds, and mostly nothing changed. Google puts the time of asking with each event
                mark = hashlib.sha256(re.sub(rb"(?m)^DTSTAMP[:;].*$", b"", data)).digest(), today, time.tzname
                events = self._events[key] if self._marks.get(key) == mark else read_calendar(data, key, *read_span(today))
                self._events[key], self._at[key], self._marks[key] = events, self._clock(), mark
                self._why.pop(key, None)
                if only_busy(events):
                    self._why[key] = ONLY_BUSY
            except Unreadable as e:       # What it had stays
                self._why[key] = str(e)
            except Exception as e:
                logger.error("Reading a calendar failed: %s", type(e).__name__)
                self._why[key] = "the calendar can't be read"

    def snapshot(self) -> dict:
        """The calendars, each with when it was read and what is wrong with it, and all events in order."""
        calendars = self._book.all()
        events = sorted((e for c in calendars for e in self._events.get(c['id']) or []), key=lambda e: (e.start, not e.whole, e.title))
        return {'calendars': [{**c, 'why': self._why.get(c['id'], ""), 'at': self._at.get(c['id'], 0)} for c in calendars],
                'events': [e.__dict__ for e in events]}


# ============================================================================
# Showing
# ============================================================================

def day_start(day: date) -> float:
    """Its midnight here, in unix time."""
    return datetime(day.year, day.month, day.day).timestamp()


def on_day(events: list[dict], day: date) -> list[dict]:
    """Whole days first. An event that goes on past midnight is on each of its days."""
    begin, end = day_start(day), day_start(day + timedelta(days=1))
    found = [e for e in events if e['start'] < end and (e['end'] > begin or e['start'] >= begin)]
    return sorted(found, key=lambda e: (not e['whole'], e['start']))


def coming(events: list[dict], now: float) -> list[tuple[date, dict]]:
    """What isn't over yet, each once, on the first day from today that it is on."""
    today = date.fromtimestamp(now)
    found = [(max(today, date.fromtimestamp(e['start'])), e) for e in events if e['end'] > now or e['start'] >= now]
    return sorted(found, key=lambda pair: (pair[0], not pair[1]['whole'], pair[1]['start']))


def day_name(day: date, today: date, full: bool = False) -> str:
    """Today, Tomorrow, or the date: short, or written out."""
    known = {0: "Today", 1: "Tomorrow"}.get((day - today).days)
    return known or (f"{day:%A} {day.day} {day:%B}" if full else f"{day:%a} {day.day} {day:%b}")


def time_words(event: dict, day: date) -> str:
    """ "14:00", "until 11:00" when it began before that day, or "all day"."""
    begin, end = day_start(day), day_start(day + timedelta(days=1))
    if event['whole'] or event['start'] < begin and event['end'] >= end:
        return "all day"
    if event['start'] < begin:
        return f"until {datetime.fromtimestamp(event['end']):%H:%M}"
    return f"{datetime.fromtimestamp(event['start']):%H:%M}"
