"""Making a backup, every week if you like, and bringing one back."""

from collections.abc import Callable
from datetime import datetime

from PyQt6 import sip
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from backup import Found, Locked, words
from pagebook import Refused
from theme import TOUCH
from ui.base import TouchDialog
from ui.board.draw import Switch
from ui.board.kit import button, fmt_ago, lbl, set_tone
from ui.utils import clear_layout

SHOWN = 6
FORGET_MS = 60_000      # A password somebody typed and walked away from
SEALED = "With a password, calendars, paired phones, the PIN and certificates go along too. Without it nobody can open that part, you neither."


def _password(hint: str, go: Callable) -> QLineEdit:
    edit = QLineEdit()
    edit.setEchoMode(QLineEdit.EchoMode.Password)
    edit.setInputMethodHints(Qt.InputMethodHint.ImhSensitiveData | Qt.InputMethodHint.ImhNoPredictiveText | Qt.InputMethodHint.ImhNoAutoUppercase)
    edit.setPlaceholderText(hint)
    edit.setFixedHeight(TOUCH)
    edit.setProperty("sends", True)
    edit.returnPressed.connect(go)
    forget = QTimer(edit)
    forget.setSingleShot(True)
    forget.timeout.connect(edit.clear)
    edit.textEdited.connect(lambda: forget.start(FORGET_MS))
    return edit


def when_of(name: str) -> str:
    """ "Sun 3 January 2027, 04:10" out of the name of a backup."""
    at = datetime.strptime(name[-19:-4], "%Y%m%d-%H%M%S")
    return f"{at:%a} {at.day} {at:%B %Y, %H:%M}"


def _few(words: list[str]) -> str:
    return ", ".join(words[:6]) + (f" and {len(words) - 6} more" if len(words) > 6 else "")


def machine_of(name: str) -> str:
    """Which machine made it, out of the name."""
    return name.removeprefix("nucdash-")[:-25]


class BackupDialog(TouchDialog):
    """backups: the Backups; choose() gives a folder or ""; restore(name) opens one."""

    private = True      # Someone types a password

    def __init__(self, backups, choose: Callable[[], str], restore: Callable[[str], None], parent=None):
        super().__init__(parent, self.WIDEST, self.TALLEST, title="Backup", area="Dashboard")
        self._backups, self._choose, self._restore = backups, choose, restore
        self.now = self.add_header_button("Make one now", self._make, 'signal')
        across = QHBoxLayout()
        across.setSpacing(48)
        left, right = QVBoxLayout(), QVBoxLayout()
        left.setSpacing(16)
        self.state = lbl("", "note")
        self.state.setWordWrap(True)
        left.addWidget(self.state)
        row = QHBoxLayout()
        row.addWidget(lbl("One every week, the last five stay", "text", "paper"), 1)
        self.weekly = Switch("Every week")
        self.weekly.setChecked(backups.weekly)
        self.weekly.clicked.connect(lambda: backups.set_weekly(self.weekly.isChecked()))
        row.addWidget(self.weekly)
        left.addLayout(row)
        row = QHBoxLayout()
        where = QVBoxLayout()
        where.setSpacing(0)
        where.addWidget(lbl("Folder, best on another machine or drive", "text", "paper"))
        self.folder = lbl("", "meta", elided=True)
        where.addWidget(self.folder)
        row.addLayout(where, 1)
        self.choose = button("Choose")
        self.choose.setMinimumWidth(130)
        self.choose.clicked.connect(self._other_folder)
        row.addWidget(self.choose)
        left.addLayout(row)
        self.sealed = lbl("", "title")
        left.addWidget(self.sealed)
        note = lbl(SEALED, "meta")
        note.setWordWrap(True)
        left.addWidget(note)
        foot = QHBoxLayout()
        foot.setSpacing(12)
        self.password = _password("A password for backups", self._set)
        self.set, self.unset = button("Set"), button("Remove", 'fault')
        for b, do in ((self.set, self._set), (self.unset, self._unset)):
            b.setMinimumWidth(130)
            b.clicked.connect(do)
        foot.addWidget(self.password, 1)
        foot.addWidget(self.set)
        foot.addWidget(self.unset)
        left.addLayout(foot)
        left.addStretch()
        right.setSpacing(10)
        right.addWidget(lbl("Bring one back", "title"))
        self.found = lbl("", "note")
        self.found.setWordWrap(True)
        right.addWidget(self.found)
        box = QWidget()
        self._list = QVBoxLayout(box)
        self._list.setContentsMargins(0, 0, 0, 0)
        self._list.setSpacing(10)
        right.addWidget(box)
        right.addStretch()
        across.addLayout(left, 11)
        across.addLayout(right, 9)
        self.body_layout.addLayout(across, 1)
        self.rows = {}
        self._show()
        self._look()

    def _show(self, said: str = "", wrong: bool = False):
        b = self._backups
        ago = fmt_ago(b.made)
        self.state.setText(said or (f"The last one was made {ago}." if b.made else "No backup was made yet."))
        set_tone(self.state, 'warn' if wrong else None)
        self.folder.setText(b.folder)
        self.sealed.setText("A password is set" if b.has_password else "No password is set")
        self.set.setText("Change" if b.has_password else "Set")
        self.unset.setVisible(b.has_password)
        self.now.setEnabled(not b.busy)
        self.now.setText("One moment…" if b.busy else "Make one now")

    def _try(self, do: Callable, then: Callable) -> bool:
        """Start something with the folder; then() only comes when this sheet is still there."""
        try:
            do(lambda found: sip.isdeleted(self) or then(found))
        except Refused as e:
            self._show(str(e), True)
            return False
        self._show(self.state.text())
        return True

    def _make(self):
        def made(found):
            if isinstance(found, Refused):
                self._show(str(found), True)
                return
            left_out = found[1]
            self._show("Made. " + (f"Not in it: {_few(left_out)}." if left_out else "Everything is in it.")
                       + ("" if self._backups.has_password else " A password takes along what is secret."))
            self._look()
        self._try(self._backups.make, made)

    def _look(self):
        clear_layout(self._list)
        self.rows = {}
        self.found.setText("Looking in the folder…")
        if not self._try(self._backups.there, self._show_found):
            self.found.setText("")

    def _show_found(self, names):
        self._show(self.state.text())
        if isinstance(names, Refused) or not names:
            self.found.setText(str(names) if names else "There are none in this folder. Choose the folder where they are.")
            return
        self.found.setText("It first says what is in it.")
        several = len({machine_of(name) for name in names}) > 1
        for name in names[:SHOWN]:
            b = self.rows[name] = button(f"{machine_of(name)}, {when_of(name)}" if several else when_of(name))
            b.clicked.connect(lambda _=False, n=name: self._restore(n))
            self._list.addWidget(b)

    def _other_folder(self):
        path = self._choose()
        if path:
            self._backups.set_folder(path)
            self._show()
            self._look()

    def _set(self):
        password = self.password.text()
        self.password.clear()
        if len(password) < 8:
            self._show("Use at least 8 characters, and write it down somewhere else.", True)
            return
        self._try(lambda then: self._backups.set_password(password, then),
                  lambda worked: self._show("From now on with this password. Write it down somewhere else." if worked else "That didn't work.", not worked))

    def _unset(self):
        self._backups.set_password("", lambda _worked: self._show("From now on without a password."))


class RestoreDialog(TouchDialog):
    """What is in a backup, before anything changes. read(password, then) looks in it. After exec() `found` is the one to restore, or None."""

    private = True
    LEAST = 480

    def __init__(self, name: str, read: Callable, parent=None):
        super().__init__(parent, 1000, title=when_of(name), area="Backup")
        self._read, self._seen, self.found = read, None, None
        self.state = lbl("Looking…", "title")
        self.state.setWordWrap(True)
        self.body_layout.addWidget(self.state)
        self.inside = lbl("", "text")
        self.inside.setWordWrap(True)
        self.body_layout.addWidget(self.inside)
        self.without = lbl("", "meta")
        self.without.setWordWrap(True)
        self.body_layout.addWidget(self.without)
        self.body_layout.addStretch()
        self._lock = QWidget()
        row = QHBoxLayout(self._lock)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)
        self.password = _password("The password of this backup", self._open)
        self.open_it = button("Open")
        self.open_it.setMinimumWidth(160)
        self.open_it.clicked.connect(self._open)
        row.addWidget(self.password, 1)
        row.addWidget(self.open_it)
        self._lock.hide()
        self.body_layout.addWidget(self._lock)
        self.go = self.add_footer_button("Bring back and restart the dashboard", self._go, 'signal')
        self.go.setEnabled(False)
        self._look("")

    def _look(self, password: str):
        try:
            self._read(password, lambda found: sip.isdeleted(self) or self._show(found))
        except Refused as e:
            self._show(e)

    def _show(self, found: Found | Refused):
        if isinstance(found, Refused):
            self.without.setText("" if isinstance(found, Locked) else self.without.text())
            self.state.setText(str(found))
            set_tone(self.state, 'warn')
            self.open_it.setEnabled(True)
            self.refit()
            return
        self._seen = found
        set_tone(self.state, None)
        inside = words(found)
        self.state.setText("This is in it" if inside else "There is nothing in it that can be brought back")
        self.inside.setText("  ·  ".join(inside))
        self.without.setText(" ".join([
            *(["There is more behind a password: calendars, paired phones, the PIN and certificates."] if found.locked else []),
            *([f"Not in it: {_few(found.left_out)}."] if found.left_out else []),
            "Your settings become those of the backup. Of the rest, what isn't in it stays as it is.", "Commands on a page wait for your yes again.",
            "What you have now goes to the folder before-restore."]))
        self._lock.setVisible(found.locked)
        self.go.setEnabled(bool(inside))
        self.refit()

    def _open(self):
        password = self.password.text()
        self.password.clear()
        if password:
            self.open_it.setEnabled(False)
            self._look(password)

    def _go(self):
        self.found = self._seen
        self.accept()
