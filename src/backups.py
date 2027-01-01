"""Making backups when they are due, and looking in the folder with them. That may be on a machine that is off, so each goes on a thread of its own."""

import contextlib
import json
import logging
import os
import threading
import time
from collections.abc import Callable

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

import backup
import files
from files import kept, write_private
from pagebook import Refused
from version import VERSION

logger = logging.getLogger(__name__)

STATE_FILE = kept("backup.json")        # The key for the weekly one too, so only this user can read it. Not in the settings: a restore replaces those
USUAL_FOLDER = kept("backups")
WEEK_S, DAY_S = 7 * 86400, 86400
LOOK_MS = 30 * 60 * 1000
STUCK_S = 3600
STUCK = "The folder doesn't answer. Is the machine with it on?"


class Backups(QObject):
    """One thing at a time: a folder that hangs holds up this, and nothing else."""

    failed = pyqtSignal(str)                # A backup that was due didn't work
    _came = pyqtSignal(object, object)      # What to call, and with what: back on the thread of the screen

    def __init__(self, parent=None, path: str | None = None, clock: Callable[[], float] = time.time):
        super().__init__(parent)
        self._path, self._clock, self._began = path or STATE_FILE, clock, 0.0
        self._busy, self._lock = False, threading.Lock()
        self._kept = self._load()
        self._came.connect(lambda then, found: then(found))
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.look)

    def _load(self) -> dict:
        kept = {'made': 0.0, 'tried': 0.0, 'folder': "", 'apart': False, 'weekly': False, 'salt': "", 'key': ""}
        try:
            with open(self._path) as f:
                found = json.load(f)
            kept.update({k: found[k] for k, usual in kept.items() if isinstance(found.get(k), type(usual))})
            bytes.fromhex(kept['salt'] + kept['key'])
        except FileNotFoundError:
            pass
        except (OSError, ValueError, AttributeError) as e:
            logger.error(f"Could not read when the last backup was made: {type(e).__name__}")
            kept['salt'] = kept['key'] = ""
        return kept

    def _keep(self, **changes):
        self._kept.update(changes)
        try:
            write_private(self._path, self._kept)
        except OSError as e:
            logger.error(f"Could not keep when the last backup was made: {e}")

    def start(self):
        """Look now and then whether one is due."""
        self._timer.start(LOOK_MS)

    # -- what people chose -----------------------------------------------------------------
    @property
    def folder(self) -> str:
        """Where they go."""
        return self._kept['folder'] if os.path.isabs(self._kept['folder']) else USUAL_FOLDER

    def set_folder(self, folder: str):
        """Another place for them from now on."""
        self._keep(folder=folder, apart=False)

    @property
    def weekly(self) -> bool:
        """Whether one is made by itself every week."""
        return self._kept['weekly']

    def set_weekly(self, on: bool):
        """Make one by itself every week, or no longer."""
        self._keep(weekly=on)

    @property
    def made(self) -> float:
        """When the last one was made, or 0."""
        return self._kept['made']

    @property
    def busy(self) -> bool:
        """Whether something is going on with the folder."""
        return self._busy

    @property
    def has_password(self) -> bool:
        """Whether what is secret goes along."""
        return bool(self._kept['key'])

    def set_password(self, password: str, then: Callable[[bool], None]):
        """For the ones made from now on; "" for none. Only the key that comes out of it is kept."""
        if not password:
            self._keep(salt="", key="")
            then(True)
            return

        def done(found):
            if not isinstance(found, Refused):
                self._keep(salt=found[0].hex(), key=found[1].hex())
            then(not isinstance(found, Refused))
        self._aside(lambda: backup.key_of(password), done)

    # -- doing it ----------------------------------------------------------------------------
    def _aside(self, work: Callable, then: Callable):
        """then: gets what work gives, or the Refused that says why not."""
        with self._lock:
            if self._busy:
                raise Refused(STUCK)
            self._busy, self._began = True, self._clock()

        def run():
            try:
                found = work()
            except Refused as e:
                found = e
            except OSError as e:
                logger.error(f"The folder with backups: {type(e).__name__}: {e.strerror}")
                found = Refused(f"That didn't work: {e.strerror or type(e).__name__}.")
            except Exception as e:
                logger.error(f"Something about backups went wrong: {type(e).__name__}")
                found = Refused("That didn't work. The dashboard's log says why.")
            self._busy = False
            with contextlib.suppress(RuntimeError):         # The window closed meanwhile
                self._came.emit(then, found)
        threading.Thread(target=run, name="backup", daemon=True).start()

    def make(self, then: Callable[[object], None] = lambda _found: None):
        """One now. then: gets the path and what was left out, or the Refused that says why not."""
        key = (bytes.fromhex(self._kept['salt']), bytes.fromhex(self._kept['key'])) if self.has_password else None
        folder, now, was_apart = self.folder, self._clock(), self._kept['apart']

        def work():
            if folder != USUAL_FOLDER and not os.path.isdir(folder):       # Never make it: the drive that goes there may be off
                raise Refused(f"{folder} isn't there. Is the drive or the machine with it on?")
            os.makedirs(folder, mode=0o700, exist_ok=True)
            apart = os.stat(folder).st_dev != os.stat(files.FOLDER).st_dev
            if was_apart and not apart:         # Only the empty place where that drive goes is left
                raise Refused(f"The drive of {folder} isn't there. Is it on?")
            return *backup.make(folder, VERSION, key, now=now), apart

        def done(found):
            self._keep(**({} if isinstance(found, Refused) else {'made': now, 'apart': found[2]}))
            then(found if isinstance(found, Refused) else found[:2])
        self._aside(work, done)
        self._keep(tried=now)

    def look(self):
        """Make the weekly one when it is time; after one that failed, a day later."""
        now = self._clock()
        if not self.weekly or 0 <= now - self.made < WEEK_S or 0 <= now - self._kept['tried'] < DAY_S:
            return
        if self._busy:
            if now - self._began > STUCK_S:
                self._keep(tried=now)
                self.failed.emit(f"No backup this week. {STUCK}")
            return
        self.make(lambda found: self.failed.emit(f"No backup this week. {found}") if isinstance(found, Refused) else None)

    def there(self, then: Callable[[object], None]):
        """then: gets the names of the backups in the folder, the newest first."""
        folder = self.folder
        self._aside(lambda: backup.there(folder), then)

    def read(self, name: str, password: str, then: Callable[[object], None]):
        """Look through one of those. then: gets a backup.Found."""
        path = os.path.join(self.folder, os.path.basename(name))
        self._aside(lambda: backup.read(path, password), then)

    def restore(self, found: backup.Found, then: Callable[[object], None]):
        """Put it ready; it takes its place at the next start."""
        self._aside(lambda: backup.put_ready(found), then)
