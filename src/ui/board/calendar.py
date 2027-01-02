"""
Calendar: today large, and beside it the coming days that have something, as far ahead as there is room. A button shows a
month, with the chosen day written out beside it. Without a calendar the page says how to add one.
"""

from datetime import date

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from calendars import MONTHS_AHEAD, MONTHS_BACK, month_after, on_day
from theme import TOUCH, WARN

from .calendar_faces import ChosenFace, DaysFace, Legend, MonthFace, TodayFace, _Weather, weeks_of
from .controls import SignButton
from .kit import SIDE, EmptyState, button, lbl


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
