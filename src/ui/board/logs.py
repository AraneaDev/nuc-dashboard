"""
Logs: the system journal with a severity filter.
"""

from datetime import datetime

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QButtonGroup, QHBoxLayout, QVBoxLayout, QWidget

from theme import px

from .kit import SIDE, BoardRow, EmptyState, TouchScroll, chip, lbl
from .wording import group_logs, plain_log

ERROR_LEVELS = {'ERROR', 'CRIT', 'ALERT', 'EMERG'}
WARN_LEVELS = {'WARN', 'WARNING'} | ERROR_LEVELS
MAX_ROWS = 60


class _LogRow(BoardRow):
    """Time, source and the message on one line, flagged when it is serious. What was said more often says so."""

    def __init__(self, entries: list[dict]):
        """entries: lines that say the same, newest first."""
        super().__init__()
        self.entries, self.entry = entries, entries[0]
        entry = self.entry
        self.setFixedHeight(66)
        h = QHBoxLayout(self)
        h.setContentsMargins(18, 0, 0, 0)
        h.setSpacing(20)
        ts = entry.get('timestamp')
        when = lbl(ts.strftime("%H:%M") if isinstance(ts, datetime) else "", "note")
        when.setFixedWidth(px(64))
        source = lbl(entry.get('source') or "", "note", elided=True)
        source.setFixedWidth(170)
        message = lbl(plain_log(entry.get('message')), "body", elided=True)
        h.addWidget(when)
        h.addWidget(source)
        h.addWidget(message, 1)
        if len(entries) > 1:
            first = entries[-1].get('timestamp')
            since = f" since {first:%H:%M}" if isinstance(first, datetime) and f"{first:%H:%M}" != when.text() else ""
            h.addWidget(lbl(f"{len(entries)} times{since}", "note", "mist"))
        level = (entry.get('level') or 'INFO').upper()
        self.set_flag('fault' if level in ERROR_LEVELS else 'warn' if level in WARN_LEVELS else None)


class LogsPage(QWidget):
    """The journal, newest first."""

    entry_requested = pyqtSignal(str, str)   # title, text

    def __init__(self, parent=None):
        super().__init__(parent)
        self._entries = []
        self._signature = None

        root = QVBoxLayout(self)
        root.setContentsMargins(SIDE, 14, SIDE - 12, 12)
        root.setSpacing(14)
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 12, 0)
        head.setSpacing(6)
        self._filters = QButtonGroup(self)
        for i, text in enumerate(("Everything", "Warnings", "Errors")):
            c = chip(text)
            c.setChecked(i == 0)
            self._filters.addButton(c, i)
            head.addWidget(c)
        self._filters.idClicked.connect(lambda _: self._render(force=True))
        head.addStretch()
        root.addLayout(head)

        self.scroll = TouchScroll()
        body = QWidget()
        self.list = QVBoxLayout(body)
        self.list.setContentsMargins(0, 0, 12, 0)
        self.list.setSpacing(0)
        self.list.addStretch()
        self.scroll.setWidget(body)
        root.addWidget(self.scroll, 1)
        self.empty = EmptyState("Reading the journal")
        root.addWidget(self.empty, 1)
        self.scroll.hide()

    @property
    def filter(self) -> int:
        """0 for everything, 1 for warnings, 2 for errors."""
        return self._filters.checkedId()

    def choose(self, which: int):
        """Another filter, as if its chip was tapped."""
        chosen = self._filters.button(which)
        if chosen:
            chosen.setChecked(True)
            self._render(force=True)

    # -- data ----------------------------------------------------------------
    def _open(self, entries: list[dict]):
        """The lines as they were written, oldest first, with their times when there are more."""
        text = "\n".join((f"{e['timestamp']:%H:%M:%S}  " if len(entries) > 1 and isinstance(e.get('timestamp'), datetime) else "")
                         + (e.get('message') or "") for e in reversed(entries))
        what = f"{len(entries)} log entries" if len(entries) > 1 else "Log entry"
        self.entry_requested.emit(f"{what} from {entries[0].get('source') or 'the system'}", text)

    def update_data(self, data: dict):
        """Newest figures on the page. data: a snapshot of the DataWorker."""
        logs = data.get('system_logs') or []
        self._entries = sorted(logs, key=lambda e: e.get('timestamp') or datetime.min, reverse=True)
        if 'system_logs' in data:
            self._render()

    def _render(self, force: bool = False):
        """Make the rows again, but only when they would differ."""
        mode = self._filters.checkedId()
        wanted = {1: WARN_LEVELS, 2: ERROR_LEVELS}.get(mode)
        entries = [e for e in self._entries if not wanted or (e.get('level') or '').upper() in wanted]
        signature = (mode, [(e.get('timestamp'), e.get('message')) for e in entries])
        if signature == self._signature and not force:
            return
        self._signature = signature

        while self.list.count() > 1:
            item = self.list.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for i, same in enumerate(group_logs(entries)[:MAX_ROWS]):
            row = _LogRow(same)
            row.clicked.connect(lambda e=same: self._open(e))
            self.list.insertWidget(i, row)
        self.empty.set_text(["The journal is empty", "No recent warnings", "No recent errors"][mode],
                            "" if mode == 0 else f"Checked the last {len(self._entries)} entries.")
        self.empty.setVisible(not entries)
        self.scroll.setVisible(bool(entries))
