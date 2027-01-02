"""
The PIN that guards the lock screen and the power buttons on the dashboard's own screen.

Only a salted hash is kept, outside the repository. Whoever forgets the PIN removes the file.
"""

import contextlib
import hashlib
import hmac
import json
import logging
import os
import secrets
import time

from files import kept, write_private

logger = logging.getLogger(__name__)

PIN_FILE = kept("pin.json")
LENGTH = 4
TRIES = 5            # Wrong ones in a row before a pause
PAUSE_S = 30
ROUNDS = 200_000

LOCKED = "The dashboard is locked. Unlock it on its screen."


class PinStore:
    """Without a PIN everything is let through."""

    def __init__(self, path: str = PIN_FILE, clock=time.monotonic):
        self._path, self._clock = path, clock
        self._wrong, self._closed_until = 0, 0.0
        self._kept = self._load()

    def _load(self) -> dict:
        try:
            with open(self._path) as f:
                found = json.load(f)
            return {'salt': str(found['salt']), 'hash': str(found['hash'])}
        except FileNotFoundError:
            return {}
        except (OSError, ValueError, KeyError, TypeError) as e:
            logger.error(f"Could not read the PIN: {e}")
            return {}

    @staticmethod
    def _hash(pin: str, salt: str) -> str:
        return hashlib.pbkdf2_hmac('sha256', pin.encode(), bytes.fromhex(salt), ROUNDS).hex()

    @property
    def is_set(self) -> bool:
        """Whether there is a PIN."""
        return bool(self._kept)

    def set(self, pin: str):
        """A new PIN, in place of the one there was."""
        salt = secrets.token_hex(16)
        self._kept = {'salt': salt, 'hash': self._hash(pin, salt)}
        write_private(self._path, self._kept)

    def clear(self):
        """No PIN any more."""
        self._kept = {}
        with contextlib.suppress(FileNotFoundError):
            os.remove(self._path)

    def wait_s(self) -> int:
        """Seconds until another try is allowed."""
        return max(0, round(self._closed_until - self._clock()))

    def matches(self, pin: str) -> bool:
        """Whether this is the PIN, without counting. Only for who counts wrong ones itself."""
        kept_now = self._kept
        return bool(kept_now) and hmac.compare_digest(self._hash(pin, kept_now['salt']), kept_now['hash'])

    def check(self, pin: str) -> bool:
        """Too many wrong ones in a row close it for a while: then the right one is refused as well."""
        if not self._kept:
            return True
        if self.wait_s():
            return False
        if self.matches(pin):
            self._wrong = 0
            return True
        self._wrong += 1
        if self._wrong >= TRIES:
            self._wrong, self._closed_until = 0, self._clock() + PAUSE_S
        return False
