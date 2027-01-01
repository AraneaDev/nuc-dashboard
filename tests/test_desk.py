"""The timer, the note and the websites: on a widget, on their sheets, in words and from a phone."""
import os
import socket
import stat
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
import requests
import uvicorn
from PyQt6.QtTest import QTest

from api_server import PhoneApp, RemoteBridge
from desk import LONGEST_NOTE, Desk
from logic.sites import Site, SiteMonitor, is_near, look, parse_site, read_sites
from options import option
from pagebook import Refused
from ui.board.desk import NoteFace, clock_text
from ui.dialogs import NoteDialog, SitesDialog, TimerDialog

from .app import snapshot
from .test_commands import tell  # noqa: F401 (fixture)
from .test_touch import app, finger  # noqa: F401 (fixtures)


class Clock:
    now = 1_000_000.0

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def desk(qapp, tmp_path, clock):
    return Desk(str(tmp_path / "own" / "desk.json"), clock=clock)


class TestTimer:
    def test_runs_pauses_and_goes_off_once(self, desk, clock):
        said = []
        desk.over.connect(said.append)
        desk.run_timer(300)
        clock.now += 100
        assert desk.left == 200
        desk.pause()
        clock.now += 1000
        assert desk.left == 200 and desk.state == 'paused'
        desk.resume()
        desk.add_time(60)
        assert desk.left == 260
        clock.now += 261
        desk._look()
        desk._look()
        assert said == ["The timer is over: 5 min"] and desk.state == 'over'
        desk.stop_timer()
        assert desk.state == 'idle'

    @pytest.mark.parametrize("away, state, said", [(100, 'running', 0), (400, 'over', 1), (5000, 'idle', 0)])
    def test_goes_on_after_a_restart(self, desk, clock, away, state, said):
        desk.run_timer(300)
        clock.now += away
        again, heard = Desk(desk._path, clock=clock), []
        again.over.connect(heard.append)
        again.start()
        assert again.state == state and len(heard) == said

    def test_refuses(self, desk):
        for wrong in (lambda: desk.run_timer(2), lambda: desk.run_timer(90_000), desk.pause, desk.resume):
            with pytest.raises(Refused):
                wrong()
        desk.run_timer(60)
        for wrong in (lambda: desk.add_time(-10), lambda: desk.add_time(86_400), desk.resume):
            with pytest.raises(Refused):
                wrong()
        assert desk.left == 60

    def test_the_figures(self):
        assert [clock_text(s) for s in (0, 0.2, 59.9, 60, 3899.5, 7200)] == ["0:00", "0:01", "1:00", "1:00", "1:05:00", "2:00:00"]


class TestNote:
    def test_is_kept_for_this_user_only(self, desk):
        desk.write("  Milk, bread \n")
        assert Desk(desk._path).note == "Milk, bread"
        assert stat.S_IMODE(os.stat(desk._path).st_mode) == 0o600
        with pytest.raises(Refused):
            desk.write("x" * (LONGEST_NOTE + 1))
        assert desk.note == "Milk, bread"

    @pytest.mark.parametrize("kept", ["", "[]", '{"note": 5, "timer": 3}', '{"timer": {"state": "running", "length": "x"}}',
                                      '{"timer": {"state": "odd"}}'])
    def test_a_file_someone_broke(self, desk, kept):
        os.makedirs(os.path.dirname(desk._path))
        with open(desk._path, 'w') as f:
            f.write(kept)
        assert Desk(desk._path).state == 'idle'

    def test_the_type_follows_the_length(self, qapp):
        face = NoteFace()
        face.resize(352, 260)
        sizes = []
        for note in ("Milk", "Call the plumber about the kitchen tap, and ask what the boiler costs", "word " * 40,
                     "Donaudampfschifffahrtsgesellschaft"):
            face.show_note(note)
            font, lines = face.lines()
            sizes.append(font.pixelSize())
            assert not lines[-1].endswith("…"), note
        assert sizes[0] == 52 > sizes[1] > sizes[2] and sizes[3] < 52
        face.show_note("word " * 79)
        assert face.lines()[1][-1].endswith("…")


class Answer(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(int(self.path[1:]))
        self.end_headers()

    def log_message(self, *_):
        pass


class TestSites:
    @pytest.mark.parametrize("line, site", [
        ("My site https://example.org/a", ("My site", "https://example.org/a")), ("NAS http://10.0.0.5:8080", ("NAS", "http://10.0.0.5:8080")),
        ("https://example.org", None), ("A ftp://example.org", None), ("A https://", None), ("A https://me:pw@example.org", None),
        ("A https://example.org:99999", None), (5, None)])
    def test_reading_a_line(self, line, site):
        assert parse_site(line) == site

    def test_reading_the_list(self):
        assert read_sites(["A http://a.nl", "no", "B http://a.nl"]) == [("B", "http://a.nl")] and read_sites("x") == []
        assert len(read_sites([f"S{i} http://a{i}.nl" for i in range(20)])) == 10
        with pytest.raises(Refused):
            option('sites.list').read(["example.org"])

    def test_what_is_near(self):
        assert all(is_near(u) for u in ("http://10.0.0.5", "http://nas:80", "https://cloud.local", "http://[::1]/", "http://127.0.0.1"))
        assert not any(is_near(u) for u in ("https://example.org", "https://1.1.1.1"))

    def test_looking(self):
        server = HTTPServer(('127.0.0.1', 0), Answer)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        at = f"http://127.0.0.1:{server.server_port}"
        try:
            assert [look(f"{at}/{code}")[0] for code in (200, 204, 401, 403, 404, 500, 503)] == [True] * 4 + [False] * 3
            assert look(f"{at}/500")[2] == "it gives error 500"
        finally:
            server.shutdown()
            server.server_close()
        assert look(at) == (False, None, "it can't be reached")

    def test_down_after_two_misses_and_back_after_one_answer(self, clock):
        answers = [(True, 20, ""), (False, None, "no answer in time"), (True, 20, ""), (False, None, "x"),
                   (False, None, "x"), (False, None, "x"),
                   (True, 30, "")]
        monitor, sites = SiteMonitor(lambda _u: answers.pop(0), clock), [("A", "https://a.nl")]
        assert monitor.snapshot(sites)[0]['up'] is None and monitor.due(sites) and not monitor.due([])
        said, up = [], []
        for _ in range(7):
            said += monitor.refresh(sites)
            up.append(monitor.snapshot(sites)[0]['up'])
        assert said == ["A is down: x", "A is back"] and up == [True, True, True, True, False, False, True]
        assert not monitor.due(sites) and monitor.due([*sites, ("B", "https://b.nl")])

    def test_without_internet_only_the_home_network_counts(self, clock):
        asked = []
        monitor = SiteMonitor(lambda u: asked.append(u) or (False, None, "x"), clock)
        sites = [("A", "https://a.nl"), ("NAS", "http://nas")]
        said = monitor.refresh(sites, online=False) + monitor.refresh(sites, online=False)
        assert set(asked) == {"http://nas"} and said == ["NAS is down: x"]
        assert [s['up'] for s in monitor.snapshot(sites)] == [None, False]


SITES = [Site("Blog", "https://a.nl", True, 84, "", 1).__dict__, Site("Shop", "https://b.nl", False, None, "no answer in time", 1).__dict__]


class TestOnTheScreen:
    def page(self, app, *widgets):
        assert app.commands.run(['page', 'add', 'Desk', 'large-two', *widgets])['ok']
        app.show_page('desk')
        for _ in range(100):        # A busy machine takes longer to slide the page in
            QTest.qWait(50)
            if hasattr(app.stack.currentWidget(), 'parts') and not app.stack.moving:
                break
        return app.stack.currentWidget().parts

    def test_widgets_follow_at_once(self, app):
        timer, note, sites = self.page(app, 'timer', 'note', 'sites')
        app.desk.run_timer(600)
        app.desk.write("Milk")
        assert timer.face.text() == "10:00" and note.face._note == "Milk"
        app.update_ui(snapshot(sites=SITES))
        assert sites.count.value.text() == "1/2" and sites._rows[0][1].text() == "Shop"
        assert app.remote_state()['timer']['left'] > 598 and app.remote_state()['note'] == "Milk"
        assert app.bridge.own == [{'id': 'desk', 'layout': 'large-two', 'widgets': ['timer', 'note', 'sites']}]

    def test_a_tap_opens_the_sheet(self, app, finger, monkeypatch):
        opened = []
        for sheet in (TimerDialog, NoteDialog, SitesDialog):
            monkeypatch.setattr(sheet, 'exec', lambda self: opened.append(type(self)))
        for part in self.page(app, 'timer', 'note', 'sites'):
            spot = part.mapTo(app, part.rect().center())
            finger.tap(spot.x(), spot.y())
        assert opened == [TimerDialog, NoteDialog, SitesDialog]

    def test_the_timer_sheet(self, app):
        sheet = TimerDialog(app.desk, app)
        sheet.open()
        assert not sheet.pause.isEnabled()
        sheet.times[5].click()
        sheet.more.click()
        assert app.desk.state == 'running' and 359 < app.desk.left <= 360
        sheet.pause.click()
        assert app.desk.state == 'paused' and sheet.pause.text() == "Go on"
        sheet.off.click()
        assert app.desk.state == 'idle'
        app.desk._set('over', 60)
        sheet.reject()
        assert app.desk.state == 'idle'          # Seen

    def test_the_end_stays_on_screen_and_shows_at_night(self, app):
        app.alert_overlay.hide_alert()
        app.darken()
        app.desk.run_timer(60)
        app.desk._timer['ends'] = 0
        app.desk._look()
        assert app.alert_overlay.message == "The timer is over: 1 min" and not app.alert_overlay._timer.isActive()
        assert app.alert_overlay.layer > app._night_screen.layer
        assert app.bridge.action['message'] == "The timer is over: 1 min"

    def test_the_note_sheet_keeps_what_is_on_it(self, app):
        sheet = NoteDialog(app.desk, app)
        sheet.open()
        sheet.text.setPlainText("Buy " + "x" * LONGEST_NOTE)
        assert "too long" in sheet.room.text()
        sheet.reject()
        assert app.desk.note.startswith("Buy x") and len(app.desk.note) == LONGEST_NOTE

    def test_the_websites_sheet(self, app, monkeypatch):
        sheet = SitesDialog(app.config, {}, app)
        sheet.open()
        for name, address, good in (("", "a.nl", False), ("Blog", "", False), ("Blog", "not good", False), ("Blog", "a.nl", True),
                                    ("Again", "https://a.nl", False), ("Shop", "https://b.nl", True)):
            sheet.name.setText(name)
            sheet.address.setText(address)
            before = len(sheet._sites)
            sheet.add.click()
            assert len(sheet._sites) == before + good, address
        assert app.config.get_nested('sites', 'list') == ["Blog https://a.nl", "Shop https://b.nl"]
        sheet.fill({'sites': SITES})
        assert sheet._rows["https://a.nl"][1].text() == "84 ms" and "no answer" in sheet._rows["https://b.nl"][1].text()
        monkeypatch.setattr('ui.dialogs.desk.ask', lambda *a, **k: True)
        sheet._remove("Blog", "https://a.nl")
        assert app.config.get_nested('sites', 'list') == ["Shop https://b.nl"]


class TestInWords:
    def test_the_timer(self, app, tell):
        for words, left in (("timer 10", 600), ("timer 30s", 30), ("timer 1h30m", 5400), ("timer add 5m", 5700)):
            tell(words)
            assert left - 2 < app.desk.left <= left, words
        tell("timer pause")
        tell("timer resume")
        tell("timer stop")
        assert app.desk.state == 'idle'
        for wrong in ("timer", "timer soon", "timer 5x", "timer 5m 3m", "timer add", "timer pause", "timer 2s", "timer 1m-", "timer never"):
            tell(wrong, ok=False)

    def test_the_note_and_undo(self, app, tell):
        tell("note Milk and bread")
        tell("page main news")
        tell("note empty")
        assert app.desk.note == ""
        tell("undo")
        assert app.desk.note == "Milk and bread" and app.book.main == 'news'
        tell("undo")
        app.desk.write("Something else")
        assert "changed again" in tell("undo", ok=False)['text'] and app.desk.note == "Something else"

    def test_an_agent_needs_a_yes_for_an_address(self, app, tell):
        assert app.commands.needs_yes(['set', 'sites.list', "A https://a.nl"]) and not app.commands.needs_yes(['timer', '5m'])
        tell("show sites")
        assert tell("show timer")['data']['state'] == 'idle'

    def test_from_the_phone(self, app):
        app.phone.desk('timer', 300)
        app.phone.desk('note', "From the phone")
        assert app.desk.state == 'running' and app.desk.note == "From the phone"
        app.phone.desk('resume', None)
        assert app.bridge.action['state'] == 'failed'


def test_the_phone_api_checks_what_it_gets(qapp):
    bridge, got = RemoteBridge(), []
    bridge.sig_desk.connect(lambda action, value: got.append((action, value)))
    door = socket.create_server(("127.0.0.1", 0))
    server = uvicorn.Server(uvicorn.Config(PhoneApp(bridge).app, log_level="error"))
    threading.Thread(target=lambda: server.run(sockets=[door]), daemon=True).start()

    def code(action, value=None):
        return requests.post(f"http://127.0.0.1:{door.getsockname()[1]}/api/desk/{action}", json={'value': value}, timeout=10).status_code
    try:
        bridge.pairing.check = lambda _cookie: False
        assert code('stop') == 401
        bridge.pairing.check = lambda _cookie: True
        assert [code('timer', 300), code('note', "Hi"), code('pause', "x")] == [200] * 3
        assert [code(*w) for w in (('timer',), ('timer', "300"), ('timer', True), ('timer', -5), ('timer', 90_000), ('note', 5),
                                   ('note', "x" * 401))] == [422] * 7
        assert code('launch') == 404
    finally:
        server.should_exit = True
    qapp.processEvents()
    assert got == [('timer', 300), ('note', "Hi"), ('pause', None)]
