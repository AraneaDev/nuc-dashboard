"""
Containers: every Docker container by name, two across, with the stopped ones
first. Tap one to restart, stop or start it, or to read its logs; hold one to put
the list in your own order.
"""

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from ui.sorting import SortGrid

from .kit import SIDE, BoardRow, Dot, EmptyState, TouchScroll, fmt_bytes, lbl, set_tone


class _ContainerRow(BoardRow):
    """A dot, the name, and what it uses or that it stopped."""

    def __init__(self):
        super().__init__()
        self.container = {}
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 8, 0)
        h.setSpacing(18)
        self.dot = Dot(14)
        h.addWidget(self.dot, 0, Qt.AlignmentFlag.AlignVCenter)
        words = QVBoxLayout()
        words.setSpacing(2)
        self.name = lbl("", "title", elided=True)
        self.state = lbl("", "note", elided=True)
        words.addStretch()
        words.addWidget(self.name)
        words.addWidget(self.state)
        words.addStretch()
        h.addLayout(words, 1)

    def show_container(self, c: dict):
        self.container = c
        running = c.get('status') == 'running'
        self.name.setText(c.get('name', '?'))
        self.dot.set_tone('rise' if running else 'warn')
        set_tone(self.state, None if running else 'warn')
        if running:
            memory = f", {fmt_bytes(c['mem_usage'], 0)} memory" if c.get('mem_usage') else ""
            self.state.setText(f"{c.get('cpu_perc') or 0:.1f}% processor{memory}")
        else:
            self.state.setText("Stopped" if c.get('status') == 'exited' else (c.get('status') or 'stopped').capitalize())


class ContainersPage(QWidget):
    """The list, or why there is none."""

    # Each with the id of the container
    restart_requested = pyqtSignal(str)
    start_requested = pyqtSignal(str)
    stop_requested = pyqtSignal(str)
    logs_requested = pyqtSignal(str)

    order_changed = pyqtSignal(list)   # Names

    COLUMNS = 2
    ROW = 92

    def __init__(self, parent=None, order=None):
        """order: the names in the order someone gave them. Others follow by name."""
        super().__init__(parent)
        self._own_order = list(order or [])
        self._rows: dict[str, _ContainerRow] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(SIDE, 14, SIDE - 12, 12)
        root.setSpacing(16)
        self.headline = lbl("Containers", "story", elided=True)
        root.addWidget(self.headline)
        self.scroll = TouchScroll()
        self.body = QWidget()
        around = QVBoxLayout(self.body)
        around.setContentsMargins(0, 0, 12, 0)
        self.grid = SortGrid(self.COLUMNS, self.ROW, (48, 0))
        self.grid.reordered.connect(self._moved)
        around.addWidget(self.grid)
        around.addStretch()
        self.scroll.setWidget(self.body)
        root.addWidget(self.scroll, 1)
        self.empty = EmptyState("Asking Docker for its containers")
        root.addWidget(self.empty, 1)
        self.scroll.hide()

    def set_order(self, names):
        """Shows with the next update_data()."""
        self._own_order = list(names or [])

    def update_data(self, data: dict):
        """Show a DataWorker snapshot. Nothing changes place while someone carries a row."""
        place = {name: i for i, name in enumerate(self._own_order)}
        containers = sorted(data.get('containers') or [], key=lambda c: (
            c.get('status') == 'running', place.get(c.get('name'), len(place)), c.get('name', '')))
        running = sum(c.get('status') == 'running' for c in containers)
        if not containers:
            self.headline.setText("Containers")
            if (data.get('services') or {}).get('docker') is False:
                self.empty.set_text("Docker is not running", "Restart it from the Logs page.")
            elif data.get('docker') is False:
                self.empty.set_text("Docker doesn't answer", "It isn't installed, or this user may not use it. docs/help/permissions.md says how to add it.")
            else:
                self.empty.set_text("No containers here", "Containers show up as soon as Docker has some.")
        elif running == len(containers):
            self.headline.setText(f"All {running} containers are running")
        else:
            self.headline.setText(f"{running} of {len(containers)} containers are running")
        self.empty.setVisible(not containers)
        self.scroll.setVisible(bool(containers))

        order = [c.get('id') for c in containers]
        if not self.grid.carrying:
            self._place(order)
        for c in containers:
            if c.get('id') in self._rows:
                self._rows[c.get('id')].show_container(c)

    def _place(self, order):
        for cid in order:
            if cid not in self._rows:
                row = self._rows[cid] = _ContainerRow()
                row.clicked.connect(lambda r=row: self.open(r.container))
        self.grid.set_items([(cid, self._rows[cid]) for cid in order])
        for cid in set(self._rows) - set(order):
            self._rows.pop(cid).deleteLater()

    def _moved(self, ids: list):
        """Stopped ones stay in front whatever their place, because they need attention."""
        self._own_order = [self._rows[cid].container.get('name') for cid in ids]
        self.order_changed.emit(self._own_order)

    def open(self, container: dict):
        """Its sheet, and then what was chosen on it."""
        from ui.dialogs.container import ContainerDialog  # The dialogs are built from this package
        sheet = ContainerDialog(container, self.window())
        # The logs open over this sheet, so closing them comes back here
        sheet.logs_wanted.connect(lambda: self.logs_requested.emit(container.get('id')))
        action = sheet.choose()
        signals = {'restart': self.restart_requested, 'start': self.start_requested, 'stop': self.stop_requested}
        if action:
            signals[action].emit(container.get('id'))
