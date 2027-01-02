"""
What System and Network share: large figures over one chart, which also looks back a day or a week.
"""

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from theme import MINT, VIOLET

from .kit import SIDE, Figure, LineChart, RangePicker, since_start


class MeasuredPage(QWidget):
    """Figures, their chart, and room for more below it."""

    history_requested = pyqtSignal(int)      # Hours
    LINES = ('', '')             # What the mint and the violet line are called in the stored averages
    HISTORIES = ('', '')         # And in a snapshot

    def _lay_out(self, figures: list[Figure], width: int, chart: LineChart) -> QVBoxLayout:
        """Gives the layout, to add the rest to."""
        self._series = []
        root = QVBoxLayout(self)
        root.setContentsMargins(SIDE, 14, SIDE, 24)
        root.setSpacing(0)
        head = QHBoxLayout()
        head.setSpacing(0)
        for figure in figures:
            figure.setFixedWidth(width)
            head.addWidget(figure)
        head.addStretch()
        self.chart = chart
        self.ranges = RangePicker(chart)
        self.ranges.changed.connect(self._change_range)
        head.addWidget(self.ranges, 0, Qt.AlignmentFlag.AlignTop)
        root.addLayout(head)
        root.addSpacing(18)
        root.addWidget(chart, 1)
        root.addSpacing(14)
        return root

    def _change_range(self, hours: int):
        if hours:
            self.history_requested.emit(hours)
        elif self._series:
            self.chart.set_series(self._series)

    def set_history(self, hours: int, buckets: dict):
        """Stored averages for the range on screen; anything else arrived too late."""
        if hours == self.ranges.hours:
            first, second = self.LINES
            self.chart.set_message("Nothing recorded in this period")
            self.chart.set_series([(buckets.get(first), MINT, True), (buckets.get(second), VIOLET, False)])

    def _show_live(self, data: dict):
        """The last ten minutes, unless someone looks further back."""
        first, second = self.HISTORIES
        self._series = [(since_start(data.get(first)), MINT, True), (since_start(data.get(second)), VIOLET, False)]
        if not self.ranges.hours:
            self.chart.set_series(self._series)
