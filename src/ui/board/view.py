"""
A view: a page that someone described, drawn as the dashboard draws everything. views.py has checked it and given its blocks a place.

All text comes from outside (an agent, a program, a container's name), so it is painted as it is and never read as markup.
"""

import logging

from PyQt6.QtCore import QRect, QRectF, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPainter
from PyQt6.QtWidgets import QAbstractButton, QWidget

from pagelist import Page
from readings import KINDS, Value, label, live, split, value
from theme import FAULT_TEXT, MINT, MUTED, TEXT, TOUCH, VIOLET, WARN, px
from views import COLUMNS, ROWS, Block, output, read

from .charts import Drawing, LineChart, Sparkline
from .draw import alpha, display, draw_text, text_font, typeset
from .kit import HISTORY_RANGES, SIDE, button
from .news import fit_lines
from .own import ACROSS, FOOT, TOP, USUAL_HEIGHT, USUAL_WIDTH, make_part

logger = logging.getLogger(__name__)

DOWN = 28                       # Between two rows
LINES = (MINT, VIOLET)          # On a chart
INKS = {'fault': FAULT_TEXT, 'warn': WARN}
STATES = {'waiting': "No figures yet", 'failed': "No answer"}
PERCENTS = ('cpu', 'ram', 'disk', 'usage')      # These have a top of their own
LEAST_RATE = 1e4               # Bytes per second at the top of a chart, or next to nothing would look like a lot


def place_of(block: Block, width: int = USUAL_WIDTH, height: int = USUAL_HEIGHT) -> QRect:
    """Where a block stands on a page of this size."""
    column, row = (width - 2 * SIDE + ACROSS) / COLUMNS, (height - TOP - FOOT + DOWN) / ROWS
    x, y, wide, high = block.at
    return QRect(round(SIDE + (x - 1) * column), round(TOP + (y - 1) * row), round(wide * column - ACROSS), round(high * row - DOWN))


def tone_of(block: Block, found: Value) -> str | None:
    """Amber past the limit that the description gives, else what the reading says of itself."""
    if block.warn and found.number is not None:
        sign, limit = block.warn
        if found.number > limit if sign == '>' else found.number < limit:
            return 'warn'
    return found.tone


def said(found: Value) -> str:
    """A reading in one line."""
    if found.state != 'ok':
        return found.text or STATES[found.state]
    return found.text or ", ".join(found.lines) or "None"


def _ink(found: Value, tone: str | None = None) -> str:
    return WARN if found.state == 'asks' else MUTED if found.state != 'ok' else INKS.get(tone or found.tone, TEXT)


class _Painted(Drawing):
    """A block that is only text."""

    def __init__(self, block: Block, parent=None):
        super().__init__(parent)
        self.block = block
        self._seen = None

    def fill(self, data: dict):
        """Take from a snapshot what this block shows; painted again only when that changed."""
        found = [output(self.block, data)] if self.block.ask else [value(r, data) for r in self.block.reads]
        if found != self._seen:
            self._seen = found
            self.redraw()

    def title(self, p: QPainter) -> int:
        """At the top. Returns where the rest begins."""
        if not self.block.title:
            return 0
        p.setFont(text_font(px(22), QFont.Weight.DemiBold))
        high = p.fontMetrics().height()
        draw_text(p, QRectF(0, 0, self.width(), high), self.block.title, TEXT)
        return high + 10

    def lines(self, p: QPainter, top: int, text: str, ink: str, size: int):
        """Wrapped, with "…" when it doesn't fit."""
        p.setFont(text_font(size))
        high = QFontMetrics(p.font()).height() + 2
        room = max(1, (self.height() - top) // high)
        shown = [line for part in typeset(text).splitlines() for line in (fit_lines(p.font(), part, self.width(), room) if part else [""])]
        if len(shown) > room:
            shown = [*shown[:room - 1], shown[room - 1].rstrip("…") + "…"]
        for i, line in enumerate(shown):
            draw_text(p, QRectF(0, top + i * high, self.width(), high), line, ink)


class _Tap(QAbstractButton):
    """Lies over a block with a command, so a tap opens what it does."""

    def paintEvent(self, event):
        """What is under it shows."""


class FigureBlock(_Painted):
    """One large number with its name under it."""

    def draw(self, p):
        """The number grows with the block, until it no longer fits its width."""
        found = self._seen[0] if self._seen else Value(state='waiting')
        good = found.state == 'ok'
        name, note = text_font(px(21)), "" if good else said(found)
        small = QFontMetrics(name).height()
        text = typeset(found.text) if good else "–"
        size = max(44, min(120, round((self.height() - 2 * small) * 0.7)))
        font = display(text_font(size, QFont.Weight.DemiBold))
        while size > 44 and QFontMetrics(font).horizontalAdvance(text) > self.width():
            size -= 4
            font.setPixelSize(size)
        p.setFont(font)
        high = p.fontMetrics().height()
        draw_text(p, QRectF(0, 0, self.width(), high), text, _ink(found, tone_of(self.block, found)))
        p.setFont(name)
        draw_text(p, QRectF(0, high, self.width(), small), self.block.title, MUTED)
        if note:
            draw_text(p, QRectF(0, high + small, self.width(), small), note, _ink(found))


class TextBlock(_Painted):
    """Words of the description, or of a reading."""

    def draw(self, p):
        """What someone wrote is for reading; what a reading says is short and may be larger."""
        top = self.title(p)
        if self.block.wrong or self.block.text:
            self.lines(p, top, self.block.wrong or self.block.text, MUTED if self.block.wrong else TEXT, px(21))
            return
        found = self._seen[0] if self._seen else Value(state='waiting')
        good = found.state == 'ok' and not found.lines
        self.lines(p, top, "\n".join(filter(None, [found.text, *found.lines])) or said(found), _ink(found), px(28 if good else 21))


class ListBlock(_Painted):
    """Names with what they are worth, or the lines of one reading."""

    def rows(self) -> list[tuple[str, str, str]]:
        """Name, value and the colour of the value."""
        seen = self._seen or [Value(state='waiting')] * max(1, len(self.block.reads))
        if len(seen) == 1 and seen[0].lines and seen[0].state == 'ok':
            pairs = self.block.reads and split(self.block.reads[0])[0] in ('containers', 'processes')
            return [(*line.rpartition(": ")[::2], MUTED) if pairs else (line, "", TEXT) for line in seen[0].lines]
        if len(seen) == 1:
            return [(line, "", _ink(seen[0])) for line in (said(seen[0]), *seen[0].lines)]
        return [(label(r), said(found), _ink(found)) for r, found in zip(self.block.reads, seen, strict=True)]

    def draw(self, p):
        """As many as fit; the last line says how many there are more."""
        top, rows = self.title(p), self.rows()
        p.setFont(text_font(px(21)))
        high = p.fontMetrics().height() + 6
        room = max(1, (self.height() - top) // high)
        high = min(high + 14, (self.height() - top) // max(1, min(len(rows), room)))
        more = len(rows) - room + 1 if len(rows) > room else 0
        for i, (name, worth, ink) in enumerate(rows[:room - 1] if more else rows):
            line = QRectF(0, top + i * high, self.width(), high)
            wide = min(p.fontMetrics().horizontalAdvance(typeset(worth)) + 2, self.width() * 0.6) if worth else 0
            draw_text(p, line.adjusted(self.width() - wide, 0, 0, 0), worth, ink, right=True)
            draw_text(p, line.adjusted(0, 0, -wide - 16 * bool(wide), 0), name, TEXT if worth else ink)
        if more:
            draw_text(p, QRectF(0, top + (room - 1) * high, self.width(), high), f"and {more} more", MUTED)


class _ChartHead(_Painted):
    """The title at the left; at the right what each line is and its value now."""

    def draw(self, p):
        """The names of the lines go first when it gets tight."""
        reads = self.block.reads
        seen = self._seen or [Value(state='waiting')] * len(reads)
        names = [label(r) for r in reads]
        p.setFont(text_font(px(21)))
        x, most = float(self.width()), self.width() * (0.42 if len(reads) == 1 else 0.36)
        for i in reversed(range(len(reads))):
            text, name = said(seen[i]) if seen[i].state == 'ok' else "–", f"{names[i]}  " if len(reads) > 1 else ""
            worth, named = (p.fontMetrics().horizontalAdvance(typeset(t)) + 2 * bool(t) for t in (text, name))
            wide = min(most, worth + named)
            draw_text(p, QRectF(x - worth, 0, worth, self.height()), text, TEXT)
            draw_text(p, QRectF(x - wide, 0, max(0, wide - worth), self.height()), name, TEXT)
            x -= max(wide, worth) + 10
            if len(reads) > 1:
                p.fillRect(QRectF(x - 20, self.height() / 2 - 2, 20, 5), QColor(LINES[i]))
                x -= 20 + 22
        if len(reads) == 1 or self.block.title != " and ".join(names):
            p.setFont(text_font(px(22), QFont.Weight.DemiBold))
            draw_text(p, QRectF(0, 0, x - 6, self.height()), self.block.title, TEXT)


class ChartBlock(QWidget):
    """One or two numbers over time."""

    def __init__(self, block: Block, parent=None):
        super().__init__(parent)
        self.block = block
        self._kept: dict[str, list] = {}       # A day or a week, once it is read
        self.head = _ChartHead(block, self)
        kinds = [split(r)[0] for r in block.reads]
        kind = kinds[0]
        if kind == 'price' and len(block.reads) == 1:
            self.chart = Sparkline(parent=self)         # From its lowest to its highest, or it would be a flat line
        else:
            rate = kind in ('down', 'up')
            self.chart = LineChart(100 if all(k in PERCENTS for k in kinds) else None, KINDS[kind].show, LEAST_RATE if rate else 1,
                                   next(c for h, _, c in HISTORY_RANGES if h == block.hours), parent=self)
            self.chart.set_message("Collecting figures…")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        high = QFontMetrics(text_font(px(22))).height() + 4
        self.head.setGeometry(0, 0, self.width(), high)
        self.chart.setGeometry(0, high + 8, self.width(), max(0, self.height() - high - 8))

    def fill(self, data: dict):
        """The value now, and the live line."""
        self.head.fill(data)
        if not self.block.hours:
            self._show({r: live(r, data) for r in self.block.reads})
        elif self.block.hours == 24:
            days = data.get('coin_histories') or {}         # The market keeps the last day of a coin
            for r in self.block.reads:
                kind, coin = split(r)
                if kind == 'price' and len(days.get(coin) or []) > 1:
                    self._kept[r] = days[coin]
            self._show(self._kept)

    def show_history(self, found: dict[tuple[str, int], list]):
        """What the database had, by reading and hours."""
        for r in self.block.reads:
            if (r, self.block.hours) in found and not (self._kept.get(r) and split(r)[0] == 'price' and self.block.hours == 24):
                self._kept[r] = found[r, self.block.hours]
        self._show(self._kept)

    def _show(self, series: dict[str, list]):
        if isinstance(self.chart, Sparkline):
            self.chart.set_values(series.get(self.block.reads[0]))
        else:
            self.chart.set_series([(series.get(r), LINES[i], not i) for i, r in enumerate(self.block.reads)])


PAINTED = {'figure': FigureBlock, 'text': TextBlock, 'list': ListBlock, 'chart': ChartBlock}


class ViewPage(QWidget):
    """One view out of the page book."""

    wanted = pyqtSignal(str, object)      # Passed on from the widgets
    pressed = pyqtSignal(list)            # The command of a button, as words
    asked = pyqtSignal(object)            # The Ask of a block that was tapped

    def __init__(self, page: Page, thresholds=None, parent=None):
        super().__init__(parent)
        self.page = page
        self.history_at = 0.0             # When the longer charts were read last
        self.blocks = read(page.blocks)
        self.parts = [self._part(block, thresholds) for block in self.blocks]
        self.taps = [(self._tap(block.ask), part) for block, part in zip(self.blocks, self.parts, strict=True) if block.ask and not block.wrong]
        self._lay_out()

    def _part(self, block: Block, thresholds) -> QWidget:
        if block.type == 'widget' and not block.wrong:
            part = make_part(block.widget, place_of(block), thresholds)
            part.wanted.connect(self.wanted)
        elif block.type == 'button' and not block.wrong:
            part = button(block.title)
            part.clicked.connect(lambda _on, words=block.do: self.pressed.emit(list(words)))
        else:
            part = (TextBlock if block.wrong else PAINTED[block.type])(block)
        part.setParent(self)
        return part

    def _tap(self, ask) -> _Tap:
        tap = _Tap(self)
        tap.setAccessibleName("What this block runs")
        tap.clicked.connect(lambda: self.asked.emit(ask))
        return tap

    def _lay_out(self):
        for block, part in zip(self.blocks, self.parts, strict=True):
            place = place_of(block, self.width(), self.height())
            if block.type == 'button' and not block.wrong:
                place = QRect(place.x(), place.center().y() - TOUCH // 2, place.width(), TOUCH)
            part.setGeometry(place)
        for tap, part in self.taps:
            tap.setGeometry(part.geometry())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._lay_out()

    def update_data(self, data: dict):
        """Pass a snapshot on; a block that fails doesn't take the others along."""
        for block, part in zip(self.blocks, self.parts, strict=True):
            if hasattr(part, 'fill'):
                try:
                    part.fill(data)
                except Exception as e:      # The others still have something to show
                    logger.error("Block %s failed: %s", block.type, type(e).__name__)

    def ranges_wanted(self) -> set[tuple[str, int]]:
        """The readings on a chart that looks further back than ten minutes, with its hours."""
        return {(r, b.hours) for b in self.blocks if b.type == 'chart' and not b.wrong and b.hours for r in b.reads}

    def show_history(self, found: dict[tuple[str, int], list]):
        """What ranges_wanted() asked for."""
        for part in self.parts:
            if isinstance(part, ChartBlock):
                part.show_history(found)

    def paintEvent(self, event):
        """Thin lines at the left and the top of what doesn't stand at the edge."""
        p, ink = QPainter(self), alpha(TEXT, 0.14)
        for block in self.blocks:
            place = place_of(block, self.width(), self.height())
            if place.left() > SIDE + 1:
                p.fillRect(place.left() - ACROSS // 2, place.top(), 1, place.height(), ink)
            if place.top() > TOP + 1:
                p.fillRect(place.left(), place.top() - DOWN // 2, place.width(), 1, ink)
