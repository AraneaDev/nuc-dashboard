"""
A group of pages, which share one name in the bar: making one, its name, and taking it away.
"""

from PyQt6.QtWidgets import QPushButton, QSizePolicy

from pagebook import Refused
from ui.board.kit import chip, lbl

from .confirm import ask
from .naming import NamingDialog


def group_chip(name: str) -> QPushButton:
    """A chip that gives way when there are many: a long name is cut short."""
    c = chip(name)
    c.setAccessibleName(name)
    c.setMinimumWidth(110)
    c.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
    return c


class GroupDialog(NamingDialog):
    """The name of a group, for a new one or one that is there. `group` is its id after accept(), None when it was deleted."""

    def __init__(self, book, group: str | None = None, parent=None):
        there = book.ask_group(group) if group else None
        super().__init__(parent, 900, title=there.name if there else "New group", area="Group")
        self._book, self.group = book, group
        self._ask_name(there.name if there else "")
        about = lbl("The pages in a group share this name in the bar. Tap it there for their own names.", "meta")
        about.setWordWrap(True)
        self.body_layout.addWidget(about)
        if there:
            self.add_footer_button("Delete group", self._delete, 'fault')
        else:
            self.add_footer_button("Cancel", self.reject)
        self.add_footer_button("Save" if there else "Add group", self._save, 'signal')

    def follow(self):
        """The pages changed elsewhere, by a command: a group that is gone can't be changed any more."""
        if self.group and not self._book.find_group(self.group):
            self.reject()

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
