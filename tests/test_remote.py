"""The Remote page, the TV remote and the code that talks to devices. No real device is touched."""
import threading
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from PyQt6.QtWidgets import QPushButton

from cast import CastHub, Device, _Listener
from config import ConfigManager
from logic import radio
from music import Library
from tvremote import APPS, TvRemote
from ui.board import RemotePage

TV = Device('tv', "Living room", host="10.0.0.2", online=True, volume=30, tv_remote=True)
SPEAKER = Device('sp', "Kitchen", host="10.0.0.3", online=True, volume=50, app="Spotify", state="PLAYING",
                 title="A song", artist="Someone", can_pause=True, can_skip=True)


@pytest.fixture
def hub(qapp):
    """A hub with devices put in by hand, whose commands run at once on a stand-in."""
    hub = CastHub()
    hub._jobs.shutdown()
    hub._jobs = SimpleNamespace(submit=lambda f, *a: f(*a))

    def put(*devices):
        hub._devices = {d.id: d for d in devices}
        hub._casts = {d.id: hub._casts.get(d.id) or MagicMock() for d in devices}
        hub.changed.emit()
    hub.put = put
    return hub


@pytest.fixture
def page(hub, tv):
    page = RemotePage(hub, tv, lambda: radio.stations(), Library(ConfigManager()))
    page._logos.get = page._covers.get = lambda url: None  # Nothing goes online
    page.resize(1280, 656)
    page.show()
    return page


@pytest.fixture
def tv(qapp, tmp_path):
    tv = TvRemote(folder=str(tmp_path))
    yield tv
    if tv._loop:
        tv._loop.call_soon_threadsafe(tv._loop.stop)


class TestStations:
    def test_lines_round_trip(self):
        assert [radio.parse_station(radio.station_line(s)) for s in radio.STATIONS] == radio.STATIONS

    def test_own_list_replaces_the_standard_one_and_bad_lines_are_dropped(self):
        assert radio.stations(["My FM https://x/y.mp3", "no address", "https://x/z"]) == [("My FM", "https://x/y.mp3")]
        assert radio.stations([]) == radio.STATIONS and len(radio.STATIONS) <= radio.MOST
        assert len(radio.stations([f"S{i} https://x/{i}" for i in range(40)])) == radio.MOST

    def test_content_types(self):
        assert radio.content_type("https://x/live.m3u8") == "application/x-mpegURL"
        assert radio.content_type("https://x/stream-aac") == "audio/aac"
        assert radio.content_type("https://x/arrowcr") == "audio/mpeg"


class TestHub:
    def test_only_connected_devices_show_and_they_come_and_go(self, hub, qtbot):
        hub.put(Device('a', "Bedroom"))
        listener = _Listener(hub, 'a')
        assert hub.devices() == []
        with qtbot.waitSignal(hub.changed):
            listener.new_connection_status(SimpleNamespace(status="CONNECTED"))
        assert [d.name for d in hub.devices()] == ["Bedroom"]
        listener.new_connection_status(SimpleNamespace(status="LOST"))
        assert hub.devices() == []

    def test_a_screensaver_counts_as_nothing_playing(self, hub):
        hub.put(SPEAKER)
        _Listener(hub, 'sp').new_cast_status(SimpleNamespace(
            display_name="Backdrop", volume_level=0.449, volume_muted=False, volume_control_type="attenuation"))
        d = hub.devices()[0]
        assert (d.busy, d.playing, d.title, d.volume) == (False, False, "", 45)

    def test_volume_stays_in_range_and_shows_at_once(self, hub):
        hub.put(TV)
        hub.change_volume('tv', -50)
        assert hub.devices()[0].volume == 0
        hub._casts['tv'].set_volume.assert_called_once_with(0.0)

    def test_a_stream_that_cannot_pause_is_stopped(self, hub):
        hub.put(Device('r', "Radio", online=True, app="Player", state="PLAYING"))
        hub.play_pause('r')
        hub._casts['r'].quit_app.assert_called_once()

    def test_the_plain_player_gets_a_readable_name(self, hub):
        hub.put(TV)
        _Listener(hub, 'tv').new_cast_status(SimpleNamespace(
            display_name="Default Media Receiver", volume_level=0.3, volume_muted=False, volume_control_type="master"))
        assert hub.devices()[0].app == "Casting"

    def test_a_failing_device_gives_a_message(self, hub, qtbot):
        hub.put(TV)
        hub._casts['tv'].quit_app.side_effect = OSError()
        with qtbot.waitSignal(hub.failed) as said:
            hub.stop('tv')
        assert said.args == ["Couldn't stop"]

    def test_a_tv_is_known_by_its_ipv4_address(self, hub):
        hub.put(Device('tv', "TV", host="10.0.0.2", online=True))
        zeroconf = MagicMock()
        zeroconf.get_service_info.return_value.parsed_addresses.return_value = ["10.0.0.2", "fe80::1"]
        hub._tv_found(zeroconf, "type", "TV.type", SimpleNamespace(name="Added"))
        assert hub.devices()[0].tv_remote

    def test_tv_remote_is_matched_by_address(self, hub):
        hub._tv_hosts = {'x': "10.0.0.2"}
        hub._add(Device('tv', "TV", host="10.0.0.2", online=True))
        hub._add(Device('sp', "Speaker", host="10.0.0.3", online=True))
        assert {d.id: d.tv_remote for d in hub.devices()} == {'tv': True, 'sp': False}


class TestPage:
    def test_empty_until_something_turns_on(self, page, hub):
        assert page.empty.isVisible() and not page.main.isVisible()
        hub.put(TV)
        assert page.main.isVisible() and page.tv_tab.isVisible()
        hub.put()
        assert page.empty.isVisible()

    def test_follows_what_is_playing_until_someone_picks(self, page, hub):
        hub.put(TV, SPEAKER)
        assert page.device.id == 'sp' and page.title.text() == "A song"
        page.choose('tv')
        hub.changed.emit()
        assert page.device.id == 'tv'
        hub.put(SPEAKER)  # The picked one went off
        assert page.device.id == 'sp'

    def test_buttons_reach_the_chosen_device(self, page, hub):
        hub.put(TV, SPEAKER)
        cast = hub._casts['sp']
        page.play.click()
        cast.media_controller.pause.assert_called_once()
        page.next.click()
        cast.media_controller.queue_next.assert_called_once()
        page.volume.moved.emit(54)
        cast.set_volume.assert_called_once_with(0.54)
        page.choose('tv')
        assert not page.play.isVisible() and not page.next.isVisible()

    def test_a_station_shows_as_starting_until_it_plays(self, page, hub):
        hub.put(TV)
        hub.play_station = MagicMock()
        page.tiles["Radio Paradise"].clicked.emit()
        hub.play_station.assert_called_once_with('tv', *radio.STATIONS[0])
        hub._set('tv', starting="Radio Paradise")
        page.update_data({})  # The regular refresh must not wipe it
        assert page.title.text() == "Radio Paradise" and page.artist.text() == "Starting on Living room…"
        assert page.tiles["Radio Paradise"]._lit and page.play.sign == "stop"
        hub._set('tv', starting="", app="Casting", state="PLAYING", title="Radio Paradise", can_pause=True)
        assert page.artist.text() == "Radio" and page.play.sign == "stop"
        page.play.click()
        hub._casts['tv'].quit_app.assert_called_once()

    def test_dragging_the_volume_sends_the_last_value(self, page, hub, qtbot):
        from PyQt6.QtCore import QPoint, Qt
        hub.put(TV)
        levels = []
        page.volume.moved.connect(levels.append)
        middle = page.volume.height() // 2
        qtbot.mousePress(page.volume, Qt.MouseButton.LeftButton, pos=QPoint(middle, middle))
        qtbot.mouseMove(page.volume, QPoint(page.volume.width() // 2, middle))
        qtbot.mouseRelease(page.volume, Qt.MouseButton.LeftButton, pos=QPoint(page.volume.width() // 2, middle))
        assert levels[-1] == 50 and page.volume.owns_drag

    def test_everything_is_large_enough_to_touch(self, page, hub):
        hub.put(TV, SPEAKER)
        for b in page.findChildren(QPushButton) + list(page.tiles.values()):
            if b.isVisible():
                assert min(b.height(), b.width()) >= 64, b.accessibleName()


class TestStartingRadio:
    """A TV's player that is slow to open; the pauses are cut short."""

    @pytest.fixture(autouse=True)
    def quick(self, monkeypatch):
        import cast
        monkeypatch.setattr(cast, 'LAUNCH_PAUSE_S', 0)
        monkeypatch.setattr(cast, 'START_WAIT_S', 0.4)

    @staticmethod
    def device(hub, opens_at):
        hub.put(TV)
        cast, tries = hub._casts['tv'], []
        cast.app_id = None

        def launch(_app, callback_function):
            tries.append(1)
            callback_function(len(tries) >= opens_at, None)

        def play(url, *_a, **_k):
            cast.media_controller.status = SimpleNamespace(player_state="PLAYING", content_id=url)
        cast.socket_client.receiver_controller.launch_app = launch
        cast.media_controller.play_media.side_effect = play
        return cast, tries

    def test_asks_again_when_the_player_does_not_open(self, hub, qtbot):
        cast, tries = self.device(hub, opens_at=3)
        looked, launch = threading.Event(), cast.socket_client.receiver_controller.launch_app
        cast.socket_client.receiver_controller.launch_app = lambda *a, **k: looked.wait(5) and launch(*a, **k)
        hub.play_station('tv', *radio.STATIONS[0])
        assert hub.devices()[0].starting == "Radio Paradise"
        looked.set()
        qtbot.waitUntil(lambda: not hub.devices()[0].starting)
        assert len(tries) == 3
        args, kwargs = cast.media_controller.play_media.call_args
        assert args == (radio.STATIONS[0][1], "audio/mpeg") and kwargs['title'] == "Radio Paradise"

    def test_says_so_when_it_really_fails(self, hub, qtbot):
        self.device(hub, opens_at=99)
        with qtbot.waitSignal(hub.failed) as said:
            hub.play_station('tv', *radio.STATIONS[0])
        assert said.args == ["Radio Paradise didn't start on Living room. Try once more."]
        assert not hub.devices()[0].starting

    def test_a_stop_ends_a_start_without_a_message(self, hub, qtbot):
        cast, _ = self.device(hub, opens_at=1)
        cast.media_controller.play_media.side_effect = None
        cast.media_controller.status = SimpleNamespace(player_state="IDLE", content_id=None)
        said = []
        hub.failed.connect(said.append)
        hub.play_station('tv', *radio.STATIONS[0])
        hub.stop('tv')
        qtbot.wait(600)
        assert said == [] and not hub.devices()[0].starting


class FakeTv:
    """Stands in for the library's AndroidTVRemote."""

    def __init__(self, paired=False):
        self.paired, self.keys, self.links = paired, [], []

    async def async_generate_cert_if_missing(self): pass

    async def async_connect(self):
        from androidtvremote2 import InvalidAuth
        if not self.paired:
            raise InvalidAuth()

    async def async_start_pairing(self): pass

    async def async_finish_pairing(self, code):
        from androidtvremote2 import InvalidAuth
        if code != "12AB0F":
            raise InvalidAuth()
        self.paired = True

    def keep_reconnecting(self, _lost): pass

    def send_key_command(self, key): self.keys.append(key)

    def send_launch_app_command(self, link): self.links.append(link)


class TestTvRemote:
    def type(self, panel, code):
        for sign in code:
            next(b for b in panel.code_page.findChildren(QPushButton) if b.text() == sign).click()

    def test_pair_with_the_code_then_use_the_keys(self, tv, page, hub, qtbot):
        fake = tv._remotes[TV.host] = FakeTv()
        hub.put(TV)
        page.tv_tab.click()
        panel = page.tv_panel
        qtbot.waitUntil(lambda: panel.stack.currentWidget() is panel.code_page)
        self.type(panel, "000000")
        qtbot.waitUntil(lambda: "wasn't right" in panel.message.text() and panel.again.isVisible())
        panel.again.click()
        qtbot.waitUntil(lambda: panel.stack.currentWidget() is panel.code_page)
        self.type(panel, "12AB0F")
        qtbot.waitUntil(lambda: panel.stack.currentWidget() is panel.keys_page)
        for b in panel.keys_page.findChildren(QPushButton):
            assert b.height() >= 44
            b.click()
        for part in ('up', 'down', 'left', 'right', 'ok'):
            panel.ring.pressed.emit(part)
        for way in ('plus', 'minus'):
            panel.rocker.pressed.emit(way)
        qtbot.waitUntil(lambda: len(fake.keys) == 12 and len(fake.links) == len(APPS))
        from androidtvremote2.remotemessage_pb2 import RemoteKeyCode
        assert all("KEYCODE_" + key in RemoteKeyCode.keys() for key in fake.keys)
        page.music_tab.click()
        assert page.body.currentWidget() is page.music

    def test_ring_parts(self, page):
        from PyQt6.QtCore import QPointF
        ring = page.tv_panel.ring
        s = ring.width()
        assert [ring.part_at(QPointF(x * s, y * s)) for x, y in ((.5, .5), (.5, .1), (.5, .9), (.1, .5), (.9, .5), (0, 0))] \
            == ['ok', 'up', 'down', 'left', 'right', None]

    def test_a_tv_that_does_not_answer(self, tv, page, hub, qtbot):
        fake = tv._remotes[TV.host] = FakeTv()
        fake.async_connect = MagicMock(side_effect=TimeoutError())
        hub.put(TV)
        page.tv_tab.click()
        qtbot.waitUntil(lambda: "doesn't answer" in page.tv_panel.message.text())
        assert page.tv_panel.again.isVisible()

    def test_a_key_connects_first_when_needed(self, tv, qtbot):
        fake = tv._remotes[TV.host] = FakeTv(paired=True)
        tv.press(TV.host, "HOME")
        qtbot.waitUntil(lambda: fake.keys == ["HOME"])
        unpaired = tv._remotes["10.0.0.9"] = FakeTv()
        with qtbot.waitSignal(tv.failed) as said:
            tv.press("10.0.0.9", "HOME")
        assert "Pair the TV" in said.args[1] and unpaired.keys == []
