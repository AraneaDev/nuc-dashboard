"""
Home: the across-the-room view. The time and the weather, straight on the
wallpaper; below them one sentence about the server and the figures behind it.
"""

from collections import namedtuple
from datetime import datetime

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QVBoxLayout, QWidget

from options import is_over
from theme import TEXT, rgba
from ui.sorting import SortGrid

from .kit import (
    SIDE,
    BoardRow,
    ClockFace,
    Dot,
    Figure,
    HighLow,
    WeatherIcon,
    day_temps,
    degrees,
    disk_tone,
    lbl,
    max_temp,
    real_disks,
    set_tone,
    stale_note,
    weather_icon,
    weather_text,
    wind_text,
)
from .status import CONTAINERS, NETWORK, SYSTEM, assess, verdict

# The figures you can have along the bottom, and the page each one opens; None for the Controls sheet
Choice = namedtuple('Choice', "name page")
FIGURES = {
    'cpu': Choice("Processor", SYSTEM), 'ram': Choice("Memory", SYSTEM), 'disk': Choice("Disk", SYSTEM),
    'containers': Choice("Containers", CONTAINERS), 'heat': Choice("Temperature", SYSTEM),
    'down': Choice("Download", NETWORK), 'up': Choice("Upload", NETWORK),
    'connections': Choice("Connections", NETWORK), 'updates': Choice("Updates", None),
}
USUAL_FIGURES = ['cpu', 'ram', 'disk', 'containers']
SHOWN_FIGURES = len(USUAL_FIGURES)

RAIN = {51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82, 95, 96, 99}     # WMO weather codes
WET = 50  # Chance of rain, in percent, from which it counts as rain


def rain_outlook(chances: list, hour: int, code=None) -> str:
    """The coming 24 hours of rain chances as a sentence. code: the weather now, as it can rain while the chances say it won't."""
    raining = code in RAIN
    wet = [i for i, c in enumerate(chances[:24]) if (c or 0) >= WET]
    if not chances:
        return ""
    if not wet:
        return "Dry again soon" if raining else "No rain expected"
    if wet[0] > 0:
        return f"{'More rain' if raining else 'Rain likely'} from {(hour + wet[0]) % 24:02d}:00"
    dry = next((i for i, c in enumerate(chances[:24]) if (c or 0) < WET), None)
    return f"Rain until about {(hour + dry) % 24:02d}:00" if dry else "Rain all day"


def chosen_figures(keys) -> list[str]:
    """What the config says, with the usual ones for what is missing or unknown."""
    keys = list(dict.fromkeys(k for k in keys or [] if k in FIGURES))
    return (keys + [k for k in USUAL_FIGURES if k not in keys])[:SHOWN_FIGURES]


def short_rate(bytes_per_s: float) -> tuple[str, str]:
    """A speed as a short number and its unit, to fit a figure."""
    for unit, size in (("GB/s", 1e9), ("MB/s", 1e6)):
        if bytes_per_s >= size:
            return f"{bytes_per_s / size:.1f}", unit
    return f"{(bytes_per_s or 0) / 1e3:.0f}", "KB/s"


def figure_values(data: dict, thresholds: dict) -> dict[str, tuple[str, str | None, str]]:
    """Every figure of FIGURES that is known: what it says, its tone, and its name."""
    found = {}
    cpu, ram = data.get('cpu') or 0, (data.get('ram') or {}).get('percent') or 0
    found['cpu'] = f"{cpu:.0f}%", 'warn' if is_over(thresholds, 'cpu', cpu) else None
    found['ram'] = f"{ram:.0f}%", 'warn' if is_over(thresholds, 'ram', ram) else None
    disks = [d for d in real_disks(data.get('disk_detailed')) if not d['remote']]
    if disks:
        fullest = max(d.get('percent', 0) for d in disks)
        found['disk'] = f"{fullest:.0f}%", disk_tone(fullest)
    containers = data.get('containers') or []
    running = sum(c.get('status') == 'running' for c in containers)
    found['containers'] = f"{running}/{len(containers)}" if containers else "–", None
    temp = max_temp(data.get('temp'))
    found['heat'] = f"{temp:.0f}°" if temp else "–", 'warn' if is_over(thresholds, 'temp', temp) else None
    names = {}
    for key, source, way in (('down', 'download_speed', "down"), ('up', 'upload_speed', "up")):
        number, unit = short_rate(data.get(source) or 0)
        found[key], names[key] = (number, None), f"{unit} {way}"
    found['connections'] = str((data.get('connection_stats') or {}).get('ESTABLISHED', "–")), None
    updates = data.get('updates') or {}
    found['updates'] = "–" if updates.get('count') is None else str(updates['count']), 'warn' if updates.get('reboot') else None
    return {key: (*shown, names.get(key, FIGURES[key].name)) for key, shown in found.items()}


class _Day(QWidget):
    """A coming day: its name, the sky, the high and the low."""

    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(4)
        self.name = lbl("", "note")
        self.icon = WeatherIcon(44)
        self.temps = HighLow()
        for w in (self.name, self.icon, self.temps):
            v.addWidget(w)


class HomePage(QWidget):
    """The clock, the weather, the verdict and four figures of someone's choice."""

    navigate = pyqtSignal(int)              # The number of a page
    controls_wanted = pyqtSignal()          # Someone tapped the updates
    weather_requested = pyqtSignal(dict)    # The forecast
    place_wanted = pyqtSignal()             # Nobody said yet where the weather is for
    remark_wanted = pyqtSignal()            # Someone tapped what the dashboard points out
    agenda_wanted = pyqtSignal()            # Someone tapped what comes next
    figures_moved = pyqtSignal(list)        # Keys of FIGURES in their new order
    figures_wanted = pyqtSignal()      # Someone held a figure without moving it: choose others

    def __init__(self, thresholds_provider=None, parent=None, place_provider=None, figures=None):
        super().__init__(parent)
        self._place = place_provider or (lambda: "")
        self._thresholds = thresholds_provider or dict
        self._weather = {}
        self._finding = None
        self._chosen = chosen_figures(figures)
        self._data = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(SIDE, 0, SIDE, 30)
        root.setSpacing(0)
        top = QHBoxLayout()
        top.setSpacing(0)
        top.addLayout(self._build_clock(), 1)
        top.addWidget(self._build_weather())
        root.addLayout(top, 1)
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background: {rgba(TEXT, 0.2)};")
        root.addWidget(line)
        root.addSpacing(16)
        root.addLayout(self._build_status())

        self._tick = QTimer(self)
        self._tick.timeout.connect(self._update_clock)
        self._tick.start(1000)
        self._update_clock()

    # -- layout --------------------------------------------------------------
    def _build_clock(self):
        col = QVBoxLayout()
        col.setSpacing(0)
        self.clock = ClockFace(264)
        self.date = lbl("", "lead")
        self.next = lbl("", "text", elided=True)
        self.today = BoardRow(ruled=False)
        self.today.clicked.connect(self.agenda_wanted.emit)
        words = QVBoxLayout(self.today)
        words.setContentsMargins(0, 0, 0, 0)
        words.setSpacing(6)
        words.addWidget(self.date)
        words.addWidget(self.next)
        col.addStretch(4)
        col.addWidget(self.clock)
        col.addSpacing(30)
        col.addWidget(self.today)
        col.addStretch(5)
        return col

    def _build_weather(self):
        self.weather_box = BoardRow(ruled=False)
        self.weather_box.setFixedWidth(410)
        self.weather_box.clicked.connect(self._open_weather)
        col = QVBoxLayout(self.weather_box)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)
        now = QHBoxLayout()
        now.setSpacing(22)
        self.icon = WeatherIcon(104)
        self.temp = ClockFace(120)
        now.addWidget(self.icon, 0, Qt.AlignmentFlag.AlignVCenter)
        now.addWidget(self.temp, 1, Qt.AlignmentFlag.AlignVCenter)
        self.condition = lbl("Waiting for the forecast", "lead")
        self.outlook = lbl("", "text")
        self.feels = lbl("", "note")
        col.addStretch(4)
        col.addLayout(now)
        col.addSpacing(16)
        for w in (self.condition, self.outlook, self.feels):
            col.addWidget(w)
            col.addSpacing(3)
        col.addSpacing(26)
        days = QHBoxLayout()
        days.setSpacing(8)
        self._days = [_Day() for _ in range(4)]
        for day in self._days:
            days.addWidget(day, 1)      # As wide as each other, whatever the temperatures
        col.addLayout(days)
        col.addStretch(5)
        return self.weather_box

    def _build_status(self):
        row = QHBoxLayout()
        row.setSpacing(0)
        self.verdict = BoardRow(ruled=False)
        self.verdict.clicked.connect(self._open_verdict)
        v = QVBoxLayout(self.verdict)
        v.setContentsMargins(0, 8, 0, 8)
        v.setSpacing(4)
        head = QHBoxLayout()
        head.setSpacing(14)
        self.status_dot = Dot(12)
        self.status_dot.set_tone('rise')
        self.headline = lbl("Checking the server…", "lead", elided=True)
        head.addWidget(self.status_dot, 0, Qt.AlignmentFlag.AlignVCenter)
        head.addWidget(self.headline, 1)
        self.subline = lbl("", "note", elided=True)
        v.addLayout(head)
        v.addWidget(self.subline)
        v.addStretch()
        row.addWidget(self.verdict, 1)
        row.addSpacing(24)
        self.figures = {}
        for key, (name, page) in FIGURES.items():
            figure = self.figures[key] = Figure(name)
            figure.setParent(self)
            figure.hide()
            figure.clicked.connect(lambda p=page: self.controls_wanted.emit() if p is None else self.navigate.emit(p))
            setattr(self, key, figure)
        self.figure_row = SortGrid(SHOWN_FIGURES, 98, cell_width=148)
        self.figure_row.reordered.connect(self._figures_moved)
        self.figure_row.rested.connect(lambda _key: self.figures_wanted.emit())
        row.addWidget(self.figure_row, 0, Qt.AlignmentFlag.AlignTop)
        self.show_figures(self._chosen)
        return row

    def _open_weather(self):
        if not self._data.get('placed', True):
            self.place_wanted.emit()
        elif self._weather:
            self.weather_requested.emit(self._weather)

    def _open_verdict(self):
        remark = self._data.get('remark')
        if remark and (not self._finding or remark['text'] == self._finding.text):
            self.remark_wanted.emit()
        else:
            self.navigate.emit(self._finding.page if self._finding else SYSTEM)

    def show_figures(self, keys):
        """The figures someone chose, by their keys in FIGURES."""
        self._chosen = chosen_figures(keys)
        self.figure_row.set_items([(k, self.figures[k]) for k in self._chosen])
        self._update_figures(self._data)

    def _figures_moved(self, keys: list):
        self._chosen = keys
        self.figures_moved.emit(keys)

    # -- updates -------------------------------------------------------------
    def _update_clock(self):
        now = datetime.now()
        self.clock.setText(now.strftime("%H:%M"))
        self.date.setText(f"{now.strftime('%A')} {now.day} {now.strftime('%B')}")

    def update_data(self, data: dict):
        """Newest figures on the page. data: a snapshot of the DataWorker."""
        self._data = data
        self._update_status(data)
        self._update_figures(data)
        self._update_weather(data)

    def _update_status(self, data):
        findings = assess(data, self._thresholds())
        self._finding = findings[0] if findings else None
        text, tone, more = verdict(findings, data)
        self.headline.setText(text)
        set_tone(self.headline, tone)
        self.status_dot.set_tone(tone or 'rise')
        self.subline.setText(more)
        self.next.setText(data.get('next') or "")

    def _update_figures(self, data):
        for key, (text, tone, name) in figure_values(data, self._thresholds()).items():
            self.figures[key].show_value(text, tone, name)

    def _update_weather(self, data):
        weather = data.get('weather') or {}
        placed = data.get('placed', True)
        if 'current_weather' not in weather:
            self._weather = {}
            self.icon.set_icon(None if placed else 'partly')
            self.temp.setText("")
            self.condition.setText("Waiting for the forecast" if placed else "Choose a place")
            self.outlook.setText("" if placed else "Tap here for the weather")
            self.feels.setText("")
            for day in self._days:
                day.hide()
            return
        self._weather = weather
        cur = weather['current_weather']
        self.temp.setText(degrees(cur.get('temperature', 0)))
        self.icon.set_icon(weather_icon(cur.get('weathercode'), night=cur.get('is_day') == 0))
        self.condition.setText(weather_text(cur.get('weathercode')))

        hourly, daily = weather.get('hourly') or {}, weather.get('daily') or {}
        hour = datetime.now().hour
        self.outlook.setText(rain_outlook((hourly.get('precipitation_probability') or [])[hour:hour + 24], hour, cur.get('weathercode')))
        feels = next(iter((hourly.get('apparent_temperature') or [])[hour:hour + 1]), None)
        wind = wind_text(weather, alone=feels is None)
        self.feels.setText(stale_note(data, 'weather')
                           or (f"Feels like {degrees(feels)}, {wind}" if feels is not None else wind))

        dates, codes = daily.get('time') or [], daily.get('weathercode') or []
        for i, day in enumerate(self._days, 1):  # Tomorrow onwards
            day.setVisible(i < len(dates))
            if i < len(dates):
                day.name.setText(datetime.strptime(dates[i], "%Y-%m-%d").strftime("%a"))
                day.icon.set_icon(weather_icon(codes[i] if i < len(codes) else None))
                day.temps.setText(day_temps(daily, i))
