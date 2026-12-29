"""
Phone pairing: the code shown on the dashboard, and the list of paired phones in Settings.
"""

import time

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from pairing import CODE_TTL
from ui.base import TouchDialog
from ui.board.kit import BoardRow, button, fmt_ago, lbl
from ui.utils import clear_layout


class PairingDialog(TouchDialog):
    """Shows the code a phone has to enter. Not modal: the dashboard keeps running."""

    private = True      # The assistant stays closed over it
    dismissed = pyqtSignal()        # Refused here, or the time was up

    def __init__(self, name: str, code: str, parent=None):
        super().__init__(parent, width=780, title="Pair a phone", area="Phones", closable=False)
        self._left = CODE_TTL       # Seconds
        self.body_layout.setSpacing(10)
        self.body_layout.addWidget(lbl(f"“{name}” wants to connect", "title"),
                                   0, Qt.AlignmentFlag.AlignHCenter)
        self.code = lbl(f"{code[:3]} {code[3:]}", "hero", "live")
        self.body_layout.addWidget(self.code, 0, Qt.AlignmentFlag.AlignHCenter)
        self.caption = lbl("", "meta")
        self.body_layout.addWidget(self.caption, 0, Qt.AlignmentFlag.AlignHCenter)
        self.add_footer_button("Don't pair", self.reject)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(1000)
        self._show_left()

    def _show_left(self):
        self.caption.setText(f"Enter this code on the phone. It works for {self._left} more seconds.")

    def _tick(self):
        self._left -= 1
        if self._left <= 0:
            self.reject()
        else:
            self._show_left()

    def reject(self):
        """Someone sent the phone away: its code stops working."""
        self._timer.stop()
        self.dismissed.emit()
        super().reject()

    def finish(self):
        """Close because the phone answered, without refusing it."""
        self._timer.stop()
        self.accept()


class PhonesPanel(QWidget):
    """Paired phones, each with a Remove button."""

    away_wanted = pyqtSignal()

    def __init__(self, pairing, parent=None):
        super().__init__(parent)
        self._pairing = pairing
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 8, 0, 0)
        self._layout.setSpacing(0)
        self.refresh()

    def refresh(self):
        """Read the list again."""
        clear_layout(self._layout)
        devices = self._pairing.devices() if self._pairing else []
        if not devices:
            self._layout.addWidget(lbl("No phones are paired", "title"))
            self._layout.addSpacing(6)
            hint = lbl("Open the dashboard's address on your phone and tap “Pair this phone”. "
                       "A code appears on this screen.", "meta")
            hint.setWordWrap(True)
            self._layout.addWidget(hint)
        for device in devices:
            self._layout.addWidget(self._row(device))
        if devices:
            self._layout.addSpacing(16)
            self.away = button("Use away from home")
            self.away.clicked.connect(lambda: self.away_wanted.emit())
            self._layout.addWidget(self.away, 0, Qt.AlignmentFlag.AlignLeft)
        self._layout.addStretch()

    def _row(self, device):
        row = BoardRow()
        row.setFixedHeight(88)
        h = QHBoxLayout(row)
        h.setContentsMargins(4, 0, 4, 0)
        text = QVBoxLayout()
        text.setSpacing(2)
        text.addStretch()
        text.addWidget(lbl(device['name'], "title", elided=True))
        paired = time.strftime("%-d %B %Y", time.localtime(device.get('paired') or 0))
        text.addWidget(lbl(f"Paired {paired}, last used {fmt_ago(device.get('seen'))}", "meta"))
        text.addStretch()
        h.addLayout(text, 1)
        remove = button("Remove", "fault")
        remove.clicked.connect(lambda: self._remove(device['id']))
        h.addWidget(remove)
        return row

    def _remove(self, device_id):
        self._pairing.remove(device_id)
        self.refresh()
