"""
A song: what its path and the file itself tell, and names the way people look for them. Nothing here keeps anything.
"""

import contextlib
import os
import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache

from tinytag import TinyTag

NUMBER = re.compile(r"(\d{1,4})(?:\s*[.)]\s*|\s+-\s+)(?=\S)")       # In front of a name
OTHER = "#"             # Where names go that don't start with a letter


@dataclass(frozen=True)
class Song:
    """One file. band and album are the shelf it stands on; artist is who plays it."""

    id: int
    path: str
    band: str
    album: str
    artist: str
    title: str

    @property
    def about(self) -> str:
        """Under its title."""
        return ", ".join(dict.fromkeys(t for t in (self.artist or self.band, self.album) if t))


@dataclass(frozen=True)
class Row:
    """A line in a list: something to open (go, a place) or a song to play."""

    name: str
    note: str = ""
    go: tuple = ()
    song: int = 0


@dataclass(frozen=True)
class Listing:
    """What stands at a place. A place is a tuple: ('artists',), ('album', band, album), ('search', words)."""

    place: tuple
    name: str
    about: str = ""
    rows: list[Row] = field(default_factory=list)


def counted(number: int, what: str) -> str:
    """1 song, 2 songs."""
    return f"{number:,} {what}{'' if number == 1 else 's'}"


@lru_cache(maxsize=16384)
def folded(text: str) -> str:
    """As people type it: small letters, without accents or signs."""
    plain = "".join(c for c in unicodedata.normalize('NFKD', text.lower()) if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w\s]", " ", plain.replace("'", "").replace("’", "")).split())


def sorting(name: str) -> str:
    """The Beatles stand under B."""
    name = folded(name)
    return name.removeprefix("the ") or name


def letter_of(name: str) -> str:
    """A to Z, or # for anything else."""
    first = sorting(name)[:1].upper()
    return first if "A" <= first <= "Z" else OTHER


def read_name(path: str, root: str) -> dict:
    """What a path tells: band, album, disc, track, artist and title."""
    *folders, name = os.path.relpath(path, root).split(os.sep)
    name = os.path.splitext(name)[0].replace("_", " ").strip()
    number = NUMBER.match(name)
    if number:
        name = name[number.end():]
    artist, dash, title = name.partition(" - ")
    if dash and not number and (number := NUMBER.match(title)):     # Artist - 01. Title
        title = title[number.end():]
    disc = re.search(r"\d+", folders[2]) if len(folders) > 2 else None
    return {'band': folders[0] if folders else "", 'album': folders[1] if len(folders) > 1 else "",
            'disc': int(disc.group()) if disc else 0, 'track': int(number.group(1)) if number else 0,
            'artist': artist.strip() if dash else "", 'title': title.strip() if dash and title.strip() else name}


def read_tags(path: str) -> dict:
    """What a file says about itself; only what it does say."""
    tag = TinyTag.get(path, duration=False)
    found = {'artist': tag.artist, 'title': tag.title, 'album': tag.album, 'band': tag.albumartist or tag.artist}
    found = {k: " ".join(v.split())[:200] for k, v in found.items() if v and v.strip()}
    for key in ('track', 'disc'):
        with contextlib.suppress(TypeError, ValueError):
            found[key] = int(getattr(tag, key))
    return found
