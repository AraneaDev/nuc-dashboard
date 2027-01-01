"""Things that once went wrong on the pages and sheets, so they don't come back."""
import os
import subprocess
import sys
import time
from unittest.mock import MagicMock, patch

import pytest
from PyQt6.QtCore import QByteArray, QObject, QPoint, QPointF, Qt, pyqtSignal
from PyQt6.QtGui import QFont
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from commands import Commands
from pagebook import Refused
from phone_state import _state_of_weather
from tests.app import make_app, snapshot
from tests.test_touch import app, finger, settle, sheet  # noqa: F401
from theme import FONT
from ui.board import HomePage, NavRail, NetworkPage, NewsPage, SystemPage
from ui.board import news as news_module
from ui.board.controls import VolumeBar
from ui.board.hours import HourChart
from ui.board.news import Pictures, fit_lines
from ui.board.tvpanel import TvPanel
from ui.dialogs import CalendarsDialog, NoteDialog, SettingsDialog, SitesDialog
from ui.dialogs.arrange import GROUP_ROW, ArrangeDialog, PageDialog
from ui.dialogs.groups import GroupDialog
from ui.lock import PinDialog

GAPS = {'current_weather': {'temperature': 3, 'weathercode': 1},
        'daily': {'time': ['2026-01-01', '2026-01-02'], 'temperature_2m_max': [1, None], 'temperature_2m_min': [1, None]}}


def test_emoji_do_not_break_words(qapp):
    """Qt counts them as two characters."""
    font = QFont(FONT)
    font.setPixelSize(20)
    text = "😀😀😀😀 hello there my good friends, buy milk and bread"
    lines = fit_lines(font, text, 200, 10)
    assert len(lines) > 1 and " ".join(lines) == text


def test_tapping_an_empty_story_waits_for_the_news(qapp):
    page = NewsPage()
    page.upcoming[0].clicked.emit()
    for title in ("First", "Second"):
        page.update_data({'news': [{'link': title, 'title': title}]})
    assert page.story['title'] in ("First", "Second")


@pytest.mark.parametrize("away", [lambda bar: bar.hide(), lambda bar: bar.setEnabled(False)])
def test_a_volume_bar_that_goes_away_under_a_finger_lets_go(qapp, away):
    bar = VolumeBar()
    bar.resize(400, 64)
    bar.show()
    QTest.mousePress(bar, Qt.MouseButton.LeftButton, pos=QPoint(200, 30))
    away(bar)
    bar.show()
    bar.setEnabled(True)
    bar.set_value(7)
    assert bar._value == 7 and not bar._pace.isActive()


def test_a_forecast_with_gaps(qapp):
    page = HomePage()
    page.update_data({'weather': GAPS})
    assert page._days[0].temps.text() == "– –"
    day, = _state_of_weather(GAPS)['days']
    assert (day['hi'], day['lo'], day['rain']) == ("–", "–", "")


def test_an_hour_without_temperature_keeps_the_rain_in_place(qapp):
    chart = HourChart()
    chart.set_hours([None, 4, None, 6], [0, 10, 20, 30], 8)
    assert chart._temps == [4, 4, 4, 6]
    chart.set_hours([None, None], [0, 10], 8)
    chart.resize(300, 100)
    chart.grab()


def test_a_failed_speed_test_stays_on_the_page(qapp):
    page = NetworkPage()
    page.update_speedtest_results(90, 20, 5)
    page.set_speedtest_running()
    page.update_speedtest_results(0, 0, 0)
    page.update_data({})
    assert "failed" in page.test_detail.text()


def test_heat_follows_the_settings(qapp):
    """The same limit as on Home, and a dash without a sensor."""
    page = SystemPage(thresholds_provider=lambda: {'temp_threshold': 60})
    page.update_data({})
    assert page.temp.value.text() == "–"
    page.temp.show_value = MagicMock()
    for temp, tone in ((59, None), (60, 'warn')):
        page.update_data({'temp': [temp]})
        page.temp.show_value.assert_called_with(f"{temp}°", tone)


def test_names_that_do_not_fit_the_bar_cannot_be_held(qapp):
    rail, asked = NavRail(["Containers page"] * 13), []
    rail.resize(1280, 64)
    rail.set_clock("Mon 12:00", True)
    rail.set_status('rise')
    rail.grab()
    rail.arrange_wanted.connect(lambda: asked.append(1))
    rail.on_hold(QPointF(rail.mapToGlobal(QPoint(1200, 30))))
    assert asked == []


def test_a_refused_tv_code_stays_on_the_panel(qapp):
    """The page opens the panel again every two seconds."""
    class Tv(QObject):
        ready, code_wanted, code_refused = pyqtSignal(str), pyqtSignal(str), pyqtSignal(str)
        failed = pyqtSignal(str, str)
        open, enter_code = MagicMock(), MagicMock()

    tv = Tv()
    panel = TvPanel(tv)
    for _ in range(4):
        panel.open('tv')
    tv.code_wanted.emit('tv')
    tv.code_refused.emit('tv')
    said = panel.message.text()
    panel.open('tv')
    assert tv.open.call_count == 1 and said and panel.message.text() == said


def test_a_picture_that_failed_is_asked_for_again(qapp, monkeypatch):
    class Reply(QObject):
        finished = pyqtSignal()

        def readAll(self):
            return QByteArray()

    replies, now = [], time.monotonic()
    manager = MagicMock()
    manager.get.side_effect = lambda _request: replies.append(Reply()) or replies[-1]
    monkeypatch.setattr(news_module, 'get_network_manager', lambda: manager)
    pictures = Pictures(lambda: None)
    pictures.get("http://example.com/a.jpg")
    replies[0].finished.emit()
    pictures.get("http://example.com/a.jpg")
    assert len(replies) == 1
    monkeypatch.setattr(time, 'monotonic', lambda: now + 3600)
    pictures.get("http://example.com/a.jpg")
    assert len(replies) == 2


# -- sheets ----------------------------------------------------------------------
def test_a_fifth_tap_does_not_set_the_pin(app):
    """The fifth tap comes before the fourth is dealt with; a new PIN is still typed twice."""
    d = PinDialog(app.pin, app, new=True)
    d.open()
    for c in "12344":
        d.pad._press(c)
    QTest.qWait(300)
    assert not app.pin.is_set


def test_moved_pages_leave_no_old_rows(app):
    d = ArrangeDialog(app.book, ['cpu', 'ram', 'disk', 'containers'], app)
    d.open()
    settle(app)
    old = dict(d.rows)
    order = list(app.book.order)
    d._moved([order[0], order[2], order[1], order[3], GROUP_ROW + 'server', 'calendar'])
    assert app.book.order == [order[0], order[2], order[1], *order[3:]]
    inside = list(app.book.groups[0].pages)
    d._moved_inside(inside[::-1])
    assert list(app.book.groups[0].pages) == inside[::-1] == d.group_grid.keys
    assert d.rows['news'] is not old['news']
    assert not old['news'].isVisible()


def test_groups_by_touch(app, monkeypatch):
    d = ArrangeDialog(app.book, ['cpu', 'ram', 'disk', 'containers'], app)
    d.open()
    reading = app.book.add_group("Reading")
    d._changed()
    assert set(d.group_chips) == {'server', reading}
    sheet = PageDialog(app.book, 'news', app)
    sheet.changed.connect(d._changed)
    sheet.group_chips[reading].click()
    assert app.book.group_of('news').id == reading and sheet.group_chips[reading].isChecked()
    assert GROUP_ROW + reading in d.grid.keys and 'news' not in d.grid.keys
    d.choose_group(reading)
    assert d.group_grid.keys == ['news']
    sheet.group_chips[None].click()
    assert app.book.group_of('news') is None and d.group_grid.keys == []
    monkeypatch.setattr('ui.dialogs.groups.ask', lambda *a: True)
    edit = GroupDialog(app.book, reading, app)
    edit._delete()
    d._changed()
    assert set(d.group_chips) == {'server'}          # And the sheet chose one that is still there
    assert d.group_grid.keys == list(app.book.groups[0].pages)


def test_a_wrong_name_for_a_group_is_told_on_the_sheet(app):
    d = GroupDialog(app.book, None, app)
    d.name.setText("News")
    d._save()
    assert "already" in d.problem.text() and len(app.book.groups) == 1


def test_a_swipe_on_a_closing_sheet_does_not_open_it(app, finger):
    s = sheet(app)
    n = []
    s.finished.connect(n.append)
    s.reject()
    assert s._closing
    finger.down(640, 400).to(640, 300, steps=2)
    assert not s.is_open
    finger.up()
    settle(app)
    QTest.qWait(400)
    assert n == [0]


def test_a_shade_opened_while_closing_does_not_show_itself(app):
    """Its background is a picture of what lies under it."""
    app.shade.open()
    settle(app)
    app.shade.reject()
    QTest.qWait(30)
    app.shade.open()
    got = app.shade._behind.toImage()
    app.shade.done(0)
    settle(app)
    QTest.qWait(300)
    app.shade.hide()
    want = app.grab().toImage()
    diff = sum(got.pixel(x, y) != want.pixel(x, y) for x in range(0, 1280, 16) for y in range(80, 700, 16))
    assert diff < 300, diff       # Of 3120; the clock going to the next minute is about 100 of them


def test_a_note_written_elsewhere_stays(app):
    app.desk.write("Old")
    d = NoteDialog(app.desk, app)
    d.open()
    app.desk.write("From the phone")
    d.reject()
    assert app.desk.note == "From the phone"


def test_a_note_that_cannot_be_saved_says_so(app):
    d = NoteDialog(app.desk, app)
    d.open()
    d.text.setPlainText("Hello")
    with patch.object(app.desk, 'write', side_effect=Refused("The note couldn't be saved.")):
        d.reject()


def test_sites_added_elsewhere_stay(app):
    app.config.set_nested('sites', 'list', value=["A https://a.nl"])
    d = SitesDialog(app.config, {}, app)
    d.open()
    app.config.set_nested('sites', 'list', value=["A https://a.nl", "B https://b.nl"])
    d.fill({})
    d.name.setText("C")
    d.address.setText("c.nl")
    d.add.click()
    assert len(app.config.get_nested('sites', 'list')) == 3
    app.config.set_nested('sites', 'list', value=[])


def test_zero_is_a_longitude(app):
    was = app.config.get_nested('location', 'longitude')
    app.config.set_nested('location', 'longitude', value=0.0)
    d = SettingsDialog(app.config, app)
    app.config.set_nested('location', 'longitude', value=was)
    assert d._where['longitude'] == 0


def test_adding_a_calendar_keeps_what_is_known_of_the_others(app):
    app.calendars.add("One", "https://example.org/a.ics")
    key = app.calendars.all()[0]['id']
    d = CalendarsDialog(app.calendars, [], {'calendar': {'calendars': [{'id': key, 'why': "", 'at': 1000.0}]}}, app)
    assert d._states[key].text().startswith("Read ")
    d.name.setText("Two")
    d.address.setText("https://example.org/b.ics")
    d.add.click()
    assert d._states[key].text().startswith("Read ")


def _laid_out():
    """A size a page asks for reaches the window one layout at a time."""
    for _ in range(10):
        QApplication.processEvents()


def _on_screen(window, page):
    window.stack.setCurrentWidget(page)
    _laid_out()


def test_long_program_names_leave_the_window_as_wide_as_the_screen(qapp, tmp_path):
    """Three busy programs with long names once made the window wider than the screen, and it stayed that way."""
    window = make_app(tmp_path)
    page = window.system_page
    _on_screen(window, page)
    busy = [{'name': "node-MainThread", 'cpu_percent': cpu, 'memory_percent': 2.6, 'pid': cpu} for cpu in (156, 105, 103)]
    page.update_data(snapshot(detailed_processes=busy))
    _laid_out()
    assert window.width() == 1280
    assert page.minimumSizeHint().width() <= 1280
    for _name, share in page._programs:     # The names give way, not the figures
        assert share.width() >= share.sizeHint().width()


def test_a_fast_speed_test_leaves_the_window_as_wide_as_the_screen(qapp, tmp_path):
    """Long addresses beside a long result."""
    window = make_app(tmp_path)
    page = window.network_page
    _on_screen(window, page)
    page.update_data(snapshot(local_ip="192.168.100.100", public_ip="203.100.113.117"))
    page.update_speedtest_results(1940, 1940, 3)
    _laid_out()
    assert window.width() == 1280
    assert page.minimumSizeHint().width() <= 1280


def test_no_page_can_stretch_the_window(qapp, tmp_path):
    """Whatever a page asks for, the screen is as large as it is."""
    window = make_app(tmp_path)
    _on_screen(window, window.home_page)
    window.home_page.setMinimumSize(1500, 900)
    _laid_out()
    assert (window.width(), window.height()) == (1280, 720)


def test_open_sheets_follow_a_command_about_groups(app):
    commands = Commands(app)
    reading = app.book.add_group("Reading", ['news', 'calendar'])
    d = ArrangeDialog(app.book, ['cpu', 'ram', 'disk', 'containers'], app)
    d.open()
    d.choose_group(reading)
    page = PageDialog(app.book, 'news', app)
    page.open()
    settle(app)
    assert commands.run(["group", "remove", "reading"])['ok']
    assert set(d.group_chips) == {'server'} and GROUP_ROW + reading not in d.grid.keys and 'news' in d.grid.keys
    assert set(page.group_chips) == {None, 'server'} and page.group_chips[None].isChecked()
    d._moved(d.grid.keys[::-1])                     # Carrying still works
    assert commands.run(["group", "remove", "server"])['ok'] and page.group_chips == {}
    assert commands.run(["group", "add", "Papers", "news"])['ok']
    assert page.group_chips['papers'].isChecked() and d.group_grid.keys == ['news']


def test_the_sheet_of_a_page_that_a_command_removed_closes(app):
    own = app.book.add("Desk", 'one', ['clock'])
    d = PageDialog(app.book, own, app)
    d.open()
    settle(app)
    assert Commands(app).run(["page", "remove", "desk"])['ok']
    assert not d.is_open


def test_a_full_bar_is_told_on_the_sheets(app, monkeypatch):
    for i in range(8):
        app.book.add(f"Own {i}", 'one')
    app.book.set_group('ai', None)
    page = PageDialog(app.book, 'logs', app)
    page.open()
    page.group_chips[None].click()
    assert "full" in page.problem.text() and page.group_chips['server'].isChecked() and not page.group_chips[None].isChecked()
    monkeypatch.setattr('ui.dialogs.groups.ask', lambda *a: True)
    group = GroupDialog(app.book, 'server', app)
    group._delete()
    assert "no room" in group.problem.text() and app.book.find_group('server')


def test_a_switch_that_goes_while_its_knob_slides(tmp_path):
    """Python may clean up a sheet without a parent in the middle of that, and the knob then called what was gone. In a process of its own, as it crashed."""
    script = """
import gc
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication
app = QApplication([])
from permissions import State
from ui.dialogs import PermissionsDialog
gc.disable()
class Ask:
    def __call__(self, kinds, password, replace, then):
        self.then = then
for _ in range(60):
    ask = Ask()
    ask.sheet = sheet = PermissionsDialog(State(), ask)
    sheet.show()
    sheet.switches['power'].click()
    sheet.field.setText("x")
    sheet.apply.click()
    sheet.deleteLater()
    del sheet, ask
    for depth in range(3):
        gc.collect(depth)
    QTest.qWait(5)
"""
    src = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src')
    env = {**os.environ, 'PYTHONPATH': src, 'NUCDASH_HOME': str(tmp_path), 'QT_QPA_PLATFORM': 'offscreen'}
    done = subprocess.run([sys.executable, '-c', script], env=env, capture_output=True, timeout=60)
    assert done.returncode == 0, done.stderr.decode()[-500:]
