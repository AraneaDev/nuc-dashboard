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

import files
import look
from options import OPTIONS  # The package cryptography takes long to load, so it waits until it is needed
from refusal import Refused

logger = logging.getLogger(__name__)

FORMAT = 1
STAY = 5                                # Files of this machine in the folder; older ones go
LARGEST = 2_000_000                     # Bytes, for anything but a photo
LARGEST_PHOTO, MOST_PHOTOS, ALL_PHOTOS = 8_000_000, 500, 400_000_000
PHOTO = re.compile(r"photos/phone-[A-Za-z0-9-]{1,60}\.jpg")
JPEG = b"\xff\xd8\xff"
SEAL = b"nucdash backup 1"
LOGIN = re.compile(r"(?i)(?<=://)[^\s/?#\"']*@|(?<=[?&])(?:[a-z0-9_.-]*(?:token|key|secret|passw(?:or)?d|pwd|auth|sig)[a-z0-9_.-]*|pass|pw|code)=[^&\s#\"']+"
                   r"|(?<=\bbearer )[^\s\"']+|(?<=\bbasic )[^\s\"']+|(?<=\s-u )[^\s:]+:\S+|(?<=\s--user )[^\s:]+:\S+")
LOGINS = "logins inside addresses and commands"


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


def _numbers(value) -> bool:        # settings() makes them whole
    return isinstance(value, dict) and all(type(v) in (int, float) and 0 <= v < 1e6 for v in value.values())


# What isn't among the options. What these hold is checked again where it is used
SHAPES = {'ui.own': _pages, 'ui.pages': _lists_of(str), 'ui.hidden': _lists_of(str), 'ui.server': _lists_of(str), 'ui.groups': _lists_of(dict),
          'ui.main': lambda v: isinstance(v, str), 'ui.between': lambda v: isinstance(v, bool), 'ui.welcomed': lambda v: isinstance(v, bool),
          'ui.times': _numbers, 'chat.agent': lambda v: isinstance(v, str) and len(v) < 40,
          'display.news_minutes': lambda v: type(v) is int and 0 < v <= 60, 'assistant.orders': _lists_of(dict)}


def _fitting(key: str, value):
    """The value as the settings would write it themselves, or Refused. A whole number that came as 30.0 would end the program at a timer."""
    if key in SHAPES:
        if not SHAPES[key](value):
            raise Refused(key)
        return {page: int(seconds) for page, seconds in value.items()} if key == 'ui.times' else value
    if key not in OPTIONS:
        raise Refused(key)
    option = OPTIONS[key]
    if type(value) is type(option.usual) and value == option.usual or value == [] and isinstance(option.usual, list):
        return value
    if isinstance(option.usual, bool) or isinstance(value, bool):
        if isinstance(option.usual, bool) and isinstance(value, bool):
            return value
        raise Refused(key)
    if isinstance(option.usual, list):
        if not _lists_of(str)(value):
            raise Refused(key)
        return option.read(value)
    if not isinstance(value, (int, float) if isinstance(option.usual, (int, float)) else str):
        raise Refused(key)
    return option.read([f"{value:g}" if isinstance(value, float) and isinstance(option.usual, int) else str(value)])


def settings(found) -> tuple[dict, list[str]]:
    """Of a config.json only what makes sense here, and the names of what doesn't."""
    if not isinstance(found, dict):
        raise Refused("The settings in this backup can't be read.")
    kept, wrong = {}, []
    for section, values in found.items():
        if section == 'database' and _numbers(values):
            kept[section] = {name: int(days) for name, days in values.items()}
        elif isinstance(values, dict):
            for name, value in values.items():
                if (section, name) == ('ui', 'setup'):
                    continue
                try:
                    kept.setdefault(section, {})[name] = _fitting(f"{section}.{name}", value)
                except Refused:
                    wrong.append(f"{section}.{name}"[:60])
        else:
            wrong.append(str(section)[:60])
    return {section: values for section, values in kept.items() if values}, wrong


def _cleaned(value):
    """The same without logins. On what the JSON holds, never on its text: there a quote after an address is part of it."""
    if isinstance(value, str):
        return LOGIN.sub("", value)
    if isinstance(value, list):
        return [_cleaned(v) for v in value]
    return {name: _cleaned(v) for name, v in value.items()} if isinstance(value, dict) else value


# What each file with settings of its own has to look like, and the part of it that goes along: whole, or what this makes of it
_WHOLE = {'memory.json': lambda v: _lists_of(str)(v['lines']), 'reminders.json': lambda v: _lists_of(dict)(v['reminders']), 'devices.json': _lists_of(dict),
          'calendars.json': lambda v: _lists_of(dict)(v['calendars']),
          'pin.json': lambda v: bytes.fromhex(v['salt']) and len(bytes.fromhex(v['hash'])) == 32}
_PART = {'config.json': lambda v: settings(v)[0], 'desk.json': lambda v: {'note': str(v['note']), 'timer': {}}, 'look.json': lambda v: look.for_backup(v),
         'attention.json': lambda v: {'muted': [m for m in v['muted'] if isinstance(m, str)]}}


def _shaped(name: str, data: bytes) -> bytes:
    """The same, or only the part of it that belongs in a backup. Raises what it likes when it isn't right."""
    if name.endswith(".json"):
        value = json.loads(data)
        if name in _PART:
            value = _PART[name](value)
        elif name not in _WHOLE or not _WHOLE[name](value):
            raise ValueError(name)
        return json.dumps(value, indent=2).encode()
    from cryptography import x509
    from cryptography.hazmat.primitives.serialization import load_pem_private_key
    if name.endswith((".crt", "cert.pem")):
        x509.load_pem_x509_certificate(data)
    elif name.endswith((".key", "key.pem")):
        load_pem_private_key(data, None)
    elif name == 'ca/ca.srl':
        int(data.strip(), 16)
    return data


OPEN = {'config.json': "settings and pages", 'reminders.json': "reminders", 'desk.json': "the note", 'memory.json': "what the assistant remembers",
        'attention.json': "what you don't want to hear about", 'look.json': "colours and corners"}
PAIRS = (('certs/cert.pem', 'certs/key.pem'), ('ca/ca.crt', 'ca/ca.key'), ('tv-cert.pem', 'tv-key.pem'))
SECRET = {'calendars.json': "calendars", 'devices.json': "paired phones", 'pin.json': "the PIN", 'certs/cert.pem': "the phone app's certificate",
          'certs/key.pem': "", 'ca/ca.crt': "", 'ca/ca.key': "", 'ca/ca.srl': "", 'tv-cert.pem': "the pairing with TVs", 'tv-key.pem': ""}


def _same_key(certificate: bytes, key: bytes) -> bool:
    from cryptography import x509
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat, load_pem_private_key

    def public(part):
        return part.public_key().public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)
    try:
        return public(x509.load_pem_x509_certificate(certificate)) == public(load_pem_private_key(key, None))
    except (ValueError, TypeError):
        return False


def _without_halves(contents: dict[str, bytes]) -> list[str]:
    """Take out a certificate that has no key or another one's, which would stop the phone app. Gives their names."""
    gone = []
    for certificate, key in PAIRS:
        if (certificate in contents or key in contents) and not (certificate in contents and key in contents and _same_key(contents[certificate], contents[key])):
            contents.pop(certificate, None)
            contents.pop(key, None)
            gone.append(SECRET[certificate] or SECRET['certs/cert.pem'])
    return list(dict.fromkeys(gone))


# -- the password ------------------------------------------------------------------------------
def key_of(password: str, salt: bytes | None = None) -> tuple[bytes, bytes]:
    """The salt and the key. Takes a moment on purpose."""
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
    salt = salt or secrets.token_bytes(16)
    return salt, Scrypt(salt=salt, length=32, n=2 ** 15, r=8, p=1).derive(password.encode())


def _seal(contents: dict[str, bytes], key: tuple[bytes, bytes]) -> bytes:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    plain = json.dumps({name: base64.b64encode(data).decode() for name, data in contents.items()}).encode()
    nonce = secrets.token_bytes(12)
    return key[0] + nonce + AESGCM(key[1]).encrypt(nonce, plain, SEAL)


def _unseal(sealed: bytes, password: str) -> dict:
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    try:
        return json.loads(AESGCM(key_of(password, sealed[:16])[1]).decrypt(sealed[16:28], sealed[28:], SEAL))
    except (InvalidTag, ValueError):
        raise Locked("That password doesn't open this backup.") from None


# -- making one ----------------------------------------------------------------------------------
def _machine() -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", socket.gethostname()).strip("-")[:30] or "here"


def _ours(folder: str, mark: str) -> list[str]:
    """The backups of this machine, the oldest first. Somebody's own files are never among them, nor those of a machine with the same name."""
    return sorted(e.name for e in os.scandir(folder)
                  if re.fullmatch(rf"nucdash-{re.escape(_machine())}-{re.escape(mark)}-\d{{8}}-\d{{6}}\.zip", e.name) and e.is_file(follow_symlinks=False))


def _gather(home: str, names: dict[str, str]) -> tuple[dict[str, bytes], list[str]]:
    """What there is of these, and in words what can't be read."""
    found, wrong = {}, []
    for name in names:
        try:
            with open(os.path.join(home, name), 'rb') as f:
                data = f.read(LARGEST + 1)
            if len(data) > LARGEST:
                raise ValueError
            found[name] = _shaped(name, data)
        except FileNotFoundError:
            continue
        except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError, Refused) as e:
            logger.warning(f"{name} doesn't go in the backup: {type(e).__name__}")
            if name == 'config.json':       # Without it a backup is none, and it would push out the good ones
                raise Refused("The settings can't be read, so no backup was made.") from None
            if names[name]:
                wrong.append(f"{names[name]}, as they can't be read")
    return found, wrong


def _photos(home: str) -> tuple[list[str], int]:
    """The newest photos from phones, as many as read() takes, and how many stay out."""
    folder, found = os.path.join(home, 'photos'), []
    if os.path.isdir(folder):
        found = [e for e in os.scandir(folder) if PHOTO.fullmatch(f"photos/{e.name}") and e.is_file(follow_symlinks=False)]
    taken, total = [], 0
    for entry in sorted(found, key=lambda e: e.stat().st_mtime, reverse=True):
        size = entry.stat().st_size
        with open(entry.path, 'rb') as f:
            fits = f.read(3) == JPEG and size <= LARGEST_PHOTO
        if fits and len(taken) < MOST_PHOTOS and total + size <= ALL_PHOTOS:
            taken.append(entry.name)
            total += size
    return taken, len(found) - len(taken)


def _write(path: str, parts: dict, photos: list[str]):
    """All of it or nothing: it gets its name once it is on the disk."""
    part = f"{path}.part"
    try:
        with os.fdopen(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as f:
            with zipfile.ZipFile(f, 'w', zipfile.ZIP_DEFLATED) as z:
                for name, data in parts.items():
                    z.writestr(name, data)
                for name in photos:
                    z.write(name, f"photos/{os.path.basename(name)}", zipfile.ZIP_STORED)
            f.flush()
            os.fsync(f.fileno())
        os.replace(part, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.remove(part)
        raise


def make(folder: str, version: str, key: tuple[bytes, bytes] | None = None, home: str | None = None, now: float | None = None,
         mark: str = "0000") -> tuple[str, list[str]]:
    """Write one in the folder. key: of key_of(); without it what is secret stays out. mark: four signs that only this machine uses, also
    among others of the same name. Gives the path and what was left out, in words."""
    home, now = home or files.FOLDER, time.time() if now is None else now
    (contents, left_out), (hidden, wrong) = _gather(home, OPEN), _gather(home, SECRET)
    left_out += [*wrong, *_without_halves(hidden)]
    if 'config.json' in contents:
        with open(os.path.join(home, 'config.json'), 'rb') as f:
            left_out += [f"the setting {name}" for name in settings(json.loads(f.read()))[1][:8]]
    stripped = False
    for name, data in list(contents.items()):
        plain = json.dumps(_cleaned(json.loads(data)), indent=2).encode()
        if plain != json.dumps(json.loads(data), indent=2).encode():
            hidden[name], contents[name], stripped = data, plain, True
    if not key:
        left_out += [*(SECRET[name] for name in hidden if SECRET.get(name)), *([LOGINS] if stripped else [])]
    left_out += ["the picture behind the pages"] if look.read(os.path.join(home, 'look.json')).own else []
    photos, more = _photos(home)
    left_out += [f"{more} photos from phones"] if more else []
    about = {'format': FORMAT, 'version': version, 'made': now, 'left_out': left_out, 'sealed': bool(key), 'stripped': stripped}
    os.makedirs(folder, mode=0o700, exist_ok=True)
    path = os.path.join(folder, f"nucdash-{_machine()}-{mark}-{time.strftime('%Y%m%d-%H%M%S', time.localtime(now))}.zip")
    _write(path, {'about.json': json.dumps(about, indent=2), **contents, **({'secret': _seal(hidden, key)} if key else {})},
           [os.path.join(home, 'photos', name) for name in photos])
    for old in [name for name in _ours(folder, mark) if name != os.path.basename(path)][:1 - STAY]:       # Never the new one, whatever the clock says
        os.remove(os.path.join(folder, old))
    return path, left_out


def _dated(name: str) -> bool:
    try:
        return bool(time.strptime(name[-19:-4], "%Y%m%d-%H%M%S"))
    except ValueError:
        return False


def there(folder: str) -> list[str]:
    """The names of every backup in a folder, of other machines too, the newest first."""
    with contextlib.suppress(FileNotFoundError, NotADirectoryError):
        names = [e.name for e in os.scandir(folder) if re.fullmatch(r"nucdash-[A-Za-z0-9-]+-\d{8}-\d{6}\.zip", e.name) and _dated(e.name) and e.is_file()]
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
    found = Found(float(about['made']), str(about['version'])[:20], left_out=[str(w)[:60] for w in about['left_out']][:20])
    sealed = {}
    if 'secret' in names:
        if password:
            opened = _unseal(_part(z, 'secret', 8 * LARGEST), password)
            sealed = {name: base64.b64decode(opened[name], validate=True) for name in (*SECRET, *OPEN) if name in opened}
        else:
            found.locked = True
            found.left_out += [LOGINS] if about.get('stripped') else []
    for name in OPEN:
        if name in names or name in sealed:
            data = sealed.pop(name, None) or _part(z, name, LARGEST)
            if name == 'config.json':
                found.left_out += settings(json.loads(data))[1][:12]
            found.contents[name] = _shaped(name, data)
    found.left_out += _without_halves(sealed)
    found.contents.update({name: _shaped(name, data) for name, data in sealed.items()})
    found.contents.update(_read_photos(z))
    return found


def _read_photos(z: zipfile.ZipFile) -> dict[str, bytes]:
    found, total = {}, 0
    for name in filter(PHOTO.fullmatch, z.namelist()):
        data = found[name] = _part(z, name, LARGEST_PHOTO)
        total += len(data)
        if total > ALL_PHOTOS or not data.startswith(JPEG):
            raise Refused("This backup holds a photo that isn't one.")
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
            *(["A server that speaks"] if (config.get('voice') or {}).get('server') else []),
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
    halfway = os.path.exists(os.path.join(waiting, 'ready'))        # Then before-restore holds the only copy of what was there
    if halfway:
        os.remove(os.path.join(waiting, 'ready'))
    else:
        shutil.rmtree(os.path.join(home, 'before-restore'), ignore_errors=True)
    shutil.rmtree(waiting, ignore_errors=True)
    for name, data in found.contents.items():
        path = os.path.join(waiting, name)
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
    files.write_private(os.path.join(waiting, 'ready'), sorted(found.contents))


def _copy(path: str, to: str):
    """A copy that is whole or isn't there."""
    os.makedirs(os.path.dirname(to), mode=0o700, exist_ok=True)
    shutil.copy2(path, f"{to}.part")
    with open(f"{to}.part", 'rb') as f:
        os.fsync(f.fileno())
    os.replace(f"{to}.part", to)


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
    places = [[os.path.join(place, name) for place in (waiting, home, before)] for name in names]
    places = [p for p in places if os.path.exists(p[0])]            # The others were done before it was cut off
    try:
        for _, now, old in places:                          # First all copies: a full disk then changes nothing
            if os.path.exists(now) and not os.path.exists(old):
                _copy(now, old)
        for new, now, _ in places:
            os.makedirs(os.path.dirname(now), mode=0o700, exist_ok=True)
            os.replace(new, now)
    except OSError as e:
        logger.error(f"Could not restore the backup, and try again at the next start: {e}")
        return False
    shutil.rmtree(waiting, ignore_errors=True)
    logger.info("Restored a backup. What was there before is in before-restore")
    return True
