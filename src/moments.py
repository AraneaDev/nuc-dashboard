"""
Times in words: “tomorrow 8:00”, “in 20m” or “every thursday 19:00”, read from a sentence and written again.
"""

import re
from calendar import monthrange
from datetime import date, datetime, timedelta
from datetime import time as clock_time

from calendars import day_name
from pagebook import Refused

EVERY = {'day': "every day", 'weekday': "every weekday", 'week': "every week", 'month': "every month"}
DAYS = ('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday')
MONTHS = ('jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec')
MORNING, EVENING = (9, 0), (20, 0)      # What a day without a time means, and "tonight"
USE = "Say when and then what: “remind tomorrow 8:00 Bins out”, “remind in 20m Tea”, “remind every thursday 19:00 Bins out”."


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


class _Moment:
    """A day, a clock time and how often, as far as the words said them."""

    def __init__(self, here: datetime):
        self.here, self.every = here, ""
        self.day: date | int | None = None       # A number for a day of the week
        self.clock: tuple[int, int] | None = None

    @property
    def is_empty(self) -> bool:
        return self.day is None and self.clock is None and not self.every

    def take(self, words: list[str]) -> int:
        """Read what stands at the start. Gives how many words that took; 0 when they say nothing about a time, or say it twice."""
        readers = self._small_word, self._often, self._near, self._weekday, self._clock, self._date
        return next(filter(None, (read(words) for read in readers)), 0)

    def _small_word(self, words: list[str]) -> int:
        """“at 8”, and “at” or “on” before something that says more by itself."""
        if words[0] not in ('at', 'on') or len(words) < 2 or self.clock is not None and self.day is not None:
            return 0
        dated = _date(words[1:], self.here.date())
        hour = words[0] == 'at' and re.fullmatch(r"[0-9]{1,2}", words[1]) and not dated
        if hour and int(words[1]) < 24:
            self.clock = int(words[1]), 0
            return 2
        return int(bool(hour or dated or _clock(words[1]) or _weekday(words[1]) is not None))

    def _often(self, words: list[str]) -> int:
        if self.every:
            return 0
        if words[0] in ('daily', 'weekdays'):
            self.every = 'day' if words[0] == 'daily' else 'weekday'
            return 1
        if words[0] != 'every' or len(words) < 2:
            return 0
        if words[1] in EVERY:
            self.every = words[1]
            return 2
        weekday = _weekday(words[1])
        if weekday is None:
            return 0
        self.every, self.day = 'week', weekday
        return 2

    def _near(self, words: list[str]) -> int:
        if words[0] not in ('today', 'tonight', 'tomorrow') or self.day is not None:
            return 0
        self.day = self.here.date() + timedelta(days=words[0] == 'tomorrow')
        if words[0] == 'tonight' and self.clock is None and not (len(words) > 1 and _clock(words[1])):        # Not “tonight 21:00”
            self.clock = EVENING
        return 1

    def _weekday(self, words: list[str]) -> int:
        found = _weekday(words[0])
        if found is None or self.day is not None:
            return 0
        self.day = found
        return 1

    def _clock(self, words: list[str]) -> int:
        found = _clock(words[0])
        if not found or self.clock is not None:
            return 0
        self.clock = found
        return 1

    def _date(self, words: list[str]) -> int:
        found = _date(words, self.here.date()) if self.day is None else None
        if not found:
            return 0
        self.day, used = found
        return used

    def when(self) -> datetime:
        """The first time it comes round. A date that has passed stays in the past."""
        today = self.here.date()
        named = isinstance(self.day, int)
        day = today + timedelta(days=(self.day - today.weekday()) % 7) if named else self.day or today
        when = datetime.combine(day, clock_time(*(self.clock or MORNING)))
        if when <= self.here and (named or self.day is None):
            when += timedelta(days=7 if named else 1)
        while self.every == 'weekday' and not named and when.weekday() > 4:
            when += timedelta(days=1)
        return when


def read_when(words: list[str], now: float) -> tuple[float, str, list[str]]:
    """The time at the start of these words: when, how often ('' for once) and the words after it."""
    words = " ".join(words).split()
    low = [w.lower().rstrip(",") for w in words]
    after = low[:1] == ['in']
    if after or _span(low[:1]):
        found = _span(low[after:])
        if not found or not found[0]:
            raise Refused(USE)
        return now + found[0], "", words[after + found[1]:]
    moment, at = _Moment(datetime.fromtimestamp(now)), 0
    while at < len(low) and (used := moment.take(low[at:])):
        at += used
    if moment.is_empty:
        raise Refused(USE)
    return moment.when().timestamp(), moment.every, words[at:]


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
