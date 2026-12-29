"""
Phone pairing for the remote app.

A phone asks to pair, the dashboard shows a six-digit code on its own screen,
and the phone sends that code back. It then holds a long random token in an
HttpOnly cookie; only the token's hash is stored here, so the file on disk
can't be used to sign in.
"""

import hashlib
import hmac
import json
import logging
import secrets
import threading
import time

from files import kept, write_private

logger = logging.getLogger(__name__)

DEVICES_FILE = kept("devices.json")
CODE_TTL = 120          # Seconds a code stays valid
MAX_ATTEMPTS = 5        # Wrong guesses before the code is dropped
LOCKOUT = 60            # Seconds without new codes after too many guesses
SEEN_SAVE_INTERVAL = 3600


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class PairingError(Exception):
    """Pairing was refused; the message is safe to show on the phone."""


class PairingManager:
    """Pending pairing request and the list of paired phones. Thread-safe."""

    def __init__(self, path: str = DEVICES_FILE, clock=time.time):
        self._path = path
        self._clock = clock
        self._lock = threading.Lock()
        self._pending: dict | None = None
        self._locked_until = 0.0
        self._devices: list[dict] = self._load()
        self.removed = lambda: None     # Called when a phone was taken off the list

    # -- storage -------------------------------------------------------------
    def _load(self) -> list[dict]:
        try:
            with open(self._path) as f:
                return [d for d in json.load(f) if d.get('token_hash')]
        except FileNotFoundError:
            return []
        except (OSError, ValueError, AttributeError, TypeError) as e:
            logger.error(f"Could not read paired phones: {e}")
            return []

    def _save(self):
        write_private(self._path, self._devices)

    # -- pairing -------------------------------------------------------------
    def start(self, name: str) -> tuple[str, str]:
        """Begin pairing. Returns (request id for the phone, code for the screen)."""
        name = " ".join(str(name or "").split())[:40] or "Phone"
        with self._lock:
            now = self._clock()
            if now < self._locked_until:
                raise PairingError("Too many wrong codes. Wait a minute and try again.")
            if self._pending and now < self._pending['expires']:
                raise PairingError("Another phone is pairing. Try again in a moment.")
            request_id = secrets.token_urlsafe(16)
            code = f"{secrets.randbelow(1_000_000):06d}"
            self._pending = {'id': request_id, 'code': code, 'name': name,
                             'expires': now + CODE_TTL, 'attempts': 0}
            return request_id, code

    def confirm(self, request_id: str, code: str) -> str:
        """Finish pairing. Returns the token for the phone to keep."""
        with self._lock:
            now = self._clock()
            p = self._pending
            if not p or not hmac.compare_digest(p['id'].encode(), str(request_id).encode()):
                raise PairingError("That code is no longer valid. Start again.")
            if now >= p['expires']:
                self._pending = None
                raise PairingError("That code has expired. Start again.")
            if not hmac.compare_digest(p['code'].encode(), str(code).strip().encode()):
                p['attempts'] += 1
                if p['attempts'] >= MAX_ATTEMPTS:
                    self._pending = None
                    self._locked_until = now + LOCKOUT
                    raise PairingError("Too many wrong codes. Wait a minute and try again.")
                raise PairingError("That code doesn't match. Check the dashboard's screen.")
            self._pending = None
            token = secrets.token_urlsafe(32)
            self._devices.append({'id': secrets.token_hex(8), 'name': p['name'],
                                  'token_hash': _hash(token), 'paired': now, 'seen': now})
            self._save()
            logger.info("A phone was paired")
            return token

    def cancel(self, request_id: str | None = None):
        """Drop the pending request (the one given, or any when dismissed on the dashboard)."""
        with self._lock:
            if self._pending and request_id in (None, self._pending['id']):
                self._pending = None

    # -- paired phones -------------------------------------------------------
    def check(self, token: str | None) -> bool:
        """Whether this token belongs to a paired phone."""
        return self.who(token) is not None

    def who(self, token: str | None) -> str | None:
        """The id of the phone with this token. Notes when it was last seen, at most once an hour."""
        if not token:
            return None
        digest = _hash(token)
        with self._lock:
            for d in self._devices:
                if hmac.compare_digest(d['token_hash'], digest):
                    now = self._clock()
                    if now - d.get('seen', 0) > SEEN_SAVE_INTERVAL:
                        d['seen'] = now
                        try:
                            self._save()
                        except OSError as e:
                            logger.error(f"Could not save paired phones: {e}")
                    return d['id']
        return None

    def devices(self) -> list[dict]:
        """Paired phones without their token hashes, newest first."""
        with self._lock:
            return [{k: d.get(k) for k in ('id', 'name', 'paired', 'seen')}
                    for d in reversed(self._devices)]

    def remove(self, device_id: str) -> bool:
        """Its token stops working at once. False when it was gone already."""
        with self._lock:
            others = [d for d in self._devices if d['id'] != device_id]
            if len(others) == len(self._devices):
                return False
            self._devices = others
            self._save()
        self.removed()
        return True
