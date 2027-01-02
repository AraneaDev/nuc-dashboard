"""The design and what came with it: readable text, touch sizes, page states, night mode, chart ranges, updates."""
import json
import os
import subprocess
import time
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QAbstractButton, QWidget

import theme
from agents import look
from approved import Approvals, Ask
from attention import Remark
from backup import Found as Backup
from backups import STUCK
from calendars import CalendarBook
from config import ConfigManager
from database import DatabaseManager
from finder import Found
from hearing import Hearing
from logic.coins import USUAL
from logic.system import SystemMonitor
from night import NightWatch, in_window
from orders import Orders
from orders import read as read_orders
from pagebook import MOST_IN_GROUP, MOST_OWN, PageBook, Refused
from photos import Photos
from rotation import Rotation
from ui import (
    ConfirmDialog,
    ContainerDialog,
    CryptoDetailDialog,
    LogDialog,
    NetworkInfoDetailDialog,
    NewsDetailDialog,
    ProcessDetailDialog,
    SettingsDialog,
    StorageDetailDialog,
    SystemControlDialog,
    SystemDetailDialog,
    WeatherDetailDialog,
)
from ui.alerts import AlertOverlay, Notices, is_urgent
from ui.board import (
    CONTROLS,
    LOGS,
    NEWS,
    PAGES,
    REMOTE,
    CalendarPage,
    ContainersPage,
    ControlsPage,
    HomePage,
    LogsPage,
    MarketsPage,
    NetworkPage,
    NewsPage,
    SystemPage,
)
from ui.board.kit import ICON_DIR, WEATHER_ICONS, LineChart, stale_note, weather_icon
from ui.board.night import NightScreen
from ui.dialogs import RemarkDialog
from ui.dialogs.agents import AgentsDialog
from ui.dialogs.arrange import ArrangeDialog, PageDialog
from ui.dialogs.backup import BackupDialog, RestoreDialog
from ui.dialogs.calendar import CalendarDialog, CalendarsDialog
from ui.dialogs.command import CommandDialog
from ui.dialogs.desk import NoteDialog, SitesDialog, TimerDialog
from ui.dialogs.find import PlaceDialog, StationDialog
from ui.dialogs.groups import GroupDialog
from ui.dialogs.music import MusicDialog
from ui.dialogs.orders import OrderDialog, OrdersDialog
from ui.dialogs.own import NewPageDialog, OwnPageDialog, UsageDialog, WidgetDialog
from ui.dialogs.photo import PhotoDialog
from ui.dialogs.voice import VoiceDialog

GB = 1024 ** 3
BIG_COIN = {'eur': 145133, 'eur_24h_change': -12.81, 'eur_24h_vol': 120.8e9, 'eur_market_cap': 908.5e9}
USAGE = [{'id': i, 'name': n, 'limits': [{'name': f"Week, model {k}", 'left': 40, 'resets': 2e9} for k in range(count)],
          'tokens': 4e6, 'tokens_about': "this week", 'at': 1, 'failed': False}
         for i, n, count in (('claude', "Claude", 2), ('codex', "Codex", 1), ('agy', "Antigravity", 4))]


def a_command(command, folders=(), said_yes=False, missing=""):
    asks, approvals = Ask(command, folders), Approvals()
    if said_yes:
        approvals.allow(asks)
    return CommandDialog(asks, approvals, missing)


def looked_into(found):
    """A remark with long words, and what a finder knows about it."""
    finder = MagicMock(state=lambda *_: found)
    return RemarkDialog(Remark('container:x', "A container with a long name stopped by itself", "It ended with code 137 after quite a while.", 'containers',
                               ('container', 'start', 'x'), "Start x", 'fault'), True, None, finder)


def watching(count, **more):
    """What the sheets about standing orders need of the window, with that many orders of the longest kind."""
    entries = [{'id': i + 1, 'name': f"{i}" + "W" * 59, 'command': "x" * 200, 'folders': [f"/mnt/{i}{'m' * 93}" for i in range(3)], 'every': "24h",
                'when': "is not " + "w" * 50, 'for': "24h", 'loud': True, **more} for i in range(count)]
    return SimpleNamespace(standing_orders=lambda: read_orders(entries), orders=Orders("/nonexistent/orders.json"), last_data=None, commands=None, show_command=None)


def test_a_command_stands_there_as_it_is(qapp):
    """JetBrains Mono makes one sign of <= by itself."""
    from styles import board_theme
    from ui.board.kit import code, lbl
    qapp.setStyleSheet(board_theme())
    try:
        def first(label):
            label.resize(200, 40)
            label.ensurePolished()
            return label.grab().toImage().copy(0, 0, label.fontMetrics().horizontalAdvance("<") - 1, 40)
        for text in ("<=", "!=", "->", "=="):
            alone = first(code(text[0]))
            assert first(code(text)) == alone, text
            assert first(lbl(text, "mono")) != alone, text
    finally:
        qapp.setStyleSheet("")


def backup_sheet(number):
    """With this many in a long folder, or None for one that doesn't answer."""
    found = Refused(STUCK) if number is None else [f"nucdash-nuc-3fa1-202701{i + 10}-041000.zip" for i in range(number)]
    kept = MagicMock(folder="/mnt/" + "a long folder/" * 8, made=1.0, weekly=True, has_password=bool(number), busy=False, there=lambda then: then(found))
    dialog = BackupDialog(kept, None, None)
    dialog._show("Made. Left out, as there is no password: calendars, paired phones, the PIN, the phone app's certificate, the pairing with TVs.")
    return dialog


def restore_sheet(found=True, **more):
    """One with everything in it, or None for one that is damaged."""
    many = {'config.json': json.dumps({'ui': {'own': [{}] * 8}, 'assistant': {'orders': [{}] * 9}}), 'desk.json': '{"note": "x"}', 'pin.json': "{}",
            'reminders.json': json.dumps({'reminders': [{}] * 30}), 'memory.json': json.dumps({'lines': ["x"] * 20}), 'certs/cert.pem': "", 'tv-cert.pem': "",
            'calendars.json': json.dumps({'calendars': [{}] * 6}), 'devices.json': json.dumps([{}] * 9), **{f"photos/phone-{i}.jpg": "" for i in range(90)}}
    there = Backup(0.0, "1", {k: v.encode() for k, v in many.items()}, **more) if found else Refused("This backup is damaged, or isn't one.")
    return RestoreDialog("nucdash-nuc-20270103-041000.zip", lambda _password, then: then(there))


def own_pages(count):
    book = PageBook(ConfigManager())
    for i in range(count):
        book.add(f"Own {i}", 'quarters', ['usage', 'clock'])
    return book


def grouped_pages(main='home'):
    book = own_pages(MOST_OWN)
    book.set_main(main)
    book.rename_group('server', "WWWWWWWWWWWWW0")
    for i, page in enumerate(('news', 'calendar', 'own-0'), 1):
        book.add_group(f"WWWWWWWWWWWWW{i}", [page])
    book.set_group('ai', None)          # 15 names in the bar itself, as many as there can be
    return book


def one_full_group():
    book = own_pages(MOST_OWN)
    for page in [p for p in book.ids if p not in ('home', *book.groups[0].pages)][-(MOST_IN_GROUP - 6):]:
        book.set_group(page, 'server')
    assert len(book.groups[0].pages) == MOST_IN_GROUP
    return book


def ten_sites():
    config = ConfigManager()
    config.set_nested('sites', 'list', value=[f"A website with a name {i} https://site{i}.example.org" for i in range(10)])
    return config


AGENTS = [{'id': i, 'name': n} for i, n in (('claude', "Claude"), ('codex', "Codex"), ('antigravity', "Antigravity"))]


def six_calendars():
    book = CalendarBook("")
    book._save = lambda calendars, agents: setattr(book, '_calendars', calendars)
    for i in range(6):
        book.add(f"Calendar with name {i}", f"https://example.org/{i}.ics")
    return book


ALL_PAGES = [HomePage, SystemPage, ContainersPage, NetworkPage, MarketsPage, NewsPage, LogsPage, CalendarPage, ControlsPage]


def snapshot(**extra) -> dict:
    now = time.time()
    data = {
        'cpu': 12, 'ram': {'total': 32 * GB, 'available': 28 * GB, 'percent': 12}, 'disk': {'percent': 20},
        'cpu_history': [1, 2, 3], 'ram_history': [4, 5, 6], 'net_download_history': [1e5, 2e5],
        'net_upload_history': [1e4, 2e4], 'temp': [47], 'uptime': 90000, 'ping': True, 'services': {'docker': True},
        'containers': [{'id': 'a', 'name': 'web-1', 'image': 'x', 'status': 'running', 'cpu_perc': 1, 'mem_usage': 1e6}],
        'news': [{'title': 'One', 'link': 'l1', 'published': now}, {'title': 'Two', 'link': 'l2', 'published': now - 9}],
        'crypto': {'bitcoin': {'eur': 50000, 'eur_24h_change': 1.5, 'eur_24h_vol': 1e9}}, 'fx': {'usd': 1.1},
        'system_logs': [{'timestamp': datetime.now(), 'level': 'INFO', 'source': 'cron', 'message': 'hi'}],
        'updated_at': {'crypto': now, 'news': now}, 'updates': {'count': 3, 'reboot': False},
    }
    data.update(extra)
    return data


def luminance(color: str) -> float:
    c = QColor(color)
    parts = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in (c.redF(), c.greenF(), c.blueF())]
    return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]


def a_library(folders):
    """Somebody's own music, not looked at yet."""
    from music import Library
    config = ConfigManager()
    config.set_nested('music', 'enabled', value=True)
    config.set_nested('music', 'folders', value=[f"A name as long as fits, {i} /mnt/somewhere/on/a/drive/with/a/long/path/{i}" for i in range(folders)])
    return Library(config)


def a_voice(engine):
    """A voice that isn't there yet."""
    from voice import Voice
    config = ConfigManager()
    config.set_nested('voice', 'engine', value=engine)
    return Voice(config, None, lambda: False, None)


class TestReadability:
    @pytest.mark.parametrize("name", ["TEXT", "LIGHT", "MUTED", "DIM", "MINT", "VIOLET_TEXT", "WARN", "FAULT", "FAULT_TEXT"])
    def test_text_colours_reach_4_5_to_1_on_a_dialog(self, name):
        light, dark = luminance(getattr(theme, name)), luminance(theme.SHEET)
        assert (light + 0.05) / (dark + 0.05) >= 4.5

    @pytest.mark.parametrize("page_cls", ALL_PAGES)
    def test_everything_tappable_is_at_least_9_mm_high(self, qapp, page_cls):
        from styles import board_theme
        page = page_cls()
        page.setStyleSheet(board_theme())
        page.resize(1280, 660)
        page.update_data(snapshot())
        page.show()
        qapp.processEvents()
        for b in page.findChildren(QAbstractButton):
            if b.isVisible():
                assert b.height() >= theme.TOUCH, b.text()


class TestDrawing:
    def test_every_weather_code_has_an_icon(self):
        for codes, _ in WEATHER_ICONS:
            for code in codes:
                assert os.path.exists(os.path.join(ICON_DIR, weather_icon(code) + ".svg"))
        assert weather_icon(0, night=True) == "night"
        assert weather_icon(None) == "cloud"

    def test_chart_draws_gaps_and_empty_history(self, qapp):
        chart = LineChart()
        chart.resize(400, 200)
        for values in ([], [None] * 5, [1, None, 3, 4, None], [None, 2], [-1, -2]):
            chart.set_series([(values, theme.MINT, True)])
            chart.grab()


class TestPageStates:
    @pytest.mark.parametrize("page_cls", ALL_PAGES)
    def test_pages_accept_an_empty_first_snapshot(self, qapp, page_cls):
        page = page_cls()
        page.update_data({})
        page.grab()

    def test_containers_explain_why_the_list_is_empty(self, qapp):
        page = ContainersPage()
        page.update_data(snapshot(containers=[], services={'docker': False}))
        assert page.empty.text() == "Docker is not running"
        page.update_data(snapshot(containers=[]))
        assert page.empty.text() == "No containers here"
        page.update_data(snapshot())
        assert page.empty.isHidden() and not page.scroll.isHidden()

    def test_a_hundred_containers(self, qapp):
        page = ContainersPage()
        many = [{'id': str(i), 'name': f'group{i // 5}-{"x" * 200}-{i}', 'status': 'running'} for i in range(100)]
        page.update_data(snapshot(containers=many))
        assert len(page._rows) == 100

    def test_stale_only_after_several_missed_refreshes(self):
        now = time.time()
        assert stale_note({'updated_at': {'crypto': now - 400}}, 'crypto') == ""
        assert stale_note({'updated_at': {'crypto': now - 3 * 3600}}, 'crypto').startswith("Last updated")
        assert stale_note({}, 'crypto') == ""

    def test_markets_mark_old_prices(self, qapp):
        page = MarketsPage()
        page.update_data(snapshot(updated_at={'crypto': time.time() - 7200}))
        assert page.note.text().startswith("Last updated")

    def test_markup_in_headlines_is_shown_as_text(self, qapp):
        page = NewsPage()
        page.update_data(snapshot(news=[{'title': '<b>x</b>', 'link': 'l', 'published': 1}] * 2))
        page.grab()

    def test_controls_show_updates_and_a_needed_reboot(self, qapp):
        page = ControlsPage()
        page.update_data(snapshot(updates={'count': 14, 'reboot': True}))
        assert page.state.text() == "14 updates waiting, reboot needed"
        page.update_data(snapshot(updates={'count': 0, 'reboot': False}))
        assert page.state.text() == "Up to date"
        page.update_data(snapshot(updates={}))
        assert page.state.text() == "Controls"


class TestChartRanges:
    @pytest.mark.parametrize("page_cls", [SystemPage, NetworkPage])
    def test_picking_a_range_asks_for_history_and_keeps_it(self, qapp, page_cls):
        page, asked = page_cls(), []
        page.history_requested.connect(asked.append)
        page.update_data(snapshot())
        page.ranges._pick(1)
        assert asked == [24] and page.chart._series == []
        buckets = {k: [1, None, 2] for k in ('cpu', 'ram', 'download', 'upload')}
        page.set_history(168, buckets)  # An answer to an earlier question
        assert page.chart._series == []
        page.set_history(24, buckets)
        page.update_data(snapshot())    # Live data must not replace the day view
        assert page.chart._series[0][0] == [1, None, 2]
        page.ranges._pick(0)
        assert len(page.chart._series[0][0]) != 3 or page.chart._series[0][0] != [1, None, 2]

    def test_buckets_average_and_leave_gaps(self, tmp_path):
        db = DatabaseManager(str(tmp_path / "dashboard.db"))
        conn = db._get_connection()
        for minutes, cpu in ((90, 10), (91, 30), (5, 50)):
            conn.execute("INSERT INTO system_metrics (timestamp, cpu_percent, ram_percent, disk_percent, temp_cores,"
                         " upload_speed, download_speed) VALUES (datetime('now', ?), ?, 1, 1, '[40, 60]', 1, 2)",
                         (f"-{minutes} minutes", cpu))
        conn.commit()
        series = db.get_metrics_buckets(24, 24)
        assert series['cpu'][-1] == 50 and series['cpu'][-2] == 20
        assert series['temp'][-1] == 60
        assert series['cpu'][:-2] == [None] * 22
        db.close()
        DatabaseManager._instance = None


class TestPendingUpdates:
    def test_counts_what_apt_would_install(self):
        out = "Reading lists\nInst a [1] (2 x)\nInst b [1] (2 x)\nConf a (2 x)\n"
        with patch('logic.system.subprocess.run', return_value=SimpleNamespace(returncode=0, stdout=out)), \
                patch('logic.system.os.path.exists', return_value=True):
            assert SystemMonitor.get_pending_updates(MagicMock()) == {'count': 2, 'reboot': True}

    def test_unknown_when_apt_fails(self):
        with patch('logic.system.subprocess.run', side_effect=subprocess.TimeoutExpired('apt-get', 60)):
            assert SystemMonitor.get_pending_updates(MagicMock())['count'] is None


class TestNight:
    def test_window_past_midnight(self):
        assert [h for h in range(24) if in_window(h, 23, 7)] == [0, 1, 2, 3, 4, 5, 6, 23]
        assert in_window(13, 12, 14) and not in_window(14, 12, 14)
        assert not in_window(5, 5, 5)

    def test_dark_only_at_night_after_ten_idle_minutes(self):
        now = [time.mktime((2026, 1, 1, 22, 50, 0, 0, 0, -1))]
        settings = {}
        watch = NightWatch(lambda: settings, clock=lambda: now[0])
        now[0] += 9 * 60
        assert not watch.is_dark()     # 22:59
        now[0] += 2 * 60
        assert watch.is_dark()         # 23:01, idle for 11 minutes
        watch.touch()
        assert not watch.is_dark()
        now[0] += 10 * 60
        assert watch.is_dark()
        settings['enabled'] = False
        assert not watch.is_dark()
        settings['enabled'] = True
        now[0] += 8 * 3600
        assert not watch.is_dark()     # Morning

    def test_urgent_alerts(self):
        assert is_urgent("SERVICE DOWN: SSH") and is_urgent("DISK FULL: 95.0%") and is_urgent("HIGH CPU TEMP: 92.0C")
        assert not is_urgent("HIGH CPU LOAD: 95.0%")


@pytest.fixture
def window(qapp):
    """The parts of the main window that night mode and rotation touch."""
    from main import DashboardApp

    class Window(QWidget):
        _check_night, _wake = DashboardApp._check_night, DashboardApp._wake
        handle_alert, tell = DashboardApp.handle_alert, DashboardApp.tell
        _woken = DashboardApp._woken

    w = Window()
    w.resize(1280, 720)
    w.dark = False
    w.night = SimpleNamespace(is_dark=lambda: w.dark, touch=lambda: setattr(w, 'dark', False))
    w._night_screen, w._last_data = None, None
    w.assistant = MagicMock()
    w.config = ConfigManager()
    w.book = PageBook(w.config)
    w.notices = Notices(w)
    w.alert_overlay = AlertOverlay(w, w.notices)
    w.stack = MagicMock(order=list(range(len(PAGES))))
    w.backdrop = QWidget(w)
    w.rotation = Rotation(w.book, w.config, w.stack, lambda: bool(w._night_screen), w)
    w.show()
    return w


class TestMainWindow:
    def test_rotation_passes_over_logs(self, window):
        seen = []
        window.stack.slide_to.side_effect = lambda i, _d: seen.append(i)
        for current in range(len(PAGES)):
            window.stack.currentIndex.return_value = current
            window.rotation.turn()
        assert not {LOGS, REMOTE, CONTROLS} & set(seen)
        assert seen == [5, 5, 9, 9, 9, 6, 2, 9, 9, 0, 9]

    def test_rotation_follows_your_order_and_can_be_paused(self, window):
        window.book.set_order(['logs', 'news'])
        window.stack.currentIndex.return_value = 0
        window.rotation.turn()
        window.stack.slide_to.assert_called_once_with(NEWS, 'left')
        window.rotation.pause(True)
        window.rotation.turn()
        window.stack.slide_to.assert_called_once()

    def test_news_stays_longest_and_a_touch_holds_the_page(self, window):
        minutes = lambda: window.rotation.timer.interval() / 60_000
        window.stack.currentIndex.return_value = NEWS - 1
        window.rotation.turn()
        assert minutes() == 10
        window.stack.currentIndex.return_value = NEWS
        window.rotation.turn()
        assert minutes() == 1
        window.rotation.hold()
        assert minutes() == 60 and window.rotation.held
        window.rotation.turn()  # The hour is over
        assert minutes() == 1 and not window.rotation.held
        window.stack.slide_to.assert_called_with(0, 'left')   # Back to the main page

    def test_night_screen_covers_and_a_touch_wakes(self, window):
        window.dark = True
        window._check_night()
        screen = window._night_screen
        assert isinstance(screen, NightScreen) and screen.geometry() == window.rect()
        window.rotation.turn()
        window.stack.slide_to.assert_not_called()
        screen.woken.emit()
        assert window._night_screen is None and screen.isHidden()

    def test_alerts_in_the_dark_go_to_the_dark_screen(self, window):
        window.dark = True
        window._check_night()
        window.assistant.went_dark.assert_called_once()
        window.handle_alert("SERVICE DOWN: SSH", None)
        assert not window.alert_overlay.showing
        window.assistant.hear.assert_called_once_with("SERVICE DOWN: SSH")
        assert [n.text for n in window.notices.all()] == ["SSH has stopped"]
        window._night_screen.woken.emit()
        window.assistant.after_waking.assert_called_once()
        window.handle_alert("SERVICE DOWN: SSH", None)
        assert window.alert_overlay.showing


class TestDialogs:
    @pytest.mark.parametrize("make", [
        lambda: ConfirmDialog("Reboot?", "Really", "Reboot"),
        lambda: LogDialog("Logs for web", "ok\nERROR bad\nfine"),
        lambda: LogDialog("Entry", ""),
        lambda: ContainerDialog({'name': 'web', 'status': 'running', 'mem_usage': 1e6}),
        lambda: ContainerDialog({'name': 'db', 'status': 'exited'}),
        lambda: SystemControlDialog(MagicMock()),
        lambda: SystemDetailDialog({}),
        lambda: StorageDetailDialog([{'mountpoint': '/', 'percent': 91, 'total': 100 * GB, 'free': 9 * GB}]),
        lambda: ProcessDetailDialog([{'name': 'a' * 90, 'cpu_percent': None, 'pid': 1, 'cmdline_str': '<b>x</b>'}]),
        lambda: NetworkInfoDetailDialog({}),
        lambda: NetworkInfoDetailDialog({'listening_ports': [{'port': 22, 'process': None}], 'interfaces': [{'name': 'eno1'}],
                                         'connection_stats': {'ESTABLISHED': 2, 'top_remotes': [('10.0.0', 3)]}}),
        lambda: CryptoDetailDialog({}),
        lambda: CryptoDetailDialog({'crypto': {'nexo': {'eur': 0.5, 'eur_24h_change': -1}}, 'coins': ('nexo',), 'coin_histories': {'nexo': [1, 2]}}),
        lambda: NewsDetailDialog({'title': 'T', 'summary': '<p>a &amp; b</p>', 'published': 1}),
        lambda: WeatherDetailDialog({}),
    ])
    def test_opens_and_paints(self, qapp, make):
        dialog = make()
        dialog.show()
        qapp.processEvents()
        dialog.grab()
        for b in dialog.findChildren(QAbstractButton):
            if b.isVisible():
                assert b.height() >= theme.TOUCH, b.text()
        dialog.close()

    @pytest.mark.parametrize("size", ["normal", "large"])
    @pytest.mark.parametrize("make", [
        lambda: a_command("w" * 200, tuple(f"/mnt/{i}{'m' * 94}" for i in range(3))),
        lambda: a_command("w" * 200, tuple(f"/mnt/{i}{'m' * 94}" for i in range(3)), said_yes=True, missing="The sandbox didn't start."),
        lambda: a_command("w" * 200, tuple(f"/mnt/{i}{'m' * 93}\u0430" for i in range(3)), missing="The sandbox didn't start."),
        lambda: a_command("uptime -p"),
        lambda: OrdersDialog(watching(0)), lambda: OrdersDialog(watching(1)), lambda: OrdersDialog(watching(10)), lambda: OrderDialog(watching(1), 1),
        lambda: OrderDialog(watching(1, when="nonsense"), 1),
        lambda: looked_into(None), lambda: looked_into(Found("x", 0)), lambda: looked_into(Found("x", 0, False, 0)),
        lambda: looked_into(Found("x", 0, False, 0, "The folder Backups grew " * 12, True, ('container', 'start', "w" * 30), "Restart " + "w" * 20)),
        lambda: ConfirmDialog("Reboot the server?", "Everything on this machine goes offline for a few minutes.", "Reboot now"),
        lambda: ContainerDialog({'name': 'web', 'image': 'x' * 200, 'status': 'running', 'mem_usage': 1e6}),
        lambda: SystemControlDialog(MagicMock()),
        lambda: SystemDetailDialog({'extended': {'cpu_per_core': [50] * 32, 'swap': {'total': 8 * GB, 'used': GB, 'percent': 12}}}),
        lambda: StorageDetailDialog([{'mountpoint': f'/{i}', 'percent': 9, 'total': GB, 'free': GB} for i in range(4)]),
        lambda: ProcessDetailDialog([{'name': f'p{i}' * 30, 'cpu_percent': i, 'pid': i, 'cmdline_str': 'x ' * 900} for i in range(30)]),
        lambda: NetworkInfoDetailDialog({'listening_ports': [{'port': p, 'address': a} for p in range(22) for a in ('::', '0.0.0.0')],
                                         'interfaces': [{'name': f'veth{i}'} for i in range(10)],
                                         'connection_stats': {'top_remotes': [('10.0.0', 3)] * 5}}),
        lambda: CryptoDetailDialog({'coin_histories': {coin: [1, 2] for coin in USUAL}, 'eurusd_history': [1, 2]}),
        lambda: CryptoDetailDialog({'crypto': {k: dict(BIG_COIN)
                                               for k in USUAL}, 'fx': {'usd': 1.07}, 'eurusd_history': [1.1]}),
        lambda: WeatherDetailDialog({'daily': {'time': [f'2026-12-0{i}' for i in range(1, 8)]}}),
        lambda: SettingsDialog(ConfigManager()),
        lambda: ArrangeDialog(PageBook(ConfigManager()), ['cpu', 'ram', 'disk', 'heat']),
        lambda: PageDialog(PageBook(ConfigManager()), 'home'),
        lambda: PageDialog(PageBook(ConfigManager()), 'news'),
        lambda: ArrangeDialog(own_pages(MOST_OWN), ['cpu', 'ram', 'disk', 'heat']),
        lambda: PageDialog(own_pages(1), 'own-0'),
        lambda: ArrangeDialog(grouped_pages(), ['cpu', 'ram', 'disk', 'heat']),
        lambda: ArrangeDialog(one_full_group(), ['cpu', 'ram', 'disk', 'heat']),
        lambda: PageDialog(grouped_pages(), 'own-0'),
        lambda: PageDialog(grouped_pages('own-0'), 'own-0'),
        lambda: GroupDialog(grouped_pages()),
        lambda: GroupDialog(grouped_pages(), 'wwwwwwwwwwwww1'),
        lambda: OwnPageDialog(own_pages(0)),
        lambda: NewPageDialog(own_pages(0), {}),
        lambda: WidgetDialog('clock', {}),
        lambda: UsageDialog(USAGE),
        lambda: TimerDialog(MagicMock(state='idle', snapshot=lambda: {'timer': {'state': 'idle', 'length': 0, 'ends': 0, 'left': 0}})),
        lambda: NoteDialog(MagicMock(note="word " * 80)),
        lambda: SitesDialog(ten_sites(), {}),
        lambda: CalendarDialog({'calendars': [], 'events': []}),
        lambda: CalendarsDialog(CalendarBook(""), AGENTS, {}),
        lambda: CalendarsDialog(six_calendars(), AGENTS, {}),
        lambda: PhotoDialog(Photos("")),
        lambda: VoiceDialog(a_voice('kokoro'), ConfigManager(), None, None, Hearing(ConfigManager(), None)),
        lambda: VoiceDialog(a_voice('server'), ConfigManager(), None, None, Hearing(ConfigManager(), None)),
        lambda: MusicDialog(a_library(0), ConfigManager(), None, None),
        lambda: MusicDialog(a_library(6), ConfigManager(), None, None),
        lambda: backup_sheet(0), lambda: backup_sheet(9), lambda: backup_sheet(None),
        lambda: restore_sheet(locked=True, left_out=["calendars", "paired phones", "the PIN", "the phone app's certificate", "logins inside addresses"]),
        lambda: restore_sheet(None),
        lambda: PlaceDialog(None, None),
        lambda: StationDialog(None, None),
        lambda: AgentsDialog(lambda then: then(look(where=lambda _: None))),
    ])
    def test_fits_the_screen_without_scrolling(self, qapp, make, size):
        from styles import board_theme
        theme.set_text_size(size)
        qapp.setStyleSheet(board_theme())
        try:
            dialog = make()
            dialog.show()
            tabs = getattr(dialog, 'tabs', None)
            for i in range(tabs.count() if tabs else 1):
                if tabs:
                    tabs.setCurrentIndex(i)
                qapp.processEvents()
                assert dialog.rect().contains(dialog.panel.geometry())
                assert dialog.turner.isHidden(), tabs and tabs.tabText(i)
                if tabs:
                    assert tabs.minimumSizeHint().height() <= tabs.height(), f"{tabs.tabText(i)} is cut off"
                assert dialog.body.width() <= dialog.scroll_area.viewport().width(), "wider than the sheet"
            dialog.close()
        finally:
            theme.set_text_size("normal")
            qapp.setStyleSheet("")

    def test_a_long_log_can_be_turned_by_the_page(self, qapp, qtbot):
        dialog = LogDialog("Logs for web", "\n".join(f"line {i}" for i in range(200)))
        dialog.show()
        bar = dialog.scroll_area.verticalScrollBar()
        qtbot.waitUntil(lambda: bar.maximum() > 0 and bar.value() == bar.maximum())   # It opens at the newest line
        assert dialog.turner.isVisible() and not dialog.turner.down.isEnabled()
        dialog.turner.up.click()
        qtbot.waitUntil(lambda: dialog.turner.down.isEnabled() and bar.value() < bar.maximum() - 300)

    def test_a_port_shows_once_with_who_can_reach_it(self):
        from ui.dialogs.network import address, merged, reach
        ports = merged([{'port': 22, 'address': '0.0.0.0', 'service': 'ssh'}, {'port': 22, 'address': '::'},
                        {'port': 5433, 'address': '127.0.0.1', 'service': 'port-5433'}])
        assert [(p['port'], p['name'], reach(p['addresses'])) for p in ports] == [
            (22, 'ssh', "Everyone"), (5433, '', "This machine")]
        assert reach(['192.168.0.5', 'fe80::1']) == '192.168.0.5'
        assert address({'addresses': [{'ip': 'fe80::1'}, {'ip': '10.0.0.2'}]}) == '10.0.0.2'
        assert address({'addresses': [{'ip': 'fe80::1'}]}) == address({}) == "–"

    def test_tapping_a_process_shows_what_it_does(self, qapp):
        dialog = ProcessDetailDialog([{'name': 'a', 'cpu_percent': 5, 'cmdline_str': 'run a'},
                                      {'name': 'b', 'cpu_percent': 1, 'cmdline_str': 'run  b\n--now'}])
        assert dialog.command.text() == 'run a'
        dialog.rows[1].clicked.emit()
        assert dialog.command.text() == 'run b --now'

    def test_log_problems_only(self, qapp):
        dialog = LogDialog("Logs for web", "ok\nERROR bad\nfine")
        dialog._problems.setChecked(True)
        assert dialog._log_label.text() == "ERROR bad"

    def test_power_buttons_ask_first(self, qapp):
        control = MagicMock()
        dialog = SystemControlDialog(control)
        with patch('ui.dialogs.system.ask', return_value=False):
            dialog.reboot()
            dialog.shutdown()
            dialog.restart_net()
        assert not control.method_calls
        with patch('ui.dialogs.system.ask', return_value=True):
            dialog.reboot()
        control.reboot.assert_called_once()

    def test_night_settings_are_saved(self, qapp, tmp_path):
        ConfigManager.reset_instance()
        config = ConfigManager(str(tmp_path / "c.json"))
        dialog = SettingsDialog(config)
        assert dialog.night_switch.isChecked() and dialog.night_start_spin.value() == 23
        dialog.night_start_spin.setValue(22)
        dialog.night_switch.setChecked(False)
        dialog.save_settings()
        assert config.get('night') == {'enabled': False, 'start': 22, 'end': 7, 'idle_minutes': 10}
        ConfigManager.reset_instance()


# -- shutting down ----------------------------------------------------------------
def test_threads_are_never_terminated():
    """A Python thread killed while holding the interpreter lock freezes the process."""
    source = "".join(p.read_text() for p in (Path(__file__).parent.parent / 'src').rglob('*.py'))
    assert '.terminate()' not in source


def test_phone_state_carries_updates_and_weather_icons():
    from api_server import RemoteBridge
    from phone_state import build_state
    data = {
        'updates': {'count': 14, 'reboot': True},
        'weather': {'current_weather': {'temperature': 3, 'weathercode': 0, 'is_day': 0},
                    'daily': {'time': ['2026-12-27', '2026-12-28'], 'weathercode': [0, 63],
                              'temperature_2m_max': [5, 6], 'temperature_2m_min': [1, 2]}},
    }
    state = build_state(data, RemoteBridge())
    assert state['system']['updates'] == "14 updates waiting, reboot needed to finish earlier ones"
    assert state['weather']['icon'] == 'night'
    assert state['weather']['days'][0]['icon'] == 'rain'


def test_charts_start_where_recording_started():
    from ui.board.kit import since_start
    assert since_start([0.0, 0.0, 5.0, 0.0]) == [None, None, 5.0, 0.0]
    assert since_start([0.0, 0.0]) == [None, None] and since_start(None) == []


def test_service_names_keep_their_capitals():
    from ui.alerts import friendly_alert
    assert friendly_alert("SERVICE DOWN: SSH") == "SSH has stopped"
    assert friendly_alert("SERVICE DOWN: docker") == "Docker has stopped"


class TestNewsPace:
    STORIES = [{'title': f"Story {i}", 'link': str(i), 'topic': 'tech'} for i in range(5)]

    @pytest.fixture
    def page(self, qapp):
        from ui.board import NewsPage
        page = NewsPage()
        page.set_pace(1000, 5000)
        page.update_data({'news': self.STORIES})
        return page

    @staticmethod
    def wait(page, ms):
        for _ in range(ms // page._timer.interval()):
            page._tick()

    def test_a_picked_story_stays_and_then_stories_move_on_again(self, page):
        self.wait(page, 1000)
        assert page.story['link'] == '1'
        page.upcoming[1].clicked.emit()
        self.wait(page, 4800)
        assert page.story['link'] == '3'
        self.wait(page, 200)
        assert page.story['link'] == '4'
        self.wait(page, 1000)
        assert page.story['link'] == '0'

    def test_a_refresh_does_not_take_a_picked_story_away(self, page):
        page.pick(2)
        page.update_data({'news': self.STORIES[3:]})
        assert page.story['link'] == '2'


def test_nothing_on_the_kiosk_opens_another_program():
    source = "".join(p.read_text() for p in (Path(__file__).parent.parent / 'src').rglob('*.py'))
    assert not [name for name in ('QDesktopServices', 'webbrowser', 'xdg-open') if name in source]


def test_only_the_words_open_a_story(qapp, qtbot):
    from PyQt6.QtCore import QPoint, Qt
    page = NewsPage()
    page.resize(1280, 656)
    page.show()
    page.update_data({'news': [{'title': "A story", 'summary': "What happened.", 'link': "x", 'topic': 'tech'}]})
    qtbot.wait(20)
    opened = []
    page.article_clicked.connect(opened.append)
    qtbot.mouseClick(page, Qt.MouseButton.LeftButton, pos=QPoint(600, 120))  # The photo
    assert not opened and not page._held
    qtbot.mouseClick(page.words, Qt.MouseButton.LeftButton)
    assert len(opened) == 1 and page._held
