"""
Finding something by its name, somewhere on the internet: a place for the weather, a radio station.
"""

from collections.abc import Callable

from PyQt6.QtWidgets import QGridLayout, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from logic.radio import LONGEST, parse_station
from theme import FAULT_TEXT, TOUCH
from ui.base import TouchDialog
from ui.board.kit import BoardRow, button, lbl
from ui.utils import clear_layout

from .parts import adder


class FindDialog(TouchDialog):
    """Type a name, and choose from what was found. After exec() `found` has that one, a dict with at least name and where; else None."""

    LEAST = 420
    TITLE, AREA, HINT = "", "", ""
    ABOUT = ""          # What it is for, until someone searches

    def __init__(self, find: Callable[[str], list[dict]], load: Callable, parent=None):
        """find: gives what has a name, and may take long. load(work, then, failed) runs it on another thread."""
        super().__init__(parent, 980, title=self.TITLE, area=self.AREA)
        self._find, self._load, self._asked = find, load, 0
        self.found = None
        row = QHBoxLayout()
        row.setSpacing(12)
        self.words = QLineEdit()
        self.words.setPlaceholderText(self.HINT)
        self.words.setFixedHeight(TOUCH)
        self.words.setMaxLength(80)
        self.words.setProperty("sends", True)       # Enter on the keyboard searches
        self.words.returnPressed.connect(self.search)
        self.go = button("Search", 'signal')
        self.go.setMinimumWidth(160)
        self.go.clicked.connect(self.search)
        row.addWidget(self.words, 1)
        row.addWidget(self.go)
        self.body_layout.addLayout(row)
        self.state = lbl(self.ABOUT, "note")
        self.state.setWordWrap(True)
        self.body_layout.addWidget(self.state)
        self._list = QWidget()
        self._grid = QGridLayout(self._list)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(40)
        self._grid.setVerticalSpacing(6)
        self._grid.setColumnStretch(0, 1)
        self._grid.setColumnStretch(1, 1)
        self.body_layout.addWidget(self._list)
        self.body_layout.addStretch()

    def _say(self, text: str, problem: bool = False):
        self.state.setStyleSheet(f"color: {FAULT_TEXT};" if problem else "")
        self.state.setText(text)
        self.state.setVisible(bool(text))

    def search(self):
        """Look for what was typed."""
        words = self.words.text().strip()
        if len(words) < 2:
            self._say("Type at least two letters.", True)
            return
        keyboard = getattr(self.host, 'keyboard', None)
        if keyboard:
            keyboard.close_keys()
        self._asked += 1
        clear_layout(self._grid)
        self._say("Searching…")
        self.go.setEnabled(False)
        asked = self._asked
        self._load(lambda: self._find(words), lambda found: asked == self._asked and self._show(words, found),
                   lambda _error: asked == self._asked and self._show(words, []))

    def _show(self, words: str, found: list[dict]):
        if not self.is_open:
            return
        self.go.setEnabled(True)
        self._say("" if found else f"Nothing found for “{words}”. Check the spelling, or the connection to the internet.", not found)
        for i, one in enumerate(found):
            row = BoardRow(ruled=False)
            row.setMinimumHeight(TOUCH)
            row.setAccessibleName(f"{one['name']}, {one['where']}")
            v = QVBoxLayout(row)
            v.setContentsMargins(0, 6, 0, 6)
            v.setSpacing(0)
            v.addWidget(lbl(one['name'], "title", elided=True))
            v.addWidget(lbl(one['where'], "note", elided=True))
            row.clicked.connect(lambda p=one: self._choose(p))
            self._grid.addWidget(row, i // 2, i % 2)
        self.refit()

    def _choose(self, one: dict):
        self.found = one
        self.accept()


class PlaceDialog(FindDialog):
    """A place; `found` also has its latitude and longitude."""

    TITLE, AREA, HINT = "Choose a place", "Weather", "City or village"
    ABOUT = "The forecast on Home is for this place. Its name is only sent to Open-Meteo."


class StationDialog(FindDialog):
    """A radio station, from a public list or with an address of your own; `found` also has its url."""

    TITLE, AREA, HINT = "Add a station", "Radio", "Name of a station, or a kind of music"
    ABOUT = "Search the public list of radio-browser.info, or give the address of a stream below."

    def __init__(self, find: Callable[[str], list[dict]], load: Callable, parent=None):
        super().__init__(find, load, parent)
        row, self.name, self.address, self.add = adder("Address of the stream, https://…", LONGEST, lambda: None, self._add)
        self.body_layout.addLayout(row)

    def _add(self):
        station = parse_station(f"{self.name.text().strip()} {self.address.text().strip()}")
        if not station or " " in self.address.text().strip():
            self._say("Give a name, and an address that starts with http.", True)
        else:
            self._choose({'name': station[0], 'where': "", 'url': station[1]})
