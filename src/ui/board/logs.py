"""
Logs: the system journal with a severity filter.
"""

from datetime import datetime

from PyQt6.QtCore import QRectF, pyqtSignal
from PyQt6.QtGui import QFont, QPainter
from PyQt6.QtWidgets import QButtonGroup, QHBoxLayout, QVBoxLayout, QWidget

from theme import MUTED, TEXT, TOUCH, px

from .draw import alpha, draw_text, text_font
from .kit import SIDE, BoardRow, EmptyState, TouchScroll, chip
from .wording import group_logs, plain_log

ERROR_LEVELS = {'ERROR', 'CRIT', 'ALERT', 'EMERG'}
WARN_LEVELS = {'WARN', 'WARNING'} | ERROR_LEVELS
MAX_ROWS = 60
GAP = 20                 # Between the columns


class _LogRow(BoardRow):
    """Time, source and the message on one line, flagged when it is serious. What was said more often says so."""

    def __init__(self, entries: list[dict]):
        """entries: lines that say the same, newest first."""
        super().__init__()
        self.entries: list[dict] = []
        self._texts = ("", "", "", "")
        self.show_entries(entries)

    @property
    def entry(self) -> dict:
        """The newest."""
        return self.entries[0]

    def show_entries(self, entries: list[dict]):
        """Other lines in the same row: making sixty new ones takes long enough to notice."""
        self.entries = entries
        ts, first = self.entry.get('timestamp'), entries[-1].get('timestamp')
        when = ts.strftime("%H:%M") if isinstance(ts, datetime) else ""
        since = f" since {first:%H:%M}" if isinstance(first, datetime) and f"{first:%H:%M}" != when else ""
        texts = (when, self.entry.get('source') or "", plain_log(self.entry.get('message')), f"{len(entries)} times{since}" if len(entries) > 1 else "")
        if texts != self._texts:
            self._texts = texts
            self.update()
        level = (self.entry.get('level') or 'INFO').upper()
        self.set_flag('fault' if level in ERROR_LEVELS else 'warn' if level in WARN_LEVELS else None)

    def columns(self, often: float) -> list[QRectF]:
        """Where the time, the source, the message and how often it was said stand. often: how wide that last one is."""
        h, source = self.height(), 18 + px(64) + GAP
        message, end = source + 170 + GAP, self.width() - often
        return [QRectF(18, 0, px(64), h), QRectF(source, 0, 170, h), QRectF(message, 0, end - message - (GAP if often else 0), h), QRectF(end, 0, often, h)]

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        small, when, source, message, often = text_font(px(20)), *self._texts
        p.setFont(small)
        places = self.columns(p.fontMetrics().horizontalAdvance(often) + 2 if often else 0)
        for area, text, ink in ((places[0], when, alpha(TEXT, 0.78)), (places[1], source, alpha(TEXT, 0.78)), (places[3], often, MUTED)):
            if text:
                draw_text(p, area, text, ink)
        p.setFont(text_font(px(22), QFont.Weight.Normal))
        draw_text(p, places[2], message, TEXT)


class LogsPage(QWidget):
    """The journal, newest first."""

    entry_requested = pyqtSignal(str, str)   # title, text

    def __init__(self, parent=None):
        super().__init__(parent)
        self._entries = []
        self._signature = None
        self._rows: list[_LogRow] = []
        self._high = TOUCH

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

    def resizeEvent(self, event):
        """Rows as high as makes a whole number of them fit, so none is cut off at the foot."""
        super().resizeEvent(event)
        self.layout().activate()
        room = self.scroll.viewport().height() if self.scroll.isVisibleTo(self) else self.empty.height()
        self._high = max(TOUCH, room // max(1, room // TOUCH))
        for row in self._rows:
            row.setFixedHeight(self._high)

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

        groups = group_logs(entries)[:MAX_ROWS]
        for row in self._rows[len(groups):]:
            self.list.removeWidget(row)
            row.hide()
            row.deleteLater()
        del self._rows[len(groups):]
        for row, same in zip(self._rows, groups, strict=False):
            row.show_entries(same)
        for same in groups[len(self._rows):]:
            row = _LogRow(same)
            row.setFixedHeight(self._high)
            row.clicked.connect(lambda r=row: self._open(r.entries))
            self.list.insertWidget(len(self._rows), row)
            self._rows.append(row)
        self.empty.set_text(["The journal is empty", "No recent warnings", "No recent errors"][mode],
                            "" if mode == 0 else f"Checked the last {len(self._entries)} entries.")
        self.empty.setVisible(not entries)
        self.scroll.setVisible(bool(entries))
