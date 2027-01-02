"""When backups are made, the folder they go to, the sheets, and who may ask for one."""
import json
import os
import threading
import time
from unittest.mock import MagicMock

import pytest
from PyQt6.QtWidgets import QWidget

import backup
import backups
from backups import DAY_S, WEEK_S, Backups
from pagebook import Refused
from tests.app import make_app
from ui.dialogs import BackupDialog, RestoreDialog

PASSWORD = "correct horse"


@pytest.fixture
def home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    (home / "config.json").write_text(json.dumps({'night': {'start': 21}}))
    (home / "calendars.json").write_text(json.dumps({'calendars': [{'name': "Mine", 'url': "https://x/SECRETLINK"}], 'agents': False}))
    monkeypatch.setattr(backup.files, 'FOLDER', str(home))
    monkeypatch.setattr(backups, 'USUAL_FOLDER', str(home / "backups"))
    return home


@pytest.fixture
def clock():
    return [time.mktime((2027, 1, 3, 4, 10, 0, 0, 0, -1))]


@pytest.fixture
def mine(qapp, home, clock):
    return Backups(path=str(home / "backup.json"), clock=lambda: clock[0])


def wait(qtbot, start):
    """What start(then) gives in the end."""
    got = []
    start(got.append)
    qtbot.waitUntil(lambda: bool(got), timeout=8000)
    return got[0]


class TestMaking:
    def test_one_now(self, mine, home, qtbot, clock):
        path, left_out = wait(qtbot, mine.make)
        assert os.path.dirname(path) == str(home / "backups") and left_out == ["calendars"] and mine.made == clock[0] and not mine.busy

    def test_only_the_key_of_the_password_is_kept(self, mine, home, qtbot):
        assert wait(qtbot, lambda then: mine.set_password(PASSWORD, then)) is True
        kept = (home / "backup.json").read_text()
        assert mine.has_password and PASSWORD not in kept and (home / "backup.json").stat().st_mode & 0o777 == 0o600
        path, left_out = wait(qtbot, mine.make)
        assert left_out == [] and 'calendars.json' in backup.read(path, PASSWORD).contents
        mine.set_password("", lambda _: None)
        assert not mine.has_password and wait(qtbot, mine.make)[1] == ["calendars"]

    def test_what_is_kept_comes_back_and_nonsense_does_not(self, mine, home, qtbot):
        mine.set_folder(str(home))
        mine.set_weekly(True)
        again = Backups(path=str(home / "backup.json"))
        assert again.folder == str(home) and again.weekly
        for broken in ("[]", "{", '{"folder": 3, "weekly": "yes", "key": "zz", "salt": "zz"}', '{"folder": "here"}'):
            (home / "backup.json").write_text(broken)
            again = Backups(path=str(home / "backup.json"))
            assert again.folder == str(home / "backups") and not again.weekly and not again.has_password

    def test_a_folder_that_is_not_there_is_never_made(self, mine, tmp_path, qtbot):
        mine.set_folder(str(tmp_path / "nas" / "backups"))
        found = wait(qtbot, mine.make)
        assert isinstance(found, Refused) and "isn't there" in str(found) and not (tmp_path / "nas").exists() and not mine.made

    def test_the_empty_place_of_a_drive_that_is_off_gets_nothing(self, mine, tmp_path, qtbot, monkeypatch):
        """Else the backup lands on the disk it should be a backup of, and everyone thinks it's safe."""
        place, apart = tmp_path / "nas", [True]
        place.mkdir()
        monkeypatch.setattr(backups.os.path, 'ismount', lambda path: path == "/" or apart[0] and path == str(place))
        mine.set_folder(str(place))
        assert not isinstance(wait(qtbot, mine.make), Refused)
        made = os.listdir(place)
        apart[0] = False
        found = wait(qtbot, mine.make)
        assert isinstance(found, Refused) and "drive" in str(found) and os.listdir(place) == made

    def test_another_folder_while_one_is_made(self, mine, home, tmp_path, qtbot, monkeypatch):
        """What the old folder still has to say counts no more."""
        go, real = threading.Event(), backup.make
        monkeypatch.setattr(backup, 'make', lambda *a, **k: go.wait(5) and real(*a, **k))
        late = []
        mine.make(late.append)
        other = tmp_path / "other"
        other.mkdir()
        mine.set_folder(str(other))
        assert not mine.busy
        go.set()
        assert os.path.dirname(wait(qtbot, mine.make)[0]) == str(other) and mine.folder == str(other)
        qtbot.wait(100)
        assert late == []

    def test_someone_who_waits_for_a_folder_that_hangs_is_told(self, mine, qtbot, monkeypatch):
        go = threading.Event()
        monkeypatch.setattr(backups, 'PATIENCE_MS', {'make': 50, 'look': 50})
        monkeypatch.setattr(backup, 'there', lambda _folder: go.wait(5) and [])
        got = []
        mine.there(got.append)
        qtbot.waitUntil(lambda: bool(got))
        assert "doesn't answer" in str(got[0]) and mine.busy
        go.set()
        qtbot.waitUntil(lambda: not mine.busy)
        qtbot.wait(50)
        assert len(got) == 1

    def test_one_thing_at_a_time_and_a_folder_that_hangs_holds_up_nothing(self, mine, qtbot, monkeypatch):
        go = threading.Event()
        monkeypatch.setattr(backup, 'there', lambda _folder: go.wait(5) and [])
        got, began = [], time.monotonic()
        mine.there(got.append)
        assert time.monotonic() - began < 0.5 and mine.busy
        with pytest.raises(Refused, match="doesn't answer"):
            mine.make()
        go.set()
        qtbot.waitUntil(lambda: bool(got))
        assert got == [[]] and not mine.busy

    def test_what_goes_wrong_is_told_without_what_it_was_about(self, mine, qtbot, monkeypatch, caplog):
        def broken(*_args, **_more):
            raise ValueError("https://x/SECRETLINK")
        monkeypatch.setattr(backup, 'make', broken)
        assert isinstance(wait(qtbot, mine.make), Refused) and "SECRETLINK" not in caplog.text and not mine.busy


class TestEveryWeek:
    @pytest.fixture
    def made(self, mine, monkeypatch, clock):
        """Makes at once, or fails with what stands in `made.why`."""
        def make(then=lambda _: None):
            made.append(clock[0])
            mine._keep(tried=clock[0], **({} if made_why[0] else {'made': clock[0]}))
            then(made_why[0] or ("x", []))
        made, made_why = [], [None]
        monkeypatch.setattr(mine, 'make', make)
        mine.why = made_why
        return made

    def test_off_until_someone_turns_it_on(self, mine, made, clock):
        mine.look()
        assert made == []
        mine.set_weekly(True)
        mine.look()
        mine.look()
        clock[0] += WEEK_S - 1
        mine.look()
        assert len(made) == 1
        clock[0] += 2
        mine.look()
        assert len(made) == 2

    def test_one_that_failed_is_told_and_tried_again_a_day_later(self, mine, made, clock):
        told = []
        mine.failed.connect(told.append)
        mine.set_weekly(True)
        mine.why[0] = Refused("The drive isn't there.")
        for _ in range(3):
            mine.look()
        assert len(made) == 1 and told == ["No backup this week. The drive isn't there."]
        clock[0] += DAY_S + 1
        mine.look()
        assert len(made) == 2

    def test_a_clock_that_was_wrong_does_not_stop_it(self, mine, made, clock):
        mine.set_weekly(True)
        mine._keep(made=clock[0] + 10 * 365 * DAY_S, tried=clock[0] + 10 * 365 * DAY_S)
        mine.look()
        assert len(made) == 1

    def test_a_folder_that_never_answers_is_told_once(self, mine, clock, qtbot, monkeypatch):
        go, told = threading.Event(), []
        monkeypatch.setattr(backup, 'there', lambda _folder: go.wait(5) and [])
        mine.failed.connect(told.append)
        mine.set_weekly(True)
        mine.there(lambda _: None)
        mine.look()
        assert told == []
        clock[0] += 2 * 3600
        mine.look()
        mine.look()
        assert len(told) == 1 and "doesn't answer" in told[0]
        go.set()
        qtbot.waitUntil(lambda: not mine.busy)


class TestSheets:
    @pytest.fixture
    def sheet(self, mine, qtbot):
        """The sheet, once it has looked in the folder."""
        def make():
            dialog = BackupDialog(mine, lambda: "", self.opened.append, self.parent)
            qtbot.waitUntil(lambda: not mine.busy and "Looking" not in dialog.found.text())
            return dialog
        self.parent, self.opened = QWidget(), []
        return make

    def test_making_one_says_what_stays_out_and_shows_it(self, sheet, qtbot):
        dialog = sheet()
        assert "none" in dialog.found.text() and "No backup" in dialog.state.text() and dialog.private
        dialog.now.click()
        qtbot.waitUntil(lambda: len(dialog.rows) == 1)
        assert "calendars" in dialog.state.text() and "password takes along" in dialog.state.text()
        (name, row), = dialog.rows.items()
        assert row.text() == "Sun 3 January 2027, 04:10"
        row.click()
        assert self.opened == [name]

    def test_of_two_machines_each_says_which(self, sheet, mine, monkeypatch):
        monkeypatch.setattr(backup, 'there', lambda _: ["nucdash-old-box-3fa1-20270103-041000.zip", "nucdash-nuc-77b0-20270102-041000.zip"])
        assert [b.text() for b in sheet().rows.values()] == ["old-box, Sun 3 January 2027, 04:10", "nuc, Sat 2 January 2027, 04:10"]

    def test_a_password(self, sheet, mine, qtbot):
        dialog = sheet()
        dialog.password.setText("short")
        dialog.set.click()
        assert "8 characters" in dialog.state.text() and not mine.has_password and dialog.password.text() == ""
        dialog.password.setText(PASSWORD)
        dialog.set.click()
        qtbot.waitUntil(lambda: mine.has_password and not mine.busy)
        qtbot.waitUntil(lambda: dialog.sealed.text() == "A password is set")
        assert dialog.password.text() == "" and not dialog.unset.isHidden()
        dialog.unset.click()
        assert not mine.has_password and dialog.sealed.text() == "No password is set"

    def test_every_week_and_another_folder(self, sheet, mine, tmp_path, qtbot):
        dialog = sheet()
        dialog.weekly.click()
        assert mine.weekly
        dialog._choose = lambda: str(tmp_path)
        dialog.choose.click()
        assert mine.folder == str(tmp_path)
        qtbot.waitUntil(lambda: not mine.busy)

    def test_an_answer_after_closing_does_no_harm(self, sheet, mine, qtbot):
        from PyQt6 import sip
        dialog = sheet()
        dialog.now.click()
        sip.delete(dialog)
        qtbot.waitUntil(lambda: not mine.busy)
        qtbot.wait(50)

    def found(self, **more):
        return backup.Found(0.0, "1", {'config.json': b'{"night": {"start": 21}}'}, **more)

    def test_what_is_in_it_comes_first(self, qapp):
        got = []
        dialog = RestoreDialog("nucdash-x-20270103-041000.zip", lambda password, then: got.append((password, then)), None)
        assert got[0][0] == "" and not dialog.go.isEnabled()
        got[0][1](self.found(locked=True, left_out=["ui.nonsense"]))
        assert "Settings" in dialog.inside.text() and "ui.nonsense" in dialog.without.text() and not dialog._lock.isHidden() and dialog.go.isEnabled()
        dialog.password.setText(PASSWORD)
        dialog.open_it.click()
        assert got[1][0] == PASSWORD and dialog.password.text() == ""
        got[1][1](backup.Locked("That password doesn't open this backup."))
        assert "doesn't open" in dialog.state.text() and dialog.open_it.isEnabled() and dialog.go.isEnabled()
        opened = self.found()
        got[1][1](opened)
        assert dialog._lock.isHidden() and dialog.found is None
        dialog.go.click()
        assert dialog.found is opened

    def test_a_damaged_one_can_not_be_brought_back(self, qapp):
        dialog = RestoreDialog("nucdash-x-20270103-041000.zip", lambda _password, then: then(Refused("This backup is damaged, or isn't one.")), None)
        assert "damaged" in dialog.state.text() and not dialog.go.isEnabled()


class TestWindow:
    @pytest.fixture
    def app(self, qapp, tmp_path, mine):
        app = make_app(tmp_path)
        app.backups = mine
        return app

    def bring(self, app, monkeypatch, found, pin=True):
        done = []
        monkeypatch.setattr('sheets.RestoreDialog', lambda *_: MagicMock(found=found))
        monkeypatch.setattr(app, 'pin_given', lambda: pin)
        monkeypatch.setattr(app, 'restart_app', lambda: done.append('restart'))
        app.sheets.bring_back("x.zip")
        return done

    def test_a_restore_restarts_with_it(self, app, home, qtbot, monkeypatch):
        found = backup.Found(0.0, "1", {'config.json': b'{"night": {"start": 23}}'})
        done = self.bring(app, monkeypatch, found)
        qtbot.waitUntil(lambda: done == ['restart'])
        assert backup.bring_back(str(home)) and json.loads((home / "config.json").read_text()) == {'night': {'start': 23}}

    @pytest.mark.parametrize("found, pin", [(None, True), (backup.Found(0.0, "1", {}), False)])
    def test_without_a_yes_or_the_pin_nothing_waits(self, app, home, monkeypatch, found, pin):
        assert self.bring(app, monkeypatch, found, pin) == [] and not app.backups.busy and not (home / "restore").exists()

    def test_one_that_failed_shows(self, qapp, tmp_path):
        app = make_app(tmp_path)
        app.backups.failed.emit("No backup this week. Off.")
        assert app.alert_overlay.message == "No backup this week. Off."

    def test_the_first_start_and_the_settings_lead_to_it(self, app, tmp_path):
        from tests.test_setup import offers as made
        from ui.dialogs import SettingsDialog, SetupDialog
        opened = []
        offers = made.__wrapped__(tmp_path)
        offers.bring_back = lambda: opened.append('setup')
        setup = SetupDialog(offers)
        setup.old.click()
        setup.go(1)
        assert setup.old.isHidden()
        settings = SettingsDialog(app.config)
        settings.backup_wanted.connect(lambda: opened.append('settings'))
        settings.backup.click()
        assert opened == ['setup', 'settings']

    def test_a_restore_comes_before_anything_is_read(self):
        import inspect

        import main
        text = inspect.getsource(main.main)
        assert text.index("bring_back()") < min(text.index(x) for x in ("bring_along()", "DashboardApp("))

    def test_the_command_makes_one(self, app, home, qtbot):
        assert app.commands.run(['backup'])['ok']
        qtbot.waitUntil(lambda: not app.backups.busy and bool(app.backups.made))
        assert len(os.listdir(home / "backups")) == 1

    @pytest.mark.parametrize("words", [['backup'], ['BACKUP'], ['Backup', 'x']])
    def test_an_agent_gets_none_not_even_with_a_yes(self, app, words, monkeypatch):
        monkeypatch.setattr(type(app.chat), 'busy', True)
        answer = app.chat.from_agent(words)
        assert not answer['ok'] and "Only the person" in answer['text'] and not app.backups.busy and not [m for m in app.chat.talk.messages if m.state == 'open']

    def test_an_agent_can_not_choose_the_folder(self, app):
        assert not [key for key in __import__('options').OPTIONS if key.startswith('backup')]
