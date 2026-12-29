"""
The sheets behind the calendar: days side by side, one day in full, and which calendars there are.
"""

from datetime import date, datetime, timedelta

from PyQt6.QtCore import QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QGridLayout, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from calendars import COLORS, DAYS, LONGEST_LINK, LONGEST_NAME, MOST, day_name, on_day, time_words
from pagebook import Refused
from theme import FAULT_TEXT, TOUCH
from ui.base import TouchDialog
from ui.board.agenda import DayCell, color_of
from ui.board.controls import SignButton
from ui.board.draw import Switch
from ui.board.kit import button, fmt_ago, lbl
from ui.utils import clear_layout

from .confirm import ask
from .parts import adder


class _Mark(QWidget):
    """The colour of a calendar."""

    def __init__(self, color: str):
        super().__init__()
        self._color = QColor(color)
        self.setFixedWidth(5)

    def paintEvent(self, event):
        QPainter(self).fillRect(self.rect().adjusted(0, 4, 0, -4), self._color)


class CalendarDialog(TouchDialog):
    """Eight days at a time, as far as the events go. calendar: the 'calendar' part of a snapshot."""

    edit_wanted = pyqtSignal()      # Someone wants to add or change calendars
    ACROSS, DOWN = 4, 2

    def __init__(self, calendar: dict, parent=None):
        super().__init__(parent, *self.FULL, title="Calendar", area="Agenda")
        self._calendar, self._from = calendar, 0        # _from: days from today to the first cell
        self.back = self.add_header_widget(SignButton('left', "Earlier", TOUCH))
        self.on = self.add_header_widget(SignButton('right', "Later", TOUCH))
        self.back.clicked.connect(lambda: self._turn(-1))
        self.on.clicked.connect(lambda: self._turn(1))
        self.add_header_button("Calendars", self.edit_wanted.emit)
        page = QWidget()
        self._grid = QGridLayout(page)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(30)
        self._grid.setVerticalSpacing(16)
        self.replace_body(page)
        self.cells: list[DayCell] = []
        self._lay_out()

    def _turn(self, by: int):
        size = self.ACROSS * self.DOWN
        self._from = max(0, min(DAYS - size, self._from + by * size))
        self._lay_out()

    def _lay_out(self):
        clear_layout(self._grid)
        self.cells, self._first = [], date.today()
        for i in range(self.ACROSS * self.DOWN):
            cell = DayCell(self._first + timedelta(days=self._from + i))
            cell.lines.show_calendar(self._calendar)
            cell.clicked.connect(lambda d=cell.day: DayDialog(self._calendar, d, self.host).exec())
            self._grid.addWidget(cell, i // self.ACROSS, i % self.ACROSS)
            self.cells.append(cell)
        for i in range(self.ACROSS):
            self._grid.setColumnStretch(i, 1)
        for i in range(self.DOWN):
            self._grid.setRowStretch(i, 1)
        self.back.setEnabled(self._from > 0)
        self.on.setEnabled(self._from + len(self.cells) < DAYS)

    def fill(self, data: dict):
        """New figures came in; after midnight the days move up."""
        self._calendar = data.get('calendar') or self._calendar
        if date.today() != self._first:
            self._lay_out()
            return
        for cell in self.cells:
            cell.lines.show_calendar(self._calendar)


class DayDialog(TouchDialog):
    """Everything of one day, with places and whole titles."""

    def __init__(self, calendar: dict, day: date, parent=None):
        events = on_day(calendar.get('events') or [], day)
        super().__init__(parent, 1000, 620 if len(events) > 5 else None, title=day_name(day, date.today(), True), area="Agenda")
        colors = color_of(calendar.get('calendars') or [])
        names = {c['id']: c['name'] for c in calendar.get('calendars') or []}
        for event in events:
            self.body_layout.addWidget(self._row(event, day, colors, names))
        if not events:
            self.body_layout.addWidget(lbl("Nothing planned", "text"))
        self.body_layout.addStretch()

    @staticmethod
    def _row(event, day, colors, names) -> QWidget:
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(16)
        end = datetime.fromtimestamp(event['end'])
        when = time_words(event, day)
        if not event['whole'] and end.date() == day and not when.startswith("until") and event['end'] > event['start']:
            when += f" – {end:%H:%M}"
        clock = lbl(when, "text")
        clock.setFixedWidth(196)       # Also for Large text
        h.addWidget(clock, 0, Qt.AlignmentFlag.AlignTop)
        h.addWidget(_Mark(colors.get(event['calendar'], COLORS['mint'])))
        words = QVBoxLayout()
        words.setSpacing(0)
        title = lbl(event['title'], "text", "paper")
        title.setWordWrap(True)
        words.addWidget(title)
        words.addWidget(lbl(", ".join(filter(None, (event['place'], names.get(event['calendar'])))), "note", elided=True))
        h.addLayout(words, 1)
        return row


class _ColorButton(QPushButton):
    """Shows the colour of a calendar; a tap gives it the next one."""

    def __init__(self, color: str, name: str):
        super().__init__()
        self.color = color
        self.setAccessibleName(name)
        self.setFixedSize(TOUCH, TOUCH)

    def paintEvent(self, event):
        p = QPainter(self)
        edge = 16 if self.isDown() else 20
        p.fillRect(QRectF(self.rect()).adjusted(edge, edge, -edge, -edge), QColor(COLORS.get(self.color, COLORS['mint'])))


class CalendarsDialog(TouchDialog):
    """Add calendars, colour them, take them away, and choose which agents may read them."""

    private = True      # Someone may be putting in a secret link: the assistant stays closed over it
    LEAST = 420

    def __init__(self, book, agents: list[dict], data: dict, parent=None):
        super().__init__(parent, self.WIDEST, title="Calendars", area="Agenda")
        self._book = book
        self._states = {}                       # Calendar id: the label under its name
        self._known: dict[str, dict] = {}       # Calendar id: when it was read and what went wrong
        box = QWidget()
        self._grid = QGridLayout(box)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(40)
        self._grid.setVerticalSpacing(4)
        self._grid.setColumnStretch(0, 1)
        self._grid.setColumnStretch(1, 1)
        self.body_layout.addWidget(box)
        self.body_layout.addStretch()
        self.switches = {}
        if agents:
            row = QHBoxLayout()
            row.setSpacing(10)
            row.addWidget(lbl("May read your calendar:", "text"))
            for agent in agents:
                row.addSpacing(18)
                switch = self.switches[agent['id']] = Switch(f"{agent['name']} may read your calendar")
                switch.setChecked(book.may_read(agent['id']))
                switch.toggled.connect(lambda on, a=agent['id']: self._try(lambda: book.allow(a, on)))
                row.addWidget(lbl(agent['name'], "text", "paper"))
                row.addWidget(switch)
            row.addStretch()
            self.body_layout.addLayout(row)
        self.problem = lbl("", "note", elided=True)
        self.body_layout.addWidget(self.problem)
        row, self.name, self.address, self.add = adder("Private iCal link", LONGEST_NAME, lambda: self._say(""), self._add)
        self.address.setMaxLength(LONGEST_LINK)
        self.body_layout.addLayout(row)
        self._lay_out()
        self.fill(data)

    def _say(self, problem: str):
        """What is wrong, or with nothing wrong how to go about it."""
        self.problem.setStyleSheet(f"color: {FAULT_TEXT};" if problem else "")
        self.problem.setText(problem or "Easier on your phone: tap the calendar there and paste the link. "
                             "The link stays on this machine.")

    def _try(self, change) -> bool:
        """Do it, or say why it was refused."""
        try:
            change()
        except Refused as e:
            self._say(str(e))
            return False
        return True

    def _lay_out(self):
        clear_layout(self._grid)
        self._states = {}
        calendars = self._book.all()
        for i, calendar in enumerate(calendars):
            self._grid.addWidget(self._row(calendar), i // 2, i % 2)
        if not calendars:
            hint = lbl("Add a calendar with its private link. In Google Calendar: Settings, your calendar, “Secret address in iCal "
                       "format”. In Outlook on the web: Settings, Shared calendars, Publish a calendar, and copy the ICS link.", "text")
            hint.setWordWrap(True)
            self._grid.addWidget(hint, 0, 0, 1, 2)
        self.add.setEnabled(len(calendars) < MOST)
        self._say("")
        self.refit()

    def _row(self, calendar: dict) -> QWidget:
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(10)
        paint = _ColorButton(calendar['color'], f"Another colour for {calendar['name']}")
        paint.clicked.connect(lambda: self._paint(calendar))
        h.addWidget(paint)
        state = self._states[calendar['id']] = lbl("", "note", elided=True)
        words = QVBoxLayout()
        words.setSpacing(0)
        words.addWidget(lbl(calendar['name'], "text", "paper", elided=True))
        words.addWidget(state)
        h.addLayout(words, 1)
        gone = button("Remove")
        gone.setAccessibleName(f"Remove {calendar['name']}")
        gone.clicked.connect(lambda: self._remove(calendar))
        h.addWidget(gone)
        return row

    def _renew(self):
        """The list after a change here, with what is known about each until new figures come in."""
        self._lay_out()
        self._show_states()

    def fill(self, data: dict):
        """New figures came in."""
        calendar = data.get('calendar') or {}
        if {c['id'] for c in self._book.all()} != set(self._states):      # A phone changed something
            self._lay_out()
        self._known = {c['id']: c for c in calendar.get('calendars') or []}
        self._show_states()

    def _show_states(self):
        for key, state in self._states.items():
            known = self._known.get(key) or {'why': "", 'at': 0}
            read = f"Read {fmt_ago(known['at'])}" if known['at'] else "Reading…"
            state.setText(known['why'][:1].upper() + known['why'][1:] if known['why'] else read)
            state.setStyleSheet(f"color: {FAULT_TEXT};" if known['why'] else "")

    def _add(self):
        if self._try(lambda: self._book.add(self.name.text(), self.address.text())):
            self.name.clear()
            self.address.clear()
            self._renew()

    def _paint(self, calendar: dict):
        names = list(COLORS)
        color = names[(names.index(calendar['color']) + 1) % len(names)] if calendar['color'] in names else names[0]
        if self._try(lambda: self._book.paint(calendar['id'], color)):
            self._renew()

    def _remove(self, calendar: dict):
        if ask(f"Remove {calendar['name']}?", "Its events go from the dashboard. The calendar itself stays as it is.", "Remove",
               self.host) and self._try(lambda: self._book.remove(calendar['id'])):
            self._renew()
