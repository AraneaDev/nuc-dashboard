"""What other people run into: a first start, another machine, another screen, their own choices."""
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

import agents
import main
from checkup import checkup
from config import ConfigManager
from logic.coins import USUAL, coin_id, coins, name, ticker
from logic.docker import RETRY_S, DockerManager
from logic.external import InfoManager, find_places, place_of
from logic.network import NetworkMonitor
from logic.radio import MOST, STATIONS, _tidy, find_stations
from options import option
from pagebook import Refused
from services.external_data import ExternalDataService
from tests.app import make_app, snapshot
from ui.board.markets import MarketsPage
from ui.board.wording import freezing, wind_text
from ui.dialogs import AgentsDialog, PlaceDialog, SettingsDialog, StationDialog, WelcomeDialog
from upgrade import bring_along

OSLO = {'name': "Oslo", 'where': "Oslo, Norway", 'latitude': 59.9127, 'longitude': 10.7461}


@pytest.fixture
def app(qapp, tmp_path):
    window = make_app(tmp_path)
    yield window


@pytest.fixture
def nobody(tmp_path):
    """A config of someone who chose nothing yet."""
    ConfigManager.reset_instance()
    return ConfigManager(str(tmp_path / "new" / "config.json"))


def test_a_mistake_behind_a_button_does_not_end_the_program(tmp_path):
    """In a program of its own, as pytest catches such things itself."""
    script = ("import sys; sys.path.insert(0, 'src'); import main; from PyQt6.QtCore import QCoreApplication, QTimer; "
              "sys.excepthook = main.stay_up; app = QCoreApplication([]); QTimer.singleShot(0, lambda: 1 / 0); "
              "QTimer.singleShot(50, lambda: (print('still here'), app.quit())); app.exec()")
    ran = subprocess.run([sys.executable, '-c', script], capture_output=True, text=True, timeout=60,
                         env={**os.environ, 'NUCDASH_HOME': str(tmp_path), 'QT_QPA_PLATFORM': 'offscreen'})
    assert ran.returncode == 0 and "still here" in ran.stdout and "ZeroDivisionError" in ran.stderr


class TestSettingsFile:
    def test_settings_of_an_older_version_come_along_once(self, tmp_path):
        old, new = tmp_path / "config.json", tmp_path / "home" / "config.json"
        old.write_text('{"ui": {"text_size": "large"}}')
        assert bring_along(str(new), str(old))
        found = json.loads(new.read_text())
        assert found['ui'] == {'text_size': "large"} and old.exists()
        # The standard lists became other ones; nobody loses what they had
        assert found['radio']['stations'][0].startswith("NPO Radio 2 ") and any("NOS" in f for f in found['news']['feeds'])
        old.write_text('{}')
        assert not bring_along(str(new), str(old))
        assert json.loads(new.read_text())['ui']

    def test_a_broken_old_file_changes_nothing(self, tmp_path):
        (tmp_path / "config.json").write_text('{"ui"')
        assert not bring_along(str(tmp_path / "home" / "config.json"), str(tmp_path / "config.json"))
        assert not (tmp_path / "home" / "config.json").exists()

    def test_the_first_save_makes_the_folder(self, nobody, tmp_path):
        nobody.set_nested('ui', 'text_size', value='large')
        assert nobody.save() and (tmp_path / "new" / "config.json").exists()


class TestPlace:
    def test_nobody_is_somewhere_by_default(self, nobody):
        assert place_of(nobody) is None
        with patch('logic.external.requests.get') as get:
            assert InfoManager().get_weather() == {}
            get.assert_not_called()
        service = ExternalDataService(MagicMock(), lambda: None, nobody)
        assert not service.due('weather')
        nobody.set_nested('location', 'latitude', value=0)
        nobody.set_nested('location', 'longitude', value=0)
        assert place_of(nobody) == (0, 0) and service.due('weather')

    def test_places_are_found_by_name(self):
        answer = {'results': [{'name': "Oslo", 'admin1': "Oslo", 'country': "Norway", 'latitude': 59.91273, 'longitude': 10.74609},
                              {'name': "Oslo", 'admin1': "Minnesota", 'country': "United States", 'latitude': 48.19, 'longitude': -97.13},
                              {'name': "Nowhere"}]}
        with patch('logic.external._get_json', return_value=answer):
            assert [p['where'] for p in find_places(" Oslo ")] == ["Oslo, Norway", "Minnesota, United States"]
        with patch('logic.external._get_json', return_value={}):
            assert find_places("x") == []

    def test_choosing_one(self, app):
        def load(work, then, failed):
            then(work())
        dialog = PlaceDialog(lambda words: [OSLO] if words == "oslo" else [], load, app)
        dialog.show()
        dialog.words.setText("o")
        dialog.search()
        assert "two letters" in dialog.state.text()
        dialog.words.setText("oslp")
        dialog.search()
        assert "Nothing found" in dialog.state.text() and dialog.go.isEnabled()
        dialog.words.setText("oslo")
        dialog.search()
        dialog._grid.itemAt(0).widget().clicked.emit()
        assert dialog.found == OSLO

    def test_home_asks_for_it(self, app):
        app.update_ui(snapshot(weather={}, placed=False))
        asked = MagicMock()
        app.home_page.place_wanted.connect(asked)
        assert app.home_page.condition.text() == "Choose a place"
        with patch.object(main, 'PlaceDialog') as sheet:
            sheet.return_value.found = OSLO
            app.home_page._open_weather()
        asked.assert_called_once()
        assert app.config.get('location') == {k: OSLO[k] for k in ('name', 'latitude', 'longitude')}
        app.update_ui(snapshot(weather={}, placed=True))
        assert app.home_page.condition.text() == "Waiting for the forecast"

    def test_another_place_never_shows_the_weather_of_the_last(self):
        info, config = MagicMock(), ConfigManager()
        info.get_weather.return_value = {'t': 1}
        service = ExternalDataService(info, lambda: None, config)
        service.refresh('weather')
        assert not service.due('weather')
        config.set_nested('location', 'latitude', value=10.0)
        assert service.due('weather')
        info.get_weather.return_value = {}
        service.refresh('weather')
        assert service.get('weather') is None and 'weather' not in service.updated_at


    def test_fahrenheit_and_miles(self):
        weather = {'current_weather': {'temperature': 40, 'windspeed': 12.4, 'winddirection': 230},
                   'current_weather_units': {'windspeed': "mp/h"}, 'hourly_units': {'temperature_2m': "°F"}}
        assert (wind_text(weather), wind_text(weather, alone=False), freezing(weather)) == ("Wind 12 mph SW", "wind 12 mph SW", 32)
        assert (wind_text({'current_weather': {'windspeed': 22}}), freezing({})) == ("Wind 22 km/h", 0)
        config = ConfigManager()
        config.set_nested('location', 'units', value='imperial')
        with patch('logic.external._get_json') as get:
            InfoManager().get_weather()
        assert get.call_args.kwargs['temperature_unit'] == 'fahrenheit'


class TestCoins:
    def test_people_type_names_and_tickers(self):
        assert [coin_id(t) for t in ("BTC", " Bitcoin ", "bitcoin", "xrp", "Some Coin")] == ['bitcoin'] * 3 + ['ripple', 'some-coin']
        assert coins(["btc", "Bitcoin", "", "doge", "ada", "dot"]) == ('bitcoin', 'dogecoin', 'cardano')
        assert coins([]) == coins(None) == USUAL
        assert (name('some-coin'), ticker('some-coin'), ticker('eurusd')) == ("Some Coin", "SOME COIN", "EUR/USD")

    def test_markets_follows_the_choice(self, qapp):
        page = MarketsPage(order=['ethereum', 'eurusd'], coins=('bitcoin', 'ethereum', 'nexo'))
        assert page.quotes.keys == ['ethereum', 'eurusd', 'bitcoin', 'nexo'] and page.chosen == 'ethereum'
        page.update_data({'coins': ('solana', 'bitcoin'), 'crypto': {'solana': {'eur': 100}}, 'coin_histories': {'solana': [1, 2]}})
        assert page.quotes.keys == ['eurusd', 'solana', 'bitcoin'] and page.chosen == 'eurusd'
        page.choose('solana')
        assert page.name.text() == "Solana" and page.price.text() == "€100.00"

    def test_each_choice_is_asked_about(self):
        info, config = MagicMock(), ConfigManager()
        service = ExternalDataService(info, lambda: None, config)
        service.fetch_all()
        config.set_nested('crypto', 'coins', value=["sol"])
        assert service.due('crypto') and service.due('solana_history') and not service.due('news')


class TestOtherMachines:
    def test_only_what_is_installed_is_watched(self):
        for said, there in (("loaded\n", True), ("masked\n", True), ("not-found\n", False), ("", False)):
            with patch('logic.network._output', return_value=said):
                assert NetworkMonitor.is_installed('ssh') is there

    def test_which_services_is_a_setting(self):
        services = option('services.check_list')
        assert services.read(["nginx", "getty@tty1"]) == ["nginx", "getty@tty1"]
        for wrong in ("--now", "a/b", "a;b"):
            with pytest.raises(Refused):
                services.read([wrong])

    def test_docker_may_come_later(self):
        clock = [1000.0]
        with patch('logic.docker.docker.from_env', side_effect=OSError("no socket")) as connect, \
                patch('logic.docker.time.monotonic', lambda: clock[0]):
            manager = DockerManager()
            assert not manager.available and manager.get_containers() == []
            connect.side_effect, connect.return_value.containers.list.return_value = None, []
            manager.get_containers()
            assert not manager.available
            clock[0] += RETRY_S
            manager.get_containers()
            assert manager.available

    def test_what_is_missing_says_how_to_add_it(self):
        found = {c.key: c for c in checkup(False, False, [], which=lambda _: None, exists=lambda _: False)}
        assert not any(c.there for c in found.values())
        assert "isn't installed" in found['docker'].words and "make-certs" in found['phone'].words
        found = {c.key: c for c in checkup(False, True, ["Claude"], which=lambda name: f"/bin/{name}", exists=lambda _: True)}
        assert "usermod" in found['docker'].words and found['agents'].words == "Claude"
        assert found['sudo'].there and found['phone'].there and found['apt'].there

    @pytest.mark.parametrize("size, scale", [((1280, 720), 1), ((1920, 1080), 1.5), ((1024, 600), 0.8), ((1280, 800), 1), ((3840, 2160), 3)])
    def test_another_screen(self, size, scale):
        assert main.scale_for(*size) == scale

    def test_a_window_to_try_it(self):
        assert main.options(['--window']).window and not main.options([]).window


class TestAgents:
    ALL = staticmethod(lambda name: f"/usr/bin/{name}")

    def test_each_says_what_it_misses(self):
        assert [f.words for f in agents.look(lambda _: None)] == ["Not installed"] * 3
        assert "Not logged in. Run “claude”" in agents.look(self.ALL, lambda _: False)[0].words
        without = agents.look(lambda name: None if name == 'bwrap' else f"/usr/bin/{name}", lambda _: True)
        assert [bool(f.agent) for f in without] == [True, False, False] and "bubblewrap" in without[1].words
        refused = agents.look(self.ALL, lambda _: True, lambda: False)
        assert [bool(f.agent) for f in refused] == [True, False, False] and "refuses" in refused[2].words
        assert [f.agent.id for f in agents.look(self.ALL, lambda _: True, lambda: True)] == ['claude', 'codex', 'agy']

    def test_they_come_and_go_while_it_runs(self, app):
        found = agents.look(self.ALL, lambda _: True, lambda: True)
        app._load = lambda work, then: then(work())
        assert app.chat.agent == "" and not app.chat_panel.field.isEnabled()
        with patch.object(agents, 'look', lambda: found):
            app.look_for_agents()
        app.chat_panel.refresh()
        assert list(app.chat_panel.chips) == ['claude', 'codex', 'agy'] and app.chat_panel.field.isEnabled()
        app.chat._add('person', "Hello")
        with patch.object(agents, 'look', lambda: found[1:]):
            app.look_for_agents()
        app.chat_panel.refresh()
        assert app.chat.agent == 'codex' and app.chat.talk.messages == []
        app.chat.set_agents([f.agent for f in found])
        assert app.chat.talk.messages[0].text == "Hello"        # It kept the conversation

    def test_nobody_leaves_in_the_middle_of_an_answer(self, app):
        app.chat.agents, app.chat._process = {'claude': SimpleNamespace(id='claude', name="Claude")}, object()
        app.chat.set_agents([])
        assert app.chat.agents
        app.chat._process = None

    def test_the_sheet(self, app):
        sheet = AgentsDialog(lambda then: then(agents.look(self.ALL, lambda _: True, lambda: False)), app)
        assert sheet._rows.count() == 3 and sheet.again.isEnabled()


class TestStations:
    ANSWER = (
        {'name': "Jazz  24", 'url_resolved': "https://x/jazz", 'codec': "MP3", 'bitrate': 128, 'country': "The Netherlands"},
        {'name': "JAZZ 24", 'url_resolved': "https://x/other", 'codec': "MP3"},
        {'name': "Odd", 'url_resolved': "https://x/odd", 'codec': "OGG"},
        {'name': "Broken", 'url_resolved': "ftp://x", 'codec': "AAC"},
        {'name': "", 'url_resolved': "https://x/none", 'codec': "AAC"})

    def test_finding_them(self):
        get = MagicMock()
        get.return_value.json.return_value = self.ANSWER
        assert find_stations("Jazz", get) == [{'name': "Jazz 24", 'where': "Netherlands, 128 kbps", 'url': "https://x/jazz"}]
        assert [('name' in c.kwargs['params'], 'tag' in c.kwargs['params']) for c in get.call_args_list] == [(True, False), (False, True)]
        get.side_effect = main_error()
        assert find_stations("Jazz", get) == []

    @pytest.mark.parametrize("name, tidy", [
        ("  Radio   538 ", "Radio 538"), ("-- # TOP 100 CHARTS --- DJ MIXES -- Pop, Dance", "TOP 100 CHARTS"),
        ("Cafe Roma Lounge | Music Jazz, Ambient, Chill", "Cafe Roma Lounge"), ("Jazz - Blues", "Jazz - Blues"),
        ("one two three four five six seven eight nine", "one two three four five six seven eight")])
    def test_names_without_the_noise(self, name, tidy):
        assert _tidy(name) == tidy

    def test_adding_and_removing(self, app):
        config = app.config
        config.set_nested('radio', 'stations', value=[])
        new = {'name': "Jazz 24", 'where': "", 'url': "https://x/jazz"}
        sheet = SettingsDialog(config, app, find_station=lambda: new)
        assert sheet._stations == STATIONS and not sheet.station_reset.isEnabled() and not sheet.save.isEnabled()
        sheet._show_stations(STATIONS[1:3])
        sheet.station_add.click()
        assert sheet.save.isEnabled()
        sheet.save_settings()
        assert config.get_nested('radio', 'stations') == [" ".join(s) for s in (*STATIONS[1:3], ("Jazz 24", "https://x/jazz"))]
        sheet = SettingsDialog(config, app)
        sheet._show_stations([(f"S{i}", f"https://x/{i}") for i in range(MOST)])
        assert not sheet.station_add.isEnabled()
        sheet.station_reset.click()
        sheet.save_settings()
        assert config.get_nested('radio', 'stations') == []        # So it can improve with the dashboard

    def test_an_address_of_your_own(self, app):
        sheet = StationDialog(None, None, app)
        sheet.name.setText("Mine")
        sheet.address.setText("not an address")
        sheet.add.click()
        assert "starts with http" in sheet.state.text() and sheet.found is None
        sheet.address.setText("https://x/mine.mp3")
        sheet.add.click()
        assert sheet.found['url'] == "https://x/mine.mp3"


def main_error():
    """What a site that is gone gives."""
    import requests
    return requests.ConnectionError("gone")


class TestWelcome:
    def test_only_when_nobody_set_it_up(self, app):
        with patch.object(main, 'WelcomeDialog') as sheet:
            app._welcome()
            sheet.assert_not_called()           # The test config has a place
            app.config.set_nested('location', 'latitude', value=None)
            app._welcome()
            sheet.return_value.exec.assert_called_once()
            app._welcome()
            sheet.return_value.exec.assert_called_once()

    def test_the_button_says_which_place(self, app):
        dialog = WelcomeDialog(checkup(True, True, []), app)
        dialog.show_place("Oslo")
        assert dialog.place.text() == "Weather for Oslo"


class TestOneLineInstall:
    """install.sh read from a pipe, with a stand-in for the repository."""

    ROOT = Path(__file__).parent.parent

    @pytest.fixture
    def pipe(self, tmp_path):
        repo, home = tmp_path / "repo", tmp_path / "home"
        (repo / "src").mkdir(parents=True)
        home.mkdir()
        (repo / "src" / "main.py").write_text("")
        (repo / "install.sh").write_text('#!/bin/sh\necho "ran in $(dirname "$0") with $*"\n')
        (repo / "install.sh").chmod(0o755)

        def git(*words):
            subprocess.run(['git', '-c', 'user.name=x', '-c', 'user.email=x@example.org', *words], cwd=repo, check=True, capture_output=True)

        def run(*words):
            return subprocess.run(['bash', '-s', '--', *words], input=(self.ROOT / "install.sh").read_text(), text=True, capture_output=True,
                                  cwd=home, env={'HOME': str(home), 'PATH': os.environ['PATH'], 'NUCDASH_REPO': str(repo)})
        git('init', '-q')
        git('add', '-A')
        git('commit', '-qm', "one")
        run.git, run.repo, run.to = git, repo, home / "nuc-dashboard"
        return run

    def test_fetches_and_later_updates(self, pipe):
        first = pipe('--no-start')
        assert first.returncode == 0 and f"ran in {pipe.to} with --no-start" in first.stdout, first.stderr
        (pipe.repo / "new").write_text("")
        pipe.git('add', '-A')
        pipe.git('commit', '-qm', "two")
        assert pipe().returncode == 0 and (pipe.to / "new").exists()

    def test_leaves_another_folder_alone(self, pipe):
        pipe.to.mkdir()
        (pipe.to / "mine").write_text("keep")
        answer = pipe()
        assert answer.returncode == 1 and "isn't the dashboard" in answer.stderr
        assert [f.name for f in pipe.to.iterdir()] == ["mine"]
