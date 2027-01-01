"""
The board's backdrop: the Aranea "Black Signal" wallpaper (a lone mint-lit
monolith in a dark desert) behind every page, tinted green, with a scrim that
deepens on data-heavy pages. Of the theme's collection it is the quietest: the
clock and rows sit on near-black and the monolith shows between the columns.
"""

import os
from functools import cache

from PyQt6.QtCore import QRectF, Qt, QVariantAnimation
from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPixmap
from PyQt6.QtWidgets import QWidget

from theme import BG_DEEP

IMAGE = os.path.join(os.path.dirname(__file__), "..", "..", "assets", "img", "black-signal.jpg")

FADE_MS = 600
ZOOM = 1.2   # Enlarged from the left edge, so the monolith stands clear of the text


@cache
def _artwork() -> QPixmap:
    """Read once, however many backdrops there are."""
    return QPixmap(os.path.abspath(IMAGE))


class Backdrop(QWidget):
    """The wallpaper, or a photo that fades in over it."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)       # It covers the window, so that needn't paint under it
        self._source = _artwork()
        self._scaled = None
        self._ready = {}        # Finished pictures, so moving things over them costs one blit
        self._scrim = 0.0
        self._last_scrim = None
        self._photo = None      # A story's picture, over the whole screen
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
        self._mix = value
        if value >= 1.0:
            self._previous = None
        self.update()

    def set_scrim(self, alpha: float):
        """0 shows the artwork at full strength; 1 hides it."""
        if alpha != self._scrim:
            self._scrim = alpha
            self.update()

    def resizeEvent(self, event):
        self._scaled = None
        self._ready = {}
        super().resizeEvent(event)

    def _paint_photo(self, p, photo, opacity):
        """Cropped to fill, keeping more of the top, where faces are; shaded where text goes."""
        w, h = self.width(), self.height()
        scale = max(w / photo.width(), h / photo.height())
        vw, vh = w / scale, h / scale
        p.setOpacity(opacity)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.drawPixmap(QRectF(0, 0, w, h), photo, QRectF((photo.width() - vw) / 2, (photo.height() - vh) * 0.3, vw, vh))
        shade = QLinearGradient(0, 0, 0, h)
        for at, a in ((0, 0.90), (0.08, 0.74), (0.20, 0.24), (0.32, 0.22), (0.50, 0.70), (0.72, 0.92), (1, 0.97)):
            shade.setColorAt(at, QColor(5, 13, 10, int(255 * a)))
        p.fillRect(self.rect(), shade)
        p.setOpacity(1)

    def _wallpaper(self) -> QPixmap:
        """The artwork at the size of the screen, tinted."""
        if self._scaled is None:
            self._scaled = QPixmap(self.size())
            self._scaled.fill(QColor(BG_DEEP))
            p = QPainter(self._scaled)
            if not self._source.isNull():
                large = self._source.scaled(self.size() * ZOOM, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                            Qt.TransformationMode.SmoothTransformation)
                p.drawPixmap(0, -int(self.height() * (ZOOM - 1) * 0.65), large)
                p.fillRect(self.rect(), QColor(16, 62, 46, 46))
            p.end()
        return self._scaled

    def paintEvent(self, event):
        p = QPainter(self)
        if self._photo and self._mix >= 1.0:
            if self._ready.get('photo') is not self._photo:
                whole = QPixmap(self.size())
                whole.fill(QColor(BG_DEEP))       # Some pictures are partly transparent
                painter = QPainter(whole)
                self._paint_photo(painter, self._photo, 1)
                painter.end()
                self._ready = {'photo': self._photo, 'picture': whole}
            p.drawPixmap(0, 0, self._ready['picture'])
            return
        if self._ready.get('scrim') != self._scrim:
            # A scrim that stays the same becomes part of the picture; one on the move is laid over it
            moving, self._last_scrim = self._last_scrim != self._scrim, self._scrim
            if moving:
                p.drawPixmap(0, 0, self._wallpaper())
                p.fillRect(self.rect(), QColor(5, 13, 10, int(255 * self._scrim)))
            else:
                whole = QPixmap(self._wallpaper())
                painter = QPainter(whole)
                painter.fillRect(self.rect(), QColor(5, 13, 10, int(255 * self._scrim)))
                painter.end()
                self._ready = {'scrim': self._scrim, 'picture': whole}
        if self._ready.get('scrim') == self._scrim:
            p.drawPixmap(0, 0, self._ready['picture'])
        if self._mix < 1.0:
            if self._previous:
                self._paint_photo(p, self._previous, 1 if self._photo else 1 - self._mix)
            if self._photo:
                self._paint_photo(p, self._photo, self._mix)
