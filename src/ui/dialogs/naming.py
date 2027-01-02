"""
The name of a page or a group, and a line for what is wrong with it.
"""

from PyQt6.QtWidgets import QLineEdit

from pagelist import LONGEST_NAME
from theme import FAULT_TEXT, TOUCH
from ui.base import TouchDialog
from ui.board.kit import lbl


class NamingDialog(TouchDialog):
    """A sheet that begins with a name, in self.name."""

    def _ask_name(self, now: str):
        """now: what it is called already."""
        v = self.body_layout
        v.addWidget(lbl("Name", "title"))
        self.name = QLineEdit(now)
        self.name.setMaxLength(LONGEST_NAME)
        self.name.setFixedHeight(TOUCH)
        self.name.setPlaceholderText("Tap to type a name")
        self.name.textChanged.connect(lambda: self._say(""))
        v.addWidget(self.name)
        self.problem = lbl("", "note")
        self.problem.setStyleSheet(f"color: {FAULT_TEXT};")
        self.problem.hide()
        v.addWidget(self.problem)

    def _say(self, problem: str):
        """What is wrong; without that its line takes no room."""
        self.problem.setText(problem)
        if self.problem.isHidden() == bool(problem):
            self.problem.setVisible(bool(problem))
            self.refit()
