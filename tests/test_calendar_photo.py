"""Calendars and photos: reading them, on a widget, on their sheets, for the agents and from a phone."""
import json
import os
import socket
import stat
import threading
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest
import requests
import uvicorn
from PyQt6.QtCore import QSize
from PyQt6.QtGui import QColor, QImage
from PyQt6.QtTest import QTest

import calendars
from api_server import PhoneApp, RemoteBridge
from calendars import (
    MONTHS_AHEAD,
    MONTHS_BACK,
    CalendarBook,
    CalendarMonitor,
    Unreadable,
    coming,
    month_after,
    on_day,
    read_calendar,
    read_span,
    time_words,
)
from pagebook import Refused
from photos import Photos
from theme import TOUCH
from ui.board.calendar_faces import ChosenFace, DaysFace, Legend, MonthFace, TodayFace, away_words, bars_of, next_one, weeks_of, when_words
from ui.board.photo import photo_for_phone, photo_now, read_photo
from ui.dialogs import CalendarDialog, CalendarsDialog, PhotoDialog

from .app import snapshot
from .test_commands import tell  # noqa: F401 (fixture)
from .test_touch import app, finger, until  # noqa: F401 (fixtures)

SECRET = "https://calendar.example.org/private-abc123/basic.ics"


def ics(*events: str) -> bytes:
    body = "".join(f"BEGIN:VEVENT\nUID:{i}\n{e}\nEND:VEVENT\n" for i, e in enumerate(events))
    return f"BEGIN:VCALENDAR\nVERSION:2.0\nPRODID:x\n{body}END:VCALENDAR\n".replace("\n", "\r\n").encode()


@pytest.fixture
def book(tmp_path):
    return CalendarBook(str(tmp_path / "own" / "calendars.json"))


class TestBook:
    def test_keeps_the_links_to_itself(self, book):
        key = book.add(" Work  things ", SECRET.replace("https", "webcal"))
        book.allow('claude', True)
        assert stat.S_IMODE(os.stat(book._path).st_mode) == 0o600
        assert "private" not in json.dumps(book.all()) and book.links() == {key: SECRET}
        again = CalendarBook(book._path)
        assert again.all() == [{'id': key, 'name': "Work things", 'color': 'mint'}]
        assert again.may_read('claude') and not again.may_read('codex')
        again.allow('claude', False)
        again.paint(key, 'sky')
        again.remove(key)
        assert not again.may_read('claude') and again.all() == []

    @pytest.mark.parametrize("name, url", [
        ("", SECRET), ("x" * 21, SECRET), ("A", ""), ("A", "http://example.org/a.ics"), ("A", "file:///etc/passwd"),
        ("A", "https://"), ("A", "https://exa mple.org/a"), ("A", "https://[broken"), ("A", "https://example.org/" + "x" * 2000)])
    def test_refuses(self, book, name, url):
        with pytest.raises(Refused) as e:
            book.add(name, url)
        assert "example" not in str(e.value) and book.all() == []

    def test_no_doubles_and_no_more_than_six(self, book):
        for i in range(6):
            book.add(f"C{i}", f"{SECRET}?{i}")
        assert len({c['color'] for c in book.all()}) == 6
        with pytest.raises(Refused):
            book.add("Seven", SECRET)
        book.remove(book.all()[0]['id'])
        with pytest.raises(Refused):
            book.add("Again", f"{SECRET}?3")

    def test_a_broken_file_is_no_list(self, tmp_path):
        path = tmp_path / "c.json"
        path.write_text('{"calendars": [{"id": 1}]}')
        assert CalendarBook(str(path)).all() == []


class TestReading:
    FIRST = date(2026, 12, 28)

    def read(self, *events):
        return read_calendar(ics(*events), 'c', self.FIRST)

    def test_repeats_whole_days_and_cancelled(self):
        found = self.read("DTSTART:20261201T090000\nDTEND:20261201T093000\nRRULE:FREQ=WEEKLY\nSUMMARY:Standup\nLOCATION:Room  2",
                          "DTSTART;VALUE=DATE:20261231\nDTEND;VALUE=DATE:20270102\nSUMMARY:Holiday",
                          "DTSTART;VALUE=DATE:20261230\nSUMMARY:One day",
                          "DTSTART:20261229T100000\nDTEND:20261229T110000\nSTATUS:CANCELLED\nSUMMARY:Off")
        assert [e.title for e in found] == ["Standup", "One day", "Holiday", "Standup", "Standup", "Standup", "Standup"]
        assert found[0].place == "Room 2" and datetime.fromtimestamp(found[0].start) == datetime(2026, 12, 29, 9)
        one, holiday = found[1], found[2]
        assert one.whole and one.end - one.start == 86400 and holiday.end - holiday.start == 2 * 86400

    def test_a_time_zone_becomes_the_time_here(self):
        event = self.read("DTSTART:20261228T120000Z\nDTEND:20261228T130000Z")[0]
        assert event.start == datetime.fromisoformat("2026-12-28T12:00:00+00:00").timestamp() and event.title == "Busy"

    @pytest.mark.parametrize("data", [b"", b"<html>Log in</html>", b"BEGIN:VCALENDAR\r\nnonsense"])
    def test_what_isnt_a_calendar(self, data):
        with pytest.raises(Unreadable):
            read_calendar(data, 'c', self.FIRST)

    def test_days(self):
        now = datetime(2026, 12, 28, 12).timestamp()
        at = lambda d, h: datetime(2026, 12, d, h).timestamp()
        events = [{'title': t, 'start': a, 'end': b, 'whole': w} for t, a, b, w in (
            ("over", at(28, 9), at(28, 10), False), ("night", at(27, 22), at(28, 14), False), ("later", at(28, 15), at(28, 16), False),
            ("week", at(26, 0), at(31, 0), True), ("tomorrow", at(29, 9), at(29, 9), False))]
        today, tomorrow = date(2026, 12, 28), date(2026, 12, 29)
        assert [(d, e['title']) for d, e in coming(events, now)] == [
            (today, "week"), (today, "night"), (today, "later"), (tomorrow, "tomorrow")]
        assert [e['title'] for e in on_day(events, today)] == ["week", "night", "over", "later"]
        assert [e['title'] for e in on_day(events, tomorrow)] == ["week", "tomorrow"]
        assert [time_words(e, today) for e in on_day(events, today)] == ["all day", "until 14:00", "09:00", "15:00"]


class TestMonitor:
    def test_keeps_what_it_had_when_a_link_fails(self, book):
        now, answers = [datetime(2026, 12, 28, 12).timestamp()], [ics("DTSTART:20261228T150000\nSUMMARY:Dentist")]

        def fetch(url):
            assert url == SECRET
            if isinstance(answers[0], Exception):
                raise answers[0]
            return answers[0]
        book.add("Home", SECRET)
        monitor = CalendarMonitor(book, fetch, lambda: now[0])
        assert monitor.due
        monitor.refresh()
        assert not monitor.due and [e['title'] for e in monitor.snapshot()['events']] == ["Dentist"]
        now[0] += 601
        answers[0] = Unreadable("the link doesn't work any more")
        monitor.refresh()
        shown = monitor.snapshot()
        assert shown['calendars'][0]['why'] == "the link doesn't work any more" and len(shown['events']) == 1
        assert "private" not in json.dumps(shown)
        book.remove(book.all()[0]['id'])
        assert monitor.snapshot() == {'calendars': [], 'events': []}

    def test_midnight_brings_a_new_look(self, book):
        now = [datetime(2026, 12, 28, 23, 58).timestamp()]
        book.add("Home", SECRET)
        monitor = CalendarMonitor(book, lambda url: ics(), lambda: now[0])
        monitor.refresh()
        now[0] += 180
        assert monitor.due

    def test_no_link_in_the_log_or_the_reason(self, monkeypatch, caplog):
        def fail(url, **_):
            raise requests.exceptions.ConnectionError(f"no route to {url}")
        monkeypatch.setattr(calendars.requests, 'get', fail)
        with pytest.raises(Unreadable) as e:
            calendars.fetch(SECRET)
        assert "private" not in caplog.text + str(e.value) and e.value.__cause__ is None


def picture(path, width=400, height=300, color="#3366aa"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor(color))
    assert image.save(str(path))
    return str(path)


@pytest.fixture
def photos(qapp, tmp_path):
    found = Photos(str(tmp_path / "photos"))
    picture(tmp_path / "photos" / "a.jpg")
    picture(tmp_path / "photos" / "trip" / "b.png")
    (tmp_path / "photos" / "notes.txt").write_text("no")
    (tmp_path / "photos" / ".hidden.jpg").write_text("no")
    os.symlink(tmp_path / "photos", tmp_path / "photos" / "round")       # Leads back to itself
    found.refresh()
    return found


class TestPhotos:
    def test_finds_pictures(self, photos):
        assert sorted(os.path.basename(p) for p in photos.all().values()) == ["a.jpg", "b.png"]

    def test_from_a_phone_and_away_again(self, photos, tmp_path):
        data, before = open(picture(tmp_path / "x.jpg"), 'rb').read(), photos.version
        photos.add(data)
        assert len(photos.all()) == 3 and photos.version != before
        sent = [k for k in photos.all() if photos.can_remove(k)]
        assert len(sent) == 1 and stat.S_IMODE(os.stat(photos.path_of(sent[0])).st_mode) == 0o600
        photos.remove(sent[0])
        assert len(photos.all()) == 2
        for key in [*photos.all(), "../../etc/passwd"]:      # Somebody's own files stay
            with pytest.raises(Refused):
                photos.remove(key)
        for wrong in (b"", b"<svg/>", b"\xff\xd8\xff" + b"x" * 8_000_001):
            with pytest.raises(Refused):
                photos.add(wrong)

    def test_everyone_gets_a_turn(self):
        assert {photo_now("cab", 60, now) for now in (0, 60, 120)} == set("abc")
        assert photo_now([], 60) is None

    def test_no_larger_than_needed(self, photos, tmp_path):
        path = picture(tmp_path / "big.jpg", 3000, 1500)
        assert read_photo(path, QSize(300, 300), True).size() == QSize(600, 300)
        assert read_photo(path, QSize(300, 300), False).size() == QSize(300, 150)
        assert QImage.fromData(photo_for_phone(path)).size() == QSize(1600, 800)
        assert photo_for_phone(str(tmp_path / "gone.jpg")) == b""


def with_events(book):
    key = book.add("Home", SECRET)
    start = datetime.combine(date.today() + timedelta(days=1), datetime.min.time()).timestamp() + 36000
    return {'calendars': [{**book.all()[0], 'why': "", 'at': start}], 'events': [
        {'calendar': key, 'title': "Dentist <b>", 'start': start, 'end': start + 1800, 'whole': False, 'place': "Main street 5"}]}


class TestOnScreen:
    def test_widgets_and_sheets(self, app, tell, photos):
        tell('page add Desk halves calendar photo')
        app.photos.folder = photos.folder
        app.photos.refresh()
        app.show_page('desk')
        app.update_ui(snapshot(calendar=with_events(app.calendars)))
        assert until(lambda: app.stack.currentIndex() == app.book.number('desk'))
        agenda, photo = app.stack.currentWidget().parts
        assert until(lambda: photo.face.is_shown, ms=5000)
        assert agenda.face.message() == "" and [e and e['title'] for _, e in agenda.face.rows()] == [None, "Dentist <b>"]
        assert photo.behind()[1] in photos.all()
        sheet = CalendarDialog(app._last_data['calendar'], app)
        sheet._turn(1)
        assert sheet.cells[0].day == date.today() + timedelta(days=8) and sheet.back.isEnabled()
        for _ in range(9):
            sheet._turn(1)
        assert not sheet.on.isEnabled() and sheet.cells[-1].day == date.today() + timedelta(days=31)
        album = PhotoDialog(app.photos, photo.behind()[1], app)
        first = album.key
        album._turn(1)
        assert album.key != first and album.gone.isHidden()

    def test_calendars_sheet(self, app):
        sheet = CalendarsDialog(app.calendars, [{'id': 'claude', 'name': "Claude"}], {}, app)
        assert sheet.private
        sheet.name.setText("Work")
        sheet.address.setText("example.org")
        sheet._add()
        assert "iCal link" in sheet.problem.text() and app.calendars.all() == []
        sheet.address.setText(SECRET)
        sheet._add()
        assert [c['name'] for c in app.calendars.all()] == ["Work"] and sheet.address.text() == ""
        sheet._paint(app.calendars.all()[0])
        assert app.calendars.all()[0]['color'] == 'violet'
        sheet.switches['claude'].click()
        assert app.calendars.may_read('claude')


class TestPage:
    NOW = datetime(2026, 12, 29, 12, 0).timestamp()

    def event(self, hours, long=1.0, whole=False, **extra):
        start = self.NOW + hours * 3600
        return {'calendar': 'a', 'title': "Dentist", 'start': start, 'end': start + long * 3600, 'whole': whole, 'place': "", **extra}

    def test_which_one_is_large(self):
        holiday, call, gone = self.event(-12, 24, True), self.event(2, title="Call"), self.event(-3, title="Gone")
        assert next_one([], self.NOW) is None and next_one([gone], self.NOW) is None
        assert next_one([gone, holiday, call], self.NOW)[1] is call         # A time goes before a whole day
        assert next_one([holiday, self.event(48)], self.NOW)[1] is holiday  # But not one of another day

    def test_squares(self):
        december = weeks_of(date(2026, 12, 1))
        assert december[0] == date(2026, 11, 30) and december[-1] == date(2027, 1, 3) and len(december) == 35
        assert len(weeks_of(date(2027, 2, 1))) == 28 and len(weeks_of(date(2027, 5, 1))) == 42
        assert month_after(date(2026, 12, 31), 1) == date(2027, 1, 1) and month_after(date(2026, 1, 5), -1) == date(2025, 12, 1)
        for today in (date(2026, 12, 29), date(2027, 1, 1), date(2027, 11, 30)):        # All that can show is read
            first, days = read_span(today)
            assert first <= weeks_of(month_after(today, -MONTHS_BACK))[0]
            assert first + timedelta(days=days) > weeks_of(month_after(today, MONTHS_AHEAD))[-1]

    @pytest.mark.parametrize("day, weeks", [(date(2027, 2, 3), 4), (date(2026, 12, 29), 5), (date(2027, 5, 8), 6)])
    def test_every_day_can_be_hit(self, qapp, day, weeks):
        face = MonthFace()
        face.resize(698, 540)
        face.choose(day)
        face.show_calendar({'calendars': [{'id': 'a', 'color': 'mint'}], 'events': [self.event(24 * i / 2, 1 + i * 9 % 80) for i in range(40)]})
        face.grab()
        squares = [r for _, r in face.squares()]
        assert len(squares) == weeks * 7 and min(r.height() for r in squares) >= TOUCH and abs(squares[-1].bottom() - 540) < 1

    def test_a_day_written_out(self, qapp):
        face, day = ChosenFace(), date(2026, 12, 29)
        face.resize(436, 540)
        face.show_day(day)
        for count, left in ((0, 0), (1, 0), (5, 0), (20, 1)):
            face.show_calendar({'calendars': [], 'events': [self.event(i / 4, 0.2) for i in range(count)]})
            face.grab()
            rows, more = face.rows()
            assert len(rows) + more == count and bool(more) == bool(left)
        assert [away_words(day + timedelta(days=d), day) for d in (0, 1, -1, 9, -3)] == ["Today", "Tomorrow", "Yesterday", "In 9 days", "3 days ago"]

    def test_choosing_a_day(self, app, tell):
        tell('page open calendar')
        page, today = app.calendar_page, date.today()
        assert until(lambda: app.stack.currentWidget() is page and not app.stack.moving)
        start = datetime.combine(month_after(today, 2), datetime.min.time()).timestamp() + 5 * 86400 + 36000
        calendar = with_events(app.calendars)
        calendar['events'].append({**calendar['events'][0], 'start': start, 'end': start + 60})
        app.update_ui(snapshot(calendar=calendar))
        page.open_month.click()
        assert page.chosen.day == page.face.chosen == today
        page.turn(2)
        assert page.chosen.day == month_after(today, 2) + timedelta(days=5)         # The first with something
        page.choose(month_after(today, 3))
        assert page.by == 3 and page.name.text() == f"{month_after(today, 3):%B %Y}" and page.whole
        page.choose(month_after(today, 12))                                         # Not read: nothing happens
        assert page.by == 3
        page.close_month.click()
        assert page.chosen.day == today and not page.whole

    def test_bars(self):
        week = weeks_of(date(2026, 12, 1))[28:]            # From Monday the 28th
        long, short, later = self.event(-36, 72, True), self.event(12, 24, True), self.event(84, 24, True)
        timed, trip = self.event(1), self.event(30, 50)
        found = bars_of([timed, short, later, long, trip], week)
        assert [(a, b, line) for _, a, b, line in found] == [(0, 2, 0), (2, 4, 1), (2, 2, 2), (5, 5, 0)]        # The longest first
        assert found[0][0] is long and timed not in [e for e, *_ in found]

    def test_from_nothing_to_a_month(self, app, tell, finger, monkeypatch):
        opened = []
        monkeypatch.setattr(CalendarsDialog, 'exec', lambda self: opened.append("calendars"))
        monkeypatch.setattr(app.sheets, 'day', opened.append)
        app.calendar_page.day_requested.disconnect()
        app.calendar_page.day_requested.connect(app.sheets.day)
        tell('page open calendar')
        page = app.calendar_page
        assert until(lambda: app.stack.currentWidget() is page and not app.stack.moving)
        app.update_ui(snapshot())
        assert page.empty.isVisible() and not page.upcoming.isVisible()
        page.add.click()
        app.update_ui(snapshot(calendar=with_events(app.calendars)))
        QTest.qWait(50)
        assert not page.empty.isVisible() and page.upcoming.isVisible() and [e['title'] for e in page.days.days()[0][1]] == ["Dentist <b>"]
        (day, square), = page.days.squares()
        assert day == date.today() + timedelta(days=1)
        spot = page.days.mapTo(app, square.center().toPoint())
        finger.tap(spot.x(), spot.y())
        assert opened == ["calendars", day]
        finger.down(spot.x(), spot.y()).to(spot.x() - 300, spot.y(), steps=4).up()
        assert until(lambda: app.stack.currentWidget() is not page)
        assert opened == ["calendars", day]             # A swipe opens nothing

    def test_other_months(self, app, tell):
        page, screen = app.calendar_page, app.phone.screen
        tell('page open calendar')
        assert until(lambda: app.stack.currentWidget() is page and not app.stack.moving)
        app.update_ui(snapshot(calendar=with_events(app.calendars)))
        this = page.face.month
        screen.do('month', 1)
        assert page.face.month == month_after(this, 1) and page.face.isVisible()
        for _ in range(9):
            page.on.click()
        assert page.by == MONTHS_AHEAD and not page.on.isEnabled()
        page.close_month.click()
        assert page.today.isVisible() and not page.face.isVisible()
        page.open_month.click()
        assert page.by == 0 and page.face.isVisible()
        page.back.click()
        page.back.click()
        assert page.by == -MONTHS_BACK
        tell('page open home')
        assert until(lambda: app.stack.currentWidget() is app.home_page and not app.stack.moving)
        assert page.by == 0 and not page.whole
        with pytest.raises(Refused):
            screen.do('month', 1)

    def test_today_large(self, qapp, monkeypatch):
        """Few appointments get their place and two lines; many get shorter, and what is over goes."""
        monkeypatch.setattr('ui.board.calendar_faces.time', SimpleNamespace(time=lambda: self.NOW))
        for where in ('calendar', 'calendar_faces'):
            monkeypatch.setattr(f'ui.board.{where}.date', type('Day', (date,), {'today': classmethod(lambda cls: date(2026, 12, 29))}))
        face, long = TodayFace(), "A review of the plans for the coming year with everyone"
        face.resize(564, 530)

        def rows(*events):
            face._calendar = {'calendars': [], 'events': list(events)}
            face.redraw()
            face.grab()
            found, more = face.rows()
            assert sum(row.height + face.GAP for row in found) <= 530 - face.top + face.GAP
            return [(row.size, len(row.lines), row.place) for row in found], more
        found, more = rows(self.event(-3, title="Over"), self.event(1, title=long, place="Room 4"))
        assert more == 0 and found == [(40, 3, "Room 4")] and len(face.timed()) == 2       # What is over stays on the bar
        found, more = rows(*(self.event(1 + i / 2, title=long, place="Room 4") for i in range(4)))
        assert more == 0 and set(found) == {(28, 1, "")}
        found, more = rows(*(self.event(1 + i / 2, title=long, place="Room 4") for i in range(6)))
        assert more == 0 and set(found) == {(24, 1, "")}
        found, more = rows(*(self.event(1 + i / 2, title=long) for i in range(12)))
        assert len(found) + more == 12 and more
        assert rows() == ([], 0)
        assert rows(self.event(30, title="Tomorrow")) == ([], 0) and not face.timed()      # Paints what comes next
        for odd in ((self.event(-12, 24, True),), (self.event(-20, 21), self.event(0, 11.9), self.event(0.5, 1)), (self.event(3, 0),)):
            rows(*odd)
        day = date(2026, 12, 29)
        assert when_words(self.event(1), day, self.NOW) == "13:00 – 14:00" and when_words(self.event(-0.5), day, self.NOW) == "Now, until 12:30"
        assert when_words(self.event(-12, 24, True), day, self.NOW) == "All day"

    def test_the_weather_at_the_foot(self, app, monkeypatch):
        opened, page, calendar = [], app.calendar_page, with_events(app.calendars)
        page.weather_requested.disconnect()
        page.weather_requested.connect(opened.append)
        page.update_data(snapshot(calendar=calendar, weather={}))
        assert page.weather.isHidden()
        weather = {'current_weather': {'temperature': 8.6, 'weathercode': 3}, 'hourly': {'precipitation_probability': [0] * 48}}
        page.update_data(snapshot(calendar=calendar, weather=weather))
        assert page.weather.now.text() == "9°  Overcast" and page.weather.later.text() == "No rain expected"
        page.weather.clicked.emit()
        assert opened == [weather]
        calendar['calendars'][0]['why'] = "it can't be reached"
        page.update_data(snapshot(calendar=calendar, weather=weather))
        assert page.weather.isHidden() and not page.problem.isHidden()

    def test_only_days_with_something(self, qapp, monkeypatch):
        """Empty days are left out, and what goes on for days shows once, where it begins."""
        for where in ('calendar', 'calendar_faces'):
            monkeypatch.setattr(f'ui.board.{where}.date', type('Day', (date,), {'today': classmethod(lambda cls: date(2026, 12, 29))}))
        face, midnight = DaysFace(), date(2026, 12, 30)
        face.resize(564, 618)

        def days(*events):
            face._calendar = {'calendars': [{'id': 'a', 'color': 'mint', 'at': 1}], 'events': list(events)}
            face.redraw()
            face.grab()
            assert all(r.bottom() <= 618 for _, r in face.squares())
            return face.tiles()
        assert days() == days(self.event(1), self.event(-36, 72, True)) == []       # Today is on the other side
        trip = self.event(12 + 72, 24 * 6, True, title="Ski trip")
        found = days(self.event(20), trip, self.event(24 * 40, title="A name that is far too long for a single line here"))
        assert [d for d, *_ in found] == [midnight, midnight + timedelta(days=3), date(2027, 2, 7)]
        assert [words for _, _, words in found[1][2]] == ["Ski trip", "until Thu 7 Jan"] and len(found[2][2]) == 2
        found = days(*(self.event(20 + i / 4) for i in range(5)))
        assert len(found[0][2]) == 3 and found[0][3] == 2
        assert len(days(*(self.event(20 + 24 * i) for i in range(30)))) == 8
        spots = [r for _, r, *_ in days(*(self.event(20 + 24 * (i // 3) + i % 3) for i in range(60)))]
        assert not any(a.intersects(b) for a in spots for b in spots if a is not b)

    def test_the_colours_are_told(self, app):
        calendar, legend = with_events(app.calendars), Legend()
        legend.resize(300, 64)
        for why in ("", "it can't be reached"):
            calendar['calendars'][0]['why'] = why
            legend.show_calendar(calendar)
            legend.redraw()
            assert not legend.grab().isNull()

    def test_a_link_that_hides_what_is_on(self, book):
        """The public address of Google only says "Busy", and nobody was told why."""
        answer = [ics("DTSTART:20261228T150000\nSUMMARY:Busy", "DTSTART:20270112T150000\nSUMMARY:Busy")]
        now = [self.NOW]
        monitor = CalendarMonitor(book, lambda url: answer[0], lambda: now[0])
        book.add("Home", SECRET)
        monitor.refresh()
        assert "secret address" in monitor.snapshot()['calendars'][0]['why'] and len(monitor.snapshot()['events']) == 2
        answer[0], now[0] = ics("DTSTART:20261228T150000\nSUMMARY:Busy", "DTSTART:20270112T150000\nSUMMARY:Dentist"), now[0] + 601
        monitor.refresh()
        assert monitor.snapshot()['calendars'][0]['why'] == ""

    def test_agents_need_leave_here_too(self, app):
        app.update_ui(snapshot(calendar=with_events(app.calendars)))
        assert "Dentist" not in app.looking_at('calendar')[1]


class TestAgents:
    def test_only_with_permission(self, app, tell):
        tell('page add Desk one calendar')
        app.update_ui(snapshot(calendar=with_events(app.calendars)))
        app.chat.agents, app.chat._process = {'claude': SimpleNamespace(id='claude', name="Claude")}, object()       # As if someone just asked it something
        try:
            for words in (['show', 'calendar'], ['Show', 'Calendar'], ['SHOW', 'calendar', '']):
                assert "Dentist" not in json.dumps(app.chat.from_agent(words))
            assert "switched off" in app.chat.from_agent(['show', 'calendar'])['text']
            assert "Dentist" not in app.looking_at('desk')[1] and "switched off" in app.looking_at('desk')[1]
            app.calendars.allow('claude', True)
            assert "Dentist" in app.chat.from_agent(['show', 'calendar'])['text'] and "Dentist" in app.looking_at('desk')[1]
            assert SECRET not in json.dumps(app.remote_state(), default=str)
        finally:
            app.chat._process = None
        assert "Dentist" in tell('show calendar')['text']          # The person's own command line


@pytest.fixture
def phone(qapp, tmp_path, photos):
    bridge = RemoteBridge()
    bridge.calendars, bridge.photos = CalendarBook(str(tmp_path / "c.json")), photos
    bridge.chat = {'agents': [{'id': 'claude', 'name': "Claude"}]}
    door = socket.socket()
    door.bind(('127.0.0.1', 0))
    door.listen()
    server = uvicorn.Server(uvicorn.Config(PhoneApp(bridge).app, log_level="error"))
    threading.Thread(target=lambda: server.run(sockets=[door]), daemon=True).start()
    bridge.pairing.check = lambda _cookie: True
    bridge.at = f"http://127.0.0.1:{door.getsockname()[1]}/api"
    yield bridge
    server.should_exit = True


class TestPhone:
    def test_calendars(self, phone):
        def do(action, **body):
            return requests.post(f"{phone.at}/calendar/{action}", json=body, timeout=10)
        assert do('add', name="Work", url=SECRET).status_code == 200
        wrong = do('add', name="Work", url=SECRET)
        assert wrong.status_code == 422 and "already" in wrong.json()['detail']
        key = phone.calendars.all()[0]['id']
        assert [do('paint', id=key, color='sky').status_code, do('paint', id=key, color='red').status_code] == [200, 422]
        assert do('agent', agent='claude', on=True).status_code == 200 and phone.calendars.may_read('claude')
        assert do('agent', agent='someone', on=True).status_code == 404 and do('open').status_code == 404
        assert do('remove', id=key).status_code == 200 and phone.calendars.all() == []

    def test_photos(self, phone, tmp_path):
        data = open(picture(tmp_path / "x.jpg"), 'rb').read()
        assert requests.post(f"{phone.at}/photos", data=data, timeout=10).status_code == 200
        assert requests.post(f"{phone.at}/photos", data=b"nothing", timeout=10).status_code == 422
        assert requests.post(f"{phone.at}/photos", data=b"x" * 8_000_001, timeout=10).status_code == 413
        found = requests.get(f"{phone.at}/photos", timeout=10).json()['photos']
        assert sorted(p['mine'] for p in found) == [False, False, True]
        got = requests.get(f"{phone.at}/photos/{found[0]['id']}", timeout=10)
        assert got.headers['content-type'] == "image/jpeg" and got.content[:3] == b"\xff\xd8\xff"
        assert requests.get(f"{phone.at}/photos/passwd", timeout=10).status_code == 404
        codes = [requests.post(f"{phone.at}/photos/{p['id']}/remove", timeout=10).status_code for p in found]
        assert sorted(codes) == [200, 422, 422]

    def test_nothing_without_pairing(self, phone):
        phone.pairing.check = lambda _cookie: False
        assert [requests.get(f"{phone.at}/photos", timeout=10).status_code, requests.post(f"{phone.at}/photos", timeout=10).status_code,
                requests.post(f"{phone.at}/calendar/add", timeout=10).status_code] == [401] * 3
