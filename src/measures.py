"""
What is measured and read back: a day or a week for the charts, and speed tests.
"""

import contextlib
import logging
import time
from datetime import UTC, datetime

from logic.network import run_speedtest
from readings import HISTORIES
from ui.board.view import ViewPage

logger = logging.getLogger(__name__)

HISTORY_REFRESH_S = 60     # How often a day or week chart is read again


class Measures:
    """What is measured and read back, for the main window."""

    def __init__(self, app):
        """app: the main window."""
        self._app = app
        self._measuring = False
        self._history_at = 0.0      # When a day or week chart was read last

    def load(self, hours):
        """Read a day or a week of metrics on a background thread and hand them to the page."""
        page = self._app.pages[self._app.stack.currentIndex()]
        self._history_at = time.time()
        self._app.load(lambda: self._app.db.get_metrics_buckets(hours), lambda buckets: page.set_history(hours, buckets))

    def _refresh_view(self, page: ViewPage):
        """Read what the longer charts of a view show, now and then."""
        ranges = page.ranges_wanted()
        if not ranges or time.time() - page.history_at <= HISTORY_REFRESH_S:
            return
        page.history_at = time.time()

        def fetch():
            series = {hours: self._app.db.get_metrics_buckets(hours) for hours in {h for r, h in ranges if r in HISTORIES}}
            return {(r, hours): series[hours].get(HISTORIES[r][1]) or [] if r in HISTORIES else self._app.db.get_reading_buckets(r, hours)
                    for r, hours in ranges}
        self._app.load(fetch, lambda found: page in self._app.pages and page.show_history(found))        # The view may have changed meanwhile

    def refresh(self):
        """Read the longer charts of the page that shows again, now and then."""
        page = self._app.pages[self._app.stack.currentIndex()]
        if isinstance(page, ViewPage):
            self._refresh_view(page)
        hours = getattr(getattr(page, 'ranges', None), 'hours', 0)
        if hours and time.time() - self._history_at > HISTORY_REFRESH_S:
            self.load(hours)

    def run_speedtest(self):
        """Measure the internet connection; the result shows on the Network page."""
        if self._measuring:
            return
        self._measuring = True
        self._app.network_page.set_speedtest_running()
        self._app.bridge.set_speedtest(running=True)
        self._app.load(run_speedtest, self._show_speedtest, lambda _error: self._show_speedtest(None))

    def _show_speedtest(self, result: dict | None):
        """result: bits per second and milliseconds; None when the test failed."""
        self._measuring = False
        if not result:
            self._app.network_page.update_speedtest_results(0, 0, 0)
            self._app.bridge.set_speedtest(running=False, failed=True)
            return
        self._app.bridge.set_speedtest(running=False, failed=False)
        self._app.db.save_speedtest(result['download'] / 1e6, result['upload'] / 1e6, result['ping'])
        self.load_speedtests()

    def load_speedtests(self):
        """Show the last speed tests on the Network page and the phones."""
        history = self._app.db.get_speedtest_history(limit=10)
        if not history:
            return
        history = list(reversed(history))  # Oldest first
        self._app.network_page.update_speedtest_history(
            [{'download': h['download_mbps'], 'upload': h['upload_mbps']} for h in history])
        self._app.bridge.set_speedtest(history=[round(h['download_mbps'] or 0) for h in history])
        last, when = history[-1], None
        with contextlib.suppress(ValueError, TypeError):
            when = datetime.fromisoformat(str(last['timestamp'])).replace(tzinfo=UTC).timestamp()
        self._app.network_page.update_speedtest_results(
            last['download_mbps'], last['upload_mbps'], last.get('ping_ms') or 0, when)
        self._app.bridge.set_speedtest(down=round(last['download_mbps'] or 0), up=round(last['upload_mbps'] or 0),
                                  ping=round(last.get('ping_ms') or 0), when=when)
