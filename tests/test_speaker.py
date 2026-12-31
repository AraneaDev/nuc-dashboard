"""The machine's own speaker: radio that starts, drops and comes back, and its place among the cast devices. Nothing sounds."""
import importlib
import inspect
import json

import pytest

import speaker
from cast import CastHub
from speaker import HERE, PAUSES, STALL_S, START_S, STEADY_S, Speaker
from tests.app import SPEAKER, make_app

REAL_PLAYER = speaker.Player       # Before conftest.py puts it away
URL = "https://x/groove.mp3"


class Player:
    """A stand-in for Qt's player that goes on as far as a test says."""

    def __init__(self, on_broken, on_ended, on_outputs):
        self.on_broken, self.on_ended, self.on_outputs, self.held = on_broken, on_ended, on_outputs, False
        self.opened, self.at, self.level, self.outputs = [], 0, None, True

    def has_output(self):
        return self.outputs

    def open(self, url):
        self.opened.append(url)
        self.at, self.held = 0, False

    def pause(self):
        self.held = True

    def go_on(self):
        self.held = False

    def close(self):
        self.at = 0

    def position(self):
        return self.at

    def set_volume(self, level):
        self.level = level


@pytest.fixture
def here(qapp, tmp_path, monkeypatch):
    """A hub with only this machine's speaker, and a clock that a test moves."""
    monkeypatch.setattr(speaker, 'Player', Player)
    now = [1000.0]
    s = Speaker(path=str(tmp_path / "speaker.json"), clock=lambda: now[0])
    hub = CastHub(speaker=s)
    s.start()
    s._tick.stop()
    hub.said = []
    hub.failed.connect(hub.said.append)

    def wait(seconds, plays=False):
        for _ in range(int(seconds)):
            now[0] += 1
            if plays:
                s._player.at += 1000
            s.look()
    hub.wait, hub.player, hub.speaker = wait, s._player, s
    hub.now = lambda: next((d for d in hub.devices() if d.id == HERE), None)
    return hub


@pytest.mark.parametrize("stand_in", ["test_speaker", "test_voice"])
def test_the_stand_ins_are_like_the_real_player(stand_in):
    """One that took other things hid a crash of the voice."""
    there = importlib.import_module(f"tests.{stand_in}").Player
    for name, method in inspect.getmembers(there, inspect.isfunction):
        assert list(inspect.signature(method).parameters) == list(inspect.signature(getattr(REAL_PLAYER, name)).parameters), name


class TestPlaying:
    def test_a_station_starts_and_stops(self, here):
        here.play_station(HERE, "Groove Salad", URL)
        assert here.now().starting == "Groove Salad" and not here.now().playing
        here.wait(1, plays=True)
        d = here.now()
        assert (d.starting, d.state, d.title, d.can_pause) == ("", "PLAYING", "Groove Salad", False)
        here.play_pause(HERE)       # Radio stops rather than pauses
        assert not here.now().busy and not here.now().state
        here.wait(60)
        assert here.player.opened == [URL] and here.said == []

    def test_play_goes_on_with_the_last_station(self, here):
        here.play_pause(HERE)
        assert here.said == ["Choose a station first"]
        here.play_station(HERE, "Groove Salad", URL)
        here.stop(HERE)
        here.play_pause(HERE)
        assert here.now().starting == "Groove Salad"

    def test_another_station_takes_over(self, here):
        here.play_station(HERE, "One", "https://x/1")
        here.wait(2, plays=True)
        here.play_station(HERE, "Two", "https://x/2")
        assert here.now().starting == "Two" and not here.now().playing
        here.wait(1, plays=True)
        assert here.now().title == "Two"


class TestTrouble:
    def test_a_stream_that_drops_comes_back(self, here):
        here.play_station(HERE, "Groove Salad", URL)
        here.wait(STEADY_S + 5, plays=True)
        here.wait(STALL_S)
        assert here.now().state == "BUFFERING"
        here.wait(PAUSES[0])
        assert here.player.opened == [URL, URL]
        here.wait(1, plays=True)
        assert here.now().state == "PLAYING" and here.said == []

    def test_one_that_keeps_dropping_is_given_up(self, here):
        here.play_station(HERE, "Groove Salad", URL)
        for _ in range(len(PAUSES) + 1):
            here.wait(2, plays=True)        # Too short to count as going well
            here.wait(STALL_S + max(PAUSES))
        assert here.said == ["Groove Salad dropped out on NUC"]
        assert not here.now().busy and len(here.player.opened) == len(PAUSES) + 1

    def test_a_broken_address_gives_one_message(self, here):
        here.play_station(HERE, "Gone", URL)
        for _ in range(len(PAUSES) + 1):
            here.player.on_broken()
            here.player.on_broken()     # Qt can say it more than once
            here.wait(max(PAUSES))
        assert here.said == ["Gone didn't start on NUC. Try once more."] and not here.now().starting

    def test_a_server_that_says_nothing_is_not_waited_for_forever(self, here):
        here.play_station(HERE, "Silent", URL)
        here.wait((START_S + max(PAUSES) + 1) * (len(PAUSES) + 1))
        assert len(here.said) == 1

    def test_stop_while_it_waits_to_try_again(self, here):
        here.play_station(HERE, "Groove Salad", URL)
        here.player.on_broken()
        here.stop(HERE)
        here.wait(60)
        assert len(here.player.opened) == 1 and here.said == []

    def test_without_an_output_there_is_no_device(self, here):
        here.play_station(HERE, "Groove Salad", URL)
        here.player.outputs = False
        here.player.on_outputs()
        assert here.now() is None
        here.player.outputs = True
        here.player.on_outputs()
        assert here.now() and not here.now().starting

    def test_a_machine_without_sound_libraries(self, qapp, tmp_path, monkeypatch):
        def missing(*_):
            raise ImportError("libpulse.so.0")
        monkeypatch.setattr(speaker, 'Player', missing)
        hub = CastHub(speaker=Speaker(path=str(tmp_path / "speaker.json")))
        hub._speaker.start()
        assert hub.devices() == []


class TestVolume:
    def test_it_is_kept(self, here, tmp_path):
        assert here.now().volume == 50 and here.player.level == 50
        here.change_volume(HERE, 20)
        assert here.now().volume == 70 and here.player.level == 70
        here.close()
        assert json.loads((tmp_path / "speaker.json").read_text()) == {'volume': 70}
        assert Speaker(path=str(tmp_path / "speaker.json")).volume == 70

    @pytest.mark.parametrize('text', ["", "[]", '{"volume": "loud"}', '{"volume": 900}'])
    def test_a_damaged_file(self, qapp, tmp_path, text):
        (tmp_path / "speaker.json").write_text(text)
        assert Speaker(path=str(tmp_path / "speaker.json")).volume in (50, 100)


def test_it_comes_after_the_others(here):
    here._add(SPEAKER)
    here._add(speaker.Device('z', "Zolder", online=True))
    assert [d.name for d in here.devices()] == ["Kitchen", "Zolder", "NUC"]


def test_on_the_page_the_phone_and_the_command_line(here, tmp_path):
    app = make_app(tmp_path)
    app.cast._speaker = here.speaker
    here.speaker.changed.connect(lambda values: app.cast._set(HERE, **values))
    app.cast._set(HERE, online=True)
    name, url = app.bridge.stations()[0]
    app.remote_page.refresh()
    app.remote_page.tiles[name].clicked.emit()
    assert here.player.opened == [url]
    here.wait(1, plays=True)
    assert app.remote_page.title.text() == name and app.remote_page.play.sign == "stop"
    app.control_device(HERE, 'volume', '30')
    assert here.player.level == 30
    app.control_device(HERE, 'stop', '')
    assert not app.remote_page.device.busy
