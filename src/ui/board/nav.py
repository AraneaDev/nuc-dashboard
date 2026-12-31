"""
Top bar: the page names in plain type over the backdrop, with the time and the
system state on the right. The current page has a mint underline that fills as
the auto-rotate timer runs, and travels along while a page turns. What plays in
the house stands next to the time. Pages about the server share one name, Server;
on one of them the bar shows those pages, with an arrow back to the others. Pull the bar down, or tap the time, for the shade.
"""

from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter
from PyQt6.QtWidgets import QWidget

from pagebook import GROUP_NAME
from theme import FAULT, LIGHT, MINT, TEXT

from .controls import paint_sign
from .draw import INK, TONES, alpha, plate, text_font
from .kit import SIDE

RAIL_HEIGHT = 64
TAB_PAD, TAB_PAD_LEAST = 16, 9
CORNER = 150          # Kept free for the clock and the state
STATE_WORDS = {'warn': "Needs attention", 'fault': "Problem", 'dim': "Waiting"}
GROUP, BACK = -1, -2      # In the bar in place of a page's number
BACK_WIDE = 22
PILL_MOST = 230       # Width of what plays; at its least there is only the sign
PILL_LEAST = 60


class NavRail(QWidget):
    """The bar along the top. Pages go by their number; the setters only repaint when something changed."""

    tab_clicked = pyqtSignal(int)
    shade_wanted = pyqtSignal()
    playing_clicked = pyqtSignal()
    arrange_wanted = pyqtSignal()      # Someone held a page name

    def __init__(self, pages: list[str], parent=None):
        super().__init__(parent)
        self._pages = pages
        self._order = list(range(len(pages)))
        self._group: list[int] = []
        self._group_tone = 'rise'
        self._last = None            # The page under Server that showed last
        self._outside = False        # Someone tapped the arrow: the other pages show, though one under Server is open
        self._current = 0
        self._travel = None          # From, to and how far, while a page turns
        self._progress = 0.0
        self._clock = ""
        self._status_tone = 'rise'
        self._show_clock = False
        self._playing = ""
        self._unread = 0
        self._tab_rects: list[QRectF] = []
        self._pad = TAB_PAD
        self._pill = QRectF()
        self._corner = QRectF()
        self.setFixedHeight(RAIL_HEIGHT)

    # -- state ---------------------------------------------------------------
    def _change(self, **values):
        if any(getattr(self, k) != v for k, v in values.items()):
            for k, v in values.items():
                setattr(self, k, v)
            self.update()

    def set_pages(self, names: list[str]):
        """The names of all pages, by number; set_order() says which of them show."""
        self._change(_pages=list(names))

    def set_order(self, order: list[int]):
        """The pages that show, in this order."""
        self._change(_order=list(order))

    def set_current(self, index: int):
        """Underline the page that shows, by its number."""
        if index != self._current:
            self._outside = False
        if index in self._group:
            self._last = index
        self._change(_current=index, _travel=None)

    def set_group(self, pages: list[int]):
        """The pages that share the name Server."""
        self._change(_group=list(pages))

    def set_group_tone(self, tone: str):
        """How the pages under Server are doing, for when their own names don't show."""
        self._change(_group_tone=tone)

    @property
    def items(self) -> list[int]:
        """What the bar shows now: pages, GROUP in place of those under Server, or those with BACK before them."""
        members = [i for i in self._order if i in self._group]
        if len(members) < 2:            # One page can just as well have its own name there
            return self._order
        if self._current in members and not self._outside:
            return [BACK, *members]
        return [GROUP if i == members[0] else i for i in self._order if i == members[0] or i not in members]

    def _item_of(self, index: int) -> int | None:
        """What stands for a page in the bar now."""
        items = self.items
        return index if index in items else GROUP if index in self._group and index in self._order and GROUP in items else None

    def set_travel(self, here: int, there: int, part: float):
        """The underline on its way from one page to another; part is 0 to 1."""
        self._change(_travel=(here, there, part) if 0 < part < 1 else None)

    def set_progress(self, fraction: float):
        """How much of the page's time has passed, 0 to 1."""
        fraction = max(0.0, min(1.0, fraction))
        if abs(fraction - self._progress) > 0.01 or (fraction == 0) != (self._progress == 0):
            self._change(_progress=fraction)

    def set_clock(self, text: str, visible: bool):
        """Only what follows the last space shows: the time without the day."""
        self._change(_clock=text, _show_clock=visible)

    def set_status(self, tone: str):
        """A tone from worst_tone()."""
        self._change(_status_tone=tone)

    def set_playing(self, text: str):
        """What plays in the house; "" when nothing does."""
        self._change(_playing=text)

    def set_unread(self, count: int):
        """Alerts nobody looked at yet."""
        self._change(_unread=count)

    # -- input ---------------------------------------------------------------
    def _layout_tabs(self, fm):
        """Closer together when there are many; if that isn't enough, the bar moves along with the page."""
        items = self.items
        words = [BACK_WIDE if i == BACK else fm.horizontalAdvance(self._name(i)) for i in items]
        room, gaps = self.width() - CORNER - SIDE, 2 * max(1, len(words) - 1)
        self._pad = max(TAB_PAD_LEAST, min(TAB_PAD, (room - sum(words)) // gaps))
        x = float(SIDE - self._pad)
        over = sum(words) + self._pad * gaps - room
        here = self._item_of(self._current)
        if over > 0 and here is not None:
            at = items.index(here)
            middle = sum(words[:at]) + words[at] / 2 + self._pad * 2 * at
            x -= max(0.0, min(over, middle - room / 2))
        self._tab_rects = []
        for wide in words:
            w = wide + self._pad * 2
            self._tab_rects.append(QRectF(x, 0, w, self.height()))
            x += w
        if items[:1] == [BACK] and self._tab_rects[0].left() >= 0:
            self._tab_rects[0].setLeft(0)        # Easier to hit

    def _name(self, item: int) -> str:
        return GROUP_NAME if item == GROUP else self._pages[item]

    def _tab_at(self, spot) -> int | None:
        """The page whose name is there. Names that run on under the corner don't count."""
        if spot.x() >= self.width() - CORNER:
            return None
        return next((i for i, r in zip(self.items, self._tab_rects, strict=False) if r.contains(spot)), None)

    def mouseReleaseEvent(self, event):
        event.accept()
        spot = event.position()
        if not self.rect().contains(spot.toPoint()):
            return
        page = self._tab_at(spot)
        if page == BACK:
            self._change(_outside=True)
        elif page == GROUP:
            members = [i for i in self._order if i in self._group]
            if self._current in members:
                self._change(_outside=False)
            else:
                self.tab_clicked.emit(self._last if self._last in members else members[0])
        elif page is not None:
            self.tab_clicked.emit(page)
        elif self._pill.contains(spot):
            self.playing_clicked.emit()
        elif self._corner.contains(spot):
            self.shade_wanted.emit()

    def mousePressEvent(self, event):
        event.accept()

    def on_hold(self, point):
        """Holding a page name is the way to put the pages in another order."""
        if self._tab_at(self.mapFromGlobal(point)) is not None:
            self.arrange_wanted.emit()
            return True
        return None

    # -- painting ------------------------------------------------------------
    def _line_of(self, index: int) -> QRectF | None:
        """The underline of a page; None when it isn't in the bar."""
        item = self._item_of(index)
        if item is None:
            return None
        r = self._tab_rects[self.items.index(item)]
        return QRectF(r.left() + self._pad, 48, r.width() - 2 * self._pad, 3)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(alpha(TEXT, 0.22))
        p.drawRect(QRectF(self.width() / 2 - 28, 5, 56, 4))  # The grip of the shade

        p.setFont(text_font(20))
        self._layout_tabs(p.fontMetrics())
        p.save()
        p.setClipRect(0, 0, self.width() - CORNER, self.height())
        here = self._item_of(self._current)
        for item, r in zip(self.items, self._tab_rects, strict=True):
            if item == BACK:
                p.save()
                paint_sign(p, 'left', QPointF(r.right() - self._pad - BACK_WIDE / 2, r.center().y()), 24, QColor(LIGHT))
                p.restore()
                continue
            trouble = item == GROUP and self._group_tone in STATE_WORDS
            p.setPen(QColor(TONES[self._group_tone]) if trouble else QColor(TEXT) if item == here else alpha(LIGHT, 0.78))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, self._name(item))
        line = self._line_of(self._current)
        if self._travel:
            here, there = self._line_of(self._travel[0]), self._line_of(self._travel[1])
            if here and there:
                t = self._travel[2]
                line = QRectF(here.left() + (there.left() - here.left()) * t, 48,
                              here.width() + (there.width() - here.width()) * t, 3)
        if line:
            p.fillRect(line, alpha(TEXT, 0.25))
            if not self._travel:
                p.fillRect(QRectF(line.left(), line.top(), line.width() * self._progress, 3), QColor(MINT))

        p.restore()
        self._paint_corner(p)

    def _paint_corner(self, p):
        """The time, then the state: a word only when something is wrong, a red count for unread alerts."""
        left_edge = min(self.width() - CORNER, self._tab_rects[-1].right() if self._tab_rects else SIDE) + 8
        x = right = float(self.width() - SIDE)
        tone = QColor(TONES.get(self._status_tone, LIGHT))
        middle = Qt.AlignmentFlag.AlignVCenter
        p.setFont(text_font(20))
        word = STATE_WORDS.get(self._status_tone)
        clock = self._clock.rpartition(" ")[2] if self._show_clock else ""
        room = right - left_edge - (PILL_LEAST + 12 if self._playing else 0) - (80 if clock else 0) - 40
        if word and p.fontMetrics().horizontalAdvance(word) < room:
            w = p.fontMetrics().horizontalAdvance(word)
            p.setPen(tone)
            p.drawText(QRectF(x - w, 0, w + 2, self.height()), middle, word)
            x -= w + 12
        p.setPen(Qt.PenStyle.NoPen)
        if self._unread:
            p.setBrush(QColor(FAULT))
            p.drawEllipse(QRectF(x - 26, self.height() / 2 - 13, 26, 26))
            p.setPen(QColor(INK))
            p.setFont(text_font(17, QFont.Weight.Bold))
            p.drawText(QRectF(x - 26, self.height() / 2 - 13, 26, 26), Qt.AlignmentFlag.AlignCenter,
                       str(min(self._unread, 9)))
            x -= 26 + 14
        else:
            p.setBrush(tone)
            p.drawEllipse(QRectF(x - 10, self.height() / 2 - 5, 10, 10))
            x -= 10 + 16
        if clock:
            p.setFont(text_font(22, QFont.Weight.DemiBold))
            w = p.fontMetrics().horizontalAdvance(clock)
            p.setPen(QColor(TEXT))
            p.drawText(QRectF(x - w, 0, w + 2, self.height()), middle, clock)
            x -= w + 14
        self._corner = QRectF(x, 0, self.width() - x, self.height())
        self._paint_pill(p, left_edge, x)

    def _paint_pill(self, p, left: float, right: float):
        """What plays in the house, in the room between the names and the time."""
        self._pill = QRectF()
        if not self._playing or right - left < PILL_LEAST:
            return
        p.setFont(text_font(18))
        wanted = p.fontMetrics().horizontalAdvance(self._playing) + 62
        width = min(wanted, PILL_MOST, right - left)
        if width < 110:
            width = PILL_LEAST
        self._pill = QRectF(right - width, 0, width, self.height())   # As high as the bar, to hit it easily
        body = QRectF(right - width, 12, width, 40)
        plate(p, body, alpha(MINT, 0.10), alpha(MINT, 0.38))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(MINT))
        for i, h in enumerate((10, 18, 13)):
            p.drawRoundedRect(QRectF(body.left() + 21 + i * 7, 32 - h / 2, 4, h), 2, 2)
        if width > PILL_LEAST:
            room = width - 62
            p.setPen(QColor(TEXT))
            p.drawText(QRectF(body.left() + 48, 12, room + 4, 40), Qt.AlignmentFlag.AlignVCenter,
                       p.fontMetrics().elidedText(self._playing, Qt.TextElideMode.ElideRight, int(room) + 2))
