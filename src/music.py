"""
People's own music: folders on this machine or a drive in the network, and what is in them.

Asking a network drive what it has takes minutes, so the answer is kept in an index of its own, ~/.nuc-dashboard/music.db.
File names come first, as they are there at once: Artist/Album/Artist - Title. What the files say about themselves follows
in the background, one by one, for the order on an album and for folders that say less. The music itself is only ever read.
"""

import contextlib
import hashlib
import logging
import os
import random
import re
import sqlite3
import threading
import time
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache

from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtGui import QImage
from tinytag import TinyTag, TinyTagException

from files import kept
from logic.shelves import parse_shelf
from options import value_of

logger = logging.getLogger(__name__)

INDEX, COVERS = kept("music.db"), kept("covers")
KINDS = {'.mp3', '.flac', '.ogg', '.opus', '.m4a', '.aac', '.wav', '.wma'}
COVER_NAMES = ("cover.jpg", "folder.jpg", "front.jpg", "Cover.jpg", "Folder.jpg", "cover.png", "folder.png")
COVER_SIDE, MOST_COVERS = 600, 400
LARGEST_COVER = 20_000_000
FOUND = 60              # Songs a search gives
NIGHT_HOURS = range(3, 6)       # When it looks for new music by itself
LOOK_EVERY_S, WAIT_S = 20 * 3600, 600
NUMBER = re.compile(r"(\d{1,4})(?:\s*[.)]\s*|\s+-\s+)(?=\S)")       # In front of a name
OTHER = "#"             # Where names go that don't start with a letter
SCHEMA = """
CREATE TABLE IF NOT EXISTS songs (
    id INTEGER PRIMARY KEY, root TEXT, path TEXT UNIQUE, band TEXT, album TEXT, artist TEXT, title TEXT,
    disc INTEGER, track INTEGER, tagged INTEGER DEFAULT 0, words TEXT);
CREATE INDEX IF NOT EXISTS idx_songs_place ON songs(band, album);
CREATE INDEX IF NOT EXISTS idx_songs_root ON songs(root);
CREATE INDEX IF NOT EXISTS idx_songs_tagged ON songs(tagged);
CREATE TABLE IF NOT EXISTS roots (root TEXT PRIMARY KEY, looked REAL);
"""


@dataclass(frozen=True)
class Song:
    """One file. band and album are the shelf it stands on; artist is who plays it."""

    id: int
    path: str
    band: str
    album: str
    artist: str
    title: str

    @property
    def about(self) -> str:
        """Under its title."""
        return ", ".join(dict.fromkeys(t for t in (self.artist or self.band, self.album) if t))


@dataclass(frozen=True)
class Row:
    """A line in a list: something to open (go, a place) or a song to play."""

    name: str
    note: str = ""
    go: tuple = ()
    song: int = 0


@dataclass(frozen=True)
class Listing:
    """What stands at a place. A place is a tuple: ('artists',), ('album', band, album), ('search', words)."""

    place: tuple
    name: str
    about: str = ""
    rows: list[Row] = field(default_factory=list)


def counted(number: int, what: str) -> str:
    """1 song, 2 songs."""
    return f"{number:,} {what}{'' if number == 1 else 's'}"


@lru_cache(maxsize=16384)
def folded(text: str) -> str:
    """As people type it: small letters, without accents or signs."""
    plain = "".join(c for c in unicodedata.normalize('NFKD', text.lower()) if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w\s]", " ", plain.replace("'", "").replace("’", "")).split())


def sorting(name: str) -> str:
    """The Beatles stand under B."""
    name = folded(name)
    return name.removeprefix("the ") or name


def letter_of(name: str) -> str:
    """A to Z, or # for anything else."""
    first = sorting(name)[:1].upper()
    return first if "A" <= first <= "Z" else OTHER


def read_name(path: str, root: str) -> dict:
    """What a path tells: band, album, disc, track, artist and title."""
    *folders, name = os.path.relpath(path, root).split(os.sep)
    name = os.path.splitext(name)[0].replace("_", " ").strip()
    number = NUMBER.match(name)
    if number:
        name = name[number.end():]
    artist, dash, title = name.partition(" - ")
    if dash and not number and (number := NUMBER.match(title)):     # Artist - 01. Title
        title = title[number.end():]
    disc = re.search(r"\d+", folders[2]) if len(folders) > 2 else None
    return {'band': folders[0] if folders else "", 'album': folders[1] if len(folders) > 1 else "",
            'disc': int(disc.group()) if disc else 0, 'track': int(number.group(1)) if number else 0,
            'artist': artist.strip() if dash else "", 'title': title.strip() if dash and title.strip() else name}


def read_tags(path: str) -> dict:
    """What a file says about itself; only what it does say."""
    tag = TinyTag.get(path, duration=False)
    found = {'artist': tag.artist, 'title': tag.title, 'album': tag.album, 'band': tag.albumartist or tag.artist}
    found = {k: " ".join(v.split())[:200] for k, v in found.items() if v and v.strip()}
    for key in ('track', 'disc'):
        with contextlib.suppress(TypeError, ValueError):
            found[key] = int(getattr(tag, key))
    return found


class Library(QObject):
    """The index. Any thread may ask it something; one of its own keeps it up to date."""

    changed = pyqtSignal()

    def __init__(self, config, path: str | None = None, covers: str | None = None, parent=None):
        super().__init__(parent)
        self._config, self._path, self._covers = config, path or INDEX, covers or COVERS
        self._wake, self._closed, self._wanted = threading.Event(), False, False
        self._thread = None
        self._no_cover: set[str] = set()
        self.busy = ""                  # What it is doing, in words
        self.missing: list[str] = []    # Folders that weren't there the last time
        self.bands: list[tuple[str, int, int]] = []     # Name, how many albums, how many songs
        self.albums: list[tuple[str, str, int]] = []    # Band, name, how many songs
        self.flat: list[str] = []       # Names of shelves with only loose songs: those open as one list
        self.count = 0

    # -- settings and starting -------------------------------------------------------
    @property
    def enabled(self) -> bool:
        """Someone turned it on, and there is a folder."""
        return bool(value_of(self._config, 'music.enabled') and self.shelves)

    @property
    def shelves(self) -> list[tuple[str, str]]:
        """The folders people chose: a name and a path."""
        return [s for s in map(parse_shelf, self._config.get_nested('music', 'folders') or []) if s]

    @property
    def state(self) -> str:
        """How it stands, in words."""
        if not self.enabled:
            return "Off" if self.shelves else "No folders yet"
        gone = f"Not there now: {', '.join(self.missing)}. " if self.missing else ""
        return f"{gone}{counted(self.count, 'song')}" + (f". {self.busy}" if self.busy else "")

    def refresh(self):
        """The settings changed, or the dashboard started. Looks at folders it doesn't know yet."""
        if self._closed:
            return
        if self.enabled and not self._thread:
            self._thread = threading.Thread(target=self._run, name="music", daemon=True)
            self._thread.start()
        self._wake.set()
        self.changed.emit()

    def look(self):
        """Look at all folders again now."""
        self._wanted = True
        self.refresh()

    def close(self):
        """The dashboard is leaving."""
        self._closed = True
        self._wake.set()

    @contextlib.contextmanager
    def _open(self):
        db = sqlite3.connect(self._path, timeout=20)
        try:
            with db:
                yield db
        finally:
            db.close()

    # -- keeping up to date: on its own thread -----------------------------------------
    def _run(self):
        try:
            self.prepare()
        except (OSError, sqlite3.Error) as e:
            logger.error(f"The index of the music doesn't open: {e}")
            return
        while not self._closed:
            self._wake.clear()
            try:
                if self.enabled:
                    self.update()
            except Exception as e:
                logger.error(f"Looking at the music failed: {type(e).__name__}: {e}")
                self._tell("")
            self._wake.wait(WAIT_S)

    def prepare(self):
        """Open the index, or make an empty one, and count what is in it."""
        os.close(os.open(self._path, os.O_CREAT | os.O_RDWR, 0o600))
        with self._open() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)
        self._take_stock()

    def _tell(self, busy: str):
        self.busy = busy
        self.changed.emit()

    def update(self):
        """Bring the index in line with the folders, where that is due."""
        wanted, self._wanted = self._wanted, False
        shelves = self.shelves
        with self._open() as db:
            looked = dict(db.execute("SELECT root, looked FROM roots"))
            for root in looked.keys() - {path for _, path in shelves}:
                db.execute("DELETE FROM songs WHERE root = ?", (root,))
                db.execute("DELETE FROM roots WHERE root = ?", (root,))
        night = time.localtime().tm_hour in NIGHT_HOURS
        for name, root in shelves:
            before = looked.get(root)
            if wanted or before is None or night and time.time() - before > LOOK_EVERY_S:
                self._tell(f"Looking in {name}…")
                there = self._look_in(root)
                self.missing = [m for m in self.missing if m != name] + ([] if there else [name])
        self.missing = [m for m in self.missing if m in [name for name, _ in shelves]]
        self._take_stock()
        self._read_all_tags()
        self._tell("")

    def _look_in(self, root: str) -> bool:
        """False when the folder isn't there: a drive that is off mustn't empty the index."""
        failed, fresh, found = [], [], set()
        with self._open() as db:
            known = {path for path, in db.execute("SELECT path FROM songs WHERE root = ?", (root,))}
        skip = {folded(s) for s in value_of(self._config, 'music.skip')}

        def keep():
            with self._open() as db:
                db.executemany("INSERT OR IGNORE INTO songs (root, path, band, album, artist, title, disc, track, words) "
                               "VALUES (:root, :path, :band, :album, :artist, :title, :disc, :track, :words)", fresh)
            fresh.clear()
        if not os.path.isdir(root):
            return False
        for place, folders, files in os.walk(root, onerror=lambda e: failed.append(e.filename)):
            if self._closed:
                return True
            folders[:] = [f for f in folders if not f.startswith((".", "#", "@")) and folded(f) not in skip]
            for name in files:
                path = os.path.join(place, name)
                if os.path.splitext(name)[1].lower() not in KINDS or name.startswith(".") or not path.isprintable():
                    continue
                found.add(path)
                if path not in known:
                    about = read_name(path, root)
                    fresh.append({**about, 'root': root, 'path': path, 'words': folded(" ".join(
                        (about['band'], about['album'], about['artist'], about['title'])))})
            if len(fresh) > 1000:
                keep()
                self._take_stock()
        if root in failed or not found and known:
            return False
        keep()
        away = tuple(f + os.sep for f in failed)        # What couldn't be read may still be there
        gone = [(p,) for p in known - found if not p.startswith(away)]
        with self._open() as db:
            db.executemany("DELETE FROM songs WHERE path = ?", gone)
            db.execute("INSERT OR REPLACE INTO roots VALUES (?, ?)", (root, time.time()))
        logger.info(f"Music in {root}: {len(found)} songs, {len(found - known)} new, {len(gone)} gone, {len(failed)} folders not readable")
        return True

    def _read_all_tags(self):
        with self._open() as db:
            todo = db.execute("SELECT id, path, band, album, artist, title FROM songs WHERE tagged = 0 ORDER BY root, path").fetchall()
        done, told, misses = [], time.monotonic(), 0

        def keep():
            with self._open() as db:
                db.executemany("UPDATE songs SET band = :band, album = :album, artist = :artist, title = :title, words = :words, tagged = 1, "
                               "disc = coalesce(:disc, disc), track = coalesce(:track, track) WHERE id = :id", done)
            done.clear()
        for at, (number, path, band, album, artist, title) in enumerate(todo):
            if self._closed or self._wanted or not self.enabled:
                break
            try:
                tags, misses = read_tags(path), 0
            except (TinyTagException, ValueError, KeyError, IndexError, UnicodeError):
                tags = {}
            except OSError:     # The drive, not the file: another time
                misses += 1
                if misses > 5:
                    break
                continue
            if 'artist' in tags and 'title' in tags or not artist:
                artist, title = tags.get('artist', artist), tags.get('title', title)
            if not band:
                band, album = tags.get('band', ""), tags.get('album', "")
            done.append({'id': number, 'band': band, 'album': album, 'artist': artist, 'title': title, 'disc': tags.get('disc') or None,
                         'track': tags.get('track') or None if album else None, 'words': folded(" ".join((band, album, artist, title, os.path.basename(path))))})
            if time.monotonic() - told > 10:
                keep()
                told = time.monotonic()
                self._tell(f"Reading what the files say: {100 * at // len(todo)}%")
        if done:
            keep()
            self._take_stock()

    def _take_stock(self):
        """Count what there is, for the lists."""
        with self._open() as db:
            rows = db.execute("SELECT root, band, album, count(*) FROM songs GROUP BY root, band, album").fetchall()
        flat, bands, albums = [], {}, []
        for name, root in self.shelves:
            here = [r for r in rows if r[0] == root]
            songs = sum(r[3] for r in here)
            if here and songs < 2 * len(here) and not any(r[2] for r in here):      # A folder for each song
                flat.append(name)
                continue
            for _root, band, album, count in here:
                had = bands.get(band, (0, 0))
                bands[band] = (had[0] + bool(album), had[1] + count)
                if album:
                    albums.append((band, album, count))
        self.bands = sorted(((band or "Unknown artist", *counts) for band, counts in bands.items()), key=lambda b: sorting(b[0]))
        self.albums = sorted(albums, key=lambda a: (sorting(a[1]), sorting(a[0])))
        self.flat, self.count = flat, sum(r[3] for r in rows)
        self.changed.emit()

    # -- asking ----------------------------------------------------------------------
    def _songs(self, where: str, values: tuple, order: str = "disc, track = 0, track, title COLLATE NOCASE", most: int = -1) -> list[Song]:
        if not self.count:
            return []
        try:
            with self._open() as db:
                return [Song(*row) for row in db.execute(
                    f"SELECT id, path, band, album, artist, title FROM songs WHERE {where} ORDER BY {order} LIMIT ?", (*values, most))]
        except sqlite3.Error as e:
            logger.error(f"The index of the music doesn't answer: {e}")
            return []

    def song(self, number: int) -> Song | None:
        """By its id. None for one that is gone."""
        return next(iter(self._songs("id = ?", (number,))), None)

    def albums_of(self, band: str) -> list[tuple[str, str, int]]:
        """What stands under an artist."""
        return [a for a in self.albums if a[0] == band]

    def songs_of(self, band: str, album: str | None = None) -> list[Song]:
        """An album; "" for what an artist has outside albums, None for everything."""
        band = "" if band == "Unknown artist" else band
        if album is None:
            return self._songs("band = ?", (band,), "album COLLATE NOCASE, disc, track = 0, track, title COLLATE NOCASE")
        return self._songs("band = ? AND album = ?", (band, album))

    def songs_on(self, shelf: str) -> list[Song]:
        """All of a folder, by name."""
        return self._songs("root = ?", (dict(self.shelves).get(shelf, ""),), "title COLLATE NOCASE")

    def all_ids(self) -> list[int]:
        """Everything there is."""
        try:
            with self._open() as db:
                return [n for n, in db.execute("SELECT id FROM songs")] if self.count else []
        except sqlite3.Error:
            return []

    # -- places: what the screen and the phone walk through ------------------------------
    def tabs(self) -> list[tuple[str, tuple]]:
        """Where to begin: names and places."""
        found = [(name, place) for name, place, there in (("Artists", ('artists',), self.bands), ("Albums", ('albums',), self.albums)) if there]
        if len(self.flat) == 1:
            return [*found, (self.flat[0], ('shelf', self.flat[0]))]
        return [*found, ("Folders", ('folders',))] if self.flat else found

    def browse(self, place) -> Listing:
        """What stands there. An unknown or empty place gives an empty list."""
        kind, *names = place if place else ("",)
        if kind == 'artists':
            return Listing(('artists',), "Artists", counted(len(self.bands), "artist"), [self._band_row(b) for b in self.bands])
        if kind == 'albums':
            return Listing(('albums',), "Albums", counted(len(self.albums), "album"), [self._album_row(a) for a in self.albums])
        if kind == 'folders':
            return Listing(('folders',), "Folders", "", [Row(name, "", ('shelf', name)) for name in self.flat])
        if kind == 'shelf' and len(names) == 1:
            songs = self.songs_on(names[0])
            return Listing(tuple(place), names[0], counted(len(songs), "song"), [Row(s.title, s.artist, song=s.id) for s in songs])
        if kind == 'album' and len(names) == 2:
            songs = self.songs_of(*names)
            return Listing(tuple(place), names[1] or names[0], f"{names[0]}, {counted(len(songs), 'song')}", self._song_rows(songs))
        if kind == 'artist' and len(names) == 1:
            albums, loose = self.albums_of(names[0]), self.songs_of(names[0], "")
            if len(albums) == 1 and not loose:
                return self.browse(('album', names[0], albums[0][1]))
            about = ", ".join([counted(len(albums), "album")] * bool(albums) + [counted(len(loose) + sum(a[2] for a in albums), "song")])
            return Listing(tuple(place), names[0], about,
                           [Row(a[1], counted(a[2], "song"), ('album', a[0], a[1])) for a in albums] + self._song_rows(loose))
        if kind == 'search' and len(names) == 1:
            found = self.search(names[0])
            return Listing(tuple(place), f"“{names[0]}”", "", [self._band_row(b) for b in found['bands']]
                           + [self._album_row(a) for a in found['albums']] + [Row(s.title, s.about, song=s.id) for s in found['songs']])
        return Listing(tuple(place), "")

    @staticmethod
    def _band_row(band) -> Row:
        return Row(band[0], counted(band[1], "album") if band[1] else counted(band[2], "song"), ('artist', band[0]))

    @staticmethod
    def _album_row(album) -> Row:
        return Row(album[1], album[0], ('album', album[0], album[1]))

    @staticmethod
    def _song_rows(songs: list[Song]) -> list[Row]:
        return [Row(s.title, s.artist if folded(s.artist) != folded(s.band) else "", song=s.id) for s in songs]

    def queue(self, place, song: int = 0, shuffle: bool = False) -> tuple[list[int], int]:
        """What plays, and where it begins: everything at a place, or from this song in it."""
        kind, *names = place if place else ("",)
        if song and kind not in ('album', 'shelf'):     # Among everything found, the rest of its own album is meant
            chosen = self.song(song)
            if not chosen:
                return [], 0
            shelf = next((name for name, root in self.shelves if name in self.flat and chosen.path.startswith(root + "/")), None)
            return self.queue(('shelf', shelf) if shelf else ('album', chosen.band, chosen.album), song)
        if kind == 'album' and len(names) == 2:
            songs = self.songs_of(*names)
        elif kind == 'artist' and len(names) == 1:
            songs = self.songs_of(names[0])
        elif kind == 'shelf' and len(names) == 1:
            songs = self.songs_on(names[0])
        elif kind == 'search' and len(names) == 1:
            ids = self.match(names[0])[1]
            return random.sample(ids, len(ids)) if shuffle else ids, 0
        else:
            songs = None
        ids = self.all_ids() if songs is None else [s.id for s in songs]
        if song:
            return ids, ids.index(song) if song in ids else 0
        return random.sample(ids, len(ids)) if shuffle else ids, 0

    def search(self, words: str) -> dict:
        """bands, albums and songs with all of these words in them."""
        parts = folded(words).split()
        if not parts:
            return {'bands': [], 'albums': [], 'songs': []}

        def fits(*names):
            text = folded(" ".join(names))
            return all(p in text for p in parts)
        songs = self._songs(" AND ".join(["words LIKE ?"] * len(parts)), tuple(f"%{p}%" for p in parts), "title COLLATE NOCASE", 400)
        whole = folded(words)       # Those with the words in their title before those by an artist called so
        songs.sort(key=lambda s: (whole not in folded(s.title), not fits(s.title)))
        return {'bands': [b for b in self.bands if fits(b[0])][:6], 'albums': [a for a in self.albums if fits(a[1])][:8], 'songs': songs[:FOUND]}

    def match(self, words: str) -> tuple[str, list[int]]:
        """What someone means who says this: an artist, an album or songs; its name and the songs."""
        found, whole = self.search(words), folded(words)
        for band, *_ in found['bands']:
            if folded(band) in (whole, "the " + whole):
                return band, [s.id for s in self.songs_of(band)]
        for band, album, _ in found['albums']:
            if folded(album) == whole:
                return f"{album} by {band}", [s.id for s in self.songs_of(band, album)]
        exact = [s for s in found['songs'] if folded(s.title) == whole or whole in (folded(f"{s.artist} {s.title}"), folded(f"{s.title} {s.artist}"))]
        if exact:
            return f"{exact[0].title} by {exact[0].artist or exact[0].band}", [exact[0].id]
        if found['bands']:
            return found['bands'][0][0], [s.id for s in self.songs_of(found['bands'][0][0])]
        if found['albums']:
            band, album, _ = found['albums'][0]
            return f"{album} by {band}", [s.id for s in self.songs_of(band, album)]
        return f"“{words}”", [s.id for s in found['songs']]

    # -- covers ------------------------------------------------------------------------
    def cover(self, number: int) -> str | None:
        """A file with the picture of this song. Reads the drive, so not on the thread of the screen."""
        song = self.song(number)
        if not song:
            return None
        about = os.path.dirname(song.path) if song.album else song.path         # One for a whole album
        path = os.path.join(self._covers, hashlib.sha256(about.encode(errors='surrogateescape')).hexdigest()[:24] + ".jpg")
        if os.path.exists(path):
            return path
        if about in self._no_cover:
            return None
        try:
            image = self._find_cover(song.path)
            if image and not image.isNull():
                os.makedirs(self._covers, mode=0o700, exist_ok=True)
                self._make_room()
                small = image.scaled(COVER_SIDE, COVER_SIDE, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                part = f"{path}.{threading.get_ident()}"
                if small.save(part, "JPG", 85):
                    os.replace(part, path)
                    return path
        except (OSError, TinyTagException, ValueError, KeyError, IndexError) as e:
            logger.info(f"No cover: {type(e).__name__}")
        self._no_cover.add(about)
        return None

    @staticmethod
    def _find_cover(path: str) -> QImage | None:
        folder, stem = os.path.dirname(path), os.path.splitext(path)[0]
        for name in (stem + ".jpg", stem + ".png", *(os.path.join(folder, n) for n in COVER_NAMES)):
            if os.path.isfile(name) and os.path.getsize(name) < LARGEST_COVER:
                return QImage(name)
        picture = TinyTag.get(path, duration=False, image=True).images.any
        return QImage.fromData(picture.data) if picture and picture.data else None

    def _make_room(self):
        there = sorted((e.stat().st_mtime, e.path) for e in os.scandir(self._covers))
        for _, path in there[:max(0, len(there) - MOST_COVERS)]:
            os.remove(path)

