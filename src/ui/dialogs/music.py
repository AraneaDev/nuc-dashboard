"""
Your own music: whether it shows on the Media page, and the folders it comes from.
"""

import os
from collections.abc import Callable

from PyQt6.QtWidgets import QGridLayout, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from logic.shelves import MOST_SHELVES, shelf_line
from options import value_of
from songs import Row
from theme import TOUCH
from ui.base import TouchDialog
from ui.board.controls import SignButton
from ui.board.kit import Switch, TouchScroll, button, lbl
from ui.board.shelves import RowList
from ui.utils import clear_layout

from .parts import field

STARTS = ("~", "/mnt", "/media", "/srv")


def folders_in(path: str) -> list[str]:
    """The folders someone may choose from there. A drive may take long to answer."""
    if not path:
        return [p for p in map(os.path.expanduser, STARTS) if os.path.isdir(p)]
    with os.scandir(path) as there:
        return sorted((e.path for e in there if e.is_dir() and not e.name.startswith((".", "#", "@"))), key=str.lower)


class FolderDialog(TouchDialog):
    """Walk to a folder. After exec() `path` has the one that was chosen, or is empty."""

    def __init__(self, load: Callable, parent=None, area: str = "Music", ask: str = "Where is your music?"):
        """load(work, then, failed) runs work on another thread."""
        super().__init__(parent, 900, 600, title="Choose a folder", area=area)
        self._ask = ask
        self._load, self._here, self._asked, self.path = load, "", 0, ""
        self.use = self.add_header_button("Use this one", self._use, 'signal')
        row = QHBoxLayout()
        row.setSpacing(12)
        self.up = SignButton('back', "The folder above", TOUCH)
        self.up.clicked.connect(lambda: self.open_folder(os.path.dirname(self._here) if self._here not in self._starts else ""))
        self.where = lbl("", "text", "paper", elided=True)
        row.addWidget(self.up)
        row.addWidget(self.where, 1)
        self.body_layout.addLayout(row)
        self.scroll, self.list = TouchScroll(), RowList()
        self.list.chosen.connect(lambda at: self.open_folder(self._found[at]))
        self.scroll.setWidget(self.list)
        self.body_layout.addWidget(self.scroll, 1)
        self._found, self._starts = [], [os.path.expanduser(p) for p in STARTS]
        self.open_folder("")

    def open_folder(self, path: str):
        """Show what is in it; "" for where to begin."""
        self._here, self._asked = path, self._asked + 1
        asked = self._asked
        self.up.setEnabled(bool(path))
        self.use.setEnabled(bool(path) and path not in self._starts)
        self.where.setText(path or self._ask)
        self.list.show_rows([])
        self._load(lambda: folders_in(path), lambda found: asked == self._asked and self._show(found),
                   lambda _error: asked == self._asked and self.where.setText(f"{path} can't be opened"))

    def _show(self, found: list[str]):
        self._found = found
        self.list.show_rows([Row(os.path.basename(p) if self._here else p) for p in found])
        self.scroll.verticalScrollBar().setValue(0)

    def _use(self):
        self.path = self._here
        self.accept()


class MusicDialog(TouchDialog):
    """Everything counts at once. library: the Library; keep(key, value) puts a setting in place; choose() gives a folder or ""."""

    def __init__(self, library, config, keep: Callable[[str, object], None], choose: Callable[[], str], parent=None):
        super().__init__(parent, 980, title="Your own music", area="Music")
        self._library, self._config, self._keep, self._choose = library, config, keep, choose
        self.again = self.add_header_button("Look again", library.look)
        self.add = self.add_header_button("Add a folder", self._add, 'signal')
        col = self.body_layout
        col.setSpacing(18)
        row = QHBoxLayout()
        words = QVBoxLayout()
        words.setSpacing(2)
        words.addWidget(lbl("Play your own music", "title"))
        note = lbl("On the Media page, through the speaker of this machine. Your files are only read, never changed", "meta")
        note.setWordWrap(True)
        words.addWidget(note)
        row.addLayout(words, 1)
        self.enabled = Switch("Play your own music")
        self.enabled.setChecked(bool(value_of(config, 'music.enabled')))
        self.enabled.toggled.connect(lambda on: keep('enabled', on))
        row.addWidget(self.enabled)
        col.addLayout(row)
        self._folders = QWidget()
        self._grid = QGridLayout(self._folders)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(28)
        self._grid.setVerticalSpacing(8)
        for column in range(2):
            self._grid.setColumnStretch(column, 1)
        col.addWidget(self._folders)
        self.state = lbl("", "note")
        self.state.setWordWrap(True)
        col.addWidget(self.state)
        line = QHBoxLayout()
        line.setSpacing(12)
        self.skip = QLineEdit(", ".join(value_of(config, 'music.skip')))
        self.skip.setPlaceholderText("Samples, Backup")
        self.skip.setFixedHeight(TOUCH)
        self.skip.setMaxLength(300)
        self.use = button("Use it")
        self.use.clicked.connect(self._keep_skip)
        line.addWidget(self.skip, 1)
        line.addWidget(self.use)
        box = QWidget()
        box.setLayout(line)
        line.setContentsMargins(0, 0, 0, 0)
        col.addWidget(field("Leave out folders with these names", box))
        col.addStretch()
        library.changed.connect(self.show_state)
        self._show_folders()

    def _show_folders(self):
        clear_layout(self._grid)
        shelves = self._library.shelves
        for i, shelf in enumerate(shelves):
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(10)
            words = QVBoxLayout()
            words.setSpacing(0)
            words.addWidget(lbl(shelf[0], "text", "paper", elided=True))
            words.addWidget(lbl(shelf[1], "meta", elided=True))
            h.addLayout(words, 1)
            gone = SignButton('close', f"Leave out {shelf[0]}", TOUCH)
            gone.clicked.connect(lambda _=False, s=shelf: self._keep_folders([x for x in self._library.shelves if x != s]))
            h.addWidget(gone)
            self._grid.addWidget(row, i // 2, i % 2)
        self._folders.setVisible(bool(shelves))
        self.add.setEnabled(len(shelves) < MOST_SHELVES)
        self.show_state()

    def _keep_folders(self, shelves: list[tuple[str, str]]):
        self._keep('folders', [shelf_line(s) for s in shelves])
        self._show_folders()

    def _add(self):
        path = self._choose()
        shelves = self._library.shelves
        if not path or path in [p for _, p in shelves]:
            return
        plain = os.path.basename(path)[:26].strip() or "Music"
        names, name, number = {n for n, _ in shelves}, plain, 2
        while name in names:
            name, number = f"{plain} {number}", number + 1
        self._keep_folders([*shelves, (name, path)])

    def _keep_skip(self):
        self._keep('skip', [w.strip() for w in self.skip.text().split(",") if w.strip() and "/" not in w])
        self._library.look()

    def show_state(self):
        """What it has, and what it is doing."""
        self.state.setText(self._library.state if self._library.shelves else "Add the folder with your music. A drive in the network has to be mounted first.")
        self.again.setVisible(self._library.enabled)
        self.refit()

    def done(self, code: int):
        """The library goes on without it."""
        if self.is_open:
            self._library.changed.disconnect(self.show_state)
        super().done(code)
