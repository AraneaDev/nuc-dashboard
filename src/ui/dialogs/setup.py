"""
The first start: one question at a time, and every one can be skipped. What someone chooses counts at once.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from PyQt6 import sip
from PyQt6.QtCore import QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QPainter
from PyQt6.QtWidgets import QGridLayout, QHBoxLayout, QVBoxLayout, QWidget

from theme import TEXT
from ui.base import TouchDialog
from ui.board.draw import Switch, alpha, plate
from ui.board.kit import Dot, button, chip, lbl
from ui.lock import PinDialog
from ui.utils import clear_layout

from .parts import CodeToScan, Readable

GESTURES = (
    ('swipe', "Swipe", "To another page"),
    ('pull', "Pull down from the top", "For volume, dark and settings"),
    ('tap', "Tap", "A figure or a list for the details"),
    ('two', "Tap with two fingers", "Opens the assistant"),
)
DONE_WORDS = {'swipe': "That was a swipe", 'pull': "That was a pull", 'tap': "That was a tap", 'two': "Those were two fingers"}
SLIP, FAR = 20, 70          # A finger that stays within the first taps; one that goes further than the second swipes or pulls
AWAY = 3000                 # A release out there was made up, by something else that took the touch
MOST = 8                    # Containers on the sheet
PAGES = {
    'calendar': "Your appointments", 'news': "World, tech and AI", 'remote': "Music, radio and the TV", 'markets': "Coins and the euro",
    'ai': "What is left of your AI agents", 'system': "Processor, memory, disks", 'containers': "What Docker runs",
    'network': "Traffic and addresses", 'logs': "What the system writes down", 'controls': "Updates, restarts and power",
}


@dataclass
class Offers:
    """What the steps ask about and change. The window fills it in."""

    config: Any
    book: Any                               # PageBook
    pairing: Any
    pin: Any
    checks: Callable[[], list]              # checkup()
    containers: Callable[[], list[dict]]
    choose_place: Callable[[], str]         # Asks and keeps it; gives the name, or nothing
    address: Callable[[], str]              # Of this machine, for phones
    phones_ready: Callable[[], bool]        # Whether there is a certificate
    make_certificate: Callable[[Callable[[bool], None]], None]      # Says afterwards whether it worked; while one is made it waits along
    bring_back: Callable[[], None] = lambda: None                   # Opens the sheet with backups
    allow: Callable[[], None] = lambda: None                        # Opens the sheet with what it may do as root
    making: Callable[[], bool] = lambda: False                      # Whether one is being made
    picked: list | None = None              # Containers chosen on this sheet, in order
    rest: list = field(default_factory=list)        # The others that had a place already


def _wrapped(text: str, role: str = "meta", tone: str | None = None):
    label = lbl(text, role, tone)
    label.setWordWrap(True)
    return label


class GestureField(QWidget):
    """Somewhere to try a finger without anything happening."""

    owns_drag = True
    tried = pyqtSignal(str)         # One of GESTURES

    def __init__(self):
        super().__init__()
        self.setMinimumSize(360, 240)
        self.setAccessibleName("A field to try the gestures on")
        self._start = None
        self.words = lbl("Try them here", "title")
        self.words.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.words.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        QVBoxLayout(self).addWidget(self.words)

    def show_tried(self, what: str):
        """Say what the finger did."""
        self.words.setText(DONE_WORDS[what])

    def mousePressEvent(self, event):
        self._start = event.position()

    def mouseReleaseEvent(self, event):
        if self._start is None:
            return
        way, self._start = event.position() - self._start, None
        x, y = way.x(), way.y()
        if max(abs(x), abs(y)) > AWAY:
            return
        if max(abs(x), abs(y)) <= SLIP:
            self.tried.emit('tap')
        elif abs(x) > max(FAR, abs(y)):
            self.tried.emit('swipe')
        elif y > max(FAR, abs(x)):
            self.tried.emit('pull')

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        plate(p, QRectF(self.rect()), alpha(TEXT, 0.04), alpha(TEXT, 0.20), cut=22)


class Step(QWidget):
    """One question. `chosen` says whether there is an answer already."""

    TITLE, ABOUT = "", ""
    changed = pyqtSignal()          # The config has something new
    answered = pyqtSignal()         # `chosen` may have changed

    def __init__(self, offers: Offers):
        super().__init__()
        self.offers = offers
        self.rows = QVBoxLayout(self)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(6)
        self.rows.addWidget(lbl(self.TITLE, "lead"))
        if self.ABOUT:
            self.rows.addWidget(_wrapped(self.ABOUT, "note"))
        self.rows.addSpacing(16)

    @property
    def chosen(self) -> bool:
        """Whether the button may say Next in place of Skip."""
        return True

    def refresh(self):
        """Something outside may have changed: a phone that paired, containers that Docker found."""

    def _keep(self, *path: str, value):
        self.offers.config.set_nested(*path, value=value)
        self.changed.emit()
        self.answered.emit()


class GestureStep(Step):
    """Getting around."""

    TITLE = "Everything works with a finger"

    def __init__(self, offers: Offers):
        super().__init__(offers)
        self.tried, self._dots = set(), {}
        across = QHBoxLayout()
        across.setSpacing(48)
        words = QGridLayout()
        words.setHorizontalSpacing(18)
        words.setVerticalSpacing(18)
        words.setColumnStretch(1, 1)
        for i, (key, name, does) in enumerate(GESTURES):
            dot = self._dots[key] = Dot(14)
            words.addWidget(dot, i, 0, Qt.AlignmentFlag.AlignVCenter)
            pair = QVBoxLayout()
            pair.setSpacing(0)
            pair.addWidget(lbl(name, "title"))
            pair.addWidget(lbl(does, "note"))
            words.addLayout(pair, i, 1)
        words.setRowStretch(len(GESTURES), 1)
        across.addLayout(words, 1)
        self.field = GestureField()
        self.field.tried.connect(self.try_out)
        across.addWidget(self.field, 1)
        self.rows.addLayout(across, 1)

    @property
    def chosen(self) -> bool:
        return bool(self.tried)

    def try_out(self, what: str):
        """This one worked."""
        self.tried.add(what)
        self._dots[what].set_tone('live')
        self.field.show_tried(what)
        self.answered.emit()


class PlaceStep(Step):
    """Where the weather is for."""

    TITLE = "Where is this screen?"
    ABOUT = "For the weather on Home. Only Open-Meteo hears which place it is, to give you the forecast."

    def __init__(self, offers: Offers):
        super().__init__(offers)
        self.state = lbl("", "title", elided=True)
        self.rows.addWidget(self.state)
        self.rows.addSpacing(10)
        self.choose = button("Choose a place", 'signal')
        self.choose.setMinimumWidth(320)
        self.choose.clicked.connect(self._choose)
        self.rows.addWidget(self.choose, 0, Qt.AlignmentFlag.AlignLeft)
        self.rows.addSpacing(34)
        self.rows.addWidget(lbl("How do you read the weather?", "title"))
        self.rows.addSpacing(10)
        row = QHBoxLayout()
        row.setSpacing(14)
        self.units = {}
        for key, words in (('metric', "Celsius and km/h"), ('imperial', "Fahrenheit and mph")):
            c = self.units[key] = chip(words)
            c.setMinimumWidth(320)
            c.clicked.connect(lambda _=False, k=key: self._measure(k))
            row.addWidget(c)
        row.addStretch()
        self.rows.addLayout(row)
        self.rows.addStretch()
        self._show()

    @property
    def chosen(self) -> bool:
        return bool(self.offers.config.get_nested('location', 'name'))

    def _show(self):
        name = self.offers.config.get_nested('location', 'name')
        self.state.setText(f"The weather is for {name}" if name else "No place yet, so there is no weather")
        self.choose.setText("Choose another place" if name else "Choose a place")
        self.choose.tone = None if name else 'signal'        # One bright button at a time
        self.choose.update()
        imperial = self.offers.config.get_nested('location', 'units') == 'imperial'
        for key, c in self.units.items():
            c.setChecked((key == 'imperial') == imperial)

    def _choose(self):
        if self.offers.choose_place():
            self.changed.emit()
        self._show()
        self.answered.emit()

    def _measure(self, key: str):
        self._keep('location', 'units', value=key)
        self._show()


class ServerStep(Step):
    """Which containers come first, and what this machine misses."""

    TITLE = "What matters on this server?"

    def __init__(self, offers: Offers):
        super().__init__(offers)
        self.chips, self._shown = {}, None
        across = QHBoxLayout()
        across.setSpacing(48)
        left, self._grid, self._right = QVBoxLayout(), QGridLayout(), QVBoxLayout()
        left.setSpacing(10)
        self.state = _wrapped("", "note")
        left.addWidget(self.state)
        self._grid.setSpacing(10)
        left.addLayout(self._grid)
        self.more = lbl("", "meta")
        left.addWidget(self.more)
        left.addStretch()
        across.addLayout(left, 13)
        self._right.setSpacing(2)
        across.addLayout(self._right, 10)
        self.rows.addLayout(across, 1)
        self.refresh()

    def _kept(self) -> list[str]:
        kept = self.offers.config.get_nested('ui', 'containers')
        return [n for n in kept if isinstance(n, str)] if isinstance(kept, list) else []

    def _first(self, names: list[str]) -> list[str]:
        """The ones that were chosen. An order with all of them in it was made by hand on their page: then none stands out."""
        if self.offers.picked is None and names:
            kept = self._kept()
            by_hand = set(names) <= set(kept)
            self.offers.picked = [] if by_hand else [n for n in kept if n in names]
            self.offers.rest = [n for n in kept if n not in self.offers.picked]
        return self.offers.picked or []

    def refresh(self):
        """The list, when it is another one than before."""
        names = [c['name'] for c in sorted(self.offers.containers(), key=lambda c: (c.get('status') != 'running', c.get('name', ''))) if c.get('name')]
        checks = self.offers.checks()
        if (names, checks) != self._shown:
            self._shown = names, checks
            self._fill(names, {c.key: c for c in checks})

    def _fill(self, names: list[str], checks: dict):
        clear_layout(self._grid)
        self.chips = {}
        first = self._first(names)
        names = [n for n in first if n in names] + [n for n in names if n not in first]
        for i, name in enumerate(names[:MOST]):
            c = self.chips[name] = chip(name)
            c.setMinimumWidth(10)           # A long name gives in, the sheet doesn't grow
            c.setChecked(name in first)
            c.clicked.connect(lambda _=False, n=name: self._pick(n))
            self._grid.addWidget(c, i // 2, i % 2)
        for column in (0, 1):
            self._grid.setColumnStretch(column, 1)
        docker = checks.get('docker')
        self.state.setText("Tap the containers you care about most, the first one first. They come on top of their page." if names
                           else "Docker runs no containers yet." if docker and docker.there
                           else f"There are no containers to show. {docker.words if docker else ''}")
        over = len(names) - MOST
        self.more.setText(f"And {over} more. Hold one on its page to move it." if over > 0 else "")
        self.more.setVisible(over > 0)
        clear_layout(self._right)
        missing = [c for key, c in checks.items() if key not in ('docker', 'phone') and not c.there]
        self._right.addWidget(lbl("You can add this later" if missing else "Nothing else is missing", "title"))
        self._right.addSpacing(8)
        for check in missing:
            self._right.addWidget(lbl(check.name, "text", "paper"))
            self._right.addWidget(_wrapped(check.words))
            self._right.addSpacing(10)
        self.allow = None
        if any(c and not c.there for c in (docker, checks.get('sudo'))):
            self.allow = button("Choose what it may do")
            self.allow.clicked.connect(self._allow)
            self._right.addWidget(self.allow)
        self._right.addStretch()

    @property
    def chosen(self) -> bool:
        return not self.chips or any(c.isChecked() for c in self.chips.values())

    def _allow(self):
        self.offers.allow()
        if not sip.isdeleted(self):
            self.refresh()

    def _pick(self, name: str):
        picked = [n for n in self.offers.picked if n != name] + [name] * self.chips[name].isChecked()
        self.offers.picked = picked
        self._keep('ui', 'containers', value=picked + [n for n in self.offers.rest if n not in picked])


class PagesStep(Step):
    """Which pages turn by."""

    TITLE = "What do you want to see?"
    ABOUT = "What you turn off leaves the bar. You can bring it back with Arrange, in the shade."

    def __init__(self, offers: Offers):
        super().__init__(offers)
        self.switches = {}
        grid = QGridLayout()
        grid.setHorizontalSpacing(56)
        grid.setVerticalSpacing(0)
        book = offers.book
        for i, (page, about) in enumerate(PAGES.items()):
            row = QHBoxLayout()
            row.setSpacing(12)
            words = QVBoxLayout()
            words.setSpacing(0)
            words.addStretch()
            words.addWidget(lbl(book.name(page), "text", "paper"))
            words.addWidget(lbl("The main page" if page == book.main else about, "meta"))
            words.addStretch()
            row.addLayout(words, 1)
            switch = self.switches[page] = Switch(book.name(page))
            switch.setChecked(page not in book.hidden)
            switch.setEnabled(page != book.main)
            switch.clicked.connect(lambda on, p=page: self._turn(p, on))
            row.addWidget(switch)
            grid.addLayout(row, i % 5, i // 5)
        for column in (0, 1):
            grid.setColumnStretch(column, 1)
        self.rows.addLayout(grid)
        self.rows.addStretch()

    def _turn(self, page: str, on: bool):
        self.offers.book.set_hidden(page, not on)
        self.changed.emit()


class PhoneStep(Step):
    """The phone as a remote control."""

    TITLE = "Use your phone as the remote"

    def __init__(self, offers: Offers):
        super().__init__(offers)
        self._shown, self._busy, self._failed = None, offers.making(), False
        self.make = None
        self._body = QHBoxLayout()
        self._body.setSpacing(48)
        self.rows.addLayout(self._body, 1)
        self.refresh()
        if self._busy:
            offers.make_certificate(self._made)

    @property
    def chosen(self) -> bool:
        return bool(self.offers.pairing.devices())

    def refresh(self):
        """A phone that paired shows at once."""
        now = (self.offers.phones_ready(), self.offers.address(), tuple(d['name'] for d in self.offers.pairing.devices()), self._busy, self._failed)
        if now != self._shown:
            self._shown = now
            self._fill(*now)
            self.answered.emit()

    def _fill(self, ready: bool, address: str, phones: tuple, busy: bool, failed: bool):
        clear_layout(self._body)
        self.make = None
        side = QWidget()        # One thing to take away again
        words = QVBoxLayout(side)
        words.setContentsMargins(0, 0, 0, 0)
        words.setSpacing(10)
        if ready and address:
            self._body.addWidget(CodeToScan(f"https://{address}:8081", 330), 0, Qt.AlignmentFlag.AlignTop)
            for line in ("1.  Scan this, or open the address below.", "2.  The phone warns about the certificate. It is your own, so go on.",
                         "3.  Tap “Show the code”. The code comes on this screen."):
                words.addWidget(_wrapped(line, "text"))
            words.addSpacing(6)
            words.addWidget(lbl(f"https://{address}:8081", "mono"))
            words.addSpacing(10)
            paired = " and ".join(filter(None, [", ".join(f"“{n}”" for n in phones[:2]), f"{len(phones) - 2} more" if len(phones) > 2 else ""]))
            words.addWidget(_wrapped(f"Paired: {paired}", "title", 'live') if phones else lbl("No phone is paired yet", "title"))
        elif not address:
            words.addWidget(_wrapped("This machine has no network now. Once it has, this shows how to connect a phone.", "text"))
        else:
            words.addWidget(_wrapped("The phone app needs a certificate of its own, so nobody in your network can read along. This makes one, "
                                     "on this machine.", "text"))
            words.addSpacing(10)
            self.make = button("Making it…" if busy else "Make the certificate", 'signal')
            self.make.setMinimumWidth(340)
            self.make.setEnabled(not busy)
            self.make.clicked.connect(self._make)
            words.addWidget(self.make, 0, Qt.AlignmentFlag.AlignLeft)
            if failed:
                words.addWidget(_wrapped("That didn't work. The dashboard's log says why.", "note", 'warn'))
        words.addStretch()
        self._body.addWidget(side, 1)

    def _make(self):
        self._busy, self._failed = True, False
        self.refresh()
        self.offers.make_certificate(self._made)

    def _made(self, worked: bool):
        if sip.isdeleted(self):         # Someone went on meanwhile
            return
        self._busy, self._failed = False, not worked
        self.refresh()


class PinStep(Step):
    """A PIN, for a screen that others can reach."""

    TITLE = "Can others reach this screen?"
    ABOUT = "With a PIN, rebooting, shutting down and the lock screen ask for it. Everything else stays open."

    def __init__(self, offers: Offers):
        super().__init__(offers)
        self.state = lbl("", "title")
        self.rows.addWidget(self.state)
        self.rows.addSpacing(10)
        self.set = button("Set a PIN")
        self.set.setMinimumWidth(320)
        self.set.clicked.connect(self._set)
        self.rows.addWidget(self.set, 0, Qt.AlignmentFlag.AlignLeft)
        self.rows.addSpacing(34)
        self.rows.addWidget(_wrapped("That's all. Settings has the rest: pull down from the top. Its “Set up again” brings you back here.", "text"))
        self.rows.addStretch()
        self._show()

    def _show(self):
        there = self.offers.pin.is_set
        self.state.setText("A PIN is set. Change it in Settings, Lock." if there else "No PIN is set")
        self.set.setVisible(not there)

    def _set(self):
        PinDialog(self.offers.pin, self.window(), new=True).exec()
        self._show()
        self.answered.emit()


STEPS = (GestureStep, PlaceStep, ServerStep, PagesStep, PhoneStep, PinStep)


class SetupDialog(Readable, TouchDialog):
    """The steps, with Back and Next. Closing it halfway keeps where it was, in `ui.setup`."""

    changed = pyqtSignal()          # Something to save and to show
    moved = pyqtSignal()            # Another step: only to save
    subject = "Setting up"

    def __init__(self, offers: Offers, parent=None, at: int = 0):
        super().__init__(parent, 1200, self.TALLEST, title="Set up", area="Dashboard")
        self._offers = offers
        self.all_done, self._mine = False, False
        self.step = None
        self.close_button.clicked.disconnect()
        self.close_button.clicked.connect(lambda: self.reject())
        self.count = self.add_header_widget(lbl("", "meta"))
        self.old = self.add_header_button("I have a backup", offers.bring_back)
        self.back = self.add_footer_button("Back", lambda: self.go(self.at - 1))
        self.next = self.add_footer_button("", self._go_on, 'signal')
        self.go(at)

    def go(self, at: int):
        """Show a step, as things are now."""
        self.at = max(0, min(at, len(STEPS) - 1))
        if self.step:
            self.body_layout.removeWidget(self.step)
            self.step.hide()
            self.step.deleteLater()
        self.step = STEPS[self.at](self._offers)
        self.step.changed.connect(self._tell)
        self.step.answered.connect(self._label)
        self.body_layout.addWidget(self.step, 1)
        self.count.setText(f"{self.at + 1} of {len(STEPS)}")
        self.back.setEnabled(self.at > 0)
        self.old.setVisible(self.at == 0)
        self._offers.config.set_nested('ui', 'setup', value=self.at)
        self.moved.emit()
        self._label()

    def _label(self):
        last = self.at == len(STEPS) - 1
        self.next.setText("Done" if last else "Next" if self.step.chosen else "Skip")

    def _go_on(self):
        if self.at < len(STEPS) - 1:
            self.go(self.at + 1)
        else:
            self.all_done = True
            self.accept()

    def _tell(self):
        self._mine = True
        self.changed.emit()
        self._mine = False

    def follow(self):
        """Something else changed the settings, such as the assistant beside it."""
        if not self._mine and not isinstance(self.step, GestureStep):
            self._offers.picked = None
            self.go(self.at)

    def dismiss(self):
        """A pull or a touch beside it doesn't close this one: those are what people try out here."""
        self._settle_back()
        if isinstance(self.step, GestureStep):
            self.step.try_out('pull')

    def leave(self):
        """Closed on purpose, by a phone."""
        self.reject()

    def refresh(self, *_):
        """New figures came in."""
        self.step.refresh()

    def two_fingers(self) -> bool:
        """A tap with two fingers. True when it was only to try it."""
        if not isinstance(self.step, GestureStep):
            return False
        self.step.try_out('two')
        return True
