"""
The busiest processes, all on one screen; what the chosen one is doing shows below them.
"""

from contextlib import suppress
from datetime import datetime

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QHBoxLayout

from theme import MINT
from ui.base import TouchDialog
from ui.board.draw import lit
from ui.board.kit import BoardRow, fmt_bytes, fmt_duration, lbl, set_tone

from .parts import Readable, in_columns

STATE_TONES = {'stopped': 'fault', 'zombie': 'fault', 'disk-sleep': 'warn'}
MOST = 16


class _Row(BoardRow):
    """Name, processor and memory of one process."""
    def __init__(self, proc: dict):
        super().__init__()
        self.proc, self._chosen = proc, False
        self.setFixedHeight(TouchDialog.TALLEST // 13)
        h = QHBoxLayout(self)
        h.setContentsMargins(14, 0, 0, 0)
        h.setSpacing(14)
        h.addWidget(lbl(proc.get('name') or '?', "body", elided=True), 1)
        for text, tone, width in ((f"{proc.get('cpu_percent') or 0:.1f}%", None, 84),
                                  (fmt_bytes(proc.get('rss') or 0, 0), 'mist', 96)):
            label = lbl(text, "body", tone)
            label.setFixedWidth(width)
            label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            h.addWidget(label)

    def choose(self, on: bool):
        self._chosen = on
        self.update()

    def paintEvent(self, event):
        if self._chosen:
            p = QPainter(self)
            p.fillRect(self.rect(), lit(0, self.width()))
            p.fillRect(QRectF(0, 0, 4, self.height()), QColor(MINT))
            p.end()
        super().paintEvent(event)


class ProcessDetailDialog(Readable, TouchDialog):
    """data: a snapshot's 'detailed_processes', in any order."""
    def __init__(self, data, parent=None):
        super().__init__(parent, self.WIDEST, title="Busiest processes", area="System")
        self.data = data
        busiest = sorted(data, key=lambda p: (p.get('cpu_percent') or 0, p.get('memory_percent') or 0), reverse=True)
        self.rows = [_Row(proc) for proc in busiest[:MOST]]
        for row in self.rows:
            row.clicked.connect(lambda r=row: self._choose(r))
        self.body_layout.addLayout(in_columns(self.rows))
        self.facts = lbl("", "body", elided=True)
        self.command = lbl("", "mono", "mist", elided=True)
        self.body_layout.addSpacing(4)
        self.body_layout.addWidget(self.facts)
        self.body_layout.addWidget(self.command)
        if self.rows:
            self._choose(self.rows[0])
        else:
            self.facts.setText("No processes have been read yet")

    def _choose(self, chosen: _Row):
        for row in self.rows:
            row.choose(row is chosen)
        proc = chosen.proc
        threads = proc.get('num_threads') or 0
        facts = [(proc.get('status') or 'unknown').capitalize(), f"PID {proc.get('pid') or '–'}",
                 f"user {proc.get('username') or '–'}", f"{threads} thread{'s' if threads != 1 else ''}",
                 f"{fmt_duration(proc.get('cpu_time') or 0)} of CPU time"]
        with suppress(KeyError, TypeError, ValueError, OSError):        # Not every process tells
            facts.append(f"since {datetime.fromtimestamp(proc['create_time']):%-d %B %H:%M}")
        self.facts.setText(", ".join(facts))
        set_tone(self.facts, STATE_TONES.get(proc.get('status')))
        self.command.setText(" ".join((proc.get('cmdline_str') or proc.get('name') or '').split()))
