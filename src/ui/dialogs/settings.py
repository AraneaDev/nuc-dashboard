"""
Settings: alerts, display, night mode, refresh intervals, data sources, paired phones and the PIN.
"""

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QSlider,
    QSpinBox,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from logic.coins import MOST as MOST_COINS
from logic.coins import coins
from logic.external import place_of
from logic.news import FEEDS, feed_line, parse_feed
from logic.radio import MOST, STATIONS, station_line, stations
from night import DEFAULTS as NIGHT
from options import value_of
from theme import TOUCH
from ui.base import TouchDialog
from ui.board.controls import SignButton
from ui.board.kit import Rule, Slider, Switch, button, lbl
from ui.layers import OPEN_MS
from ui.lock import PinDialog, ask_pin
from ui.utils import clear_layout

from .confirm import ask
from .pairing import PhonesPanel
from .parts import Stepper, field, with_tabs


class SettingsDialog(TouchDialog):
    """
    Nothing counts until Save changes, except the phones and the PIN. The limits here are also in options.py.
    pairing and pin are the stores behind those two tabs; without one its tab can only be looked at.
    """

    memory_wanted = pyqtSignal()        # What the assistant remembers
    agents_wanted = pyqtSignal()        # Which agents this machine has
    voice_wanted = pyqtSignal()         # What it says aloud, and how
    music_wanted = pyqtSignal()         # People's own music and its folders
    away_wanted = pyqtSignal()          # Phones away from home
    backup_wanted = pyqtSignal()        # The sheet with backups
    report_wanted = pyqtSignal()        # The sheet that makes a report
    rights_wanted = pyqtSignal()        # What it may do as root
    setup_wanted = pyqtSignal()         # The steps of the first start; this sheet has closed then
    settings_saved = pyqtSignal()       # The config has the new values and is on disk

    def __init__(self, config, parent=None, pairing=None, pin=None, find_place=None, find_station=None, later: bool = False):
        """find_place: lets someone choose where the weather is for, and gives that place or None; find_station the same for a radio station.

        later: make only the first tab now and the others once the sheet stands still, so it opens at once.
        """
        super().__init__(parent, *self.FULL, title="Settings", area="Dashboard")
        self.config = config
        self.pairing = pairing
        self.pin = pin
        self._find_place, self._where = find_place, None
        self._find_station, self._stations = find_station, []
        self._loaded = None         # What it said when it opened
        self.tabs = with_tabs(self)
        self.tabs.addTab(self._alerts_tab(), "Alerts")
        self._load_numbers(self._alert_numbers())
        for name in ("Display", "Assistant", "Refresh", "Data", "Music", "Phones", "Lock"):
            self.tabs.addTab(QWidget(), name)
        self.report = self.add_header_button("Report a problem", self.report_wanted.emit)
        self.again = self.add_header_button("Set up again", self._set_up_again)
        self.save = self.add_header_button("Save changes", self.save_settings, "signal")
        self.save.setEnabled(False)
        self._whole = False         # Whether every tab is there
        if later:
            QTimer.singleShot(OPEN_MS + 60, self.complete)
        else:
            self.complete()

    def complete(self):
        """Make the tabs that aren't there yet. What someone already changed on the first one stays, and counts as a change."""
        if self._whole:
            return
        self._whole = True
        phones = PhonesPanel(self.pairing)
        phones.away_wanted.connect(self.away_wanted.emit)
        for i, page in enumerate((self._display_tab(), self._assistant_tab(), self._refresh_tab(), self._data_tab(), self._music_tab(),
                                  phones, self._lock_tab()), 1):
            self.tabs.setTab(i, page, scroll=page is phones)
        self._load_others()
        self._fields = self._find_fields()      # Once: Qt puts them in another order when someone opens another tab
        first = [(w, w.value()) for w, *_ in self._alert_numbers()]
        self._load_numbers(self._alert_numbers())
        self._loaded = self._entered()
        for w, value in first:
            w.setValue(value)
        for w in self._fields:
            changed = w.valueChanged if isinstance(w, (QSlider, QSpinBox)) else w.textChanged
            changed.connect(self._look)
        for switch in self._switches():
            switch.toggled.connect(self._look)
        self._look()

    # -- leaving -------------------------------------------------------------
    def _look(self, *_):
        """Saving lights up once there is something to save."""
        if self._loaded is not None:
            self.save.setEnabled(self._entered() != self._loaded)

    def _set_up_again(self):
        """Close first: what stands here would be old afterwards."""
        self.dismiss()
        if not self.is_open:
            self.setup_wanted.emit()

    def _find_fields(self) -> list:
        return [w for w in self.tabs.findChildren(QWidget)
                if isinstance(w, (QSlider, QSpinBox, QTextEdit))
                or (type(w) is QLineEdit and w.objectName() != "qt_spinbox_lineedit")]

    def _switches(self) -> list:
        return [self.night_switch, self.large_switch, self.imperial_switch, *self.assistant_switches.values()]

    def _entered(self) -> list:
        """Everything on the tabs as it stands, to see whether something changed."""
        return [w.value() if isinstance(w, (QSlider, QSpinBox)) else w.toPlainText() if isinstance(w, QTextEdit) else w.text()
                for w in self._fields] + [switch.isChecked() for switch in self._switches()] + [self._where, self._stations]

    def dismiss(self):
        """Pushing the sheet away shouldn't lose what was typed."""
        self.complete()
        if self._entered() == self._loaded:
            self.reject()
            return
        self._settle_back()
        if ask("Save your changes?", "You changed something in the settings.", "Save changes", self, destructive=False,
               refuse="Discard"):
            self.save_settings()
        else:
            self.reject()

    # -- tabs ----------------------------------------------------------------
    @staticmethod
    def _slider(caption: str, low: int, high: int, suffix: str = "%"):
        slider = Slider()
        slider.setRange(low, high)
        value = lbl(f"{low}{suffix}", "value")
        value.setFixedWidth(90)
        value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        slider.valueChanged.connect(lambda v: value.setText(f"{v}{suffix}"))
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(16)
        h.addWidget(slider, 1)
        h.addWidget(value)
        return field(caption, row), slider

    @staticmethod
    def _stepper(caption: str, low: int, high: int, step: int = 1, suffix: str = ""):
        stepper = Stepper(low, high, step, suffix, digits=suffix == ":00")
        return field(caption, stepper), stepper.spin

    def _alerts_tab(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        grid = QGridLayout()
        grid.setHorizontalSpacing(56)
        grid.setVerticalSpacing(24)
        for i, (attr, caption, low, suffix) in enumerate((
            ('cpu_slider', "Processor busier than", 50, "%"), ('ram_slider', "Memory fuller than", 50, "%"),
            ('disk_slider', "System disk fuller than", 50, "%"), ('temp_slider', "Processor hotter than", 60, " °C"),
        )):
            box, slider = self._slider(caption, low, 100, suffix)
            setattr(self, attr, slider)
            grid.addWidget(box, i // 2, i % 2)
        box, self.cooldown_spin = self._stepper("Wait before repeating the same alert", 60, 1800, 30, "s")
        grid.addWidget(box, 2, 0)
        box, self.room_spin = self._stepper("Other disks: a remark under", 10, 5000, 50, "GB")
        grid.addWidget(box, 3, 0)
        box, self.low_room_spin = self._stepper("Other disks: an alert under", 5, 1000, 25, "GB")
        grid.addWidget(box, 3, 1)
        v.addLayout(grid)
        v.addWidget(lbl("It also takes less than 10% free, and less than 5% for the alert.", "meta"))
        v.addStretch()
        return page

    def _alert_numbers(self):
        """The plain numbers on the first tab: the slider or stepper, where it is kept, and what it is when nobody chose."""
        return (
            (self.cpu_slider, 'alerts', 'cpu_threshold', 90),
            (self.ram_slider, 'alerts', 'ram_threshold', 95),
            (self.disk_slider, 'alerts', 'disk_threshold', 90),
            (self.temp_slider, 'alerts', 'temp_threshold', 85),
            (self.cooldown_spin, 'alerts', 'cooldown_seconds', 300),
            (self.room_spin, 'alerts', 'room_gb', 500),
            (self.low_room_spin, 'alerts', 'low_room_gb', 100),
        )

    def _other_numbers(self):
        """Those on the other tabs."""
        return (
            (self.rotation_spin, 'display', 'rotation_interval', 60),
            (self.story_spin, 'display', 'story_seconds', 30),
            (self.hold_spin, 'display', 'hold_minutes', 60),
            (self.weather_spin, 'throttle', 'weather_seconds', 1800),
            (self.crypto_spin, 'throttle', 'crypto_seconds', 300),
            (self.news_spin, 'throttle', 'news_seconds', 600),
            (self.fx_spin, 'throttle', 'fx_seconds', 3600),
            (self.before_spin, 'reminders', 'before', 30),
            (self.container_spin, 'throttle', 'container_stats_seconds', 10),
        )

    def _display_tab(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(14)
        row = QHBoxLayout()
        row.setSpacing(20)
        for attr, *args in (
            ('rotation_spin', "Show each page for", 10, 300, 5, "s"), ('story_spin', "Show each story for", 10, 300, 5, "s"),
            ('hold_spin', "After a touch, stay for", 1, 240, 5, "min"),
        ):
            box, spin = self._stepper(*args)
            setattr(self, attr, spin)
            row.addWidget(box)
        v.addLayout(row)
        head, self.large_switch = self._switch("Large text")
        v.addLayout(head)
        v.addWidget(Rule())
        head, self.night_switch = self._switch("Night mode")
        v.addLayout(head)
        hours = QHBoxLayout()
        hours.setSpacing(20)
        for attr, *args in (
            ('night_start_spin', "From", 0, 23, 1, ":00"), ('night_end_spin', "Until", 0, 23, 1, ":00"),
            ('night_idle_spin', "After no touch for", 1, 120, 1, "min"),
        ):
            box, spin = self._stepper(*args)
            setattr(self, attr, spin)
            hours.addWidget(box)
        for spin in (self.night_start_spin, self.night_end_spin):
            spin.setWrapping(True)
        v.addLayout(hours)
        note = lbl("The dark screen shows the time and how the server is doing. Something urgent lights it up for a moment.", "meta")
        note.setWordWrap(True)
        v.addWidget(note)
        v.addStretch()
        return page

    @staticmethod
    def _switch(name: str):
        head = QHBoxLayout()
        head.addWidget(lbl(name, "title"))
        head.addStretch()
        switch = Switch(name)
        head.addWidget(switch)
        return head, switch

    def _assistant_tab(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        self.assistant_switches = {}
        for key, name, about in (
            ('remarks', "Point things out", "On Home, a few a day: a disk that fills up, updates that wait"),
            ('briefing', "Morning briefing", "At the first touch after the night"),
            ('ai', "Let the agent help", "It writes along with the briefing and looks into problems, with the figures and logs it needs"),
            ('logins', "Let it read who logged in", "Only on a view that shows the logins of this machine"),
        ):
            head, self.assistant_switches[key] = self._switch(name)
            note = lbl(about, "meta")
            note.setWordWrap(True)
            words = QVBoxLayout()       # Right under the name, with the switch beside both
            words.setSpacing(2)
            words.addWidget(head.takeAt(0).widget())
            words.addWidget(note)
            head.insertLayout(0, words, 1)
            head.setStretch(1, 0)
            v.addLayout(head)
            v.addSpacing(16)
        v.addWidget(Rule())
        v.addSpacing(10)
        row = QHBoxLayout()
        row.setSpacing(16)
        box, self.before_spin = self._stepper("Tell me about appointments ahead", 0, 240, 5, "min")
        self.before_spin.setSpecialValueText("Not")
        row.addWidget(box, 1)
        self.memory = button("What it remembers")
        self.memory.setMinimumWidth(260)
        self.memory.clicked.connect(self.memory_wanted.emit)
        self.agents = button("AI agents")
        self.agents.setMinimumWidth(170)
        self.agents.clicked.connect(self.agents_wanted.emit)
        self.voice = button("Voice")
        self.voice.setMinimumWidth(110)
        self.voice.clicked.connect(self.voice_wanted.emit)
        for b in (self.voice, self.agents, self.memory):
            row.addWidget(b, 0, Qt.AlignmentFlag.AlignBottom)
        v.addLayout(row)
        v.addStretch()
        return page

    def _lock_tab(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(18)
        self.pin_state = lbl("", "title")
        v.addWidget(self.pin_state)
        note = lbl("With a PIN, the lock screen, reboot and shutdown ask for it. Paired phones only need it away from home.", "meta")
        note.setWordWrap(True)
        v.addWidget(note)
        row = QHBoxLayout()
        row.setSpacing(14)
        self.pin_set, self.pin_clear = button("Set a PIN"), button("Remove the PIN", "fault")
        self.pin_set.clicked.connect(lambda: self._change_pin(False))
        self.pin_clear.clicked.connect(lambda: self._change_pin(True))
        for b in (self.pin_set, self.pin_clear):
            b.setMinimumWidth(200)
            row.addWidget(b)
        row.addStretch()
        v.addLayout(row)
        v.addSpacing(20)
        v.addWidget(lbl("What it may do", "title"))
        note = lbl("Reboot, install updates, restart services, ask drives how they are, and use Docker. Allow each by itself.", "meta")
        note.setWordWrap(True)
        v.addWidget(note)
        self.rights = button("Choose")
        self.rights.setMinimumWidth(200)
        self.rights.clicked.connect(self.rights_wanted.emit)
        v.addWidget(self.rights, 0, Qt.AlignmentFlag.AlignLeft)
        v.addStretch()
        self._show_pin()
        return page

    def _show_pin(self):
        there = bool(self.pin and self.pin.is_set)
        self.pin_state.setText("A PIN is set" if there else "No PIN is set")
        self.pin_set.setText("Change the PIN" if there else "Set a PIN")
        self.pin_set.setEnabled(self.pin is not None)
        self.pin_clear.setVisible(there)

    def _change_pin(self, remove: bool):
        """Works at once; the old PIN comes first."""
        if ask_pin(self.pin, self):
            if remove:
                self.pin.clear()
            else:
                PinDialog(self.pin, self, new=True).exec()
        self._show_pin()

    def _refresh_tab(self):
        page = QWidget()
        grid = QGridLayout(page)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(24)
        grid.setVerticalSpacing(20)
        for i, (attr, caption, low, high, step) in enumerate((
            ('weather_spin', "Weather", 300, 7200, 300), ('crypto_spin', "Crypto prices", 60, 1800, 60),
            ('news_spin', "News", 300, 3600, 60), ('fx_spin', "Euro in dollars", 600, 7200, 300),
            ('container_spin', "Container load", 5, 60, 5),
        )):
            box, spin = self._stepper(caption, low, high, step, "s")
            setattr(self, attr, spin)
            grid.addWidget(box, i // 2, i % 2)
        grid.setRowStretch(3, 1)
        return page

    def _data_tab(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)
        self.crypto_edit = QLineEdit()
        self.crypto_edit.setFixedHeight(TOUCH)
        self.place_button = button("")
        self.place_button.clicked.connect(self._choose_place)
        row = QHBoxLayout()
        row.setSpacing(20)
        row.addWidget(field("Weather for", self.place_button), 5)
        self.imperial_switch = Switch("Fahrenheit")
        row.addWidget(field("°F, mph", self.imperial_switch))
        row.addWidget(field(f"Coins, at most {MOST_COINS}, with commas", self.crypto_edit), 6)
        self.backup = button("Backup")
        self.backup.clicked.connect(self.backup_wanted.emit)
        row.addWidget(field("Settings in one file", self.backup), 3)
        v.addLayout(row)
        self.feeds_edit = QTextEdit()
        self.feeds_edit.setLineWrapMode(QTextEdit.LineWrapMode.NoWrap)
        v.addWidget(field("News feeds, one per line: world, tech or ai, a name, the address", self.feeds_edit), 1)
        return page

    def _choose_place(self):
        place = self._find_place() if self._find_place else None
        if place:
            self._show_place(place)
            self._look()

    def _show_place(self, place: dict | None):
        self._where = place
        self.place_button.setText((place['name'] or f"{place['latitude']}, {place['longitude']}") if place else "Choose a place")

    def _music_tab(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(14)
        self.stations_state = lbl("", "note")
        v.addWidget(self.stations_state)
        self._station_grid = QGridLayout()
        self._station_grid.setHorizontalSpacing(28)
        self._station_grid.setVerticalSpacing(8)
        for column in range(3):
            self._station_grid.setColumnStretch(column, 1)
        v.addLayout(self._station_grid)
        v.addStretch()
        row = QHBoxLayout()
        row.setSpacing(14)
        self.station_add, self.station_reset = button("Add a station", 'signal'), button("Standard list")
        self.station_add.clicked.connect(self._add_station)
        self.station_reset.clicked.connect(lambda: self._show_stations(list(STATIONS)))
        row.addWidget(self.station_add, 1)
        row.addWidget(self.station_reset, 1)
        self.own_music = button("Your own music")
        self.own_music.clicked.connect(self.music_wanted.emit)
        row.addWidget(self.own_music, 1)
        v.addLayout(row)
        return page

    def _show_stations(self, found: list[tuple[str, str]]):
        self._stations = found
        clear_layout(self._station_grid)
        for i, station in enumerate(found):
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(10)
            h.addWidget(lbl(station[0], "text", "paper", elided=True), 1)
            gone = SignButton('close', f"Remove {station[0]}", TOUCH)
            gone.clicked.connect(lambda _=False, s=station: self._show_stations([x for x in self._stations if x != s]))
            h.addWidget(gone)
            self._station_grid.addWidget(row, i // 3, i % 3)
        self.station_add.setEnabled(len(found) < MOST)
        self.station_reset.setEnabled(found != STATIONS)
        self.stations_state.setText(f"{len(found)} of at most {MOST} radio stations. Hold a station on the Media page to put it elsewhere." if found else
                                    "None left. Saved like this, the standard list comes back.")
        self._look()

    def _add_station(self):
        station = self._find_station() if self._find_station else None
        if station:
            self._show_stations([*[s for s in self._stations if s[0] != station['name']], (station['name'], station['url'])])

    # -- values --------------------------------------------------------------
    def load_settings(self):
        """Put what the config says on the tabs."""
        self.complete()
        self._load_numbers(self._alert_numbers())
        self._load_others()

    def _load_numbers(self, numbers):
        for widget, section, key, usual in numbers:
            value = self.config.get_nested(section, key)
            widget.setValue(usual if value is None else value)

    def _load_others(self):
        self._load_numbers(self._other_numbers())
        for key, switch in self.assistant_switches.items():
            switch.setChecked(bool(value_of(self.config, f"assistant.{key}")))
        self.large_switch.setChecked(self.config.get_nested('ui', 'text_size') == 'large')

        self.imperial_switch.setChecked(self.config.get_nested('location', 'units') == 'imperial')

        night = {**NIGHT, **(self.config.get('night') or {})}
        self.night_switch.setChecked(night['enabled'])
        self.night_start_spin.setValue(night['start'])
        self.night_end_spin.setValue(night['end'])
        self.night_idle_spin.setValue(night['idle_minutes'])

        feeds = self.config.get_nested('news', 'feeds') or [feed_line(f) for f in FEEDS]
        self.feeds_edit.setPlainText('\n'.join(feeds))

        self._show_stations(stations(self.config.get_nested('radio', 'stations')))

        self.crypto_edit.setText(', '.join(coins(self.config.get_nested('crypto', 'coins'))))

        where = place_of(self.config)
        self._show_place(where and {'name': self.config.get_nested('location', 'name') or "", 'latitude': where[0], 'longitude': where[1]})

    def save_settings(self):
        """Keep everything on the tabs and close. Lines that can't be read are left out."""
        self.complete()
        for widget, section, key, _ in (*self._alert_numbers(), *self._other_numbers()):
            self.config.set_nested(section, key, value=widget.value())
        self.config.set_nested('ui', 'text_size', value='large' if self.large_switch.isChecked() else 'normal')

        for key, switch in self.assistant_switches.items():
            self.config.set_nested('assistant', key, value=switch.isChecked())
        self.config.set_nested('night', 'enabled', value=self.night_switch.isChecked())
        self.config.set_nested('night', 'start', value=self.night_start_spin.value())
        self.config.set_nested('night', 'end', value=self.night_end_spin.value())
        self.config.set_nested('night', 'idle_minutes', value=self.night_idle_spin.value())

        feeds = [line.strip() for line in self.feeds_edit.toPlainText().split('\n') if parse_feed(line)]
        # The standard list isn't written down, so it can improve with the dashboard
        standard = [feed_line(f) for f in FEEDS]
        self.config.set_nested('news', 'feeds', value=[] if feeds == standard else feeds)

        self.config.set_nested('radio', 'stations', value=[] if self._stations == STATIONS else [station_line(s) for s in self._stations])

        self.config.set_nested('crypto', 'coins', value=list(coins(self.crypto_edit.text().split(','))))
        self.config.set_nested('location', 'units', value='imperial' if self.imperial_switch.isChecked() else 'metric')
        for key in ('name', 'latitude', 'longitude') if self._where else ():
            self.config.set_nested('location', key, value=self._where[key])

        self.config.save()
        self.settings_saved.emit()
        self.accept()
