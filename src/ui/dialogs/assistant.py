"""
What the dashboard says by itself: something it points out, the morning briefing, and what it remembers.
"""

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from pagebook import Refused
from theme import TOUCH
from ui.base import TouchDialog
from ui.board.controls import SignButton
from ui.board.draw import EmptyState
from ui.board.kit import Dot, Rule, WeatherIcon, code, lbl
from ui.board.wording import breakable
from ui.utils import clear_layout

from .parts import Readable

# What each kind of remark is called on the list of things nobody wants to hear about
KINDS = {'disk': "Disks filling up", 'memory': "Containers using more memory", 'restarts': "Containers that keep restarting",
         'updates': "Updates that wait", 'reboot': "A reboot that waits", 'certificate': "The phone app's certificate",
         'rain': "Rain around appointments", 'frost': "Frost at night", 'container': "Containers that stopped",
         'service': "Services that stopped", 'site': "Websites that are down", 'temp': "The processor running hot"}


def kind_name(key: str) -> str:
    """ "memory:postgres" in words."""
    kind, _, about = key.partition(":")
    name = KINDS.get(kind, kind.capitalize())
    return f"{name}: {about}" if about and not about.replace("-", "").isdigit() else name


class RemarkDialog(Readable, TouchDialog):
    """choose() gives 'do', 'show', 'ask', 'later' or 'never'; None when it was only read. What may be done is then in `does`."""

    def __init__(self, remark, can_ask: bool, parent=None, finder=None, at: float | None = None):
        """remark: a Remark of Attention; finder: who can find out why; at: for something from the past, when that was."""
        super().__init__(parent, 1080, title="Something went wrong" if remark.tone == 'fault' else "Worth a look", area="Assistant")
        self.subject = "this remark" if remark.private else remark.text
        self.tells_events, self.secret = remark.private, remark.secret
        self.does, self._remark, self._finder, self._at = remark.does, remark, finder, at
        self._can_find = bool(finder) and finder.can(remark.key)
        self.set_alert(remark.tone == 'fault')
        self._line(remark.text, "lead")
        if remark.why:
            self._line(remark.why, "text")
        self.result = self._line("", "text", "paper")
        self.body_layout.addSpacing(8)
        self.find = self.add_header_button("Find out why", self._find)
        ordered = remark.key.startswith('order:')
        for action, words, tone, there in (
            ('never', "Stop watching" if ordered else "Not again", None, at is None), ('later', "Not now", None, at is None), ('ask', "Ask about it", None, can_ask),
            ('show', "Show me", None if remark.does else 'signal', bool(remark.page) or ordered),
        ):
            if there:
                self.add_footer_button(words, lambda _on=False, a=action: self.pick(a), tone)
        self.help = self.add_footer_button(remark.label, lambda _on=False: self.pick('do'), 'signal')
        self._show_found()
        if finder:
            finder.changed.connect(self._changed)

    def _line(self, text: str, role: str, tone: str | None = None):
        line = lbl(breakable(text), role, tone)
        line.setTextFormat(Qt.TextFormat.PlainText)
        line.setWordWrap(True)
        self.body_layout.addWidget(line)
        return line

    def _found(self):
        return self._finder.state(self._remark.key, self._at) if self._can_find else None

    def _find(self):
        found = self._found()
        if found and found.cause:
            LookedAtDialog(found.sent, self.parent()).exec()
        else:
            self._finder.look(self._remark.key, self._at)

    def _changed(self, key: str):
        if key == self._remark.key:
            self._show_found()
            self.refit()

    def _show_found(self):
        found, remark = self._found(), self._remark
        words = "" if not found else "Looking into it…" if found.busy else "I couldn't find out why." if not found.cause \
            else f"{'Likely' if found.sure else 'Not clear'}: {found.cause}"
        self.result.setText(breakable(words))
        self.result.setVisible(bool(words))
        self.find.setText("What I looked at" if found and found.cause else "Find out why")
        self.find.setVisible(self._can_find and not (found and found.busy))
        helps = bool(found and found.does)
        self.does = found.does if helps else remark.does
        self.help.setText(found.label if helps else remark.label)
        self.help.setVisible(bool(self.does))


class LookedAtDialog(TouchDialog):
    """Exactly what the agent got when it looked for a cause."""

    def __init__(self, sent: str, parent=None):
        super().__init__(parent, *self.FULL, title="What I looked at", area="Assistant")
        self.body_layout.addWidget(lbl("This is everything I sent to the AI agent.", "note"))
        self.text = code(sent)
        self.text.setTextFormat(Qt.TextFormat.PlainText)
        self.text.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.body_layout.addWidget(self.text)
        self.body_layout.addStretch()


class BriefingDialog(Readable, TouchDialog):
    """Today at the left, the weather and the night at the right. The agent's sentences go on top once they are there."""

    tells_events = True         # Not for every agent; see DashboardApp.looking_at

    def __init__(self, brief: dict, said: str = "", parent=None):
        """brief: from briefing.make()."""
        super().__init__(parent, self.WIDEST, title=brief['day'], area=brief['hello'])
        self.subject = "the morning briefing"
        self.secret = bool(brief['secret'])
        self.said = lbl(said, "lead")
        self.said.setWordWrap(True)
        self.said.setVisible(bool(said))
        self.body_layout.setSpacing(26)
        self.body_layout.addWidget(self.said)
        across = QHBoxLayout()
        across.setSpacing(56)
        across.addLayout(self._today(brief), 11)
        across.addLayout(self._around(brief), 9)
        self.body_layout.addLayout(across)
        self.body_layout.addStretch()

    def say(self, text: str):
        """The agent's sentences came in."""
        self.said.setText(text)
        self.said.setVisible(bool(text))
        self.refit()

    @staticmethod
    def _head(col, text: str):
        col.addWidget(lbl(text, "section", "live"))
        col.addWidget(Rule())
        col.addSpacing(4)

    def _today(self, brief) -> QVBoxLayout:
        col = QVBoxLayout()
        col.setSpacing(12)
        self._head(col, "Today")
        for item in brief['agenda']:
            row = QHBoxLayout()
            row.setSpacing(18)
            when = lbl(item['time'], "text", "live" if not item['event'] else None)
            when.setFixedWidth(116)
            row.addWidget(when, 0, Qt.AlignmentFlag.AlignTop)
            row.addWidget(lbl(item['text'] + (f"   {item['place']}" if item['place'] else ""), "text", "paper", elided=True), 1)
            col.addLayout(row)
        if brief['more']:
            col.addWidget(lbl(f"and {brief['more']} more", "note"))
        if not brief['agenda']:
            col.addWidget(lbl("Nothing planned" if brief['calendars'] else "No reminders for today", "text"))
        col.addStretch()
        return col

    def _around(self, brief) -> QVBoxLayout:
        col = QVBoxLayout()
        col.setSpacing(12)
        weather = brief['weather']
        if weather:
            self._head(col, "Outside")
            row = QHBoxLayout()
            row.setSpacing(18)
            icon = WeatherIcon(72)
            icon.set_icon(weather['icon'])
            row.addWidget(icon)
            row.addWidget(lbl(weather['temp'], "hero"))
            words = QVBoxLayout()
            words.setSpacing(0)
            words.addWidget(lbl(", ".join(w for w in (weather['text'], weather['range']) if w), "text", "paper", elided=True))
            words.addWidget(lbl(weather['rain'], "note", elided=True))
            row.addLayout(words, 1)
            col.addLayout(row)
            col.addSpacing(18)
        self._head(col, "While you slept" if brief['night'] or not brief['server'] else "The server")
        for text in brief['night']:
            col.addWidget(lbl(text, "text", elided=True))
        for text in brief['server'][:2]:
            col.addLayout(self._dotted('fault', text))
            self._cause(col, brief, text)
        if not brief['night'] and not brief['server'] and not brief['orders']:
            col.addLayout(self._dotted('rise', "Nothing happened"))
        for text in brief['orders'][:2]:
            col.addLayout(self._dotted('warn', text))
            self._cause(col, brief, text)
        if len(brief['orders']) > 2:
            col.addWidget(lbl(f"and {len(brief['orders']) - 2} more that you asked me to watch", "note", elided=True))
        for text in [*brief['remarks'][:2], *([brief['updates']] if brief['updates'] else [])]:
            col.addLayout(self._dotted('live', text))
            self._cause(col, brief, text)
        col.addStretch()
        return col

    @staticmethod
    def _cause(col, brief: dict, text: str):
        """What an agent found out about it, on one line."""
        if brief['causes'].get(text):
            line = lbl(brief['causes'][text], "note", elided=True)
            line.setContentsMargins(26, 0, 0, 0)
            col.addWidget(line)

    @staticmethod
    def _dotted(tone: str, text: str) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(14)
        dot = Dot(12)
        dot.set_tone(tone)
        row.addWidget(dot)
        row.addWidget(lbl(text, "text", elided=True), 1)
        return row


class MemoryDialog(TouchDialog):
    """What the assistant remembers, and what it no longer points out."""

    changed = pyqtSignal()
    orders_wanted = pyqtSignal()        # The list of standing orders
    LEAST = 360

    def __init__(self, memory, attention, parent=None):
        super().__init__(parent, self.WIDEST, title="What I remember", area="Assistant")
        self._memory, self._attention = memory, attention
        self.orders = self.add_header_button("What I watch", self.orders_wanted.emit)
        across = QHBoxLayout()
        across.setSpacing(48)
        self._columns = []
        for title in ("You told me", "No longer pointed out"):
            col = QVBoxLayout()
            col.setSpacing(6)
            col.addWidget(lbl(title, "section", "live"))
            col.addWidget(Rule())
            box = QWidget()
            rows = QVBoxLayout(box)
            rows.setContentsMargins(0, 0, 0, 0)
            rows.setSpacing(4)
            self._columns.append(rows)
            col.addWidget(box)
            col.addStretch()
            across.addLayout(col, 1)
        self.body_layout.addLayout(across)
        self.empty = EmptyState("Nothing yet", "Say it to the assistant: “Remember that the backup container is off during the day.”")
        self.body_layout.addWidget(self.empty)
        self.body_layout.addStretch()
        self.fill()

    def fill(self):
        """Both lists anew."""
        lines, muted = self._memory.all(), self._attention.muted
        for rows, items in zip(self._columns, ([(t, lambda n=i: self._memory.forget(n)) for i, t in enumerate(lines, 1)],
                                               [(kind_name(k), lambda key=k: self._attention.mute(key, False)) for k in muted]),
                               strict=True):
            clear_layout(rows)
            for text, away in items:
                rows.addWidget(self._row(text, away))
            if not items:
                rows.addWidget(lbl("Nothing", "text"))
        self.empty.setVisible(not lines and not muted)
        self.refit()

    def _row(self, text: str, away) -> QWidget:
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(12)
        words = lbl(text, "text", "paper")
        words.setWordWrap(True)
        h.addWidget(words, 1)
        gone = SignButton('close', f"Forget {text}", TOUCH)

        def drop():
            try:
                away()
            except Refused as e:
                self.host.alert_overlay.say(str(e), alarm=True)
            self.changed.emit()
            self.fill()
        gone.clicked.connect(drop)
        h.addWidget(gone)
        return row


class SharedDialog(Readable, TouchDialog):
    """A piece of text from a phone. choose() gives 'note' when it should be kept."""

    def __init__(self, title: str, text: str, parent=None):
        super().__init__(parent, 960, title=title or "From your phone", area="Shared")
        self.subject = "this text"
        words = lbl(text, "lead" if len(text) < 160 else "text", "paper")
        words.setWordWrap(True)
        self.body_layout.addWidget(words)
        self.add_header_button("Keep as note", lambda: self.pick('note'), 'signal')
