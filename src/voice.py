"""
The voice: says reminders, the briefing, a finished timer and urgent alerts through this machine's speaker.

It only repeats what the screen shows already, answers in the chat included, so nothing is lost when it can't speak. Making a sentence takes about as
long as saying it, or longer; what can be known ahead is therefore made ahead and kept for a day. The work is done by
scripts/speak.py in a process of its own, or by another machine that speaks the usual web format for speech.
"""

import hashlib
import json
import logging
import os
import re
import subprocess
import textwrap
import threading
import time
import wave
from collections import deque
from concurrent.futures import ThreadPoolExecutor

import requests
from PyQt6.QtCore import QObject, QTimer, QUrl, pyqtSignal

import speaker
import voices
from options import value_of

logger = logging.getLogger(__name__)

SCRIPT = os.path.join(os.path.dirname(__file__), '..', 'scripts', 'speak.py')
TIMER_OVER = "Your timer is done."
SAMPLE = "Good morning. This is how I sound when I read you the briefing."
LONGEST = 900           # Characters
MAKE_WAIT_S = 180       # For one text, on a slow machine
SERVER_WAIT_S = 60
MOST_SOUND = 30_000_000     # Bytes from another machine
IDLE_MS = 120_000       # Then the process ends, and its memory is free again
STALE_S = 180           # News that waited longer isn't said any more
KEPT_S = 24 * 3600
LONGEST_PLAY_S = 150
AHEAD = 2               # Sentences of an answer made while one sounds
SENTENCE, ONE_BREATH = 60, 300      # Characters: shorter ones go together, longer ones are cut
START_OF_ANSWER = 280   # About as much as it reads by itself


def speakable(text: str, longest: int | None = LONGEST) -> str:
    """Written text as it should sound."""
    text = re.sub(r"https?://\S+", "a link", text)
    text = re.sub(r"\s*°\s*[CF]?(?![A-Za-z])", " degrees", text).replace("%", " percent").replace("&", " and ")
    text = re.sub(r"[*`]", "", text)
    text = re.sub(r"[_#|<>\[\]{}~^\\]", " ", text)
    text = re.sub(r"(?<=\w)-(?=\w)", " ", text)
    text = "".join(c for c in text if c.isprintable() and ord(c) < 0x2E80 or c.isspace())     # No emoji or box drawing
    return " ".join(text.split())[:longest]


def sentences(text: str, start_only: bool = False) -> list[str]:
    """An answer in Markdown as pieces to say one by one, without code, tables and addresses."""
    text = re.sub(r"```.*?(```|\Z)", "\n\n", text, flags=re.S)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"<?https?://[^\s>]+>?", "", text)
    blocks, fresh = [], True
    for row in text.split("\n"):
        begins = re.match(r"\s*(#+|[-*+]|\d+[.)])\s+", row)
        row = row.strip()
        if not row or row.startswith("|") or re.fullmatch(r"[-*_=\s]+", row):
            fresh = True
            continue
        row = re.sub(r"^(#+|[-*+])\s+", "", row)
        if fresh or begins:
            blocks.append(row)
        else:
            blocks[-1] += " " + row
        fresh = bool(begins and begins[1].startswith("#"))
    pieces = []
    for block in blocks:
        block = speakable(block, None)
        if not re.search(r"\w", block):
            continue
        block += "" if block[-1] in ".!?:;" else "."
        waiting = ""
        for part in re.split(r"(?<=[^\d\s][.!?])\s+(?=[A-Z0-9\"“‘'(])", block):
            waiting = f"{waiting} {part}".strip()
            if len(waiting) >= SENTENCE or not pieces:      # The first one alone, to begin soon
                pieces += textwrap.wrap(waiting, ONE_BREATH)
                waiting = ""
        pieces += [waiting] if waiting else []
    if start_only:
        upto = next((i for i in range(1, len(pieces)) if sum(map(len, pieces[:i + 1])) > START_OF_ANSWER), len(pieces))
        return pieces[:upto]
    return pieces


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
        self._engine = Engine(self.folder)
        self._jobs = ThreadPoolExecutor(1, thread_name_prefix="voice")
        self._making: set[str] = set()
        self._waiting: deque[tuple[str, str, float]] = deque()      # File, kind and when it was asked for
        self._playing = ""          # The kind of what sounds now
        self._path = ""             # And its file
        self._soft = False          # Whether the radio is softer for it
        self.reading = 0            # The answer in the chat it reads, by its number
        self._to_read: deque[str] = deque()         # What is still to come of it
        self._fleeting: set[str] = set()            # Files of the chat, which are gone once they were said
        self._player = None
        self._closed = False
        self.busy, self.problem = "", ""        # What it is fetching; what went wrong last
        self._made.connect(self._ready)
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
    def quiet(self) -> bool:
        """Whether nobody is up, so only what someone asks for may sound."""
        return self._quiet()

    @property
    def state(self) -> str:
        """How it stands, in words."""
        if self.busy:
            return self.busy
        if self.problem:
            return self.problem
        if not self.ready:
            return "Give the address of the other machine" if self.chosen.engine == 'server' else "Not downloaded yet"
        return ("Ready" if not self.enabled else "Muted" if self._value('muted') else "On") + f": {self.chosen.name}"

    def refresh(self):
        """The settings changed, or a minute went by."""
        if not self.on:         # A sample plays on: it is for hearing one before turning it on
            self._stop_reading()
            self._waiting = deque(w for w in self._waiting if w[1] == 'sample')
            if self._playing not in ("", 'sample'):
                self._played()
            self._tidy_up()
        self.prepare(TIMER_OVER)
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
        return os.path.join(self._sounds, hashlib.sha256(told.encode()).hexdigest()[:32] + ".wav")

    def prepare(self, text: str):
        """Make it now, to say it later without waiting."""
        if self.on:
            self._make(speakable(text))

    def say(self, text: str, kind: str, at_night: bool = False):
        """kind: what it is about, for stop(). At night only what someone asked for then."""
        if self.on and (at_night or not self._quiet()):
            self._line_up(text, kind)

    def sample(self):
        """Let someone hear the chosen voice, also while it is off."""
        if self.ready and not self._closed:
            self.stop()
            self._line_up(SAMPLE, 'sample')

    def read(self, text: str, number: int, start_only: bool = False):
        """Read an answer from the chat, sentence by sentence. number: which one, for `reading`."""
        self.stop('chat')
        pieces = sentences(text, start_only) if self.on else []
        if pieces:
            self.reading = number
            self._to_read.extend(pieces)
            self._next()
            self.changed.emit()

    def warm_up(self):
        """An answer is on its way that will be read: have the model loaded by then."""
        if self.on and self.chosen.engine != 'server':
            self._fleeting.add(self._file("Yes."))
            self._make("Yes.")

    def _stop_reading(self):
        self._to_read.clear()
        if self.reading:
            self.reading = 0
            self.changed.emit()

    @property
    def _in_line(self) -> int:
        """How many sentences of an answer wait."""
        return sum(w[1] == 'chat' for w in self._waiting)

    def _feed(self):
        """Have the next sentences made. Only a few, so stopping is cheap and a reminder needn't wait for them all."""
        while self._to_read and self._in_line < AHEAD:
            text = self._to_read.popleft()
            path = self._file(text)
            self._fleeting.add(path)
            self._waiting.append((path, 'chat', time.monotonic()))
            self._make(text)

    def _tidy_up(self):
        """After every change: is the answer read, may the radio be louder, and which files can go."""
        if self._soft and (self._closed or not (self._playing or self._in_line)):
            self._soft = False
            self._hub.soften(False)
        if self.reading and not (self._to_read or self._in_line or self._playing == 'chat'):
            self._stop_reading()
        for path in [p for p in self._fleeting if p != self._path and p not in self._making and all(p != w[0] for w in self._waiting)]:
            self._fleeting.discard(path)
            if os.path.exists(path):
                os.remove(path)

    def stop(self, kind: str = ""):
        """Be silent about this, or altogether."""
        if kind in ("", 'chat'):
            self._stop_reading()
        self._waiting = deque(w for w in self._waiting if kind and w[1] != kind)
        if self._playing and kind in ("", self._playing):
            self._played()
        self._tidy_up()

    def close(self):
        """The dashboard is leaving."""
        self._closed = True
        self.stop()
        self._idle.stop()
        self._jobs.shutdown(wait=False, cancel_futures=True)
        self._engine.stop()
        self._making.clear()
        self._tidy_up()

    def _line_up(self, text: str, kind: str):
        text = speakable(text)
        if text:
            # Before the rest of an answer that is being read
            self._waiting.insert(len(self._waiting) - self._in_line, (self._make(text), kind, time.monotonic()))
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
            os.makedirs(self._sounds, mode=0o700, exist_ok=True)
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
        for name in os.listdir(self._sounds):
            path = os.path.join(self._sounds, name)
            if time.time() - os.path.getmtime(path) > KEPT_S:
                os.remove(path)

    def _ready(self, path: str, problem: str):
        self._making.discard(path)
        if not self._making:
            self._idle.start()
        if problem:
            self._waiting = deque(w for w in self._waiting if w[0] != path)
            if path in self._fleeting:      # The rest wouldn't work either
                self.stop('chat')
        if problem != self.problem:
            self.problem = problem
            self.changed.emit()
        self._next()

    def _next(self):
        """Say the first one in line, once it is made."""
        self._feed()
        while self._waiting and not self._playing:
            path, kind, asked = self._waiting[0]
            if kind != 'chat' and time.monotonic() - asked > STALE_S:
                self._waiting.popleft()
            elif path in self._making:
                break
            else:
                self._waiting.popleft()
                self._play(path, kind)
                self._feed()
        self._tidy_up()

    def _play(self, path: str, kind: str):
        if not self._player:
            try:
                self._player = speaker.Player(self._ended, self._ended, lambda: None)
            except ImportError as e:
                logger.warning(f"No sound on this machine: {e}")
                self._waiting.clear()
                self._stop_reading()
                return
        if not self._player.has_output() or not os.path.exists(path):
            return
        self._playing, self._path, self._soft = kind, path, True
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
            self._over.start(0)     # Not from inside the player's own signal

    def _played(self):
        self._over.stop()
        self._playing = self._path = ""
        self._player.close()
        self._next()
