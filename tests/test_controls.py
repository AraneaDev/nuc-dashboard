"""The Controls sheet: what it asks, everything that opens it, and settings from when it was a page."""
from unittest.mock import MagicMock

import pytest
from PyQt6.QtCore import QTimer
from PyQt6.QtTest import QTest

from config import ConfigManager
from pagebook import PageBook
from permissions import State
from refusal import Refused
from screen_remote import ScreenRemote
from spoken import Around, understand
from tests.app import make_app, snapshot
from ui.dialogs import ControlsDialog, PermissionsDialog
from ui.layers import open_slabs

ASKS = ('update', 'docker', 'network', 'restart', 'quit', 'reboot', 'shutdown')


@pytest.fixture
def app(qapp, tmp_path):
    window = make_app(tmp_path)
    window.actions.do = MagicMock()
    window.restart_app, window.actions.install_updates = MagicMock(), MagicMock()
    return window


@pytest.fixture
def asked(monkeypatch):
    """Every question, answered with yes."""
    titles = []
    monkeypatch.setattr('ui.dialogs.controls.ask', lambda title, *_: titles.append(title) or True)
    return titles


def sheets(app) -> list:
    return [s for s in open_slabs(app) if isinstance(s, ControlsDialog)]


def with_sheet(app, then, open_it=None):
    """Open the sheet, do something with it, and close it. Returns what `then` gave."""
    got = []

    def look():
        there = sheets(app)
        try:
            got.append(then(there[-1]) if there else None)
        finally:
            for sheet in sheets(app):
                sheet.reject()
    QTimer.singleShot(150, look)
    (open_it or app.sheets.controls)()
    for _ in range(40):
        if got:
            break
        QTest.qWait(25)
    return got[0]


class TestSheet:
    def test_says_how_many_updates_wait(self, qapp):
        for updates, text in (({'count': 14, 'reboot': True}, "14 updates waiting, reboot needed"), ({'count': 0, 'reboot': False}, "Up to date"),
                              ({}, "Updates, restarts and power")):
            sheet = ControlsDialog(updates)
            assert sheet.state.text() == text and sheet.about() == ("Controls", text)

    def test_everything_asks_first(self, qapp, monkeypatch):
        titles = []
        monkeypatch.setattr('ui.dialogs.controls.ask', lambda title, *_: titles.append(title))
        sheet = ControlsDialog({'count': 3})
        for key in ASKS:
            sheet.tiles[key].click()
        assert tuple(sheet.tiles) == ASKS and len(titles) == len(ASKS) and sheet.wanted is None

    def test_a_yes_is_what_it_gives(self, qapp, asked):
        for key in ASKS:
            sheet = ControlsDialog({})
            sheet.tiles[key].click()
            assert sheet.wanted == key

    def test_what_is_not_allowed_says_so(self, app):
        app.rights.state = State(kinds=frozenset({'power'}))
        details = with_sheet(app, lambda s: {k: t.detail for k, t in s.tiles.items()})
        assert details['update'] == details['network'] == "Not allowed yet" and details['reboot'] == "Offline for minutes"

    def test_what_is_not_allowed_leads_to_allowing_it(self, app, asked, monkeypatch):
        opened = []
        monkeypatch.setattr(PermissionsDialog, 'exec', lambda self: opened.append(self.wanted))
        app.rights.state = State(kinds=frozenset({'power'}))
        with_sheet(app, lambda s: s.tiles['update'].click())
        assert opened == ['updates'] and not asked
        app.actions.install_updates.assert_not_called()

    def test_once_allowed_it_goes_on(self, app, asked, monkeypatch):
        monkeypatch.setattr(PermissionsDialog, 'exec', lambda self: app.rights.got(State(kinds=frozenset({'updates'}))))
        app.rights.state = State()
        with_sheet(app, lambda s: s.tiles['update'].click())
        assert len(asked) == 1
        app.actions.install_updates.assert_called_once()


class TestDoing:
    def test_each_does_its_own(self, app, asked):
        app.close = MagicMock()
        for key in ASKS:
            with_sheet(app, lambda s, k=key: s.tiles[k].click())
        app.actions.install_updates.assert_called_once()
        app.restart_app.assert_called_once()
        app.close.assert_called_once()
        done = [c.args[0] for c in app.actions.do.call_args_list]
        assert done == [app.net_mon.restart_service, app.sys_control.restart_networking, app.sys_control.reboot, app.sys_control.shutdown]

    def test_power_asks_for_the_pin(self, app, asked):
        app.pin_given = MagicMock(return_value=False)
        for key in ('reboot', 'shutdown'):
            with_sheet(app, lambda s, k=key: s.tiles[k].click())
        assert app.pin_given.call_count == 2
        app.actions.do.assert_not_called()
        with_sheet(app, lambda s: s.tiles['docker'].click())
        assert app.pin_given.call_count == 2


class TestOpening:
    def test_the_shade(self, app):
        assert with_sheet(app, lambda s: True, app.shade.controls.click)

    def test_updates_on_home(self, app):
        app.update_ui(snapshot())
        before = app.stack.currentIndex()
        assert with_sheet(app, lambda s: s.state.text(), app.home_page.figures['updates'].clicked.emit) == "3 updates waiting"
        assert app.stack.currentIndex() == before

    def test_a_message_about_it(self, app):
        assert with_sheet(app, lambda s: True, lambda: app.show_page('controls'))

    def test_a_command_answers_at_once(self, app):
        answer = app.commands.run(['page', 'open', 'Controls'])
        assert answer['ok'] and not sheets(app)
        assert with_sheet(app, lambda s: True, lambda: None)

    def test_a_button_somebody_made_before(self, app):
        assert not app.commands.button_problem(['page', 'open', 'controls'])

    def test_in_words(self):
        pages = {'home': 'home', 'system': 'system'}
        for words in ("open controls", "show me the controls", "open de bediening"):
            assert understand(words, Around(pages=pages)) == [['page', 'open', 'controls']], words

    def test_a_phone(self, app):
        remote = ScreenRemote(app)
        assert with_sheet(app, lambda s: remote.state()['sheet']['title'], lambda: remote.do('open', 'controls')) == "Controls"

    def test_one_is_enough(self, app):
        def again(_sheet):
            app.sheets.controls()
            return len(sheets(app))
        assert with_sheet(app, again) == 1

    def test_not_behind_the_lock(self, app):
        app.pin.set("1234")
        app.lock_screen.lock()
        assert not app.commands.run(['page', 'open', 'controls'])['ok']


class TestSettingsFromBefore:
    """Controls was a page until 1.6."""

    @pytest.fixture
    def book(self):
        return PageBook(ConfigManager())

    def test_it_is_no_page(self, book):
        assert 'controls' not in book.ids and book.groups[0].pages == ('system', 'containers', 'network', 'logs', 'ai')
        with pytest.raises(Refused):
            book.ask('controls')

    def test_everything_else_stays(self, book):
        ui = book._config.set_nested
        ui('ui', 'pages', value=['home', 'logs', 'controls', 'news', 'system'])
        ui('ui', 'groups', value=[{'id': 'mine', 'name': "Mine", 'pages': ['controls', 'logs', 'news']}, {'id': 'rest', 'name': "Rest", 'pages': ['controls']}])
        ui('ui', 'hidden', value=['controls', 'markets'])
        ui('ui', 'times', value={'controls': 30, 'news': 40})
        ui('ui', 'main', value='controls')
        assert book.order[:4] == ['home', 'logs', 'news', 'system'] and book.hidden == ['markets'] and book.main == 'home'
        assert [g.pages for g in book.groups] == [('logs', 'news'), ()] and book.seconds('news') == 40

    def test_its_name_stays_taken(self, book):
        """Or “page open controls” could mean two things."""
        for make in (lambda: book.add("Controls", 'one'), lambda: book.add_group("controls")):
            with pytest.raises(Refused):
                make()
