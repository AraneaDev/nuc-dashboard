"""
The sheets for reminders: the list, a new one, and how much later.
"""

import time
from collections.abc import Callable
from datetime import date, datetime, timedelta
from datetime import time as clock

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QButtonGroup, QGridLayout, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from calendars import day_name
from moments import EVERY, when_words
from pagebook import Refused
from reminders import LONGEST_TEXT
from theme import FAULT_TEXT, TOUCH
from ui.base import TouchDialog
from ui.board.controls import SignButton
from ui.board.draw import EmptyState
from ui.board.kit import Dot, button, chip, lbl
from ui.utils import clear_layout
from wording import fmt_ago

from .parts import Stepper, field

SHOWN = 12          # What fits in two columns


def evening_of(now: float) -> datetime:
    """This evening at eight, or tomorrow's once it is that late."""
    here = datetime.fromtimestamp(now)
    tonight = here.replace(hour=20, minute=0, second=0, microsecond=0)
    return tonight if here < tonight else tonight + timedelta(days=1)


def morning_after(now: float) -> datetime:
    """Tomorrow at nine."""
    return (datetime.fromtimestamp(now) + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)


class LaterDialog(TouchDialog):
    """choose() gives a number of seconds as text, or None."""

    def __init__(self, text: str, parent=None, now: Callable[[], float] = time.time):
        super().__init__(parent, 900, title=text, area="Later")
        evening, morning = evening_of(now()), morning_after(now())
        grid = QGridLayout()
        grid.setSpacing(14)
        name = "This evening" if evening.date() == date.fromtimestamp(now()) else "Tomorrow evening"
        for i, (words, seconds) in enumerate((
            ("10 minutes", 600), ("30 minutes", 1800), ("1 hour", 3600), ("3 hours", 10800),
            (name, evening.timestamp() - now()), ("Tomorrow morning", morning.timestamp() - now()),
        )):
            b = button(words, height=84)
            b.clicked.connect(lambda _on=False, s=seconds: self.pick(str(max(60, round(s)))))
            grid.addWidget(b, i // 3, i % 3)
        self.body_layout.addLayout(grid)


class _DayPicker(QWidget):
    """A day between minus and plus, by its name."""

    def __init__(self, first: date):
        super().__init__()
        self._first, self.day = first, first
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(8)
        self._less, self._more = SignButton('minus', "Day before", TOUCH, held=True), SignButton('plus', "Day after", TOUCH, held=True)
        self._name = lbl("", "title")
        self._name.setMinimumWidth(170)
        self._name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        for w, stretch in ((self._less, 0), (self._name, 1), (self._more, 0)):
            h.addWidget(w, stretch)
        self._less.clicked.connect(lambda: self.show_day(self.day - timedelta(days=1)))
        self._more.clicked.connect(lambda: self.show_day(self.day + timedelta(days=1)))
        self.show_day(first)

    def show_day(self, day: date):
        """Not before today."""
        self.day = max(day, self._first)
        self._name.setText(day_name(self.day, date.today()))
        self._less.setEnabled(self.day > self._first)


class ReminderDialog(TouchDialog):
    """What, when and how often. Saving a time that is over isn't possible."""

    def __init__(self, reminders, parent=None, text: str = ""):
        super().__init__(parent, self.WIDEST, title="New reminder", area="Desk")
        self._reminders = reminders
        self.text = QLineEdit(text)
        self.text.setMaxLength(LONGEST_TEXT)
        self.text.setFixedHeight(TOUCH)
        self.text.setPlaceholderText("What should I remind you of?")
        self.body_layout.addWidget(self.text)
        soon = QHBoxLayout()
        soon.setSpacing(12)
        self.soon = {}
        now = time.time()
        evening = evening_of(now)
        for words, when in (("In 10 min", lambda: datetime.now() + timedelta(minutes=10)),
                            ("In 30 min", lambda: datetime.now() + timedelta(minutes=30)),
                            ("In 1 hour", lambda: datetime.now() + timedelta(hours=1)),
                            ("This evening" if evening.date() == date.today() else "Tomorrow evening", lambda: evening_of(time.time())),
                            ("Tomorrow morning", lambda: morning_after(time.time()))):
            b = self.soon[words] = button(words)
            b.clicked.connect(lambda _on=False, w=when: self.show_when(w()))
            soon.addWidget(b, 1)
        self.body_layout.addLayout(soon)
        row = QHBoxLayout()
        row.setSpacing(36)
        self.day = _DayPicker(date.today())
        hour, minute = Stepper(0, 23, 1, digits=True), Stepper(0, 59, 5, digits=True)
        self.hour, self.minute = hour.spin, minute.spin
        for spin in (self.hour, self.minute):
            spin.setWrapping(True)
        row.addWidget(field("Day", self.day), 5)
        row.addWidget(field("Hour", hour), 4)
        row.addWidget(field("Minute", minute), 4)
        self.body_layout.addLayout(row)
        often = QHBoxLayout()
        often.setSpacing(12)
        self.often = QButtonGroup(self)
        self._every = ['', *EVERY]
        for i, words in enumerate(("Once", *(w.capitalize() for w in EVERY.values()))):
            c = chip(words)
            c.setChecked(i == 0)
            self.often.addButton(c, i)
            often.addWidget(c, 1)
        self.body_layout.addLayout(often)
        self.problem = lbl("", "note", elided=True)
        self.body_layout.addWidget(self.problem)
        self.save_button = self.add_header_button("Save", self._save, 'signal')
        self.text.textChanged.connect(self._look)
        self.hour.valueChanged.connect(self._look)
        self.minute.valueChanged.connect(self._look)
        self.often.idClicked.connect(self._look)
        for b in (self.day._less, self.day._more):
            b.clicked.connect(self._look)
        ahead = datetime.now() + timedelta(hours=1)
        self.show_when(ahead + timedelta(minutes=-ahead.minute % 5))       # The buttons go by five

    def show_when(self, when: datetime):
        """Put this time on the steppers."""
        self.day.show_day(when.date())
        self.hour.setValue(when.hour)
        self.minute.setValue(when.minute)
        self._look()

    @property
    def _at(self) -> float:
        return datetime.combine(self.day.day, clock(self.hour.value(), self.minute.value())).timestamp()

    def _look(self, *_):
        now, at, every = time.time(), self._at, self._every[self.often.checkedId()]
        over = at <= now
        self.problem.setStyleSheet(f"color: {FAULT_TEXT};" if over else "")
        words = when_words(at, now, every).replace("Tomorrow", "tomorrow", 1)
        self.problem.setText("That time is already over" if over else f"Comes up {'at ' if words[:1].isdigit() else ''}{words}")
        self.save_button.setEnabled(bool(self.text.text().strip()) and not over)

    def _save(self):
        try:
            self._reminders.add(self.text.text(), self._at, self._every[self.often.checkedId()])
        except Refused as e:
            self.problem.setStyleSheet(f"color: {FAULT_TEXT};")
            self.problem.setText(str(e))
            return
        self.accept()


class RemindersDialog(TouchDialog):
    """All of them, the first one first."""

    LEAST = 360

    def __init__(self, reminders, parent=None):
        super().__init__(parent, self.WIDEST, title="Reminders", area="Desk")
        self._reminders = reminders
        self.add_header_button("New reminder", lambda: ReminderDialog(reminders, self.host).exec(), 'signal')
        self._list = QWidget()
        self._grid = QGridLayout(self._list)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(44)
        self._grid.setVerticalSpacing(6)
        for column in (0, 1):
            self._grid.setColumnStretch(column, 1)
        self.body_layout.addWidget(self._list)
        self.empty = EmptyState("Nothing to remember", "Add one here, on the phone, or just ask the assistant.")
        self.body_layout.addWidget(self.empty, 1)
        self.body_layout.addStretch()
        reminders.changed.connect(self.fill)
        self.finished.connect(lambda: reminders.changed.disconnect(self.fill))
        self.fill()

    def fill(self):
        """After every change."""
        clear_layout(self._grid)
        found = self._reminders.all()
        self.empty.setVisible(not found)
        self._list.setVisible(bool(found))
        deep = max(SHOWN // 2, -(-len(found) // 2))
        for i, r in enumerate(found):
            if len(found) <= deep:
                self._grid.addWidget(self._row(r), i, 0, 1, 2)      # One wide column
            else:
                self._grid.addWidget(self._row(r), i % deep, i // deep)
        self.refit()

    def _row(self, r: dict) -> QWidget:
        row, now = QWidget(), time.time()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 2, 0, 2)
        h.setSpacing(14)
        dot = Dot(12)
        dot.set_tone('warn' if r['due'] else 'rise')
        h.addWidget(dot)
        words = QVBoxLayout()
        words.setSpacing(0)
        words.addWidget(lbl(r['text'], "text", "paper", elided=True))
        words.addWidget(lbl(f"Due {fmt_ago(r['at'])}" if r['due'] else when_words(r['at'], now, r['every']), "note", elided=True))
        h.addLayout(words, 1)
        gone = SignButton('close', f"Remove {r['text']}", TOUCH)
        gone.clicked.connect(lambda: self._remove(r['id']))
        h.addWidget(gone)
        return row

    def _remove(self, number: int):
        toasts = getattr(self.host, 'alert_overlay', None)
        try:
            self._reminders.remove(number)
        except Refused as e:
            if toasts:
                toasts.say(str(e), alarm=True)
