"""
The speaker of this machine itself: radio through whatever is plugged into it.

It stands among the cast devices, and CastHub passes on what is asked of it. Unlike those it runs on the
screen's thread, where Qt's player lives; nothing in it waits for the network.
"""

import json
import logging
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
NOTHING = {'app': "", 'state': "", 'title': "", 'image': "", 'starting': ""}


class Player:
    """Qt's player on the system's own output. Imported only here, as not every machine has the libraries for sound."""

    def __init__(self, on_broken, on_outputs):
        from PyQt6.QtMultimedia import QAudio, QAudioOutput, QMediaDevices, QMediaPlayer
        self._loudness = lambda level: QAudio.convertVolume(
            level / 100, QAudio.VolumeScale.LogarithmicVolumeScale, QAudio.VolumeScale.LinearVolumeScale)
        self._devices = QMediaDevices()
        self._output = QAudioOutput()
        self._player = QMediaPlayer()
        self._player.setAudioOutput(self._output)
        invalid = QMediaPlayer.MediaStatus.InvalidMedia, QMediaPlayer.MediaStatus.EndOfMedia
        self._player.mediaStatusChanged.connect(lambda status: status in invalid and on_broken())

        def outputs_changed():
            self._output.setDevice(QMediaDevices.defaultAudioOutput())      # It doesn't follow by itself
            on_outputs()
        self._devices.audioOutputsChanged.connect(outputs_changed)

    def has_output(self) -> bool:
        """Whether this machine can make a sound at all."""
        return bool(self._devices.audioOutputs())

    def open(self, url: str):
        """Start fetching, and play as soon as there is something."""
        self._player.setSource(QUrl(url))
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
    """Plays one station, and tries again when it drops out. changed carries the new values of its Device."""

    changed = pyqtSignal(dict)
    failed = pyqtSignal(str)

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
        self._position, self._moved, self._began = 0, 0.0, 0.0
        self.volume = self._read_volume()
        self._tick = QTimer(self)
        self._tick.timeout.connect(self.look)
        self._save_soon = QTimer(self, singleShot=True, interval=1000)      # A drag changes it many times
        self._save_soon.timeout.connect(self._save)

    def start(self):
        """Get the player ready. Without the libraries or an output this machine isn't in the list."""
        try:
            self._player = Player(self._broken, self._outputs_changed)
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
        self.changed.emit(NOTHING | {'starting': name})
        self._open()
        self._tick.start(500)

    def resume(self):
        """The last station once more."""
        if self._station:
            self.play(*self._station)
        else:
            self.failed.emit("Choose a station first")

    def stop(self):
        """Silence; also gives up a start."""
        self._wanted, self._again = False, None
        self._tick.stop()
        if self._player:
            self._player.close()
        self.changed.emit(NOTHING)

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
        if not self._wanted:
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
        name = self._station[0]
        if not self._heard:
            logger.info(f"{name} plays on {NAME}")
        self._heard, self._began = True, now
        self.changed.emit({'app': "Radio", 'state': "PLAYING", 'title': name, 'image': LOGOS.get(name) or "", 'starting': ""})

    def _broken(self):
        if not self._wanted or self._again is not None:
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
