"""
The sheet on which a person reads the command behind a block of a view before it may run, and takes that back later.
"""

from PyQt6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout

from approved import Approvals, Ask, look_twice
from pagebook import time_text
from refusal import Refused
from ui.base import TouchDialog
from ui.board.draw import Switch
from ui.board.kit import code, lbl
from wording import breakable

WARNING = "Hidden files too. A script kept there can change after your yes."


def _text(text: str, role: str, tone: str | None = None) -> QLabel:
    label = lbl(breakable(text), role, tone)
    label.setWordWrap(True)
    return label


class CommandDialog(TouchDialog):
    """Everything it does stands here in full. The answer is for exactly this, whatever happens to the view meanwhile."""

    def __init__(self, ask: Ask, approvals: Approvals, missing: str = "", parent=None):
        """missing: why no command can run on this machine."""
        allowed = approvals.allowed(ask)
        super().__init__(parent, self.WIDEST, title="A command" if allowed else "May this run?", area="Views")
        self._ask, self._approvals = ask, approvals
        self.body_layout.setSpacing(4)
        self.body_layout.addWidget(code(ask.command))
        self.body_layout.addWidget(_text(f"Every {time_text(ask.every)}. It can't use the network or change your files"
                                         + (", and it can read everything in:" if ask.folders else ", and it can't read your files."), "text"))
        for folder in ask.folders:
            self.body_layout.addWidget(code(folder))
        if ask.folders:
            self.body_layout.addWidget(_text(f"{WARNING} {look_twice(ask)}".strip(), "note"))
        if missing:
            self.body_layout.addWidget(_text(missing, "meta", "warn"))
        row, words = QHBoxLayout(), QVBoxLayout()
        words.setSpacing(2)
        words.addWidget(lbl("The assistant may read the result", "text"))
        words.addWidget(_text("Its model runs elsewhere, so the result then leaves this machine.", "meta"))
        row.addLayout(words, 1)
        self.share = Switch("The assistant may read the result")
        self.share.setChecked(approvals.readable(ask))
        row.addWidget(self.share)
        self.body_layout.addLayout(row)
        self.body_layout.addStretch()
        if allowed:
            self.share.toggled.connect(self._share)
            self.no = self.add_footer_button("Take back", lambda: self._answer(approvals.forbid, ask), 'fault')
            self.yes = self.add_footer_button("Done", self.accept)
        else:
            self.no = self.add_footer_button("Don't allow", lambda: self._answer(approvals.refuse, [ask]))
            self.yes = self.add_footer_button("Allow", lambda: self._keep(self.share.isChecked()) and self.accept(), 'signal')

    def _keep(self, readable: bool) -> bool:
        return self._do(lambda: self._approvals.allow(self._ask, readable=readable))

    def _share(self, on: bool):
        if not self._do(lambda: self._approvals.share(self._ask, on)):
            self.share.blockSignals(True)
            self.share.setChecked(not on)       # It shows how it is
            self.share.blockSignals(False)

    def _answer(self, change, what):
        if self._do(lambda: change(what)):
            self.reject()

    def _do(self, change) -> bool:
        """Say it when it can't be saved, and stay open."""
        try:
            change()
        except Refused as e:
            toasts = getattr(self.host, 'alert_overlay', None)
            if toasts:
                toasts.say(str(e), alarm=True)
            return False
        return True
