"""
Aranea board toolkit: labels, rows, buttons and small painted widgets shared by every board page.

The charts are in charts.py and the words in wording.py; both can be imported from here too.
"""

import os
from typing import ClassVar

from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QFontMetricsF, QPainter
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from theme import FAINT, FONT, LOOK, MINT, MUTED, TEXT, TOUCH, rgba

# Not all of these are used here: some are only passed on
from .charts import Drawing, LineChart, Meter, Sparkline  # noqa: F401
from .draw import TONES, Button, EmptyState, Switch, alpha, cut_path, display, edge_gradient, tabular, typeset  # noqa: F401
from .wording import (  # noqa: F401
    WEATHER_ICONS,
    breakable,
    compact_eur,
    compass,
    context_line,
    day_temps,
    degrees,
    disk_tone,
    fmt_ago,
    fmt_bytes,
    fmt_duration,
    fmt_price,
    fmt_rate,
    max_temp,
    real_disks,
    since_start,
    stale_note,
    updates_text,
    weather_icon,
    weather_text,
    wind_text,
)

SIDE = 48  # Page gutter
ICON_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "assets", "img", "weather"))
DISPLAY_ROLES = {'hero', 'headline', 'story', 'figure', 'lead'}  # Inter display sizes, tracked slightly tight


class Words(QLabel):
    """A label that paints its text as typeset() has it, and gives it back as it was given."""

    def __init__(self, text: str = ""):
        super().__init__()
        self._text = ""
        self.setText(text)

    def text(self) -> str:
        """As it was given to setText()."""
        return self._text

    def setText(self, text: str):
        """Any text; hyphens in names get their own width."""
        if text != self._text:
            self._text = text
            super().setText(typeset(text))


class ElidedLabel(Words):
    """Single-line label that elides at paint time to whatever width it gets."""

    def minimumSizeHint(self):
        hint = super().minimumSizeHint()
        hint.setWidth(0)
        return hint

    def paintEvent(self, event):
        p = QPainter(self)
        p.setFont(self.font())
        p.setPen(self.palette().color(self.foregroundRole()))
        rect = self.contentsRect()
        text = self.fontMetrics().elidedText(typeset(self.text()), Qt.TextElideMode.ElideRight, rect.width())
        p.drawText(rect, int(self.alignment()), text)


SMALLEST = 14           # px, for two long temperatures beside each other


class HighLow(ElidedLabel):
    """ "10° 6°": the high in the colour of the label, the low softer."""

    def __init__(self, role: str = "text", gap: int = 8):
        super().__init__("")
        self._gap = gap
        self.setProperty("role", role)
        self.setProperty("tone", "paper")
        self.setFont(tabular(self.font()))

    def _set(self) -> tuple[str, str, QFont]:
        """Both as they are painted: a narrow minus, and smaller type when two long ones don't fit otherwise."""
        high, _, low = self.text().replace("-", "\u2010").partition(" ")
        font = QFont(self.font())
        while font.pixelSize() > SMALLEST and sum(self._widths(high, low, font)) > self.contentsRect().width():
            font.setPixelSize(font.pixelSize() - 1)
        return high, low, font

    def _widths(self, high: str, low: str, font: QFont) -> tuple[int, int]:
        metrics = QFontMetrics(font)
        return metrics.horizontalAdvance(high) + self._gap, metrics.horizontalAdvance(low)

    def widths(self) -> tuple[int, int]:
        """How much room the high, with the gap after it, and the low take."""
        return self._widths(*self._set())

    def paintEvent(self, event):
        """Both on one line, at the side the label is aligned to."""
        p = QPainter(self)
        p.setFont(self.font())
        high, low, font = self._set()
        p.setFont(font)
        area, (wide, rest) = self.contentsRect(), self.widths()
        x = area.left()
        if self.alignment() & Qt.AlignmentFlag.AlignRight:
            x = area.right() + 1 - wide - rest
        middle = Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextDontClip
        for text, ink in ((high, self.palette().color(self.foregroundRole())), (low, QColor(MUTED))):
            p.setPen(ink)
            p.drawText(QRectF(x, area.top(), wide, area.height()), int(middle), text)
            x += wide


def lbl(text: str = "", role: str = "body", tone: str | None = None, elided: bool = False) -> QLabel:
    """Create a label using the board type scale (see styles.py roles).

    elided=True gives a single-line label that ends in "…" when it runs out of room.
    """
    label = ElidedLabel(text) if elided else Words(text)
    # Names and headlines come from outside: never read them as markup
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setFont(display(label.font()) if role in DISPLAY_ROLES else tabular(label.font()))
    label.setProperty("role", role)
    if tone:
        label.setProperty("tone", tone)
    return label


def code(text: str) -> QLabel:
    """Something for a computer, such as a command, that wraps anywhere. Each character stands by itself: this typeface makes one sign
    of <= and joins ++, while a person may have to judge what is really there."""
    label = lbl(breakable(text), "mono")
    label.setWordWrap(True)
    font = label.font()
    for feature in ("calt", "liga"):
        font.setFeature(QFont.Tag(feature), 0)
    label.setFont(font)
    return label


def set_tone(widget: QWidget, tone: str | None):
    """Change a widget's tone property and re-apply the stylesheet."""
    if widget.property("tone") == tone:
        return
    widget.setProperty("tone", tone)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def button(text: str, tone: str | None = None, height: int = TOUCH) -> QPushButton:
    """A button. tone='signal' for the primary action, 'fault' for destructive."""
    btn = Button(text, tone)
    btn.setObjectName("BoardButton")
    btn.setFixedHeight(height)
    return btn


def chip(text: str) -> QPushButton:
    """A button that stays lit once chosen, for a row of choices."""
    btn = Button(text)
    btn.setObjectName("Chip")
    btn.setCheckable(True)
    btn.setMinimumHeight(TOUCH)
    return btn


class BoardRow(QFrame):
    """A tappable row separated from its neighbours by a rule.

    An optional flag paints a 4px bar in the row's tone on the left edge,
    which is how a row says "look at me" without boxing it.
    """
    clicked = pyqtSignal()

    def __init__(self, parent=None, ruled: bool = True):
        super().__init__(parent)
        self.setObjectName("BoardRow" if ruled else "")
        self._flag = None

    def set_flag(self, tone: str | None):
        """A tone from TONES, or None for no bar."""
        if tone != self._flag:
            self._flag = tone
            self.update()

    def mousePressEvent(self, event):
        self.setProperty("pressed", True)
        self.style().polish(self)
        event.accept()

    def mouseReleaseEvent(self, event):
        self.setProperty("pressed", False)
        self.style().polish(self)
        if self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
        event.accept()

    def paintEvent(self, event):
        super().paintEvent(event)
        if self._flag in TONES:
            p = QPainter(self)
            p.fillRect(QRectF(0, 10, 4, self.height() - 20), QColor(TONES[self._flag]))


class TouchScroll(QScrollArea):
    """Scroll area without a frame. TouchRouter moves it along with the finger."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)


class Slider(QSlider):
    """A track lit up to a cut handle."""

    def __init__(self):
        super().__init__(Qt.Orientation.Horizontal)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, y, side = self.width(), self.height() / 2, 40
        part = (self.value() - self.minimum()) / max(1, self.maximum() - self.minimum())
        x = part * (w - side)
        p.fillRect(QRectF(0, y - 3, w, 6), alpha(TEXT, 0.14))
        p.fillRect(QRectF(0, y - 3, x + side / 2, 6), edge_gradient(0, w))
        p.fillPath(cut_path(QRectF(x, y - side / 2, side, side), 11), QColor(MINT))


class Rule(QFrame):
    """A 1px horizontal rule."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(1)
        self.setStyleSheet(f"background: {rgba(TEXT, 0.14)}; border: none;")


class Figure(BoardRow):
    """One large number with its name under it. A swatch ties it to a line in the chart."""

    def __init__(self, name: str, role: str = "figure", swatch: str | None = None):
        super().__init__(ruled=False)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 4, 0, 6)
        v.setSpacing(0)
        self.value = lbl("–", role)
        v.addWidget(self.value)
        line = QHBoxLayout()
        line.setSpacing(10)
        if swatch:
            mark = QWidget()
            mark.setFixedSize(20, 5)
            mark.setStyleSheet(f"background: {swatch};")
            line.addWidget(mark, 0, Qt.AlignmentFlag.AlignVCenter)
        self.name = lbl(name, "note")
        line.addWidget(self.name)
        line.addStretch()
        v.addLayout(line)

    def show_value(self, text: str, tone: str | None = None, name: str | None = None):
        """name replaces what stands under it, for a unit that changes with the number."""
        if name is not None:
            self.name.setText(name)
        self.value.setText(text)
        set_tone(self.value, tone)


# Hours (0 is live), what the chip says, and what stands under the left of the chart
HISTORY_RANGES = [(0, "10 min", "10 min ago"), (24, "24 h", "24 h ago"), (168, "7 days", "7 days ago")]


class RangePicker(QWidget):
    """Chips choosing how far back a chart looks. Hours; 0 is the live view."""

    changed = pyqtSignal(int)       # Hours

    def __init__(self, chart: LineChart, parent=None):
        super().__init__(parent)
        self.hours = 0
        self._chart = chart
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self._group = QButtonGroup(self)
        for i, (_, text, _) in enumerate(HISTORY_RANGES):
            c = chip(text)
            c.setChecked(i == 0)
            self._group.addButton(c, i)
            row.addWidget(c)
        self._group.idClicked.connect(self._pick)

    def choose(self, hours: int):
        """One of HISTORY_RANGES by its hours, as if its chip was tapped."""
        index = next((i for i, (h, *_) in enumerate(HISTORY_RANGES) if h == hours), 0)
        self._group.button(index).setChecked(True)
        self._pick(index)

    def _pick(self, index: int):
        """Empty the chart; whoever listens to `changed` fills it again."""
        hours, _, caption = HISTORY_RANGES[index]
        if hours == self.hours:
            return
        self.hours = hours
        self._chart.set_captions(caption)
        self._chart.set_series([])
        self._chart.set_message("Loading…")
        self.changed.emit(hours)


class Dot(QWidget):
    """A small filled status circle."""

    def __init__(self, size: int = 12, parent=None):
        super().__init__(parent)
        self._color = QColor(FAINT)
        self.setFixedSize(size, size)

    def set_tone(self, tone: str):
        """A tone from TONES; 'dim' and anything unknown are faint."""
        self._color = QColor(FAINT if tone == 'dim' else TONES.get(tone, FAINT))
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self._color)
        p.drawEllipse(QRectF(self.rect()))


class ClockFace(QWidget):
    """Very large text painted from its cap height, without QLabel's line padding. comma leaves room under the line."""

    def __init__(self, pixel_size: int, weight=QFont.Weight.DemiBold, parent=None, comma: bool = False):
        super().__init__(parent)
        self._text = ""
        self._font = display(QFont(FONT))
        self._font.setPixelSize(pixel_size)
        self._font.setWeight(weight)
        self._metrics = QFontMetricsF(self._font)
        # Digits stop at the baseline; a comma hangs below it
        self.setFixedHeight(int(self._metrics.capHeight()) + (pixel_size // 6 if comma else 4))

    def setText(self, text: str):
        """Painted again only when it changed."""
        if text != self._text:
            self._text = text
            self.update()

    def text(self) -> str:
        """What it shows now."""
        return self._text

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setFont(self._font)
        p.setPen(QColor(TEXT))
        # Nudge left by the first glyph's side bearing so the digits align with text below
        bearing = self._metrics.leftBearing(self._text[0]) if self._text else 0
        p.drawText(QPointF(-bearing, self._metrics.capHeight() + 2), self._text)


class WeatherIcon(QWidget):
    """One of the line icons in assets/img/weather."""

    _cache: ClassVar[dict[str, QSvgRenderer]] = {}     # Shared by all of them, by name

    def __init__(self, size: int, parent=None):
        super().__init__(parent)
        self._name = None
        self.setFixedSize(size, size)

    def set_icon(self, name: str | None):
        """A name from weather_icon(); None for nothing."""
        if name != self._name:
            self._name = name
            self.update()

    def paintEvent(self, event):
        if not self._name:
            return
        if self._name not in self._cache:
            with open(os.path.join(ICON_DIR, f"{self._name}.svg"), encoding='utf-8') as f:
                self._cache[self._name] = QSvgRenderer(LOOK.paint(f.read()).encode())
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._cache[self._name].render(p, QRectF(self.rect()))
