"""
Media: the TVs and speakers in the house. On the left what's playing with large
controls, on the right the radio stations; TVs have their remote control here
too. Devices appear when they turn on.
"""

from PyQt6.QtCore import QSize, Qt, pyqtSignal
from PyQt6.QtGui import QFont, QFontMetrics, QPainter, QPixmap
from PyQt6.QtWidgets import QButtonGroup, QHBoxLayout, QStackedWidget, QVBoxLayout, QWidget

from logic.radio import LOGOS, SHORT, letters
from speaker import HERE
from theme import BG_DEEP, LIGHT, SHEET
from ui.sorting import SortGrid

from .controls import Artwork, SignButton, Tab, VolumeBar
from .draw import EmptyState, alpha
from .kit import SIDE, ElidedLabel, lbl
from .news import Pictures
from .shelves import Shelves
from .tvpanel import TvPanel

COLUMNS = 5
TILE = 122       # Sides of a station
COVER = 236      # and of what plays


def glow(photo: QPixmap) -> QPixmap:
    """The picture as soft, dark colour behind the page."""
    tiny = photo.scaled(QSize(12, 7), Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    soft = tiny.scaled(QSize(80, 45), Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    soft = soft.scaled(QSize(1280, 720), Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    p = QPainter(soft)
    p.fillRect(soft.rect(), alpha(BG_DEEP, 0.66))
    p.end()
    return soft


class _StationName(ElidedLabel):
    """Under its tile. A name that is just too wide gets smaller letters before it is cut off."""

    SMALLEST = 17

    def __init__(self, name: str):
        super().__init__(name)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setProperty("role", "meta")
        self.setAlignment(Qt.AlignmentFlag.AlignHCenter)

    def paintEvent(self, event):
        font = QFont(self.font())
        while font.pixelSize() > self.SMALLEST and QFontMetrics(font).horizontalAdvance(self.text()) > self.width():
            font.setPixelSize(font.pixelSize() - 1)
        p = QPainter(self)
        p.setFont(font)
        p.setPen(self.palette().color(self.foregroundRole()))
        p.drawText(self.rect(), int(self.alignment()),
                   p.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideRight, self.width()))


class RemotePage(QWidget):
    """One device at a time, with a tab for each that is on. hub is a CastHub, tv a TvRemote."""

    photo_changed = pyqtSignal(object)  # Glow for the backdrop, or None
    stations_moved = pyqtSignal(list)   # The stations in their new order
    stations_wanted = pyqtSignal()      # One was held and let go: choose other ones

    music_wanted = pyqtSignal(tuple, int, bool)     # A place in the library, a song in it or 0, and whether to shuffle

    def __init__(self, hub, tv, stations, library, parent=None):
        """stations: called for the (name, address) pairs, as people can change them. library: people's own music."""
        super().__init__(parent)
        self._hub, self._get_stations = hub, stations
        self._library, self._own = library, False       # Whether the shelves show rather than the stations
        self._song = 0
        self._chosen = None
        self._chosen_by_hand = False
        self._shown_ids = None
        self._tv_mode: dict[str, bool] = {}   # Per device: the TV remote instead of music
        self._glows: dict[str, QPixmap] = {}
        self._glow_url = ""
        self._covers = Pictures(self.refresh)
        self._sky = None
        self._logos = Pictures(self._logos_arrived)  # Apart, so covers can't push them out

        root = QVBoxLayout(self)
        root.setContentsMargins(SIDE, 4, SIDE, 22)
        root.setSpacing(0)
        self.empty = EmptyState("No TV or speaker is on", "Turn one on and it appears here within a few seconds.")
        root.addWidget(self.empty, 1)
        self.main = QWidget()
        root.addWidget(self.main, 1)
        v = QVBoxLayout(self.main)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)

        top = QHBoxLayout()
        top.setSpacing(6)
        self._tabs = QHBoxLayout()
        self._tabs.setSpacing(6)
        self._group = QButtonGroup(self)
        top.addLayout(self._tabs)
        top.addStretch()
        self.music_tab, self.tv_tab = Tab("", "Music and radio"), Tab("", "TV remote")
        self.radio_tab, self.own_tab = Tab("", "Radio"), Tab("", "Music")
        self._sources = QButtonGroup(self)
        for tab, own in ((self.radio_tab, False), (self.own_tab, True)):
            self._sources.addButton(tab)
            tab.clicked.connect(lambda _=False, o=own: self.show_own_music(o))
            top.addWidget(tab)
        self._modes = QButtonGroup(self)
        for tab, on in ((self.music_tab, False), (self.tv_tab, True)):
            self._modes.addButton(tab)
            tab.clicked.connect(lambda _=False, tv_mode=on: self.show_tv_remote(tv_mode))
            top.addWidget(tab)
        v.addLayout(top)

        self.body = QStackedWidget()
        self.music = QWidget()
        self.tv_panel = TvPanel(tv)
        self.body.addWidget(self.music)
        self.body.addWidget(self.tv_panel)
        v.addWidget(self.body, 1)

        h = QHBoxLayout(self.music)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(56)
        h.addLayout(self._now_playing(), 1)
        self.sources = QStackedWidget()
        self.radio = QWidget()
        self.radio.setLayout(self._radio())
        self.sources.addWidget(self.radio)
        self.shelves = Shelves(library, lambda place, song, shuffle: self.music_wanted.emit(place, song, shuffle))
        self.sources.addWidget(self.shelves)
        h.addWidget(self.sources)

        hub.changed.connect(self.refresh)
        library.changed.connect(self.refresh)
        self.show_stations()

    # -- building ------------------------------------------------------------
    def _now_playing(self):
        left = QVBoxLayout()
        left.setSpacing(0)
        left.addStretch()
        self.cover = Artwork(COVER, 16)
        self.cover.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        left.addWidget(self.cover)
        left.addSpacing(16)
        self.title = lbl("", "headline", elided=True)
        self.artist = lbl("", "text", elided=True)
        left.addWidget(self.title)
        left.addSpacing(2)
        left.addWidget(self.artist)
        left.addSpacing(16)
        self.controls = QWidget()
        self.controls.setFixedHeight(84)
        row = QHBoxLayout(self.controls)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(16)
        self.play = SignButton("play", "Play or pause", 84, "signal")
        self.previous = SignButton("previous", "Previous", 70)
        self.next = SignButton("next", "Next", 70)
        self.stop = SignButton("stop", "Stop", 70)
        for b, act in ((self.play, self._play_tapped), (self.previous, self._hub.previous),
                       (self.next, self._hub.next), (self.stop, self._hub.stop)):
            b.clicked.connect(lambda _=False, a=act: self._chosen and a(self._chosen))
            row.addWidget(b)
        row.addStretch()
        left.addWidget(self.controls)
        left.addSpacing(16)
        self.volume = VolumeBar()
        self.volume.moved.connect(lambda level: self._chosen and self._hub.set_volume(self._chosen, level))
        left.addWidget(self.volume)
        left.addStretch()
        return left

    def _radio(self):
        right = QVBoxLayout()
        right.setSpacing(0)
        right.setContentsMargins(0, 0, 0, 0)
        right.addStretch()
        self._grid = SortGrid(COLUMNS, TILE + 32, (14, 12), cell_width=TILE)
        self._grid.reordered.connect(self._stations_moved)
        self._grid.rested.connect(lambda _name: self.stations_wanted.emit())
        right.addWidget(self._grid)
        right.addStretch()
        self.tiles = {}
        return right

    def _play_tapped(self, key: str):
        # Radio can't be paused in a useful way: it would go on where it was
        (self._hub.stop if self.play.sign == "stop" else self._hub.play_pause)(key)

    # -- radio ---------------------------------------------------------------
    def show_stations(self):
        """Make the tiles again, after the list or its order changed."""
        old = [tile.parentWidget() for tile in self.tiles.values()]
        self.tiles, cells = {}, []
        for name, url in self._get_stations():
            cell = QWidget()
            cell.setFixedWidth(TILE)
            v = QVBoxLayout(cell)
            v.setContentsMargins(0, 0, 0, 0)
            v.setSpacing(5)
            tile = Artwork(TILE, 14)
            tile.setAccessibleName(name)
            tile.clicked.connect(lambda n=name, u=url: self._chosen and self._hub.play_station(self._chosen, n, u))
            v.addWidget(tile)
            caption = _StationName(SHORT.get(name, name))
            v.addWidget(caption)
            cells.append((name, cell))
            self.tiles[name] = tile
        self._grid.set_items(cells)
        for cell in old:
            cell.hide()
            cell.deleteLater()
        self._paint_stations()
        self.refresh()

    def _stations_moved(self, names: list):
        known = dict(self._get_stations())
        self.stations_moved.emit([(name, known[name]) for name in names if name in known])

    def _paint_stations(self):
        for name, tile in self.tiles.items():
            tile.show_art(self._logo(name), *letters(name))

    def _logo(self, name: str) -> QPixmap | None:
        photo = self._logos.get(LOGOS.get(name))
        if photo and name == "Sky Radio":  # Their logo sits small at the top of an empty square
            if self._sky is None:
                side = int(photo.width() * 0.56)
                self._sky = photo.copy((photo.width() - side) // 2, 0, side, side)
            return self._sky
        return photo

    def _logos_arrived(self):
        self._paint_stations()
        self.refresh()

    # -- devices -------------------------------------------------------------
    @property
    def device(self):
        """The chosen one as it is now; None once it is off."""
        return next((d for d in self._hub.devices() if d.id == self._chosen), None)

    def choose(self, key: str):
        """Someone picked this device: stay on it, whatever plays elsewhere."""
        self._chosen, self._chosen_by_hand = key, True
        self.refresh()

    def show_tv_remote(self, on: bool):
        """The TV remote or the music, remembered for each device."""
        if self._chosen:
            self._tv_mode[self._chosen] = on
            self._chosen_by_hand = True
        self.refresh()

    def show_own_music(self, on: bool):
        """The shelves with people's own music, or the radio stations."""
        self._own, self._chosen_by_hand = on, True
        self.refresh()

    def _pick_device(self, devices):
        """Stay on the one picked by hand; otherwise follow what's playing."""
        current = next((d for d in devices if d.id == self._chosen), None)
        if current and (self._chosen_by_hand or current.busy or current.starting):
            return
        self._chosen_by_hand = False
        best = (next((d for d in devices if d.playing), None) or next((d for d in devices if d.busy), None)
                or current or next(iter(devices), None))
        self._chosen = best.id if best else None

    def _show_tabs(self, devices):
        ids = [(d.id, d.name) for d in devices]
        if ids != self._shown_ids:
            self._shown_ids = ids
            while self._tabs.count():
                old = self._tabs.takeAt(0).widget()
                self._group.removeButton(old)
                old.hide()
                old.deleteLater()
            for d in devices:
                b = Tab(d.kind or "tv", d.name)
                b.setProperty("device", d.id)
                b.clicked.connect(lambda _=False, k=d.id: self.choose(k))
                self._group.addButton(b)
                self._tabs.addWidget(b)
        for b, d in zip(self._group.buttons(), devices, strict=True):
            b.setChecked(d.id == self._chosen)
            b.set_note(d.starting or (d.title or d.app if d.busy else ""))

    def update_data(self, _data: dict):
        """The hub knows what plays; the snapshot only sets the pace."""
        self._paint_stations()      # Logos that failed get another chance
        self.refresh()

    def showEvent(self, event):
        super().showEvent(event)
        self._glow_url = None  # Another page had the backdrop
        self.refresh()

    def refresh(self):
        """Show the devices as the hub knows them now."""
        devices = self._hub.devices()
        self._pick_device(devices)
        self._show_tabs(devices)
        d = next((x for x in devices if x.id == self._chosen), None)
        self.empty.setVisible(d is None)
        self.main.setVisible(d is not None)
        if d is None:
            self._show_glow("")
            return
        own = d.id == HERE and self._library.enabled
        if d.song and not self._song:       # It began, from a phone or a command perhaps
            self._own = True
        self._song = d.song
        for tab in (self.radio_tab, self.own_tab):
            tab.setVisible(own)
        own = own and self._own
        (self.own_tab if own else self.radio_tab).setChecked(True)
        self.sources.setCurrentWidget(self.shelves if own else self.radio)
        # The widest one doesn't make the other one wide
        self.sources.setFixedWidth(self.shelves.width() if own else self.radio.sizeHint().width())
        self.shelves.set_song(d.song)
        tv_mode = d.tv_remote and self._tv_mode.get(d.id, False)
        for tab in (self.music_tab, self.tv_tab):
            tab.setVisible(d.tv_remote)
        (self.tv_tab if tv_mode else self.music_tab).setChecked(True)
        self.body.setCurrentWidget(self.tv_panel if tv_mode else self.music)
        if tv_mode:
            if self.isVisible():
                self.tv_panel.open(d.host)
            self._show_glow("")
            return
        self._show_playing(d)

    def _show_playing(self, d):
        station = d.starting or (d.title if d.title in self.tiles and not d.song else "")
        for name, tile in self.tiles.items():
            tile.set_lit(name == station)
        self._show_art(d, station)
        self.title.setText(d.starting or d.title or (d.app if d.busy else "Nothing is playing"))
        self.artist.setText(self._about(d, station))
        self.play.set_sign(("pause" if d.can_pause and not station else "stop") if d.playing or d.starting else "play")
        self.play.setVisible(bool(d.state or d.starting))
        self.previous.setVisible(d.can_skip and not d.starting)
        self.next.setVisible(d.can_skip and not d.starting)
        self.stop.setVisible(d.busy and not d.starting and self.play.sign != "stop")
        self.volume.setEnabled(not d.fixed_volume)
        self.volume.set_value(0 if d.muted else d.volume)

    def _show_art(self, d, station: str):
        """The logo of the station or the cover, and its colours behind the page."""
        url = LOGOS.get(station) or "" if station else d.image
        photo = self._logo(station) if station else self._covers.get(url)
        self.cover.show_art(photo, *(letters(station) if station else (f"sign:{d.kind or 'tv'}", SHEET, LIGHT)))
        self._show_glow(url if photo else "", photo)

    def _about(self, d, station: str) -> str:
        """The line under the title: who plays it, how it stands, or what somebody can do."""
        if d.starting:
            return f"Starting on {d.name}…"
        if d.state == 'PLAYING' and not station and d.artist:
            return d.artist
        if d.busy:
            return {'PAUSED': "Paused", 'BUFFERING': "Loading"}.get(d.state, "Radio" if station else d.app)
        return "Choose something to play" if self.sources.currentWidget() is self.shelves else "Tap a station to start"

    def _show_glow(self, url: str, photo: QPixmap | None = None):
        if not self.isVisible() or url == self._glow_url:
            return
        self._glow_url = url
        if photo and url not in self._glows:
            while len(self._glows) > 20:
                self._glows.pop(next(iter(self._glows)))
            self._glows[url] = glow(photo)
        self.photo_changed.emit(self._glows.get(url))
