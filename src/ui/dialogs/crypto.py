"""
The markets with larger charts and the range each has moved in.
"""

from PyQt6.QtWidgets import QGridLayout, QHBoxLayout, QWidget

from logic.coins import RATE, histories, name, quotes
from ui.base import TouchDialog
from ui.board.charts import Sparkline
from ui.board.kit import lbl
from ui.board.markets import span
from ui.utils import vbox
from wording import compact_eur, fmt_price

from .parts import Readable


class CryptoDetailDialog(Readable, TouchDialog):
    """The four quotes, two by two. data: a snapshot of the DataWorker."""
    def __init__(self, data, parent=None):
        super().__init__(parent, self.WIDEST, title="Rates", area="Markets")
        self.data = data
        crypto, fx = data.get('crypto') or {}, data.get('fx') or {}
        found = histories(data)
        grid = QGridLayout()
        grid.setHorizontalSpacing(48)
        grid.setVerticalSpacing(22)
        for i, key in enumerate(quotes(data)):
            history = [v for v in found[key] if v]
            coin = crypto.get(key) or {}
            if key == RATE:
                rate = fx.get('usd')
                price, money = (f"${rate:.4f}" if rate else "–"), (lambda v: f"${v:.4f}")
                change = (rate - history[0]) / history[0] * 100 if rate and history else None
                note = ""
            else:
                price, money = (fmt_price(coin.get('eur')) if coin else "–"), fmt_price
                change = coin.get('eur_24h_change')
                note = f"Worth {compact_eur(coin.get('eur_market_cap'))}, volume {compact_eur(coin.get('eur_24h_vol'))}"
            grid.addWidget(self._tile(name(key), span(key), price, change, note, history, money), i // 2, i % 2)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        self.body_layout.addLayout(grid)

    @staticmethod
    def _tile(name, span, price, change, note, history, money):
        tile = QWidget()
        v = vbox(6, tile, edges=(0, 0, 0, 8))
        head = QHBoxLayout()
        head.addWidget(lbl(name, "title"))
        head.addStretch()
        head.addWidget(lbl(price, "value"))
        v.addLayout(head)
        row = QHBoxLayout()
        row.addWidget(lbl(note, "meta", elided=True), 1)
        if change is not None:
            row.addWidget(lbl(span, "label"))
            row.addSpacing(8)
            row.addWidget(lbl(f"{'▲' if change >= 0 else '▼'} {abs(change):.2f}%", "body", 'rise' if change >= 0 else 'fault'))
        v.addLayout(row)
        spark = Sparkline()
        spark.setFixedHeight(92)
        spark.set_values(history)
        v.addWidget(spark)
        if history:
            v.addWidget(lbl(f"Low {money(min(history))}, high {money(max(history))}", "meta"))
        return tile
