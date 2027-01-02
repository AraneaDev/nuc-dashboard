"""
The pictures of people's own music: looked for once beside a song or inside it, and kept small in a folder of their own.
"""

import hashlib
import logging
import os
import threading

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QImage
from tinytag import TinyTag, TinyTagException

from songs import Song

logger = logging.getLogger(__name__)

COVER_NAMES = ("cover.jpg", "folder.jpg", "front.jpg", "Cover.jpg", "Folder.jpg", "cover.png", "folder.png")
COVER_SIDE, MOST_COVERS = 600, 400
LARGEST_COVER = 20_000_000


class Covers:
    """Reads the drive, so never on the thread of the screen."""

    def __init__(self, folder: str):
        self._folder = folder
        self._none: set[str] = set()        # Without a picture; not looked for again until the next start

    def of(self, song: Song) -> str | None:
        """A file with the picture of this song."""
        about = os.path.dirname(song.path) if song.album else song.path         # One for a whole album
        path = os.path.join(self._folder, hashlib.sha256(about.encode(errors='surrogateescape')).hexdigest()[:24] + ".jpg")
        if os.path.exists(path):
            return path
        if about in self._none:
            return None
        try:
            image = self._find_cover(song.path)
            if image and not image.isNull():
                os.makedirs(self._folder, mode=0o700, exist_ok=True)
                self._make_room()
                small = image.scaled(COVER_SIDE, COVER_SIDE, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                part = f"{path}.{threading.get_ident()}"
                if small.save(part, "JPG", 85):
                    os.replace(part, path)
                    return path
        except (OSError, TinyTagException, ValueError, KeyError, IndexError) as e:
            logger.info(f"No cover: {type(e).__name__}")
        self._none.add(about)
        return None

    @staticmethod
    def _find_cover(path: str) -> QImage | None:
        folder, stem = os.path.dirname(path), os.path.splitext(path)[0]
        for name in (stem + ".jpg", stem + ".png", *(os.path.join(folder, n) for n in COVER_NAMES)):
            if os.path.isfile(name) and os.path.getsize(name) < LARGEST_COVER:
                return QImage(name)
        picture = TinyTag.get(path, duration=False, image=True).images.any
        return QImage.fromData(picture.data) if picture and picture.data else None

    def _make_room(self):
        there = sorted((e.stat().st_mtime, e.path) for e in os.scandir(self._folder))
        for _, path in there[:max(0, len(there) - MOST_COVERS)]:
            os.remove(path)
