"""
What a person approved: a command that an agent wrote, with the folders it may read and how often it runs.

A yes is for exactly those three. It is kept in a file of its own, outside the settings, so no setting, undo or description of a page
can give one. What is wrong in that file allows nothing.
"""

import hashlib
import json
import logging
import math
import os
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from files import FOLDER, kept, write_private
from pagebook import time_text
from refusal import Refused

logger = logging.getLogger(__name__)

FILE = kept('approved.json')
HOME = os.path.expanduser("~")
LONGEST_FOLDER = 100
UNUSED_S, DAY_S = 30 * 86400, 86400
# Never a folder for a command, with all that is in them. What is hidden isn't either, wherever it is
CLOSED = ('/etc', '/root', '/run', '/tmp', '/var', '/proc', '/dev', '/boot')
NOT_THAT = "A command can't read {}. Choose an ordinary folder, such as /mnt/nas/Backups."


@dataclass(frozen=True)
class Ask:
    """What a yes is about. every: seconds."""

    command: str
    folders: tuple[str, ...] = ()
    every: int = 600

    @property
    def print(self) -> str:
        """The same only when all of it is the same; the order of the folders doesn't matter."""
        return hashlib.sha256(json.dumps([self.command, sorted(self.folders), self.every]).encode()).hexdigest()


def about(ask: Ask) -> str:
    """What a yes means, in the chat. The sheet says the same in parts."""
    reads = f"It can read everything in {' and '.join(ask.folders)}, hidden files too, and a script kept there can change after your yes." \
        if ask.folders else "It can't read your files."
    return " ".join(filter(None, [f"Every {time_text(ask.every)}. It can't use the network or change your files.", reads, look_twice(ask)]))


def look_twice(ask: Ask) -> str:
    """A warning for folders whose name can look like another one."""
    odd = any(not f.isascii() or any(p != p.strip() for p in f.split("/")) for f in ask.folders)
    return "A folder has unusual letters or a space at the end of its name, so look at it twice." if odd else ""


def mark(asks: Iterable[Ask]) -> str:
    """A short name for these together, so a yes can't end up with others."""
    return hashlib.sha256(" ".join(sorted({a.print for a in asks})).encode()).hexdigest()[:32]


def _holds(folder: str, path: str) -> bool:
    """Whether path is this folder or in it."""
    return path == folder or path.startswith(folder.rstrip("/") + "/")


def folder_problem(path) -> str | None:
    """Why a command may never read this folder. Doesn't look at the disk, as a drive that is off takes a minute to say so."""
    if not isinstance(path, str) or not path.startswith("/") or len(path) > LONGEST_FOLDER or not path.isprintable():
        return f"A folder is a whole path of at most {LONGEST_FOLDER} characters, such as /mnt/nas/Backups."
    if path.startswith("//") or os.path.normpath(path) != path:
        return f"Write “{path}” as {os.path.normpath(path).replace('//', '/')}."
    parts = path.split("/")[1:]
    homes = path in ("/", "/home") or parts[0] == "home" and len(parts) == 2 or _holds(path, HOME)
    if homes or any(p.startswith(".") for p in parts) or any(_holds(c, path) for c in CLOSED) or _holds(FOLDER, path) or _holds(path, FOLDER):
        return NOT_THAT.format(path)
    return None


def leads_elsewhere(path: str) -> str | None:
    """Why this folder isn't what its name says, or isn't there. Looks at the disk, so never on the screen's thread."""
    real = os.path.realpath(path)
    if real != path:
        return f"{path} is a link to {real}. Use that folder itself."
    if not os.path.isdir(path):
        return f"The folder {path} isn't there."
    ours = os.path.realpath(FOLDER)
    if _holds(ours, path) or _holds(path, ours) or _holds(path, os.path.realpath(HOME)):
        return NOT_THAT.format(path)
    return None


class Approvals:
    """The file with what was approved. The screen changes it and the DataWorker asks it."""

    def __init__(self, path: str | None = None, now: Callable[[], float] = time.time):
        self._path, self._now, self._lock = path or FILE, now, threading.Lock()
        self._approved, self._refused = self._load()

    def _load(self) -> tuple[dict, dict]:
        try:
            with open(self._path, encoding='utf-8') as f:
                found = json.load(f)
        except FileNotFoundError:
            return {}, {}
        except (OSError, ValueError, RecursionError) as e:
            logger.error("Can't read what was approved, so nothing is: %s", type(e).__name__)
            return {}, {}

        def fine(kind: str, wanted: Callable[[dict], bool]) -> dict:
            entries = found.get(kind) if isinstance(found, dict) else None
            return {k: v for k, v in entries.items() if isinstance(v, dict) and self._time(v.get('used')) and wanted(v)} if isinstance(entries, dict) else {}
        return fine('approved', lambda v: type(v.get('readable')) is bool), fine('refused', lambda v: isinstance(v.get('of'), list))

    @staticmethod
    def _time(value) -> bool:
        return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)

    def _keep(self, approved: dict, refused: dict):
        """Only what is on the disk counts."""
        try:
            write_private(self._path, {'approved': approved, 'refused': refused})
        except OSError as e:
            logger.error("Can't keep what was approved: %s", e)
            raise Refused("That couldn't be saved, so nothing changed. The log says why.") from None
        self._approved, self._refused = approved, refused

    def allowed(self, ask: Ask) -> bool:
        """Whether a person said yes to exactly this."""
        with self._lock:
            return ask.print in self._approved

    def readable(self, ask: Ask) -> bool:
        """Whether an agent may know what it says."""
        with self._lock:
            return self._approved.get(ask.print, {}).get('readable') is True

    def allow(self, *asks: Ask, readable: bool | None = None):
        """A person said yes. readable: also whether an agent may know the result; None leaves that as it is, which is off at first."""
        with self._lock:
            before, now = self._approved, self._now()
            fresh = {a.print: {'command': a.command, 'folders': list(a.folders), 'every': a.every, 'used': now,
                               'readable': before.get(a.print, {}).get('readable', False) if readable is None else readable} for a in asks}
            self._keep({**before, **fresh}, {k: v for k, v in self._refused.items() if not fresh.keys() & set(map(str, v['of']))})

    def share(self, ask: Ask, readable: bool):
        """Whether an agent may know what it says. Gives no yes by itself."""
        with self._lock:
            there = self._approved.get(ask.print)
            if not there:
                raise Refused("The yes to this command was taken back meanwhile.")
            self._keep({**self._approved, ask.print: {**there, 'readable': readable}}, self._refused)

    def forbid(self, *asks: Ask):
        """Take a yes back."""
        gone = {a.print for a in asks}
        with self._lock:
            self._keep({k: v for k, v in self._approved.items() if k not in gone}, self._refused)

    def refuse(self, asks: Iterable[Ask]):
        """A person said no to an agent, which can't ask for the same again."""
        asks = list(asks)
        with self._lock:
            self._keep(self._approved, {**self._refused, mark(asks): {'of': [a.print for a in asks], 'used': self._now()}})

    def refused(self, asks: Iterable[Ask]) -> bool:
        """Whether a person said no to these together, or to one of them by itself."""
        marks = {mark(asks := list(asks)), *(mark([a]) for a in asks)}
        with self._lock:
            return bool(marks & self._refused.keys())

    def used(self, asks: Iterable[Ask]):
        """These stand on a view. What didn't for a month is forgotten."""
        now, prints = self._now(), {a.print for a in asks}
        with self._lock:
            fresh = {k: {**v, 'used': now} if k in prints and now - v['used'] >= DAY_S else v for k, v in self._approved.items()}
            fresh = {k: v for k, v in fresh.items() if k in prints or now - v['used'] < UNUSED_S}
            refused = {k: v for k, v in self._refused.items() if now - v['used'] < UNUSED_S}
            if fresh != self._approved or refused != self._refused:
                try:
                    self._keep(fresh, refused)
                except Refused:
                    self._approved, self._refused = fresh, refused      # It says so in the log
