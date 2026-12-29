"""
Which AI agents this machine has, and what the others miss.
"""

from collections.abc import Callable

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from ui.base import TouchDialog
from ui.board.kit import Dot, lbl
from ui.utils import clear_layout


class AgentsDialog(TouchDialog):
    """Every agent with how it stands. look() starts looking and hands what it found to show()."""

    def __init__(self, look: Callable[[Callable], None], parent=None):
        super().__init__(parent, 980, title="AI agents", area="Assistant")
        self._look = look
        self.again = self.add_header_button("Look again", self.look_again)
        about = lbl("They answer in the chat and help with the briefing. The dashboard keeps them to its own commands.", "note")
        about.setWordWrap(True)
        self.body_layout.addWidget(about)
        self._rows = QVBoxLayout()
        self._rows.setSpacing(14)
        self.body_layout.addLayout(self._rows)
        self.body_layout.addStretch()
        self.look_again()

    def look_again(self):
        """Someone installed one, or logged in."""
        self.again.setEnabled(False)
        self._look(self.show_agents)

    def show_agents(self, found: list):
        """found: what agents.look() gave."""
        self.again.setEnabled(True)
        clear_layout(self._rows)
        for one in found:
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(16)
            dot = Dot(12)
            dot.set_tone('rise' if one.agent else 'dim')
            h.addWidget(dot, 0, Qt.AlignmentFlag.AlignVCenter)
            words = QVBoxLayout()
            words.setSpacing(0)
            words.addWidget(lbl(one.name, "title"))
            how = lbl(one.words, "note")
            how.setWordWrap(True)
            words.addWidget(how)
            h.addLayout(words, 1)
            self._rows.addWidget(row)
        self.refit()
