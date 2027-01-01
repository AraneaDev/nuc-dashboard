"""The phone as a remote control: what it hears about the screen, and what it can do with it."""
import asyncio
import json
import re
import time
from pathlib import Path

import pytest
from PyQt6.QtCore import QPoint, QTimer
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QLineEdit, QPushButton

from api_server import REMINDER_ACTIONS, ApiServerThread
from pagebook import Refused
from pairing import PairingManager
from phone_state import build_live, build_phone
from screen_remote import SCREEN_ACTIONS, fits
from tests.app import make_app, snapshot
from tests.test_pairing import call
from ui.dialogs import PairingDialog, ReminderDialog, RemindersDialog, SharedDialog
from ui.layers import open_slabs

TEMPLATES = Path(__file__).parent.parent / "src/ui/templates"


@pytest.fixture
def app(qapp, tmp_path):
    window = make_app(tmp_path)
    window.assistant.errands._agent = lambda: None
    yield window


@pytest.fixture
def screen(app):
    return app.phone.screen


def on(app, page):
    app.stack.setCurrentIndex(app.book.ids.index(page))
    app.update_ui(app._last_data)


def test_the_sheet_with_a_pairing_code_is_private():
    assert PairingDialog.private


def with_sheet(sheet, look):
    """Open a sheet, run look() while it is open, and close it."""
    got = []

    def go():
        try:
            got.append(look())
        finally:
            sheet.reject()
    QTimer.singleShot(0, go)
    sheet.exec()
    return got[0]


class TestValues:
    @pytest.mark.parametrize("action, value, good", [
        ('pause', True, True), ('pause', 1, False), ('close', None, True), ('scroll', 1, True), ('scroll', True, False),
        ('move', [3, -4], True), ('move', [3], False), ('move', [1e9, 0], False), ('move', "ab", False),
        ('type', "hello", True), ('type', "x" * 5000, False), ('quote', 'bitcoin', True),
    ])
    def test_fits(self, action, value, good):
        assert bool(fits(action, value)) is good


class TestState:
    def test_per_page(self, app, screen):
        on(app, 'news')
        assert screen.state()['story']['index'] == 1 and screen.state()['story']['count'] == 5
        on(app, 'system')
        assert screen.state()['page'] == 'system' and screen.state()['range'] == 0 and 'story' not in screen.state()
        on(app, 'markets')
        assert screen.state()['quote']
        on(app, 'logs')
        assert screen.state()['filter'] == 0

    def test_a_private_sheet_keeps_its_name(self, app, screen):
        sheet = RemindersDialog(app.reminders, app)
        sheet.private = True
        about = with_sheet(sheet, lambda: screen.state()['sheet'])
        assert about['private'] and not about['title']

    def test_a_phone_gets_all_it_needs(self, app):
        state = build_phone(app.bridge.get_data(), app.bridge)
        assert state['shown'][0] == 'home' and set(state['shown']) <= set(state['page_ids'])
        json.dumps(state)
        live = build_live(app.bridge)
        assert {'screen', 'devices', 'timer', 'reminders', 'note', 'action'} <= set(live)
        json.dumps(live)


def test_the_phone_tells_what_is_left_of_the_agents(app):
    now = time.time()
    usage = [{'id': 'codex', 'name': "Codex", 'tokens': None, 'tokens_about': "", 'at': now, 'failed': False,
              'limits': [{'name': "Week", 'left': 17, 'resets': now + 60}]}]
    app.update_ui(snapshot(usage=usage))
    limit = build_phone(app.bridge.get_data(), app.bridge)['usage'][0]['limits'][0]
    assert limit['text'] == "17% left" and limit['tone'] == 'warn' and limit['resets'].startswith("resets")


class TestDoing:
    def test_pages(self, app, screen):
        on(app, 'home')
        screen.turn(1)
        assert app.rotation.held
        screen.do('pause', True)
        assert app.rotation.paused
        screen.do('pause', False)

    def test_dark_and_light(self, app, screen):
        screen.do('dark', True)
        assert app.is_dark and screen.state()['dark']
        screen.do('dark', False)
        assert not app.is_dark

    def test_on_the_page_that_shows(self, app, screen):
        on(app, 'news')
        screen.do('story', 1)
        assert screen.state()['story']['index'] == 2
        with pytest.raises(Refused):
            screen.do('range', 24)          # That was a moment ago
        on(app, 'markets')
        screen.do('quote', 'ethereum')
        assert screen.state()['quote'] == 'ethereum'
        on(app, 'logs')
        screen.do('filter', 2)
        assert screen.state()['filter'] == 2

    def test_a_sheet_is_in_the_way(self, app, screen):
        on(app, 'news')

        def look():
            with pytest.raises(Refused):
                screen.do('story', 1)
            return screen.state()['sheet']['title']
        assert with_sheet(RemindersDialog(app.reminders, app), look) == "Reminders"

    def test_close(self, app, screen):
        sheet = RemindersDialog(app.reminders, app)
        QTimer.singleShot(0, lambda: screen.do('close'))
        sheet.exec()
        assert screen.sheet is None

    def test_nothing_private_can_be_touched(self, app, screen):
        sheet = RemindersDialog(app.reminders, app)
        sheet.private = True

        def look():
            for action, value in (('scroll', 1), ('tap', None), ('move', [1, 1]), ('type', "1234"), ('enter', None)):
                with pytest.raises(Refused):
                    screen.do(action, value)
            return True
        assert with_sheet(sheet, look)

    def test_a_phone_cannot_lock_itself_out(self, app, screen):
        """Whatever is open can be closed from a phone, and nothing it opens is private."""
        sheet = RemindersDialog(app.reminders, app)
        sheet.private = True
        QTimer.singleShot(0, lambda: screen.do('close'))
        sheet.exec()
        assert screen.sheet is None
        assert not app.calendars.all()
        with pytest.raises(Refused, match="no calendar"):       # It opened the sheet that asks for a secret link
            screen.do('open', 'calendar')
        assert screen.sheet is None
        for name in screen._openers:
            seen = []

            def look():
                if screen.sheet:
                    seen.append(screen.state()['sheet']['private'])
                    screen.do('close')
            QTimer.singleShot(300, look)
            if name != 'calendar':
                screen.do('open', name)
                assert seen in ([], [False]), name
                QTest.qWait(320)
            assert screen.sheet is None, name

    def test_the_newest_of_two_sheets(self, app, screen):
        under, over = RemindersDialog(app.reminders, app), ReminderDialog(app.reminders, app)
        seen = []

        def look():
            seen.append(screen.state()['sheet']['title'])
            under.private = True        # Also when it is the lower one
            seen.append(screen.state()['sheet']['private'])
            with pytest.raises(Refused):
                screen.do('type', "x")
            under.private = False
            screen.do('close')
            seen.append(screen.state()['sheet']['title'])
            under.reject()
        QTimer.singleShot(0, lambda: QTimer.singleShot(0, look) or over.exec())
        under.exec()
        assert seen == ["New reminder", True, "Reminders"]

    def test_nothing_a_phone_sends_ends_the_dashboard(self, app, screen, monkeypatch):
        sheet = RemindersDialog(app.reminders, app)
        sheet.turner.watch(None)
        assert with_sheet(sheet, lambda: screen.do('scroll', 1)) is None
        monkeypatch.setattr(screen, 'do', lambda *_: 1 / 0)
        app.phone.steer('scroll', 1)
        assert app.bridge.action['state'] == 'failed'

    def test_locked(self, app, screen, monkeypatch):
        monkeypatch.setattr(app.lock_screen, 'is_open', True)
        for action, value in (('tap', None), ('type', "x"), ('close', None), ('open', 'calendar')):
            with pytest.raises(Refused):
                screen.do(action, value)
        with pytest.raises(Refused):
            screen.share("", "Hello", "", "")


class TestTyping:
    @pytest.fixture
    def field(self, app):
        field = QLineEdit("Hi !", app)
        field.setPlaceholderText("A name")
        field.show()
        field.setCursorPosition(3)
        app.keyboard.open_for(field)
        yield field
        app.keyboard.close_keys()

    def test_what_the_phone_typed_so_far(self, app, screen, field):
        assert screen.state()['typing']['name'] == "A name"
        for words in ("y", "yo", "you", "yo"):
            screen.do('type', words)
        assert field.text() == "Hi yo!"
        screen.do('enter')
        assert screen.state()['typing'] is None

    def test_never_a_password(self, app, screen, field):
        field.setEchoMode(QLineEdit.EchoMode.Password)
        assert screen.state()['typing'] is None
        with pytest.raises(Refused):
            screen.do('type', "1234")


class TestTrackpad:
    def test_moves_and_taps(self, app, screen, qapp):
        taps, target = [], QPushButton("Here", app)
        target.setGeometry(100, 100, 200, 100)
        target.clicked.connect(lambda: taps.append(1))
        target.show()
        target.raise_()
        screen.do('move', [-2000, -2000])
        assert screen.pointer.spot == QPoint(0, 0)
        screen.do('move', [150, 140])
        screen.do('tap')
        QApplication.processEvents()
        assert taps == [1]
        target.deleteLater()


class TestSharing:
    def test_text_and_photo(self, app, screen, monkeypatch):
        import screen_remote
        seen = []
        monkeypatch.setattr(SharedDialog, 'choose', lambda self: seen.append(self) or 'note')
        monkeypatch.setattr(screen_remote.PhotoDialog, 'exec', lambda self: seen.append('photo'))
        screen.share("", "Milk is gone", "", "")
        assert app.desk.snapshot()['note'] == "Milk is gone"
        monkeypatch.setattr(app, 'show_news_detail', seen.append)
        screen.share("A story", "A story", "https://example.com/a", "")
        assert seen[-1]['source'] == "example.com" and seen[-1]['summary'] == ""


    def test_a_new_one_takes_the_place_of_the_last(self, app, screen):
        deep = []

        def share_on(n):
            deep.append(len(open_slabs(app)))
            if n:
                QTimer.singleShot(50, lambda: share_on(n - 1))
                screen.share("", f"Text {n}", "", "")
            else:
                screen.sheet.dismiss()
        QTimer.singleShot(0, lambda: share_on(4))
        screen.share("", "The first", "", "")
        assert deep == [1] * 5 and screen.sheet is None


class TestRoutes:
    @pytest.fixture
    def api(self, app, tmp_path):
        bridge = app.bridge
        bridge.pairing = PairingManager(str(tmp_path / "devices.json"))
        cookie = bridge.pairing.confirm(*bridge.pairing.start('Phone'))
        server = ApiServerThread(bridge)

        def ask(path, body=None, paired=True):
            status, _, out = call(server.app, "GET" if body is None else "POST", path, body, cookie=cookie if paired else None)
            return status, out
        ask.server, ask.cookie = server, cookie
        return ask

    def test_only_paired_phones(self, api):
        for path in ("/api/screen/dark", "/api/share", "/api/reminders/add"):
            assert api(path, {'value': True}, paired=False)[0] == 401
        assert api("/api/live", paired=False)[0] == 401

    def test_screen(self, app, api):
        assert api("/api/screen/dark", {'value': True})[0] == 200
        QApplication.processEvents()
        assert app.is_dark
        app.light()
        assert api("/api/screen/dark", {'value': "yes"})[0] in (400, 422)
        assert api("/api/screen/reboot", {'value': None})[0] in (400, 404, 422)

    def test_reminders(self, app, api):
        at = time.strftime("%Y-%m-%dT%H:%M", time.localtime(time.time() + 7200))
        assert api("/api/reminders/add", {'text': "Bins", 'at': at, 'every': ""})[0] == 200
        QApplication.processEvents()
        made = app.reminders.all()[0]
        assert made['text'] == "Bins"
        assert api("/api/reminders/remove", {'id': str(made['id'])})[0] == 200
        QApplication.processEvents()
        assert not app.reminders.all()
        assert api("/api/reminders/add", {'text': "Bins"})[0] == 422 and set(REMINDER_ACTIONS) == {'add', 'done', 'later', 'remove'}

    def test_share(self, app, api):
        got = []
        app.bridge.sig_share.disconnect()
        app.bridge.sig_share.connect(got.append)
        assert api("/api/share", {'text': "Look: https://example.com/a"})[0] == 200
        assert got[0]['link'] == "https://example.com/a" and got[0]['text'] == "Look:"
        for wrong in ({}, {'link': "file:///etc/passwd"}, {'link': "javascript:alert(1)"}, {'photo': "../../x"}):
            assert api("/api/share", wrong)[0] == 422

    def test_live_ends_for_a_removed_phone(self, app, api, monkeypatch):
        import api_server
        monkeypatch.setattr(api_server, 'STILL_THERE_S', 0.05)
        monkeypatch.setattr(api_server, 'LIVE_S', 0.01)

        class Request:
            cookies = {}
            count = 0

            async def is_disconnected(self):
                self.count += 1
                app.bridge.chat = {'n': self.count}         # Always something new to tell
                return self.count > 500

        async def listen():
            return [text async for text in api.server._live(Request())]
        assert len(asyncio.run(listen())) < 50

    def test_live_says_what_changes(self, app, api):
        class Request:
            cookies = {}
            asked = 0

            async def is_disconnected(self):
                self.asked += 1
                if self.asked == 3:
                    app.bridge.screen = {**app.bridge.screen, 'page': 'news'}
                return self.asked > 6

        async def listen():
            return [text async for text in api.server._live(Request())]
        said = asyncio.run(listen())
        assert [s.split("\n")[0] for s in said] == ["event: now", "event: chat", "event: now"]
        assert json.loads(said[2].split("data: ")[1])['screen']['page'] == 'news'


class TestThePage:
    """The phone's page itself has to know the same words as the server."""

    page = property(lambda _self: (TEMPLATES / "mobile.html").read_text())

    def test_only_actions_that_exist(self):
        used = set(re.findall(r'(?:doing|onScreen|seg)\("(\w+)"', self.page)) | set(re.findall(r'"/api/screen/(\w+)"', self.page))
        assert used and used <= set(SCREEN_ACTIONS), used - set(SCREEN_ACTIONS)

    def test_opens_what_can_be_opened(self, app, screen):
        opened = set(re.findall(r'doing\("open", "(\w+)"', self.page))
        assert opened and opened <= set(screen._openers)

    def test_a_part_for_every_page(self, app):
        parts = self.page.split("const PARTS = {")[1].split("\n};")[0]
        assert set(re.findall(r"^  (\w+): ", parts, re.M)) == set(app.book.ids)

    def test_an_open_list_of_calendars_follows_along(self):
        """It was drawn once, and said "Reading…" until someone opened it again."""
        assert 'data-read="' in self.page and "drawRead();" in self.page.split("function render() {")[1][:200]

    def test_its_ids_exist(self):
        """A misspelled id would only show on a phone."""
        wanted = set(re.findall(r'\$\("#([\w-]+)"\)', self.page))
        assert not wanted - set(re.findall(r'id="([\w-]+)"', self.page))

    def test_sharing_from_other_apps(self):
        manifest = json.loads((TEMPLATES / "manifest.json").read_text())
        assert manifest['share_target']['action'] == "/share" and "'/share'" in (TEMPLATES / "sw.js").read_text()


def test_the_page_has_a_layout_for_tablets():
    """On its side a tablet gets the places on a rail; upright, everything keeps to one width."""
    page = (TEMPLATES / "mobile.html").read_text()
    assert "@media (min-width: 600px)" in page and "@media (min-width: 900px)" in page
    wide = page[page.index("On its side: the places on a rail"):]
    assert ".dock { grid-area: 1 / 1" in wide and 'matchMedia("(min-width: 900px)")' in page      # Both halves change at the same width


def test_a_command_to_approve_shows_in_full():
    page = (TEMPLATES / "mobile.html").read_text()
    assert "m.details" in page and "esc(command)" in page and "esc(about)" in page
    style = next(line for line in page.splitlines() if line.startswith(".msg.ask .mono"))
    assert "pre-wrap" in style and "ligatures: none" in style and "anywhere" in style
