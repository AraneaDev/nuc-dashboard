"""
Every mounted disk with its use.
"""

from PyQt6.QtWidgets import QHBoxLayout

from ui.base import TouchDialog
from ui.board.charts import Meter
from ui.board.kit import lbl
from wording import disk_tone, fmt_bytes

from .parts import Readable


class StorageDetailDialog(Readable, TouchDialog):
    """data: a snapshot's 'disk_detailed', sizes in bytes."""
    def __init__(self, data, parent=None):
        super().__init__(parent, width=1000, title="Disks", area="System")
        self.data = data
        for disk in data:
            percent = disk.get('percent', 0)
            tone = disk_tone(percent)
            head = QHBoxLayout()
            head.addWidget(lbl(disk.get('mountpoint', '?'), "title"))
            head.addStretch()
            head.addWidget(lbl(f"{percent:.0f}%", "value", tone))
            self.body_layout.addLayout(head)
            meter = Meter(10)
            meter.set_value(percent, tone)
            self.body_layout.addWidget(meter)
            total, free = disk.get('total', 0), disk.get('free', 0)
            source = ", ".join(p for p in (disk.get('device'), disk.get('fstype')) if p)
            foot = QHBoxLayout()
            foot.addWidget(lbl(f"{fmt_bytes(total - free)} of {fmt_bytes(total)} used, {fmt_bytes(free)} free", "meta"))
            foot.addStretch()
            foot.addWidget(lbl(source, "mono"))
            self.body_layout.addLayout(foot)
            self.body_layout.addSpacing(10)
