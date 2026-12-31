"""
Hearing: what someone says to their phone, as text. A model on this machine does it, and no sound is ever written to a file.

Off by default. What it needs lands in ~/.nuc-dashboard/hearing, with Python packages of its own. The model takes two
gigabytes of memory, so it only stays there while someone uses it.
"""

import base64
import json
import logging
import os
import subprocess
import threading

from PyQt6.QtCore import QObject, pyqtSignal

import voices
from files import kept
from options import value_of
from pagebook import Refused

logger = logging.getLogger(__name__)

FOLDER = kept("hearing")
SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts', 'listen.py')
PACKAGES = "onnx-asr==0.14.0 onnxruntime==1.32.0"
FILES = "https://huggingface.co/istupakov/parakeet-tdt-0.6b-v3-onnx/resolve/14bad591109f9512ad41f964d38c55b3c5d4a67e/"
SUMS = {
    'encoder-model.int8.onnx': "9aae7296cc0207f48dab8f983a8a359ec21cf7bdc224d0e70af1a817681cc441",
    'decoder_joint-model.int8.onnx': "4a4a463225c6fb65618ce2d26b4a38e825a372a170b7dcbc1cd23a3e6d6dc5b0",
    'vocab.txt': "d58544679ea4bc6ac563d1f545eb7d474bd6cfa467f0a6e2c1dc1c7d37e3c35d",
    'config.json': "eaab520009b972fb278a2ecdadb80661031aac7d14cda8b23b6a89eefe1ddd1c",
}
RATE = 16000                    # Samples a second, of two bytes
LONGEST = 30 * RATE * 2         # What a phone may send
SHORTEST = RATE * 2 * 3 // 10   # Less is a tap, not a word
WAIT_S = 40                     # Also the first time, when the model still has to be loaded
IDLE_S = 300                    # After this long without a word the model leaves the memory


class Hearing(QObject):
    """wake(), write_down() and close() may be called from any thread; the rest belongs to the screen."""

    changed = pyqtSignal()

    def __init__(self, config, load, parent=None, folder: str | None = None):
        """load(work, then, failed) runs something on another thread."""
        super().__init__(parent)
        self._config, self._load = config, load
        self.folder = folder or FOLDER
        self._process = None
        self._turn = threading.Lock()       # One at a time
        self._rest: threading.Timer | None = None
        self._closed = False
        self.busy, self.problem = "", ""

    # -- settings ----------------------------------------------------------------------
    @property
    def _marker(self) -> str:
        return os.path.join(self.folder, 'env', f".{PACKAGES.replace(' ', '-')}")

    @property
    def ready(self) -> bool:
        """Whether what it needs is there."""
        return os.path.exists(self._marker) and all(os.path.exists(os.path.join(self.folder, 'model', name)) for name in SUMS)

    @property
    def enabled(self) -> bool:
        """Someone wants it."""
        return bool(value_of(self._config, 'hearing.enabled'))

    @property
    def on(self) -> bool:
        """Whether phones can talk to it now."""
        return self.enabled and self.ready and not self._closed

    @property
    def state(self) -> str:
        """How it stands, in words."""
        return self.busy or self.problem or ("Not downloaded yet" if not self.ready else "On" if self.enabled else "Ready")

    def refresh(self):
        """The settings changed."""
        if not self.enabled:
            threading.Thread(target=self._leave, daemon=True).start()
        self.changed.emit()

    def install(self):
        """Fetch what it needs, in the background."""
        if self.busy:
            return

        def say(text):
            self.busy = text
            self.changed.emit()     # From the other thread; Qt brings it over

        def done(problem=""):
            self.busy, self.problem = "", problem
            self.refresh()

        def work():
            os.makedirs(self.folder, mode=0o700, exist_ok=True)
            if not os.path.exists(self._marker):
                voices.add_packages(self.folder, PACKAGES, self._marker)
            for name, told in SUMS.items():
                path = os.path.join(self.folder, 'model', name)
                if not os.path.exists(path):
                    say("Downloading 670 MB…")
                    voices.fetch(path, FILES + name, told)
            logger.info("Speech from phones can be understood now")
        self.problem = ""
        say("Installing the packages…")
        self._load(work, lambda _: done(), lambda _error: done("That didn't work. The log says more"))

    # -- hearing -------------------------------------------------------------------------
    def wake(self):
        """Someone is about to talk: load the model meanwhile."""
        if self.on and not self._turn.locked():
            threading.Thread(target=self._wake, daemon=True).start()

    def _wake(self):
        try:
            with self._turn:
                self._ask({})
        except (RuntimeError, OSError, ValueError) as e:
            logger.warning(f"The model for speech doesn't start: {e}")

    def write_down(self, sound: bytes) -> str:
        """What was said, "" when there were no words. Takes about a second; Refused when it can't."""
        if not self.on:
            raise Refused("Talking to the dashboard is off. Turn it on in Settings, Assistant, Voice.")
        if len(sound) < SHORTEST:
            return ""
        try:
            with self._turn:
                return self._ask({'sound': base64.b64encode(sound[:len(sound) // 2 * 2]).decode()}).get('text', "").strip()
        except (RuntimeError, OSError, ValueError) as e:
            logger.warning(f"Speech wasn't understood: {e}")
            raise Refused("That didn't work. The log on the dashboard says more.") from None

    def _ask(self, job: dict) -> dict:
        if self._closed:
            raise RuntimeError("the dashboard closes")
        if not self._process or self._process.poll() is not None:
            self._process = subprocess.Popen([voices.python_of(self.folder), SCRIPT, os.path.join(self.folder, 'model')], stdin=subprocess.PIPE,
                                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, cwd=self.folder)
        process = self._process
        late = threading.Timer(WAIT_S, process.kill)
        late.start()
        try:
            process.stdin.write(json.dumps(job) + "\n")
            process.stdin.flush()
            answer = process.stdout.readline()
        finally:
            late.cancel()
        self._rest_later()
        if not answer:
            raise RuntimeError("the process for speech ended")
        answer = json.loads(answer)
        if 'error' in answer:
            raise RuntimeError(answer['error'])
        return answer

    def _rest_later(self):
        if self._rest:
            self._rest.cancel()
        self._rest = threading.Timer(IDLE_S, self._leave)
        self._rest.daemon = True
        self._rest.start()

    def _leave(self):
        """Out of the memory; the next word brings it back."""
        with self._turn:
            self._stop()

    def _stop(self):
        process, self._process = self._process, None
        if process and process.poll() is None:
            process.kill()
            process.wait(5)

    def close(self):
        """The dashboard ends."""
        self._closed = True
        if self._rest:
            self._rest.cancel()
        self._stop()
