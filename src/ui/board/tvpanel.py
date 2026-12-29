"""
The TV remote on the Remote page. The first time, the TV shows a code to type in.
"""

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QGridLayout, QHBoxLayout, QStackedWidget, QVBoxLayout, QWidget

from tvremote import APPS

from .controls import AppTile, ArrowRing, SignButton, VolumeRocker
from .kit import button, lbl

CODE_LENGTH = 6
RING_KEYS = {'up': "DPAD_UP", 'down': "DPAD_DOWN", 'left': "DPAD_LEFT", 'right': "DPAD_RIGHT", 'ok': "DPAD_CENTER"}


class TvPanel(QWidget):
    """The remote of one TV, or what stands in its way: connecting, pairing, no answer."""

    def __init__(self, tv, parent=None):
        super().__init__(parent)
        self._tv, self._host, self._code = tv, None, ""
        self._back = False      # Out of sight since, so worth another try
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        self.stack = QStackedWidget()
        root.addWidget(self.stack)
        self.wait_page = self._wait()
        self.code_page = self._code_pad()
        self.keys_page = self._keys()
        for page in (self.wait_page, self.code_page, self.keys_page):
            self.stack.addWidget(page)
        tv.ready.connect(self._on_ready)
        tv.code_wanted.connect(self._on_code_wanted)
        tv.code_refused.connect(self._on_code_refused)
        tv.failed.connect(self._on_failed)

    def open(self, host: str):
        """Show the remote for this TV, connecting or pairing when needed.

        The page calls this every two seconds, so it must leave alone what is under way or being read.
        """
        again = self._back and self.stack.currentWidget() is self.wait_page
        self._back = False
        if host != self._host or again:
            self._host = host
            self._connect()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._back = True

    # -- pages ---------------------------------------------------------------
    def _wait(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.setSpacing(24)
        v.addStretch()
        self.message = lbl("", "lead")
        v.addWidget(self.message, 0, Qt.AlignmentFlag.AlignHCenter)
        self.again = button("Try again", "signal", 64)
        self.again.setMinimumWidth(200)
        self.again.clicked.connect(self._connect)
        v.addWidget(self.again, 0, Qt.AlignmentFlag.AlignHCenter)
        v.addStretch()
        return page

    def _code_pad(self):
        page = QWidget()
        h = QHBoxLayout(page)
        h.setContentsMargins(0, 0, 0, 0)
        left = QVBoxLayout()
        left.addStretch()
        left.addWidget(lbl("Type the code on the TV", "headline"))
        left.addSpacing(8)
        left.addWidget(lbl("You only do this once.", "text"))
        left.addSpacing(28)
        self.code_label = lbl("", "hero", "live")
        left.addWidget(self.code_label)
        left.addStretch()
        h.addLayout(left, 1)
        grid = QGridLayout()
        grid.setSpacing(12)
        for i, sign in enumerate("123456789ABC0DEF"):
            b = button(sign, height=84)
            b.setFixedWidth(124)
            b.clicked.connect(lambda _=False, s=sign: self._type(s))
            grid.addWidget(b, i // 4, i % 4)
        erase = button("Erase")
        erase.clicked.connect(lambda: self._show_code(self._code[:-1]))
        grid.addWidget(erase, 4, 0, 1, 4)
        pad = QVBoxLayout()
        pad.addStretch()
        pad.addLayout(grid)
        pad.addStretch()
        h.addLayout(pad)
        return page

    def _round(self, sign: str, name: str, key: str, tone: str | None = None, size: int = 92):
        """A button that sends this key."""
        b = SignButton(sign, name, size, tone)
        b.clicked.connect(lambda: self._press(key))
        return b

    def _keys(self):
        page = QWidget()
        h = QHBoxLayout(page)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)

        apps = QVBoxLayout()
        apps.setSpacing(12)
        apps.addStretch()
        for name, link, paper, ink in APPS:
            tile = AppTile(name, paper, ink)
            tile.setFixedWidth(256)
            tile.clicked.connect(lambda _=False, to=link: self._tv.launch(self._host, to))
            apps.addWidget(tile)
        apps.addStretch()
        h.addLayout(apps)
        h.addStretch()

        middle = QVBoxLayout()
        middle.setSpacing(18)
        middle.addStretch()
        self.ring = ArrowRing(380)
        self.ring.pressed.connect(lambda part: self._press(RING_KEYS[part]))
        middle.addWidget(self.ring, 0, Qt.AlignmentFlag.AlignHCenter)
        row = QHBoxLayout()
        row.setSpacing(28)
        row.addStretch()
        for args in (("back", "Back", "BACK"), ("home", "Home", "HOME"), ("play", "Play or pause", "MEDIA_PLAY_PAUSE")):
            row.addWidget(self._round(*args, size=84))
        row.addStretch()
        middle.addLayout(row)
        middle.addStretch()
        h.addLayout(middle)
        h.addStretch()

        side = QVBoxLayout()
        side.setSpacing(24)
        side.addStretch()
        side.addWidget(self._round("power", "On or off", "POWER", "fault"), 0, Qt.AlignmentFlag.AlignHCenter)
        self.rocker = VolumeRocker()
        self.rocker.pressed.connect(lambda way: self._press("VOLUME_UP" if way == 'plus' else "VOLUME_DOWN"))
        side.addWidget(self.rocker, 0, Qt.AlignmentFlag.AlignHCenter)
        side.addWidget(self._round("mute", "Mute", "VOLUME_MUTE"), 0, Qt.AlignmentFlag.AlignHCenter)
        side.addStretch()
        holder = QWidget()
        holder.setFixedWidth(256)  # As wide as the apps, so the ring stays in the middle
        holder.setLayout(side)
        h.addWidget(holder)
        return page

    # -- connecting ----------------------------------------------------------
    def _press(self, key: str):
        self._tv.press(self._host, key)

    def _say(self, text: str, retry: bool = False):
        self.message.setText(text)
        self.again.setVisible(retry)
        self.stack.setCurrentWidget(self.wait_page)

    def _connect(self):
        self._say("Connecting to the TV…")
        self._tv.open(self._host)

    def _on_ready(self, host: str):
        if host == self._host:
            self.stack.setCurrentWidget(self.keys_page)

    def _on_code_wanted(self, host: str):
        if host == self._host:
            self._show_code("")
            self.stack.setCurrentWidget(self.code_page)

    def _on_code_refused(self, host: str):
        if host == self._host:
            self._say("That code wasn't right. Try again for a new one.", retry=True)

    def _on_failed(self, host: str, reason: str):
        if host == self._host:
            self._say(reason, retry=True)

    def _show_code(self, code: str):
        self._code = code
        self.code_label.setText(" ".join(code.ljust(CODE_LENGTH, "·")))

    def _type(self, sign: str):
        if len(self._code) < CODE_LENGTH:
            self._show_code(self._code + sign)
            if len(self._code) == CODE_LENGTH:
                self._say("Checking the code…")
                self._tv.enter_code(self._host, self._code)
