"""
How the calendar looks: a list of what is coming, and days side by side on its sheet.
"""

import time
from datetime import date

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QPainter
from PyQt6.QtWidgets import QSizePolicy, QVBoxLayout

from calendars import COLORS, coming, day_name, on_day, time_words
from theme import DIM, LIGHT, MINT, TEXT, px

from .draw import alpha, draw_text, text_font
from .kit import BoardRow, Drawing
from .news import fit_lines


def color_of(calendars: list[dict]) -> dict[str, str]:
    """The colour of each calendar, by its id."""
    return {c['id']: COLORS.get(c['color'], MINT) for c in calendars}


class _Lines(Drawing):
    """Painted lines with a time, the colour of the calendar and a title."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._calendar = {'calendars': [], 'events': []}
        self._shown = None
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def show_calendar(self, calendar: dict):
        """What CalendarBook has: its calendars and the events of all of them."""
        # The day and the minute count too: what is over goes
        shown = calendar.get('calendars'), calendar.get('events'), int(time.time() // 60)
        if shown != self._shown:
            self._shown, self._calendar = shown, calendar
            self.redraw()

    def _event(self, p, event: dict, day: date, colors: dict, y: float, high: float, place: bool = False,
               lines: int = 1) -> int:
        """One event at y, its title on at most so many lines; how many it took. place adds where it is, and says "until" in full."""
        w = float(self.width())
        p.setFont(text_font(px(20)))
        clock = p.fontMetrics().horizontalAdvance("until 00:00" if place else "all day") + 10
        draw_text(p, QRectF(0, y, clock, high), time_words(event, day).replace("until ", "until " if place else "– "), LIGHT)
        left = clock + 18
        used = 0.0
        if place and event['place']:
            used = draw_text(p, QRectF(left + (w - left) * 0.62, y, (w - left) * 0.38, high), event['place'], alpha(TEXT, 0.62), True) + 16
        font = text_font(px(22))
        p.setFont(font)
        titles = fit_lines(font, event['title'], w - left - used, lines) or [""]
        step = high - 6         # Lines of one title stand closer
        p.fillRect(QRectF(clock + 2, y + 6, 4, high - 12 + step * (len(titles) - 1)), QColor(colors.get(event['calendar'], MINT)))
        for i, title in enumerate(titles):
            draw_text(p, QRectF(left, y + i * step, w - left - used, high), title, TEXT)
        return len(titles)


class AgendaFace(_Lines):
    """What is coming, under the names of the days, as far as there is room."""

    def rows(self) -> list[tuple[date, dict | None]]:
        """A day without an event is a heading. A heading never stands alone at the foot."""
        room, out, last = self.height(), [], None
        for day, event in coming(self._calendar['events'], time.time()):
            needed = px(34) + (px(40) if day != last else 0)
            if room < needed:
                break
            out += [(day, None)] * (day != last) + [(day, event)]
            room, last = room - needed, day
        return out

    def message(self) -> str:
        """What to say instead of a list; "" when there is one."""
        if not self._calendar['calendars']:
            return "Tap to add a calendar"
        if self._calendar['events'] and self.rows():
            return ""
        wrong = next((c for c in self._calendar['calendars'] if c['why']), None)
        if wrong:
            return f"{wrong['name']}: {wrong['why']}"
        return "Nothing planned in the coming weeks" if all(c['at'] for c in self._calendar['calendars']) else "Reading the calendar…"

    def draw(self, p: QPainter):
        if self.message():
            p.setFont(text_font(px(24)))
            p.setPen(QColor(LIGHT))
            p.drawText(QRectF(self.rect()), Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap, self.message())
            return
        today, y, colors = date.today(), 0.0, color_of(self._calendar['calendars'])
        for day, event in self.rows():
            if event is None:
                p.setFont(text_font(px(22), QFont.Weight.DemiBold))
                draw_text(p, QRectF(0, y, self.width(), px(38)), day_name(day, today, self.width() > 420), MINT if day == today else TEXT)
                y += px(40)
            else:
                self._event(p, event, day, colors, y, px(34), self.width() > 560)
                y += px(34)


class _DayLines(_Lines):
    """The events of one day, and how many more there are."""

    def __init__(self, day: date):
        super().__init__()
        self.day = day

    def draw(self, p: QPainter):
        today, colors, events = date.today(), color_of(self._calendar['calendars']), on_day(self._calendar['events'], self.day)
        p.setFont(text_font(px(22), QFont.Weight.DemiBold))
        draw_text(p, QRectF(0, 0, self.width(), px(36)), day_name(self.day, today), MINT if self.day == today else TEXT)
        p.fillRect(QRectF(0, px(38), self.width(), 1), alpha(TEXT, 0.2))
        y, high = px(44), px(34)
        room = int((self.height() - y) // high)
        fit = events if len(events) <= room else events[:max(0, room - 1)]
        if not events and self._calendar['calendars']:
            p.setFont(text_font(px(20)))
            draw_text(p, QRectF(0, y, self.width(), high), "Nothing planned", DIM)
        spare = (self.height() - y) - len(fit) * high       # A long title may use it
        for event in fit:
            used = self._event(p, event, self.day, colors, y, high, lines=1 + min(2, max(0, int(spare // (high - 6)))))
            y += high + (used - 1) * (high - 6)
            spare -= (used - 1) * (high - 6)
        if len(fit) < len(events):
            p.setFont(text_font(px(20)))
            draw_text(p, QRectF(0, y, self.width(), high), f"{len(events) - len(fit)} more", MINT)


class DayCell(BoardRow):
    """One day; a tap opens it."""

    def __init__(self, day: date):
        super().__init__(ruled=False)
        self.day = day
        self.lines = _DayLines(day)
        self.lines.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(self.lines)
