"""
Drawing shared by the board: buttons, dialog sheets and the empty state.

The pages are calm: type on the wallpaper, no boxes. What you press, and what slides over
the pages, is "Straylight", the language of the Aranea desktop: green glass with two cut
corners (unless someone chose others), a mint outline and one lit edge (its docs/develop/visual-language.md).
"""

import math
import re

from PyQt6.QtCore import QPointF, QRectF, Qt, QVariantAnimation
from PyQt6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF
from PyQt6.QtWidgets import QAbstractButton, QFrame, QPushButton, QSizePolicy, QWidget

from look import Look
from theme import (
    ALERT,
    ALERT_LOW,
    CUT,
    DIM,
    FAINT,
    FAULT,
    FAULT_TEXT,
    FONT,
    INK,
    LIGHT,
    LOOK,
    MINT,
    MUTED,
    SHEET,
    SHEET_LOW,
    SMALL_CUT,
    TEXT,
    TOUCH,
    VIOLET,
    VIOLET_TEXT,
    WARN,
    px,
)

# The names widgets and styles.py use for a colour
TONES = {
    'live': MINT, 'ice': VIOLET_TEXT, 'warn': WARN, 'fault': FAULT, 'rise': MINT,
    'paper': TEXT, 'mist': MUTED, 'dim': DIM,
}


def alpha(color: str, a: float) -> QColor:
    """A colour at this strength, 0 to 1."""
    c = QColor(color)
    c.setAlphaF(a)
    return c


def tabular(font: QFont) -> QFont:
    """Give a font tabular figures so changing numbers don't shift sideways."""
    font.setFeature(QFont.Tag("tnum"), 1)
    return font


def display(font: QFont) -> QFont:
    """Display tracking (-2%, as the site's headings) with tabular figures."""
    font.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 98)
    return tabular(font)


def text_font(size: int, weight=QFont.Weight.Medium) -> QFont:
    """The type of painted lines, size in pixels: px() is up to the caller."""
    font = tabular(QFont(FONT))
    font.setPixelSize(size)
    font.setWeight(weight)
    return font


def typeset(text: str) -> str:
    """The text as it is painted. In Inter, a hyphen is as wide as a digit once the digits are, which leaves a gap in
    names like home-assistant; the typographic hyphen isn't."""
    return re.sub(r"(?<=[^\W\d_])-(?=\w)|(?<=\w)-(?=[^\W\d_])", "\u2010", text)


def draw_text(p: QPainter, area: QRectF, text: str, color, right: bool = False) -> float:
    """One line in p's font, cut off to fit. Returns how wide it came out."""
    text = p.fontMetrics().elidedText(typeset(text), Qt.TextElideMode.ElideRight, max(0, int(area.width())))
    p.setPen(QColor(color))
    side = Qt.AlignmentFlag.AlignRight if right else Qt.AlignmentFlag.AlignLeft
    p.drawText(area, side | Qt.AlignmentFlag.AlignVCenter, text)
    return p.fontMetrics().horizontalAdvance(text)


def cut_path(rect: QRectF, cut: float = SMALL_CUT, look: Look | None = None) -> QPainterPath:
    """The shape of everything Aranea draws: a rectangle without its top left and bottom right corner, or with the corners someone chose."""
    c, shapes = corner_size(rect, cut, look), (look or LOOK).shapes
    left, top, right, foot = rect.left(), rect.top(), rect.right(), rect.bottom()
    path = QPainterPath(QPointF(left if shapes[0] == 'square' else left + c, top))
    # Clockwise: where each corner lies, where it begins and ends, and the angle a round one begins at
    for shape, (x, y), begin, end, angle in ((shapes[1], (right, top), (right - c, top), (right, top + c), 90),
                                             (shapes[2], (right, foot), (right, foot - c), (right - c, foot), 0),
                                             (shapes[3], (left, foot), (left + c, foot), (left, foot - c), 270),
                                             (shapes[0], (left, top), (left, top + c), None, 180)):
        if shape == 'square':
            if end:
                path.lineTo(x, y)
            continue
        path.lineTo(*begin)
        if shape == 'round':
            path.arcTo(QRectF(x - (2 * c if x == right else 0), y - (2 * c if y == foot else 0), 2 * c, 2 * c), angle, -90)
        elif end:
            path.lineTo(*end)
    path.closeSubpath()
    return path


def corner_size(rect: QRectF, cut: float, look: Look | None = None) -> float:
    """How much really goes off a corner: as large as someone wants them, and never more than fits."""
    return max(0.0, min(cut * (look or LOOK).size, rect.width() / 2, rect.height() / 2))


def lit_part(rect: QRectF, cut: float) -> tuple[float, float]:
    """From where to where the top edge is straight, so a line on it stays on the glass."""
    c = corner_size(rect, cut)
    return tuple(x if shape == 'square' else x + way * c for shape, x, way in zip(LOOK.shapes, (rect.left(), rect.right()), (1, -1), strict=False))


def plate(p: QPainter, rect: QRectF, fill, border=None, cut: float = SMALL_CUT, width: float = 1.5):
    """A small cut plate with an outline: buttons, tiles, keys."""
    half = width / 2 if border is not None else 0
    path = cut_path(rect.adjusted(half, half, -half, -half), cut)
    p.fillPath(path, fill)
    if border is not None:
        p.setPen(QPen(border, width))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)


def lit(left: float, right: float, strength: float = 0.20) -> QLinearGradient:
    """The fill of what is chosen: mint that fades to the right."""
    g = QLinearGradient(left, 0, right, 0)
    g.setColorAt(0, alpha(MINT, strength))
    g.setColorAt(1, alpha(MINT, 0.03))
    return g


def paint_web(p: QPainter, corner: QPointF, size: float, ink: str = MINT, strength: float = 0.26):
    """The web in the top right corner of a sheet: size is how far it reaches, in pixels."""
    spokes = ((0, 1), (23, .84), (45, .95), (67, .84), (90, 1))

    def at(spoke, share):
        angle, reach = math.radians(spokes[spoke][0]), size * spokes[spoke][1] * share
        return QPointF(corner.x() - reach * math.cos(angle), corner.y() + reach * math.sin(angle))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(alpha(ink, strength * 0.7), 1.2))
    for i in (1, 2, 3):
        p.drawLine(corner, at(i, 1))
    for n, share in enumerate((.22, .4, .6, .82)):
        here = at(0, share)
        thread = QPainterPath(here)
        for i in range(1, 5):
            there = at(i, share)
            middle = (here + there) / 2
            thread.quadTo(corner + (middle - corner) * 0.8, there)
            here = there
        p.setPen(QPen(alpha(ink, strength * (1 - n * 0.17)), 1.2))
        p.drawPath(thread)


def paint_thread(p: QPainter, left: float, right: float, y: float, ink: str = MINT):
    """The divider: a taut thread from a small diamond, fading out."""
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(alpha(ink, 0.8))
    p.drawPolygon(QPolygonF([QPointF(left, y), QPointF(left + 4, y - 4), QPointF(left + 8, y), QPointF(left + 4, y + 4)]))
    g = QLinearGradient(left, 0, right, 0)
    g.setColorAt(0, alpha(ink, 0.5))
    g.setColorAt(1, alpha(ink, 0.10))
    p.fillRect(QRectF(left + 8, y - 0.75, right - left - 8, 1.5), g)


def paint_glass(p: QPainter, rect: QRectF, cut: float = CUT, alert: bool = False, web: float = 0, glow: int = 0):
    """A slab of green glass: a mint outline, a top edge lit from mint to violet, and a soft glow around it.

    alert lights it red, web is the size of the web in its corner and glow how far the light reaches, both 0 for none.
    """
    ink = FAULT if alert else MINT
    p.setBrush(Qt.BrushStyle.NoBrush)
    for i in range(glow, 0, -2):
        p.setPen(QPen(alpha(ink, 0.05 * (1 - i / (glow + 2))), 2 * i))
        p.drawPath(cut_path(rect, cut))
    shape = cut_path(rect.adjusted(.75, .75, -.75, -.75), cut)
    glass = QLinearGradient(0, rect.top(), 0, rect.bottom())
    glass.setColorAt(0, QColor(ALERT if alert else SHEET))
    glass.setColorAt(1, QColor(ALERT_LOW if alert else SHEET_LOW))
    p.fillPath(shape, glass)
    if web:
        p.save()
        p.setClipPath(shape)
        paint_web(p, rect.topRight(), web, ink)
        p.restore()
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(alpha(ink, 0.55), 1.5))
    p.drawPath(shape)
    begin, end = lit_part(rect, cut)
    edge = QLinearGradient(begin, 0, end, 0)
    edge.setColorAt(0, QColor(ink))
    edge.setColorAt(0.7, alpha(FAULT if alert else VIOLET, 0.9))
    edge.setColorAt(1, alpha(FAULT if alert else VIOLET, 0.2))
    p.fillRect(QRectF(begin, rect.top(), end - begin, 3), edge)


def edge_gradient(x1: float, x2: float) -> QLinearGradient:
    """Mint into violet, along x."""
    g = QLinearGradient(x1, 0, x2, 0)
    g.setColorAt(0, QColor(MINT))
    g.setColorAt(1, QColor(VIOLET))
    return g


class Sheet(QFrame):
    """The glass of a sheet. It leaves GLOW around itself for its light. An alert is lit red."""

    GLOW = 10
    HEAD = 92      # Down to the thread under the header

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Sheet")
        self.alert, self.thread = False, True

    def set_alert(self, on: bool):
        """Red light, for a sheet that warns."""
        if on != self.alert:
            self.alert = on
            self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        g = self.GLOW
        area = QRectF(self.rect()).adjusted(g, g, -g, -g)
        paint_glass(p, area, alert=self.alert, web=min(190.0, area.height() * 0.5), glow=g - 2)
        ink = FAULT if self.alert else MINT
        if self.thread:
            paint_thread(p, area.left() + 30, area.right() - 30, area.top() + self.HEAD - g, ink)
        p.fillRect(QRectF(self.width() / 2 - 30, area.top() + 9, 60, 4), alpha(TEXT, 0.30))  # To push it down by


class Button(QPushButton):
    """A cut plate with an outline. tone: None, 'signal' (primary) or 'fault' (destructive).

    Checkable buttons have only the outline until chosen, then they light up.
    """

    def __init__(self, text: str = "", tone: str | None = None, parent=None):
        super().__init__(text, parent)
        self.tone = tone
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def look(self):
        """Fill, outline and ink as it stands."""
        return button_look(self.isEnabled(), self.isDown(), self.tone, self.isChecked() if self.isCheckable() else None,
                           self.width())

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        fill, border, ink = self.look()
        plate(p, QRectF(self.rect()), QBrush(fill), border)
        p.setFont(self.font())
        p.setPen(ink)
        text = self.fontMetrics().elidedText(typeset(self.text()), Qt.TextElideMode.ElideRight, self.width() - 12)
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, text)


def button_look(enabled: bool, down: bool, tone: str | None, checked: bool | None, width: float):
    """Fill, outline and ink. checked is None for a button that doesn't stay down."""
    if not enabled:
        return alpha(TEXT, 0.03), alpha(TEXT, 0.12), QColor(FAINT)
    if checked is not None:
        if checked:
            return lit(0, width, 0.30), QColor(MINT), QColor(TEXT)
        return alpha(TEXT, 0.14 if down else 0.03), alpha(TEXT, 0.20), QColor(LIGHT)
    if tone == 'signal':
        return QColor(MINT).darker(118 if down else 100), QColor(MINT), QColor(INK)
    if tone == 'fault':
        return alpha(FAULT, 0.38 if down else 0.15), alpha(FAULT, 0.60), QColor(FAULT_TEXT)
    return alpha(MINT, 0.26) if down else alpha(TEXT, 0.07), alpha(MINT, 1.0 if down else 0.38), QColor(TEXT)


class Switch(QAbstractButton):
    """On or off, with a knob that slides over."""

    WIDTH, HEIGHT = 84, 46

    def __init__(self, name: str = "", parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setAccessibleName(name)
        self.setFixedSize(self.WIDTH + 12, TOUCH)
        self._knob = QVariantAnimation(self)
        self._knob.setDuration(140)
        self._knob.valueChanged.connect(self._moved)          # No lambda: that would outlive a switch that goes meanwhile
        self.toggled.connect(self._slide)

    def _moved(self, _at):
        self.update()

    def _slide(self, on: bool):
        end = 1.0 if on else 0.0
        self._knob.stop()
        self._knob.setStartValue(1.0 - end if self.isVisible() else end)
        self._knob.setEndValue(end)
        self._knob.start()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        at = self._knob.currentValue()
        at = float(self.isChecked()) if at is None else at
        track = QRectF(self.width() - self.WIDTH, (self.height() - self.HEIGHT) / 2, self.WIDTH, self.HEIGHT)
        plate(p, track, alpha(TEXT, 0.05), alpha(TEXT, 0.30))
        p.setOpacity(at)
        plate(p, track, alpha(MINT, 0.26), QColor(MINT))
        p.setOpacity(1)
        side = self.HEIGHT - 14
        knob = QRectF(track.left() + 7 + (self.WIDTH - self.HEIGHT) * at, track.top() + 7, side, side)
        p.fillPath(cut_path(knob, 8), QColor(MINT if at >= 0.5 else MUTED))


class EmptyState(QWidget):
    """A large message where a list has nothing to show."""

    def __init__(self, title: str = "", detail: str = "", parent=None):
        super().__init__(parent)
        self._title, self._detail = title, detail
        self.setMinimumHeight(140)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_text(self, title: str, detail: str = ""):
        """What is missing, and under it what to do about it."""
        if (title, detail) != (self._title, self._detail):
            self._title, self._detail = title, detail
            self.update()

    def text(self) -> str:
        """The title, without the detail."""
        return self._title

    def paintEvent(self, event):
        p = QPainter(self)
        font = QFont(FONT)
        middle = self.height() * 0.45
        # The detail takes as many lines as it needs
        low = max(44.0, self.height() - middle - 6)
        for text, size, weight, color, y, high, how in (
            (self._title, px(32), QFont.Weight.DemiBold, TEXT, middle - 44, 44, Qt.AlignmentFlag.AlignCenter),
            (self._detail, px(23), QFont.Weight.Normal, LIGHT, middle + 10, low,
             Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap),
        ):
            font.setPixelSize(size)
            font.setWeight(weight)
            p.setFont(font)
            p.setPen(QColor(color))
            p.drawText(QRectF(0, y, self.width(), high), int(how), text)
