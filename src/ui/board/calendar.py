"""
Calendar: today large, and beside it the coming days that have something, as far ahead as there is room. A button shows a
month, with the chosen day written out beside it. Without a calendar the page says how to add one.
"""

import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from PyQt6.QtCore import QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPen
from PyQt6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from calendars import COLORS, MONTHS_AHEAD, MONTHS_BACK, coming, day_name, day_start, month_after, on_day, time_words
from theme import LIGHT, MINT, MUTED, TEXT, TOUCH, WARN, px

from .agenda import _Lines, color_of
from .controls import SignButton
from .draw import alpha, cut_path, draw_text, text_font
from .home import rain_outlook
from .kit import SIDE, BoardRow, EmptyState, WeatherIcon, button, degrees, fmt_duration, lbl, stale_note, weather_icon, weather_text
from .news import fit_lines


def next_one(events: list[dict], now: float) -> tuple[date, dict] | None:
    """What comes first. On that day, something with a time goes before what takes the whole day."""
    found = coming(events, now)
    return next(((day, e) for day, e in found if day == found[0][0] and time_words(e, day) != "all day"), found[0] if found else None)


def when_words(event: dict, day: date, now: float) -> str:
    """ "Now, until 15:00", "14:00 – 15:00" or "All day"."""
    clock, end = time_words(event, day), datetime.fromtimestamp(event['end'])
    if clock == "all day":
        return "All day"
    if event['start'] <= now < event['end']:
        return f"Now, until {end:%H:%M}"
    return f"{clock} – {end:%H:%M}" if end.date() == day and event['end'] > event['start'] else clock


def weeks_of(month: date) -> list[date]:
    """Every day in the squares of a month, whole weeks from Monday. month: its first day."""
    first, after = month - timedelta(days=month.weekday()), month_after(month, 1)
    count = -(-(after - first).days // 7) * 7
    return [first + timedelta(days=i) for i in range(count)]


def away_words(day: date, today: date) -> str:
    """How far off a day is."""
    days = (day - today).days
    known = {0: "Today", 1: "Tomorrow", -1: "Yesterday"}.get(days)
    return known or (f"In {days} days" if days > 0 else f"{-days} days ago")


def is_bar(event: dict) -> bool:
    """What takes whole days, or more than one, runs under the days as a line."""
    return event['whole'] or event['end'] - event['start'] >= 86400


def bars_of(events: list[dict], week: list[date]) -> list[tuple[dict, int, int, int]]:
    """The bars of a week: the event, its first and last square (0 to 6) and its line. None lies over another."""
    found, taken = [], []        # taken: for each line, the last square in use
    bars = [(on, e) for e in events if is_bar(e) and (on := [i for i, d in enumerate(week) if on_day([e], d)])]
    for on, event in sorted(bars, key=lambda b: (b[0][0], -len(b[0]))):
        line = next((n for n, last in enumerate(taken) if last < on[0]), len(taken))
        taken[line:line + 1] = [on[-1]]
        found.append((event, on[0], on[-1], line))
    return found


class _Days(_Lines):
    """Days to tap on, each in its own area."""

    tapped = pyqtSignal(object)     # The date

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pressed = None        # The day under a finger

    def squares(self) -> list[tuple[date, QRectF]]:
        """Each day and where it is."""
        raise NotImplementedError

    def _at(self, point) -> tuple[date, QRectF] | None:
        return next(((d, r) for d, r in self.squares() if r.contains(point)), None)

    def paintEvent(self, event):
        """The kept picture, and light on the day under a finger."""
        super().paintEvent(event)
        if self._pressed:
            QPainter(self).fillRect(self._pressed[1], alpha(MINT, 0.12))

    def mousePressEvent(self, event):
        event.accept()
        self._pressed = self._at(event.position())
        self.update()

    def mouseReleaseEvent(self, event):
        event.accept()
        pressed, self._pressed = self._pressed, None
        self.update()
        at = self._at(event.position())
        if at and pressed and at[0] == pressed[0]:
            self.tapped.emit(at[0])


@dataclass
class Row:
    """One event of today as it is painted."""

    event: dict
    lines: list[str]        # Of its title
    place: str
    size: int               # Of its title
    short: bool = False     # The time stands before the title instead of above it

    @property
    def line(self) -> int:
        """How high a line of the title is."""
        return round(px(self.size) * 1.28)

    @property
    def height(self) -> int:
        """Without the space under it."""
        return (0 if self.short else px(28)) + self.line * len(self.lines) + (px(26) if self.place else 0)


class _Written(_Days):
    """A day written out, as large as it fits."""

    GAP = 18            # Under an event
    SIZES = ((40, 3, True), (32, 2, True), (28, 1, True), (28, 1, False), (24, 1, False))     # Title, its lines, the place

    def _row(self, event: dict, size: int, lines: int, place: bool, short: bool = False) -> Row:
        font = text_font(px(size), QFont.Weight.DemiBold)
        room = self.width() - 22 - (px(84) if short else 0)
        return Row(event, fit_lines(font, event['title'], room, lines), event['place'] if place else "", size, short)

    def fit(self, events: list[dict], room: float) -> tuple[list[Row], int]:
        """A row for each, and how many don't fit. The more there are, the smaller."""
        rows = []
        for size, lines, place in self.SIZES:
            rows = [self._row(e, size, lines, place, size == self.SIZES[-1][0]) for e in events]
            if sum(row.height + self.GAP for row in rows) <= room + self.GAP:
                return rows, 0
        fit = max(0, int((room - px(30)) // (rows[0].height + self.GAP)))
        return rows[:fit], len(rows) - fit

    def _event_row(self, p, row: Row, colors: dict, y: float, when: str, soon: str, now: float):
        w, event = float(self.width()), row.event
        p.fillRect(QRectF(0, y + 3, 5, row.height - 5), QColor(colors.get(event['calendar'], MINT)))
        busy, left = when.startswith("Now"), 22
        p.setFont(text_font(px(22), QFont.Weight.DemiBold if busy else QFont.Weight.Normal))
        if row.short:
            clock = "Now" if busy else "All day" if when == "All day" else when[:5]
            draw_text(p, QRectF(left, y, px(82), row.height), clock, MINT if busy else MUTED)
            left += px(84)
        else:
            used = draw_text(p, QRectF(left, y, w - left, px(28)), soon, MINT, True) + 12 if soon else 0
            draw_text(p, QRectF(left, y, w - left - used, px(28)), when, MINT if busy else LIGHT)
            y += px(28)
        p.setFont(text_font(px(row.size), QFont.Weight.DemiBold))
        for line in row.lines:
            draw_text(p, QRectF(left, y, w - left, row.line), line, TEXT)
            y += row.line
        if row.place:
            p.setFont(text_font(px(20)))
            draw_text(p, QRectF(left, y, w - left, px(26)), row.place, MUTED)


class TodayFace(_Written):
    """Today: a bar with the hours, and what is still to come as large as it fits. With nothing left, what comes next."""

    BAR, UNDER_BAR = 112, 22        # Where the bar with hours is, and how high

    def squares(self):
        return [(date.today(), QRectF(self.rect()))]

    @property
    def top(self) -> int:
        """Where the events begin."""
        return self.BAR + (self.UNDER_BAR + px(28) + 26 if self.timed() else 8)

    def timed(self) -> list[dict]:
        """What stands on the bar, also when it is over."""
        return [e for e in on_day(self._calendar['events'], date.today()) if time_words(e, date.today()) != "all day"]

    def rows(self) -> tuple[list[Row], int]:
        """What is still to come, and how many don't fit. The more there is, the smaller."""
        now = time.time()
        events = [e for e in on_day(self._calendar['events'], date.today()) if e['end'] > now or e['start'] >= now]
        return self.fit(events, self.height() - self.top)

    def draw(self, p: QPainter):
        today, now, w = date.today(), time.time(), float(self.width())
        p.setFont(text_font(56, QFont.Weight.Bold))
        used = draw_text(p, QRectF(0, 0, w, 66), f"{today:%A} {today.day}", TEXT)
        p.setFont(text_font(px(24)))
        draw_text(p, QRectF(used + 18, 14, w - used - 18, 46), f"{today:%B}", LIGHT)
        colors, (rows, more), y = color_of(self._calendar['calendars']), self.rows(), float(self.top)
        if self.timed():
            self._hours(p, self.timed(), colors, now)
        if not rows:
            y = self._nothing(p, colors, y, now)
        first = next((row.event for row in rows if row.event['start'] > now), None)
        for row in rows:
            soon = f"in {fmt_duration(row.event['start'] - now + 59)}" if row.event is first and not row.short else ""
            self._event_row(p, row, colors, y, when_words(row.event, today, now), soon, now)
            y += row.height + self.GAP
        if more:
            p.setFont(text_font(px(22)))
            draw_text(p, QRectF(22, y, w - 22, px(28)), f"{more} more", MINT)

    def _nothing(self, p, colors: dict, y: float, now: float) -> float:
        """Nothing left today: what comes next, large."""
        read, found = any(c['at'] for c in self._calendar['calendars']), next_one(self._calendar['events'], now)
        p.setFont(text_font(px(24)))
        draw_text(p, QRectF(0, y, self.width(), px(34)), "Nothing more today" if read else "Reading your calendar…", LIGHT)
        if found:
            day, event = found
            words = when_words(event, day, now)
            when = f"{day_name(day, date.today(), True)}, {words[:1].lower() + words[1:]}"
            self._event_row(p, self._row(event, 40, 3, True), colors, y + px(34) + 20, when, "", now)
        return y

    def _hours(self, p, events: list[dict], colors: dict, now: float):
        """The day from left to right: what is on in its colour, and a line where it is now."""
        midnight, w, top, high = day_start(date.today()), float(self.width()), float(self.BAR), float(self.UNDER_BAR)
        spans = [(max(0.0, (e['start'] - midnight) / 3600), min(24.0, (e['end'] - midnight) / 3600), e) for e in events]
        here = (now - midnight) / 3600
        begin = int(min(8, here, *(a for a, _, _ in spans)))
        end = min(24, max(20, int(here) + 1, *(-int(-b // 1) for _, b, _ in spans)))

        def at(hour):
            return (hour - begin) / (end - begin) * w

        p.fillPath(cut_path(QRectF(0, top, w, high), 6), alpha(TEXT, 0.07))
        for a, b, event in spans:
            under = any(o is not event and o['start'] < event['end'] and event['start'] < o['end']
                        and events.index(o) < events.index(event) for o in events)        # Two at once share the height
            area = QRectF(at(a) + 1, top + (high / 2 if under else 0), max(5.0, at(b) - at(a) - 2), high / 2 if under else high)
            p.fillRect(area, alpha(colors.get(event['calendar'], MINT), 0.3 if event['end'] <= now else 0.85))
        p.setFont(text_font(px(20)))
        step = 2 if end - begin <= 14 else 3 if end - begin <= 18 else 4
        for hour in range(begin + -begin % step, end + 1, step):
            wide = p.fontMetrics().horizontalAdvance(str(hour))
            x = max(0.0, min(w - wide, at(hour) - wide / 2))
            draw_text(p, QRectF(x, top + high + 4, wide + 4, px(26)), str(hour), MUTED)
        p.fillRect(QRectF(at(here) - 1.5, top - 6, 3, high + 12), QColor(TEXT))


class _Weather(BoardRow):
    """The weather of today in two lines, beside the button at the foot."""

    def __init__(self):
        super().__init__(ruled=False)
        self.weather = {}
        self.setFixedHeight(TOUCH)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(16)
        self.icon, self.now, self.later = WeatherIcon(52), lbl("", "text", "paper", elided=True), lbl("", "note", elided=True)
        h.addWidget(self.icon)
        words = QVBoxLayout()
        words.setSpacing(0)
        for part in (self.now, self.later):
            words.addWidget(part)
        h.addLayout(words, 1)

    def fill(self, data: dict):
        """Nothing shows until there is a forecast."""
        weather = data.get('weather') or {}
        here = weather.get('current_weather')
        self.setVisible(bool(here))
        if here:
            self.weather = weather
            self.icon.set_icon(weather_icon(here.get('weathercode'), night=here.get('is_day') == 0))
            self.now.setText(f"{degrees(here.get('temperature') or 0)}  {weather_text(here.get('weathercode'))}")
            hour, chances = datetime.now().hour, (weather.get('hourly') or {}).get('precipitation_probability') or []
            self.later.setText(stale_note(data, 'weather') or rain_outlook(chances[hour:hour + 24], hour, here.get('weathercode')))


class DaysFace(_Days):
    """The coming days on which something begins, small, in two columns. Days without anything are left out, so this
    reaches further ahead. A day is as high as what is on it."""

    COLUMNS, BETWEEN, IN_COLUMN, MOST = 2, 40, 4, 3        # MOST: events in one day
    HEAD, FOOT = 44, 14

    def days(self) -> list[tuple[date, list[dict]]]:
        """What begins on each day after today."""
        found, today = {}, date.today()
        for event in sorted(self._calendar['events'], key=lambda e: (e['start'], not e['whole'])):
            day = date.fromtimestamp(event['start'])
            if day > today:
                found.setdefault(day, []).append(event)
        return [(day, sorted(events, key=lambda e: not e['whole'])) for day, events in found.items()]

    def _lines(self, events: list[dict], wide: float) -> list[tuple[dict, str, str]]:
        """Each line of a day: its event, the time and the words. A lone event may take two; a long one says until when."""
        font, out = text_font(px(20)), []
        for event in events[:self.MOST]:
            clock = "" if event['whole'] else f"{datetime.fromtimestamp(event['start']):%H:%M}"
            last = date.fromtimestamp(max(event['start'], event['end'] - 1))
            room = wide - 14 - (QFontMetricsF(font).horizontalAdvance("00:00") + 10 if clock else 0)
            out += [(event, "" if n else clock, line) for n, line in
                    enumerate(fit_lines(font, event['title'], room, 2 if len(events) == 1 else 1))]
            if is_bar(event) and last > date.fromtimestamp(event['start']):
                out.append((event, "", f"until {last:%a} {last.day} {last:%b}"))
        return out

    def tiles(self) -> list[tuple[date, QRectF, list, int]]:
        """Each day with its area, its lines and how many events are left out."""
        wide, head, high = (self.width() - self.BETWEEN) / self.COLUMNS, px(self.HEAD), px(28)
        columns, used = [[]], 0
        for day, events in self.days():
            lines = self._lines(events, wide)
            tall = head + len(lines) * high + self.FOOT
            if used + tall > self.height() or len(columns[-1]) == self.IN_COLUMN:
                if len(columns) == self.COLUMNS:
                    break
                columns.append([])
                used = 0
            columns[-1].append((day, tall, lines, len(events) - min(len(events), self.MOST)))
            used += tall
        out = []
        for n, column in enumerate(columns):        # What is left over goes between the days
            spare, y = min(30, (self.height() - sum(t for _, t, *_ in column)) / max(1, len(column))), 0.0
            for day, tall, lines, more in column:
                out.append((day, QRectF(n * (wide + self.BETWEEN), y, wide, tall), lines, more))
                y += tall + spare
        return out

    def squares(self):
        return [(day, r) for day, r, *_ in self.tiles()]

    def draw(self, p: QPainter):
        colors, today, high = color_of(self._calendar['calendars']), date.today(), px(28)
        tiles = self.tiles()
        if not tiles and any(c['at'] for c in self._calendar['calendars']):
            p.setFont(text_font(px(22)))
            draw_text(p, QRectF(0, 8, self.width(), high), "Nothing planned after today", MUTED)
        for day, r, lines, more in tiles:
            p.fillRect(QRectF(r.left(), r.top(), r.width(), 1), alpha(TEXT, 0.16))
            p.fillRect(QRectF(r.left(), r.top(), 36, 2), QColor(MINT))
            away = (day - today).days
            p.setFont(text_font(px(20)))
            side = f"+{more}" if more else f"in {away} days" if away > 6 else ""
            name = "Tomorrow" if away == 1 else f"{day:%A} {day.day}" if away < 7 else f"{day:%a} {day.day} {day:%b}"
            bold = text_font(px(22), QFont.Weight.DemiBold)
            wide = QFontMetricsF(bold).horizontalAdvance(name) + 12 + p.fontMetrics().horizontalAdvance(side)
            if wide > r.width() and not more:       # The date says enough
                side = ""
            used = draw_text(p, QRectF(r.left(), r.top() + 9, r.width(), high), side, MINT if more else MUTED, True) if side else 0
            p.setFont(bold)
            draw_text(p, QRectF(r.left(), r.top() + 9, r.width() - used - 8, high), name, TEXT)
            y, before = r.top() + px(self.HEAD), None
            p.setFont(text_font(px(20)))
            clock_wide = p.fontMetrics().horizontalAdvance("00:00") + 10
            for event, clock, words in lines:
                gap = 5 if event is not before else 0
                p.fillRect(QRectF(r.left(), y + gap, 4, high - gap), QColor(colors.get(event['calendar'], MINT)))
                left = r.left() + 14
                if clock:
                    draw_text(p, QRectF(left, y, clock_wide, high), clock, MUTED)
                left += 0 if event['whole'] else clock_wide
                note = event is before and words.startswith("until ") and is_bar(event)
                draw_text(p, QRectF(left, y, r.right() - left, high), words, MUTED if note else LIGHT)
                y, before = y + high, event


class MonthFace(_Days):
    """A month: a dot for each appointment, and a line under the days that something takes whole."""

    HEAD, DOTS, LINES, STEP = 34, 46, 62, 10        # Where a week has its dots and lines, and from one line to the next
    MOST = 5                                        # Dots

    def __init__(self, parent=None):
        super().__init__(parent)
        self.chosen = date.today()

    @property
    def month(self) -> date:
        """The first day of the month that shows."""
        return month_after(self.chosen, 0)

    def choose(self, day: date):
        """Mark this day and show its month."""
        if day != self.chosen:
            self.chosen = day
            self.redraw()

    def squares(self):
        days, wide = weeks_of(self.month), self.width() / 7
        high = (self.height() - self.HEAD) / (len(days) // 7)
        return [(d, QRectF(i % 7 * wide, self.HEAD + i // 7 * high, wide, high)) for i, d in enumerate(days)]

    def draw(self, p: QPainter):
        squares, today, now = self.squares(), date.today(), time.time()
        colors = color_of(self._calendar['calendars'])
        begin, end = day_start(squares[0][0]), day_start(squares[-1][0] + timedelta(days=1))
        near = [e for e in self._calendar['events'] if e['start'] < end and e['end'] >= begin]
        p.setFont(text_font(px(20)))
        for day, r in squares[:7]:
            draw_text(p, QRectF(r.left() + 12, 0, r.width() - 12, 28), f"{day:%a}", MUTED)
        for day, r in squares:
            self._day(p, day, r, today, [e for e in on_day(near, day) if not is_bar(e)], colors, now)
        for i in range(0, len(squares), 7):
            week = squares[i:i + 7]
            for event, a, b, line in bars_of(near, [d for d, _ in week]):
                y = week[0][1].top() + self.LINES + line * self.STEP
                if y + 6 > week[0][1].bottom() - 4:
                    continue
                left = week[a][1].left() + (0 if event['start'] < day_start(week[a][0]) else 12)
                right = week[b][1].right() - (0 if event['end'] > day_start(week[b][0] + timedelta(days=1)) else 8)
                outside = all(d.month != self.month.month for d, _ in week[a:b + 1])
                p.fillRect(QRectF(left, y, right - left, 5), self._ink(event, colors, now, outside))

    @staticmethod
    def _ink(event: dict, colors: dict, now: float, faint: bool) -> QColor:
        """What is over, or belongs to another month, is dimmer."""
        return alpha(colors.get(event['calendar'], MINT), 0.4 if faint or event['end'] <= now else 1)

    def _day(self, p, day: date, r: QRectF, today: date, events: list[dict], colors: dict, now: float):
        inside = day.month == self.month.month
        if day == self.chosen:
            p.setPen(QPen(QColor(MINT), 1.5))
            p.setBrush(alpha(MINT, 0.12))
            p.drawPath(cut_path(r.adjusted(2, 3, -2, -3), 10))
        p.setPen(Qt.PenStyle.NoPen)
        p.fillRect(QRectF(r.left() + 12, r.top(), r.width() - 20, 1), alpha(TEXT, 0.1))
        p.setFont(text_font(px(24), QFont.Weight.Bold if day == today else QFont.Weight.Medium))
        color = MINT if day == today else alpha(TEXT, 0.35) if not inside else MUTED if day < today else TEXT
        draw_text(p, QRectF(r.left() + 12, r.top() + 8, r.width() - 14, 32), str(day.day), color)
        for i, event in enumerate(events[:self.MOST]):
            p.setBrush(self._ink(event, colors, now, not inside))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QRectF(r.left() + 13 + i * 15, r.top() + self.DOTS, 9, 9))


class ChosenFace(_Written):
    """The day someone chose in the month, written out."""

    TOP = 104

    def __init__(self, parent=None):
        super().__init__(parent)
        self.day = date.today()

    def show_day(self, day: date):
        """Another day."""
        if day != self.day:
            self.day = day
            self.redraw()

    def squares(self):
        return [(self.day, QRectF(self.rect()))]

    def rows(self) -> tuple[list[Row], int]:
        """Everything of the day, also what is over."""
        return self.fit(on_day(self._calendar['events'], self.day), self.height() - self.TOP)

    def draw(self, p: QPainter):
        w, now, today = float(self.width()), time.time(), date.today()
        p.setFont(text_font(40, QFont.Weight.Bold))
        draw_text(p, QRectF(0, 0, w, 50), f"{self.day:%A} {self.day.day}", TEXT)
        p.setFont(text_font(px(22)))
        draw_text(p, QRectF(0, 50, w, 32), away_words(self.day, today), MINT if self.day == today else MUTED)
        (rows, more), y, colors = self.rows(), float(self.TOP), color_of(self._calendar['calendars'])
        if not rows:
            p.setFont(text_font(px(24)))
            draw_text(p, QRectF(0, y, w, px(34)), "Nothing planned", LIGHT)
        for row in rows:
            self._event_row(p, row, colors, y, when_words(row.event, self.day, now), "", now)
            y += row.height + self.GAP
        if more:
            p.setFont(text_font(px(22)))
            draw_text(p, QRectF(22, y, w - 22, px(28)), f"{more} more", MINT)


class Legend(_Lines):
    """Which colour is which calendar, or what is wrong with one."""

    def draw(self, p: QPainter):
        calendars, x, high = self._calendar['calendars'], 0.0, float(self.height())
        wrong = next((c for c in calendars if c['why']), None)
        p.setFont(text_font(px(20)))
        if wrong:
            draw_text(p, QRectF(0, 0, self.width(), high), f"{wrong['name']}: {wrong['why']}", WARN)
            return
        for c in calendars:
            if x < self.width() - 60:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(COLORS.get(c['color'], MINT)))
                p.drawEllipse(QRectF(x, high / 2 - 5, 10, 10))
                x += 18 + draw_text(p, QRectF(x + 18, 0, self.width() - x - 18, high), c['name'], MUTED) + 24


class CalendarPage(QWidget):
    """Today with the days after it, or a month."""

    day_requested = pyqtSignal(object)      # A date
    calendars_requested = pyqtSignal()      # Someone wants to add a calendar
    weather_requested = pyqtSignal(dict)    # The forecast

    def __init__(self, parent=None):
        super().__init__(parent)
        self.by = 0                 # Months from this one
        self.whole = False          # Whether the month shows
        self._events: list[dict] = []
        self._today = date.today()
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        self.upcoming, self.month, self.empty = self._upcoming(), self._month(), self._empty()
        for part in (self.upcoming, self.month, self.empty):
            root.addWidget(part)
        self.faces = (self.today, self.days, self.legend, self.face, self.chosen)
        for face in (self.today, self.days, self.chosen):
            face.tapped.connect(self.day_requested)
        self.face.tapped.connect(self.choose)
        self._there = False
        self.show_whole(False)

    def _upcoming(self) -> QWidget:
        box = QWidget()
        h = QHBoxLayout(box)
        h.setContentsMargins(SIDE, 18, SIDE, 20)
        h.setSpacing(56)
        left = QVBoxLayout()
        left.setSpacing(10)
        self.today, self.days = TodayFace(), DaysFace()
        left.addWidget(self.today, 1)
        foot = QHBoxLayout()
        foot.setSpacing(20)
        self.open_month = button("Month")
        self.open_month.setFixedWidth(150)
        self.open_month.clicked.connect(lambda: self.show_whole(True))
        self.problem = lbl("", "note", elided=True)      # A calendar that can't be read
        self.problem.setStyleSheet(f"color: {WARN};")
        self.weather = _Weather()
        self.weather.clicked.connect(lambda: self.weather_requested.emit(self.weather.weather))
        foot.addWidget(self.open_month)
        foot.addWidget(self.weather, 1)
        foot.addWidget(self.problem, 1)
        left.addLayout(foot)
        h.addLayout(left, 1)
        right = QVBoxLayout()
        right.setSpacing(10)
        right.addWidget(lbl("Upcoming", "title"))
        right.addWidget(self.days, 1)
        h.addLayout(right, 1)
        return box

    def _month(self) -> QWidget:
        box = QWidget()
        v = QVBoxLayout(box)
        v.setContentsMargins(SIDE, 6, SIDE, 14)
        v.setSpacing(6)
        h = QHBoxLayout()
        h.setSpacing(12)
        self.name, self.legend = lbl("", "story"), Legend()
        h.addWidget(self.name)
        h.addSpacing(20)
        h.addWidget(self.legend, 1)
        self.close_month = button("Upcoming")
        self.close_month.clicked.connect(lambda: self.show_whole(False))
        self.back, self.on = SignButton('left', "Month before", TOUCH), SignButton('right', "Next month", TOUCH)
        self.back.clicked.connect(lambda: self.turn(-1))
        self.on.clicked.connect(lambda: self.turn(1))
        for b in (self.close_month, self.back, self.on):
            h.addWidget(b)
        v.addLayout(h)
        self.face, self.chosen = MonthFace(), ChosenFace()
        under = QHBoxLayout()
        under.setContentsMargins(0, 10, 0, 0)
        under.setSpacing(48)
        under.addWidget(self.face, 8)
        under.addWidget(self.chosen, 5)
        v.addLayout(under, 1)
        return box

    def _empty(self) -> QWidget:
        box = QWidget()
        v = QVBoxLayout(box)
        v.setContentsMargins(SIDE, 0, SIDE, 60)
        v.setSpacing(0)
        v.addStretch()
        hint = EmptyState("No calendar yet", "Easiest on your phone: tap Calendar there and paste the private link.")
        hint.setFixedHeight(200)
        v.addWidget(hint)
        self.add = button("Add it here", 'signal')
        self.add.setFixedWidth(260)
        self.add.clicked.connect(self.calendars_requested)
        v.addWidget(self.add, 0, Qt.AlignmentFlag.AlignHCenter)
        v.addStretch()
        return box

    def show_whole(self, whole: bool):
        """The month, with today chosen, or today with what is coming."""
        self.whole, self.by = whole, 0
        self._choose(date.today())
        self._show()

    def turn(self, by: int):
        """Months further, or back, as far as the calendars are read. Also from today, for a phone."""
        self.whole, self.by = True, max(-MONTHS_BACK, min(MONTHS_AHEAD, self.by + by))
        month = month_after(date.today(), self.by)
        days = [d for d in weeks_of(month) if d.month == month.month]
        found = next((d for d in days if on_day(self._events, d)), month)        # The first with something to read
        self._choose(found if self.by else date.today())
        self._show()

    def choose(self, day: date):
        """Someone tapped this day in the month. One of the month before or after takes its month along."""
        by = (day.year - date.today().year) * 12 + day.month - date.today().month
        if -MONTHS_BACK <= by <= MONTHS_AHEAD:
            self.by = by
            self._choose(day)
            self._show()

    def _choose(self, day: date):
        self.face.choose(day)
        self.chosen.show_day(day)

    def _show(self):
        self.name.setText(f"{month_after(date.today(), self.by):%B %Y}")
        self.back.setEnabled(self.by > -MONTHS_BACK)
        self.on.setEnabled(self.by < MONTHS_AHEAD)
        self.empty.setVisible(not self._there)
        self.upcoming.setVisible(self._there and not self.whole)
        self.month.setVisible(self._there and self.whole)

    def hideEvent(self, event):
        """Next time it shows today again."""
        super().hideEvent(event)
        self.show_whole(False)

    def update_data(self, data: dict):
        """Show a DataWorker snapshot."""
        calendar = data.get('calendar') or {'calendars': [], 'events': []}
        self._there = bool(calendar['calendars'])
        self._events = calendar['events']
        if self._today != date.today():         # Past midnight: another day, and maybe another month
            self._today = date.today()
            self.show_whole(self.whole)
        self._show()
        wrong = next((c for c in calendar['calendars'] if c['why']), None)
        self.problem.setText(f"{wrong['name']}: {wrong['why']}" if wrong else "")
        self.problem.setVisible(bool(wrong))
        self.weather.fill({} if wrong else data)        # Trouble takes its place
        for face in self.faces:
            face.show_calendar(calendar)
