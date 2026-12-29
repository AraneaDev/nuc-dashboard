"""
What you can do to the machine from the Logs page.
"""

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QGridLayout

from ui.base import TouchDialog
from ui.board.controls import Tile


class ControlsDialog(TouchDialog):
    """Six tiles. Those in AT_ONCE close the sheet and are the answer of choose(); the others stay for the question they ask."""

    asked = pyqtSignal(str)     # An action that needs a yes first
    AT_ONCE = ('settings', 'restart')

    def __init__(self, updates: str = "", parent=None):
        super().__init__(parent, width=1040, title="Controls", area="Server")
        grid = QGridLayout()
        grid.setSpacing(14)
        for i, (sign, text, detail, tone, action) in enumerate((
            ('download', "Install updates", updates or "Through apt", None, 'update'),
            ('box', "Restart Docker", "Containers stop briefly", None, 'docker'),
            ('refresh', "Restart dashboard", "Back in a few seconds", None, 'restart'),
            ('sliders', "Settings", "Everything adjustable", None, 'settings'),
            ('refresh', "Reboot", "Offline for minutes", "fault", 'reboot'),
            ('power', "Shut down", "Until someone turns it on", "fault", 'shutdown'),
        )):
            b = Tile(sign, text, detail=detail, tone=tone, height=150)
            b.clicked.connect(lambda _=False, a=action: self.pick(a) if a in self.AT_ONCE else self.asked.emit(a))
            grid.addWidget(b, i // 3, i % 3)
        self.body_layout.addLayout(grid)
