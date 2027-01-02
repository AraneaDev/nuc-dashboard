"""
Putting the dashboard in your own order: the pages, how long each stays, and the figures on Home.
Everything takes effect at once.
"""

from PyQt6.QtCore import QPointF, Qt, pyqtSignal
from PyQt6.QtGui import QPainter
from PyQt6.QtWidgets import QGridLayout, QHBoxLayout, QVBoxLayout, QWidget

from pagebook import time_text
from pagelist import HOME, MOST_GROUPS, MOST_OWN
from refusal import Refused
from theme import FAULT_TEXT, TEXT
from ui.base import TouchDialog
from ui.board.draw import alpha
from ui.board.home import FIGURES, SHOWN_FIGURES
from ui.board.kit import BoardRow, Switch, button, chip, lbl
from ui.sorting import SortGrid

from .confirm import ask
from .groups import GroupDialog, group_chip
from .own import OwnPageDialog
from .parts import with_tabs

ROOM_FOR_HINT = 14        # Rows; with more there is only room for the rows themselves
GROUP_ROW = "group:"      # Before the id of a group, for its row among the pages


class Grip(QWidget):
    """Six dots: this can be moved."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(28, 40)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(alpha(TEXT, 0.45))
        for x in (8, 19):
            for y in (9, 20, 31):
                p.drawEllipse(QPointF(x, y), 2.6, 2.6)


class PageDialog(TouchDialog):
    """One page: how long it stays, and whether it is the main one. Takes effect at once."""

    changed = pyqtSignal()
    TIMES = (0, 30, 60, 120, 300, 600, 1800)

    def __init__(self, book, page: str, parent=None):
        super().__init__(parent, 900, title=book.name(page), area="Page")
        self._book, self._page = book, page
        v = self.body_layout
        v.addWidget(lbl("How long it stays", "title"))
        grid = QGridLayout()
        grid.setSpacing(12)
        self.times = {}         # Seconds: its chip; None is the usual time, 0 only when opened
        for i, seconds in enumerate((None, *self.TIMES)):
            c = self.times[seconds] = chip("")
            c.clicked.connect(lambda _on, s=seconds: self._pick(s))
            grid.addWidget(c, i // 4, i % 4)
        for column in range(4):
            grid.setColumnStretch(column, 1)
        v.addLayout(grid)
        v.addSpacing(10)
        row, words = QHBoxLayout(), QVBoxLayout()
        row.setSpacing(24)
        words.setSpacing(6)
        words.addStretch()
        words.addWidget(lbl("Main page", "title"))
        self.about = lbl("", "meta")
        self.about.setWordWrap(True)
        words.addWidget(self.about)
        words.addStretch()
        row.addLayout(words, 1)
        self.make_main = button("Make this the main page")
        self.make_main.clicked.connect(self._choose_main)
        row.addWidget(self.make_main)
        v.addLayout(row)
        self.between_row = QWidget()
        h = QHBoxLayout(self.between_row)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(lbl("Come back here between all other pages", "text"), 1)
        self.between = Switch("Come back here between all other pages")
        self.between.setChecked(book.between)
        self.between.clicked.connect(self._set_between)
        h.addWidget(self.between)
        v.addWidget(self.between_row)
        self.group_chips = {}       # A group's id: its chip; None is the bar itself
        self._places = QWidget()
        col = QVBoxLayout(self._places)
        col.setContentsMargins(0, 10, 0, 0)
        col.addWidget(lbl("Where it is in the bar", "title"))
        self._chip_row = QHBoxLayout()
        self._chip_row.setSpacing(12)
        col.addLayout(self._chip_row)
        self.problem = lbl("", "note")
        self.problem.setStyleSheet(f"color: {FAULT_TEXT};")
        self.problem.setWordWrap(True)
        col.addWidget(self.problem)
        v.addWidget(self._places)
        self._fill_groups()
        if any(p.id == page for p in book.own):
            self.add_header_button("Delete page", self._delete, 'fault')
            self.add_header_button("Name" if book.pages[page].blocks else "Name and layout", self._edit)
        self._show()

    def _fill_groups(self):
        """A chip for the bar and for each group."""
        for c in self.group_chips.values():
            self._chip_row.removeWidget(c)
            c.hide()
        self.group_chips, groups = {}, self._book.groups if self._page != HOME else []
        for group, name in ((None, "In the bar"), *((g.id, g.name) for g in groups)) if groups else ():
            c = self.group_chips[group] = group_chip(name)
            c.clicked.connect(lambda _on, g=group: self._put_in(g))
            self._chip_row.addWidget(c)
        self._places.setVisible(bool(groups))

    def follow(self):
        """The pages changed elsewhere, by a command."""
        if self._page not in self._book.pages:
            self.reject()
            return
        self.set_title(self._book.name(self._page))
        self._fill_groups()
        self.between.setChecked(self._book.between)
        self._show()
        self.refit()

    def _delete(self):
        name = self._book.name(self._page)
        goes = "The page goes, with everything on it." if self._book.pages[self._page].blocks else \
            "The page goes, with its layout. The widgets stay available for other pages."
        if ask(f"Delete {name}?", goes, "Delete page", self.host):
            self._book.remove(self._page)
            self.accept()
            self.changed.emit()

    def _edit(self):
        if OwnPageDialog(self._book, self._page, self.host).exec():
            self.set_title(self._book.name(self._page))
            self._tell()

    def _show(self):
        book, page = self._book, self._page
        main = page == book.main
        for seconds, c in self.times.items():
            c.setText(f"Usual, {time_text(book.usual_seconds(page))}" if seconds is None else time_text(seconds))
            c.setChecked(seconds == book.own_seconds(page))
        self.times[0].setEnabled(not main)
        self.problem.hide()
        group = book.group_of(page)
        for key, c in self.group_chips.items():
            c.setChecked(key == (group.id if group else None))
        self.about.setText("The dashboard starts here and comes back after a touch." if main else
                           f"The dashboard starts with {book.name(book.main)} and comes back to it after a touch.")
        self.make_main.setVisible(not main)
        self.between_row.setVisible(main)

    def _tell(self):
        self._show()
        self.changed.emit()

    def _pick(self, seconds: int | None):
        self._book.set_time(self._page, seconds)
        self._tell()

    def _choose_main(self):
        if self._book.own_seconds(self._page) == 0:
            self._book.set_time(self._page, None)
        self._book.set_main(self._page)
        self._tell()

    def _put_in(self, group: str | None):
        try:
            self._book.set_group(self._page, group)
        except Refused as e:
            self._show()
            self.problem.setText(str(e))
            self.problem.show()
            self.refit()
            return
        self._tell()

    def _set_between(self, on: bool):
        self._book.set_between(on)
        self._tell()


class ArrangeDialog(TouchDialog):
    """The pages with their order, time and switch, those in a group on a tab of their own, and the figures on Home."""

    pages_changed = pyqtSignal()        # The page book has the new choices
    figures_changed = pyqtSignal(list)  # The keys of all chosen ones, in order
    page_wanted = pyqtSignal()          # A new one

    def __init__(self, book, figures: list[str], parent=None, tab: int = 0):
        super().__init__(parent, self.WIDEST, self._height_for(book), title="Arrange", area="Dashboard")
        self._book = book
        self._figures = list(figures)
        self._group = None          # The id of the one whose pages the second tab shows
        self.tabs = with_tabs(self)
        self.tabs.addTab(self._pages_tab(), "Pages")
        self.tabs.addTab(self._group_tab(), "Groups")
        self.tabs.addTab(self._figures_tab(), "Home figures")
        self._fill()
        self._show_pages()
        self.tabs.setCurrentIndex(2 if tab else 0)
        self.add_page = self.add_header_button("Add page", self._add)
        self.add_page.setEnabled(len(book.own) < MOST_OWN)

    @staticmethod
    def _height_for(book) -> int:
        return 172 + (ArrangeDialog._row_height(book) + 6) * max(4, (len(book.ids) + 1) // 2)

    @staticmethod
    def _row_height(book) -> int:
        return 76 if len(book.ids) <= 12 else 64      # All of them fit, also with every page people can make

    def _add(self):
        self.accept()
        self.page_wanted.emit()

    # -- pages ----------------------------------------------------------------------
    def _pages_tab(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)
        if len(self._book.ids) - sum(len(g.pages) - 1 for g in self._book.groups if g.pages) <= ROOM_FOR_HINT:
            v.addWidget(lbl("Tap a page for its time, hold it to move it. Hidden ones stay out of the bar.", "meta"))
        self._row_high = self._row_height(self._book)
        self.grid = SortGrid(2, self._row_high, (36, 6), fixed=1)
        self.grid.reordered.connect(self._moved)
        v.addWidget(self.grid)
        v.addStretch()
        return page

    def _group_tab(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)
        row = QHBoxLayout()
        row.setSpacing(12)
        self.group_chips, self._chip_row = {}, QHBoxLayout()
        self._chip_row.setSpacing(12)
        row.addLayout(self._chip_row)
        row.addStretch()
        self.add_group = button("Add group")
        self.add_group.clicked.connect(self._make_group)
        row.addWidget(self.add_group)
        self.edit_group = button("Edit")
        self.edit_group.clicked.connect(self._edit_group)
        row.addWidget(self.edit_group)
        v.addLayout(row)
        self.group_about = lbl("", "meta")
        self.group_about.setWordWrap(True)
        v.addWidget(self.group_about)
        self.group_grid = SortGrid(2, self._row_high, (36, 6))
        self.group_grid.reordered.connect(self._moved_inside)
        v.addWidget(self.group_grid)
        v.addStretch()
        return page

    def _fill(self):
        """Make every row anew. The old ones are hidden and go with the sheet: one of them may be waiting for its own tap."""
        self.switches, self.rows, self._times = {}, {}, {}
        self._shown = self._now()
        groups, rows = {p: g for g in self._book.groups for p in g.pages}, {}
        for page in self._book.order:
            group = groups.get(page)
            if group is None:
                rows[page] = self._row(page)
            elif GROUP_ROW + group.id not in rows:
                rows[GROUP_ROW + group.id] = self._group_row(group)
        self.grid.set_items(list(rows.items()))
        for c in self.group_chips.values():
            self._chip_row.removeWidget(c)
            c.hide()
        self.group_chips = {}
        for group in self._book.groups:
            c = self.group_chips[group.id] = group_chip(group.name)
            c.clicked.connect(lambda _on, g=group.id: self.choose_group(g))
            self._chip_row.addWidget(c)
        self.add_group.setVisible(len(self.group_chips) < MOST_GROUPS)
        self._fill_group()

    def _fill_group(self):
        """The pages of the chosen group; the first one when that is gone."""
        groups = {g.id: g for g in self._book.groups}
        group = groups.get(self._group) or next(iter(groups.values()), None)
        self._group = group.id if group else None
        for key, c in self.group_chips.items():
            c.setChecked(key == self._group)
        self.edit_group.setVisible(bool(group))
        self.group_grid.set_items([(p, self._row(p)) for p in group.pages] if group else [])
        self.group_about.setText("Groups keep pages together under one name in the bar." if not group else
                                 f"Nothing is in {group.name} yet. Tap a page on the first tab to put it here.")
        self.group_about.setVisible(not group or not group.pages)

    def choose_group(self, group: str):
        """Show the pages of this group on their tab."""
        self._group = group
        self._fill_group()
        self._show_pages()

    def _make_group(self):
        sheet = GroupDialog(self._book, None, self.host)
        if sheet.exec():
            self._group = sheet.group
            self._changed()

    def _edit_group(self):
        if GroupDialog(self._book, self._group, self.host).exec():
            self._changed()

    def _now(self) -> tuple:
        """What the rows are made of."""
        return [(p, self._book.name(p)) for p in self._book.order], self._book.groups

    def _open_group(self, group: str):
        self.choose_group(group)
        self.tabs.setCurrentIndex(1)

    def _group_row(self, group) -> QWidget:
        """All of its pages as one, to carry or to open."""
        row = BoardRow(ruled=False)
        row.clicked.connect(lambda: self._open_group(group.id))
        h = QHBoxLayout(row)
        edge = (self._row_high - 64) // 2
        h.setContentsMargins(0, edge, 6, edge)
        h.setSpacing(14)
        h.addWidget(Grip())
        h.addWidget(lbl(group.name, "title"), 1)
        count = len(group.pages)
        h.addWidget(lbl(f"{count} page{'s' * (count > 1)}", "meta"))
        return row

    def _row(self, page: str) -> QWidget:
        row = self.rows[page] = BoardRow(ruled=False)
        row.clicked.connect(lambda: self.open_page(page))
        h = QHBoxLayout(row)
        edge = (self._row_high - 64) // 2
        h.setContentsMargins(0, edge, 6, edge)
        h.setSpacing(14)
        if page == HOME:
            h.addSpacing(28 + 14)
        else:
            h.addWidget(Grip())
        h.addWidget(lbl(self._book.name(page), "title"), 1)
        self._times[page] = lbl("", "meta")
        h.addWidget(self._times[page])
        switch = self.switches[page] = Switch(f"Show {self._book.name(page)}")
        switch.clicked.connect(lambda on: self._show_page(page, on))
        h.addWidget(switch)
        return row

    def _show_pages(self):
        book = self._book
        for page, switch in self.switches.items():
            main = page == book.main
            self._times[page].setText(("Main, " if main else "") + time_text(book.seconds(page)))
            switch.setChecked(page not in book.hidden)
            switch.setVisible(page != HOME and not main)     # These two are always there

    def open_page(self, page: str):
        """The sheet of one page; what is chosen there shows here at once."""
        sheet = PageDialog(self._book, page, self.host)
        sheet.changed.connect(self._changed)
        sheet.exec()

    def _changed(self):
        self.follow()
        self.pages_changed.emit()

    def follow(self):
        """The pages changed, here or by a command."""
        # A page may have another name now, or be gone
        if self._now() != self._shown:
            self._fill()
            self.add_page.setEnabled(len(self._book.own) < MOST_OWN)
        self._show_pages()

    def _show_page(self, page: str, on: bool):
        self._book.set_hidden(page, not on)
        self._changed()

    def _moved(self, pages: list):
        inside = {GROUP_ROW + g.id: g.pages for g in self._book.groups}
        # Something may have gone while it was carried
        self._book.set_order([p for key in pages for p in inside.get(key, [key]) if p in self._book.pages])
        self._changed()

    def _moved_inside(self, pages: list):
        group = self._book.find_group(self._group)
        if group and set(group.pages) == set(pages):        # Else it changed while one was carried
            inside = iter(pages)
            self._book.set_order([next(inside) if p in group.pages else p for p in self._book.order])
        self._changed()

    # -- figures ------------------------------------------------------------------------
    def _figures_tab(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(16)
        v.addWidget(lbl(f"Choose {SHOWN_FIGURES}. A new one replaces the first. "
                        "On Home, hold a figure to move it.", "meta"))
        grid = QGridLayout()
        grid.setSpacing(14)
        self.figure_chips = {}
        for i, (key, figure) in enumerate(FIGURES.items()):
            c = self.figure_chips[key] = chip(figure.name)
            c.setFixedHeight(88)
            c.setChecked(key in self._figures)
            c.clicked.connect(lambda _on, k=key: self._pick_figure(k))
            grid.addWidget(c, i // 3, i % 3)
        v.addLayout(grid)
        v.addStretch()
        return page

    def _pick_figure(self, key: str):
        if key not in self._figures:
            self._figures = [*self._figures[1:], key]
            self.figures_changed.emit(list(self._figures))
        for k, c in self.figure_chips.items():
            c.setChecked(k in self._figures)
