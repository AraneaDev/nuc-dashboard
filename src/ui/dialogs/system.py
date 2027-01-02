"""
System details: the processor, memory and the disk.
"""

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QGridLayout, QHBoxLayout, QVBoxLayout

from ui.base import TouchDialog
from ui.board.kit import Meter, disk_tone, fmt_bytes, fmt_duration, lbl

from .parts import Readable, figures


def _tone(percent: float) -> str | None:
    """For the processor and memory; disks have disk_tone()."""
    return 'fault' if percent > 90 else 'warn' if percent > 75 else None


class SystemDetailDialog(Readable, TouchDialog):
    """The processor with its cores on the left, memory and the disk on the right. data: a snapshot of the DataWorker."""

    def __init__(self, data, parent=None):
        super().__init__(parent, self.WIDEST, title="System details", area="System")
        self.data = data
        ext = data.get('extended') or {}
        cpu, ram, disk = data.get('cpu') or 0, data.get('ram') or {}, data.get('disk') or {}
        across = QHBoxLayout()
        across.setSpacing(56)
        left, right = QVBoxLayout(), QVBoxLayout()
        for side in (left, right):
            side.setSpacing(14)
            across.addLayout(side, 1)
        self.body_layout.addLayout(across)

        self._gauge(left, "Processor", cpu, _tone(cpu))
        cores = ext.get('cpu_per_core') or []
        if cores:
            columns = 2 if len(cores) <= 16 else 4
            grid = QGridLayout()
            grid.setHorizontalSpacing(28)
            grid.setVerticalSpacing(8)
            for i, percent in enumerate(cores):
                cell = QHBoxLayout()
                cell.setSpacing(12)
                name = lbl(str(i + 1), "mono", "dim")
                name.setFixedWidth(28)
                meter = Meter(8)
                meter.set_value(percent, _tone(percent))
                value = lbl(f"{percent:.0f}%", "mono")
                value.setFixedWidth(52)
                value.setAlignment(Qt.AlignmentFlag.AlignRight)
                for w, stretch in ((name, 0), (meter, 1), (value, 0)):
                    cell.addWidget(w, stretch)
                deep = -(-len(cores) // columns)
                grid.addLayout(cell, i % deep, i // deep)
            left.addLayout(grid)
        load = data.get('load_avg') or (0, 0, 0)
        freq = ext.get('cpu_freq') or {}
        left.addSpacing(6)
        left.addLayout(figures((
            ("Cores", f"{ext.get('cpu_count_physical') or '–'}, {ext.get('cpu_count_logical') or '–'} threads"),
            ("Speed", f"{freq['current'] / 1000:.1f} GHz" if freq.get('current') else "–"),
        ), columns=2))
        left.addStretch()

        percent, total, free = ram.get('percent') or 0, ram.get('total') or 0, ram.get('available') or 0
        self._gauge(right, "Memory", percent, _tone(percent), f"{fmt_bytes(total - free)} of {fmt_bytes(total)}" if total else "")
        swap = ext.get('swap') or {}
        if swap.get('total'):
            percent = swap.get('percent') or 0
            self._gauge(right, "Swap", percent, None, f"{fmt_bytes(swap.get('used'))} of {fmt_bytes(swap['total'])}")
        percent = disk.get('percent') or 0
        self._gauge(right, "System disk", percent, disk_tone(percent))
        right.addSpacing(6)
        right.addLayout(figures((
            ("Load over 1, 5, 15 min", "  ".join(f"{v:.2f}" for v in load)), ("Up", fmt_duration(data.get('uptime'))),
        ), columns=2))
        right.addStretch()

    @staticmethod
    def _gauge(column, name: str, percent: float, tone: str | None, note: str = ""):
        head = QHBoxLayout()
        head.setSpacing(14)
        head.addWidget(lbl(name, "title"))
        head.addWidget(lbl(note, "meta"))
        head.addStretch()
        head.addWidget(lbl(f"{percent:.0f}%", "value", tone))
        column.addLayout(head)
        meter = Meter(10)
        meter.set_value(percent, tone)
        column.addWidget(meter)
        column.addSpacing(8)
