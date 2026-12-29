"""
The first start: where the weather is for, how to get around, and what this machine offers.
"""

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QVBoxLayout

from ui.base import TouchDialog
from ui.board.kit import Dot, lbl

GESTURES = (
    ("Swipe", "to another page"),
    ("Pull down from the top", "for volume, dark and settings"),
    ("Tap", "a figure or a list for the details"),
    ("Two fingers", "open the assistant"),
)


class WelcomeDialog(TouchDialog):
    """Shown once, on a dashboard that nobody set up yet."""

    place_wanted = pyqtSignal()

    def __init__(self, checks: list, parent=None):
        """checks: what checkup() found."""
        super().__init__(parent, self.WIDEST, title="Welcome", area="Dashboard")
        across = QHBoxLayout()
        across.setSpacing(56)
        left, right = QVBoxLayout(), QVBoxLayout()
        for column, size in ((left, 8), (right, 13)):
            column.setSpacing(4)
            across.addLayout(column, size)
        self.body_layout.addLayout(across)

        left.addWidget(lbl("Getting around", "title"))
        left.addSpacing(8)
        for what, does in GESTURES:
            left.addWidget(lbl(what, "text", "paper"))
            left.addWidget(lbl(does, "note"))
            left.addSpacing(8)
        left.addStretch()

        right.addWidget(lbl("On this machine", "title"))
        right.addSpacing(8)
        for check in checks:
            row = QHBoxLayout()
            row.setSpacing(16)
            dot = Dot(12)
            dot.set_tone('rise' if check.there else 'dim')
            row.addWidget(dot, 0, Qt.AlignmentFlag.AlignVCenter)
            words = QVBoxLayout()
            words.setSpacing(0)
            words.addWidget(lbl(check.name, "text", "paper"))
            about = lbl(check.words, "note")
            about.setWordWrap(True)
            words.addWidget(about)
            row.addLayout(words, 1)
            right.addLayout(row)
            right.addSpacing(6)
        right.addStretch()

        self.place = self.add_footer_button("Choose a place for the weather", self.place_wanted.emit, 'signal')
        self.add_footer_button("Start", self.accept)

    def show_place(self, name: str):
        """It was chosen: the button says which."""
        self.place.setText(f"Weather for {name}")
