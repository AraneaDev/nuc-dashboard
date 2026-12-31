"""
The voice: says reminders, the briefing, a finished timer and urgent alerts through this machine's speaker.

It only repeats what the screen shows already, so nothing is lost when it can't speak. Making a sentence takes about as
long as saying it, or longer; what can be known ahead is therefore made ahead. What it says in the same words each time
(lines.py) is kept for good, anything else for a day. The work is done by
scripts/speak.py in a process of its own, or by another machine that speaks the usual web format for speech.
"""

import hashlib
import json
import logging
import os
import random
import re
import subprocess
import threading
import time
import wave
from collections import deque
from concurrent.futures import ThreadPoolExecutor

import requests
from PyQt6.QtCore import QObject, QTimer, QUrl, pyqtSignal

import speaker
import voices
from lines import FIXED, SAMPLE, ways
from options import value_of

logger = logging.getLogger(__name__)

SCRIPT = os.path.join(os.path.dirname(__file__), '..', 'scripts', 'speak.py')
LONGEST = 900           # Characters
MAKE_WAIT_S = 180       # For one text, on a slow machine
SERVER_WAIT_S = 60
MOST_SOUND = 30_000_000     # Bytes from another machine
IDLE_MS = 120_000       # Then the process ends, and its memory is free again
STALE_S = 180           # News that waited longer isn't said any more
KEPT_S, LINES_KEPT_S = 24 * 3600, 30 * 24 * 3600      # The second since a line was last expected
LONGEST_PLAY_S = 150
TAIL_MS = 400           # After the end: the loudspeaker is a little behind, and stopping cuts off what it still has
LEAVING_S = 60          # A reboot also stops the dashboard: one goodbye is enough
ANSWER_AGAIN_S = 20     # Someone who does five things in a row needn't hear five answers


def speakable(text: str) -> str:
    """Written text as it should sound."""
    text = re.sub(r"https?://\S+", "a link", text)
    text = re.sub(r"\s*°\s*[CF]?(?![A-Za-z])", " degrees", text).replace("%", " percent").replace("&", " and ")
    text = re.sub(r"[*_`#|<>\[\]{}~^\\]", " ", text)
    text = re.sub(r"(?<=\w)-(?=\w)", " ", text)
    text = "".join(c for c in text if c.isprintable() and ord(c) < 0x2E80 or c.isspace())     # No emoji or box drawing
    return " ".join(text.split())[:LONGEST]


class Engine:
    """The process that makes the sound. Used by one thread, except for stop()."""

    def __init__(self, folder: str):
        self._folder, self._process = folder, None

    def make(self, one: voices.Chosen, text: str, path: str):
        """Write a wav file; raises when it doesn't work."""
        if not self._process or self._process.poll() is not None:
            self._process = subprocess.Popen([voices.python_of(self._folder), SCRIPT], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                             stderr=subprocess.DEVNULL, text=True, cwd=self._folder)
        process = self._process
        late = threading.Timer(MAKE_WAIT_S, process.kill)
        late.start()
        try:
            process.stdin.write(json.dumps({**voices.job(one, self._folder), 'text': text, 'to': path}) + "\n")
            process.stdin.flush()
            answer = process.stdout.readline()
        finally:
            late.cancel()
        if not answer:
            self.stop()
            raise RuntimeError("the process for the voice ended")
        if 'error' in json.loads(answer):
            raise RuntimeError(json.loads(answer)['error'])

    def stop(self):
        """End it; the next text starts it again."""
        process, self._process = self._process, None
        if process and process.poll() is None:
            process.kill()
            process.wait(5)


def ask_server(one: voices.Chosen, text: str, path: str, post=requests.post):
    """Have another machine speak, in the format that OpenAI began and most speech servers understand."""
    url = one.server if one.server.endswith("/audio/speech") else f"{one.server.removesuffix('/v1')}/v1/audio/speech"
    with post(url, json={'model': "tts-1", 'input': text, 'voice': one.voice, 'response_format': "wav"}, timeout=SERVER_WAIT_S,
              stream=True, allow_redirects=False) as answer:
        if answer.status_code != 200:
            raise RuntimeError(f"it answered {answer.status_code}")
        sound = b""
        for piece in answer.iter_content(1 << 16):
            sound += piece
            if len(sound) > MOST_SOUND:
                raise RuntimeError("it sent too much")
    if sound[:4] != b"RIFF":
        raise RuntimeError("it didn't send a wav file")
    with open(os.open(path + ".part", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'wb') as f:
        f.write(sound)
    os.replace(path + ".part", path)


class Voice(QObject):
    """What is said, in turn. Runs on the thread of the screen; making the sound happens elsewhere."""

    changed = pyqtSignal()          # Its settings, or how far it is
    _made = pyqtSignal(str, str)    # A file, and what went wrong or nothing

    def __init__(self, config, hub, quiet, load, parent=None, folder: str | None = None):
        """hub: the CastHub, whose radio gets softer; quiet: whether nobody is up; load(work, then, failed) runs on another thread."""
        super().__init__(parent)
        self._config, self._hub, self._quiet, self._load = config, hub, quiet, load
        self.folder = folder or voices.FOLDER
        self._sounds = os.path.join(self.folder, 'said')
        self._lines = os.path.join(self.folder, 'lines')
        self._expected: list[str | tuple] = list(FIXED)
        self._known: dict[str, None] = {}           # The lines to have ready, in order: every way to say each of those
        self._last_way: dict[tuple, str] = {}       # So the same words don't come twice in a row
        self._answered = -ANSWER_AGAIN_S            # When
        self._to_make: deque[str] = deque()         # Those that aren't there yet
        self._go_on = None          # What waits for the last words
        self._left = -LEAVING_S     # When it said them
        self._engine = Engine(self.folder)
        self._jobs = ThreadPoolExecutor(1, thread_name_prefix="voice")
        self._making: set[str] = set()
        self._waiting: deque[tuple[str, str, float]] = deque()      # File, kind and when it was asked for
        self._playing = ""          # The kind of what sounds now
        self._player = None
        self._closed = False
        self.busy, self.problem = "", ""        # What it is fetching; what went wrong last
        self._made.connect(self._ready)
        self._learn()
        self._over = QTimer(self, singleShot=True)      # In case the end never comes
        self._over.timeout.connect(self._played)
        self._idle = QTimer(self, singleShot=True, interval=IDLE_MS)
        self._idle.timeout.connect(lambda: self._jobs.submit(self._engine.stop))

    # -- settings --------------------------------------------------------------------
    def _value(self, key: str):
        return value_of(self._config, f"voice.{key}")

    @property
    def chosen(self) -> voices.Chosen:
        """The voice from the settings."""
        return voices.chosen(self._value('engine'), self._value('voice'), self._value('server'), self.folder)

    @property
    def ready(self) -> bool:
        """Whether what it needs is there."""
        return voices.ready(self.chosen, self.folder)

    @property
    def enabled(self) -> bool:
        """Someone wants a voice, muted or not."""
        return self._value('enabled')

    @property
    def on(self) -> bool:
        """Whether it would speak now, apart from the night."""
        return self.enabled and not self._value('muted') and self.ready and not self._closed

    @property
    def appointments(self) -> bool:
        """Whether anyone in the room may hear them."""
        return self._value('appointments')

    @property
    def state(self) -> str:
        """How it stands, in words."""
        if self.busy:
            return self.busy
        if self.problem:
            return self.problem
        if not self.ready:
            return "Give the address of the other machine" if self.chosen.engine == 'server' else "Not downloaded yet"
        name = f"{self._value('name')} ({self.chosen.name})" if self._value('name') else self.chosen.name
        making = f". Lines still to make: {len(self._to_make)}" if self._to_make else ""
        return ("Ready" if not self.enabled else "Muted" if self._value('muted') else "On") + f": {name}{making}"

    def refresh(self):
        """The settings changed, or a minute went by."""
        if not self.on:         # A sample plays on: it is for hearing one before turning it on
            self._waiting = deque(w for w in self._waiting if w[1] == 'sample')
            if self._playing not in ("", 'sample'):
                self._played()
        self._stock_up()
        if self._player:
            self._player.set_volume(self._value('volume'))
        self.changed.emit()

    def install(self):
        """Fetch what the chosen voice needs, in the background."""
        if self.busy:
            return
        one = self.chosen

        def say(text):
            self.busy = text
            self.changed.emit()     # From the other thread; Qt brings it over

        def done(problem=""):
            self.busy, self.problem = "", problem
            self.refresh()
        say("Fetching the voice…")
        self.problem = ""
        self._load(lambda: voices.install(one, self.folder, say), lambda _: done(),
                   lambda _error: done("That didn't work. Is there internet? The log says more."))

    # -- speaking ----------------------------------------------------------------------
    def _file(self, text: str) -> str:
        one = self.chosen
        told = "|".join((one.engine, one.voice, one.server, text))
        return os.path.join(self._lines if text in self._known else self._sounds, hashlib.sha256(told.encode()).hexdigest()[:32] + ".wav")

    def prepare(self, text: str):
        """Make it now, to say it later without waiting."""
        if self.on:
            self._make(speakable(text))

    def keep(self, texts: list[str | tuple]):
        """The lines to have ready for good, the most likely ones first. Call it again when they may have changed."""
        self._expected = list(texts)
        self._stock_up()

    def _stock_up(self):
        self._learn()
        self._to_make.clear()
        for text in self._known if self.on else ():
            path = self._file(text)
            if not os.path.exists(path):
                self._to_make.append(text)
            elif time.time() - os.path.getmtime(path) > KEPT_S:
                os.utime(path)      # Still expected
        self._make_next_line()

    def _learn(self):
        name = self._value('name')
        self._known = dict.fromkeys(t for line in self._expected for t in map(speakable, ways(line, name)) if t)

    def _way(self, line: str | tuple) -> str:
        """One way to say this: not the last one, and if possible one that is there already."""
        found = [speakable(w) for w in ways(line, self._value('name'))]
        if isinstance(line, str) or len(found) == 1:
            return found[0]
        there = [w for w in found if os.path.exists(self._file(w))] or found[:1]
        chosen = random.choice([w for w in there if w != self._last_way.get(line)] or there)
        self._last_way[line] = chosen
        return chosen

    def _make_next_line(self):
        """One at a time and only when nothing else is made, so news never waits for more than one of them."""
        if self._to_make and not self._making and self.on:
            self._make(self._to_make.popleft())
            self.changed.emit()

    def last_words(self, line: str | tuple, go_on):
        """Say it before the machine or the dashboard goes, then call go_on. When it can't be said at once, nobody waits for it."""
        if self._go_on:
            return      # Already leaving
        text = self._way(line)
        if not self.on or self._quiet() or time.monotonic() - self._left < LEAVING_S or not os.path.exists(self._file(text)):
            go_on()
            return
        self.stop()
        self._go_on, self._left = go_on, time.monotonic()
        self._line_up(text, 'last')
        if self._playing != 'last':     # No loudspeaker
            self._leave()

    def first_in(self, seconds: float) -> bool:
        """Whether nobody asked this for so long. It counts across restarts."""
        mark = os.path.join(self.folder, 'greeted')
        if os.path.exists(mark) and time.time() - os.path.getmtime(mark) < seconds:
            return False
        os.makedirs(self.folder, mode=0o700, exist_ok=True)
        with open(mark, 'w'):
            return True

    def _leave(self):
        go_on, self._go_on = self._go_on, None
        if go_on:
            go_on()

    def answer(self, line: tuple, at_night: bool = False):
        """A short word that something arrived. Only at once, not over anything else, and not time after time."""
        if not self.on or self._playing or self._waiting or time.monotonic() - self._answered < ANSWER_AGAIN_S:
            return
        text = self._way(line)
        if os.path.exists(self._file(text)) and (at_night or not self._quiet()):
            self._answered = time.monotonic()
            self._line_up(text, 'answer')

    def say(self, line: str | tuple, kind: str, at_night: bool = False):
        """kind: what it is about, for stop(). At night only what someone asked for then."""
        if self.on and (at_night or not self._quiet()):
            self._line_up(self._way(line), kind)

    def sample(self):
        """Let someone hear the chosen voice, also while it is off."""
        if self.ready and not self._closed:
            self.stop()
            self._line_up(ways(SAMPLE, self._value('name'))[0], 'sample')

    def stop(self, kind: str = ""):
        """Be silent about this, or altogether."""
        self._waiting = deque(w for w in self._waiting if kind and w[1] != kind)
        if self._playing and kind in ("", self._playing):
            self._played()

    def close(self):
        """The dashboard is leaving."""
        self._closed, self._go_on = True, None
        self.stop()
        self._idle.stop()
        self._jobs.shutdown(wait=False, cancel_futures=True)
        self._engine.stop()

    def _line_up(self, text: str, kind: str):
        text = speakable(text)
        if text:
            self._waiting.append((self._make(text), kind, time.monotonic()))
            self._next()

    def _make(self, text: str) -> str:
        path = self._file(text)
        if os.path.exists(path):
            os.utime(path)      # Still in use
        elif path not in self._making:
            self._making.add(path)
            self._idle.stop()
            self._jobs.submit(self._work, self.chosen, text, path)
        return path

    def _work(self, one: voices.Chosen, text: str, path: str):
        """On the thread for jobs."""
        problem = ""
        try:
            for folder in (self._sounds, self._lines):
                os.makedirs(folder, mode=0o700, exist_ok=True)
            self._tidy()
            if one.engine == 'server':
                ask_server(one, text, path)
            else:
                self._engine.make(one, text, path)
        except Exception as e:
            # Not what a request holds: that would put the text in the log
            logger.warning(f"The voice couldn't speak: {type(e).__name__}" + (f": {e}" if isinstance(e, RuntimeError) else ""))
            problem = "The other machine didn't answer" if one.engine == 'server' else "The voice didn't work. The log says more."
        if not self._closed:
            self._made.emit(path, problem)

    def _tidy(self):
        for folder, longest in ((self._sounds, KEPT_S), (self._lines, LINES_KEPT_S)):
            for name in os.listdir(folder):
                path = os.path.join(folder, name)
                if time.time() - os.path.getmtime(path) > longest:
                    os.remove(path)

    def _ready(self, path: str, problem: str):
        self._making.discard(path)
        if not self._making:
            self._idle.start()
        if problem:
            self._waiting = deque(w for w in self._waiting if w[0] != path)
            self._to_make.clear()       # Until the next look
        if problem != self.problem:
            self.problem = problem
            self.changed.emit()
        self._next()
        self._make_next_line()

    def _next(self):
        """Say the first one in line, once it is made."""
        while self._waiting and not self._playing:
            path, kind, asked = self._waiting[0]
            if time.monotonic() - asked > STALE_S:
                self._waiting.popleft()
            elif path in self._making:
                return
            else:
                self._waiting.popleft()
                self._play(path, kind)

    def _play(self, path: str, kind: str):
        if not self._player:
            try:
                self._player = speaker.Player(self._ended, self._ended, lambda: None)
            except ImportError as e:
                logger.warning(f"No sound on this machine: {e}")
                self._waiting.clear()
                return
        if not self._player.has_output() or not os.path.exists(path):
            return
        self._playing = kind
        self._hub.soften(True)
        self._player.set_volume(self._value('volume'))
        self._player.open(QUrl.fromLocalFile(path).toString())
        self._over.start(int((self._length(path) + 5) * 1000))

    @staticmethod
    def _length(path: str) -> float:
        """Seconds. Another machine may not know how much it was going to send."""
        try:
            with wave.open(path) as f:
                return min(LONGEST_PLAY_S, f.getnframes() / f.getframerate())
        except (wave.Error, EOFError, OSError, ZeroDivisionError):
            return LONGEST_PLAY_S

    def _ended(self):
        if self._playing:
            self._over.start(TAIL_MS)

    def _played(self):
        self._over.stop()
        ended, self._playing = self._playing, ""
        self._player.close()
        self._next()
        if not self._playing:
            self._hub.soften(False)
        if ended == 'last':
            self._leave()
