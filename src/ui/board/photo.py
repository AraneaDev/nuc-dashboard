"""
A photo that fills its place. Files are read on a side thread, scaled down to what the screen needs.
"""

import contextlib
import os
import threading
import time

from PyQt6.QtCore import QBuffer, QPointF, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QImage, QImageReader, QLinearGradient, QPainter, QPolygonF
from PyQt6.QtWidgets import QSizePolicy

import look
from theme import BG_DEEP, FONT, LIGHT, SURFACE, px

from .draw import alpha, draw_text, text_font
from .kit import Drawing

OURS = {name: os.path.join(look.OURS, f"{name}.jpg") for name in look.BACKGROUNDS if name not in (*look.PAINTED, look.USUAL)}
OURS[look.USUAL] = os.path.join(os.path.dirname(look.OURS), "img", f"{look.USUAL}.jpg")       # Shown until there are photos
ADD_YOURS = "Tap to add your own photos"


def photo_now(keys, seconds: int, now: float | None = None) -> str | None:
    """Whose turn it is. Their ids are in no order anyone would see, and phones show the same one."""
    keys = sorted(keys)
    return keys[int((time.time() if now is None else now) // max(1, seconds)) % len(keys)] if keys else None


def read_photo(path: str, size: QSize, cover: bool) -> QImage:
    """Turned the right way up, and no larger than needed."""
    reader = QImageReader(path)
    reader.setAutoTransform(True)
    full = reader.size()
    if full.isValid():
        turned = reader.transformation().value & 4 != 0        # On its side: any of the quarter turns
        place = size.transposed() if turned else size
        how = Qt.AspectRatioMode.KeepAspectRatioByExpanding if cover else Qt.AspectRatioMode.KeepAspectRatio
        wanted = full.scaled(place, how)
        if wanted.width() < full.width():
            reader.setScaledSize(wanted)
    return reader.read()


def photo_for_phone(path: str) -> bytes:
    """Not larger than a phone shows, and without what a camera writes in it, such as the place. Empty when it can't be read."""
    image = read_photo(path, QSize(1600, 1600), False)
    held = QBuffer()
    held.open(QBuffer.OpenModeFlag.WriteOnly)
    if not image.isNull():
        for key in image.textKeys():
            image.setText(key, "")
        image.save(held, "JPEG", 85)
    return bytes(held.data())


class PhotoFace(Drawing):
    """One photo or a message. cover fills the place and cuts off the rest; without it all of the photo shows."""

    arrived = pyqtSignal(str, QImage)     # Its path; from the side thread

    def __init__(self, cover: bool = True, parent=None):
        super().__init__(parent)
        self._cover, self._path, self._image, self._message, self._line = cover, "", QImage(), "", ""
        self._asked = None         # The last read; one that was slower doesn't count
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.arrived.connect(self._take)

    def show_photo(self, path: str, line: str = "", at_once: bool = False):
        """The old one stays until the new one is there. line: a few words at the foot of it.

        at_once is for a picture of ours that is drawn a single time, such as in a preview.
        """
        if line != self._line:
            self._line = line
            self.redraw()
        if path == self._path:
            return
        self._path, self._message = path, ""
        if at_once:
            self._take(path, read_photo(path, self.size(), self._cover))
        else:
            self._load()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._path:
            self._load()

    def _load(self):
        path, size = self._path, self.size() * self.devicePixelRatioF()
        asked = self._asked = object()

        def read():
            image = read_photo(path, size, self._cover)
            if asked is self._asked:
                with contextlib.suppress(RuntimeError):       # The widget is gone meanwhile
                    self.arrived.emit(path, image)
        threading.Thread(target=read, name="photo", daemon=True).start()

    def show_message(self, text: str):
        """Words instead of a photo."""
        if text != self._message:
            self._path, self._image, self._message = "", QImage(), text
            self.redraw()

    def _take(self, path: str, image: QImage):
        if path == self._path:         # Not one that was asked for earlier
            self._image, self._message = image, "This photo can't be shown" if image.isNull() else ""
            self.redraw()

    @property
    def is_shown(self) -> bool:
        """Whether there is a photo by now."""
        return not self._image.isNull()

    def draw(self, p: QPainter):
        area = QRectF(self.rect())
        if self._image.isNull() and not self._message:      # On its way
            p.fillRect(area, QColor(SURFACE))
            w, h = area.width(), area.height()
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(alpha(LIGHT, 0.14))
            p.drawPolygon(QPolygonF([QPointF(0, h), QPointF(w * 0.32, h * 0.45), QPointF(w * 0.52, h * 0.72),
                                     QPointF(w * 0.70, h * 0.55), QPointF(w, h)]))
            return
        if self._image.isNull():
            font = p.font()
            font.setFamily(FONT)
            font.setPixelSize(px(24))
            p.setFont(font)
            p.setPen(QColor(LIGHT))
            p.drawText(area, Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap, self._message)
            return
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        w, h = self._image.width(), self._image.height()
        scale = (max if self._cover else min)(area.width() / w, area.height() / h)
        size = area.width() / scale, area.height() / scale
        if self._cover:       # Rather lose something at the foot than a head at the top
            p.drawImage(area, self._image, QRectF((w - size[0]) / 2, (h - size[1]) * 0.35, *size))
        else:
            shown = QRectF(0, 0, w * scale, h * scale)
            shown.moveCenter(area.center())
            p.drawImage(shown, self._image)
        if self._line:
            foot = QRectF(0, area.height() - 64, area.width(), 64)
            shade = QLinearGradient(foot.topLeft(), foot.bottomLeft())
            shade.setColorAt(0, alpha(BG_DEEP, 0))
            shade.setColorAt(1, alpha(BG_DEEP, 0.85))
            p.fillRect(foot, shade)
            p.setFont(text_font(px(20)))
            draw_text(p, foot.adjusted(16, 16, -16, 0), self._line, LIGHT)
