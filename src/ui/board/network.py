"""
Network: what is going in and out, large, over one chart. Below it the
addresses, the open connections and the speed test.
"""

import time

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from theme import MINT, VIOLET

from .kit import SIDE, BoardRow, Figure, LineChart, RangePicker, button, fmt_ago, fmt_bytes, fmt_rate, lbl, since_start

VIRTUAL_PREFIXES = ('lo', 'veth', 'br-', 'docker', 'virbr', 'tun', 'tap', 'wg')


class NetworkPage(QWidget):
    """Down and up, their chart, the addresses and the speed test."""

    speedtest_requested = pyqtSignal()
    connections_requested = pyqtSignal(dict)  # Ports, interfaces and totals, for the sheet
    history_requested = pyqtSignal(int)      # hours

    def __init__(self, parent=None):
        super().__init__(parent)
        self._payload = {}
        self._tested_at = None
        self._best = 0
        self._series = []

        root = QVBoxLayout(self)
        root.setContentsMargins(SIDE, 14, SIDE, 24)
        root.setSpacing(0)
        head = QHBoxLayout()
        head.setSpacing(0)
        self.down = Figure("Download", "hero", MINT)
        self.up = Figure("Upload", "hero", VIOLET)
        for figure in (self.down, self.up):
            figure.setFixedWidth(330)
            figure.clicked.connect(self._open_connections)
            head.addWidget(figure)
        head.addStretch()
        self.chart = LineChart(y_format=lambda v: fmt_bytes(v, 0) + "/s", y_least=1e4, left_caption="10 min ago")
        self.ranges = RangePicker(self.chart)
        self.ranges.changed.connect(self._change_range)
        head.addWidget(self.ranges, 0, Qt.AlignmentFlag.AlignTop)
        root.addLayout(head)
        root.addSpacing(18)
        root.addWidget(self.chart, 1)
        root.addSpacing(14)

        foot = QHBoxLayout()
        foot.setSpacing(36)
        self.home = self._fact("This machine")
        self.internet = self._fact("Internet address")
        self.connections = self._fact("Connections")
        for fact in (self.home, self.internet, self.connections):
            foot.addWidget(fact)
        foot.addStretch()
        test = QVBoxLayout()
        test.setSpacing(2)
        self.test_down = lbl("No speed test yet", "title", elided=True)
        self.test_detail = lbl("", "note", elided=True)
        for w in (self.test_down, self.test_detail):
            w.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            test.addWidget(w)
        self.test_detail.hide()     # Until there is something to tell, so the first line stands level with the button
        foot.addLayout(test)
        self.test_btn = button("Test speed")
        self.test_btn.setFixedWidth(170)
        self.test_btn.clicked.connect(self.speedtest_requested.emit)
        foot.addWidget(self.test_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        root.addLayout(foot)

    def _fact(self, name: str) -> BoardRow:
        """A value over its name; set it through box.value."""
        box = BoardRow(ruled=False)
        box.clicked.connect(self._open_connections)
        v = QVBoxLayout(box)
        v.setContentsMargins(0, 6, 0, 6)
        v.setSpacing(2)
        box.value = lbl("–", "title")
        v.addWidget(box.value)
        v.addWidget(lbl(name, "note"))
        return box

    @property
    def shown(self) -> dict:
        """Ports, network cards and totals, for the sheet about them."""
        return self._payload

    def _open_connections(self):
        if self._payload:
            self.connections_requested.emit(self._payload)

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
            self.chart.set_series([(buckets.get('download'), MINT, True), (buckets.get('upload'), VIOLET, False)])

    # -- speed test ----------------------------------------------------------
    def set_speedtest_running(self):
        """Until update_speedtest_results() is called."""
        self.test_btn.setEnabled(False)
        self.test_btn.setText("Testing…")
        self._tell("Takes about 30 seconds")

    def update_speedtest_results(self, down_mbps, up_mbps, ping_ms, when=None):
        """Zero both ways means it failed. when: unix time of an earlier test."""
        self.test_btn.setEnabled(True)
        self.test_btn.setText("Test speed")
        if not down_mbps and not up_mbps:
            self._tested_at = None      # Or the age of the test before would take the place of this
            self._tell("The speed test failed. Try again.")
            return
        self.test_down.setText(f"{down_mbps:.0f} Mbps down, {up_mbps:.0f} up")
        self._tested_at = when or time.time()
        self._best = max(self._best, down_mbps)
        self._describe_test()

    def update_speedtest_history(self, history):
        """history: dicts with 'download' in Mbps."""
        self._best = max([self._best] + [h.get('download') or 0 for h in history or []])
        self._describe_test()

    def _tell(self, detail: str):
        self.test_detail.setText(detail)
        self.test_detail.show()

    def _describe_test(self):
        if self._tested_at and self.test_btn.isEnabled():
            self._tell(f"Tested {fmt_ago(self._tested_at)}, best was {self._best:.0f}")

    # -- live data -----------------------------------------------------------
    def update_data(self, data: dict):
        """Newest figures on the page. data: a snapshot of the DataWorker."""
        self.down.show_value(fmt_rate(data.get('download_speed', 0)))
        self.up.show_value(fmt_rate(data.get('upload_speed', 0)))
        self._series = [(since_start(data.get('net_download_history')), MINT, True),
                        (since_start(data.get('net_upload_history')), VIOLET, False)]
        if not self.ranges.hours:
            self.chart.set_series(self._series)
        self.home.value.setText(data.get('local_ip') or "–")
        self.internet.value.setText(data.get('public_ip') or "–" if data.get('ping') is not False else "Offline")
        stats = data.get('connection_stats') or {}
        if stats:
            self.connections.value.setText(f"{stats.get('ESTABLISHED', 0)} open")
        self._payload = {
            'listening_ports': data.get('listening_ports') or [], 'interfaces': data.get('interfaces') or [],
            'connection_stats': stats, 'gateway': data.get('gateway'), 'session': data.get('session_net_totals') or {},
        }
        self._describe_test()
