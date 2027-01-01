"""A finger on the whole window: swipes, sheets, the shade, the keyboard, putting things in order, the lock."""
from unittest.mock import MagicMock

import pytest
from PyQt6.QtCore import QPointF, QTimer
from PyQt6.QtGui import QFontDatabase
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QLabel, QWidget

import theme
from config import ConfigManager
from lock import PinStore
from ui import TouchDialog
from ui.alerts import AlertOverlay, Notices
from ui.board import AI, CALENDAR, CONTAINERS, CONTROLS, HOME, LOGS, MARKETS, NETWORK, NEWS, REMOTE, SYSTEM
from ui.board.home import USUAL_FIGURES, chosen_figures, short_rate
from ui.board.nav import BACK, GROUP
from ui.layers import open_slabs
from ui.lock import PinDialog
from ui.scrolling import Kinetic
from ui.sorting import SortGrid

from .app import SPEAKER, Finger, make_app, put_devices, snapshot

SETTLED = 450


def until(true, ms=2000) -> bool:
    for _ in range(ms // 10):
        if true():
            return True
        QTest.qWait(10)
    return bool(true())


def settle(app):
    """Until nothing moves any more, also on a busy machine."""
    QTest.qWait(SETTLED)
    for _ in range(100):
        if not app.stack.moving and not any(getattr(w, 'is_slab', False) and w._closing for w in app.children()):
            return
        QTest.qWait(20)


@pytest.fixture
def app(qapp, tmp_path):
    if "Inter" not in QFontDatabase.families():
        from main import load_fonts
        load_fonts()
    window = make_app(tmp_path)
    # A sheet nobody answers would hold up the tests forever
    watchdog = QTimer(window)
    watchdog.timeout.connect(lambda: [s.done(0) for s in open_slabs(window)])
    watchdog.start(15_000)
    yield window
    theme.set_text_size('normal')


@pytest.fixture
def finger(app):
    return Finger(app)


def middle(app, widget):
    spot = widget.mapTo(app, widget.rect().center())
    return spot.x(), spot.y()


def sheet(app, height=500, lines=0):
    s = TouchDialog(app, width=900, height=height, title="A sheet")
    for i in range(lines):
        s.body_layout.addWidget(QLabel(f"Line {i}"))
    s.open()
    settle(app)
    return s


class TestPages:
    def test_the_page_follows_the_finger(self, app, finger):
        finger.down(900, 300).to(600, 300)
        assert app.stack.moving and app.stack._film.offset == pytest.approx(-300, abs=60)
        assert app.stack.currentIndex() == HOME
        finger.to(890, 300)
        QTest.qWait(150)       # Rested, so not a flick
        finger.up()
        settle(app)
        assert app.stack.currentIndex() == HOME and not app.stack.moving
        assert app.home_page.isVisible() and app.home_page.mask().isEmpty()

    def test_a_flick_turns_the_page(self, app, finger):
        finger.down(800, 300).to(650, 300, steps=4).up()
        settle(app)
        assert app.stack.currentIndex() == REMOTE

    def test_flicks_in_quick_succession_all_count(self, app, finger):
        for _ in range(3):
            finger.down(800, 300).to(600, 300, steps=4).up()
            QTest.qWait(40)
        settle(app)
        assert app.stack.currentIndex() == app.stack.order[3]

    def tap(self, app, finger, item):
        app.rail.grab()
        spot = app.rail._tab_rects[app.rail.items.index(item)].center()
        finger.down(spot.x(), spot.y()).up()
        settle(app)

    def test_server_opens_its_pages_in_the_bar(self, app, finger):
        rail = app.rail
        assert rail.items == [HOME, REMOTE, MARKETS, NEWS, GROUP, CALENDAR]
        self.tap(app, finger, GROUP)
        assert app.stack.currentIndex() == SYSTEM and rail.items == [BACK, SYSTEM, CONTROLS, CONTAINERS, NETWORK, LOGS, AI]
        self.tap(app, finger, LOGS)
        assert app.stack.currentIndex() == LOGS
        self.tap(app, finger, BACK)             # Only the bar changes
        assert app.stack.currentIndex() == LOGS and GROUP in rail.items and rail._line_of(LOGS)
        self.tap(app, finger, GROUP)
        assert app.stack.currentIndex() == LOGS and BACK in rail.items
        self.tap(app, finger, BACK)
        self.tap(app, finger, NEWS)
        self.tap(app, finger, GROUP)            # Where someone was the last time
        assert app.stack.currentIndex() == LOGS and BACK in rail.items

    def test_swiping_goes_in_and_out_of_server(self, app, finger):
        app.open_page(NEWS)
        settle(app)
        for page in (SYSTEM, CONTROLS, CONTAINERS, NETWORK, LOGS, AI, CALENDAR):
            finger.down(800, 300).to(400, 300, steps=4).up()
            settle(app)
            assert app.stack.currentIndex() == page and (BACK in app.rail.items) == (page != CALENDAR)

    def test_server_turns_up_by_itself(self, app, finger):
        app.stack.setCurrentIndex(NEWS)
        outside = [HOME, REMOTE, MARKETS, NEWS, GROUP, CALENDAR]
        app.rotation.turn()
        settle(app)
        rail = app.rail
        assert app.stack.currentIndex() == SYSTEM and rail.items == outside and rail._line_of(SYSTEM)
        app.rotation.turn()
        settle(app)
        assert app.stack.currentIndex() == CALENDAR and rail.items == outside      # One turn for all of Server
        app.stack.setCurrentIndex(SYSTEM)
        self.tap(app, finger, GROUP)
        assert app.stack.currentIndex() == SYSTEM and rail.items[0] == BACK
        self.tap(app, finger, BACK)
        finger.down(800, 300).to(400, 300, steps=4).up()
        settle(app)
        assert app.stack.currentIndex() == CONTROLS and rail.items[0] == BACK

    def test_trouble_under_server_shows_on_its_name(self, app):
        app.update_ui(snapshot(cpu=99))
        assert app.rail._group_tones[0] == 'warn' and GROUP in app.rail.items
        app.update_ui(snapshot())
        assert app.rail._group_tones[0] == 'rise'

    def test_two_groups_open_by_themselves(self, app, finger):
        app.book.add_group("Reading", ['news', 'calendar'])
        app.apply_settings()
        rail, reading = app.rail, GROUP - 1
        assert rail.items == [HOME, REMOTE, MARKETS, GROUP, reading]
        self.tap(app, finger, reading)
        assert app.stack.currentIndex() == NEWS and rail.items == [BACK, NEWS, CALENDAR]
        self.tap(app, finger, CALENDAR)
        self.tap(app, finger, BACK)
        self.tap(app, finger, GROUP)
        assert rail.items[:2] == [BACK, SYSTEM]
        self.tap(app, finger, BACK)
        self.tap(app, finger, reading)          # Each remembers its own last page
        assert app.stack.currentIndex() == CALENDAR

    def test_trouble_colours_only_its_own_group(self, app):
        app.book.add_group("Reading", ['news', 'calendar'])
        app.apply_settings()
        app.update_ui(snapshot(cpu=99))
        assert app.rail._group_tones == ['warn', 'rise']

    def test_removing_the_open_group_leaves_the_bar_whole(self, app):
        app.open_page(LOGS)
        settle(app)
        app.book.remove_group('server')
        app.apply_settings()
        app.rail.grab()
        assert app.rail.items == app.stack.order and app.stack.currentIndex() == LOGS

    def test_a_group_of_one_shows_the_name_of_its_page(self, app):
        app.book.add_group("Reading", ['news'])
        app.book.add_group("Empty")
        app.apply_settings()
        assert app.rail.items == [HOME, REMOTE, MARKETS, NEWS, GROUP, CALENDAR]

    def test_one_page_left_keeps_its_own_name(self, app):
        for page in ('system', 'controls', 'containers', 'network', 'logs'):
            app.commands.run(['page', 'hide', page])
        assert app.rail.items == [HOME, REMOTE, MARKETS, NEWS, AI, CALENDAR]

    def test_the_first_page_comes_after_the_last(self, app, finger):
        finger.down(300, 300).to(700, 300, steps=4).up()
        settle(app)
        assert app.stack.currentIndex() == CALENDAR

    def test_a_swipe_over_something_tappable_is_no_tap(self, app, finger):
        opened = []
        app.home_page.weather_requested.connect(opened.append)
        app.home_page.navigate.connect(opened.append)
        x, y = middle(app, app.home_page.cpu)
        finger.down(x, y).to(x - 60, y).up()
        settle(app)
        assert not opened and not app.home_page.cpu.property("pressed")

    def test_a_tap_still_works(self, app, finger):
        finger.tap(*middle(app, app.home_page.cpu))
        settle(app)
        assert app.stack.currentIndex() == SYSTEM

    def test_a_turn_from_elsewhere_during_a_drag_leaves_nothing_behind(self, app, finger):
        finger.down(900, 300).to(700, 300)
        app.stack.slide_to(NEWS)
        settle(app)
        finger.up()
        settle(app)
        assert not app.stack.moving and app.stack.currentWidget().mask().isEmpty()

    def test_events_from_the_window_system_take_the_same_road(self, app):
        from PyQt6.QtCore import QPoint, Qt
        window, left = app.windowHandle(), Qt.MouseButton.LeftButton
        QTest.mousePress(window, left, pos=QPoint(900, 300))
        for x in range(860, 500, -40):
            QTest.mouseMove(window, QPoint(x, 300), 8)
        assert app.stack.moving
        QTest.mouseRelease(window, left, pos=QPoint(540, 300))
        settle(app)
        assert app.stack.currentIndex() == REMOTE

    def test_lists_scroll_and_a_touch_stops_them(self, app, finger):
        app.stack.slide_to(LOGS)
        settle(app)
        opened, bar = [], app.logs_page.scroll.verticalScrollBar()
        app.logs_page.entry_requested.disconnect()
        app.logs_page.entry_requested.connect(lambda *a: opened.append(a))
        finger.down(600, 600).to(600, 350, steps=5).up()
        after = bar.value()
        assert after > 150
        QTest.qWait(60)
        assert bar.value() > after and Kinetic.of(app.logs_page.scroll).moving
        finger.tap(600, 400)
        held = bar.value()
        QTest.qWait(80)
        assert bar.value() == held and not opened


class TestSheets:
    def test_pushing_it_down_closes_it(self, app, finger):
        s = sheet(app)
        finger.down(640, 250).to(640, 330)
        assert s.moving and s._gap > 30
        finger.to(640, 600).up()
        assert not s.is_open
        settle(app)
        assert not open_slabs(app)

    def test_a_small_push_springs_back(self, app, finger):
        s = sheet(app)
        finger.down(640, 250).to(640, 310)
        QTest.qWait(150)
        finger.up()
        settle(app)
        assert s.is_open and not s.moving and s.panel.geometry() == s.rest

    def test_its_list_scrolls_first(self, app, finger):
        s = sheet(app, lines=60)
        bar = s.scroll_area.verticalScrollBar()
        finger.down(640, 500).to(640, 350)
        QTest.qWait(150)
        finger.up()
        assert bar.value() > 80 and s.is_open and not s.moving
        bar.setValue(0)
        finger.down(640, 400).to(640, 650).up()     # At the top there is only the sheet left to move
        assert not s.is_open

    def test_a_touch_beside_it_closes_only_the_top_one(self, app, finger):
        below = sheet(app)
        above = sheet(app, height=300)
        finger.tap(20, 100)
        assert below.is_open and not above.is_open
        settle(app)
        finger.tap(20, 100)
        assert not below.is_open

    def test_exec_gives_the_answer(self, app):
        s = TouchDialog(app, title="Question")
        QTimer.singleShot(50, lambda: s.pick("yes"))
        assert s.choose() == "yes"

    def test_pages_do_not_turn_below_a_sheet(self, app, finger):
        sheet(app)
        app.rotation.turn()
        finger.down(900, 400).to(500, 400).up()
        settle(app)
        assert app.stack.currentIndex() == HOME

    def test_the_container_sheet_waits_below_its_logs(self, app):
        app.stack.slide_to(CONTAINERS)
        seen = []
        app.containers_page.logs_requested.disconnect()
        app.containers_page.logs_requested.connect(lambda cid: seen.append((cid, len(open_slabs(app)))))

        def press_logs():
            top = open_slabs(app)[-1]
            top.logs_wanted.emit()
            top.reject()
        QTimer.singleShot(100, press_logs)
        app.containers_page.open(app.containers_page._rows['redis'].container)
        assert seen == [('redis', 1)]


    def test_the_cross_closes_it(self, app, finger):
        s = sheet(app)
        finger.tap(*middle(app, s.close_button))
        assert not s.is_open


class TestToasts:
    @pytest.fixture
    def toasts(self, qapp):
        host = QWidget()
        host.resize(1280, 720)
        host.show()
        toasts = AlertOverlay(host, Notices(host))
        toasts.host = host
        return toasts

    def test_each_gets_its_turn(self, toasts):
        toasts.say("One", ms=60)
        toasts.say("Two", ms=60)
        assert toasts.message == "One"
        assert until(lambda: toasts.message == "Two", 2000)
        assert until(lambda: not toasts.showing and toasts.isHidden(), 2000)

    def test_work_in_progress_stays_and_lets_others_through(self, toasts):
        toasts.busy("Installing", 'update')
        toasts.busy("Restarting", 'action')
        toasts.say("Phone paired", ms=60)
        assert toasts.message == "Phone paired"
        assert until(lambda: toasts.message == "Restarting", 2000)
        toasts.settle(key='action')
        assert toasts.message == "Installing"
        toasts.settle("Done", 'update')
        assert toasts.message == "Done"

    def test_past_ones_are_kept_and_alarms_counted(self, toasts):
        toasts.say("DISK FULL: 95%", alarm=True)
        toasts.say("Phone paired")
        assert [n.text for n in toasts.notices.all()] == ["Phone paired", "The system disk is nearly full: 95%"]
        assert toasts.notices.unread == 1

    def test_they_lie_over_an_open_sheet(self, app):
        sheet(app)
        app.alert_overlay.say("Phone paired")
        order = [w for w in app.children() if isinstance(w, QWidget)]
        assert order.index(app.alert_overlay) > order.index(open_slabs(app)[0])


class TestShade:
    def test_pull_down_and_push_back(self, app, finger):
        app.notices.add("SERVICE DOWN: SSH", True)
        assert app.rail._unread == 1
        finger.down(640, 10).to(640, 420).up()
        settle(app)
        assert app.shade.is_open and app.shade.date.text()
        finger.down(1000, 500).to(1000, 200).up()
        settle(app)
        assert not app.shade.is_open and app.rail._unread == 0
        app.shade.open()                           # It can be used again
        assert app.shade.is_open

    def test_a_short_pull_leaves_it_closed(self, app, finger):
        finger.down(640, 10).to(640, 90)
        QTest.qWait(150)
        finger.up()
        settle(app)
        assert not app.shade.is_open and not app.shade.isVisible()

    def test_tapping_the_corner_opens_it(self, app, finger):
        app.grab()
        spot = app.rail._corner.center()
        finger.tap(spot.x(), spot.y())
        assert app.shade.is_open

    def test_switches(self, app):
        app.shade.pause.click()
        assert app.rotation.paused and app.config.get_nested('display', 'paused') is True
        app.shade.large.click()
        assert theme.px(20) == 23 and "font-size: 23px" in app.styleSheet()
        app.shade.large.click()
        assert theme.px(20) == 20

    def test_dark_now_until_a_touch(self, app, finger):
        app.shade.dark.click()
        assert app._night_screen
        finger.tap(600, 300)
        assert app._night_screen is None and app.stack.currentIndex() == HOME

    def test_a_swipe_in_the_dark_only_wakes(self, app, finger):
        app.darken()
        finger.down(900, 300).to(500, 300).up()
        settle(app)
        assert app._night_screen is None and app.stack.currentIndex() == HOME

    def test_what_plays_shows_in_the_bar_and_opens_remote(self, app, finger):
        put_devices(app, SPEAKER)
        app.grab()
        assert app.rail._playing == "A song with a name"
        spot = app.rail._pill.center()
        finger.tap(spot.x(), spot.y())
        settle(app)
        assert app.stack.currentIndex() == REMOTE and app.rail._playing == ""


class TestKeyboard:
    def key(self, app, finger, name):
        area = next(r for r, k in app.keyboard._keys if k == name).center()
        finger.tap(area.x(), app.keyboard.y() + area.y())

    def test_typing_in_a_sheet(self, app, finger):
        def use():
            dialog = open_slabs(app)[-1]
            dialog.tabs.setCurrentIndex([dialog.tabs.tabText(i) for i in range(dialog.tabs.count())].index("Data"))
            settle(app)
            dialog.crypto_edit.setText("")
            finger.tap(*middle(app, dialog.crypto_edit))
            settle(app)
            assert app.keyboard.isVisible() and app.keyboard.field is dialog.crypto_edit
            for name in ("shift", "b", "t", "erase", "signs", "1", "letters", "space", "c"):
                self.key(app, finger, name)
            typed.append(dialog.crypto_edit.text())
            bottom = dialog.crypto_edit.mapTo(app, dialog.crypto_edit.rect().bottomLeft()).y()
            typed.append(bottom < app.keyboard.y())
            self.key(app, finger, "done")
            typed.append(app.keyboard.field)
            dialog.reject()
        typed = []
        QTimer.singleShot(0, use)
        app.show_settings()
        assert typed == ["B1 c", True, None]

    def test_a_text_low_on_the_sheet_moves_up(self, app):
        from PyQt6.QtWidgets import QLineEdit
        s = sheet(app)
        low = QLineEdit()
        s.container.layout().addWidget(low)
        QTest.qWait(20)
        app.keyboard.open_for(low)
        settle(app)
        assert low.mapTo(app, low.rect().bottomLeft()).y() < app.keyboard.y()
        app.keyboard.close_keys()
        assert s.panel.geometry() == s.rest

    def test_a_sheet_still_on_its_way_in_stays_in_view(self, app):
        from PyQt6.QtWidgets import QLineEdit
        s = TouchDialog(app, title="A sheet")
        high = QLineEdit()
        s.body_layout.addWidget(high)
        s.open()
        app.keyboard.open_for(high)
        settle(app)
        QTest.qWait(100)
        assert app.rect().contains(s.panel.geometry())

    def test_keys_in_a_sheet_do_not_quit_the_dashboard(self, app, qtbot):
        from PyQt6.QtCore import Qt
        s = sheet(app)
        app.close = MagicMock()
        qtbot.keyClick(app, Qt.Key.Key_Q)
        app.close.assert_not_called()
        qtbot.keyClick(app, Qt.Key.Key_Escape)
        assert not s.is_open


class TestOrder:
    def carry(self, finger, start, end):
        grids = finger.app.findChildren(SortGrid)
        finger.down(*start)
        assert until(lambda: any(g._lifted for g in grids), 3000)
        finger.to(*end)
        finger.up()
        assert until(lambda: not any(g.carrying for g in grids), 3000)

    def test_carry_a_figure_on_home(self, app, finger):
        home = app.home_page
        self.carry(finger, middle(app, home.cpu), middle(app, home.disk))
        assert home.figure_row.keys == ['ram', 'disk', 'cpu', 'containers']
        assert app.config.get_nested('ui', 'figures') == home.figure_row.keys
        assert app.stack.currentIndex() == HOME and home.cpu.isVisible()

    def test_holding_without_moving_offers_other_figures(self, app, finger):
        seen = []

        def look():
            top = open_slabs(app)[-1]
            top.figure_chips['down'].click()
            seen.append(sum(c.isChecked() for c in top.figure_chips.values()))
            top.accept()
        QTimer.singleShot(1200, look)
        x, y = middle(app, app.home_page.cpu)
        finger.down(x, y)
        QTest.qWait(520)
        finger.up()
        QTest.qWait(1000)
        assert seen == [4]
        assert app.home_page.figure_row.keys == ['ram', 'disk', 'containers', 'down']
        assert app.home_page.down.value.text() == "2.4"

    def test_containers_keep_your_order_with_stopped_ones_first(self, app, finger):
        app.stack.slide_to(CONTAINERS)
        settle(app)
        page = app.containers_page
        assert page.grid.keys[:3] == ['paperless', 'forgejo', 'grafana']
        self.carry(finger, middle(app, page._rows['redis']), middle(app, page._rows['forgejo']))
        assert page.grid.keys[:3] == ['paperless', 'redis', 'forgejo']
        app.update_ui(snapshot())
        assert page.grid.keys[:3] == ['paperless', 'redis', 'forgejo']
        assert ConfigManager().get_nested('ui', 'containers')[1] == 'redis'

    def test_new_data_does_not_take_an_item_out_of_your_hand(self, app, finger):
        app.stack.slide_to(CONTAINERS)
        settle(app)
        grid = app.containers_page.grid
        finger.down(*middle(app, app.containers_page._rows['redis']))
        QTest.qWait(520)
        app.update_ui(snapshot(containers=[]))
        assert grid.carrying
        finger.up()
        for _ in range(100):        # It glides to its place, which takes longer on a busy machine
            if not grid.carrying:
                break
            QTest.qWait(20)
        assert not grid.carrying

    def test_quotes_and_stations(self, app, finger):
        put_devices(app, SPEAKER)
        app.stack.slide_to(MARKETS)
        settle(app)
        rows = app.markets_page._rows
        self.carry(finger, middle(app, rows['nexo']), middle(app, rows['bitcoin']))
        assert app.config.get_nested('ui', 'quotes') == ['nexo', 'bitcoin', 'ethereum', 'eurusd']
        app.stack.slide_to(REMOTE)
        settle(app)
        tiles = app.remote_page.tiles
        self.carry(finger, middle(app, tiles["FIP"]), middle(app, tiles["Radio Paradise"]))
        assert app.config.get_nested('radio', 'stations')[0].startswith("FIP https://")
        app.cast._casts['sp'].media_controller.play_media.assert_not_called()

    def test_pages_in_your_own_order(self, app, finger):
        app.book.set_order(['news', 'system'])
        for page in ('remote', 'markets'):
            app.book.set_hidden(page, True)
        app._keep_pages()
        assert app.stack.order == [HOME, NEWS, SYSTEM, CONTROLS, CONTAINERS, 4, LOGS, AI, CALENDAR]
        finger.down(600, 300).to(300, 300, steps=4).up()
        settle(app)
        assert app.stack.currentIndex() == NEWS
        app.open_page(MARKETS)          # A hidden page can still be asked for by a phone
        settle(app)
        assert app.stack.currentIndex() == MARKETS
        app.rotation.turn()                 # The touch is long ago: back to the main page
        settle(app)
        assert app.stack.currentIndex() == HOME

    def test_arrange_moves_everything_but_home(self, app, finger, monkeypatch):
        monkeypatch.setattr(TouchDialog, 'exec', TouchDialog.open)     # Without waiting for an answer
        app.show_arrange()
        settle(app)
        rows, sheet = open_slabs(app)[0].rows, open_slabs(app)[0]
        assert sheet.grid.on_hold(QPointF(rows['home'].mapToGlobal(rows['home'].rect().center()))) is None
        self.carry(finger, middle(app, rows['news']), middle(app, rows['remote']))
        assert app.book.order[:3] == ['home', 'news', 'remote']
        finger.tap(rows['news'].mapTo(app, rows['news'].rect().topLeft()).x() + 80, middle(app, rows['news'])[1])
        assert until(lambda: len(open_slabs(app)) == 2)
        settle(app)
        page = next(s for s in open_slabs(app) if s is not sheet)
        for b in (page.times[300], page.make_main):
            assert until(lambda: app.childAt(*middle(app, b)) is b)      # The sheet has come to rest
            finger.tap(*middle(app, b))
        assert app.book.seconds('news') == 300 and app.book.main == 'news'
        assert sheet.switches['news'].isHidden() and not page.times[0].isEnabled()
        page.reject()
        sheet.reject()
        settle(app)

    def test_choices_survive_nonsense(self):
        assert chosen_figures(['up', 'what', 'up']) == ['up', *USUAL_FIGURES[:3]]
        assert chosen_figures(None) == USUAL_FIGURES
        assert short_rate(0) == ("0", "KB/s") and short_rate(2.4e6) == ("2.4", "MB/s")


class TestLock:
    @pytest.fixture
    def clock(self):
        return [100.0]

    @pytest.fixture
    def store(self, tmp_path, clock):
        return PinStore(str(tmp_path / "p" / "pin.json"), clock=lambda: clock[0])

    def test_the_pin_is_kept_as_a_hash_only_you_can_read(self, store, tmp_path):
        assert store.check("anything") and not store.is_set
        store.set("4711")
        path = tmp_path / "p" / "pin.json"
        assert "4711" not in path.read_text() and path.stat().st_mode & 0o777 == 0o600
        again = PinStore(str(path))
        assert again.check("4711") and not again.check("0000")
        again.clear()
        assert not PinStore(str(path)).is_set

    def test_too_many_tries(self, store, clock):
        store.set("4711")
        for _ in range(5):
            assert not store.check("0000")
        assert store.wait_s() == 30 and not store.check("4711")
        clock[0] += 31
        assert store.check("4711")

    def test_a_new_pin_is_typed_twice(self, app, store):
        dialog = PinDialog(store, app, new=True)
        dialog.open()
        for pin in ("1111", "2222"):
            dialog.pad.typed.emit(pin)
        assert dialog.is_open and not store.is_set
        for pin in ("1111", "1111"):
            dialog.pad.typed.emit(pin)
        assert not dialog.is_open and store.check("1111")

    def test_swipe_up_without_a_pin(self, app, finger):
        app.lock_screen.lock()
        settle(app)
        finger.down(600, 600).to(600, 200).up()
        settle(app)
        assert not app.lock_screen.is_open

    def test_with_a_pin_only_the_pin_opens_it(self, app, finger):
        app.pin.set("1234")
        app.lock_screen.lock()
        settle(app)
        finger.down(600, 600).to(600, 100).up()
        settle(app)
        assert app.lock_screen.is_open and app.lock_screen.pad.isVisible()
        finger.down(640, 5).to(640, 500).up()      # No way around it through the shade
        assert not app.shade.is_open
        app.lock_screen.pad.typed.emit("0000")
        assert app.lock_screen.is_open
        app.lock_screen.pad.typed.emit("1234")
        assert not app.lock_screen.is_open

    def test_no_key_gets_past_the_lock(self, app, qtbot):
        from PyQt6.QtCore import Qt
        app.pin.set("1234")
        app.lock_screen.lock()
        settle(app)
        app.close = MagicMock()
        for key in (Qt.Key.Key_Escape, Qt.Key.Key_Q, Qt.Key.Key_S):
            qtbot.keyClick(app, key)
        assert app.lock_screen.is_open
        app.close.assert_not_called()

    def test_an_alert_shows_over_the_lock_and_opens_nothing(self, app, finger):
        app.pin.set("1234")
        app.lock_screen.lock()
        settle(app)
        app.handle_alert("SERVICE DOWN: SSH", None)
        order = [w for w in app.children() if isinstance(w, QWidget)]
        assert order.index(app.alert_overlay) > order.index(app.lock_screen)
        QTest.qWait(300)
        finger.tap(*middle(app, app.alert_overlay))
        assert not app.alert_overlay.showing and app.lock_screen.is_open

    def test_controls_ask_first(self, app, finger, monkeypatch):
        asked, app.restart_app = [], MagicMock()
        monkeypatch.setattr('ui.dialogs.confirm.ask', lambda title, *_: asked.append(title))
        app.stack.slide_to(CONTROLS)
        settle(app)
        for key in ('update', 'docker', 'restart', 'reboot', 'shutdown'):
            finger.tap(*middle(app, app.controls_page.tiles[key]))
        assert len(asked) == 5 and asked[2] == "Restart the dashboard?"
        assert app.controls_page.state.text() == "3 updates waiting"
        app.restart_app.assert_not_called()

    def test_power_asks_for_the_pin(self, app):
        app.pin.set("1234")
        app.sys_control.reboot.reset_mock()
        app._execute_async_action = MagicMock()
        QTimer.singleShot(100, lambda: open_slabs(app)[-1].reject())
        app.controls_page.reboot_requested.emit()
        app._execute_async_action.assert_not_called()
        QTimer.singleShot(100, lambda: open_slabs(app)[-1].pad.typed.emit("1234"))
        app.controls_page.reboot_requested.emit()
        app._execute_async_action.assert_called_once()


class TestPairing:
    def test_refuse_and_then_ask_again(self, app, finger):
        app.phone.show_pairing("Phone", "123456")
        settle(app)
        app.phone._pairing.reject()
        settle(app)
        app.phone.finish_pairing(False)
        app.phone.show_pairing("Phone", "654321")
        app.phone.finish_pairing(True)
        assert app.alert_overlay.message == "Phone paired"


class TestSettings:
    def test_a_failed_save_keeps_the_old_file(self, tmp_path):
        ConfigManager.reset_instance()
        path = tmp_path / "own.json"
        path.write_text('{"a": 1}')
        config = ConfigManager(str(path))
        config.set_nested('a', value=object())      # Cannot be written
        assert not config.save() and path.read_text() == '{"a": 1}'
        config.set_nested('a', value=2)
        assert config.save() and '"a": 2' in path.read_text()
        assert not list(tmp_path.glob("*.new"))

    def test_pushing_changed_settings_away_asks(self, app):
        steps = []

        def push():
            dialog = open_slabs(app)[-1]
            dialog.complete()           # Its other tabs come a moment later
            dialog.hold_spin.setValue(35)
            QTimer.singleShot(100, lambda: (steps.append(len(open_slabs(app))), open_slabs(app)[-1].accept()))
            dialog.dismiss()
        QTimer.singleShot(50, push)
        app.show_settings()
        assert steps == [2] and app.config.get_nested('display', 'hold_minutes') == 35

    def test_unchanged_settings_just_close(self, app):
        QTimer.singleShot(50, lambda: open_slabs(app)[-1].dismiss())
        app.show_settings()
        assert not open_slabs(app)
