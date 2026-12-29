"""
Using the phone app away from home: turning it on, and the code each phone scans once.
"""

import segno
from PyQt6 import sip
from PyQt6.QtCore import QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from away import AwayError, home_address, is_ip
from pagebook import Refused
from theme import FAULT_TEXT, TOUCH
from ui.base import TouchDialog
from ui.board.draw import Switch
from ui.board.kit import BoardRow, button, fmt_ago, lbl
from ui.utils import clear_layout

from .confirm import ask
from .parts import field

SHOWN_S = 300           # A code doesn't stay on the screen for longer
LOOK_MS = 5000          # How often to ask WireGuard who was there


class _Code(QWidget):
    """A QR code, dark on white as cameras like it."""

    SIDE = 520

    def __init__(self, text: str):
        super().__init__()
        self._rows = [bytes(row) for row in segno.make(text, error='l', micro=False).matrix]
        self.setFixedSize(self.SIDE, self.SIDE)

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("white"))
        count = len(self._rows) + 8         # Four empty ones around it belong to the code
        size = self.width() // count
        edge = (self.width() - size * (count - 8)) // 2
        for y, row in enumerate(self._rows):
            for x, dark in enumerate(row):
                if dark:
                    p.fillRect(QRectF(edge + x * size, edge + y * size, size, size), QColor("black"))


class AwayCodeDialog(TouchDialog):
    """The key of one phone. Once this closes nobody can get it back; the phone would need a new code."""

    private = True      # Neither the assistant nor a phone may look

    def __init__(self, name: str, settings: str, parent=None):
        """settings: from Away.invite()."""
        super().__init__(parent, 1140, title=name, area="Away")
        row = QHBoxLayout()
        row.setSpacing(44)
        row.addWidget(_Code(settings))
        words = QVBoxLayout()
        words.setSpacing(16)
        words.addStretch()
        words.addWidget(lbl("Scan this on that phone", "title"))
        for step in ("1.  Install WireGuard from the Play Store or App Store.", "2.  Tap +, then “Scan from QR code”, and name it NUC.",
                     "3.  Turn it on and open the NUC app as always."):
            line = lbl(step, "text")
            line.setWordWrap(True)
            words.addWidget(line)
        note = lbl("Only for this phone, and shown once. Whoever scans it holds its key.", "meta")
        note.setWordWrap(True)
        words.addWidget(note)
        words.addStretch()
        row.addLayout(words, 1)
        self.body_layout.addLayout(row)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.reject)
        self._timer.start(SHOWN_S * 1000)


class AwayDialog(TouchDialog):
    """The switch, the address and the port at the left; the phones at the right."""

    private = True      # Nothing here is for an agent, or for a phone that works the screen

    def __init__(self, away, phones, public_ip, load, parent=None):
        """phones: gives the paired ones. public_ip: gives the address the internet sees. load: DashboardApp._load."""
        super().__init__(parent, *self.FULL, title="Away from home", area="Phones")
        self._away, self._phones, self._public_ip, self._load = away, phones, public_ip, load
        self._busy, self._used, self._states = False, {}, {}
        across = QHBoxLayout()
        across.setSpacing(56)
        across.addLayout(self._settings(), 9)
        across.addLayout(self._list(), 11)
        self.body_layout.addLayout(across, 1)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._look)
        self._timer.start(LOOK_MS)
        self._lay_out()
        self._show()
        self._look()

    def _settings(self) -> QVBoxLayout:
        col = QVBoxLayout()
        col.setSpacing(14)
        top = QHBoxLayout()
        self.state = lbl("", "title")
        self.switch = Switch("Use phones away from home")
        self.switch.setChecked(self._away.on)
        self.switch.clicked.connect(self._turn)
        top.addWidget(self.state, 1)
        top.addWidget(self.switch)
        col.addLayout(top)
        self.hint = lbl("", "text")
        self.hint.setWordWrap(True)
        col.addWidget(self.hint)
        row = QHBoxLayout()
        row.setSpacing(12)
        self.address, self.port = QLineEdit(self._away.address), QLineEdit(str(self._away.port))
        self.address.setMaxLength(253)
        self.port.setMaxLength(5)
        self.port.setInputMethodHints(Qt.InputMethodHint.ImhDigitsOnly)
        for edit in (self.address, self.port):
            edit.setFixedHeight(TOUCH)
            edit.textChanged.connect(self._show)
        row.addWidget(field("Address or name", self.address), 3)
        row.addWidget(field("UDP port", self.port), 1)
        col.addLayout(row)
        self.use = button("Use this", 'signal')
        self.use.clicked.connect(self._choose)
        col.addWidget(self.use)
        self.problem = lbl("", "meta")
        self.problem.setWordWrap(True)
        self.problem.setStyleSheet(f"color: {FAULT_TEXT};")
        col.addWidget(self.problem)
        col.addStretch()
        return col

    def _list(self) -> QVBoxLayout:
        col = QVBoxLayout()
        col.setSpacing(0)
        self._rows = QVBoxLayout()
        self._rows.setSpacing(0)
        col.addLayout(self._rows)
        col.addStretch()
        return col

    # -- what shows ---------------------------------------------------------------------
    def _lay_out(self):
        clear_layout(self._rows)
        self._states = {}
        phones = self._phones()
        if not phones:
            words = lbl("Pair a phone first, at home. Then it can get its code here.", "text")
            words.setWordWrap(True)
            self._rows.addWidget(words)
        for phone in phones:
            row = BoardRow()
            row.setFixedHeight(84)
            h = QHBoxLayout(row)
            h.setContentsMargins(4, 0, 4, 0)
            words = QVBoxLayout()
            words.setSpacing(2)
            words.addStretch()
            words.addWidget(lbl(phone['name'], "title", elided=True))
            state = lbl("", "meta", elided=True)
            words.addWidget(state)
            words.addStretch()
            h.addLayout(words, 1)
            code = button("New code" if self._away.has(phone['id']) else "Show code")
            code.setMinimumWidth(170)
            code.clicked.connect(lambda _on=False, p=phone: self._invite(p))
            h.addWidget(code)
            self._states[phone['id']] = state, code
            self._rows.addWidget(row)
        self._show_phones()

    def _show_phones(self):
        old = self._away.outdated(self._public_ip())
        for device, (state, code) in self._states.items():
            at = max(self._used.get(device, 0), self._away.seen(device))
            state.setText("Has no code yet" if not self._away.has(device) else "New address: needs a new code" if device in old
                          else f"Connected {fmt_ago(at)}" if at else "Has its code, not connected yet")
            code.setEnabled(self._away.on and not self._busy)

    def _show(self):
        on, ip = self._away.on, self._public_ip()
        self.state.setText("One moment…" if self._busy else "On" if on else "Off")
        self.switch.setChecked(on)
        self.switch.setEnabled(not self._busy)
        self.hint.setText(f"Your router has to pass UDP port {self._away.port} on to {home_address() or 'this machine'}." if on else
                          "Paired phones can reach the dashboard from anywhere, through a tunnel of its own. Nothing else on your network opens up.")
        self.address.setPlaceholderText(ip if is_ip(ip) else "Your own address")
        self.use.setEnabled(not self._busy and (self.address.text().strip() != self._away.address or self.port.text() != str(self._away.port)))
        self._show_phones()

    def _look(self):
        """Ask WireGuard who was there; not while the last question is still out."""
        if self._away.on and not self._busy:
            self._load(self._away.handshakes, self._heard, lambda _why: None)

    def _heard(self, used: dict):
        if not sip.isdeleted(self):
            self._used = used
            self._show_phones()

    # -- changing it --------------------------------------------------------------------
    def _do(self, change, then=None):
        """Do it on a side thread, and then show how it stands or why it didn't work."""
        if self._busy:
            return
        self._busy = True
        self.problem.setText("")
        self._show()

        def run():
            try:
                return True, change()
            except (Refused, AwayError) as e:
                return False, str(e)

        def done(result):
            if sip.isdeleted(self):
                return
            worked, said = result
            self._busy = False
            self.problem.setText("" if worked else said)
            self._lay_out()
            self._show()
            if worked and then:
                then(said)
        self._load(run, done, lambda _why: done((False, "That didn't work. The log says why.")))

    def _turn(self):
        on = not self._away.on
        if not on and self._away.on and self._phones() and not ask(
                "Turn this off?", "Phones away from home are disconnected at once. Their codes still work when you turn it on again.",
                "Turn off", self.host):
            self._show()
            return
        self._do(lambda: self._away.turn(on))

    def _choose(self):
        address, port = self.address.text(), self.port.text()
        self._do(lambda: self._away.choose(address, int(port) if port.isdecimal() else 0))

    def _invite(self, phone: dict):
        if self._away.has(phone['id']) and not ask(f"A new code for {phone['name']}?", "The code it has now stops working.", "New code",
                                                   self.host, destructive=False):
            return
        self._do(lambda: self._away.invite(phone['id'], self._public_ip()),
                 lambda settings: AwayCodeDialog(phone['name'], settings, self.host).exec())
