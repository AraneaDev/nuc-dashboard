"""
System: how busy the machine is, in four large figures over one large chart,
with the busiest programs below. Tap a figure for the details behind it.
"""

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from theme import MINT, VIOLET

from .kit import (
    SIDE,
    BoardRow,
    Figure,
    LineChart,
    RangePicker,
    disk_tone,
    fmt_bytes,
    lbl,
    max_temp,
    real_disks,
    since_start,
)


class SystemPage(QWidget):
    """Four figures, their chart and the busiest programs."""

    system_detail_requested = pyqtSignal(dict)      # cpu, ram and disk
    processes_requested = pyqtSignal()
    storage_requested = pyqtSignal(list)     # Disks as they came, network shares too
    history_requested = pyqtSignal(int)      # hours

    BUSIEST = 3

    def __init__(self, parent=None, thresholds_provider=None):
        """thresholds_provider: gives the config section 'alerts'."""
        super().__init__(parent)
        self._thresholds = thresholds_provider or dict
        self._disk_data = []
        self._last = {}
        self._series = []

        root = QVBoxLayout(self)
        root.setContentsMargins(SIDE, 14, SIDE, 24)
        root.setSpacing(0)

        head = QHBoxLayout()
        head.setSpacing(0)
        self.cpu = Figure("Processor", "hero", MINT)
        self.ram = Figure("Memory", "hero", VIOLET)
        self.temp = Figure("Temperature", "hero")
        self.disk = Figure("Disk", "hero")
        for figure in (self.cpu, self.ram, self.temp, self.disk):
            figure.setFixedWidth(200)
            head.addWidget(figure)
        for figure in (self.cpu, self.ram, self.temp):
            figure.clicked.connect(lambda: self._last and self.system_detail_requested.emit(self.shown))
        self.disk.clicked.connect(lambda: self._disk_data and self.storage_requested.emit(self._disk_data))
        head.addStretch()
        self.chart = LineChart(y_max=100, y_format=lambda x: f"{x:.0f}%", left_caption="10 min ago")
        self.ranges = RangePicker(self.chart)
        self.ranges.changed.connect(self._change_range)
        head.addWidget(self.ranges, 0, Qt.AlignmentFlag.AlignTop)
        root.addLayout(head)
        root.addSpacing(18)
        root.addWidget(self.chart, 1)
        root.addSpacing(14)

        self.busiest = BoardRow(ruled=False)
        self.busiest.clicked.connect(self.processes_requested.emit)
        row = QHBoxLayout(self.busiest)
        row.setContentsMargins(0, 8, 0, 8)
        row.setSpacing(36)
        row.addWidget(lbl("Busiest now", "note"), 0, Qt.AlignmentFlag.AlignBottom)
        self._programs = []
        for _ in range(self.BUSIEST):
            name, share = lbl("", "title", elided=True), lbl("", "note")
            box = QHBoxLayout()
            box.setSpacing(12)
            box.addWidget(name)
            box.addWidget(share, 0, Qt.AlignmentFlag.AlignBottom)
            row.addLayout(box)
            self._programs.append((name, share))
        row.addStretch()
        root.addWidget(self.busiest)

    # -- chart ---------------------------------------------------------------
    def _change_range(self, hours: int):
        if hours:
            self.history_requested.emit(hours)
        elif self._series:
            self.chart.set_series(self._series)

    def set_history(self, hours: int, buckets: dict):
        """Stored averages for the range on screen; anything else arrived too late."""
        if hours == self.ranges.hours:
            self.chart.set_message("Nothing recorded in this period")
            self.chart.set_series([(buckets.get('cpu'), MINT, True), (buckets.get('ram'), VIOLET, False)])

    @property
    def shown(self) -> dict:
        """The figures on the page, for the sheet with more."""
        return dict(self._last)

    # -- updates -------------------------------------------------------------
    def update_data(self, data: dict):
        """Newest figures on the page. data: a snapshot of the DataWorker."""
        cpu, ram = data.get('cpu') or 0, data.get('ram') or {}
        self._last = {'cpu': cpu, 'ram': ram, 'disk': data.get('disk') or {}}
        self.cpu.show_value(f"{cpu:.0f}%")
        self.ram.show_value(f"{ram.get('percent', 0):.0f}%")
        temp = max_temp(data.get('temp'))
        self.temp.show_value(f"{temp:.0f}°" if temp else "–", 'warn' if temp >= self._thresholds().get('temp_threshold', 85) else None)

        self._disk_data = list(data.get('disk_detailed') or [])
        local = [d.get('percent', 0) for d in real_disks(self._disk_data) if not d['remote']]
        if local:
            self.disk.show_value(f"{max(local):.0f}%", disk_tone(max(local)))

        self._series = [(since_start(data.get('cpu_history')), MINT, True),
                        (since_start(data.get('ram_history')), VIOLET, False)]
        if not self.ranges.hours:
            self.chart.set_series(self._series)

        programs = sorted((p for p in data.get('detailed_processes') or [] if p.get('cpu_percent') or p.get('memory_percent')),
                          key=lambda p: (p.get('cpu_percent') or 0, p.get('memory_percent') or 0), reverse=True)
        for i, (name, share) in enumerate(self._programs):
            p = programs[i] if i < len(programs) else None
            name.setText(name.fontMetrics().elidedText(p.get('name', '?') if p else "", Qt.TextElideMode.ElideRight, 200))
            memory = (p.get('memory_percent') or 0) / 100 * (ram.get('total') or 0) if p else 0
            share.setText(f"{p.get('cpu_percent') or 0:.0f}%, {fmt_bytes(memory, 0)}" if p else "")
