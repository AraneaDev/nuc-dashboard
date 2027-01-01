"""
The keyboard on the screen: letters, signs, and a number pad for numbers.

It opens on a tap in a text field and types by sending ordinary key events. A sheet
above it moves up until the cursor is in view.
"""

from PyQt6 import sip
from PyQt6.QtCore import QEasingCurve, QEvent, QPoint, QPropertyAnimation, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QKeyEvent, QPainter
from PyQt6.QtWidgets import QAbstractSpinBox, QApplication, QLineEdit, QTextEdit, QWidget

from theme import BG_DEEP, FONT, MINT, TEXT
from ui.board.draw import alpha, edge_gradient, plate
from ui.layers import KEYS, open_slabs, restack

ROW, GAP, PAD = 70, 8, 10
ROWS = 4
HEIGHT = ROWS * ROW + (ROWS - 1) * GAP + 2 * PAD

# Keys with a name instead of a character, and their width in ordinary keys
WIDE = {'shift': 1.5, 'erase': 1.5, 'signs': 1.5, 'letters': 1.5, 'more': 1.5, 'space': 4.0, 'enter': 1.5, 'done': 1.6}
NAMES = {'shift': "⇧", 'erase': "⌫", 'signs': "123", 'letters': "abc", 'more': "[ $", 'space': "", 'enter': "↵", 'done': "Done",
         'left': "‹", 'right': "›"}
LETTERS = [list("qwertyuiop"), list("asdfghjkl"), ['shift', *"zxcvbnm", 'erase'],
           ['signs', '/', 'left', 'space', 'right', '.', 'enter', 'done']]
SIGNS = [list("1234567890"), list("-_/:;()&@\""), ['=', '+', '?', '!', '%', '#', "'", ',', '*', '~', 'erase'],
         ['letters', 'more', 'left', 'space', 'right', '.', 'enter', 'done']]
MORE = [list("1234567890"), list("[]{}<>^|\\`"), ['$', '€', '£', '§', '°', '•', '´', '¨', '…', '±', 'erase'],
        ['letters', 'signs', 'left', 'space', 'right', '.', 'enter', 'done']]
NUMBERS = [['1', '2', '3', 'erase'], ['4', '5', '6', 'left'], ['7', '8', '9', 'right'], ['-', '0', '.', 'done']]
SPECIAL = {'erase': Qt.Key.Key_Backspace, 'enter': Qt.Key.Key_Return, 'left': Qt.Key.Key_Left, 'right': Qt.Key.Key_Right}
REPEATS = ('erase', 'left', 'right')


class Keyboard(QWidget):
    """Slides in under the field it types in. `field` is None while it is closed."""

    layer = KEYS
    is_keyboard = True      # TouchRouter: a press here doesn't leave the text field
    owns_drag = True

    def __init__(self, host: QWidget):
        super().__init__(host)
        self.field = None
        self._layout = LETTERS
        self._shift = False
        self._pressed = None
        self._keys: list[tuple[QRectF, str]] = []
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._again = QTimer(self)
        self._again.timeout.connect(self._repeat)
        self._slide = QPropertyAnimation(self, b"pos", self)
        self._slide.setDuration(200)
        self._slide.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._slide.finished.connect(lambda: self.field is None and self.hide())
        self.hide()

    # -- opening and closing ---------------------------------------------------------
    def open_for(self, field):
        """field: a QLineEdit or QTextEdit. One in a spin box, or with the property `numbers`, gets the number pad."""
        host = self.parentWidget()
        came = self.field is None
        self.field = field
        spin = field.parentWidget() if isinstance(field.parentWidget(), QAbstractSpinBox) else None
        numbers = spin is not None or field.property("numbers")
        self._layout, self._shift = (NUMBERS if numbers else LETTERS), False
        self.setGeometry(0, self.y() if self.isVisible() else host.height(), host.width(), HEIGHT)
        self._lay_out()
        field.setFocus()
        if spin and came:
            spin.selectAll()
        self.show()
        restack(host)
        self._go(host.height() - HEIGHT)
        self._make_room()
        self.update()

    def close_keys(self):
        """Put it away; the sheet above it goes back to its place."""
        if self.field is None:
            return
        field, self.field = self.field, None
        self._again.stop()
        self._pressed = None
        if not sip.isdeleted(field):
            field.clearFocus()
        for slab in open_slabs(self.parentWidget()):
            slab.end_room()
        self._go(self.parentWidget().height())

    def _go(self, y: int):
        self._slide.stop()
        self._slide.setEndValue(QPoint(0, y))
        self._slide.start()

    def _make_room(self):
        """Have the sheet with the field move up until the cursor is in view."""
        field, host = self.field, self.parentWidget()
        slab = next((s for s in open_slabs(host) if s.isAncestorOf(field)), None)
        if not slab:
            return
        if slab.moving:      # Its fields are out of the way until it lies still
            QTimer.singleShot(60, lambda: self.field is field and not sip.isdeleted(field) and self._make_room())
            return
        if isinstance(field, QTextEdit):
            spot = field.cursorRect()
            top = field.viewport().mapTo(host, spot.topLeft()).y() - 40
            bottom = top + 80 + spot.height()
        else:
            top = field.mapTo(host, QPoint(0, 0)).y() - 30   # With its caption
            bottom = top + 30 + field.height()
        slab.make_room(top, bottom, host.height() - HEIGHT)

    # -- keys -----------------------------------------------------------------------------
    def _lay_out(self):
        """Work out where every key goes, for painting and for touches."""
        self._keys = []
        numbers = self._layout is NUMBERS
        unit = 150.0 if numbers else (self.width() - 2 * PAD - 9 * GAP) / 10
        for r, row in enumerate(self._layout):
            widths = [unit * (1 if numbers else WIDE.get(k, 1)) for k in row]
            room = self.width() - 2 * PAD - GAP * (len(row) - 1)
            if sum(widths) > room:
                widths = [w * room / sum(widths) for w in widths]
            x = (self.width() - sum(widths) - GAP * (len(row) - 1)) / 2
            for key, w in zip(row, widths, strict=True):
                self._keys.append((QRectF(x, PAD + r * (ROW + GAP), w, ROW), key))
                x += w + GAP

    def _key_at(self, pos) -> str | None:
        """The key under the finger; the gaps belong to the nearest one."""
        best = min(self._keys, key=lambda k: max(k[0].left() - pos.x(), pos.x() - k[0].right(), 0)
                   + 3 * max(k[0].top() - pos.y(), pos.y() - k[0].bottom(), 0))
        return best[1] if best[0].adjusted(-60, -30, 60, 30).contains(pos) else None

    def mousePressEvent(self, event):
        self._press(self._key_at(event.position()))

    def mouseMoveEvent(self, event):
        if self._pressed is not None and not self._again.isActive():
            key = self._key_at(event.position())
            if key != self._pressed and key not in REPEATS:
                self._pressed = key
                self.update()

    def mouseReleaseEvent(self, event):
        key, self._pressed = self._pressed, None
        repeated = self._again.isActive()
        self._again.stop()
        self.update()
        if key and not repeated:
            self._type(key)

    def _press(self, key):
        self._pressed = key
        if key in REPEATS:
            self._type(key)
            self._again.start(420)
        self.update()

    def _repeat(self):
        self._again.setInterval(70)
        self._type(self._pressed)

    def _type(self, key: str):
        if self.field is None or sip.isdeleted(self.field):
            self.close_keys()
            return
        if key == 'done':
            self.close_keys()
        elif key == 'shift':
            self._shift = not self._shift
        elif key in ('signs', 'letters', 'more'):
            self._layout = {'signs': SIGNS, 'letters': LETTERS, 'more': MORE}[key]
            self._lay_out()
        elif key == 'enter' and isinstance(self.field, QLineEdit):
            field = self.field
            self.close_keys()
            if field.property("sends"):
                field.returnPressed.emit()
        else:
            text = "" if key in SPECIAL else " " if key == 'space' else key.upper() if self._shift else key
            code = SPECIAL.get(key, Qt.Key.Key_Any)
            if key == 'enter':
                text = "\r"
            for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
                QApplication.sendEvent(self.field, QKeyEvent(kind, code, Qt.KeyboardModifier.NoModifier, text))
            self._shift = False
            if isinstance(self.field, QTextEdit):
                self._make_room()
        self.update()

    # -- painting ---------------------------------------------------------------------------
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor(BG_DEEP))
        p.fillRect(0, 0, self.width(), 2, edge_gradient(0, self.width()))
        font = QFont(FONT)
        for area, key in self._keys:
            named = key in NAMES
            down = key == self._pressed
            lit = key == 'done' or (key == 'shift' and self._shift) or down
            soft = named and key != 'space'
            plate(p, area, QColor(MINT) if lit else alpha(TEXT, 0.03 if soft else 0.10),
                  QColor(MINT) if lit else alpha(MINT if soft else TEXT, 0.35 if soft else 0.16))
            font.setPixelSize(24 if named and len(NAMES[key]) > 1 else 30)
            font.setWeight(QFont.Weight.DemiBold if named else QFont.Weight.Medium)
            p.setFont(font)
            p.setPen(QColor("#06120e") if lit else QColor(TEXT))
            text = NAMES[key] if named else key.upper() if self._shift else key
            p.drawText(area, Qt.AlignmentFlag.AlignCenter, text)
