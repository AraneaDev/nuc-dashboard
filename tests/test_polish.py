"""Small things that make the screens look finished: words for numbers, columns in line, room for names."""
import re
import time
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch

import pytest
from PyQt6.QtCore import QEvent, QObject, QPoint, Qt
from PyQt6.QtGui import QPixmap, QRegion
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QLabel, QLineEdit, QSpinBox, QWidget

import briefing
import theme
from attention import Remark
from config import ConfigManager
from logic.network import _range
from photos import Photos
from styles import board_theme
from tests.app import make_app, snapshot
from theme import MINT
from ui import SettingsDialog
from ui.base import TouchDialog
from ui.board.charts import LineChart, Sparkline
from ui.board.draw import EmptyState, typeset
from ui.board.kit import HighLow, lbl
from ui.board.logs import LogsPage, _LogRow
from ui.board.network import NetworkPage
from ui.board.wording import day_temps, degrees, group_logs, plain_log
from ui.dialogs.calendar import CalendarDialog, DayDialog
from ui.dialogs.network import NetworkInfoDetailDialog
from ui.dialogs.pairing import PairingDialog
from ui.dialogs.parts import Stepper
from ui.dialogs.photo import PhotoDialog
from ui.dialogs.reminders import RemindersDialog


class TestSeconds:
    @pytest.mark.parametrize("value, words", [(30, "30 s"), (60, "1 min"), (90, "90 s"), (1800, "30 min"), (7200, "120 min")])
    def test_shown_in_words(self, qapp, value, words):
        stepper = Stepper(10, 7200, 30, "s")
        spin = stepper.spin
        spin.setValue(value)
        assert spin.text() == words and spin.value() == value

    def test_the_buttons_go_by_seconds(self, qapp):
        stepper = Stepper(60, 1800, 30, "s")
        stepper.spin.setValue(120)
        stepper.spin.stepUp()
        assert stepper.spin.value() == 150 and stepper.spin.text() == "150 s"
        stepper.spin.stepUp()
        assert stepper.spin.value() == 180 and stepper.spin.text() == "3 min"

    def test_typing_is_in_seconds(self, qapp, tmp_path):
        app = make_app(tmp_path)
        app.show()
        sheet = SettingsDialog(app.config, app)
        sheet.show()
        sheet._landed()
        sheet.tabs.setCurrentIndex(3)
        spin = sheet.weather_spin
        spin.setValue(1800)
        app.keyboard.open_for(spin.findChild(QLineEdit))
        assert spin.text() == "1800 s"
        for key in "600":
            app.keyboard._type(key)
        assert spin.text() == "600 s"
        app.keyboard.close_keys()
        assert spin.value() == 600 and spin.text() == "10 min"


class TestSettings:
    def test_saving_lights_up_with_a_change(self, qapp):
        sheet = SettingsDialog(ConfigManager())
        assert not sheet.save.isEnabled()
        before = sheet.cpu_slider.value()
        sheet.cpu_slider.setValue(before - 1)
        assert sheet.save.isEnabled()
        sheet.cpu_slider.setValue(before)
        assert not sheet.save.isEnabled()

    @pytest.mark.parametrize("change", [
        lambda s: s.night_switch.toggle(), lambda s: s.large_switch.toggle(), lambda s: s.crypto_edit.setText("x"),
        lambda s: s.feeds_edit.setPlainText("x"), lambda s: s.hold_spin.setValue(7),
    ])
    def test_every_kind_of_field_counts(self, qapp, change):
        sheet = SettingsDialog(ConfigManager())
        change(sheet)
        assert sheet.save.isEnabled()

    def test_hours_look_like_hours(self, qapp):
        sheet = SettingsDialog(ConfigManager())
        assert sheet.night_start_spin.text() == "23:00"


def test_the_coming_days_are_equally_wide(qapp, tmp_path):
    app = make_app(tmp_path)
    app.show()
    app.update_ui(snapshot())
    qapp.processEvents()
    lefts = [d.x() for d in app.home_page._days]
    steps = [b - a for a, b in zip(lefts, lefts[1:], strict=False)]
    assert max(steps) - min(steps) <= 1


def test_no_empty_line_beside_the_speed_test(qapp):
    page = NetworkPage()
    page.resize(1280, 656)
    page.show()
    qapp.processEvents()
    assert page.test_detail.isHidden() and page.test_down.alignment() & Qt.AlignmentFlag.AlignVCenter
    assert abs(page.test_down.geometry().center().y() - page.test_btn.geometry().center().y()) <= 1
    page.set_speedtest_running()
    assert not page.test_detail.isHidden()


@pytest.mark.parametrize("address, shown", [
    ("192.168.1.7", "192.168.1.x"), ("::ffff:192.168.1.7", "192.168.1.x"), ("127.0.0.1", "This machine"),
    ("::1", "This machine"), ("::ffff:127.0.0.1", "This machine"), ("2001:db8:1:2:3:4:5:6", "2001:db8:1:2::x"),
    ("fe80::1%eno1", "fe80::x"),
])
def test_only_the_range_of_an_address_is_shown(address, shown):
    assert _range(address) == shown


def test_without_photos_the_sheet_says_how_to_add_them(qapp, tmp_path):
    sheet = PhotoDialog(Photos(str(tmp_path)))
    assert sheet.face.isHidden() and not sheet.none.isHidden()


def test_a_day_without_events_says_so(qapp):
    with patch('ui.board.agenda.draw_text') as drawn:
        for calendars, times in (([], 0), ([{'id': "a", 'name': "Home", 'color': "mint"}], 8)):
            drawn.reset_mock()
            sheet = CalendarDialog({'calendars': calendars, 'events': []})
            for cell in sheet.cells:
                cell.lines.resize(280, 200)
                cell.lines.grab()
            assert [c.args[2] for c in drawn.call_args_list].count("Nothing planned") == times


def test_the_phone_defines_each_mark_once():
    """The colour button of a calendar once shared its name with the marks in a legend, and made those huge."""
    page = (Path(__file__).parent.parent / "src/ui/templates/mobile.html").read_text()
    names = re.findall(r"^(\.[\w-]+) \{", page.split("@media")[0], re.M)
    assert names and sorted(names) == sorted(set(names))


# ------------------------------------------------------------------- reading names, logs and temperatures
def test_a_hyphen_is_as_narrow_as_it_should_be(qapp):
    """The figures of Inter stand in line, which makes its hyphen as wide as a digit."""
    label = lbl("home-assistant", "title")
    assert label.text() == "home-assistant" and typeset(label.text()) == "home\u2010assistant"


def test_high_and_low_are_told_apart(qapp):
    label = HighLow()
    label.setText("10° 6°")
    label.resize(200, 40)
    picture = label.grab().toImage()
    assert picture.width() == 200 and label.text() == "10° 6°"


@pytest.mark.parametrize("words", ["10° 6°", "-6° -10°", "-22° -31°", "102° 88°"])
def test_high_and_low_fit_beside_the_next_day(qapp, tmp_path, large_text, words):
    """In freezing weather they ran into the day after it."""
    app = make_app(tmp_path)
    app.show()
    temps = app.home_page._days[0].temps
    temps.setText(words)
    assert sum(temps.widths()) <= temps.width()


def test_just_under_zero_is_zero():
    assert day_temps({'temperature_2m_max': [-0.3], 'temperature_2m_min': [-4.6]}, 0) == "0° -5°" and degrees(-0.4) == "0°"


DENIED = ('audit: type=1400 audit(1798550063.7:{n}): apparmor="DENIED" operation="open" class="file" profile="who" '
          'name="/etc/passwd" pid={n} comm="who"')


def line(message, source="kernel", level="INFO"):
    return {'timestamp': datetime(2026, 12, 29, 14, 1), 'level': level, 'source': source, 'message': message}


def test_the_kernel_speaks_in_words():
    assert plain_log(DENIED.format(n=7)) == "AppArmor kept “who” from /etc/passwd"
    blocked = "[UFW BLOCK] IN=eno1 OUT= MAC=00 SRC=10.0.0.9 DST=10.0.0.5 LEN=60 PROTO=TCP SPT=5 DPT=23"
    assert plain_log(blocked) == "Firewall blocked 10.0.0.9 on port 23, eno1"
    assert plain_log("two\n  lines") == "two lines" and plain_log(None) == ""


def test_lines_that_say_the_same_become_one():
    entries = [line(DENIED.format(n=i)) for i in range(5)] + [line("Started job 1", "systemd"), line("Started job 2", "systemd", "ERROR")]
    assert [len(g) for g in group_logs(entries)] == [5, 1, 1]
    from_two = [line(f"[UFW BLOCK] IN=eno1 SRC=10.0.0.{n} DST=10.0.0.5 DPT=23") for n in (8, 9)]
    assert len(group_logs(from_two)) == 2       # Who it was is what such a line is about


def test_a_group_opens_with_all_its_lines(qapp):
    page = LogsPage()
    page.update_data(snapshot(system_logs=[line(DENIED.format(n=i)) for i in range(5)]))
    rows = page.findChildren(_LogRow)
    assert len(rows) == 1 and len(rows[0].entries) == 5


# ----------------------------------------------------------------------------------------------- sheets
def test_an_open_sheet_grows_with_what_is_on_it(qapp, tmp_path):
    app = make_app(tmp_path)
    app.show()
    sheet = TouchDialog(app, 700, title="Test")
    sheet.show()
    before = sheet.rest.height()        # Also while it still slides in
    for _ in range(4):
        sheet.body_layout.addWidget(lbl("One more line", "title"))
    sheet.refit()
    for _ in range(100):
        QTest.qWait(30)
        if sheet.rest.height() > before:
            break
    assert sheet.rest.height() > before
    sheet.close()


def test_the_reminders_make_room_for_a_new_one(qapp, tmp_path):
    app = make_app(tmp_path)
    app.show()
    sheet = RemindersDialog(app.reminders, app)
    sheet.show()
    QTest.qWait(600)
    for i in range(8):
        app.reminders.add(f"Something to do {i}", time.time() + 3600 * (i + 1))
    for _ in range(100):
        QTest.qWait(30)
        if sheet.rest.height() >= sheet.needed():
            break
    assert sheet.rest.height() >= sheet.needed() > sheet.LEAST
    sheet.close()


def test_the_clock_of_a_reminder_has_two_digits(qapp):
    stepper = Stepper(0, 59, 5, "", digits=True)
    stepper.spin.setValue(5)
    assert stepper.spin.text() == "05"


def test_a_long_empty_text_wraps(qapp):
    """It ran off both sides of the chat with Large text."""
    def painted(width):
        empty = EmptyState("None", "Install Claude, Codex or Antigravity on this machine to talk to one of them here.")
        empty.resize(width, 300)
        picture = QPixmap(empty.size())
        picture.fill(Qt.GlobalColor.black)
        empty.render(picture, QPoint(), QRegion(), QWidget.RenderFlag(0))
        image = picture.toImage()
        return [y for y in range(image.height()) if any(image.pixelColor(x, y).lightness() > 120 for x in range(0, width, 2))]
    assert painted(400)[-1] > painted(1200)[-1] + 15


def test_an_empty_traffic_chart_has_a_scale(qapp):
    """It said 1 B/s, 0 B/s and 0 B/s."""
    assert NetworkPage().chart._y_least >= 1000


def test_updates_are_said_once_in_the_briefing():
    data, now = snapshot(updates={'count': 14, 'reboot': False}), time.time()
    assert briefing.make(data, [], [], now, {}, [])['updates']
    assert not briefing.make(data, [], [], now, {}, [Remark('updates', "14 updates have waited for 2 weeks")])['updates']


@pytest.fixture
def large_text(qapp):
    before = qapp.styleSheet()
    theme.set_text_size('large')
    qapp.setStyleSheet(board_theme())
    yield
    theme.set_text_size('normal')
    qapp.setStyleSheet(before)


def test_the_pairing_sheet_shows_its_whole_sentence(qapp, large_text):
    """With Large text it lost its last word."""
    sheet = PairingDialog("Phone", "123456")
    sheet.show()
    qapp.processEvents()
    assert sheet.caption.sizeHint().width() <= sheet.body.width() <= sheet.scroll_area.viewport().width()
    sheet.accept()


def test_large_times_and_words_fit_their_column(qapp, large_text):
    """ "09:00 – 09:30" lost its last digit, and "Some addresses" its end."""
    noon = datetime.combine(date.today(), datetime.min.time()).timestamp() + 12 * 3600
    event = {'calendar': 'a', 'title': "Stand-up", 'place': "", 'start': noon, 'end': noon + 1800, 'whole': False}
    ports = [{'port': 53, 'address': a} for a in ("10.0.0.5", "10.0.0.6")]
    day = DayDialog({'calendars': [{'id': 'a', 'name': "Work", 'color': 'mint'}], 'events': [event]}, date.today())
    for sheet, start in ((day, "12:00"), (NetworkInfoDetailDialog({'listening_ports': ports}), "Some addr")):
        sheet.show()
        qapp.processEvents()
        label = next(w for w in sheet.findChildren(QLabel) if w.text().startswith(start))
        assert label.fontMetrics().horizontalAdvance(label.text()) <= label.width(), label.text()
        sheet.accept()


def test_no_time_ahead_says_so(qapp, tmp_path):
    app = make_app(tmp_path)
    sheet = SettingsDialog(app.config, app)
    spin = next(s for s in sheet.findChildren(QSpinBox) if s.maximum() == 240)
    spin.setValue(0)
    assert spin.text() == "Not"


# ----------------------------------------------------------------------------------------------- only what changed
class Painted(QObject):
    """Counts how often widgets are painted, and how high the part of it was."""

    def __init__(self, *widgets):
        super().__init__()
        self.heights = []
        for widget in widgets:
            widget.installEventFilter(self)

    def eventFilter(self, _obj, event):
        if event.type() == QEvent.Type.Paint:
            self.heights.append(event.rect().height())
        return False


def test_a_chart_is_drawn_again_only_for_other_figures(qapp):
    chart, spark = LineChart(), Sparkline()
    chart.set_series([([1, 2, 3], MINT, True)])
    spark.set_values([1, 2, 3])
    pictures = []
    for widget in (chart, spark):
        widget.resize(300, 200)
        widget.grab()
        pictures.append(widget._picture)
    chart.set_series([([1, 2, 3], MINT, True)])
    chart.set_captions("", "now")
    spark.set_values((1, 2, 3))
    assert [chart._picture, spark._picture] == pictures and None not in pictures
    chart.set_series([([1, 2, 4], MINT, True)])
    spark.set_values([1, 2, 4])
    assert chart._picture is None and spark._picture is None


def test_rules_of_a_chart_have_decimals_only_when_they_say_something():
    from ui.board.charts import _short
    assert _short(["0 B/s", "2.0 MB/s", "4.0 MB/s"]) == ["0 B/s", "2 MB/s", "4 MB/s"]
    assert _short(["0 B/s", "2.5 MB/s", "5.0 MB/s"]) == ["0 B/s", "2.5 MB/s", "5.0 MB/s"]
    assert _short(["10.05", "€1,000.00"]) == ["10.05", "€1,000.00"]


def test_the_time_of_a_page_paints_only_its_line(qapp, tmp_path):
    app = make_app(tmp_path)
    app.show()
    QTest.qWait(50)
    app.rail_timer.stop()           # It writes the real time in between
    painted = Painted(app.rail)
    for part in (0.2, 0.2001, 0.6):
        app.rail.set_progress(part)
        qapp.processEvents()
    assert len(painted.heights) == 2 and max(painted.heights) <= 5
    app.rail.set_unread(3)
    qapp.processEvents()
    assert painted.heights[-1] == app.rail.height()


def test_rows_of_the_journal_are_used_again(qapp):
    page = LogsPage()
    page.resize(1280, 656)
    page.show()
    page.update_data(snapshot(system_logs=[line(f"Program {c} began", "a") for c in "abcdefghijklmnop"]))
    rows = page.findChildren(_LogRow)
    page.update_data(snapshot(system_logs=[line(f"Program {c} ended", "a", "ERROR") for c in "abcdefghijklmn"]))
    qapp.processEvents()
    assert page._rows == rows[:14] and page.list.count() == 15 and all("ended" in r.entry['message'] for r in page._rows)
    opened = []
    page.entry_requested.connect(lambda _title, text: opened.append(text))
    page._rows[0].clicked.emit()
    assert "ended" in opened[0]
    page.resize(1280, 640)
    qapp.processEvents()
    room, high = page.scroll.viewport().height(), page._rows[0].height()
    assert high >= 64 and room % high < room // high        # No half a row at the foot
    page.close()


def test_a_size_has_a_decimal_only_where_it_says_something():
    from ui.board.wording import fmt_size
    assert [fmt_size(n) for n in (0, 999, 4.29e8, 4.24e7, 1e9, 1.24e12, 3.9e11)] == ["0 B", "999 B", "429 MB", "42.4 MB", "1 GB", "1.2 TB", "390 GB"]
