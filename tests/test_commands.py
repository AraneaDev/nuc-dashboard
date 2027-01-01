"""Pages by id, the settings with their limits, and the commands: on a whole window and through the command line."""
import gc
import json
import os
import socket
import subprocess
import sys
import threading

import pytest
from PyQt6.QtTest import QTest

import options
from config import ConfigManager
from control import ControlServer
from options import OPTIONS, Refused, option
from pagebook import PageBook, parse_time, time_text
from ui.board.home import FIGURES
from ui.dialogs import SettingsDialog

from .app import make_app, turned

CLI = os.path.join(os.path.dirname(__file__), '..', 'scripts', 'nucdash')


@pytest.fixture
def book():
    return PageBook(ConfigManager())


class TestPageBook:
    def test_home_is_always_first_and_nonsense_is_passed_over(self, book):
        ui = book._config.set_nested
        ui('ui', 'pages', value=["News", "Home", "what", 3, "News", "logs"])     # Older configs hold names
        ui('ui', 'hidden', value=["Markets", "Home"])
        ui('ui', 'main', value="gone")
        ui('ui', 'times', value={'news': "x", 'system': -4, 'logs': True, 'markets': 1})
        assert book.order == ['home', 'news', 'remote', 'markets', 'logs', 'system', 'controls', 'containers', 'network', 'ai', 'calendar']
        assert book.hidden == ['markets'] and book.main == 'home'
        assert [book.seconds(p) for p in ('news', 'system', 'logs', 'markets')] == [600, 60, 0, 10]

    def test_controls_come_after_system_in_an_order_from_before(self, book):
        book._config.set_nested('ui', 'pages', value=['home', 'calendar', 'system', 'news', 'containers', 'network', 'markets', 'ai', 'logs'])
        assert book.order == ['home', 'calendar', 'news', 'markets', 'system', 'controls', 'containers', 'network', 'ai', 'logs', 'remote']

    def test_media_was_called_remote(self, book):
        book._config.set_nested('ui', 'pages', value=["Home", "Remote", "News"])
        assert book.order[1] == 'remote' and book.name('remote') == "Media"
        assert book.find("media") == book.find("Remote") == 'remote'
        book._config.set_nested('ui', 'own', value=[{'id': 'media', 'name': "Media", 'layout': 'one', 'widgets': ['clock']}])
        assert book.find('media') == 'media' and book.find('remote') == 'remote'      # Someone made one before

    def test_moving(self, book):
        book.move('news', 2)
        assert book.order[:3] == ['home', 'news', 'remote']
        for page, place in (('home', 3), ('news', 1), ('news', 12)):
            with pytest.raises(Refused):
                book.move(page, place)

    def test_older_news_minutes_still_count(self, book):
        book._config.set_nested('display', 'news_minutes', value=4)
        assert book.seconds('news') == 240
        book.set_time('news', 30)
        assert book.seconds('news') == 30

    def test_the_main_page_always_shows(self, book):
        book.set_hidden('remote', True)
        book.set_main('remote')
        assert book.hidden == [] and book.seconds('remote') == 60
        with pytest.raises(Refused):
            book.set_hidden('remote', True)
        with pytest.raises(Refused):
            book.set_time('remote', 0)

    def test_pages_under_server_stand_together(self, book):
        assert book.order == ['home', 'remote', 'markets', 'news', 'system', 'controls', 'containers', 'network', 'logs', 'ai', 'calendar']
        book.move('logs', 2)        # One of them only moves among them
        assert book.order == ['home', 'remote', 'markets', 'news', 'logs', 'system', 'controls', 'containers', 'network', 'ai', 'calendar']
        book.move('system', 11)
        assert book.order[4:] == ['logs', 'controls', 'containers', 'network', 'ai', 'system', 'calendar']
        book.move('server', 2)      # All of them
        assert book.order[:8] == ['home', 'logs', 'controls', 'containers', 'network', 'ai', 'system', 'remote']
        for place in (2, 4, 6, 7, 11):
            book.move('news', place)
            inside = [book.order.index(p) for p in book.groups[0].pages]
            assert max(inside) - min(inside) == 5 and book.order[0] == 'home', place

    def test_in_and_out_of_server(self, book):
        book.set_group('ai', None)
        assert book.order[4:] == ['system', 'controls', 'containers', 'network', 'logs', 'ai', 'calendar'] and 'ai' not in book.groups[0].pages
        book.set_group('remote', 'server')
        assert book.order == ['home', 'markets', 'news', 'system', 'controls', 'containers', 'network', 'logs', 'remote', 'ai', 'calendar']
        with pytest.raises(Refused):
            book.set_group('home', 'server')
        for page in list(book.groups[0].pages):
            book.set_group(page, None)
        assert book.groups[0].pages == () and sorted(book.order) == sorted(book.ids)
        book.set_group('news', 'server')
        assert book.groups[0].pages == ('news',)

    def test_a_page_of_your_own_under_server(self, book):
        page = book.add("Desk", 'one', ['clock'])
        book.set_group(page, 'server')
        assert page in book.groups[0].pages
        book.remove(page)
        assert page not in book.groups[0].pages and page not in book.order
        with pytest.raises(Refused):
            book.add("server")

    def test_turning(self, book):
        assert book.following('home') == 'markets'            # Remote only shows when opened
        assert book.following('news') == 'system' and book.following('system') == 'calendar' == book.following('ai') and book.following('calendar') == 'home'
        assert book.following('news', touched=True) == 'home' and book.following('containers', touched=True) == 'home'
        book.set_main('news')
        assert book.following('home', touched=True) == 'news'
        book.set_between(True)
        seen, page, before = [], 'news', None
        for _ in range(12):
            if page != 'news':
                before = page
            page = book.following(page, before)
            seen.append(page)
        assert seen[::2] == ['system', 'calendar', 'home', 'markets', 'system', 'calendar'] and set(seen[1::2]) == {'news'}

    def test_a_group_gets_one_turn(self, book):
        turns = lambda: [p for p in book.shown if book.seconds(p)]
        assert turns() == ['home', 'markets', 'news', 'system', 'calendar']
        assert book.usual_seconds('containers') == 0 and book.usual_seconds('system') == 60
        book.set_time('network', 90)            # Who chooses a time wants to see it
        assert turns() == ['home', 'markets', 'news', 'system', 'network', 'calendar']
        book.set_time('system', 0)
        assert turns() == ['home', 'markets', 'news', 'containers', 'network', 'calendar']
        book.set_time('network', None)
        book.set_hidden('containers', True)
        assert turns() == ['home', 'markets', 'news', 'network', 'calendar']
        book.set_main('ai')
        assert turns() == ['home', 'markets', 'news', 'ai', 'calendar'] and book.following('ai') == 'calendar'
        book.set_group('network', None)
        assert 'network' in turns()

    def test_turning_with_nothing_to_turn_to(self, book):
        for page in book.ids[1:]:
            book.set_time(page, 0)
        assert book.following('home') == 'home'

    def test_times(self):
        assert [parse_time(t) for t in ("90", "30s", "5m", "1h", "never", "usual")] == [90, 30, 300, 3600, 0, None]
        assert time_text(90) == "1 min 30 s" and time_text(3600) == "1 h" and time_text(0) == "When opened"
        for wrong in ("", "-5", "5 days", "²"):
            with pytest.raises(Refused):
                parse_time(wrong)


class TestOptions:
    def test_the_same_limits_as_on_the_settings_sheet(self, qapp):
        sheet = SettingsDialog(ConfigManager())
        for key, widget in (
            ('alerts.cpu_threshold', sheet.cpu_slider), ('alerts.ram_threshold', sheet.ram_slider),
            ('alerts.disk_threshold', sheet.disk_slider), ('alerts.temp_threshold', sheet.temp_slider),
            ('alerts.room_gb', sheet.room_spin), ('alerts.low_room_gb', sheet.low_room_spin),
            ('alerts.cooldown_seconds', sheet.cooldown_spin), ('display.rotation_interval', sheet.rotation_spin),
            ('display.story_seconds', sheet.story_spin), ('display.hold_minutes', sheet.hold_spin),
            ('night.start', sheet.night_start_spin), ('night.end', sheet.night_end_spin),
            ('night.idle_minutes', sheet.night_idle_spin), ('throttle.weather_seconds', sheet.weather_spin),
            ('throttle.crypto_seconds', sheet.crypto_spin), ('throttle.news_seconds', sheet.news_spin),
            ('throttle.fx_seconds', sheet.fx_spin), ('throttle.container_stats_seconds', sheet.container_spin),
        ):
            assert (OPTIONS[key].low, OPTIONS[key].high) == (widget.minimum(), widget.maximum()), key
        assert set(options.FIGURE_KEYS) == set(FIGURES)

    @pytest.mark.parametrize("key, words", [
        ('night.start', ["24"]), ('night.start', ["late"]), ('night.enabled', ["maybe"]), ('ui.text_size', ["huge"]),
        ('ui.figures', ["cpu"]), ('ui.figures', ["cpu", "ram", "disk", "nope"]), ('news.feeds', ["tech Wired"]),
        ('location.latitude', ["nan"]), ('crypto.coins', [","]), ('radio.stations', ["A http://a"] * 16), ('what', ["1"]),
    ])
    def test_refuses(self, key, words):
        with pytest.raises(Refused):
            option(key).read(words)

    def test_reads(self):
        assert option('night.enabled').read(["off"]) is False
        assert option('location.name').read(["Den", "Haag"]) == "Den Haag"
        assert option('crypto.coins').read(["bitcoin,solana", "bitcoin"]) == ['bitcoin', 'solana']


class TestGroups:
    def test_server_is_the_only_one_until_someone_changes_that(self, book):
        assert [(g.id, g.name, g.pages) for g in book.groups] == [
            ('server', "Server", ('system', 'controls', 'containers', 'network', 'logs', 'ai'))]
        book._config.set_nested('ui', 'server', value=['logs', 'news'])       # A choice from before
        assert set(book.groups[0].pages) == {'logs', 'news'}
        assert book._config.get_nested('ui', 'groups') is None                # Looking changes nothing
        media = book.add_group("Media room", ['remote'])
        assert media == 'media-room' and [g.id for g in book.groups] == ['server', 'media-room']
        assert set(book.groups[0].pages) == {'logs', 'news'}

    def test_a_page_is_in_one_group_and_groups_stand_together(self, book):
        home = book.add_group("Home lab", ['news', 'containers', 'calendar'])
        assert book.group_of('containers').id == home and 'containers' not in book.find_group("server").pages
        for page in ('markets', 'remote'):
            for place in range(2, 12):
                book.move(page, place)
                for group in book.groups:
                    at = [book.order.index(p) for p in group.pages]
                    assert max(at) - min(at) == len(at) - 1, (page, place, group.id)
                assert book.order[0] == 'home' and sorted(book.order) == sorted(book.ids)

    def test_moving_a_group(self, book):
        book.add_group("Reading", ['news', 'calendar'])
        book.move("Reading", 2)
        assert book.order[1:3] == ['news', 'calendar']
        book.move('server', 2)
        assert book.order[1] == 'system' and book.order[7:9] == ['news', 'calendar']

    def test_names(self, book):
        reading = book.add_group("Reading")
        for wrong in ("", "News", "reading", "Server", "x" * 15, "on", "off", "none"):
            with pytest.raises(Refused):
                book.add_group(wrong)
        with pytest.raises(Refused):
            book.add("Reading", 'one')                  # Nor a page with the name of a group
        book.rename_group(reading, "Papers")
        assert book.find_group("papers").id == reading
        book.rename_group('server', "Machine")
        assert book.find_group('server').name == "Machine"
        for name in ("A", "B"):
            book.add_group(name)
        with pytest.raises(Refused):
            book.add_group("Fifth")
        with pytest.raises(Refused):
            book.set_group('home', reading)

    def test_removing_one_puts_its_pages_in_the_bar(self, book):
        before = book.order
        book.remove_group("Server")
        assert book.groups == [] and book.order == before
        assert book.add_group("Server", ['logs']) == 'server'

    def test_nonsense_in_the_config(self, book):
        for value in ("x", {}, 3):
            book._config.set_nested('ui', 'groups', value=value)
            assert [g.id for g in book.groups] == ['server']
        book._config.set_nested('ui', 'groups', value=[
            3, {'id': 'news', 'name': "Page", 'pages': ['logs']}, {'id': 'a', 'name': "A", 'pages': ['home', 'logs', 'what', 4]},
            {'id': 'a', 'name': "Again", 'pages': ['ai']}, {'id': 'b', 'name': "B", 'pages': ['logs', 'ai']},
            {'id': 'c', 'name': " ", 'pages': []}, {'id': 'd', 'name': "D", 'pages': None},
            {'id': 'e', 'name': "E", 'pages': []}, {'id': 'f', 'name': "F", 'pages': ['network']}])
        assert [(g.id, g.pages) for g in book.groups] == [
            ('page', ('logs',)), ('a', ()), ('b', ('ai',)), ('d', ())]
        assert sorted(book.order) == sorted(book.ids)

    def test_someones_own_page_called_server_comes_first(self, book):
        book._config.set_nested('ui', 'own', value=[{'id': 'server', 'name': "Mine", 'layout': 'one', 'widgets': ['clock']}])
        assert book.find('server') == 'server' and sorted(book.order) == sorted(book.ids)
        book.move('server', 2)
        assert book.order[1] == 'server'

    def test_an_own_page_and_a_group_both_called_server_keep_their_names(self, book):
        book._config.set_nested('ui', 'own', value=[{'id': 'server', 'name': "Server", 'layout': 'one', 'widgets': ['clock']}])
        book.rename('server', "Server")             # What the sheet does before it changes the layout
        book.set_layout('server', 'halves')
        assert book.pages['server'].layout == 'halves'
        book.rename_group("Server", " Server ")
        assert [g.name for g in book.groups] == ["Server"] and book.name('server') == "Server"

    def test_a_group_survives_a_page_that_gets_its_id_back(self, book):
        book.add_group("Reading", ['news'])
        book._config.set_nested('ui', 'own', value=[{'id': 'reading', 'name': "Mine", 'layout': 'one', 'widgets': ['clock']}])
        group = book.find_group("Reading")
        assert group.pages == ('news',) and group.id != 'reading'
        assert book.group_of('news').id == group.id == book.groups[1].id        # The same each time it is read
        book.set_group('markets', group.id)
        assert book.find_group("Reading").pages == ('news', 'markets')

    def test_the_bar_has_room_for_fifteen(self, book):
        for i in range(4):
            book.add(f"Own {i}", 'one')
        for page in list(book.groups[0].pages):
            book.set_group(page, None)                       # 15 names in the bar itself
        with pytest.raises(Refused, match="group"):
            book.add("Fifth", 'one')
        book.add_group("Mine", ['own-0', 'own-1'])
        book.add("Fifth", 'one')
        with pytest.raises(Refused):
            book.set_group('own-0', None)

    def test_an_empty_group_is_no_way_past_the_limit(self, book):
        for page in list(book.groups[0].pages):
            book.set_group(page, None)
        for i in range(4):
            book.add(f"Own {i}", 'one')                      # 15 names, and Server is empty
        with pytest.raises(Refused, match="bar"):
            book.add_view("NAS", [], "Server")
        assert len(book.own) == 4

    def test_removing_a_group_that_doesnt_fit_the_bar(self, book):
        for i in range(8):
            book.add(f"Own {i}", 'one')
            book.set_group(f'own-{i}', 'server')
        with pytest.raises(Refused, match="bar"):            # 14 in Server, 5 beside it
            book.remove_group('server')
        with pytest.raises(Refused):
            book.set_group('news', 'server')

    def test_a_removed_page_leaves_its_group(self, book):
        page = book.add("Desk", 'one', ['clock'])
        group = book.add_group("Mine", [page])
        book.remove(page)
        assert book.find_group(group).pages == ()


@pytest.fixture
def app(qapp, tmp_path):
    window = make_app(tmp_path)
    yield window


@pytest.fixture
def tell(app):
    from commands import Commands
    commands = Commands(app)

    def tell(line, ok=True):
        answer = commands.run(line.split())
        assert answer['ok'] is ok, answer['text']
        json.dumps(answer['data'])
        return answer
    return tell


class TestCommands:
    def test_pages(self, app, tell):
        tell("page move news 2")
        tell("page hide markets")
        tell("page time news 5m")
        assert app.stack.order == [app.book.number(p) for p in
                                   ('home', 'news', 'remote', 'system', 'controls', 'containers', 'network', 'logs', 'ai', 'calendar')]
        assert json.load(open(app.config._config_path))['ui']['times'] == {'news': 300}
        tell("page move logs before system")
        tell("page move remote after logs")
        assert app.book.order == ['home', 'news', 'markets', 'logs', 'system', 'controls', 'containers', 'network', 'ai', 'remote', 'calendar']
        tell("page open markets")
        turned(app)
        assert app.stack.currentIndex() == app.book.number('markets') and app.rotation.held
        assert "hidden" in tell("page list")['text']
        for wrong in ("page move home 3", "page hide home", "page time news 5s", "page open what", "page what", "page move news up",
                      "page time news", "page move news after news"):
            tell(wrong, ok=False)

    def test_server_as_a_command(self, app, tell):
        before = list(app.book.order)
        assert "begins at number 2" in tell("page move server 2")['text'] and app.stack.order[1] == app.book.number('system')
        assert "begins at number 3" in tell("page move server after remote")['text']
        assert tell("page group ai off")['text'] == "AI is in the bar itself" and "under Server" in tell("page list")['text']
        tell("page move server after system", ok=False)
        for _ in range(3):
            tell("undo")
        assert app.book.order == before and 'ai' in app.book.groups[0].pages

    def test_groups_as_commands(self, app, tell):
        assert tell("group add Reading news calendar")['text'] == "Reading is a new group with News and Calendar"
        assert app.stack.order[-2:] == [app.book.number('news'), app.book.number('calendar')]
        assert tell("group list")['data']['groups'][1] == {'id': 'reading', 'name': "Reading", 'pages': ['news', 'calendar']}
        assert tell("group")['data'] == tell("groups")['data']
        assert "under Reading" in tell("page list")['text']
        assert "begins at number 2" in tell("page move reading 2")['text']
        tell("page move reading before calendar", ok=False)
        tell("page move markets before reading")
        assert app.book.order[1:4] == ['markets', 'news', 'calendar']
        tell("page move markets after reading")
        assert app.book.order[1:4] == ['news', 'calendar', 'markets']
        tell("page move server after reading")
        assert app.book.order[1:4] == ['news', 'calendar', 'system']
        tell("page move server before server", ok=False)
        assert tell("page group markets reading")['text'] == "Markets is under Reading"
        assert tell("page group markets none")['text'] == "Markets is in the bar itself"
        tell("page group ai off")
        assert tell("page group ai on")['text'] == "AI is under Server"          # As it was before there were more
        tell("group name reading Papers")
        tell("group remove papers")
        assert app.book.find_group('reading') is None
        tell("undo")
        assert app.book.find_group('reading').pages == ('news', 'calendar')
        for wrong in ("group add News", "group add X what", "group remove what", "group what", "page group home server", "page group ai what"):
            tell(wrong, ok=False)
        assert app.book.find_group('x') is None          # Refused halfway leaves nothing

    def test_on_without_server(self, app, tell):
        tell("group remove server")
        assert "no group" in tell("page group ai on", ok=False)['text']

    def test_the_page_that_shows_gets_its_new_time(self, app, tell):
        tell("page time home 2m")
        assert app.rotation.timer.interval() == 120_000

    def test_settings(self, app, tell):
        tell("set display.paused on")
        assert app.rotation.paused
        tell("set ui.figures up down cpu ram")
        assert app.home_page.figure_row.keys == ['up', 'down', 'cpu', 'ram']
        tell("set ui.quotes nexo eurusd bitcoin ethereum")
        assert app.markets_page.quotes.keys == ['nexo', 'eurusd', 'bitcoin', 'ethereum']
        assert tell("get night.start")['data'] == 23
        tell("set night.start 0")
        assert tell("get night.start")['data'] == 0
        tell("reset night.start")
        assert tell("get night.start")['data'] == 23
        assert set(tell("get")['data']) == set(OPTIONS)
        assert "night.start" in tell("get start", ok=False)['text']

    def test_undo(self, app, tell):
        before = app.config.snapshot()
        tell("page main news")
        tell("set ui.text_size large")
        tell("set ui.text_size large")          # Changes nothing, so there is nothing to take back
        tell("undo")
        tell("undo")
        assert app.config.snapshot() == before
        tell("undo", ok=False)

    def test_undo_leaves_later_choices_alone(self, app, tell):
        tell("set display.paused on")
        app.rotation.pause(False)
        assert "changed again" in tell("undo", ok=False)['text']
        assert not app.rotation.paused

    def test_a_change_that_cannot_be_saved_is_not_made(self, app, tell, monkeypatch):
        monkeypatch.setattr(app.config, 'save', lambda: False)
        tell("page main news", ok=False)
        assert app.book.main == 'home'
        tell("undo", ok=False)

    def test_looking(self, tell):
        assert tell("status")['data']['page'] == 'home'
        assert len(tell("show containers")['data']) == 12
        assert {c['level'] for c in tell("help")['data']} == {'read', 'change', 'act'}
        tell("show secrets", ok=False)

    def test_containers(self, app, tell):
        app.restart_container = lambda cid: setattr(app, 'asked', cid)
        tell("container restart redis")
        assert app.asked == 'redis'
        for wrong in ("container restart what", "container eat redis", "container restart"):
            tell(wrong, ok=False)

    def test_starts_with_the_main_page(self, qapp, tmp_path):
        PageBook(ConfigManager()).set_main('markets')
        window = make_app(tmp_path)
        assert window.stack.currentIndex() == window.rail._current == window.book.number('markets')


class TestCommandLine:
    @staticmethod
    def call(qapp, *words, given=""):
        """Run it next to the event loop that has to answer."""
        done = {}
        thread = threading.Thread(target=lambda: done.update(result=subprocess.run(
            [sys.executable, CLI, *words], input=given, capture_output=True, text=True, timeout=20)))
        thread.start()
        while thread.is_alive():
            QTest.qWait(10)
        return done['result']

    def test_there_and_back(self, app, qapp):
        result = self.call(qapp, "page", "time", "news", "5m")
        assert (result.returncode, result.stdout) == (0, "News stays for 5 min\n")
        assert app.book.seconds('news') == 300
        result = self.call(qapp, "page", "hide", "home")
        assert result.returncode == 1 and "always there" in result.stderr
        assert json.loads(self.call(qapp, "status", "--json").stdout)['data']['page'] == 'home'
        assert os.stat(os.environ['NUCDASH_SOCKET']).st_mode & 0o077 == 0     # Only for this user

    def test_a_view_from_a_file(self, app, qapp):
        view = json.dumps({"name": "Mine", "blocks": [{"type": "figure", "read": "cpu"}]})
        assert self.call(qapp, "view", "make", "-", given=view).stdout == "Mine is a new page\n"
        assert self.call(qapp, "note", "-", given=view).returncode == 0 and app.desk.note == "-"

    def test_no_dashboard(self, qapp):
        result = self.call(qapp, "status")
        assert result.returncode == 2 and "isn't running" in result.stderr

    def test_python_tidying_up_does_not_lose_a_command(self, qapp, tmp_path):
        """Between letting someone in and hearing what they ask."""
        door = ControlServer(lambda words: {'ok': True, 'text': " ".join(words), 'data': None}, path=str(tmp_path / "door.sock"))
        assert door.start()
        with socket.socket(socket.AF_UNIX) as visitor:
            visitor.connect(str(tmp_path / "door.sock"))
            QTest.qWait(50)
            gc.collect()
            visitor.sendall(b'{"command": ["status"]}\n')
            QTest.qWait(200)
            visitor.settimeout(1)
            assert json.loads(visitor.recv(4096))['text'] == "status"
        QTest.qWait(50)
        assert not door._visitors
        door.stop()

    def test_a_second_dashboard_leaves_the_first_one_its_socket(self, app):
        assert not ControlServer(lambda words: {}).start()

    def test_what_is_not_a_command(self, qapp):
        def broken(_words):
            raise RuntimeError("secret")
        server = ControlServer(broken)
        for line in (b"x\n", b"[]\n", b'{"command": "help"}\n', b'{"command": [1]}\n'):
            assert "not a command" in server._answer(line)['text']
        assert "secret" not in server._answer(b'{"command": ["help"]}')['text']
