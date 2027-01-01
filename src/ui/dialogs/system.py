"""
System details, and the power sheet behind the shade.
"""

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QGridLayout, QHBoxLayout, QVBoxLayout

from ui.base import TouchDialog
from ui.board.controls import Tile
from ui.board.kit import Meter, disk_tone, fmt_bytes, fmt_duration, lbl

from .confirm import ask
from .parts import Readable, figures


def _tone(percent: float) -> str | None:
    """For the processor and memory; disks have disk_tone()."""
    return 'fault' if percent > 90 else 'warn' if percent > 75 else None


class SystemControlDialog(TouchDialog):
    """Updates, restarts and power. Everything that interrupts the server asks first. sc: SystemControl."""

    restart_app = pyqtSignal()
    quit_app = pyqtSignal()

    def __init__(self, sc, parent=None):
        super().__init__(parent, width=1040, title="Power and updates", area="Server")
        self.sc = sc
        grid = QGridLayout()
        grid.setSpacing(14)
        for i, (sign, text, detail, tone, handler) in enumerate((
            ('download', "Install updates", "Through apt", None, self.update_sys),
            ('network', "Restart networking", "Drops connections briefly", None, self.restart_net),
            ('refresh', "Restart dashboard", "Back in a few seconds", None, lambda: self._leave(self.restart_app)),
            ('close', "Quit dashboard", "The server keeps running", None, lambda: self._leave(self.quit_app)),
            ('refresh', "Reboot", "Offline for minutes", "fault", self.reboot),
            ('power', "Shut down", "Until someone turns it on", "fault", self.shutdown),
        )):
            b = Tile(sign, text, detail=detail, tone=tone, height=150)
            b.clicked.connect(lambda _=False, h=handler: h())
            grid.addWidget(b, i // 3, i % 3)
        self.body_layout.addLayout(grid)

    def _leave(self, signal):
        self.accept()
        signal.emit()

    def _allowed(self) -> bool:
        """The PIN, when there is one."""
        gate = getattr(self.parent(), 'pin_given', None)
        return gate() if gate else True

    def _may(self, kind: str, command: str = "") -> bool:
        """Whether it is allowed, after asking to allow it when it isn't."""
        gate = getattr(self.parent(), 'allowed', None)
        return gate(kind, command) if gate else True

    def _run(self, func, message):
        """Do it in the background when the dashboard can, so the screen doesn't freeze."""
        self.accept()
        runner = getattr(self.parent(), '_execute_async_action', None)
        if runner:
            runner(func, message)
        else:
            func()

    def reboot(self):
        """After a yes, and the PIN when there is one."""
        if self._may('power', "reboot") and ask("Reboot the server?", "Everything on this machine goes offline for a few minutes, "
               "including all containers.", "Reboot now", self) and self._allowed():
            self._run(self.sc.reboot, "Rebooting…")

    def shutdown(self):
        """After a yes, and the PIN when there is one."""
        if self._may('power', "shutdown now") and ask("Shut down the server?", "It stays off until someone presses its power button.",
                                                             "Shut down", self) and self._allowed():
            self._run(self.sc.shutdown, "Shutting down…")

    def restart_net(self):
        """After a yes. Doesn't ask for the PIN."""
        if self._may('services') and ask("Restart networking?", "Connections to this machine drop for a few seconds.",
               "Restart networking", self, destructive=False):
            self._run(self.sc.restart_networking, "Restarting networking…")

    def update_sys(self):
        """Asks nothing more once it is allowed: it runs in the background and says when it is done."""
        if not self._may('updates'):
            return
        self.accept()
        if hasattr(self.parent(), 'start_system_update'):
            self.parent().start_system_update()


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
