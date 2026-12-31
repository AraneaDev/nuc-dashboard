"""
Your own music on the Remote page: artists, albums and songs, with a strip of letters to get through a long list.

Lists can have thousands of lines, so they are painted: a widget for each would take seconds.
"""

from PyQt6.QtCore import QEvent, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter
from PyQt6.QtWidgets import QButtonGroup, QHBoxLayout, QLineEdit, QSizePolicy, QVBoxLayout, QWidget

from music import OTHER, Listing, Row, letter_of
from theme import FAINT, LIGHT, MINT, TEXT, TOUCH, px

from .controls import SignButton, Tab
from .draw import alpha, draw_text, lit, text_font
from .kit import TouchScroll, lbl

WIDTH = 690
LONG = 40               # From this many lines on there are letters
SEARCH_MS = 350         # After the last key


class RowList(QWidget):
    """Lines to tap, as many as there are. Only the ones in sight are painted."""

    chosen = pyqtSignal(int)
    clicked = pyqtSignal()
    H = 68

    def __init__(self):
        super().__init__()
        self.rows: list[Row] = []
        self._down, self._song = None, 0
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def show_rows(self, rows: list[Row]):
        """Other lines."""
        self.rows, self._down = rows, None
        self.setFixedHeight(max(1, len(rows) * self.H))
        self.update()

    def set_song(self, number: int):
        """The one that plays, by its number in the index."""
        if number != self._song:
            self._song = number
            self.update()

    def _at(self, event) -> int | None:
        spot = event.position()
        at = int(spot.y() // self.H)
        return at if self.rect().contains(spot.toPoint()) and at < len(self.rows) else None

    def mousePressEvent(self, event):
        self._down = self._at(event)
        self.update()

    def mouseReleaseEvent(self, event):
        was, self._down = self._down, None
        self.update()
        if was is not None and self._at(event) == was:
            self.clicked.emit()
            self.chosen.emit(was)

    def paintEvent(self, event):
        p = QPainter(self)
        area = event.rect()
        big, small = text_font(px(22)), text_font(px(18), QFont.Weight.Normal)
        for at in range(max(0, area.top() // self.H), min(len(self.rows), area.bottom() // self.H + 1)):
            row, top, w = self.rows[at], at * self.H, self.width()
            on = bool(row.song) and row.song == self._song
            if at == self._down or on:
                p.fillRect(QRectF(0, top, w, self.H - 1), lit(0, w, 0.24 if at == self._down else 0.12))
            p.fillRect(QRectF(0, top + self.H - 1, w, 1), alpha(TEXT, 0.08))
            p.setFont(small)
            # The note stands on the right, and gets less than half
            note = min(w * 0.42, p.fontMetrics().horizontalAdvance(row.note) + 4) if row.note else 0
            if note:
                draw_text(p, QRectF(w - note - 10, top, note, self.H), row.note, LIGHT, right=True)
            p.setFont(big)
            draw_text(p, QRectF(10, top, w - note - 40, self.H), row.name, MINT if on else TEXT)


class LetterStrip(QWidget):
    """A to Z. Slide along it and the list follows; letters without anything are dim."""

    moved = pyqtSignal(str)
    owns_drag = True

    def __init__(self):
        super().__init__()
        self.setFixedHeight(TOUCH)
        self._letters = [chr(c) for c in range(ord("A"), ord("Z") + 1)] + [OTHER]
        self._there: set[str] = set()
        self._at = ""

    def show_letters(self, there: set[str]):
        """The ones that have something."""
        self._there, self._at = there, ""
        self.update()

    def _choose(self, event):
        at = int(event.position().x() * len(self._letters) / max(1, self.width()))
        letter = self._letters[max(0, min(len(self._letters) - 1, at))]
        if letter != self._at and self._there:
            # An empty one gives the nearest that has something
            spot = self._letters.index(letter)
            self._at = letter
            self.update()
            self.moved.emit(min(self._there, key=lambda x: abs(self._letters.index(x) - spot)))

    def mousePressEvent(self, event):
        self._choose(event)

    def mouseMoveEvent(self, event):
        self._choose(event)

    def mouseReleaseEvent(self, event):
        self._at = ""
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        wide = self.width() / len(self._letters)
        for i, letter in enumerate(self._letters):
            on = letter == self._at
            p.setFont(text_font(px(28) if on else px(20), QFont.Weight.DemiBold if on else QFont.Weight.Medium))
            p.setPen(QColor(MINT if on else LIGHT if letter in self._there else FAINT))
            p.drawText(QRectF(i * wide - 10, 0, wide + 20, self.height()), Qt.AlignmentFlag.AlignCenter, letter)


class Shelves(QWidget):
    """Walks through a Library. play(place, song, shuffle) is called for what someone wants to hear."""

    def __init__(self, library, play):
        super().__init__()
        self._library, self._play = library, play
        self._past: list[tuple[tuple, int]] = []        # Where someone came from, and how far down
        self.listing = Listing((), "")
        self._tab_names = None
        self.setFixedWidth(WIDTH)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 10, 0, 0)
        v.setSpacing(6)
        head = QHBoxLayout()
        head.setSpacing(10)
        self.back = SignButton('back', "Back", TOUCH)
        self.back.clicked.connect(self.go_back)
        head.addWidget(self.back)
        self._tabs, self._group = QHBoxLayout(), QButtonGroup(self)
        self._tabs.setSpacing(6)
        head.addLayout(self._tabs)
        self.words = QLineEdit()
        self.words.setPlaceholderText("Artist, album or song")
        self.words.setFixedHeight(TOUCH)
        self.words.setMaxLength(80)
        self.words.setProperty("sends", True)
        self.words.returnPressed.connect(self._search)
        self._soon = QTimer(self, singleShot=True, interval=SEARCH_MS)
        self._soon.timeout.connect(self._search)
        self.words.textEdited.connect(lambda _: self._soon.start())
        head.addWidget(self.words, 1)
        self._names = QWidget()
        names = QVBoxLayout(self._names)
        names.setContentsMargins(4, 0, 0, 0)
        names.setSpacing(0)
        self.name, self.about = lbl("", "title", elided=True), lbl("", "meta", elided=True)
        names.addWidget(self.name)
        names.addWidget(self.about)
        head.addWidget(self._names, 1)
        self._gap = QWidget()
        head.addWidget(self._gap, 1)
        self.find = SignButton('search', "Search your music", TOUCH)
        self.find.clicked.connect(self.start_search)
        self.play_all = SignButton('play', "Play all of it", TOUCH)
        self.play_all.clicked.connect(lambda: self._play(self.listing.place, 0, False))
        self.shuffle = SignButton('shuffle', "Shuffle", TOUCH, 'signal')
        self.shuffle.clicked.connect(lambda: self._play(self.listing.place, 0, True))
        for b in (self.find, self.play_all, self.shuffle):
            head.addWidget(b)
        v.addLayout(head)
        self.letters = LetterStrip()
        self.letters.moved.connect(self._to_letter)
        v.addWidget(self.letters)
        self.state = lbl("", "note")
        self.state.setWordWrap(True)
        v.addWidget(self.state)
        self.scroll = TouchScroll()
        self.list = RowList()
        self.list.chosen.connect(self._chosen)
        self.scroll.setWidget(self.list)
        v.addWidget(self.scroll, 1)
        library.changed.connect(self.look_again)
        self.look_again()

    # -- walking -------------------------------------------------------------
    def open(self, place: tuple, down: int = 0):
        """Show what stands at a place. down: how far it was scrolled."""
        self._show(self._library.browse(place))
        self.layout().activate()
        self.scroll.verticalScrollBar().setValue(down)

    def _step_into(self, place: tuple):
        self._past.append((self.listing.place, self.scroll.verticalScrollBar().value()))
        self.open(place)

    def go_back(self):
        """To where this was opened from."""
        place, down = self._past.pop() if self._past else (self._first(), 0)
        self.open(place, down)

    def _first(self) -> tuple:
        tabs = self._library.tabs()
        return tabs[0][1] if tabs else ()

    def start_search(self):
        """An empty field, with the keyboard."""
        self._step_into(('search', ""))
        self.words.clear()
        self.words.setFocus()
        keyboard = getattr(self.window(), 'keyboard', None)
        if keyboard:
            keyboard.open_for(self.words)

    def _search(self):
        self._soon.stop()
        if self.listing.place[:1] == ('search',):
            self.open(('search', self.words.text().strip()))

    def _chosen(self, at: int):
        row = self.listing.rows[at]
        if row.song:
            self._play(self.listing.place, row.song, False)
        elif row.go:
            self._step_into(row.go)

    def _to_letter(self, letter: str):
        at = next((i for i, row in enumerate(self.listing.rows) if letter_of(row.name) == letter), 0)
        self.scroll.verticalScrollBar().setValue(at * RowList.H)

    # -- showing -------------------------------------------------------------
    def look_again(self):
        """The index changed: the same place, with what it has now."""
        tabs = self._library.tabs()
        if tabs != self._tab_names:
            self._tab_names = tabs
            self._make_tabs(tabs)
        if self.listing.place in ((), *(place for _, place in tabs)) or not self.listing.rows:
            fresh = self._library.browse(self.listing.place or self._first())
            if fresh != self.listing:
                self._show(fresh)
        self._show_state()

    def _make_tabs(self, tabs):
        while self._tabs.count():
            old = self._tabs.takeAt(0).widget()
            self._group.removeButton(old)
            old.hide()
            old.deleteLater()
        for name, place in tabs:
            tab = Tab("", name)
            tab.setProperty("place", place)
            tab.setMaximumWidth(170)
            tab.clicked.connect(lambda _=False, p=place: self._change_tab(p))
            self._group.addButton(tab)
            self._tabs.addWidget(tab)
        self._show(self.listing)

    def _change_tab(self, place: tuple):
        self._past = []
        self.open(place)

    def _show(self, listing: Listing):
        self.listing = listing
        kind = listing.place[:1]
        searching, top = kind == ('search',), listing.place in [place for _, place in self._library.tabs()] or not listing.place
        self.back.setVisible(not top)
        for tab in self._group.buttons():
            tab.setVisible(top)
            tab.setChecked(tab.property("place") == listing.place)
        self.words.setVisible(searching)
        self._names.setVisible(not top and not searching)
        self._gap.setVisible(top)
        self.name.setText(listing.name)
        self.about.setText(listing.about)
        self.find.setVisible(top)
        self.play_all.setVisible(not top and not searching)
        self.shuffle.setVisible(bool(listing.rows) and not searching)
        letters = {letter_of(row.name) for row in listing.rows} if len(listing.rows) >= LONG and kind in (('artists',), ('albums',), ('shelf',)) else set()
        self.letters.setVisible(bool(letters))
        self.letters.show_letters(letters)
        self.list.show_rows(listing.rows)
        self.scroll.verticalScrollBar().setValue(0)
        self._show_state()

    def _show_state(self):
        library, place = self._library, self.listing.place
        if place[:1] == ('search',):
            text = "" if self.listing.rows else "Nothing found. Fewer words may help." if place[1] else "Type a part of a name."
        elif not library.count:
            text = library.busy or library.state
        else:
            text = f"Not there now: {', '.join(library.missing)}. Is the drive on?" if library.missing else ""
        self.state.setText(text)
        self.state.setVisible(bool(text))

    def set_song(self, number: int):
        """Which one plays."""
        self.list.set_song(number)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange:
            self.list.update()
