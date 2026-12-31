"""
The speaker of this machine itself: radio and people's own music through whatever is plugged into it.

It stands among the cast devices, and CastHub passes on what is asked of it. Unlike those it runs on the
screen's thread, where Qt's player lives; nothing in it waits for the network.
"""

import contextlib
import ctypes
import json
import logging
import threading
import time

from PyQt6.QtCore import QObject, QTimer, QUrl, pyqtSignal

from device import Device
from files import kept, write_private
from logic.radio import LOGOS

logger = logging.getLogger(__name__)

HERE, NAME = "here", "NUC"
SPEAKER_FILE = kept("speaker.json")
FIRST_VOLUME = 50
START_S = 15            # For the first sound
STALL_S = 6             # Without going on; what was fetched ahead has played by then
PAUSES = (1, 3, 6, 12)  # Before each new try
STEADY_S = 30           # Playing this long counts as going well again
SOFTER = 0.35           # What is left of the volume while the voice speaks
MOST_MISSED = 3         # Songs in a row that don't play, before it gives up
FFMPEG_ERRORS = 16      # AV_LOG_ERROR
AGAIN_MS = 4000         # “Previous” further into a song than this starts it again
NOTHING = {'app': "", 'state': "", 'title': "", 'artist': "", 'image': "", 'starting': "", 'song': 0, 'can_pause': False, 'can_skip': False}


def hush():
    """FFmpeg, inside Qt, writes everything it knows of each file to the log: lyrics, pictures, all of it. Only its errors matter."""
    try:
        with open("/proc/self/maps") as f:
            path = next(line.split(maxsplit=5)[5].strip() for line in f if "libavutil" in line)
        ctypes.CDLL(path).av_log_set_level(FFMPEG_ERRORS)
    except (OSError, StopIteration, AttributeError) as e:
        logger.debug(f"FFmpeg keeps talking: {e!r}")


class Player:
    """Qt's player on the system's own output. Imported only here, as not every machine has the libraries for sound."""

    def __init__(self, on_broken, on_ended, on_outputs):
        from PyQt6.QtMultimedia import QAudio, QAudioOutput, QMediaDevices, QMediaPlayer
        self._loudness = lambda level: QAudio.convertVolume(
            level / 100, QAudio.VolumeScale.LogarithmicVolumeScale, QAudio.VolumeScale.LinearVolumeScale)
        self._devices = QMediaDevices()
        self._output = QAudioOutput()
        self._player = QMediaPlayer()
        self._player.setAudioOutput(self._output)
        hush()
        news = {QMediaPlayer.MediaStatus.InvalidMedia: on_broken, QMediaPlayer.MediaStatus.EndOfMedia: on_ended}
        # Later, as the player isn't done with the old one yet
        self._player.mediaStatusChanged.connect(lambda status: status in news and QTimer.singleShot(0, news[status]))

        def outputs_changed():
            self._output.setDevice(QMediaDevices.defaultAudioOutput())      # It doesn't follow by itself
            on_outputs()
        self._devices.audioOutputsChanged.connect(outputs_changed)

    def has_output(self) -> bool:
        """Whether this machine can make a sound at all."""
        return bool(self._devices.audioOutputs())

    def open(self, url: str):
        """An address or a file. Start fetching, and play as soon as there is something."""
        self._player.setSource(QUrl.fromLocalFile(url) if url.startswith("/") else QUrl(url))
        self._player.play()

    def pause(self):
        """Hold it here."""
        self._player.pause()

    def go_on(self):
        """From where it was held."""
        self._player.play()

    def close(self):
        """Silence, and let go of the stream."""
        self._player.stop()
        self._player.setSource(QUrl())

    def position(self) -> int:
        """Milliseconds played of this stream."""
        return self._player.position()

    def set_volume(self, level: int):
        """level: 0 to 100, as the ear hears it."""
        self._output.setVolume(self._loudness(level))


class Speaker(QObject):
    """Plays one station, and tries again when it drops out; or songs, one after the other. changed carries the new values of its Device."""

    changed = pyqtSignal(dict)
    failed = pyqtSignal(str)
    _reached = pyqtSignal(int, bool)    # Which turn, and whether the file is there
    _covered = pyqtSignal(int, str)     # Which turn, and the file with its cover

    def __init__(self, parent=None, path: str | None = None, clock=time.monotonic):
        super().__init__(parent)
        self._path, self._clock = path or SPEAKER_FILE, clock
        self._player = None
        self._station = None        # Name and address of the last one
        self._wanted = False        # Someone wants to hear it now
        self._heard = False         # It has played since it was asked for
        self._tries = 0
        self._soft = False
        self._again = None          # When to try again
        self.library = None         # The Library people's own music comes from
        self._songs, self._at = [], 0       # Their numbers in it, and which is on
        self._song = None           # That one, while songs play rather than a station
        self._turn = 0              # Goes up with every song, so late answers about another one are left alone
        self._paused = False
        self._missed = 0
        self._reached.connect(self._open_song)
        self._covered.connect(lambda turn, cover: turn == self._turn and self._song and self.changed.emit({'image': QUrl.fromLocalFile(cover).toString()}))
        self._position, self._moved, self._began = 0, 0.0, 0.0
        self.volume = self._read_volume()
        self._tick = QTimer(self)
        self._tick.timeout.connect(self.look)
        self._save_soon = QTimer(self, singleShot=True, interval=1000)      # A drag changes it many times
        self._save_soon.timeout.connect(self._save)

    def start(self):
        """Get the player ready. Without the libraries or an output this machine isn't in the list."""
        try:
            self._player = Player(self._broken, self._ended, self._outputs_changed)
        except ImportError as e:
            logger.warning(f"No sound on this machine: {e}")
            return
        self._player.set_volume(self.volume)
        self._outputs_changed()

    def device(self) -> Device:
        """How it looks before anything plays."""
        return Device(HERE, NAME, kind="speaker", volume=self.volume)

    def _outputs_changed(self):
        there = self._player.has_output()
        if not there:
            self.stop()
        self.changed.emit({'online': there})

    # -- volume --------------------------------------------------------------
    def _read_volume(self) -> int:
        try:
            with open(self._path) as f:
                return max(0, min(100, int(json.load(f)['volume'])))
        except (OSError, ValueError, TypeError, KeyError):
            return FIRST_VOLUME

    def _save(self):
        try:
            write_private(self._path, {'volume': self.volume})
        except OSError as e:
            logger.warning(f"Couldn't keep the volume: {e}")

    def set_volume(self, level: int):
        """level: 0 to 100, within the volume of the system."""
        self.volume = level
        self._set_loudness()
        self._save_soon.start()

    def soften(self, on: bool):
        """Make room for the voice; the volume people chose stays."""
        self._soft = on
        self._set_loudness()

    def _set_loudness(self):
        if self._player:
            self._player.set_volume(round(self.volume * SOFTER) if self._soft else self.volume)

    # -- radio ---------------------------------------------------------------
    def play(self, name: str, url: str):
        """Play this station instead of what is on."""
        if not self._player:
            return
        self._station, self._wanted, self._heard, self._tries = (name, url), True, False, 0
        self._leave_songs()
        self.changed.emit(NOTHING | {'starting': name})
        self._open()
        self._tick.start(500)

    def resume(self):
        """On with the song that was held, or the last station or song once more."""
        if self._paused:
            self._paused, self._moved = False, self._clock()
            self._player.go_on()
            self.changed.emit({'state': "PLAYING"})
        elif self._songs:
            self._play_song(self._at)
        elif self._station:
            self.play(*self._station)
        else:
            self.failed.emit("Choose a station first")

    def stop(self):
        """Silence; also gives up a start."""
        self._wanted, self._again, self._song, self._paused = False, None, None, False
        self._turn += 1
        self._tick.stop()
        if self._player:
            self._player.close()
        self.changed.emit(NOTHING)

    # -- people's own music --------------------------------------------------
    def play_songs(self, songs: list[int], at: int = 0):
        """Play these one after the other, beginning with this one. Numbers from the library."""
        if self._player and songs:
            self._songs, self._missed = list(songs), 0
            self._play_song(at)

    def pause(self):
        """Hold the song; radio can't be held."""
        if self._song and not self._paused:
            self._paused = True
            self._player.pause()
            self.changed.emit({'state': "PAUSED"})

    def next(self):
        """The song after this one. After the last one it is over."""
        if not self._song:
            return
        if self._at + 1 < len(self._songs):
            self._play_song(self._at + 1)
        else:
            self._at = 0
            self.stop()

    def previous(self):
        """The song before; well into a song, that one from the start."""
        if self._song:
            self._play_song(self._at if self._position > AGAIN_MS else max(0, self._at - 1))

    def _leave_songs(self):
        self._songs, self._song, self._paused = [], None, False
        self._turn += 1

    def _play_song(self, at: int):
        self._at, song = at, self.library.song(self._songs[at]) if self.library else None
        self._turn += 1
        self._player.close()
        self._wanted, self._again, self._paused = True, None, False
        self._position, self._moved = 0, self._clock()
        self._tick.start(500)
        if not song:        # Gone from the index meanwhile
            self._song = None
            self._miss("That song is gone")
            return
        self._song = song
        self.changed.emit(NOTHING | {'app': "Music", 'state': "BUFFERING", 'title': song.title, 'artist': song.about, 'song': song.id,
                                     'can_pause': True, 'can_skip': True})
        threading.Thread(target=self._reach, args=(self._turn, song), name="song", daemon=True).start()

    def _reach(self, turn: int, song):
        """On a thread of its own: a drive that is off can hold up whoever asks it something for a minute."""
        with contextlib.suppress(RuntimeError):         # The dashboard left meanwhile
            try:
                with open(song.path, "rb") as f:
                    there = bool(f.read(1))
            except OSError:
                there = False
            self._reached.emit(turn, there)
            cover = self.library.cover(song.id) if there else None
            if cover:
                self._covered.emit(turn, cover)

    def _open_song(self, turn: int, there: bool):
        if turn != self._turn or not self._song:
            return
        if not there:
            self._broken()
            return
        self._moved = self._clock()
        self._player.open(self._song.path)
        if self._paused:
            self._player.pause()

    def _ended(self):
        if self._song and self._position:
            self.next()
        else:
            self._broken()

    def _miss(self, message: str):
        """One that doesn't play is passed over; a few in a row means the drive is away."""
        self._missed += 1
        logger.warning(f"A song didn't play on {NAME}")
        if self._missed >= MOST_MISSED:
            self.stop()
            self.failed.emit("Your music can't be reached. Is the drive on?")
        elif self._at + 1 < len(self._songs):
            self._play_song(self._at + 1)
        else:
            self.stop()
            self.failed.emit(message)

    def close(self):
        """The dashboard is leaving."""
        self.stop()
        if self._save_soon.isActive():
            self._save_soon.stop()
            self._save()

    def _open(self):
        self._again, self._position, self._moved = None, 0, self._clock()
        self._player.open(self._station[1])

    def look(self):
        """Does it go on? Qt says a stream plays long after its server went away, so only the position counts."""
        now = self._clock()
        if not self._wanted or self._paused:
            return
        if self._again is not None:
            if now >= self._again:
                self._open()
            return
        position = self._player.position()
        if position > self._position:
            if not self._position:
                self._plays(now)
            elif now - self._began >= STEADY_S:
                self._tries = 0
            self._position, self._moved = position, now
        elif now - self._moved >= (STALL_S if self._position else START_S):
            self._broken()

    def _plays(self, now: float):
        if self._song:
            self._missed = 0
            self.changed.emit({'state': "PLAYING"})
            return
        name = self._station[0]
        if not self._heard:
            logger.info(f"{name} plays on {NAME}")
        self._heard, self._began = True, now
        self.changed.emit({'app': "Radio", 'state': "PLAYING", 'title': name, 'image': LOGOS.get(name) or "", 'starting': ""})

    def _broken(self):
        if not self._wanted or self._again is not None:
            return
        if self._song:
            self._miss(f"{self._song.title} can't be played")
            return
        name = self._station[0]
        if self._tries == len(PAUSES):
            logger.warning(f"{name} gave up on {NAME}")
            self.stop()
            self.failed.emit(f"{name} dropped out on {NAME}" if self._heard else f"{name} didn't start on {NAME}. Try once more.")
            return
        self._player.close()
        self._again = self._clock() + PAUSES[self._tries]
        self._tries += 1
        if self._heard:
            self.changed.emit({'state': "BUFFERING"})
