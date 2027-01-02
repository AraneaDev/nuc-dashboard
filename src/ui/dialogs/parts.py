"""
Pieces shared by the dialogs: tabs on a rail, a touch stepper, a row to add something, captioned figures and tables.
"""

import segno
from PyQt6.QtCore import QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPainter, QValidator
from PyQt6.QtWidgets import (
    QAbstractButton,
    QButtonGroup,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QSpinBox,
    QStackedWidget,
    QWidget,
)

from context import LONGEST
from theme import LIGHT, MINT, TEXT, TOUCH, px, rgba
from ui.board.controls import SignButton, repeat, type_of
from ui.board.draw import alpha, lit
from ui.board.kit import TouchScroll, button, lbl
from ui.utils import hbox, vbox


class _RailButton(QAbstractButton):
    """A tab on the rail. The chosen one is lit from its left edge, as a selected row in Aranea."""

    def __init__(self, text: str):
        super().__init__()
        self.setText(text)
        self.setCheckable(True)
        self.setFixedHeight(TOUCH)

    @staticmethod
    def width_of(text: str) -> int:
        """Room for it when chosen or not."""
        return QFontMetrics(type_of(px(22))).horizontalAdvance(text) + 46

    def paintEvent(self, event):
        p = QPainter(self)
        area, on = QRectF(self.rect()), self.isChecked()
        if on:
            p.fillRect(area, lit(0, area.width(), 0.24))
            p.fillRect(QRectF(0, 0, 4, area.height()), QColor(MINT))
        elif self.isDown():
            p.fillRect(area, alpha(TEXT, 0.08))
        p.setFont(type_of(px(22), QFont.Weight.DemiBold if on else QFont.Weight.Medium))
        p.setPen(QColor(TEXT if on else LIGHT))
        p.drawText(area.adjusted(22, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, self.text())


def _scrolling(page: QWidget) -> TouchScroll:
    area = TouchScroll()
    area.setWidget(page)
    area.setProperty("row", page.property("row"))
    return area


class CodeToScan(QWidget):
    """A QR code, dark on white as cameras like it."""

    def __init__(self, text: str, side: int = 520):
        """side: its width and height."""
        super().__init__()
        self._rows = [bytes(row) for row in segno.make(text, error='l', micro=False).matrix]
        self.setFixedSize(side, side)

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("white"))
        count = len(self._rows) + 8         # Four empty ones around it belong to the code
        size = self.width() // count
        edge = (self.width() - size * (count - 8)) // 2
        for y, row in enumerate(self._rows):
            for x, dark in enumerate(row):
                if dark:
                    p.fillRect(QRectF(edge + x * size, edge + y * size, size, size), QColor("black"))


class SideTabs(QWidget):
    """Tabs on a rail at the left, so the pages next to it get the full height."""

    changed = pyqtSignal(object)      # The scroll area of the page that shows, or None

    def __init__(self, parent=None):
        super().__init__(parent)
        h = hbox(0, self)
        self._rail = vbox(4)
        self._rail.addStretch()
        h.addLayout(self._rail)
        h.addSpacing(16)
        line = QWidget()
        line.setFixedWidth(1)
        line.setStyleSheet(f"background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {rgba(MINT, 0.40)},"
                           f" stop:1 {rgba(MINT, 0.05)});")
        h.addWidget(line)
        h.addSpacing(28)
        self._stack = QStackedWidget()
        h.addWidget(self._stack, 1)
        self._group = QButtonGroup(self)
        self._group.idClicked.connect(self._go)

    def addTab(self, page: QWidget, text: str, scroll: bool = False) -> int:
        """scroll: the page can become longer than the screen. Its property `row` is the height of its rows, if they have one."""
        index = self._stack.addWidget(_scrolling(page) if scroll else page)
        tab = _RailButton(text)
        tab.setChecked(index == 0)
        self._group.addButton(tab, index)
        self._rail.insertWidget(index, tab)
        wide = max(150, *(_RailButton.width_of(b.text()) for b in self._group.buttons()))
        for b in self._group.buttons():
            b.setFixedWidth(wide)
        return index

    def setTab(self, index: int, page: QWidget, scroll: bool = False):
        """What is on a tab that was added empty."""
        empty, current = self._stack.widget(index), self._stack.currentIndex()
        self._stack.insertWidget(index, _scrolling(page) if scroll else page)
        self._stack.removeWidget(empty)
        empty.deleteLater()
        self._stack.setCurrentIndex(current)
        if index == current:
            self.changed.emit(self.area())

    def area(self):
        """The scroll area of the page that shows, or None when that never scrolls."""
        page = self._stack.currentWidget()
        return page if isinstance(page, TouchScroll) else None

    def count(self) -> int:
        """How many tabs there are."""
        return self._stack.count()

    def tabText(self, index: int) -> str:
        """The name on a tab."""
        return self._group.button(index).text()

    def _go(self, index: int):
        self._stack.setCurrentIndex(index)
        self.changed.emit(self.area())

    def setCurrentIndex(self, index: int):
        """Open a tab by its number, as a tap does."""
        self._group.button(index).setChecked(True)
        self._go(index)


class Readable:
    """A sheet someone can ask the assistant about: it tells what stands on it."""

    subject = ""        # What to call it; its name when empty
    reads_from_the_end = False

    def about(self) -> tuple[str, str]:
        """What to call it, and the text on it."""
        texts = [w.text() for w in self.container.findChildren(QLabel) if w.text() and w.isVisibleTo(self.container)]
        # The end of a log counts most, the start of anything else
        text = "\n".join(texts)
        return self.subject or self.title_label.text(), text[-LONGEST:] if self.reads_from_the_end else text[:LONGEST]


def with_tabs(dialog) -> SideTabs:
    """Give a dialog tabs in place of its body."""
    tabs = SideTabs()
    dialog.replace_body(tabs)
    tabs.changed.connect(dialog.turner.watch)
    return tabs


class _Seconds(QSpinBox):
    """Seconds, shown as "30 min" when that is what they are. While someone types it is seconds again."""

    def __init__(self):
        super().__init__()
        self._typing = False

    def textFromValue(self, value: int) -> str:
        if self._typing or value < 60 or value % 60:
            return f"{value}" if self._typing else f"{value} s"
        return f"{value // 60} min"

    def valueFromText(self, text: str) -> int:
        digits = "".join(c for c in text if c.isdigit())
        return int(digits or 0) * (60 if text.endswith("min") else 1)

    def validate(self, text: str, at: int):
        return super().validate(text, at) if self._typing else (QValidator.State.Acceptable, text, at)

    def _type(self, on: bool):
        value = self.value()            # Read while the text is still in the old form
        self._typing = on
        self.setSuffix(" s" if on else "")
        self.setValue(value)

    def focusInEvent(self, event):
        # A sheet that opens also gives its first field the focus; nobody is typing then
        if event.reason() not in (Qt.FocusReason.TabFocusReason, Qt.FocusReason.ActiveWindowFocusReason):
            self._type(True)
        super().focusInEvent(event)

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self._type(False)


class _Digits(QSpinBox):
    """A number with a zero in front: 07."""

    def textFromValue(self, value: int) -> str:
        return f"{value:02d}"


class Stepper(QWidget):
    """A number between minus and plus. Hold to run, tap the number to type it."""

    def __init__(self, low: int, high: int, step: int = 1, suffix: str = "", parent=None, digits: bool = False):
        """digits: always two of them, as on a clock."""
        super().__init__(parent)
        h = hbox(8, self)
        self.spin = _Seconds() if suffix == "s" else _Digits() if digits else QSpinBox()
        self.spin.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self.spin.setRange(low, high)
        self.spin.setSingleStep(step)
        self.spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if suffix and suffix != "s":
            self.spin.setSuffix(f" {suffix}" if suffix[0].isalpha() else suffix)
        for sign, name, slot in (("minus", "Less", self.spin.stepDown), ("plus", "More", self.spin.stepUp)):
            b = SignButton(sign, name, TOUCH)
            repeat(b)
            b.setAutoRepeatInterval(70)
            b.clicked.connect(slot)
            h.addWidget(b)
        h.insertWidget(1, self.spin, 1)


def field(caption: str, widget: QWidget) -> QWidget:
    """A caption over an input."""
    box = QWidget()
    v = vbox(6, box)
    v.addWidget(lbl(caption, "meta"))
    v.addWidget(widget)
    return box


def adder(hint: str, longest: int, typed, add) -> tuple[QHBoxLayout, QLineEdit, QLineEdit, QWidget]:
    """
    A row to add something with a name and an address: the row, both fields and the button.
    longest: characters in a name. typed() is called at every change, add() by the button.
    """
    row = hbox(12)
    name, address = QLineEdit(), QLineEdit()
    for edit, words, size in ((name, "Name", 1), (address, hint, 2)):
        edit.setPlaceholderText(words)
        edit.setFixedHeight(TOUCH)
        edit.textChanged.connect(lambda: typed())
        row.addWidget(edit, size)
    name.setMaxLength(longest)
    address.setInputMethodHints(Qt.InputMethodHint.ImhUrlCharactersOnly)
    go = button("Add", 'signal')
    go.setMinimumWidth(130)
    go.clicked.connect(lambda: add())
    row.addWidget(go)
    return row, name, address, go


def figures(pairs, columns: int = 4) -> QGridLayout:
    """Captioned values in a grid. pairs: (caption, value)."""
    grid = QGridLayout()
    grid.setHorizontalSpacing(24)
    grid.setVerticalSpacing(2)
    for i, (caption, value) in enumerate(pairs):
        row, col = divmod(i, columns)
        grid.addWidget(lbl(caption, "label"), row * 3, col)
        grid.addWidget(lbl(str(value), "value"), row * 3 + 1, col)
        grid.setRowMinimumHeight(row * 3 + 2, 10 if (row + 1) * columns < len(pairs) else 0)
    for col in range(columns):
        grid.setColumnStretch(col, 1)
    return grid


def line(cells, height: int = 50) -> QWidget:
    """A row of a table. cells: (text, role, tone, width); width 0 takes what is left, below 0 aligns right."""
    row = QWidget()
    row.setObjectName("Line")
    row.setFixedHeight(height)
    h = hbox(14, row)
    for text, role, tone, width in cells:
        label: QLabel = lbl(str(text), role, tone, elided=True)
        if width:
            label.setFixedWidth(abs(width))
        if width < 0:
            label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        h.addWidget(label, 0 if width else 1)
    return row


def two_columns(on: QWidget) -> QGridLayout:
    """A grid for compact rows, in two columns of the same width."""
    grid = QGridLayout(on)
    grid.setContentsMargins(0, 0, 0, 0)
    grid.setHorizontalSpacing(40)
    grid.setVerticalSpacing(4)
    grid.setColumnStretch(0, 1)
    grid.setColumnStretch(1, 1)
    return grid


def in_columns(rows: list, columns: int = 2, gap: int = 48) -> QGridLayout:
    """Rows side by side, read down first."""
    grid = QGridLayout()
    grid.setContentsMargins(0, 0, 0, 0)         # In line with the name of the sheet, also as the layout of a widget
    grid.setHorizontalSpacing(gap)
    grid.setVerticalSpacing(0)
    deep = -(-len(rows) // columns)
    for i, row in enumerate(rows):
        grid.addWidget(row, i % deep, i // deep)
    for col in range(columns):
        grid.setColumnStretch(col, 1)
    return grid
