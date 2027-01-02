"""
The Controls sheet behind the shade: whether updates are waiting, and what you can do to the machine and the dashboard.
"""

from PyQt6.QtWidgets import QGridLayout

from ui.base import TouchDialog
from ui.board.controls import Tile
from ui.board.kit import lbl, set_tone
from wording import updates_text

from .confirm import ask
from .parts import Readable

OFFLINE = "Everything on this machine goes offline for a few minutes, including all containers."
# What each tile needs: the kind, and the one command that will do
RIGHTS = {'update': ('updates', ""), 'docker': ('services', "systemctl restart docker"), 'network': ('services', ""), 'reboot': ('power', "reboot"),
          'shutdown': ('power', "shutdown now")}


class ControlsDialog(Readable, TouchDialog):
    """Seven tiles under a line about the updates. Each asks first; `wanted` is the one that got a yes, for the window to do.

    updates: what apt says. may(kind, command): whether that is allowed now. allowed: the same, but it asks to allow it first."""

    def __init__(self, updates: dict | None, parent=None, may=None, allowed=None):
        super().__init__(parent, width=self.WIDEST, title="Controls", area="Server")
        self._updates, self.wanted = updates or {}, None
        self._allowed = allowed or (lambda kind, command: True)
        text = updates_text(self._updates, short=True)
        self.state = lbl(text[:1].upper() + text[1:] if text else "Updates, restarts and power", "headline", elided=True)
        set_tone(self.state, 'warn' if self._updates.get('reboot') else None)
        self.body_layout.addWidget(self.state)
        grid = QGridLayout()
        grid.setSpacing(14)
        self.tiles = {}
        for key, sign, text, detail, tone, place in (
            ('update', 'download', "Install updates", "Through apt", None, (0, 0, 1, 3)),
            ('docker', 'box', "Restart Docker", "Containers stop briefly", None, (0, 3, 1, 3)),
            ('network', 'network', "Restart networking", "Drops connections", None, (0, 6, 1, 3)),
            ('restart', 'refresh', "Restart dashboard", "Back in a few seconds", None, (0, 9, 1, 3)),
            ('quit', 'close', "Quit dashboard", "The server keeps running", None, (1, 0, 1, 4)),
            ('reboot', 'refresh', "Reboot", "Offline for minutes", 'fault', (1, 4, 1, 4)),
            ('shutdown', 'power', "Shut down", "Until someone turns it on", 'fault', (1, 8, 1, 4)),
        ):
            if may and key in RIGHTS and not may(*RIGHTS[key]):
                detail = "Not allowed yet"
            tile = self.tiles[key] = Tile(sign, text, detail=detail, tone=tone, height=150)
            tile.clicked.connect(lambda _=False, k=key: self._press(k))
            grid.addWidget(tile, *place)
        for column in range(12):
            grid.setColumnStretch(column, 1)
        self.body_layout.addLayout(grid)

    def _question(self, key: str) -> tuple[str, str, str]:
        """The title, what will happen, and the word on the button."""
        count = self._updates.get('count')
        what = f"Installs {count} update{'s' if count != 1 else ''}" if count else "Runs apt upgrade"
        return {
            'update': ("Install system updates?", f"{what} in the background. The dashboard keeps running while it works.", "Install updates"),
            'docker': ("Restart Docker?", "Every container stops and starts again. Sites and services are unavailable for a minute or so.", "Restart Docker"),
            'network': ("Restart networking?", "Connections to this machine drop for a few seconds.", "Restart networking"),
            'restart': ("Restart the dashboard?", "The screen is back in a few seconds. Radio and music on this machine stop.", "Restart"),
            'quit': ("Quit the dashboard?", "The server keeps running. This screen stays without a dashboard until someone starts it again.", "Quit"),
            'reboot': ("Reboot the server?", OFFLINE, "Reboot now"),
            'shutdown': ("Shut down the server?", "It stays off until someone presses its power button.", "Shut down"),
        }[key]

    def _press(self, key: str):
        if key in RIGHTS and not self._allowed(*RIGHTS[key]):
            return
        if ask(*self._question(key), self, key in ('reboot', 'shutdown')):
            self.wanted = key
            self.accept()
