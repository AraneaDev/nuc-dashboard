"""
One file with what people chose, to bring a dashboard back on another machine. What is secret only goes along behind a password.

Reading trusts nothing: only names of our own, sizes counted while reading, and every piece has to look like what it should be.
Restoring is put ready first and happens at the next start, before anything is loaded, so that losing power leaves the old or the new.
"""

import base64
import contextlib
import json
import logging
import os
import re
import secrets
import shutil
import socket
import time
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field

from cryptography import x509
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat, load_pem_private_key

import files
from options import OPTIONS
from pagebook import Refused

logger = logging.getLogger(__name__)

FORMAT = 1
STAY = 5                                # Files of this machine in the folder; older ones go
LARGEST = 2_000_000                     # Bytes, for anything but a photo
LARGEST_PHOTO, MOST_PHOTOS, ALL_PHOTOS = 8_000_000, 500, 1_000_000_000
PHOTO = re.compile(r"photos/phone-[A-Za-z0-9-]{1,60}\.jpg")
SEAL = b"nucdash backup 1"
LOGIN = re.compile(r"(?i)(?<=://)[^\s/@]+@|(?<=[?&])[a-z0-9_.-]*(?:token|key|secret|passw(?:or)?d|pwd|auth|sig)[a-z0-9_.-]*=[^&\s#\"']+")
LOGINS = "logins inside addresses"


@dataclass
class Found:
    """What a backup holds, looked through and ready to restore."""

    made: float
    version: str
    contents: dict[str, bytes] = field(default_factory=dict)        # By the name in our folder
    left_out: list[str] = field(default_factory=list)               # In words
    locked: bool = False                                            # There is more, behind a password


class Locked(Refused):
    """That password doesn't open it."""


# -- what each file should look like ---------------------------------------------------------
def _lists_of(kind: type) -> Callable:
    return lambda value: isinstance(value, list) and all(isinstance(v, kind) for v in value)


def _pages(value) -> bool:
    return _lists_of(dict)(value) and all(isinstance(page.get('widgets', []), list) and all(isinstance(w, str) for w in page.get('widgets', []))
                                          and isinstance(page.get('blocks', []), list) for page in value)


def _numbers(value) -> bool:
    return isinstance(value, dict) and all(type(v) in (int, float) and 0 <= v < 1e6 for v in value.values())


# What isn't among the options. What these hold is checked again where it is used
SHAPES = {'ui.own': _pages, 'ui.pages': _lists_of(str), 'ui.hidden': _lists_of(str), 'ui.server': _lists_of(str), 'ui.groups': _lists_of(dict),
          'ui.main': lambda v: isinstance(v, str), 'ui.between': lambda v: isinstance(v, bool), 'ui.welcomed': lambda v: isinstance(v, bool),
          'ui.times': _numbers, 'assistant.orders': _lists_of(dict)}


def _fits(key: str, value) -> bool:
    if key in SHAPES:
        return SHAPES[key](value)
    if key not in OPTIONS:
        return False
    option = OPTIONS[key]
    if isinstance(option.usual, bool):
        return isinstance(value, bool)
    if isinstance(option.usual, list):
        if not _lists_of(str)(value):
            return False
        words = value
        if not words:
            return True
    elif isinstance(value, bool) or not isinstance(value, (int, float) if isinstance(option.usual, (int, float)) else str):
        return False
    else:
        words = [f"{value:g}" if isinstance(value, float) and isinstance(option.usual, int) else str(value)]
        if value == option.usual or value == "":
            return True
    try:
        option.read(words)
    except Refused:
        return False
    return True


def settings(found) -> tuple[dict, list[str]]:
    """Of a config.json only what makes sense here, and the names of what doesn't."""
    if not isinstance(found, dict):
        raise Refused("The settings in this backup can't be read.")
    kept, wrong = {}, []
    for section, values in found.items():
        if section == 'database' and _numbers(values):
            kept[section] = values
        elif isinstance(values, dict):
            for name, value in values.items():
                if (section, name) == ('ui', 'setup'):
                    continue
                if _fits(f"{section}.{name}", value):
                    kept.setdefault(section, {})[name] = value
                else:
                    wrong.append(f"{section}.{name}"[:60])
        else:
            wrong.append(str(section)[:60])
    return kept, wrong


def _shaped(name: str, data: bytes) -> bytes:
    """The same, or only the part of it that belongs in a backup. Raises what it likes when it isn't right."""
    if name.endswith(".json"):
        value = json.loads(data)
        if name == 'config.json':
            return json.dumps(settings(value)[0], indent=2).encode()
        if name == 'desk.json':
            return json.dumps({'note': str(value['note']), 'timer': {}}).encode()
        if name == 'attention.json':
            return json.dumps({'muted': [m for m in value['muted'] if isinstance(m, str)]}).encode()
        if name == 'memory.json' and _lists_of(str)(value['lines']) or name == 'reminders.json' and _lists_of(dict)(value['reminders']) \
                or name == 'devices.json' and _lists_of(dict)(value) or name == 'calendars.json' and _lists_of(dict)(value['calendars']) \
                or name == 'pin.json' and bytes.fromhex(value['salt']) and len(bytes.fromhex(value['hash'])) == 32:
            return json.dumps(value, indent=2).encode()
        raise ValueError(name)
    if name.endswith((".crt", "cert.pem")):
        x509.load_pem_x509_certificate(data)
    elif name.endswith((".key", "key.pem")):
        load_pem_private_key(data, None)
    elif name == 'ca/ca.srl':
        int(data.strip(), 16)
    return data


OPEN = {'config.json': "settings and pages", 'reminders.json': "reminders", 'desk.json': "the note", 'memory.json': "what the assistant remembers",
        'attention.json': "what you don't want to hear about"}
PAIRS = (('certs/cert.pem', 'certs/key.pem'), ('ca/ca.crt', 'ca/ca.key'), ('tv-cert.pem', 'tv-key.pem'))
SECRET = {'calendars.json': "calendars", 'devices.json': "paired phones", 'pin.json': "the PIN", 'certs/cert.pem': "the phone app's certificate",
          'certs/key.pem': "", 'ca/ca.crt': "", 'ca/ca.key': "", 'ca/ca.srl': "", 'tv-cert.pem': "the pairing with TVs", 'tv-key.pem': ""}


def _same_key(certificate: bytes, key: bytes) -> bool:
    def public(part):
        return part.public_key().public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)
    return public(x509.load_pem_x509_certificate(certificate)) == public(load_pem_private_key(key, None))


# -- the password ------------------------------------------------------------------------------
def key_of(password: str, salt: bytes | None = None) -> tuple[bytes, bytes]:
    """The salt and the key. Takes a moment on purpose."""
    salt = salt or secrets.token_bytes(16)
    return salt, Scrypt(salt=salt, length=32, n=2 ** 15, r=8, p=1).derive(password.encode())


def _seal(contents: dict[str, bytes], key: tuple[bytes, bytes]) -> bytes:
    plain = json.dumps({name: base64.b64encode(data).decode() for name, data in contents.items()}).encode()
    nonce = secrets.token_bytes(12)
    return key[0] + nonce + AESGCM(key[1]).encrypt(nonce, plain, SEAL)


def _unseal(sealed: bytes, password: str) -> dict:
    try:
        return json.loads(AESGCM(key_of(password, sealed[:16])[1]).decrypt(sealed[16:28], sealed[28:], SEAL))
    except (InvalidTag, ValueError):
        raise Locked("That password doesn't open this backup.") from None


# -- making one ----------------------------------------------------------------------------------
def _machine() -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", socket.gethostname()).strip("-")[:30] or "here"


def _ours(folder: str) -> list[str]:
    """The backups of this machine, the oldest first. Somebody's own files are never among them."""
    return sorted(e.name for e in os.scandir(folder)
                  if re.fullmatch(rf"nucdash-{re.escape(_machine())}-\d{{8}}-\d{{6}}\.zip", e.name) and e.is_file(follow_symlinks=False))


def _read_own(home: str, name: str) -> bytes | None:
    try:
        with open(os.path.join(home, name), 'rb') as f:
            return _shaped(name, f.read(LARGEST))
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError, Refused) as e:
        logger.warning(f"{name} doesn't go in the backup: {type(e).__name__}")
        return None


def make(folder: str, version: str, key: tuple[bytes, bytes] | None = None, home: str | None = None, now: float | None = None) -> tuple[str, list[str]]:
    """Write one in the folder. key: of key_of(); without it what is secret stays out. Gives the path and what was left out, in words."""
    home, now = home or files.FOLDER, time.time() if now is None else now
    contents = {name: data for name in OPEN if (data := _read_own(home, name)) is not None}
    hidden = {name: data for name in SECRET if (data := _read_own(home, name)) is not None}
    left_out = [SECRET[name] for name in hidden if SECRET[name]] if not key else []
    plain = LOGIN.sub("", contents.get('config.json', b"").decode())
    if plain.encode() != contents.get('config.json', b""):
        if key:
            hidden['config.json'] = contents['config.json']
        else:
            left_out.append(LOGINS)
        contents['config.json'] = plain.encode()
    about = {'format': FORMAT, 'version': version, 'made': now, 'left_out': left_out, 'sealed': bool(key)}
    os.makedirs(folder, mode=0o700, exist_ok=True)
    path = os.path.join(folder, f"nucdash-{_machine()}-{time.strftime('%Y%m%d-%H%M%S', time.localtime(now))}.zip")
    part = f"{path}.part"
    try:
        with os.fdopen(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as f:
            with zipfile.ZipFile(f, 'w', zipfile.ZIP_DEFLATED) as z:
                z.writestr('about.json', json.dumps(about, indent=2))
                for name, data in contents.items():
                    z.writestr(name, data)
                if key:
                    z.writestr('secret', _seal(hidden, key))
                photos = os.path.join(home, 'photos')
                for name in sorted(os.listdir(photos)) if os.path.isdir(photos) else []:
                    if PHOTO.fullmatch(f"photos/{name}") and not os.path.islink(os.path.join(photos, name)):
                        z.write(os.path.join(photos, name), f"photos/{name}", zipfile.ZIP_STORED)
            f.flush()
            os.fsync(f.fileno())
        os.replace(part, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.remove(part)
        raise
    for old in _ours(folder)[:-STAY]:
        os.remove(os.path.join(folder, old))
    return path, left_out


def there(folder: str) -> list[str]:
    """The names of every backup in a folder, of other machines too, the newest first."""
    with contextlib.suppress(FileNotFoundError, NotADirectoryError):
        names = [e.name for e in os.scandir(folder) if re.fullmatch(r"nucdash-[A-Za-z0-9-]+-\d{8}-\d{6}\.zip", e.name) and e.is_file()]
        return sorted(names, key=lambda n: n[-19:], reverse=True)
    return []


# -- reading one -----------------------------------------------------------------------------------
def _part(z: zipfile.ZipFile, name: str, most: int) -> bytes:
    with z.open(name) as f:
        data = f.read(most + 1)
    if len(data) > most:
        raise Refused("This backup holds something far too large.")
    return data


def read(path: str, password: str = "") -> Found:
    """Look through a backup. Changes nothing. Refused says what is wrong with it."""
    try:
        with zipfile.ZipFile(path) as z:
            return _read(z, password)
    except Refused:
        raise
    except FileNotFoundError:
        raise Refused("That backup isn't there any more.") from None
    except (OSError, zipfile.BadZipFile, ValueError, KeyError, TypeError, AttributeError, RecursionError, RuntimeError, NotImplementedError, EOFError) as e:
        logger.warning(f"A backup can't be read: {type(e).__name__}")
        raise Refused("This backup is damaged, or isn't one.") from None
    except Exception as e:          # zlib.error and whatever else a broken file brings up
        logger.warning(f"A backup can't be read: {type(e).__name__}")
        raise Refused("This backup is damaged, or isn't one.") from None


def _read(z: zipfile.ZipFile, password: str) -> Found:
    names = z.namelist()
    if len(names) > MOST_PHOTOS + len(OPEN) + 2 or len(set(names)) != len(names):
        raise Refused("This backup is damaged, or isn't one.")
    about = json.loads(_part(z, 'about.json', LARGEST))
    if type(about['format']) is not int or about['format'] > FORMAT:
        raise Refused("A newer version of the dashboard made this backup. Update this one first.")
    found = Found(float(about['made']), str(about['version'])[:20], left_out=[str(w)[:60] for w in about['left_out']][:12])
    sealed = {}
    if 'secret' in names:
        if password:
            opened = _unseal(_part(z, 'secret', 8 * LARGEST), password)
            sealed = {name: base64.b64decode(opened[name], validate=True) for name in (*SECRET, 'config.json') if name in opened}
        else:
            found.locked = True
    for name in OPEN:
        if name in names or name in sealed:
            data = sealed.pop(name, None) or _part(z, name, LARGEST)
            if name == 'config.json':
                found.left_out += settings(json.loads(data))[1][:12]
            found.contents[name] = _shaped(name, data)
    for certificate, key in PAIRS:
        if (certificate in sealed) != (key in sealed) or certificate in sealed and not _same_key(sealed[certificate], sealed[key]):
            raise Refused("This backup is damaged, or isn't one.")
    found.contents.update({name: _shaped(name, data) for name, data in sealed.items()})
    total = 0
    for name in names:
        if PHOTO.fullmatch(name):
            data = _part(z, name, LARGEST_PHOTO)
            total += len(data)
            if total > ALL_PHOTOS or not data.startswith(b"\xff\xd8\xff"):
                raise Refused("This backup holds a photo that isn't one.")
            found.contents[name] = data
    return found


def words(found: Found) -> list[str]:
    """What is in it, for a person."""
    def count(name: str, one: str, more: str, of: Callable) -> list[str]:
        number = len(of(json.loads(found.contents[name]))) if name in found.contents else 0
        return [f"{number} {one if number == 1 else more}"] if number else []

    photos = sum(name.startswith("photos/") for name in found.contents)
    config = json.loads(found.contents.get('config.json', b"{}"))
    own, orders = len((config.get('ui') or {}).get('own') or []), len((config.get('assistant') or {}).get('orders') or [])
    return [*(["Settings and the order of the pages"] if config else []),
            *([f"{own} page{'s' * (own != 1)} of your own"] if own else []), *([f"{orders} standing order{'s' * (orders != 1)}"] if orders else []),
            *count('reminders.json', "reminder", "reminders", lambda v: v['reminders']),
            *(["The note"] if json.loads(found.contents.get('desk.json', b"{}")).get('note') else []),
            *count('memory.json', "thing the assistant remembers", "things the assistant remembers", lambda v: v['lines']),
            *([f"{photos} photo{'s' * (photos != 1)} from phones"] if photos else []),
            *count('calendars.json', "calendar", "calendars", lambda v: v['calendars']),
            *count('devices.json', "paired phone", "paired phones", lambda v: v),
            *(["The PIN"] if 'pin.json' in found.contents else []),
            *(["The phone app's certificate"] if 'certs/cert.pem' in found.contents else []),
            *(["The pairing with TVs"] if 'tv-cert.pem' in found.contents else [])]


# -- restoring ---------------------------------------------------------------------------------------
def put_ready(found: Found, home: str | None = None):
    """Everything for bring_back(), which does it at the next start."""
    home = home or files.FOLDER
    waiting = os.path.join(home, 'restore')
    shutil.rmtree(waiting, ignore_errors=True)
    for name, data in found.contents.items():
        path = os.path.join(waiting, name)
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
    shutil.rmtree(os.path.join(home, 'before-restore'), ignore_errors=True)
    files.write_private(os.path.join(waiting, 'ready'), sorted(found.contents))


def bring_back(home: str | None = None) -> bool:
    """At the start, before anything is loaded: put what waits in its place, and what was there in before-restore. It can be cut off
    anywhere and goes on at the next start."""
    home = home or files.FOLDER
    waiting, before = os.path.join(home, 'restore'), os.path.join(home, 'before-restore')
    if not os.path.isdir(waiting):
        return False
    try:
        with open(os.path.join(waiting, 'ready')) as f:
            names = [n for n in json.load(f) if n in OPEN or n in SECRET or PHOTO.fullmatch(n)]
    except (OSError, ValueError, TypeError):
        shutil.rmtree(waiting, ignore_errors=True)          # Cut off while it was put ready: nothing has changed
        return False
    try:
        for name in names:
            new, now, old = (os.path.join(place, name) for place in (waiting, home, before))
            if not os.path.exists(new):
                continue                                    # Done before it was cut off
            if os.path.exists(now) and not os.path.exists(old):
                os.makedirs(os.path.dirname(old), mode=0o700, exist_ok=True)
                shutil.copy2(now, f"{old}.part")
                os.replace(f"{old}.part", old)
            os.makedirs(os.path.dirname(now), mode=0o700, exist_ok=True)
            os.replace(new, now)
    except OSError as e:
        logger.error(f"Could not restore the backup, and try again at the next start: {e}")
        return False
    shutil.rmtree(waiting, ignore_errors=True)
    logger.info("Restored a backup. What was there before is in before-restore")
    return True
