"""
The widgets for pages people make: parts of the other pages, each fitting any place of a layout.
A tap opens what is behind it.
"""

from datetime import datetime

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont
from PyQt6.QtWidgets import QHBoxLayout, QVBoxLayout

from logic.coins import MOST, RATE, quotes
from logic.coins import name as name_of
from look import PAINTED
from pagebook import BUILT_IN
from theme import FONT, LIGHT, MINT, TEXT, VIOLET, px

from .agenda import AgendaFace
from .desk import NoteFace, TimerFace
from .draw import alpha
from .home import rain_outlook, short_rate
from .kit import (
    BoardRow,
    ClockFace,
    Dot,
    Drawing,
    Figure,
    HighLow,
    LineChart,
    WeatherIcon,
    day_temps,
    degrees,
    fmt_ago,
    fmt_bytes,
    fmt_price,
    lbl,
    max_temp,
    set_tone,
    since_start,
    stale_note,
    weather_icon,
    weather_text,
)
from .markets import change_text, change_tone
from .news import fit_lines
from .photo import ADD_YOURS, PhotoFace, photo_now
from .status import assess, verdict
from .usage import UsageBars


class Part(BoardRow):
    """One widget. width and tall say how much room its place has."""

    wanted = pyqtSignal(str, object)     # 'page' and an id, or the name of a sheet and what goes on it

    def __init__(self, width: int, tall: bool, thresholds=None):
        super().__init__(ruled=False)
        self.width_, self.tall = width, tall
        self.wide = width >= 500
        self.thresholds = thresholds or dict
        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(0, 0, 0, 0)
        self.root.setSpacing(6)
        self.clicked.connect(self._open)
        self.build()

    def build(self):
        """Put the parts in self.root. Runs once, before any data."""
        raise NotImplementedError

    def fill(self, data: dict):
        """Show a DataWorker snapshot."""

    def behind(self) -> tuple[str, object] | None:
        """What a tap opens."""
        return None

    def _open(self):
        behind = self.behind()
        if behind:
            self.wanted.emit(*behind)


class UsagePart(Part):
    """What is left of the limits of the AI agents."""

    def build(self):
        self._usage = None
        self.bars = UsageBars()
        self.root.addWidget(self.bars)

    def fill(self, data):
        self._usage = data.get('usage')
        self.bars.set_usage(self._usage)

    def behind(self):
        return ('usage', self._usage) if self._usage else None


class ClockPart(Part):
    """The time and the date."""

    def build(self):
        self.clock = ClockFace(min(264, int(self.width_ / 2.75), 264 if self.tall else 150))
        self.date = lbl("", "lead" if self.wide else "title", elided=True)
        self.root.addSpacing(6)
        self.root.addWidget(self.clock)
        self.root.addSpacing(16)
        self.root.addWidget(self.date)
        self.root.addStretch()
        self._tick = QTimer(self)
        self._tick.timeout.connect(self._update)
        self._tick.start(1000)
        self._update()

    def _update(self):
        now = datetime.now()
        self.clock.setText(now.strftime("%H:%M"))
        self.date.setText(f"{now.strftime('%A')} {now.day} {now.strftime('%B')}")

    def behind(self):
        return 'page', 'home'


class StatusPart(Part):
    """The verdict on the server, as on Home, with two or three figures."""

    def build(self):
        self._finding = None
        head = QHBoxLayout()
        head.setSpacing(14)
        self.dot = Dot(12)
        self.dot.set_tone('rise')
        self.headline = lbl("Checking the server…", "lead" if self.wide else "title")
        self.headline.setWordWrap(True)
        head.addWidget(self.dot, 0, Qt.AlignmentFlag.AlignVCenter)
        head.addWidget(self.headline, 1)
        self.more = lbl("", "note", elided=True)
        self.root.addLayout(head)
        self.root.addWidget(self.more)
        self.root.addSpacing(14)
        row = QHBoxLayout()
        row.setSpacing(0)
        self.cpu, self.ram, self.heat = Figure("Processor"), Figure("Memory"), Figure("Temperature")
        for figure in (self.cpu, self.ram, self.heat):
            figure.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)      # The whole widget is one thing to tap
            figure.setFixedWidth(160)
            row.addWidget(figure)
        self.heat.setVisible(self.wide)
        row.addStretch()
        self.root.addLayout(row)
        self.root.addStretch()

    def fill(self, data):
        limits = self.thresholds()
        findings = assess(data, limits)
        self._finding = findings[0] if findings else None
        text, tone, more = verdict(findings, data)
        self.headline.setText(text)
        set_tone(self.headline, tone)
        self.dot.set_tone(tone or 'rise')
        self.more.setText(more)
        cpu, ram, heat = data.get('cpu') or 0, (data.get('ram') or {}).get('percent') or 0, max_temp(data.get('temp'))
        self.cpu.show_value(f"{cpu:.0f}%", 'warn' if cpu >= limits.get('cpu_threshold', 90) else None)
        self.ram.show_value(f"{ram:.0f}%", 'warn' if ram >= limits.get('ram_threshold', 90) else None)
        self.heat.show_value(f"{heat:.0f}°" if heat else "–", 'warn' if heat >= limits.get('temp_threshold', 85) else None)

    def behind(self):
        return 'page', BUILT_IN[self._finding.page].id if self._finding else 'system'


class WeatherPart(Part):
    """The weather now, and the coming days when there is room."""

    def build(self):
        self._weather, self._placed = {}, True
        now = QHBoxLayout()
        now.setSpacing(18)
        big = self.wide and self.tall
        self.icon, self.temp = WeatherIcon(104 if big else 76), ClockFace(120 if big else 84)
        now.addWidget(self.icon)
        now.addWidget(self.temp, 1, Qt.AlignmentFlag.AlignVCenter)
        self.condition = lbl("Waiting for the forecast", "lead" if self.wide else "title", elided=True)
        self.outlook, self.note = lbl("", "text", elided=True), lbl("", "note", elided=True)
        self.root.addLayout(now)
        self.root.addSpacing(10)
        for w in (self.condition, self.outlook, self.note):
            self.root.addWidget(w)
        self._days = []
        if self.tall:
            self.root.addSpacing(26)
            for _ in range(4):
                row = QHBoxLayout()
                row.setSpacing(18)
                name, icon, temps = lbl("", "text", "paper"), WeatherIcon(40), HighLow()
                name.setFixedWidth(150)
                for w in (name, icon, temps):
                    row.addWidget(w)
                temps.setFixedWidth(110)
                row.addStretch()
                self.root.addLayout(row)
                self._days.append((name, icon, temps))
        self.root.addStretch()

    def fill(self, data):
        weather = data.get('weather') or {}
        self._placed = data.get('placed', True)
        if 'current_weather' not in weather:
            self._weather = {}
            self.icon.set_icon(None if self._placed else 'partly')
            self.temp.setText("")
            self.condition.setText("Waiting for the forecast" if self._placed else "Choose a place")
            self.outlook.setText("" if self._placed else "Tap here for the weather")
            self.note.setText("")
            for name, icon, temps in self._days:
                name.setText("")
                icon.set_icon(None)
                temps.setText("")
            return
        self._weather, now = weather, weather['current_weather']
        self.temp.setText(degrees(now.get('temperature', 0)))
        self.icon.set_icon(weather_icon(now.get('weathercode'), night=now.get('is_day') == 0))
        self.condition.setText(weather_text(now.get('weathercode')))
        hour = datetime.now().hour
        chances = (weather.get('hourly') or {}).get('precipitation_probability') or []
        self.outlook.setText(rain_outlook(chances[hour:hour + 24], hour, now.get('weathercode')))
        self.note.setText(stale_note(data, 'weather'))
        daily = weather.get('daily') or {}
        dates, codes = daily.get('time') or [], daily.get('weathercode') or []
        for i, (name, icon, temps) in enumerate(self._days, 1):
            if i < len(dates):
                name.setText(datetime.strptime(dates[i], "%Y-%m-%d").strftime("%A"))
                icon.set_icon(weather_icon(codes[i] if i < len(codes) else None))
                temps.setText(day_temps(daily, i))

    def behind(self):
        return ('weather', self._weather) if self._weather else None if self._placed else ('place', None)


class _ListPart(Part):
    """A count over a list: a dot, a name and a word on each."""

    NAME = ""

    def build(self):
        self.count = Figure(self.NAME)
        self.count.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.root.addWidget(self.count)
        self.root.addSpacing(8)
        self._rows = []
        for _ in range(9 if self.tall else 3):
            row = QHBoxLayout()
            row.setSpacing(14)
            dot, name, state = Dot(12), lbl("", "text", "paper", elided=True), lbl("", "note")
            dot.hide()
            row.addWidget(dot)
            row.addWidget(name, 1)
            row.addWidget(state)
            self.root.addLayout(row)
            self.root.addSpacing(6)
            self._rows.append((dot, name, state))
        self.root.addStretch()


class ContainersPart(_ListPart):
    """How many containers run, and which don't."""

    NAME = "Containers running"

    def fill(self, data):
        containers = data.get('containers') or []
        running = sum(c.get('status') == 'running' for c in containers)
        self.count.show_value(f"{running}/{len(containers)}" if containers else "–")
        # Stopped ones first, then the busiest
        found = sorted(containers, key=lambda c: (c.get('status') == 'running', -(c.get('cpu_perc') or 0), c.get('name') or ""))
        for i, (dot, name, state) in enumerate(self._rows):
            c = found[i] if i < len(found) else None
            up = bool(c) and c.get('status') == 'running'
            dot.setVisible(c is not None)
            dot.set_tone('rise' if up else 'dim')
            name.setText(c.get('name', "?") if c else "")
            state.setText("" if not c else f"{c.get('cpu_perc') or 0:.0f}%" if up else "stopped")

    def behind(self):
        return 'page', 'containers'


class _Stories(Drawing):
    """Headlines under each other, as many as fit."""

    def __init__(self):
        super().__init__()
        self.stories, self.note = [], ""

    def draw(self, p):
        big, small = QFont(FONT), QFont(FONT)
        big.setPixelSize(px(26))
        big.setWeight(QFont.Weight.DemiBold)
        small.setPixelSize(px(20))
        y, w, line = 0, self.width(), px(33)
        if not self.stories:
            p.setFont(small)
            p.setPen(QColor(LIGHT))
            p.drawText(0, 0, w, 40, Qt.AlignmentFlag.AlignVCenter, "Waiting for the news")
            return
        for story in self.stories:
            words = fit_lines(big, story.get('title') or "", w, 3)
            if y and y + len(words) * line + px(30) > self.height():
                break
            p.setFont(big)
            p.setPen(QColor(TEXT))
            for text in words:
                p.drawText(0, y, w, line, Qt.AlignmentFlag.AlignVCenter, text)
                y += line
            p.setFont(small)
            p.setPen(alpha(TEXT, 0.78))
            about = ", ".join(t for t in (story.get('source'), fmt_ago(story.get('published'))) if t)
            p.drawText(0, y, w, px(30), Qt.AlignmentFlag.AlignVCenter,
                       p.fontMetrics().elidedText(self.note or about, Qt.TextElideMode.ElideRight, w))
            y += px(30) + 22


class NewsPart(Part):
    """The latest headlines."""

    def build(self):
        self.list = _Stories()
        self.root.addWidget(self.list, 1)

    def fill(self, data):
        stories, note = list(data.get('news') or []), stale_note(data, 'news')
        if (stories, note) != (self.list.stories, self.list.note):
            self.list.stories, self.list.note = stories, note
            self.list.redraw()

    def behind(self):
        return 'page', 'news'


class QuotesPart(Part):
    """The coins people follow and the euro, with their change."""

    def build(self):
        self._rows = []         # Name, price and change
        for _ in range(MOST + 1):
            row = QHBoxLayout()
            row.setSpacing(14)
            name, price, change = lbl("", "text", elided=True), lbl("–", "title"), lbl("", "note")
            change.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            change.setFixedWidth(px(100))
            row.addWidget(name, 1)
            row.addWidget(price)
            row.addWidget(change)
            self.root.addLayout(row)
            self.root.addSpacing(20)
            self._rows.append((name, price, change))
        self.note = lbl("", "note", elided=True)
        self.root.addWidget(self.note)
        self.root.addStretch()

    def fill(self, data):
        prices, rate = data.get('crypto') or {}, (data.get('fx') or {}).get('usd')
        shown = quotes(data)
        for i, row in enumerate(self._rows):
            key = shown[i] if i < len(shown) else None
            for w in row:
                w.setVisible(key is not None)
            if key is None:
                continue
            name, price, change = row
            name.setText(name_of(key).removesuffix(" in dollars"))
            quote = prices.get(key) or {}
            percent = quote.get('eur_24h_change')
            price.setText(f"${rate:.4f}" if key == RATE and rate else fmt_price(quote['eur']) if quote.get('eur') is not None else "–")
            change.setText(change_text(percent))
            set_tone(change, change_tone(percent))
        self.note.setText(stale_note(data, 'crypto'))

    def behind(self):
        return 'page', 'markets'


class _ChartPart(Part):
    """Two figures over the chart they belong to."""

    NAMES, PAGE = (), ""

    def build(self):
        row = QHBoxLayout()
        row.setSpacing(0)
        self.first, self.second = Figure(self.NAMES[0], swatch=MINT), Figure(self.NAMES[1], swatch=VIOLET)
        for figure in (self.first, self.second):
            figure.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            figure.setFixedWidth(180)
            row.addWidget(figure)
        row.addStretch()
        self.root.addLayout(row)
        self.root.addSpacing(8)
        self.chart = self.make_chart()
        self.root.addWidget(self.chart, 1)

    def show_lines(self, first, second):
        """The history of both figures."""
        self.chart.set_series([(since_start(first), MINT, True), (since_start(second), VIOLET, False)])

    def behind(self):
        return 'page', self.PAGE


class LoadPart(_ChartPart):
    """Processor and memory over the last 10 minutes."""

    NAMES, PAGE = ("Processor", "Memory"), 'system'

    def make_chart(self):
        """Percentages, so its scale stays the same."""
        return LineChart(y_max=100, y_format=lambda x: f"{x:.0f}%", left_caption="10 min ago")

    def fill(self, data):
        self.first.show_value(f"{data.get('cpu') or 0:.0f}%")
        self.second.show_value(f"{(data.get('ram') or {}).get('percent') or 0:.0f}%")
        self.show_lines(data.get('cpu_history'), data.get('ram_history'))


class TrafficPart(_ChartPart):
    """Down and up over the last 10 minutes."""

    NAMES, PAGE = ("Down", "Up"), 'network'

    def make_chart(self):
        """Bytes per second, on a scale that follows the traffic."""
        return LineChart(y_format=lambda v: fmt_bytes(v, 0) + "/s", y_least=1e4, left_caption="10 min ago")

    def fill(self, data):
        for figure, key, way in ((self.first, 'download_speed', "down"), (self.second, 'upload_speed', "up")):
            number, unit = short_rate(data.get(key) or 0)
            figure.show_value(number, name=f"{unit} {way}")
        self.show_lines(data.get('net_download_history'), data.get('net_upload_history'))


class TimerPart(Part):
    """The timer."""

    def build(self):
        self.face = TimerFace()
        self.root.addSpacing(6)
        self.root.addWidget(self.face)

    def fill(self, data):
        if data.get('desk'):
            self.face.show_timer(data['desk']['timer'])

    def behind(self):
        return 'timer', None


class NotePart(Part):
    """The note."""

    def build(self):
        self.face = NoteFace()
        self.root.addWidget(self.face)

    def fill(self, data):
        self.face.show_note((data.get('desk') or {}).get('note') or "")

    def behind(self):
        return 'note', None


class SitesPart(_ListPart):
    """Are the websites up? What is down comes first."""

    NAME = "Websites up"

    def fill(self, data):
        sites = data.get('sites') or []
        known = [s for s in sites if s['up'] is not None]
        down = sum(not s['up'] for s in known)
        self.count.show_value(f"{len(known) - down}/{len(sites)}" if known else "–", 'fault' if down else None)
        found = sorted(sites, key=lambda s: s['up'] is not False)      # What is down comes first, the rest as you put them
        for i, (dot, name, state) in enumerate(self._rows):
            site = found[i] if i < len(found) else None
            dot.setVisible(site is not None)
            dot.set_tone({True: 'rise', False: 'fault', None: 'dim'}[site['up']] if site else 'dim')
            name.setText(site['name'] if site else "Tap to add a website" if not sites and not i else "")
            state.setText("" if not site or site['up'] is None else f"{site['ms']} ms" if site['up'] else "down")

    def behind(self):
        return 'sites', None


class CalendarPart(Part):
    """What is coming in the calendars."""

    def build(self):
        self.face = AgendaFace()
        self.root.addWidget(self.face)

    def fill(self, data):
        self.face.show_calendar(data.get('calendar') or {'calendars': [], 'events': []})

    def behind(self):
        return 'calendar', None


class PhotoPart(Part):
    """A photo that changes by itself."""

    def build(self):
        self._key = None
        self.face = PhotoFace()
        self.root.addWidget(self.face)

    def fill(self, data):
        photos = data.get('photos') or {'files': {}, 'seconds': 60}
        self._key = photo_now(photos['files'], photos['seconds'])
        if self._key:
            self.face.show_photo(photos['files'][self._key])
        elif photos.get('ready', True):       # Not before the folder was looked at, or ours would flash by
            self.face.show_photo(photo_now(PAINTED, photos['seconds']), ADD_YOURS, at_once=not self.isVisible())

    def behind(self):
        return 'photo', self._key


# By the ids in pagebook.py
PARTS = {
    'usage': UsagePart, 'status': StatusPart, 'clock': ClockPart, 'weather': WeatherPart, 'containers': ContainersPart,
    'news': NewsPart, 'quotes': QuotesPart, 'load': LoadPart, 'traffic': TrafficPart,
    'timer': TimerPart, 'note': NotePart, 'sites': SitesPart,
    'calendar': CalendarPart, 'photo': PhotoPart,
}
