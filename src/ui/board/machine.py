"""
Controls: whether updates are waiting, and what you can do to the machine. Everything that interrupts something asks first.
"""

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QGridLayout, QVBoxLayout, QWidget

from .controls import Tile
from .kit import SIDE, lbl, set_tone, updates_text

# What each tile needs: the kind, and the one command that will do
RIGHTS = {'update': ('updates', ""), 'docker': ('services', "systemctl restart docker"), 'reboot': ('power', "reboot"),
          'shutdown': ('power', "shutdown now")}


class ControlsPage(QWidget):
    """Six tiles under one large line about the updates."""

    restart_docker_requested = pyqtSignal()
    update_requested = pyqtSignal()
    settings_requested = pyqtSignal()
    restart_app_requested = pyqtSignal()
    reboot_requested = pyqtSignal()
    shutdown_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._updates = {}
        self.allowed = lambda kind, command: True        # The window asks to allow it first, and says whether that happened
        root = QVBoxLayout(self)
        root.setContentsMargins(SIDE, 22, SIDE, 40)
        root.setSpacing(26)
        self.state = lbl("Controls", "story", elided=True)
        root.addWidget(self.state)
        grid = QGridLayout()
        grid.setSpacing(16)
        self.tiles = {}
        for i, (key, sign, text, detail, tone, press) in enumerate((
            ('update', 'download', "Install updates", "Through apt", None, self._confirm_update),
            ('docker', 'box', "Restart Docker", "Containers stop briefly", None, self._confirm_docker),
            ('restart', 'refresh', "Restart dashboard", "Back in a few seconds", None, self._confirm_restart),
            ('settings', 'sliders', "Settings", "Everything adjustable", None, self.settings_requested.emit),
            ('reboot', 'refresh', "Reboot", "Offline for minutes", 'fault', self._confirm_reboot),
            ('shutdown', 'power', "Shut down", "Until someone turns it on", 'fault', self._confirm_shutdown),
        )):
            tile = self.tiles[key] = Tile(sign, text, detail=detail, tone=tone, height=190)
            tile.clicked.connect(lambda _=False, do=press: do())
            grid.addWidget(tile, i // 3, i % 3)
        self._details = {key: tile.detail for key, tile in self.tiles.items()}
        root.addLayout(grid)
        root.addStretch()

    # -- questions -----------------------------------------------------------
    def show_rights(self, may):
        """may(kind, command): whether that is allowed now."""
        for key, needs in RIGHTS.items():
            tile = self.tiles[key]
            tile.detail = self._details[key] if may(*needs) else "Not allowed yet"
            tile.update()

    def _ask(self, wanted, title, body, action, destructive=False, tile=None):
        """Emits the signal `wanted` after a yes. tile: the one that was tapped, when it needs a permission."""
        if tile and not self.allowed(*RIGHTS[tile]):
            return
        from ui.dialogs.confirm import ask  # The dialogs are built from this package
        if ask(title, body, action, self.window(), destructive):
            wanted.emit()

    def _confirm_docker(self):
        self._ask(self.restart_docker_requested, "Restart Docker?",
                  "Every container stops and starts again. Sites and services "
                  "are unavailable for a minute or so.", "Restart Docker", tile='docker')

    def _confirm_update(self):
        count = self._updates.get('count')
        what = f"Installs {count} update{'s' if count != 1 else ''}" if count else "Runs apt upgrade"
        self._ask(self.update_requested, "Install system updates?",
                  f"{what} in the background. The dashboard keeps running while it works.", "Install updates", tile='update')

    def _confirm_restart(self):
        self._ask(self.restart_app_requested, "Restart the dashboard?",
                  "The screen is back in a few seconds. Radio and music on this machine stop.", "Restart")

    def _confirm_reboot(self):
        self._ask(self.reboot_requested, "Reboot the server?",
                  "Everything on this machine goes offline for a few minutes, including all containers.", "Reboot now", True, 'reboot')

    def _confirm_shutdown(self):
        self._ask(self.shutdown_requested, "Shut down the server?",
                  "It stays off until someone presses its power button.", "Shut down", True, 'shutdown')

    # -- data ----------------------------------------------------------------
    def update_data(self, data: dict):
        """Newest figures on the page. data: a snapshot of the DataWorker."""
        self._updates = data.get('updates') or {}
        text = updates_text(self._updates, short=True)
        self.state.setText(text[:1].upper() + text[1:] if text else "Controls")
        set_tone(self.state, 'warn' if self._updates.get('reboot') else None)
