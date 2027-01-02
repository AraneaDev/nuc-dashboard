"""
The board's backdrop: the Aranea "Black Signal" wallpaper (a lone mint-lit
monolith in a dark desert) behind every page, tinted green, with a scrim that
deepens on data-heavy pages. Of the theme's collection it is the quietest: the
clock and rows sit on near-black and the monolith shows between the columns.
Someone can have another of ours, painted or not, or a picture of their own (look.py); a bright one is darkened until text on it can be read.
"""

import os
from functools import cache

from PyQt6.QtCore import QBuffer, QRectF, QSize, Qt, QVariantAnimation
from PyQt6.QtGui import QColor, QImage, QImageIOHandler, QImageReader, QLinearGradient, QPainter, QPixmap
from PyQt6.QtWidgets import QWidget

from look import BASE, PAINTED, Look, contrast, hexed, rgb
from theme import BG_DEEP, LOOK

from . import scenes
from .draw import alpha

IMAGE = os.path.join(os.path.dirname(__file__), "..", "..", "assets", "img", "black-signal.jpg")

FADE_MS = 600
FADE_STEP = 0.0499      # Twenty pictures for a fade: more can't be told apart
ZOOM = 1.2   # Enlarged from the left edge, so the monolith stands clear of the text
READABLE = 7       # The contrast text gets on a bright part of somebody's own picture
UNREADABLE: list[str] = []      # What to tell about a picture that turned out broken
DEEP, TINTED, PAPER = "#050d0a", "#103e2e", "#edf3f6"      # Our names of the colours used here


def _opened(path: str, size: QSize) -> QImage:
    """The middle of a picture, as much as fills the size. Null when it can't be read."""
    reader = QImageReader(path)
    reader.setAutoTransform(True)
    whole = reader.size()
    if whole.isValid():
        turned = bool(reader.transformation() & QImageIOHandler.Transformation.TransformationRotate90)
        fitting = whole.scaled(size.transposed() if turned else size, Qt.AspectRatioMode.KeepAspectRatioByExpanding)
        if fitting.width() < whole.width():         # A JPEG is read much quicker when it may be smaller
            reader.setScaledSize(fitting)
    image = reader.read()
    if image.isNull():
        return image
    image.setDevicePixelRatio(1)        # Qt takes another one out of names like hills@2x.png
    part = size.scaled(image.size(), Qt.AspectRatioMode.KeepAspectRatio).expandedTo(QSize(1, 1))     # First cut, as a strip would become gigabytes
    image = image.copy((image.width() - part.width()) // 2, (image.height() - part.height()) // 2, part.width(), part.height())
    return image.scaled(size, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)


def _usual(look: Look, size: QSize) -> QImage:
    """The picture the dashboard comes with."""
    image = _tinted(QImage(os.path.abspath(IMAGE)), look)
    return image.scaled(size * ZOOM, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)


def _tinted(image: QImage, look: Look) -> QImage:
    """One of our pictures, in the hue of another accent."""
    if look.of(BASE['accent']) != BASE['accent'] and not image.isNull():
        ink = QColor(look.of(BASE['accent']))
        hue, rich = ink.hslHueF(), ink.hslSaturationF()
        image = image.convertToFormat(QImage.Format.Format_Grayscale8)
        image.reinterpretAsFormat(QImage.Format.Format_Indexed8)
        image.setColorTable([QColor.fromHslF(max(hue, 0), rich * 0.6, i / 255).rgb() for i in range(256)])
        image = image.convertToFormat(QImage.Format.Format_RGB32)
    return image


def _shade(image: QImage, look: Look) -> float:
    """How much of the ground has to lie over a picture before text on it can be read. One percent may be brighter, such as stars."""
    small = image.scaled(160, 90, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation).convertToFormat(QImage.Format.Format_Grayscale8)
    bright = sorted(small.constBits().asstring(small.sizeInBytes()))[-145]
    ground, text = rgb(look.of(DEEP)), look.of(PAPER)
    for step in range(20):
        if contrast(hexed(*(round(bright + (part - bright) * step / 20) for part in ground)), text) >= READABLE:
            break
    return max(step / 20, look.dim)


def artwork(look: Look, size: QSize) -> QImage:
    """What lies behind everything, at this size: somebody's own picture, or one of ours."""
    whole = QImage(size, QImage.Format.Format_RGB32)
    whole.fill(QColor(look.of(DEEP)))
    if look.background in PAINTED:
        own = scenes.paint(look.background, look, size)
    else:
        own = _opened(look.background, size) if look.background else QImage()
        own = own if look.own else _tinted(own, look)
    if look.background and own.isNull():
        UNREADABLE[:] = ["The background can't be read, so you see the usual one."]
    p = QPainter(whole)
    if own.isNull():
        p.drawImage(0, -int(size.height() * (ZOOM - 1) * 0.65), _usual(look, size))
        p.fillRect(whole.rect(), alpha(look.of(TINTED), 0.18))
        shade = look.dim
    else:
        p.drawImage(0, 0, own)
        shade = _shade(own, look)
    if shade:
        p.fillRect(whole.rect(), alpha(look.of(DEEP), shade))
    p.end()
    return whole


@cache
def _pixmap(width: int, height: int) -> QPixmap:
    """Made once, however many backdrops there are."""
    return QPixmap.fromImage(artwork(LOOK, QSize(width, height)))


def background_for_phone() -> bytes:
    """The same as a JPEG, for the phone's page."""
    held = QBuffer()
    held.open(QBuffer.OpenModeFlag.WriteOnly)
    artwork(LOOK, QSize(1600, 900)).save(held, "JPEG", 85)
    return bytes(held.data())


class Backdrop(QWidget):
    """The wallpaper, or a photo that fades in over it."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)       # It covers the window, so that needn't paint under it
        self._scaled = None
        self._ready = {}        # Finished pictures, so moving things over them costs one blit
        self._scrim = 0.0
        self._last_scrim = None
        self._photo = None      # A story's picture, over the whole screen
        self._photos = []       # The last two, as they are shown
        self._previous = None
        self._mix = 1.0
        self._fade = QVariantAnimation(self)
        self._fade.setDuration(FADE_MS)
        self._fade.setStartValue(0.0)
        self._fade.setEndValue(1.0)
        self._fade.valueChanged.connect(self._set_mix)

    def set_photo(self, photo: QPixmap | None):
        """Fade to a picture that fills the screen; None fades back to the wallpaper."""
        if photo is self._photo:
            return
        self._previous, self._photo = self._photo, photo
        self._fade.stop()
        self._fade.start()

    def _set_mix(self, value):
        if 0 < value - self._mix < FADE_STEP and value < 1.0:        # Everything on the page is drawn again with it
            return
        self._mix = value
        if value >= 1.0:
            self._previous = None
            self._photos = self._photos if self._photo else []
        self.update()

    def set_scrim(self, alpha: float):
        """0 shows the artwork at full strength; 1 hides it."""
        if alpha != self._scrim:
            self._scrim = alpha
            self.update()

    def resizeEvent(self, event):
        self._scaled = None
        self._ready, self._photos = {}, []
        super().resizeEvent(event)

    def _finished(self, photo: QPixmap) -> QPixmap:
        """Cropped to fill, keeping more of the top, where faces are; shaded where text goes. Made once for each photo, as a fade shows it often."""
        for known, picture in self._photos:
            if known is photo:
                return picture
        w, h = self.width(), self.height()
        scale = max(w / photo.width(), h / photo.height())
        vw, vh = w / scale, h / scale
        whole = QPixmap(self.size())
        whole.fill(QColor(BG_DEEP))       # Some pictures are partly transparent
        p = QPainter(whole)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.drawPixmap(QRectF(0, 0, w, h), photo, QRectF((photo.width() - vw) / 2, (photo.height() - vh) * 0.3, vw, vh))
        shade = QLinearGradient(0, 0, 0, h)
        for at, a in ((0, 0.90), (0.08, 0.74), (0.20, 0.24), (0.32, 0.22), (0.50, 0.70), (0.72, 0.92), (1, 0.97)):
            shade.setColorAt(at, alpha(BG_DEEP, a))
        p.fillRect(self.rect(), shade)
        p.end()
        self._photos = [*self._photos[-1:], (photo, whole)]       # This one and the one before it
        return whole

    def _wallpaper(self) -> QPixmap:
        """The picture at the size of the screen."""
        if self._scaled is None:
            self._scaled = _pixmap(self.width(), self.height())
        return self._scaled

    def paintEvent(self, event):
        p = QPainter(self)
        if self._photo and self._mix >= 1.0:
            p.drawPixmap(0, 0, self._finished(self._photo))
            return
        if self._photo and self._previous:          # From one photo to the next, which covers all of it
            p.drawPixmap(0, 0, self._finished(self._previous))
            p.setOpacity(self._mix)
            p.drawPixmap(0, 0, self._finished(self._photo))
            return
        if self._ready.get('scrim') != self._scrim:
            # A scrim that stays the same becomes part of the picture; one on the move is laid over it
            moving, self._last_scrim = self._last_scrim != self._scrim, self._scrim
            if moving:
                p.drawPixmap(0, 0, self._wallpaper())
                p.fillRect(self.rect(), alpha(BG_DEEP, self._scrim))
            else:
                whole = QPixmap(self._wallpaper())
                painter = QPainter(whole)
                painter.fillRect(self.rect(), alpha(BG_DEEP, self._scrim))
                painter.end()
                self._ready = {'scrim': self._scrim, 'picture': whole}
        if self._ready.get('scrim') == self._scrim:
            p.drawPixmap(0, 0, self._ready['picture'])
        photo = self._photo or self._previous
        if self._mix < 1.0 and photo:
            p.setOpacity(self._mix if self._photo else 1 - self._mix)
            p.drawPixmap(0, 0, self._finished(photo))
