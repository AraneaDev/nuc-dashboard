"""
The sheet every detail view is built on.
"""

from PyQt6.QtCore import QEasingCurve, QPropertyAnimation, QRect, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QFontMetricsF, QPainter
from PyQt6.QtWidgets import QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from theme import FAULT_TEXT, MINT, TEXT, TOUCH, VIOLET_TEXT, px
from ui.board.controls import SignButton, mono_of, type_of
from ui.board.draw import Sheet, typeset
from ui.board.kit import TouchScroll, button
from ui.layers import SCREEN, Slab


class SheetName(QWidget):
    """What a sheet is, the way Aranea names its surfaces: SYSTEM // Processes."""

    def __init__(self, area: str, title: str):
        super().__init__()
        self._area, self._title = area, title
        self.alert = False      # Red, for a question about something destructive
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(TOUCH)

    def text(self) -> str:
        """The name without its area."""
        return self._title

    def setText(self, title: str):
        """Another name; the area stays."""
        self._title = title
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        middle, x = Qt.AlignmentFlag.AlignVCenter, 0.0
        if self._area:
            font = mono_of(px(20), 1.18)
            words = self._area.upper()
            for text, ink in ((words, FAULT_TEXT if self.alert else MINT), ("//", VIOLET_TEXT)) if self._title else ((words, MINT),):
                p.setFont(font)
                p.setPen(QColor(ink))
                wide = QFontMetricsF(font).horizontalAdvance(text)
                p.drawText(QRectF(x, 0, wide + 6, self.height()), middle, text)
                x += wide + 12
        p.setFont(type_of(px(28), QFont.Weight.DemiBold))
        p.setPen(QColor(TEXT))
        room = self.width() - x
        p.drawText(QRectF(x, 0, room, self.height()), middle,
                   p.fontMetrics().elidedText(typeset(self._title), Qt.TextElideMode.ElideRight, int(room)))


class PageTurner(QWidget):
    """Up and down by a screenful, for the rare list that doesn't fit. Out of sight when all of it shows."""

    def __init__(self):
        super().__init__()
        self._bar = self._area = None
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(8)
        self.up, self.down = SignButton('up', "Previous part", TOUCH), SignButton('down', "Next part", TOUCH)
        self.count = _Count()
        for w in (self.up, self.count, self.down):
            h.addWidget(w)
        self.up.clicked.connect(lambda: self.turn(-1))
        self.down.clicked.connect(lambda: self.turn(1))
        self._glide = QPropertyAnimation(self)
        self._glide.setPropertyName(b"value")
        self._glide.setDuration(220)
        self._glide.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.hide()

    def watch(self, area):
        """Follow this scroll area from now on; None for something that never scrolls."""
        self._glide.stop()
        if self._bar:
            self._bar.rangeChanged.disconnect(self._show)
            self._bar.valueChanged.disconnect(self._show)
        self._area, self._bar = area, area.verticalScrollBar() if area else None
        if self._bar:
            self._bar.rangeChanged.connect(self._show)
            self._bar.valueChanged.connect(self._show)
        self._show()

    def _step(self) -> int:
        """A screenful, less a line so you can see where you were; whole rows for lists that say how high those are."""
        room, row = self._area.viewport().height(), self._area.property("row")
        return max(1, room // row * row if row else room - 40)

    @property
    def place(self) -> list[int] | None:
        """Which part shows and how many there are; None when all of it shows."""
        most = self._bar.maximum() if self._bar else 0
        if most <= 0:
            return None
        at, pages = self._bar.value(), -(-most // self._step()) + 1
        return [pages if at >= most else min(pages - 1, round(at / self._step()) + 1), pages]

    def turn(self, by: int):
        """by: -1 for a screenful up, 1 for one down."""
        if not self._bar:
            return
        self._glide.stop()
        self._glide.setTargetObject(self._bar)
        self._glide.setStartValue(self._bar.value())
        self._glide.setEndValue(max(0, min(self._bar.maximum(), self._bar.value() + by * self._step())))
        self._glide.start()

    def _show(self, *_):
        most = self._bar.maximum() if self._bar else 0
        self.setVisible(most > 0)
        if most > 0:
            at, (here, pages) = self._bar.value(), self.place
            self.count.show_text(f"{here}/{pages}")
            self.up.setEnabled(at > 0)
            self.down.setEnabled(at < most)


class _Count(QWidget):
    """Where you are, between the two buttons: 2/5."""
    def __init__(self):
        super().__init__()
        self._text = ""
        self.setFixedSize(64, TOUCH)

    def show_text(self, text: str):
        if text != self._text:
            self._text = text
            self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setFont(mono_of(20))
        p.setPen(QColor(TEXT))
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._text)


class TouchDialog(Slab):
    """
    A slab of glass over the pages: its name and a close button in one row, then the body, then, only when there is
    something to choose, a row of buttons.

    Fill body_layout and footer_layout; add_header_widget puts something next to the close button. Without a height it
    is as high as its content. Everything should fit the screen: put things next to each other before letting them
    scroll. Pushing it down or touching next to it closes it. When it opened over another sheet, that one is still there.
    """

    WIDEST, TALLEST = 1244, 688
    FULL = (WIDEST, TALLEST)
    LEAST = 0       # For a sheet with a list, so it isn't a strip while that is short

    def __init__(self, parent=None, width: int = 900, height: int | None = None, title: str = "", area: str = "",
                 closable: bool = True):
        super().__init__(parent, Sheet(), QRect(0, 0, 100, 100))
        self.container = self.panel
        self._width, self._height = min(width, self.WIDEST), height
        g = Sheet.GLOW
        frame = QVBoxLayout(self.container)
        frame.setContentsMargins(g + 30, g + 12, g + 30, g + 24)
        frame.setSpacing(22)
        self.chosen = None          # The action choose() waits for
        self.header_layout = QHBoxLayout()
        self.header_layout.setSpacing(12)
        self.title_label = SheetName(area, title)
        self.header_layout.addWidget(self.title_label, 1)
        self.turner = PageTurner()
        self.header_layout.addWidget(self.turner)
        self.close_button = None
        if closable:
            self.close_button = SignButton('close', "Close", TOUCH)
            self.close_button.clicked.connect(lambda: self.dismiss())
            self.header_layout.addWidget(self.close_button)
        frame.addLayout(self.header_layout)

        self.scroll_area = TouchScroll()
        self.body = QWidget()
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        self.body_layout.setSpacing(14)
        self.scroll_area.setWidget(self.body)
        self.turner.watch(self.scroll_area)
        frame.addWidget(self.scroll_area, 1)

        self.footer_layout = QHBoxLayout()
        self.footer_layout.setSpacing(14)
        frame.addLayout(self.footer_layout)
        self._put()

    # -- size ------------------------------------------------------------------------
    def _put(self, height: int | None = None):
        """In the middle of the screen, with room for its light."""
        area, g = self.host.rect() if self.host else SCREEN, Sheet.GLOW
        height = min(height or self._height or self.TALLEST, self.TALLEST)
        self.rest = QRect((area.width() - self._width) // 2 - g, (area.height() - height) // 2 - g,
                          self._width + 2 * g, height + 2 * g)
        self.panel.setGeometry(self.rest)

    def needed(self) -> int:
        """How high everything on it is."""
        for w in self.panel.findChildren(QWidget):
            w.ensurePolished()
        frame = self.panel.layout()
        m, g = frame.contentsMargins(), Sheet.GLOW
        across = self._width + 2 * g - m.left() - m.right()
        parts = [TOUCH]
        body = self.body_layout
        body.activate()
        # What a wrapping label hints at by itself is for a much narrower sheet
        parts.append(body.totalHeightForWidth(across) if body.hasHeightForWidth()
                     else max(body.minimumSize().height(), body.sizeHint().height()))
        if self.footer_layout.count():
            parts.append(TOUCH)
        return max(self.LEAST, m.top() + m.bottom() - 2 * g + sum(parts) + frame.spacing() * (len(parts) - 1))

    def refit(self):
        """What is on it changed while it is open: as high as that needs. Qt shows what was added only a moment later."""
        QTimer.singleShot(0, self._refit)

    def _refit(self):
        if self.is_open and self.moving:        # Once it has landed
            QTimer.singleShot(50, self._refit)
        elif self._height is None and self.is_open:
            self._put(self.needed())
            self.panel.setGeometry(self.rest.translated(0, -self._raised))

    def _prepare(self):
        if self._height is None:
            self._put(self.needed())
        super()._prepare()

    def replace_body(self, widget: QWidget):
        """Something that looks after its own scrolling, over the full height."""
        self.scroll_area.hide()
        self.turner.watch(None)
        self.container.layout().insertWidget(1, widget, 1)

    # -- filling it --------------------------------------------------------------------
    def choose(self) -> str | None:
        """Open a sheet that asks for one action; the action's name, or None."""
        self.chosen = None
        self.exec()
        return self.chosen

    def pick(self, action: str):
        """The answer to choose(): close with this action."""
        self.chosen = action
        self.accept()

    def set_title(self, title: str):
        """Change the name in the header while the sheet is open."""
        self.title_label.setText(title)

    def set_alert(self, on: bool):
        """Red glass, for a question about something destructive."""
        self.container.set_alert(on)
        self.title_label.alert = on

    def add_header_widget(self, widget: QWidget, stretch: int = 0):
        """Between the name and the close button, after what was added before."""
        self.header_layout.insertWidget(self.header_layout.indexOf(self.turner), widget, stretch)
        return widget

    def add_header_button(self, text: str, callback, tone: str | None = None):
        """tone: as for add_footer_button. The callback gets no arguments."""
        btn = button(text, tone, TOUCH)
        btn.clicked.connect(lambda: callback())
        return self.add_header_widget(btn)

    def add_footer_button(self, text: str, callback, tone: str | None = None):
        """tone: 'signal' for the primary action, 'fault' for a destructive one. They share the row equally."""
        btn = button(text, tone, TOUCH)
        btn.clicked.connect(callback)
        self.footer_layout.addWidget(btn, 1)
        return btn
