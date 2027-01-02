"""
The photos for the photo widget: whatever is in ~/.nuc-dashboard/photos, folders in it included.

Phones send theirs there; other pictures can be put or linked there by hand. Only files with a picture's name are looked at.
"""

import hashlib
import logging
import os
import re
import secrets
import threading
import time

from files import kept
from pagebook import Refused

logger = logging.getLogger(__name__)

PHOTOS = kept("photos")
KINDS = {'.jpg': "image/jpeg", '.jpeg': "image/jpeg", '.png': "image/png", '.webp': "image/webp"}
MOST, DEEPEST = 2000, 4
LARGEST = 8_000_000        # Bytes, for one from a phone
MOST_SENT = 500            # From phones, so they can't fill the disk
EVERY = 30                 # Seconds between two looks at the folder


class Photos:
    """Any thread may ask; only refresh() looks at the disk, which may be a slow one."""

    def __init__(self, folder: str = PHOTOS, clock=time.monotonic):
        self.folder, self._clock = folder, clock
        self._lock = threading.Lock()
        self._found: dict[str, str] = {}
        self._looked, self._ready = None, False

    def _look(self) -> dict[str, str]:
        found, seen = {}, set()
        for place, folders, files in os.walk(self.folder, followlinks=True):
            real, deep = os.path.realpath(place), os.path.relpath(place, self.folder).count(os.sep)
            if real in seen or deep >= DEEPEST:        # A link that leads back to itself
                folders[:] = []
                continue
            seen.add(real)
            folders[:] = sorted(f for f in folders if not f.startswith("."))
            for name in sorted(files):
                if os.path.splitext(name)[1].lower() in KINDS and not name.startswith("."):
                    path = os.path.join(place, name)
                    found[hashlib.sha256(os.path.relpath(path, self.folder).encode(errors='surrogateescape')).hexdigest()[:16]] = path
                    if len(found) >= MOST:
                        return found
        return found

    @property
    def ready(self) -> bool:
        """Whether the folder was looked at by now."""
        return self._ready

    @property
    def due(self) -> bool:
        """Time for another look at the folder."""
        return self._looked is None or self._clock() - self._looked >= EVERY

    def refresh(self):
        """Look at the folder. Not on the thread of the screen."""
        self._looked = self._clock()
        found = self._look()
        with self._lock:
            self._found, self._ready = found, True

    def all(self) -> dict[str, str]:
        """Id -> path."""
        with self._lock:
            return dict(self._found)

    @property
    def version(self) -> str:
        """Changes when there are other photos."""
        return hashlib.sha256("".join(self.all()).encode()).hexdigest()[:8]

    def path_of(self, key: str) -> str | None:
        """None for one that is gone."""
        return self.all().get(key)

    def add(self, data: bytes) -> str:
        """One from a phone, which already made it smaller and wrote it as a JPEG. Gives its key."""
        if len(data) > LARGEST:
            raise Refused("That photo is too large.")
        if not data.startswith(b"\xff\xd8\xff"):
            raise Refused("That isn't a photo this can show.")
        os.makedirs(self.folder, mode=0o700, exist_ok=True)
        if sum(bool(re.fullmatch(r"phone-.*\.jpg", n)) for n in os.listdir(self.folder)) >= MOST_SENT:
            raise Refused(f"There are {MOST_SENT} photos from phones already. Remove some first.")
        path = os.path.join(self.folder, f"phone-{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(3)}.jpg")
        try:
            with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as f:
                f.write(data)
        except OSError as e:
            logger.error(f"Could not keep a photo: {e}")
            raise Refused("The photo couldn't be saved. The log says why.") from None
        self.refresh()
        return next((key for key, found in self.all().items() if found == path), "")

    def can_remove(self, key: str) -> bool:
        """Only what a phone sent: the rest is somebody's own file."""
        path = self.path_of(key)
        return bool(path) and os.path.dirname(path) == self.folder and not os.path.islink(path) \
            and bool(re.fullmatch(r"phone-.*\.jpg", os.path.basename(path)))

    def remove(self, key: str):
        """Delete one that a phone sent."""
        if not self.can_remove(key):
            raise Refused("Only photos sent from a phone can be removed here.")
        try:
            os.remove(self.path_of(key))
        except OSError as e:
            logger.error(f"Could not remove a photo: {e}")
            raise Refused("The photo couldn't be removed. The log says why.") from None
        with self._lock:
            self._found = {k: v for k, v in self._found.items() if k != key}
