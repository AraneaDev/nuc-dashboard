"""
The chat with an agent, on the right half of the screen, so the page it changes stays in view.
"""

from PyQt6.QtCore import QRect, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QPainter
from PyQt6.QtWidgets import QButtonGroup, QFrame, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

from theme import MINT, TOUCH
from ui.base import SheetName
from ui.board.controls import SignButton
from ui.board.draw import EmptyState, Sheet, alpha, plate
from ui.board.kit import Dot, TouchScroll, button, chip, lbl
from ui.layers import SCREEN, SHADE, Slab
from ui.utils import clear_layout

WIDTH, EDGE = 660, 12
IDEAS = ("How is the server doing?", "What is in the news?", "Let News stay for 5 minutes")


class _Bubble(QFrame):
    """What the person said: on a plate, at the right."""

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        plate(p, QRectF(self.rect()), alpha(MINT, 0.14), alpha(MINT, 0.38))


def _words(text: str, role: str = "body", markdown: bool = False) -> QLabel:
    """A label that wraps. Only what an agent says is read as markdown."""
    label = lbl("", role)
    label.setWordWrap(True)
    label.setTextFormat(Qt.TextFormat.MarkdownText if markdown else Qt.TextFormat.PlainText)
    label.setText(text)
    return label


class _Entry(QWidget):
    """One message. It is built once; only its text grows. A new state asks for a new entry."""

    def __init__(self, message: dict, chat, read):
        """read(number): someone wants to hear it, or no more of it."""
        super().__init__()
        self.look = self.look_of(message)
        self.buttons = {}       # By their text
        self.sound = None       # The button that reads an answer aloud
        number, role = message['id'], message['role']
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)
        if role == 'you':
            bubble = _Bubble()
            inside = QVBoxLayout(bubble)
            inside.setContentsMargins(18, 12, 18, 12)
            self.label = _words(message['text'])
            if message['about']:
                inside.addWidget(lbl(f"About {message['about']}", "meta", elided=True))
            inside.addWidget(self.label)
            row.addSpacing(70)
            row.addWidget(bubble, 1)
        elif role == 'did':
            dot = Dot(10)
            dot.set_tone('rise')
            row.addWidget(dot, 0, Qt.AlignmentFlag.AlignVCenter)
            self.label = _words(message['text'], "meta")
            row.addWidget(self.label, 1)
            if message['undo']:
                self._button(row, "Undo", None, lambda: chat.undo(number))
        elif role == 'ask':
            col = QVBoxLayout()
            col.setSpacing(8)
            self.label = _words(message['text'], "section")
            col.addWidget(self.label)
            col.addWidget(_words(message['command'], "mono"))
            if message['state'] == 'open':
                choice = QHBoxLayout()
                choice.setSpacing(12)
                self._button(choice, "No", None, lambda: chat.answer(number, False), 1)
                self._button(choice, "Yes, do it", 'signal', lambda: chat.answer(number, True), 1)
                col.addLayout(choice)
            else:
                col.addWidget(lbl("You said yes" if message['state'] == 'yes' else "You said no", "meta"))
            row.addLayout(col, 1)
        else:
            self.label = _words(message['text'], "body" if role == 'agent' else "meta", role == 'agent')
            row.addWidget(self.label, 1)
            if message['read']:
                self.sound = SignButton('sound', "Read aloud", TOUCH)
                self.sound.clicked.connect(lambda: read(number))
                row.addWidget(self.sound, 0, Qt.AlignmentFlag.AlignTop)
        self.follow(message)

    @staticmethod
    def look_of(message: dict) -> tuple:
        """What decides how it is built. When this changes, the entry is made anew."""
        return message['role'], message['state'], message['undo'], bool(message['read'])

    def _button(self, layout, text, tone, act, stretch=0):
        b = self.buttons[text] = button(text, tone, TOUCH)
        b.clicked.connect(lambda: act())
        layout.addWidget(b, stretch)

    def follow(self, message: dict):
        """The text that grew, and whether it is being read."""
        if message['text'] != self.label.text():
            self.label.setText(message['text'])
        if self.sound:
            now = message['read'] == 'now'
            self.sound.set_sign('stop' if now else 'sound')
            self.sound.setAccessibleName("Stop reading" if now else "Read aloud")


class ChatPanel(Slab):
    """The conversation, the choice of agent, and a field to type in. It shows what `chat` holds and keeps nothing itself."""

    layer = SHADE
    called = "The assistant"  # On a phone
    keep = True
    dim = 0.35

    read_wanted = pyqtSignal(int)       # An answer to hear, or to stop, by its number

    def __init__(self, host, chat, looking_at=None):
        """looking_at: gives the name of what is on the screen and what it shows."""
        g = Sheet.GLOW
        super().__init__(host, Sheet(), QRect(SCREEN.width() - WIDTH - EDGE - g, EDGE - g, WIDTH + 2 * g,
                                              SCREEN.height() - 2 * EDGE + 2 * g))
        self._chat, self._looking_at = chat, looking_at or (lambda: None)
        self._entries: dict[int, _Entry] = {}
        frame = QVBoxLayout(self.panel)
        frame.setContentsMargins(g + 24, g + 12, g + 24, g + 20)
        frame.setSpacing(14)

        head = QHBoxLayout()
        head.setSpacing(12)
        head.addWidget(SheetName("Assistant", ""), 1)
        self.fresh = button("New chat")
        self.fresh.clicked.connect(chat.start_over)
        head.addWidget(self.fresh)
        close = SignButton('close', "Close", TOUCH)
        close.clicked.connect(self.reject)
        head.addWidget(close)
        frame.addLayout(head)

        self.chips = {}
        choice = QHBoxLayout()
        choice.setSpacing(12)
        self._choice = choice
        frame.addLayout(choice)

        self.scroll = TouchScroll()
        body = QWidget()
        self.list = QVBoxLayout(body)
        self.list.setContentsMargins(0, 0, 10, 0)
        self.list.setSpacing(18)
        self.list.addStretch()
        self.scroll.setWidget(body)
        self._bottom = True
        self.scroll.verticalScrollBar().rangeChanged.connect(lambda _low, high: self._bottom and self._to(high))
        frame.addWidget(self.scroll, 1)

        self.start = QWidget()
        ideas = QVBoxLayout(self.start)
        ideas.setContentsMargins(0, 0, 0, 0)
        ideas.setSpacing(12)
        ideas.addStretch()
        self._ideas = [_words("The page you ask about and what the agent looks up go to the company that runs it. "
                              "A tap with two fingers opens and closes this.", "meta")]
        for idea in IDEAS:
            b = button(idea)
            b.clicked.connect(lambda _on=False, t=idea: self._say(t))
            self._ideas.append(b)
        self._nobody = EmptyState("No agent here yet", "Settings, Assistant, AI agents says what is missing.")
        for w in (*self._ideas, self._nobody):
            ideas.addWidget(w)
        ideas.addStretch()
        frame.addWidget(self.start, 1)

        self.doing = lbl("", "meta", elided=True)
        frame.addWidget(self.doing)
        subject = QHBoxLayout()
        subject.setSpacing(12)
        self.with_page, self.just = chip(""), chip("Just chat")
        self._subject = QButtonGroup(self)
        for c in (self.with_page, self.just):
            self._subject.addButton(c)
            subject.addWidget(c, 1)
        self.just.setChecked(True)
        frame.addLayout(subject)
        foot = QHBoxLayout()
        foot.setSpacing(12)
        self.field = QLineEdit()
        self.field.setMaxLength(4000)
        self.field.setMinimumHeight(TOUCH)
        self.field.setPlaceholderText("Type a message")
        self.field.setProperty("sends", True)       # The keyboard's enter key sends it
        self.field.returnPressed.connect(self._send)
        self.go = SignButton('up', "Send", TOUCH, 'signal')
        self.go.clicked.connect(lambda: chat.stop() if chat.busy else self._send())
        foot.addWidget(self.field, 1)
        foot.addWidget(self.go)
        frame.addLayout(foot)
        chat.changed.connect(self.refresh)
        self.refresh()

    def _show_agents(self):
        """A chip for each that can be used. They can come and go while the dashboard runs."""
        agents = self._chat.agents
        if list(agents) != list(self.chips):
            clear_layout(self._choice)
            self.chips = {}
            for key, agent in agents.items():
                c = self.chips[key] = chip(agent.name)
                c.clicked.connect(lambda _on, k=key: (self._chat.choose(k), self.refresh()))
                self._choice.addWidget(c, 1)
        for w in self._ideas:
            w.setVisible(bool(agents))
        self._nobody.setVisible(not agents)
        self.field.setEnabled(bool(agents))
        self.go.setEnabled(bool(agents))

    def ask(self, about: bool):
        """Open it, to talk about what is on the screen or just to chat."""
        (self.with_page if about else self.just).setChecked(True)
        self.open()

    def _prepare(self):
        self.refresh()
        self._bottom = True
        super()._prepare()

    def _to(self, value: int):
        self.scroll.verticalScrollBar().setValue(value)

    def _send(self):
        self._say(self.field.text())

    def _say(self, text: str):
        if self._chat.send(text, self._looking_at() if self.with_page.isChecked() else None):
            self.field.clear()
            self._bottom = True
            keys = getattr(self.host, 'keyboard', None)
            if keys and keys.field is self.field:      # Room to read the answer
                keys.close_keys()

    def refresh(self):
        """Bring everything in line with the chat. Entries that didn't change stay, so the list doesn't jump."""
        now = self._chat.snapshot()
        self._show_agents()
        bar = self.scroll.verticalScrollBar()
        self._bottom = bar.value() >= bar.maximum() - 60      # Someone reading back isn't pulled down
        messages = {m['id']: m for m in now['messages']}
        for number in [n for n, e in self._entries.items()
                       if n not in messages or e.look != _Entry.look_of(messages[n])]:
            entry = self._entries.pop(number)
            entry.hide()
            self.list.removeWidget(entry)
            entry.deleteLater()
        for place, (number, message) in enumerate(messages.items(), 1):     # After the stretch
            if number in self._entries:
                self._entries[number].follow(message)
            else:
                entry = self._entries[number] = _Entry(message, self._chat, self.read_wanted.emit)
                self.list.insertWidget(place, entry)
        self.scroll.setVisible(bool(messages))
        self.start.setVisible(not messages)
        self.fresh.setEnabled(bool(messages))
        subject = self._looking_at()
        self.with_page.setText(f"About {subject[0]}" if subject else "About this page")
        self.with_page.setEnabled(subject is not None)
        if not subject:
            self.just.setChecked(True)
        for key, c in self.chips.items():
            c.setChecked(key == now['agent'])
            c.setEnabled(not now['busy'] or key == now['agent'])
        self.doing.setText((f"Looking at: {now['doing']}" if now['doing'] else "Thinking…") if now['busy'] else "")
        self.go.set_sign('stop' if now['busy'] else 'up')
        self.go.setAccessibleName("Stop" if now['busy'] else "Send")
        if self._bottom:
            QTimer.singleShot(0, lambda: self._to(bar.maximum()))
