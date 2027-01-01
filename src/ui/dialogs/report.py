"""A report for when something goes wrong: all of it on the screen first, and nothing is sent."""

from collections.abc import Callable

from PyQt6 import sip
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from report import NEW_ISSUE
from ui.base import TouchDialog
from ui.board.kit import TouchScroll, lbl, set_tone

from .parts import CodeToScan


class ReportDialog(TouchDialog):
    """load(then) gives the text, or None when that failed; save(text) gives where it went, or raises OSError."""

    def __init__(self, load: Callable, save: Callable[[str], str], phones: bool, parent=None):
        """phones: whether any is paired, as those can copy the text."""
        super().__init__(parent, *self.FULL, title="Report a problem", area="Dashboard")
        self._save, self.text = save, ""
        self.save_button = self.add_header_button("Save", self._keep, 'signal')
        self.save_button.setEnabled(False)
        across = QHBoxLayout()
        across.setSpacing(32)
        self.scroll = TouchScroll()
        self.shown = lbl("Gathering…", "mono", "mist")
        self.shown.setTextFormat(Qt.TextFormat.PlainText)
        self.shown.setWordWrap(True)
        self.shown.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.scroll.setWidget(self.shown)
        self.scroll.setWidgetResizable(True)
        across.addWidget(self.scroll, 1)
        side = QVBoxLayout()
        side.setSpacing(10)
        side.addWidget(CodeToScan(NEW_ISSUE, 222), 0, Qt.AlignmentFlag.AlignHCenter)
        for words, role in (("Scan for a new issue", "title"),
                            ("This is all of it. Names, addresses and what other programs wrote stay out.", "meta"),
                            ("Nothing is sent. " + ("A paired phone can copy it: Everything else, Report." if phones else
                                                    "Save it, and paste the text in the issue."), "meta")):
            line = lbl(words, role)
            line.setWordWrap(True)
            line.setFixedWidth(340)
            side.addWidget(line)
        self.state = lbl("", "meta")
        self.state.setWordWrap(True)
        self.state.setFixedWidth(340)
        side.addWidget(self.state)
        side.addStretch()
        across.addLayout(side)
        box = QWidget()
        box.setLayout(across)
        across.setContentsMargins(0, 0, 0, 0)
        self.replace_body(box)
        self.turner.watch(self.scroll)
        load(lambda text: sip.isdeleted(self) or self._show(text))

    def _show(self, text: str | None):
        self.text = text or ""
        self.shown.setText(self.text or "The report couldn't be made. In a terminal, scripts/nucdash report may still work.")
        self.save_button.setEnabled(bool(text))

    def _keep(self):
        try:
            said, tone = f"Saved as {self._save(self.text)}", None
        except OSError as e:
            said, tone = f"Could not save it: {e.strerror}", 'warn'
        self.state.setText(said)
        set_tone(self.state, tone)
