"""
Markets: one price large, with its chart across the screen; the others wait
along the bottom and take its place when tapped.
"""

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from logic.coins import MOST, RATE, USUAL, histories, quotes
from logic.coins import name as name_of
from theme import TOUCH
from ui.sorting import SortGrid

from .kit import (
    SIDE,
    BoardRow,
    ClockFace,
    Sparkline,
    fmt_ago,
    fmt_price,
    lbl,
    set_tone,
    stale_note,
)

TODAY, HALF_YEAR = "today", "in 6 months"         # What the change covers: of a coin, of the euro


def span(key: str) -> str:
    """What the change of this quote covers."""
    return HALF_YEAR if key == RATE else TODAY


def change_text(percent: float | None) -> str:
    """ "▲ 1.25%"; "" when unknown."""
    return "" if percent is None else f"{'▲' if percent >= 0 else '▼'} {abs(percent):.2f}%"


def change_tone(percent: float | None) -> str | None:
    """Mint for up, red for down."""
    return None if percent is None else 'rise' if percent >= 0 else 'fault'


class _Quote(BoardRow):
    """A price along the bottom."""

    def __init__(self, name: str):
        super().__init__(ruled=False)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 10, 0, 8)
        v.setSpacing(2)
        self.name = lbl(name, "note")
        self.price = lbl("–", "lead")
        self.change, self.span = lbl("", "note"), lbl("", "note", "dim")
        for w in (self.name, self.price):
            v.addWidget(w)
        line = QHBoxLayout()
        line.setSpacing(10)
        line.addWidget(self.change)
        line.addWidget(self.span, 1)
        v.addLayout(line)


class MarketsPage(QWidget):
    """The chosen quote with its chart, all four to choose from, and a crypto headline."""

    detail_requested = pyqtSignal(dict)     # Quotes, rates and their histories, for CryptoDialog
    article_clicked = pyqtSignal(dict)
    order_changed = pyqtSignal(list)        # The keys of the quotes

    def __init__(self, parent=None, order=None, coins=USUAL):
        super().__init__(parent)
        self._keys, self._wanted = (*coins, RATE), order
        order = self._in_order()
        self._payload = {}
        self._quotes = {}
        self._chosen = order[0]
        self._article = None

        root = QVBoxLayout(self)
        root.setContentsMargins(SIDE, 14, SIDE, 24)
        root.setSpacing(0)
        self.main = BoardRow(ruled=False)
        self.main.clicked.connect(lambda: self._payload and self.detail_requested.emit(self._payload))
        v = QVBoxLayout(self.main)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.name = lbl("", "lead")
        self.price = ClockFace(132, comma=True)
        self.price.setText("–")
        self.change = lbl("", "lead")
        self.note = lbl("", "text")
        v.addWidget(self.name)
        v.addSpacing(16)
        v.addWidget(self.price)
        v.addSpacing(4)
        line = QHBoxLayout()
        line.setSpacing(18)
        line.addWidget(self.change)
        line.addWidget(self.note, 1, Qt.AlignmentFlag.AlignBottom)
        v.addLayout(line)
        v.addSpacing(10)
        self.chart = Sparkline()
        v.addWidget(self.chart, 1)
        root.addWidget(self.main, 1)
        root.addSpacing(12)

        self._rows = {}
        self.quotes = SortGrid(MOST + 1, 124, (28, 0))
        self._lay_out()
        self.quotes.reordered.connect(self.order_changed.emit)
        root.addWidget(self.quotes)

        self.headline = BoardRow(ruled=False)
        self.headline.setMinimumHeight(TOUCH)
        self.headline.clicked.connect(lambda: self._article and self.article_clicked.emit(self._article))
        h = QHBoxLayout(self.headline)
        h.setContentsMargins(0, 0, 0, 0)
        self.headline_text = lbl("", "note", elided=True)
        h.addWidget(self.headline_text)
        root.addWidget(self.headline)
        self._show()

    def _in_order(self) -> list[str]:
        """The quotes in the order someone gave them, then the rest."""
        keys = [k for k in dict.fromkeys(self._wanted or []) if k in self._keys]
        return keys + [k for k in self._keys if k not in keys]

    def _lay_out(self):
        for key in self._keys:
            if key not in self._rows:
                quote = self._rows[key] = _Quote(name_of(key))
                quote.clicked.connect(lambda k=key: self.choose(k))
        order = self._in_order()
        self.quotes.set_items([(k, self._rows[k]) for k in order])
        for key in [k for k in self._rows if k not in self._keys]:
            row = self._rows.pop(key)
            row.hide()
            row.deleteLater()
            self._quotes.pop(key, None)
        if self._chosen not in self._keys:
            self._chosen = order[0]

    def set_order(self, keys):
        """Keys of the quotes; what is missing follows after them."""
        self._wanted = keys
        self._lay_out()

    @property
    def chosen(self) -> str:
        """The key of the large quote."""
        return self._chosen

    def choose(self, key: str):
        """Show this quote large."""
        if key in self._rows:
            self._chosen = key
            self._show()

    def update_data(self, data: dict):
        """Newest figures on the page. data: a snapshot of the DataWorker."""
        crypto, fx = data.get('crypto') or {}, data.get('fx') or {}
        hist = histories(data)
        if quotes(data) != self._keys:          # Someone chose other coins
            self._keys = quotes(data)
            self._lay_out()
        for key in self._keys[:-1]:
            coin = crypto.get(key) or {}
            if coin:
                self._quotes[key] = (fmt_price(coin.get('eur')), coin.get('eur_24h_change'), hist[key],
                                     stale_note(data, 'crypto'))
        rate = fx.get('usd')
        if rate:
            first = hist[RATE][0] if hist[RATE] else None
            self._quotes[RATE] = (f"${rate:.4f}", (rate - first) / first * 100 if first else None, hist[RATE],
                                      stale_note(data, 'fx'))
        self._payload = {'crypto': crypto, 'fx': fx, 'coins': self._keys[:-1], 'coin_histories': hist, 'eurusd_history': hist[RATE]}
        self._article = next(iter(data.get('crypto_news') or []), None)
        if self._article:
            self.headline_text.setText(f"{self._article.get('title', '')}   {fmt_ago(self._article.get('published'))}")
        self._show()

    def _show(self):
        for key in self._keys:
            price, percent, history, stale = self._quotes.get(key, ("–", None, [], ""))
            tone = change_tone(percent)
            row = self._rows[key]
            row.price.setText(price)
            row.change.setText(change_text(percent))
            row.span.setText(span(key) if percent is not None else "")
            set_tone(row.change, tone)
            set_tone(row.name, 'live' if key == self._chosen else None)
            if key == self._chosen:
                self.name.setText(name_of(key))
                self.price.setText(price)
                self.change.setText(change_text(percent))
                set_tone(self.change, tone)
                self.note.setText(stale or (span(key) if percent is not None else "Waiting for the prices"))
                set_tone(self.note, 'warn' if stale else None)
                self.chart.set_values(history)
