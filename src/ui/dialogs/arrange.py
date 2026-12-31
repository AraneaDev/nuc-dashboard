"""
Putting the dashboard in your own order: the pages, how long each stays, and the figures on Home.
Everything takes effect at once.
"""

from PyQt6.QtCore import QPointF, Qt, pyqtSignal
from PyQt6.QtGui import QPainter
from PyQt6.QtWidgets import QGridLayout, QHBoxLayout, QVBoxLayout, QWidget

from pagebook import GROUP_NAME, HOME, MOST_OWN, time_text
from theme import TEXT
from ui.base import TouchDialog
from ui.board.draw import alpha
from ui.board.home import FIGURES, SHOWN_FIGURES
from ui.board.kit import BoardRow, Switch, button, chip, lbl
from ui.sorting import SortGrid

from .confirm import ask
from .own import OwnPageDialog
from .parts import with_tabs

GROUP_ROW = ""      # Its key among the pages, whose ids are never empty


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
        v.addWidget(lbl("Main page", "title"))
        self.about = lbl("", "meta")
        self.about.setWordWrap(True)
        v.addWidget(self.about)
        self.make_main = button("Make this the main page")
        self.make_main.clicked.connect(self._choose_main)
        v.addWidget(self.make_main)
        self.between_row = QWidget()
        h = QHBoxLayout(self.between_row)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(lbl("Come back here between all other pages", "text"), 1)
        self.between = Switch("Come back here between all other pages")
        self.between.setChecked(book.between)
        self.between.clicked.connect(self._set_between)
        h.addWidget(self.between)
        v.addWidget(self.between_row)
        if page != HOME:
            row = QHBoxLayout()
            row.addWidget(lbl(f"Keep it under {GROUP_NAME} in the bar", "text"), 1)
            self.grouped = Switch(f"Keep it under {GROUP_NAME} in the bar")
            self.grouped.setChecked(page in book.group)
            self.grouped.clicked.connect(self._set_grouped)
            row.addWidget(self.grouped)
            v.addLayout(row)
        if any(p.id == page for p in book.own):
            self.add_footer_button("Delete page", self._delete, 'fault')
            self.add_footer_button("Name and layout", self._edit)
        self._show()

    def _delete(self):
        name = self._book.name(self._page)
        if ask(f"Delete {name}?", "The page goes, with its layout. The widgets stay available for other pages.", "Delete page",
               self.host):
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

    def _set_grouped(self, on: bool):
        self._book.set_grouped(self._page, on)
        self._tell()

    def _set_between(self, on: bool):
        self._book.set_between(on)
        self._tell()


class ArrangeDialog(TouchDialog):
    """The pages with their order, time and switch, those under Server on a tab of their own, and the figures on Home."""

    pages_changed = pyqtSignal()        # The page book has the new choices
    figures_changed = pyqtSignal(list)  # The keys of all chosen ones, in order
    page_wanted = pyqtSignal()          # A new one

    def __init__(self, book, figures: list[str], parent=None, tab: int = 0):
        super().__init__(parent, self.WIDEST, self._height_for(book), title="Arrange", area="Dashboard")
        self._book = book
        self._figures = list(figures)
        self.tabs = with_tabs(self)
        self.tabs.addTab(self._pages_tab(), "Pages")
        self.tabs.addTab(self._group_tab(), GROUP_NAME)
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
        group, rows = self._book.group, []
        for page in self._book.order:
            if page not in group:
                rows.append((page, self._row(page)))
            elif GROUP_ROW not in dict(rows):
                rows.append((GROUP_ROW, self._group_row()))
        self.grid.set_items(rows)
        self.group_grid.set_items([(p, self._row(p)) for p in self._book.order if p in group])
        self.group_about.setText(f"These share the name {GROUP_NAME} in the bar. Tap one to take it out." if group else
                                 f"Nothing is under {GROUP_NAME}. Tap a page on the first tab to put it here.")

    def _now(self) -> list:
        """What the rows are made of."""
        return [(p, self._book.name(p), p in self._book.group) for p in self._book.order]

    def _group_row(self) -> QWidget:
        """All of them as one, to carry or to open."""
        row = BoardRow(ruled=False)
        row.clicked.connect(lambda: self.tabs.setCurrentIndex(1))
        h = QHBoxLayout(row)
        edge = (self._row_high - 64) // 2
        h.setContentsMargins(0, edge, 6, edge)
        h.setSpacing(14)
        h.addWidget(Grip())
        h.addWidget(lbl(GROUP_NAME, "title"), 1)
        count = len(self._book.group)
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
        # A page may have another name now, or be gone
        if self._now() != self._shown:
            self._fill()
            self.add_page.setEnabled(len(self._book.own) < MOST_OWN)
        self._show_pages()
        self.pages_changed.emit()

    def _show_page(self, page: str, on: bool):
        self._book.set_hidden(page, not on)
        self._changed()

    def _moved(self, pages: list):
        group = [p for p in self._book.order if p in self._book.group]
        self._book.set_order([p for key in pages for p in (group if key == GROUP_ROW else [key])])
        self._changed()

    def _moved_inside(self, pages: list):
        inside, group = iter(pages), self._book.group
        self._book.set_order([next(inside) if p in group else p for p in self._book.order])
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
