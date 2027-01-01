"""What the dashboard may do as root: one switch for each, and the password of this user to change it."""

from PyQt6 import sip
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import QHBoxLayout, QLineEdit, QVBoxLayout

from permissions import KINDS, NotAllowed, SomebodysOwn, State
from theme import TOUCH
from ui.base import TouchDialog
from ui.board.draw import Switch
from ui.board.kit import button, lbl, set_tone

ROWS = {
    'power': ("Reboot and shut down", "Only those two. The screen asks first.", "This system has no command for it"),
    'updates': ("Install updates", "Updates of this system, through apt", "This system has no apt"),
    'services': ("Restart services", "Only these: {}", "This system has no systemd"),
    'drives': ("Health of the drives", "Only reads how worn they are: {}", "First install the package smartmontools"),
    'docker': ("Containers", "Who may use Docker can become root on this machine. Counts after a reboot.", "Docker isn't installed"),
}
AFTER = "This change counts once the machine has been rebooted."
PARTLY = "Not allowed yet: {}. Type the password to add that, or switch it off."
FORGET_MS = 60_000      # A password somebody typed and walked away from


class PermissionsDialog(TouchDialog):
    """state: what is allowed now, None while that is looked up. ask(kinds, password, replace, then): change it; `then` gets the new State, or the
    NotAllowed that says why not. wanted: the kind of the button that led here, switched on already."""

    private = True      # Someone types a password: neither the assistant nor a phone may look

    def __init__(self, state: State | None, ask, parent=None, wanted: str | None = None):
        super().__init__(parent, width=self.WIDEST, title="What it may do", area="Server")
        self.wanted = wanted
        self._state, self._touched = None, False
        self._ask, self._busy, self._replace = ask, False, False
        self._rows = QVBoxLayout()
        self._rows.setSpacing(0)
        self.switches, self.words = {}, {}
        for kind in KINDS:
            name, words, _ = ROWS[kind]
            row, text = QHBoxLayout(), QVBoxLayout()
            text.setSpacing(0)
            text.addStretch()
            text.addWidget(lbl(name, "text", "paper"))
            self.words[kind] = lbl(words, "meta")
            self.words[kind].setWordWrap(True)
            text.addWidget(self.words[kind])
            text.addStretch()
            row.addLayout(text, 1)
            self.switches[kind] = Switch(name)
            self.switches[kind].clicked.connect(self._chosen)
            row.addWidget(self.switches[kind])
            self._rows.addLayout(row)
        self.body_layout.addLayout(self._rows)
        self.said = lbl("", "meta")
        self.said.setWordWrap(True)
        self.body_layout.addWidget(self.said)
        foot = QHBoxLayout()
        foot.setSpacing(14)
        self.field = QLineEdit()
        self.field.setEchoMode(QLineEdit.EchoMode.Password)
        self.field.setInputMethodHints(Qt.InputMethodHint.ImhSensitiveData | Qt.InputMethodHint.ImhNoPredictiveText
                                       | Qt.InputMethodHint.ImhNoAutoUppercase)
        self.field.setPlaceholderText("Your password on this machine")
        self.field.setFixedHeight(TOUCH)
        self.field.setProperty("sends", True)
        self.field.returnPressed.connect(self._go)
        self._forget = QTimer(self)
        self._forget.setSingleShot(True)
        self._forget.timeout.connect(self.field.clear)
        self.field.textEdited.connect(lambda: self._forget.start(FORGET_MS))
        self.apply = button("Change", 'signal')
        self.apply.setMinimumWidth(220)
        self.apply.clicked.connect(self._go)
        foot.addWidget(self.field, 1)
        foot.addWidget(self.apply)
        self.body_layout.addLayout(foot)
        if state:
            self.show_state(state)
        else:
            self._say("Looking at what is allowed now…")
            self._show()

    def show_state(self, state: State):
        """What is allowed now. Someone who began to choose keeps that choice."""
        if self._touched or self._busy:
            return
        self._state = state
        for kind, switch in self.switches.items():
            _, words, lacking = ROWS[kind]
            switch.setChecked(state.may(kind) or kind in state.partly or kind == 'docker' and state.waiting
                              or kind == self.wanted and kind not in state.missing)
            words = words.format(", ".join(state.names.get(kind, ())))
            self.words[kind].setText(lacking if kind in state.missing else PARTLY.format(", ".join(state.new.get(kind, ()))) if kind in state.partly
                                     else AFTER if kind == 'docker' and (state.waiting or state.leaving) else words)
        self.field.setHidden(state.everything)
        self.apply.setHidden(state.everything)
        self._say("This user may do everything as root without a password, so there is nothing to choose here." if state.everything
                  else "Your password goes to sudo and isn't kept. This counts for all your programs.")
        self._show()

    @property
    def picked(self) -> set[str]:
        """The kinds that are switched on."""
        return {kind for kind, switch in self.switches.items() if switch.isChecked()}

    def _say(self, words: str, tone: str | None = None):
        self.said.setText(words)
        set_tone(self.said, tone)

    def _show(self):
        state = self._state or State(everything=True)       # Nothing to choose until it is known
        now = state.kinds | ({'docker'} if state.waiting else set())
        for kind, switch in self.switches.items():
            switch.setEnabled(not self._busy and not state.everything and kind not in state.missing)
        self.field.setEnabled(not self._busy and self._state is not None)
        self.apply.setEnabled(not self._busy and self._state is not None and self.picked != now)
        self.apply.setText("One moment…" if self._busy else "Replace it" if self._replace else "Change")

    def _chosen(self):
        self._touched = True
        self._replace = False       # That yes was for another choice
        self._show()

    def _go(self):
        if not self.apply.isEnabled():
            return
        password = self.field.text()
        self.field.clear()
        if not password:
            self._say("Type the password you log in with on this machine.", 'warn')
            return
        self._forget.stop()
        self._busy = True
        self._show()
        self._ask(self.picked, password, self._replace, self._answered)

    def _answered(self, answer) -> bool:
        """Gives whether somebody sees it here."""
        if sip.isdeleted(self) or not self.is_open:
            return False
        self._busy, self._replace = False, isinstance(answer, SomebodysOwn)
        if isinstance(answer, NotAllowed):
            self._say(f"{answer} Type the password again to replace it." if self._replace else str(answer), 'warn')
            self._show()
        else:
            self.accept()
        return True
