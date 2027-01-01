"""The sheet that gives and takes back what the dashboard may do as root, and the buttons that lead to it."""
import logging
import threading
from unittest.mock import MagicMock, patch

import pytest
from PyQt6 import sip
from PyQt6.QtCore import QEvent, Qt
from PyQt6.QtWidgets import QLineEdit

import permissions
import theme
from permissions import NotAllowed, SomebodysOwn, State
from styles import board_theme
from tests.app import make_app
from ui import PermissionsDialog
from ui.keyboard import LETTERS, MORE, SIGNS, Keyboard

MANY = tuple(f"a-service-of-mine-{i}" for i in range(12))
PASSWORD = "correct horse $^"


class Ask:
    """In place of the window: remembers what the sheet asks for."""

    def __init__(self, *answers):
        self.asked, self.answers, self.wait = [], list(answers), False

    def __call__(self, kinds, password, replace, then):
        self.asked.append((set(kinds), password, replace))
        self.then = then
        if not self.wait:
            self.seen = then(self.answers.pop(0))


@pytest.fixture
def sheet(qapp):
    made = []

    def make(state=None, ask=None, wanted=None):
        made.append(PermissionsDialog(state or State(), ask or Ask(State()), wanted=wanted))
        made[-1].show()
        return made[-1]
    yield make
    for dialog in made:
        if not sip.isdeleted(dialog):
            dialog.deleteLater()


def choose(dialog, *kinds, password=PASSWORD):
    for kind in kinds:
        dialog.switches[kind].click()
    dialog.field.setText(password)
    dialog.apply.click()


class TestSheet:
    def test_it_shows_what_is_allowed(self, sheet):
        dialog = sheet(State(kinds=frozenset({'power'})))
        assert [k for k, s in dialog.switches.items() if s.isChecked()] == ['power'] and not dialog.apply.isEnabled()
        assert "root" in dialog.words['docker'].text()

    def test_a_change_goes_with_the_password_and_closes_it(self, sheet):
        ask = Ask(State(kinds=frozenset({'power', 'updates'})))
        dialog = sheet(State(kinds=frozenset({'power'})), ask)
        dialog.show()
        choose(dialog, 'updates')
        assert ask.asked == [({'power', 'updates'}, PASSWORD, False)] and not dialog.is_open and dialog.field.text() == ""

    def test_without_a_password_nothing_is_asked(self, sheet):
        ask = Ask()
        choose(sheet(ask=ask), 'power', password="")
        assert ask.asked == []

    def test_the_password_never_shows(self, sheet):
        dialog = sheet()
        assert dialog.field.echoMode() == QLineEdit.EchoMode.Password and dialog.private
        assert dialog.field.inputMethodHints() & Qt.InputMethodHint.ImhSensitiveData

    def test_a_wrong_one_stays_open_with_an_empty_field(self, sheet):
        dialog = sheet(ask=Ask(NotAllowed("That's not it.")))
        dialog.show()
        choose(dialog, 'power')
        assert dialog.is_open and dialog.field.text() == "" and dialog.said.text() == "That's not it."
        assert dialog.switches['power'].isChecked() and dialog.apply.isEnabled()

    def test_a_file_of_their_own_is_only_replaced_when_they_say_so(self, sheet):
        ask = Ask(SomebodysOwn("There is one."), State())
        dialog = sheet(ask=ask)
        choose(dialog, 'power')
        assert "Replace" in dialog.apply.text() and "There is one." in dialog.said.text()
        dialog.field.setText(PASSWORD)
        dialog.apply.click()
        assert [a[2] for a in ask.asked] == [False, True]

    def test_changing_the_choice_takes_back_the_yes_to_replace(self, sheet):
        ask = Ask(SomebodysOwn("There is one."), State())
        dialog = sheet(ask=ask)
        choose(dialog, 'power')
        choose(dialog, 'updates')
        assert [a[2] for a in ask.asked] == [False, False]

    def test_one_at_a_time(self, sheet):
        ask = Ask()
        ask.wait = True
        dialog = sheet(ask=ask)
        choose(dialog, 'power')
        dialog.field.setText(PASSWORD)
        dialog.apply.click()
        assert len(ask.asked) == 1 and not dialog.switches['power'].isEnabled()

    def test_an_answer_after_closing_does_no_harm(self, sheet, qapp):
        ask = Ask()
        ask.wait = True
        dialog = sheet(ask=ask)
        choose(dialog, 'power')
        dialog.deleteLater()
        qapp.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        assert not ask.then(NotAllowed("x"))

    def test_someone_with_full_sudo_has_nothing_to_choose(self, sheet):
        dialog = sheet(State(everything=True))
        assert not any(s.isEnabled() for s in dialog.switches.values()) and dialog.field.isHidden() and "everything" in dialog.said.text()

    def test_what_is_partly_allowed_can_be_completed_at_once(self, sheet):
        dialog = sheet(State(partly=frozenset({'services'}), new={'services': ("nginx",)}))
        assert dialog.switches['services'].isChecked() and dialog.apply.isEnabled() and "nginx" in dialog.words['services'].text()

    def test_every_name_that_goes_in_shows(self, sheet):
        dialog = sheet(State(partly=frozenset({'services'}), names={'services': ("ssh", "nginx"), 'drives': ("sda",)}, new={'services': ("nginx",)}))
        assert "nginx" in dialog.words['services'].text() and "ssh" not in dialog.words['services'].text() and "sda" in dialog.words['drives'].text()
        assert "ssh, nginx" in sheet(State(names={'services': ("ssh", "nginx")})).words['services'].text()

    def test_until_it_is_known_nothing_can_be_chosen(self, qapp):
        dialog = PermissionsDialog(None, Ask(), wanted='updates')
        assert not any(s.isEnabled() for s in dialog.switches.values()) and not dialog.field.isEnabled() and not dialog.apply.isEnabled()
        dialog.show_state(State(kinds=frozenset({'power'})))
        assert dialog.picked == {'power', 'updates'} and dialog.apply.isEnabled()
        dialog.switches['updates'].click()
        dialog.show_state(State())          # Someone began to choose
        assert dialog.picked == {'power'}
        dialog.deleteLater()

    def test_a_password_somebody_walked_away_from_is_forgotten(self, sheet, qtbot, monkeypatch):
        monkeypatch.setattr('ui.dialogs.permissions.FORGET_MS', 50)
        dialog = sheet()
        qtbot.keyClicks(dialog.field, "abc")
        qtbot.waitUntil(lambda: dialog.field.text() == "")

    def test_what_this_machine_lacks(self, sheet):
        dialog = sheet(State(missing=frozenset({'drives'})))
        assert not dialog.switches['drives'].isEnabled() and "smartmontools" in dialog.words['drives'].text()

    def test_what_was_wanted_is_switched_on_already(self, sheet):
        dialog = sheet(wanted='power')
        assert dialog.switches['power'].isChecked() and dialog.apply.isEnabled()

    @pytest.mark.parametrize("large", [False, True])
    @pytest.mark.parametrize("state", [
        State(), State(everything=True), State(partly=frozenset({'services'}), new={'services': MANY}, names={'drives': ("sda", "nvme0n1")}),
        State(names={'services': MANY, 'drives': ("sda", "nvme0n1")}, waiting=True, missing=frozenset({'updates'}))])
    def test_it_fits(self, qapp, tmp_path, large, state):
        app = make_app(tmp_path)
        theme.set_text_size('large' if large else 'normal')
        try:
            app.setStyleSheet(board_theme())
            app.show()
            dialog = PermissionsDialog(state, Ask(), app)
            dialog.show()
            qapp.processEvents()
            assert dialog.turner.isHidden() and app.rect().contains(dialog.rest)
            dialog.reject()
        finally:
            theme.set_text_size('normal')


class TestWindow:
    @pytest.fixture
    def app(self, qapp, tmp_path):
        return make_app(tmp_path)

    def test_a_button_that_is_not_allowed_leads_to_the_sheet(self, app, monkeypatch):
        opened, asked = [], []
        monkeypatch.setattr(PermissionsDialog, 'exec', lambda self: opened.append(self.wanted))
        monkeypatch.setattr('ui.dialogs.confirm.ask', lambda *a, **k: asked.append(a) or False)
        app.rights = State(kinds=frozenset({'power'}))
        app.controls_page.tiles['update'].click()
        assert opened == ['updates'] and not asked
        app.controls_page.tiles['reboot'].click()
        assert opened == ['updates'] and len(asked) == 1

    def test_once_allowed_it_goes_on(self, app, monkeypatch):
        asked = []
        monkeypatch.setattr(PermissionsDialog, 'exec', lambda self: app._got_rights(State(kinds=frozenset({'updates'}))))
        monkeypatch.setattr('ui.dialogs.confirm.ask', lambda *a, **k: asked.append(a) or False)
        app.rights = State()
        app.controls_page.tiles['update'].click()
        assert len(asked) == 1

    def test_the_tiles_say_it(self, app):
        app._got_rights(State(kinds=frozenset({'power'})))
        assert app.controls_page.tiles['update'].detail == "Not allowed yet" and app.controls_page.tiles['reboot'].detail == "Offline for minutes"
        app._got_rights(State(everything=True))
        assert app.controls_page.tiles['update'].detail == "Through apt"

    def test_before_it_was_looked_up_nothing_is_in_the_way(self, app):
        app.rights = None
        assert app.allowed('power')

    def test_the_password_reaches_no_log(self, app, qtbot, caplog, monkeypatch):
        caplog.set_level(logging.DEBUG)
        seen, told = [], []

        def run(arguments, password):
            seen.append((password, threading.current_thread() is threading.main_thread()))
            return 1
        with patch.object(permissions, '_sudo', run):
            app.rights, app.sys_control.network_service.return_value = State(), 'networking'
            app.change_rights({'power'}, PASSWORD, False, told.append)
            qtbot.waitUntil(lambda: bool(told))
        assert seen == [(PASSWORD, False)] and isinstance(told[0], NotAllowed) and PASSWORD not in caplog.text + str(told[0])

    def test_something_unexpected_is_told_without_the_password(self, app, qtbot, caplog, monkeypatch):
        def allow(_kinds, _needs, password, *_rest):
            raise ValueError(password)
        monkeypatch.setattr(permissions, 'allow', allow)
        told = []
        app.change_rights({'power'}, PASSWORD, False, told.append)
        qtbot.waitUntil(lambda: bool(told))
        assert isinstance(told[0], NotAllowed) and PASSWORD not in caplog.text + str(told[0])

    def test_a_phone_can_not_look_or_type(self, app):
        from screen_remote import Refused
        dialog = PermissionsDialog(State(), Ask(), app)
        dialog.show()
        app.keyboard.open_for(dialog.field)
        with pytest.raises(Refused):
            app.phone.screen.do('type', "x")
        dialog.reject()

    def test_settings_and_the_first_start_lead_there(self, app, monkeypatch):
        opened = []
        monkeypatch.setattr(PermissionsDialog, 'exec', lambda self: opened.append(self))
        app.rights = State()
        app.show_permissions()
        assert len(opened) == 1
        app.docker_mgr.available = False
        step = app.setup_sheet(2).step       # The server
        step.allow.click()
        assert len(opened) == 2

    def test_services_that_can_be_restarted_are_named(self, app):
        app.net_mon.is_installed = lambda name: name != 'gone'
        app.sys_control.network_service.return_value = 'NetworkManager'
        app.config.set_nested('services', 'check_list', value=['nginx', 'gone'])
        assert list(app._needs().services) == ['nginx', 'docker', 'NetworkManager']


    def change(self, app, qtbot, monkeypatch, kinds, after, allow=lambda *_: None):
        told = []
        monkeypatch.setattr(permissions, 'allow', allow)
        monkeypatch.setattr(permissions, 'look', lambda _needs: after)
        app.worker.probes = MagicMock()
        app.change_rights(kinds, PASSWORD, False, lambda answer: told.append(answer) or False)
        qtbot.waitUntil(lambda: bool(told))
        return told[0]

    def test_another_rule_that_decides_otherwise_is_told(self, app, qtbot, monkeypatch):
        answer = self.change(app, qtbot, monkeypatch, set(), State(kinds=frozenset({'power'})))
        assert isinstance(answer, NotAllowed) and "another rule" in str(answer) and app.rights.kinds == {'power'}

    def test_what_is_true_shows_after_a_failure_too(self, app, qtbot, monkeypatch):
        def allow(*_):
            raise NotAllowed("No.")
        answer = self.change(app, qtbot, monkeypatch, {'power'}, State(kinds=frozenset({'power'})), allow)
        assert str(answer) == "No." and app.rights.kinds == {'power'} and app.alert_overlay.message == "No."

    def test_drives_are_looked_for_again(self, app, qtbot, monkeypatch):
        self.change(app, qtbot, monkeypatch, {'drives'}, State(kinds=frozenset({'drives'})))
        app.worker.probes.look_again.assert_called_once()

    def test_an_agent_asks_before_it_changes_what_is_watched(self, app):
        assert app.commands.needs_yes(['set', 'services.check_list', 'docker', 'debug-shell'])


class TestKeyboard:
    def test_every_sign_on_a_keyboard_can_be_typed(self):
        there = {key for layout in (LETTERS, SIGNS, MORE) for row in layout for key in row if len(key) == 1}
        assert not {chr(c) for c in range(33, 127) if not chr(c).isupper()} - there

    def test_the_second_page_of_signs(self, qapp, tmp_path):
        app = make_app(tmp_path)
        field = QLineEdit(app)
        keys: Keyboard = app.keyboard
        keys.open_for(field)
        for key in ('signs', 'more', '$', 'signs', '1', 'more', '^', 'letters', 'a'):
            assert any(name == key for _, name in keys._keys), key
            keys._type(key)
        assert field.text() == "$1^a"


