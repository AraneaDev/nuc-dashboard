"""
One container and what you can do with it, and a log viewer.
"""

import os
import re
from datetime import datetime

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import QLineEdit

from ui.base import TouchDialog
from ui.board.kit import chip, fmt_bytes, lbl, set_tone

from .parts import Readable, figures

PROBLEM = re.compile(r"error|warn|fail|fatal|critical|exception|traceback|panic", re.IGNORECASE)


class ContainerDialog(Readable, TouchDialog):
    """A container's state with Restart, Stop or Start, and Logs. choose() gives 'restart', 'stop', 'start' or None."""

    logs_wanted = pyqtSignal()      # The sheet stays open under the log

    def __init__(self, container: dict, parent=None):
        super().__init__(parent, width=860, title=container.get('name', '?'), area="Container")
        running = container.get('status') == 'running'
        facts = [("State", "Running" if running else "Stopped")]
        if running:
            facts.append(("Processor", f"{container.get('cpu_perc') or 0:.1f}%"))
            if container.get('mem_usage'):
                facts.append(("Memory", fmt_bytes(container['mem_usage'], 0)))
        grid = figures(facts, columns=3)
        set_tone(grid.itemAtPosition(1, 0).widget(), 'live' if running else 'warn')
        self.body_layout.addLayout(grid)
        self.body_layout.addWidget(lbl(container.get('image') or "Unknown image", "mono", "mist", elided=True))
        self.body_layout.addSpacing(6)
        actions = [("Restart", None, 'restart'), ("Stop", "fault", 'stop')] if running else [("Start", "signal", 'start')]
        for text, tone, action in actions:
            self.add_footer_button(text, lambda _=False, a=action: self.pick(a), tone)
        self.add_footer_button("Logs", self.logs_wanted.emit)


class LogDialog(Readable, TouchDialog):
    """Log text with a problems-only switch, a text filter and a copy in a file."""

    reads_from_the_end = True

    def __init__(self, title, logs, parent=None):
        super().__init__(parent, *self.FULL, title=re.sub(r"^Logs for ", "", title), area="Logs")
        self._logs = logs or ""
        self._title = title
        self._log_lines = self._logs.split('\n') if self._logs else []

        if len(self._log_lines) > 1:
            self._line_count = self.add_header_widget(lbl(f"{len(self._log_lines)} lines", "meta"))
            self._search_input = self.add_header_widget(QLineEdit())
            self._search_input.setFixedWidth(220)
            self._search_input.setPlaceholderText("Filter")
            self._search_input.textChanged.connect(self._filter_logs)
            self._problems = self.add_header_widget(chip("Problems"))
            self._problems.toggled.connect(self._filter_logs)

        self._log_label = lbl(self._logs or "Nothing has been logged.", "mono", "mist")
        self._log_label.setTextFormat(Qt.TextFormat.PlainText)
        self._log_label.setWordWrap(True)
        self._log_label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.body_layout.addWidget(self._log_label)
        self.body_layout.addStretch()

        self._export_note = lbl("", "meta", elided=True)
        self._export_note.hide()
        self.container.layout().insertWidget(1, self._export_note)
        if self._logs:
            self.add_header_button("Save", self._export_logs)

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(0, self._to_newest)

    def _to_newest(self):
        bar = self.scroll_area.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _filter_logs(self, *_):
        text = self._search_input.text().lower()
        lines = [line for line in self._log_lines
                 if text in line.lower() and (not self._problems.isChecked() or PROBLEM.search(line))]
        everything = len(lines) == len(self._log_lines)
        self._log_label.setText('\n'.join(lines) or "No lines match.")
        self._line_count.setText(f"{len(lines)} lines" if everything else f"{len(lines)} of {len(self._log_lines)} lines")
        QTimer.singleShot(0, self._to_newest)

    def _export_logs(self):
        """Write the log to Downloads, or to the home folder without one."""
        folder = os.path.expanduser("~/Downloads")
        if not os.path.exists(folder):
            folder = os.path.expanduser("~")
        name = re.sub(r"[^\w.-]+", "_", re.sub(r"^Logs(:| for)\s*", "", self._title))
        path = os.path.join(folder, f"container-{name}-logs-{datetime.now():%Y%m%d-%H%M%S}.txt")
        try:
            with open(path, 'w') as f:
                f.write(f"# {self._title}\n# Exported: {datetime.now().isoformat()}\n\n{self._logs}")
            self._export_note.setText(f"Saved as {path}")
        except OSError as e:
            self._export_note.setText(f"Couldn't save it: {e}")
        self._export_note.show()
