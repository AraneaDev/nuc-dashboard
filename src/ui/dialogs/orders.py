"""
What people asked the dashboard to keep an eye on: the list, and one of them with its switches.

Orders are given in the chat or on the command line. Nothing here tells an agent what it shows.
"""

import time

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

import orders
from ui.base import TouchDialog
from ui.board.draw import EmptyState, Switch
from ui.board.kit import BoardRow, Dot, code, lbl
from ui.board.wording import breakable
from ui.utils import clear_layout

from .confirm import ask
from .parts import in_columns

AGAIN_MS = 2000
VALUE_WIDTH = 190


def standing(app, order: orders.Order) -> tuple[str, str]:
    """How it stands, for the person at the screen: the colour of its dot, and what it is now."""
    data = app.last_data or {}
    if order.wrong:
        return 'warn', "Broken"
    if order.paused:
        return 'dim', "Paused"
    if orders.waits(order, data):
        return 'dim', "Waits for your yes"
    wrong = app.orders.off(order.id) or app.orders.blind(order.id)
    return 'warn' if wrong else 'rise', orders.shown(order, data)


class OrdersDialog(TouchDialog):
    """All of them. A tap opens one."""

    LEAST = 360

    def __init__(self, app, parent=None):
        """app: the main window, which knows the orders and the figures."""
        super().__init__(parent, self.WIDEST, title="What I watch", area="Assistant")
        self._app, self.rows = app, []
        self._list = QWidget()
        self._box = QVBoxLayout(self._list)
        self._box.setContentsMargins(0, 0, 0, 0)
        self.body_layout.addWidget(self._list)
        self.empty = EmptyState("Nothing yet", "Ask the assistant: “Tell me when the NAS has less than 1 TB left.”")
        self.body_layout.addWidget(self.empty, 1)
        self.body_layout.addStretch()
        self._again = QTimer(self)
        self._again.timeout.connect(self._show)
        self._again.start(AGAIN_MS)
        self._labels: dict[int, tuple] = {}
        self.fill()

    def follow(self):
        """They changed, here or by a command."""
        self.fill()

    def fill(self):
        """All rows anew."""
        clear_layout(self._box)
        found = self._app.standing_orders()
        self._labels = {}
        self.rows = [self._row(o) for o in found]
        if self.rows:
            box = QWidget()
            box.setLayout(in_columns(self.rows, 1 if len(found) <= 5 else 2))
            self._box.addWidget(box)
        self._list.setVisible(bool(found))
        self.empty.setVisible(not found)
        self._show()
        self.refit()

    def _show(self):
        for order in self._app.standing_orders():
            if order.id in self._labels:
                dot, value = self._labels[order.id]
                tone, text = standing(self._app, order)
                dot.set_tone(tone)
                value.setText(text)

    def _row(self, order: orders.Order) -> QWidget:
        row = BoardRow()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 8, 0, 8)
        h.setSpacing(14)
        dot, value = Dot(12), lbl("", "text", "paper", elided=True)
        h.addWidget(dot)
        words = QVBoxLayout()
        words.setSpacing(0)
        words.addWidget(lbl(order.name, "text", "paper", elided=True))
        words.addWidget(lbl(orders.words(order), "note", elided=True))
        h.addLayout(words, 1)
        value.setFixedWidth(VALUE_WIDTH)
        value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        h.addWidget(value)
        row.clicked.connect(lambda: OrderDialog(self._app, order.id, self.host).exec())
        self._labels[order.id] = dot, value
        return row


class OrderDialog(TouchDialog):
    """Everything about one of them."""

    def __init__(self, app, number: int, parent=None):
        """app: as for OrdersDialog; number: which one."""
        super().__init__(parent, self.WIDEST, title="What I watch", area="Assistant")
        self._app, self._number = app, number
        self.body_layout.setSpacing(6)
        order = self._order
        self._name, self._rule, self._now = lbl("", "lead"), lbl("", "text"), lbl("", "note")
        for label in (self._name, self._rule, self._now):
            label.setWordWrap(True)
            self.body_layout.addWidget(label)
        self._ask = order.ask if order else None
        if self._ask:
            self.body_layout.addWidget(code(self._ask.command))
        switches = QHBoxLayout()
        switches.setSpacing(56)
        self.loud, self.pause = (self._switch(switches, *what) for what in (("Say it aloud", "loud"), ("Pause", "pause")))
        self.body_layout.addSpacing(6)
        self.body_layout.addLayout(switches)
        self.body_layout.addStretch()
        self.gone = self.add_footer_button("Remove", self._remove, 'fault')
        if self._ask:
            self.read = self.add_footer_button("Look at the command", lambda: app.sheets.command(self._ask), 'signal')
        self._again = QTimer(self)
        self._again.timeout.connect(self._show)
        self._again.start(AGAIN_MS)
        self._show()

    @property
    def _order(self) -> orders.Order | None:
        return next((o for o in self._app.standing_orders() if o.id == self._number), None)

    def _switch(self, row: QHBoxLayout, text: str, command: str) -> Switch:
        switch = Switch(text)
        one = QHBoxLayout()
        one.addWidget(lbl(text, "title"))
        one.addStretch()
        one.addWidget(switch)
        row.addLayout(one, 1)
        switch.toggled.connect(lambda on: self._run("order", command, str(self._number), "on" if on else "off"))
        return switch

    def follow(self):
        """It changed elsewhere, or is gone."""
        order = self._order
        if not order or order.ask != self._ask:         # What stands here in full is another command now
            self.reject()
            return
        self._show()
        self.refit()

    def _show(self):
        order = self._order
        if not order:
            return
        self._name.setText(breakable(order.name))
        self._rule.setText(breakable(orders.words(order)))
        since = self._app.orders.off(order.id)
        text = standing(self._app, order)[1]
        self._now.setText(breakable(f"Now: {text}" + (f". Went off on {time.strftime('%d %B at %H:%M', time.localtime(since))}" if since else "")))
        for switch, on in ((self.loud, order.loud), (self.pause, order.paused)):
            switch.blockSignals(True)
            switch.setChecked(on)
            switch.setEnabled(not order.wrong)
            switch.blockSignals(False)

    def _run(self, *words: str):
        result = self._app.commands.run(list(words))
        if not result['ok']:
            toasts = getattr(self.host, 'alert_overlay', None)
            if toasts:
                toasts.say(result['text'], alarm=True)
            self._show()

    def _remove(self):
        order = self._order
        if order and ask("Stop watching this?", order.name, "Remove", self.host):
            self._run("order", "remove", str(self._number))
