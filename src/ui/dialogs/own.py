"""
Making a page of your own: its name and layout, and what goes in each place.
"""

import json

from PyQt6.QtCore import QPointF, QRectF, QSize, QSizeF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetricsF, QLinearGradient, QPainter, QPixmap
from PyQt6.QtWidgets import QGridLayout, QHBoxLayout, QLineEdit, QPushButton

from pagebook import LAYOUTS, LONGEST_NAME, READY, WIDGETS, Ready, Refused
from theme import FAULT_TEXT, LIGHT, MINT, TEXT, TOUCH, px
from ui.base import TouchDialog
from ui.board.controls import paint_sign, type_of
from ui.board.draw import alpha, lit, plate
from ui.board.kit import lbl
from ui.board.own import USUAL_HEIGHT, USUAL_WIDTH, make_part, places
from ui.board.usage import UsageBars
from ui.utils import picture_of


class _Card(QPushButton):
    """Something to choose, with a picture of it above its name. Subclasses have paint_picture(painter, area)."""

    def __init__(self, name: str, height: int, chosen: bool = False):
        super().__init__(name)
        self.setAccessibleName(name)
        self.setCheckable(True)
        self.setChecked(chosen)
        self.setFixedHeight(height)

    def paint_plate(self, p, area: QRectF) -> QColor:
        """Lit when chosen. Returns the colour for the name."""
        on = self.isChecked() or self.isDown()
        plate(p, area, lit(0, area.width(), 0.30) if on else alpha(TEXT, 0.05), QColor(MINT) if on else alpha(MINT, 0.30), 14)
        return QColor(TEXT if on else LIGHT)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        area = QRectF(self.rect())
        ink = self.paint_plate(p, area)
        foot = px(34)
        self.paint_picture(p, area.adjusted(16, 14, -16, -foot - 6))
        p.setPen(ink)
        p.setFont(type_of(px(20), QFont.Weight.DemiBold))
        p.drawText(area.adjusted(12, area.height() - foot - 4, -12, -6), Qt.AlignmentFlag.AlignCenter, self.text())


class LayoutCard(_Card):
    """The places of a layout, drawn small."""
    def __init__(self, layout: str, chosen: bool):
        super().__init__(LAYOUTS[layout].name, 150, chosen)
        self.layout_id = layout

    def paint_picture(self, p, area):
        """The places of the layout, in small."""
        width = min(area.width(), area.height() * 16 / 9)
        left = area.center().x() - width / 2
        for x, y, w, h in LAYOUTS[self.layout_id].places:
            spot = QRectF(left + x * width / 6 + 2, area.top() + y * area.height() / 2 + 2,
                          w * width / 6 - 4, h * area.height() / 2 - 4)
            p.fillRect(spot, alpha(MINT, 0.45 if self.isChecked() else 0.22))


class WidgetCard(_Card):
    """The widget as it looks now, made smaller."""

    PREVIEW = QSize(214, 86)

    def __init__(self, widget: str, data: dict, chosen: bool, thresholds=None, parent=None):
        super().__init__(WIDGETS[widget], 100, chosen)
        self.setParent(parent)
        place = places('large-two')[1]
        part = make_part(widget, place, thresholds)
        part.setParent(self)      # For the colours of its text
        part.resize(place.size())
        part.fill(data)
        self._picture = self._top_of(picture_of(part))
        part.hide()
        part.deleteLater()

    @classmethod
    def _top_of(cls, whole: QPixmap) -> QPixmap:
        """As much of the widget as can still be read, fading out at the foot."""
        size = QSizeF(cls.PREVIEW)
        picture = QPixmap(cls.PREVIEW)
        picture.fill(Qt.GlobalColor.transparent)
        p = QPainter(picture)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        scale = size.width() / whole.deviceIndependentSize().width()
        p.drawPixmap(QRectF(QPointF(0, 0), whole.deviceIndependentSize() * scale), whole, QRectF(whole.rect()))
        fade = QLinearGradient(0, size.height() * 0.6, 0, size.height())
        fade.setColorAt(0, QColor(0, 0, 0, 255))
        fade.setColorAt(1, QColor(0, 0, 0, 0))
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        p.fillRect(picture.rect(), fade)
        p.end()
        return picture

    def paintEvent(self, event):
        """The name at the left, so the picture can be larger."""
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        area = QRectF(self.rect())
        ink = self.paint_plate(p, area)
        p.setPen(ink)
        p.setFont(type_of(px(21), QFont.Weight.DemiBold))
        p.drawText(area.adjusted(18, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, self.text())
        self.paint_picture(p, area.adjusted(area.width() - self.PREVIEW.width() - 14, 10, -14, 0))

    def paint_picture(self, p, area):
        """The widget itself, in small."""
        p.drawPixmap(area.topLeft(), self._picture)


class ReadyCard(_Card):
    """A page to begin with, as it would look now; without one a plus, for a page someone fills by themselves."""

    HEIGHT = 250

    def __init__(self, ready: Ready | None, data: dict, thresholds=None, parent=None):
        super().__init__(ready.name if ready else "Make your own", self.HEIGHT)
        self.setParent(parent)
        self._pictures = []
        self._about = (ready.about or ", ".join(WIDGETS[w] for w in ready.widgets)) if ready else "You choose every widget"
        self.setAccessibleDescription(self._about)
        for widget, place in zip(ready.widgets, places(ready.layout), strict=True) if ready else ():
            part = make_part(widget, place, thresholds)
            part.setParent(self)      # For the colours of its text
            part.resize(place.size())
            part.fill(data)
            self._pictures.append((place, picture_of(part)))
            part.hide()
            part.deleteLater()

    def paintEvent(self, event):
        """The page on top, its name and what is on it under that."""
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        area = QRectF(self.rect())
        ink = self.paint_plate(p, area)
        words = area.adjusted(18, 0, -18, -12)
        p.setPen(QColor(LIGHT))
        p.setFont(type_of(px(18), QFont.Weight.Medium))
        line = QFontMetricsF(p.font()).elidedText(self._about, Qt.TextElideMode.ElideRight, words.width())
        p.drawText(words, Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignLeft, line)
        words.adjust(0, 0, 0, -px(26))
        p.setPen(ink)
        p.setFont(type_of(px(22), QFont.Weight.DemiBold))
        p.drawText(words, Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignLeft, self.text())
        self.paint_picture(p, QRectF(area.left() + 14, area.top() + 14, area.width() - 28, words.bottom() - px(34) - area.top() - 14))

    def paint_picture(self, p, area):
        """Each widget in its place, in small."""
        if not self._pictures:
            paint_sign(p, 'plus', area.center(), 56, QColor(MINT))
            return
        scale = min(area.width() / USUAL_WIDTH, area.height() / USUAL_HEIGHT)
        corner = QPointF(area.center().x() - USUAL_WIDTH * scale / 2, area.top())
        for place, picture in self._pictures:
            spot = QRectF(corner + QPointF(place.topLeft()) * scale, QSizeF(place.size()) * scale)
            p.fillRect(spot.adjusted(-3, -3, 3, 3), alpha(MINT, 0.07))
            p.drawPixmap(spot, picture, QRectF(picture.rect()))


class NewPageDialog(TouchDialog):
    """Pages to begin with. `page` is the id of the one that was made; None after accept() when someone rather makes their own."""

    def __init__(self, book, data: dict, parent=None, thresholds=None):
        """data: a snapshot, to show each page as it would look now."""
        super().__init__(parent, self.WIDEST, title="Add a page", area="Dashboard")
        self._book, self.page = book, None
        self.problem = lbl("", "note")
        self.problem.setStyleSheet(f"color: {FAULT_TEXT};")
        self.problem.hide()
        self.body_layout.addWidget(self.problem)
        grid = QGridLayout()
        grid.setSpacing(12)
        self.cards = []
        for i, ready in enumerate((*READY, None)):
            card = ReadyCard(ready, data, thresholds, self.body)
            card.clicked.connect(lambda _on, r=ready: self._pick(r))
            grid.addWidget(card, i // 3, i % 3)
            self.cards.append(card)
        self.body_layout.addLayout(grid)

    def _pick(self, ready: Ready | None):
        try:
            self.page = self._book.add_ready(ready) if ready else None
        except Refused as e:
            self.problem.setText(str(e))
            self.problem.show()
            self.refit()
            return
        self.accept()


class OwnPageDialog(TouchDialog):
    """Name and layout, for a new page or one that is there. `page` is its id after accept()."""

    def __init__(self, book, page: str | None = None, parent=None):
        super().__init__(parent, 1100, title=book.name(page) if page else "New page", area="Page")
        self._book, self.page = book, page
        own = book.pages[page] if page else None
        v = self.body_layout
        v.addWidget(lbl("Name", "title"))
        self.name = QLineEdit(own.name if own else "")
        self.name.setMaxLength(LONGEST_NAME)
        self.name.setFixedHeight(TOUCH)
        self.name.setPlaceholderText("Tap to type a name")
        self.name.textChanged.connect(lambda: self._say(""))
        v.addWidget(self.name)
        self.problem = lbl("", "note")
        self.problem.setStyleSheet(f"color: {FAULT_TEXT};")
        self.problem.hide()
        v.addWidget(self.problem)
        self.cards = {}
        self.layout_id = own.layout if own else 'large-two'
        self._view = bool(own and own.blocks)          # Its blocks come from a description, so there is no layout to choose
        self._layouts()
        self.add_footer_button("Cancel", self.reject)
        self.add_footer_button("Save" if page else "Add page", self._save, 'signal')

    def _layouts(self):
        if self._view:
            return
        self.body_layout.addWidget(lbl("Layout", "title"))
        row = QHBoxLayout()
        row.setSpacing(14)
        for layout in LAYOUTS:
            card = self.cards[layout] = LayoutCard(layout, layout == self.layout_id)
            card.clicked.connect(lambda _on, k=layout: self._pick(k))
            row.addWidget(card, 1)
        self.body_layout.addLayout(row)

    def _say(self, problem: str):
        """What is wrong; without that its line takes no room."""
        self.problem.setText(problem)
        if self.problem.isHidden() == bool(problem):
            self.problem.setVisible(bool(problem))
            self.refit()

    def _pick(self, layout: str):
        self.layout_id = layout
        for key, card in self.cards.items():
            card.setChecked(key == layout)

    def _save(self):
        try:
            if self.page:
                self._book.rename(self.page, self.name.text())
                if not self._view:
                    self._book.set_layout(self.page, self.layout_id)
            else:
                self.page = self._book.add(self.name.text(), self.layout_id)
        except Refused as e:
            self._say(str(e))
            return
        self.accept()


class WidgetDialog(TouchDialog):
    """What goes in one place. `widget` is what was chosen, "" for nothing."""

    page_wanted = pyqtSignal()        # Rather change the page itself

    def __init__(self, chosen: str, data: dict, parent=None, thresholds=None):
        super().__init__(parent, self.WIDEST, title="Choose a widget", area="Page")
        self.widget = chosen
        grid = QGridLayout()
        grid.setSpacing(12)
        self.cards = {}
        for i, widget in enumerate(WIDGETS):
            card = self.cards[widget] = WidgetCard(widget, data, widget == chosen, thresholds, self.body)
            card.clicked.connect(lambda _on, w=widget: self._pick(w))
            grid.addWidget(card, i // 3, i % 3)
        self.body_layout.addLayout(grid)
        if chosen:
            self.add_header_button("Leave empty", lambda: self._pick(""))
        self.add_header_button("Edit page", self._edit)

    def _pick(self, widget: str):
        self.widget = widget
        self.accept()

    def _edit(self):
        self.reject()
        self.page_wanted.emit()


class UsageDialog(TouchDialog):
    """Every limit of every agent, with the moment it starts again."""

    def __init__(self, usage: list[dict], parent=None):
        super().__init__(parent, 1000, title="Usage", area="AI")
        self._usage = usage
        bars = UsageBars(full=True)
        bars.setMinimumHeight(min(bars.needed(usage), 510))
        bars.set_usage(usage)
        self.body_layout.addWidget(bars)
        if any(u['id'] == 'claude' for u in usage):
            self.body_layout.addWidget(lbl("Claude's tokens are from this machine only, without what came from its cache.",
                                           "meta", elided=True))

    def about(self) -> tuple[str, str]:
        """For the assistant."""
        return "AI usage", json.dumps(self._usage)
