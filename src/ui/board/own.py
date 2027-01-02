"""
A page made of widgets: a layout with one in each place. On pages people made, hold a place to put something else there.
"""

import logging

from PyQt6.QtCore import QRect, QTimer, pyqtSignal
from PyQt6.QtGui import QPainter
from PyQt6.QtWidgets import QWidget

from pagelist import LAYOUTS, Page
from theme import TEXT

from .draw import alpha
from .kit import SIDE, button
from .widgets import PARTS

logger = logging.getLogger(__name__)

COLUMNS, ROWS = 6, 2
ACROSS, DOWN = 56, 40       # Between two places
TOP, FOOT = 18, 28
USUAL_WIDTH, USUAL_HEIGHT = 1280, 656      # A page: the screen without the bar


def places(layout: str, width: int = USUAL_WIDTH, height: int = USUAL_HEIGHT) -> list[QRect]:
    """Where each place of a layout is on a page of this size."""
    column = (width - 2 * SIDE + ACROSS) / COLUMNS
    row = (height - TOP - FOOT + DOWN) / ROWS
    return [QRect(round(SIDE + x * column), round(TOP + y * row), round(w * column - ACROSS), round(h * row - DOWN))
            for x, y, w, h in LAYOUTS[layout].places]


def make_part(widget: str, place: QRect, thresholds=None):
    """The widget with this id, built for a place of this size."""
    return PARTS[widget](place.width(), place.height() > USUAL_HEIGHT / 2, thresholds)


class OwnPage(QWidget):
    """One page out of the page book, with its widgets."""

    wanted = pyqtSignal(str, object)      # Passed on from the widgets
    place_wanted = pyqtSignal(int)        # Someone wants something (else) in this place, counted from 1

    def __init__(self, page: Page, thresholds=None, parent=None, fixed: bool = False):
        super().__init__(parent)
        self.page = page
        self._fixed = fixed               # Came with the dashboard, so its widgets stay
        self.parts: list = []
        for number, (widget, place) in enumerate(zip(page.widgets, places(page.layout), strict=False), 1):
            if widget:
                part = make_part(widget, place, thresholds)
                part.wanted.connect(self.wanted)
            else:
                part = button("Choose a widget")
                part.clicked.connect(lambda _on, n=number: self.place_wanted.emit(n))
            part.setParent(self)
            self.parts.append(part)
        self._lay_out()

    def _lay_out(self):
        for widget, part, place in zip(self.page.widgets, self.parts, places(self.page.layout, self.width(), self.height()),
                                       strict=False):
            if not widget:      # The button in the middle of its place
                size = part.height()
                place = QRect(place.center().x() - 130, place.center().y() - size // 2, 260, size)
            part.setGeometry(place)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._lay_out()

    def update_data(self, data: dict):
        """Pass a DataWorker snapshot on; a widget that fails doesn't take the others along."""
        for widget, part in zip(self.page.widgets, self.parts, strict=False):
            if widget:
                try:
                    part.fill(data)
                except Exception as e:      # The others still have something to show
                    logger.error("Widget %s failed: %s", widget, e, exc_info=True)

    def on_hold(self, point):
        """Holding a place asks for another widget there."""
        if self._fixed:
            return None
        spot = self.mapFromGlobal(point).toPoint()
        for number, place in enumerate(places(self.page.layout, self.width(), self.height()), 1):
            if place.contains(spot):
                # After the router is done with this finger: the answer may replace the widget under it
                QTimer.singleShot(0, lambda n=number: self.place_wanted.emit(n))
                return True
        return None

    def paintEvent(self, event):
        """Thin lines between the places."""
        p, ink = QPainter(self), alpha(TEXT, 0.14)
        for place in places(self.page.layout, self.width(), self.height()):
            if place.left() > SIDE + 1:
                p.fillRect(place.left() - ACROSS // 2, place.top(), 1, place.height(), ink)
            if place.top() > TOP + 1:
                p.fillRect(place.left(), place.top() - DOWN // 2, place.width(), 1, ink)
