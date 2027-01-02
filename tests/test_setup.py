"""The first start: six steps, each on its own, and how the window opens them."""
import subprocess
from unittest.mock import MagicMock, patch

import pytest
from PyQt6.QtCore import QEvent, QPoint, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QLabel, QPushButton

import first_start
import theme
from checkup import checkup
from lock import PinStore
from pagebook import PageBook
from tests.app import make_app
from ui.dialogs.setup import SetupDialog
from ui.dialogs.setup_steps import MOST, GestureField, Offers

GESTURES, PLACE, SERVER, PAGES, PHONE, PIN = range(6)


@pytest.fixture
def app(qtbot, tmp_path):
    with patch.object(first_start.FirstStart, 'welcome', lambda _self: None):       # Only when a test asks for it
        return make_app(tmp_path)


class Phones:
    """In place of PairingManager."""
    def __init__(self, *names):
        self.names = list(names)

    def devices(self):
        return [{'id': n, 'name': n} for n in self.names]


def containers(*names, status='running'):
    return [{'name': n, 'id': n, 'status': status} for n in names]


@pytest.fixture
def offers(tmp_path):
    from config import ConfigManager
    config = ConfigManager()
    for key in ('name', 'latitude', 'longitude'):
        config.set_nested('location', key, value=None)
    config.set_nested('ui', 'containers', value=[])
    return Offers(config=config, book=PageBook(config), pairing=Phones(), pin=PinStore(str(tmp_path / 'pin.json')),
                  checks=lambda: checkup(True, True, ["Claude"], exists=lambda _: True), containers=lambda: containers("web", "db"),
                  choose_place=lambda: "", address=lambda: "192.168.1.50", phones_ready=lambda: True, make_certificate=lambda then: then(True))


def texts(widget):
    return " ".join(w.text() for w in widget.findChildren(QLabel) if w.isVisibleTo(widget))


def at(offers, step):
    return SetupDialog(offers, at=step)


class TestGestures:
    @pytest.fixture
    def field(self, qtbot):
        field = GestureField()
        field.resize(500, 300)
        qtbot.addWidget(field)
        field.seen = []
        field.tried.connect(field.seen.append)
        return field

    @pytest.mark.parametrize("start, end, what", [
        ((100, 150), (102, 151), 'tap'), ((300, 150), (120, 160), 'swipe'), ((120, 150), (300, 140), 'swipe'), ((200, 40), (210, 220), 'pull')])
    def test_each_is_recognised(self, field, start, end, what):
        QTest.mousePress(field, Qt.MouseButton.LeftButton, pos=QPoint(*start))
        QTest.mouseRelease(field, Qt.MouseButton.LeftButton, pos=QPoint(*end))
        assert field.seen == [what]

    @pytest.mark.parametrize("end", [(210, 20), (240, 180), (-9000, -9000)])
    def test_something_else_is_none_of_them(self, field, end):
        QTest.mousePress(field, Qt.MouseButton.LeftButton, pos=QPoint(200, 150))
        QTest.mouseRelease(field, Qt.MouseButton.LeftButton, pos=QPoint(*end))
        assert field.seen == []

    def test_two_fingers_count_here_and_open_no_chat(self, app, offers):
        sheet = SetupDialog(offers, app)
        sheet.show()
        app.toggle_chat()
        assert not app.chat_panel.is_open and 'two' in sheet.step.tried
        sheet.go(PLACE)
        app.toggle_chat()
        assert app.chat_panel.is_open       # There is nothing to try there


class TestSteps:
    def test_next_says_skip_until_something_is_chosen(self, qapp, offers):
        sheet = at(offers, PLACE)
        assert sheet.next.text() == "Skip"
        offers.choose_place = lambda: offers.config.set_nested('location', 'name', value="Oslo") or "Oslo"
        sheet.step.choose.click()
        assert sheet.next.text() == "Next" and "Oslo" in texts(sheet.step)

    def test_closing_the_search_changes_nothing(self, qapp, offers):
        sheet = at(offers, PLACE)
        sheet.step.choose.click()
        assert sheet.next.text() == "Skip"

    def test_units(self, qapp, offers):
        sheet, told = at(offers, PLACE), []
        sheet.changed.connect(lambda: told.append(1))
        sheet.step.units['imperial'].click()
        assert offers.config.get_nested('location', 'units') == 'imperial' and told

    def test_containers_come_in_the_order_they_are_tapped(self, qapp, offers):
        sheet = at(offers, SERVER)
        for name in ("web", "db"):
            sheet.step.chips[name].click()
        assert offers.config.get_nested('ui', 'containers') == ["web", "db"]
        sheet.step.chips["web"].click()
        assert offers.config.get_nested('ui', 'containers') == ["db"]

    def test_names_that_are_gone_are_kept(self, qapp, offers):
        offers.config.set_nested('ui', 'containers', value=["old", "db"])
        sheet = at(offers, SERVER)
        assert sheet.step.chips["db"].isChecked()
        sheet.step.chips["web"].click()
        assert offers.config.get_nested('ui', 'containers') == ["db", "web", "old"]

    def test_someone_who_ordered_them_all_by_hand_can_still_put_one_first(self, qapp, offers):
        offers.containers = lambda: containers("a", "b", "c")
        offers.config.set_nested('ui', 'containers', value=["a", "b", "c"])
        sheet = at(offers, SERVER)
        assert not any(c.isChecked() for c in sheet.step.chips.values())
        sheet.step.chips["c"].click()
        assert offers.config.get_nested('ui', 'containers') == ["c", "a", "b"]
        sheet.step.chips["c"].click()
        assert offers.config.get_nested('ui', 'containers') == ["a", "b", "c"]

    def test_choosing_all_of_them_still_shows_after_going_back(self, qapp, offers):
        sheet = at(offers, SERVER)
        for name in ("web", "db"):
            sheet.step.chips[name].click()
        sheet.go(PLACE)
        sheet.go(SERVER)
        assert all(c.isChecked() for c in sheet.step.chips.values())

    def test_what_the_chat_changes_underneath_shows(self, qapp, offers):
        sheet = at(offers, PAGES)
        offers.book.set_hidden('news', True)
        offers.book.set_main('calendar')
        sheet.follow()
        assert not sheet.step.switches['news'].isChecked() and not sheet.step.switches['calendar'].isEnabled()

    def test_its_own_change_does_not_build_it_again(self, qapp, offers):
        sheet = at(offers, PAGES)
        sheet.changed.connect(sheet.follow)     # As the window does
        step = sheet.step
        step.switches['news'].click()
        assert sheet.step is step

    def test_pulling_it_down_is_trying_that_and_not_closing(self, qapp, offers):
        sheet = at(offers, GESTURES)
        sheet.show()
        sheet.dismiss()
        assert sheet.is_open and 'pull' in sheet.step.tried
        sheet.go(PLACE)
        sheet.dismiss()
        assert sheet.is_open            # A touch beside it shouldn't end the first start
        sheet.close_button.click()
        assert not sheet.is_open

    def test_docker_that_answers_later_fills_the_list(self, qapp, offers):
        offers.containers = list
        sheet = at(offers, SERVER)
        assert not sheet.step.chips
        offers.containers = lambda: containers("web")
        sheet.refresh()
        sheet.step.chips["web"].click()
        offers.containers = lambda: containers("web", "late")
        sheet.refresh()
        assert sheet.step.chips["web"].isChecked() and "late" in sheet.step.chips

    def test_many_containers_are_counted_and_what_was_chosen_shows(self, qapp, offers):
        offers.containers = lambda: containers(*(f"c{i:02}" for i in range(MOST + 5)))
        offers.config.set_nested('ui', 'containers', value=[f"c{MOST + 4:02}"])
        sheet = at(offers, SERVER)
        assert len(sheet.step.chips) == MOST and f"c{MOST + 4:02}" in sheet.step.chips and "5 more" in texts(sheet.step)

    def test_without_docker_it_says_how_to_add_it(self, qapp, offers):
        offers.containers = list
        offers.checks = lambda: checkup(False, False, [], which=lambda name: name, exists=lambda _: True)
        sheet = at(offers, SERVER)
        assert "What it may do" in texts(sheet.step) and sheet.step.allow is not None and sheet.next.text() == "Next"

    def test_pages(self, qapp, offers):
        sheet = at(offers, PAGES)
        sheet.step.switches['markets'].click()
        assert offers.book.hidden == ['markets']
        sheet.step.switches['markets'].click()
        assert offers.book.hidden == [] and 'home' not in sheet.step.switches

    def test_the_main_page_can_not_be_left_out(self, qapp, offers):
        offers.book.set_main('calendar')
        assert not at(offers, PAGES).step.switches['calendar'].isEnabled()

    def test_a_phone_shows_as_soon_as_it_is_paired(self, qapp, offers):
        sheet = at(offers, PHONE)
        assert "192.168.1.50:8081" in texts(sheet.step) and sheet.next.text() == "Skip"
        offers.pairing.names.append("Pixel")
        sheet.refresh()
        assert "Pixel" in texts(sheet.step) and sheet.next.text() == "Next"
        assert "No phone" not in texts(sheet.step) and texts(sheet.step).count("Scan this") == 1       # The old words are gone

    def test_without_a_certificate_it_can_make_one(self, qapp, offers):
        ready, waiting = [False], []
        offers.phones_ready, offers.make_certificate = lambda: ready[0], waiting.append
        sheet = at(offers, PHONE)
        assert "8081" not in texts(sheet.step)
        sheet.step.make.click()
        assert not sheet.step.make.isEnabled()
        waiting[0](False)
        assert sheet.step.make.isEnabled() and "log" in texts(sheet.step)
        assert len([b for b in sheet.step.findChildren(QPushButton) if b.isVisibleTo(sheet.step)]) == 1
        sheet.step.make.click()
        ready[0] = True
        waiting[1](True)
        assert "192.168.1.50:8081" in texts(sheet.step)

    def test_a_certificate_that_comes_after_leaving_the_step_does_no_harm(self, qapp, offers):
        waiting = []
        offers.phones_ready, offers.make_certificate = lambda: False, waiting.append
        sheet = at(offers, PHONE)
        sheet.step.make.click()
        sheet.go(PIN)
        qapp.sendPostedEvents(None, QEvent.Type.DeferredDelete)     # As the event loop does a moment later
        waiting[0](True)

    def test_coming_back_while_it_is_made_waits_along(self, qapp, offers):
        ready, waiting = [False], []
        offers.phones_ready, offers.making, offers.make_certificate = lambda: ready[0], lambda: bool(waiting), waiting.append
        sheet = at(offers, PHONE)
        sheet.step.make.click()
        sheet.go(PIN)
        sheet.go(PHONE)
        assert not sheet.step.make.isEnabled() and len(waiting) == 2
        ready[0], told = True, waiting[1]
        waiting.clear()
        told(True)
        assert "8081" in texts(sheet.step)

    def test_without_a_network_there_is_no_code(self, qapp, offers):
        offers.address = lambda: ""
        for ready in (True, False):         # Nor a certificate to make, which needs the address
            offers.phones_ready = lambda ready=ready: ready
            sheet = at(offers, PHONE)
            assert "no network" in texts(sheet.step).lower() and sheet.step.make is None

    def test_a_pin(self, qapp, offers):
        sheet = at(offers, PIN)
        assert sheet.next.text() == "Done"
        with patch('ui.dialogs.setup_steps.PinDialog') as pad:
            pad.return_value.exec.side_effect = lambda: offers.pin.set("1234")
            sheet.step.set.click()
        assert "A PIN is set" in texts(sheet.step) and not sheet.step.set.isVisibleTo(sheet)

    def test_back_and_where_it_was(self, qapp, offers):
        sheet = at(offers, GESTURES)
        assert not sheet.back.isEnabled()
        sheet.next.click()
        sheet.next.click()
        assert offers.config.get_nested('ui', 'setup') == SERVER and "3 of 6" in sheet.count.text()
        sheet.back.click()
        assert sheet.at == PLACE

    def test_skipping_everything_changes_nothing_but_that(self, qapp, offers):
        before = dict(offers.config.get('ui') or {})
        sheet = at(offers, GESTURES)
        for _ in range(6):
            sheet.next.click()
        assert sheet.all_done
        assert {k: v for k, v in offers.config.get('ui').items() if k != 'setup'} == {k: v for k, v in before.items() if k != 'setup'}

    @pytest.mark.parametrize("size", ["normal", "large"])
    @pytest.mark.parametrize("step", range(6))
    @pytest.mark.parametrize("bare", [False, True])
    def test_every_step_fits(self, qapp, offers, step, size, bare):
        from styles import board_theme
        long = [f"immich-machine-learning-and-more-{i}" for i in range(30)]
        offers.containers = lambda: [] if bare else containers(*long)
        offers.checks = lambda: checkup(not bare, False, [], which=lambda _: None, exists=lambda _: not bare)
        offers.phones_ready = lambda: not bare
        offers.pairing.names = [] if bare else ["A phone with a very long name that goes on", "Tablet", "Third", "Fourth"]
        theme.set_text_size(size)
        qapp.setStyleSheet(board_theme())
        try:
            sheet = at(offers, step)
            sheet.show()
            qapp.processEvents()
            assert sheet.turner.isHidden() and sheet.body.width() <= sheet.scroll_area.viewport().width()
            assert sheet.rect().contains(sheet.panel.geometry())
            room = sheet.scroll_area.viewport().height()
            assert sheet.step.minimumSizeHint().height() <= room
            for label in sheet.step.findChildren(QLabel):
                if label.isVisible() and label.wordWrap():
                    assert label.heightForWidth(label.width()) <= label.height() + 2, label.text()
            sheet.close()
        finally:
            theme.set_text_size("normal")
            qapp.setStyleSheet("")


class TestWindow:
    """When it opens, and what the window does with it."""

    cut_off = False         # The dashboard stopped with the sheet open

    def opened(self, app, closes_at=None):
        """Let it open and close again: at a step, or finished. Gives the step it opened at, or None."""
        seen = []

        def run(sheet):
            seen.append(sheet.at)
            if closes_at is None:
                sheet.all_done = True
            else:
                sheet.go(closes_at)
            sheet.is_open = self.cut_off

        with patch.object(SetupDialog, 'exec', run):
            app.first_start.welcome()
        return seen[0] if seen else None

    def fresh(self, app):
        for key in ('name', 'latitude', 'longitude'):
            app.config.set_nested('location', key, value=None)
        return app

    def test_someone_with_a_place_never_sees_it(self, app):
        assert self.opened(app) is None

    def test_once(self, app):
        self.fresh(app)
        assert self.opened(app) == GESTURES
        assert self.opened(app) is None

    def test_it_goes_on_where_it_was_also_with_a_place(self, app):
        self.fresh(app)
        assert self.opened(app, closes_at=PAGES) == GESTURES
        app.config.set_nested('location', 'latitude', value=52.0)
        app.config.set_nested('location', 'longitude', value=5.0)
        assert self.opened(app, closes_at=PHONE) == PAGES
        assert self.opened(app) == PHONE

    def test_closing_it_twice_at_the_same_step_ends_it(self, app):
        self.fresh(app)
        self.opened(app, closes_at=GESTURES)
        assert self.opened(app, closes_at=GESTURES) == GESTURES
        assert self.opened(app) is None

    def test_a_restart_is_not_closing_it(self, app):
        self.fresh(app)
        self.cut_off = True
        for _ in range(3):
            self.opened(app, closes_at=SERVER)
        assert self.opened(app, closes_at=SERVER) == SERVER

    def test_a_step_that_makes_no_sense(self, app):
        self.fresh(app).config.set_nested('ui', 'setup', value="x")
        assert self.opened(app) == GESTURES

    def test_choices_show_at_once_and_are_kept(self, app):
        sheet = app.first_start.sheet(PAGES)
        with patch.object(app.config, 'save') as save:
            sheet.step.switches['markets'].click()
        assert save.called and app.book.number('markets') not in app.stack.order

    def test_again_from_settings(self, app):
        with patch.object(SetupDialog, 'exec', lambda sheet: shown.append(sheet.at)):
            shown = []
            app.first_start.again()
        assert shown == [GESTURES]

    def test_a_phone_can_close_it(self, app):
        sheet = app.first_start.sheet(PLACE)
        sheet.show()
        app.phone.screen.do('close')
        assert not sheet.is_open

    def test_a_certificate_starts_the_phone_app(self, app, monkeypatch):
        app.load = lambda fetch, then=None, failed=None: then(fetch())
        app.api_thread = MagicMock(isRunning=lambda: False)
        ran, told = [], []
        monkeypatch.setattr(first_start.subprocess, 'run', lambda command, **more: ran.append(command))
        app.first_start.make_certificate(told.append)
        assert ran[0][0].endswith("make-certs.sh") and told == [True] and app.api_thread.start.called

    def test_one_that_fails_is_told(self, app, monkeypatch, caplog):
        def load(fetch, then=None, failed=None):
            try:
                then(fetch())
            except Exception as e:
                failed(str(e))
        app.load, told = load, []
        app.api_thread = MagicMock()
        monkeypatch.setattr(first_start.subprocess, 'run', MagicMock(side_effect=subprocess.CalledProcessError(1, "x", stderr=b"openssl: no room")))
        app.first_start.make_certificate(told.append)
        assert told == [False] and not app.api_thread.start.called and "no room" in caplog.text and not app.first_start.making_certificate

    def test_only_one_is_made_at_a_time(self, app):
        started, told = [], []
        app.load = lambda fetch, then=None, failed=None: started.append(then)
        app.api_thread = MagicMock()
        app.first_start.make_certificate(told.append)
        app.first_start.make_certificate(told.append)
        started[0](None)
        assert len(started) == 1 and told == [True, True]

    def test_the_button_in_settings_closes_that_sheet_first(self, app, qtbot):
        from ui.dialogs import SettingsDialog
        sheet, asked = SettingsDialog(app.config, app), []
        sheet.setup_wanted.connect(lambda: asked.append(sheet.is_open))
        sheet.show()
        sheet.again.click()
        assert asked == [False]
