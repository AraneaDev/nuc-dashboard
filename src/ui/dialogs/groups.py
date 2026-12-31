"""
A group of pages, which share one name in the bar: making one, its name, and taking it away.
"""

from PyQt6.QtWidgets import QLineEdit, QPushButton, QSizePolicy

from pagebook import LONGEST_NAME, Refused
from theme import FAULT_TEXT, TOUCH
from ui.base import TouchDialog
from ui.board.kit import chip, lbl

from .confirm import ask


def group_chip(name: str) -> QPushButton:
    """A chip that gives way when there are many: a long name is cut short."""
    c = chip(name)
    c.setAccessibleName(name)
    c.setMinimumWidth(110)
    c.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
    return c


class GroupDialog(TouchDialog):
    """The name of a group, for a new one or one that is there. `group` is its id after accept(), None when it was deleted."""

    def __init__(self, book, group: str | None = None, parent=None):
        there = book.ask_group(group) if group else None
        super().__init__(parent, 900, title=there.name if there else "New group", area="Group")
        self._book, self.group = book, group
        v = self.body_layout
        v.addWidget(lbl("Name", "title"))
        self.name = QLineEdit(there.name if there else "")
        self.name.setMaxLength(LONGEST_NAME)
        self.name.setFixedHeight(TOUCH)
        self.name.setPlaceholderText("Tap to type a name")
        self.name.textChanged.connect(lambda: self._say(""))
        v.addWidget(self.name)
        self.problem = lbl("", "note")
        self.problem.setStyleSheet(f"color: {FAULT_TEXT};")
        self.problem.hide()
        v.addWidget(self.problem)
        about = lbl("The pages in a group share this name in the bar. Tap it there for their own names.", "meta")
        about.setWordWrap(True)
        v.addWidget(about)
        if there:
            self.add_footer_button("Delete group", self._delete, 'fault')
        else:
            self.add_footer_button("Cancel", self.reject)
        self.add_footer_button("Save" if there else "Add group", self._save, 'signal')

    def follow(self):
        """The pages changed elsewhere, by a command: a group that is gone can't be changed any more."""
        if self.group and not self._book.find_group(self.group):
            self.reject()

    def _say(self, problem: str):
        """What is wrong; without that its line takes no room."""
        self.problem.setText(problem)
        if self.problem.isHidden() == bool(problem):
            self.problem.setVisible(bool(problem))
            self.refit()

    def _save(self):
        try:
            if self.group:
                self._book.rename_group(self.group, self.name.text())
            else:
                self.group = self._book.add_group(self.name.text())
        except Refused as e:
            self._say(str(e))
            return
        self.accept()

    def _delete(self):
        name = self._book.ask_group(self.group).name
        if ask(f"Delete {name}?", "Its pages stay, and go back in the bar.", "Delete group", self.host):
            try:
                self._book.remove_group(self.group)
            except Refused as e:
                self._say(str(e))
                return
            self.group = None
            self.accept()
