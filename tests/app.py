"""The whole main window for tests, without anything that reaches outside: no threads, devices, ports or real files."""
import json
import time
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

from jinja2 import Environment, FileSystemLoader
from PyQt6.QtCore import QAbstractAnimation, QEvent, QObject, QPoint, QPointF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from attention import Attention
from briefing import day_of
from calendars import CalendarBook
from cast import CastHub, Device
from desk import Desk
from lock import PinStore
from memory import Memory
from photos import Photos
from reminders import Reminders
from ui.board.news import Pictures

GB = 1024 ** 3
TEMPLATES = Path(__file__).parent.parent / "src/ui/templates"


def phone_page() -> str:
    """The phone's page with all its parts in place, before its colours are looked at."""
    return Environment(loader=FileSystemLoader(TEMPLATES), autoescape=True).get_template("mobile.html").render()


class Worker(QObject):
    """In place of the DataWorker."""
    data_ready = pyqtSignal(dict)
    alert_triggered = pyqtSignal(str, object)

    def __init__(self, *_args, parent=None, **_kwargs):
        super().__init__(parent)
        self.running, self.probes = True, MagicMock()

    def start(self): pass
    def wait(self, _ms): return True
    def check_updates(self): pass


def snapshot(**extra) -> dict:
    """What the DataWorker would send, with something on every page."""
    now, wave = time.time(), [20 + 15 * ((i * 7) % 11) / 11 for i in range(300)]
    names = ["home-assistant", "postgres", "redis", "nginx-proxy", "grafana", "prometheus", "forgejo", "vaultwarden",
             "jellyfin", "pihole", "immich-server", "paperless"]
    data = {
        'cpu': 23, 'ram': {'total': 32 * GB, 'available': 18 * GB, 'percent': 44}, 'disk': {'percent': 61},
        'disk_detailed': [{'mountpoint': '/', 'device': '/dev/nvme0n1p2', 'fstype': 'ext4', 'total': 1e12, 'free': 3.9e11,
                           'percent': 61}],
        'cpu_history': wave, 'ram_history': [v / 2 + 35 for v in wave], 'net_download_history': [v * 1e5 for v in wave],
        'net_upload_history': [v * 2e4 for v in wave], 'download_speed': 2.4e6, 'upload_speed': 3.1e5,
        'temp': [52], 'uptime': 900000, 'ping': True, 'services': {'docker': True}, 'local_ip': "10.0.0.5",
        'public_ip': "203.0.113.7", 'connection_stats': {'ESTABLISHED': 42},
        'containers': [{'id': n, 'name': n, 'image': n, 'status': 'exited' if n == "paperless" else 'running', 'cpu_perc': 1.2,
                        'mem_usage': 2e8} for n in names * 1],
        'news': [{'title': t, 'link': str(i), 'published': now - i * 900, 'topic': 'tech', 'source': "Example",
                  'summary': "A few sentences about what happened and why it matters to the people involved."}
                 for i, t in enumerate(["A long headline about a small computer that runs a whole house", "Second story",
                                        "Third story that is a little longer", "Fourth story", "Fifth"])],
        'crypto': {k: {'eur': v, 'eur_24h_change': 1.5, 'eur_24h_vol': 1e9, 'eur_market_cap': 1e12}
                   for k, v in (('bitcoin', 81234), ('ethereum', 2890.4), ('nexo', 0.98))},
        'coins': ('bitcoin', 'ethereum', 'nexo'), 'coin_histories': dict.fromkeys(('bitcoin', 'ethereum', 'nexo'), wave), 'fx': {'usd': 1.1}, 'eurusd_history': wave,
        'crypto_news': [{'title': "Something moved in the markets today", 'published': now - 4000}],
        'detailed_processes': [{'name': n, 'cpu_percent': c, 'memory_percent': 2, 'pid': 100 + c, 'rss': 3e8, 'username': "someone",
                                'num_threads': 8, 'cmdline_str': f"/usr/bin/{n}"}
                               for n, c in (("postgres", 9), ("python3", 6), ("dockerd", 3), ("node", 2))],
        'system_logs': [{'timestamp': datetime.now(), 'level': 'ERROR' if i % 6 == 0 else 'INFO', 'source': "systemd",
                         'message': f"Started {names[i % 12]} for the {'abcd'[i // 12]} team"} for i in range(40)],
        'weather': {'current_weather': {'temperature': 6.2, 'weathercode': 61, 'windspeed': 22, 'winddirection': 230, 'is_day': 1},
                    'hourly': {'precipitation_probability': [30, 60] * 40, 'apparent_temperature': [3] * 80,
                               'temperature_2m': [5 + i % 5 for i in range(80)], 'relative_humidity_2m': [80] * 80,
                               'surface_pressure': [1012] * 80},
                    'daily': {'time': [f"2026-12-{d}" for d in range(27, 32)], 'weathercode': [61, 3, 0, 71, 2],
                              'temperature_2m_max': [7, 6, 5, 1, 4], 'temperature_2m_min': [2, 1, -1, -3, 0],
                              'precipitation_probability_max': [80, 20, 0, 60, 10]}},
        'updated_at': {'crypto': now, 'news': now}, 'updates': {'count': 3, 'reboot': False}, 'no_commands': "", 'outputs': {},
    }
    data.update(extra)
    return data


def briefed(attention: Attention) -> Attention:
    """As if today's briefing was read already: before noon it would come with the first touch, and wait for someone."""
    attention.note_briefing(day_of(time.time()))
    return attention


def put_away(window):
    """Stop everything a window does and remove it. One that ends while its window is being cleared away takes Python down with it."""
    window.chat.stop()
    window.control.stop()
    window.agent_control.stop()
    QApplication.instance().removeEventFilter(window)
    for moving in [*window.findChildren(QTimer), *window.findChildren(QAbstractAnimation)]:
        moving.stop()
    window.hide()
    window.deleteLater()
    QApplication.processEvents()


OPEN = []       # Windows of the test that runs; conftest puts them away


def make_app(tmp_path):
    """The window with its first snapshot, keeping its files in tmp_path."""
    import window
    db = MagicMock()
    db.get_speedtest_history.return_value = []
    db.get_alerts_history.return_value = []
    db.get_metrics_buckets.return_value = db.get_disk_room.return_value = {}
    with patch.object(window, 'DataWorker', Worker), patch.object(window, 'DatabaseManager', lambda: db), \
            patch.object(window, 'DockerManager', MagicMock()), patch.object(window, 'NetworkMonitor', MagicMock()), \
            patch.object(window, 'SystemMonitor', MagicMock()), patch.object(window, 'SystemControl', MagicMock()), \
            patch.object(window, 'InfoManager', MagicMock()), patch.object(window, 'ApiServerThread', MagicMock()), \
            patch.object(window, 'installed_agents', list), \
            patch.object(window, 'PinStore', lambda: PinStore(str(tmp_path / "pin.json"))), \
            patch.object(window, 'CalendarBook', lambda: CalendarBook(str(tmp_path / "calendars.json"))), \
            patch.object(window, 'Photos', lambda: Photos(str(tmp_path / "photos"))), \
            patch.object(window, 'Memory', lambda: Memory(str(tmp_path / "memory.json"))), \
            patch.object(window, 'Attention', lambda **more: briefed(Attention(str(tmp_path / "attention.json"), **more))), \
            patch.object(window, 'Reminders', lambda **more: Reminders(str(tmp_path / "reminders.json"), **more)), \
            patch.object(window, 'Desk', lambda: Desk(str(tmp_path / "desk.json"))), \
            patch.object(window, 'TvRemote', lambda parent: main_tv(tmp_path, parent)), \
            patch.object(Pictures, 'get', lambda self, url: None), \
            patch.object(CastHub, 'start', lambda self: None):
        app = window.DashboardApp()
    OPEN.append(app)
    app.night.is_dark = lambda: app.night._asked      # Whatever the clock says while the tests run
    app.remote_page._logos.get = app.remote_page._covers.get = app.news_page._pictures.get = lambda url: None
    app.first_start.welcome = lambda: None                        # It waits a moment, and would open over the test that comes after this one
    app.update_ui(snapshot())
    del app.first_start.welcome
    app.boot.hide()
    QApplication.processEvents()
    return app


def run(app, *line):
    """A command as it comes in; what isn't text goes as JSON."""
    return app.commands.run([w if isinstance(w, str) else json.dumps(w) for w in line])


def turned(app):
    """Wait until the page that was asked for stands still. How long that takes depends on what else this machine does."""
    until = time.monotonic() + 5
    QTest.qWait(50)
    while app.stack.moving and time.monotonic() < until:
        QTest.qWait(20)


def main_tv(tmp_path, parent):
    """A TV remote that keeps its certificate in tmp_path."""
    from tvremote import TvRemote
    return TvRemote(parent, folder=str(tmp_path))


def put_devices(app, *devices):
    """As if these had just been found on the network."""
    app.cast._devices = {d.id: d for d in devices}
    app.cast._casts = {d.id: MagicMock() for d in devices}
    app.cast.changed.emit()


SPEAKER = Device('sp', "Kitchen", host="10.0.0.3", online=True, volume=50, app="Spotify", state="PLAYING",
                 title="A song with a name", artist="Someone", can_pause=True, can_skip=True)


class Finger:
    """Touches the window the way the screen does: at a point, whatever is there."""

    def __init__(self, app):
        self.app, self.at = app, QPoint()

    def _send(self, kind, buttons):
        spot = QPointF(self.at)
        target = getattr(self, '_target', None)
        if kind == QEvent.Type.MouseButtonPress:
            target = self._target = self.app.childAt(self.at) or self.app
        if target is None:
            return
        local = QPointF(target.mapFrom(self.app, self.at)) if target is not self.app else spot
        button = Qt.MouseButton.NoButton if kind == QEvent.Type.MouseMove else Qt.MouseButton.LeftButton
        QApplication.sendEvent(target, QMouseEvent(kind, local, QPointF(self.app.mapToGlobal(self.at)), button, buttons,
                                                   Qt.KeyboardModifier.NoModifier))

    def down(self, x, y):
        self.at = QPoint(int(x), int(y))
        self._send(QEvent.Type.MouseButtonPress, Qt.MouseButton.LeftButton)
        return self

    def to(self, x, y, steps=6, ms=8):
        start = self.at
        for i in range(1, steps + 1):
            self.at = QPoint(int(start.x() + (x - start.x()) * i / steps), int(start.y() + (y - start.y()) * i / steps))
            self._send(QEvent.Type.MouseMove, Qt.MouseButton.LeftButton)
            QTest.qWait(ms)
        return self

    def up(self):
        self._send(QEvent.Type.MouseButtonRelease, Qt.MouseButton.NoButton)
        return self

    def tap(self, x, y):
        self.down(x, y)
        self.up()
        return self
