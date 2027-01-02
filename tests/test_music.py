"""People's own music: the index, walking through it, playing songs one after the other, and the phone. No real folder or sound."""
import json
import os
import struct

import pytest
from PyQt6.QtCore import QBuffer, QIODevice
from PyQt6.QtGui import QColor, QImage
from PyQt6.QtWidgets import QApplication

import covers
import music
import speaker
from cast import CastHub
from config import ConfigManager
from logic.shelves import parse_shelf
from music import Library
from songs import Listing, Row, folded, letter_of, read_name
from speaker import HERE, START_S, Speaker
from tests.app import make_app, put_devices
from tests.test_speaker import Player


def picture() -> bytes:
    image = QImage(900, 900, QImage.Format.Format_RGB32)
    image.fill(QColor("red"))
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(buffer.data())


def song(path, cover=b"", **tags):
    """A file with only tags, as an mp3 has them."""
    frames = b""
    for name, value in tags.items():
        data = b"\x03" + str(value).encode()
        frames += name.encode() + struct.pack(">I", len(data)) + b"\0\0" + data
    if cover:
        data = b"\x00image/png\0\x03\0" + cover
        frames += b"APIC" + struct.pack(">I", len(data)) + b"\0\0" + data
    size = len(frames)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"ID3\x03\0\0" + bytes([size >> 21 & 127, size >> 14 & 127, size >> 7 & 127, size & 127]) + frames + b"\xff\xfb\x90\0" + b"\0" * 500)


@pytest.fixture
def drive(tmp_path):
    root = tmp_path / "drive"
    song(root / "Albums/Moby/Ambient/Moby - Bad Days.mp3", TIT2="Bad Days", TPE1="Moby", TALB="Ambient", TRCK="2/9")
    song(root / "Albums/Moby/Ambient/Moby - Myopia.mp3", TIT2="Myopia", TPE1="Moby", TALB="Ambient", TRCK="1/9", cover=picture())
    song(root / "Albums/Moby/Moby - Loose One.mp3")
    song(root / "Albums/The Beatles/Help!/CD2/03. The Beatles - Yesterday.mp3")
    song(root / "Albums/Hits/12. Beyoncé - Halo.mp3")
    song(root / "Albums/Hits/2. Abba - Waterloo.mp3", TRCK="7")
    song(root / "Albums/Samples/Drums/kick.wav")
    song(root / "Albums/.hidden/x.mp3")
    (root / "Albums/Moby/Ambient/notes.txt").write_text("no song")
    for name in ("One", "Two", "Three"):
        song(root / f"Mine/Me - {name}/Me - {name}.mp3")
    return root


@pytest.fixture
def library(qapp, drive, tmp_path):
    config = ConfigManager()
    config.set_nested('music', 'enabled', value=True)
    config.set_nested('music', 'folders', value=[f"Albums {drive}/Albums", f"Mine {drive}/Mine"])
    config.set_nested('music', 'skip', value=["samples"])
    found = Library(config)
    found.prepare()
    found.update()
    return found


def names(listing):
    return [r.name for r in listing.rows]


class TestNames:
    @pytest.mark.parametrize("path, band, album, disc, track, artist, title", [
        ("Moby/Ambient/Moby - Bad Days.mp3", "Moby", "Ambient", 0, 0, "Moby", "Bad Days"),
        ("Hits/0012. A-Ha - Take On Me.mp3", "Hits", "", 0, 12, "A-Ha", "Take On Me"),
        ("Queen/Jazz/CD2/03 - Queen - Mustapha.flac", "Queen", "Jazz", 2, 3, "Queen", "Mustapha"),
        ("Moby/Play/Moby - 10. Porcelain.mp3", "Moby", "Play", 0, 10, "Moby", "Porcelain"),
        ("Prince/1999/1999.mp3", "Prince", "1999", 0, 0, "", "1999"),
        ("50 Cent - In Da Club.mp3", "", "", 0, 0, "50 Cent", "In Da Club"),
        ("U2/War/U2 - 40.mp3", "U2", "War", 0, 0, "U2", "40"),
    ])
    def test_what_a_path_tells(self, path, band, album, disc, track, artist, title):
        assert read_name("/m/" + path, "/m") == {'band': band, 'album': album, 'disc': disc, 'track': track, 'artist': artist, 'title': title}

    def test_the_way_people_type(self):
        assert folded("Don’t Stop (Beyoncé Mix)") == "dont stop beyonce mix"
        assert (letter_of("The Beatles"), letter_of("Édith Piaf"), letter_of("50 Cent"), letter_of("!!!")) == ("B", "E", "#", "#")

    def test_a_line_in_the_settings(self):
        assert parse_shelf("My albums /mnt/My music/Albums/") == ("My albums", "/mnt/My music/Albums")
        assert not any(map(parse_shelf, ("/mnt/x", "Name", "Name mnt/x", "Name /", "")))


class TestIndex:
    def test_artists_albums_and_songs(self, library):
        assert library.tabs() == [("Artists", ('artists',)), ("Albums", ('albums',)), ("Mine", ('shelf', "Mine"))]
        assert names(library.browse(('artists',))) == ["The Beatles", "Hits", "Moby"]
        assert names(library.browse(('albums',))) == ["Ambient", "Help!"]
        assert names(library.browse(('artist', "Moby"))) == ["Ambient", "Loose One"]
        assert names(library.browse(('album', "Moby", "Ambient"))) == ["Myopia", "Bad Days"]       # By the number in the file
        assert library.browse(('artist', "The Beatles")).place[0] == 'album'       # The only thing there
        assert names(library.browse(('artist', "Hits"))) == ["Waterloo", "Halo"]    # By the number in the name
        assert names(library.browse(('shelf', "Mine"))) == ["One", "Three", "Two"]

    def test_what_is_left_out(self, library):
        assert library.count == 9
        assert not library.browse(('search', "kick")).rows and not library.browse(('search', "notes")).rows

    @pytest.mark.parametrize("place", [(), ('nowhere',), ('album',), ('album', "x"), ('artist', "Nobody"), ('shelf', "x"), ('search', ""), ('search', "%")])
    def test_places_that_are_not_there(self, library, place):
        assert library.browse(place).rows == []

    def test_searching(self, library):
        assert names(library.browse(('search', "beyonce halo"))) == ["Halo"]
        assert names(library.browse(('search', "moby")))[0] == "Moby"
        assert library.match("ambient")[0] == "Ambient by Moby" and len(library.match("moby")[1]) == 3
        assert library.match("bad days")[0] == "Bad Days by Moby"
        assert library.match("nothing like it")[1] == []

    def test_what_plays(self, library):
        first, second = (r.song for r in library.browse(('album', "Moby", "Ambient")).rows)
        assert library.queue(('album', "Moby", "Ambient"), second) == ([first, second], 1)
        assert library.queue(('search', "bad"), second) == ([first, second], 1)      # The album goes on
        assert sorted(library.queue((), shuffle=True)[0]) == sorted(library.all_ids())
        assert library.queue(('search', "x"), 9999) == ([], 0)

    def test_new_and_gone(self, library, drive):
        song(drive / "Albums/Moby/Play/Moby - Porcelain.mp3")
        os.remove(drive / "Albums/Moby/Moby - Loose One.mp3")
        library._wanted = True
        library.update()
        assert names(library.browse(('artist', "Moby"))) == ["Ambient", "Play"]

    def test_a_drive_that_is_off_keeps_the_index(self, library, drive):
        for away in (lambda: os.rename(drive / "Albums", drive / "away"), lambda: os.mkdir(drive / "Albums")):     # Gone, or an empty mount
            away()
            library._wanted = True
            library.update()
            assert library.count == 9 and library.missing == ["Albums"] and "Not there now: Albums" in library.state
        os.rmdir(drive / "Albums")
        os.rename(drive / "away", drive / "Albums")
        library.look()
        library.update()
        assert library.missing == []
        library.close()

    def test_a_folder_that_was_taken_out(self, library, drive):
        library._config.set_nested('music', 'folders', value=[f"Mine {drive}/Mine"])
        library.update()
        assert library.count == 3 and library.tabs() == [("Mine", ('shelf', "Mine"))]

    def test_covers(self, library, monkeypatch):
        first, second = (r.song for r in library.browse(('album', "Moby", "Ambient")).rows)
        path = library.cover(first)
        assert QImage(path).width() == covers.COVER_SIDE
        assert library.cover(second) == path        # One for the album
        loose = library.browse(('artist', "Moby")).rows[-1].song
        assert library.cover(loose) is None and library.cover(9999) is None
        monkeypatch.setattr(covers, 'MOST_COVERS', 1)
        library._covers._make_room()
        assert len(os.listdir(library._covers._folder)) == 1

    def test_only_this_user_can_read_it(self, library):
        assert os.stat(music.INDEX).st_mode & 0o077 == 0

    def test_off_by_default(self, qapp):
        library = Library(ConfigManager())
        library.refresh()
        assert not library.enabled and library._thread is None and library.browse(('artists',)).rows == []


@pytest.fixture
def here(qapp, tmp_path, monkeypatch, library):
    """The speaker with songs, whose side threads run at once."""
    class Now:
        def __init__(self, target, args, **_):
            self.start = lambda: target(*args)
    monkeypatch.setattr(speaker, 'Player', Player)
    monkeypatch.setattr(speaker.threading, 'Thread', Now)
    now = [1000.0]
    s = Speaker(path=str(tmp_path / "speaker.json"), clock=lambda: now[0])
    hub = CastHub(speaker=s)
    hub.play_from(library)
    s.start()
    hub.said = []
    hub.failed.connect(hub.said.append)

    def wait(seconds, plays=True):
        for _ in range(seconds):
            now[0] += 1
            s._player.at += 1000 if plays else 0
            s.look()
    hub.wait, hub.player = wait, s._player
    hub.now = lambda: next(d for d in hub.devices() if d.id == HERE)
    hub.ids = [r.song for r in library.browse(('shelf', "Mine")).rows]
    return hub


class TestPlaying:
    def test_one_after_the_other(self, here):
        here.play_songs(here.ids)
        here.wait(1)
        d = here.now()
        assert (d.state, d.title, d.app, d.song, d.can_pause, d.can_skip) == ("PLAYING", "One", "Music", here.ids[0], True, True)
        here.player.on_ended()
        assert here.now().title == "Three"
        here.next(HERE)
        here.wait(1)
        here.player.on_ended()
        assert not here.now().busy and not here.now().song and here.said == []

    def test_pausing(self, here):
        here.play_songs(here.ids)
        here.wait(2)
        here.play_pause(HERE)
        assert here.now().state == "PAUSED" and here.player.held
        here.wait(600, plays=False)
        assert here.now().state == "PAUSED" and here.said == []
        here.play_pause(HERE)
        assert here.now().state == "PLAYING" and not here.player.held and len(here.player.opened) == 1

    def test_going_back(self, here):
        here.play_songs(here.ids, 1)
        here.wait(6)
        here.previous(HERE)
        assert here.now().title == "Three"      # From the start
        here.previous(HERE)
        assert here.now().title == "One"

    def test_a_song_that_is_not_there_is_passed_over(self, here, drive):
        os.remove(drive / "Mine/Me - One/Me - One.mp3")
        here.play_songs(here.ids)
        assert here.now().title == "Three" and here.said == []

    def test_a_drive_that_went_away(self, here, drive):
        os.rename(drive / "Mine", drive / "gone")
        here.play_songs(here.ids)
        assert not here.now().busy and here.said == ["Your music can't be reached. Is the drive on?"]

    def test_a_drive_that_does_not_answer(self, here, monkeypatch):
        monkeypatch.setattr(here._speaker, '_reach', lambda *_: None)
        here.play_songs(here.ids)
        here.wait(3 * START_S + 3, plays=False)
        assert here.said == ["Your music can't be reached. Is the drive on?"] and here.player.opened == []

    def test_radio_and_songs_take_turns(self, here):
        here.play_songs(here.ids)
        here.play_station(HERE, "FIP", "https://x/fip")
        here.wait(1)
        d = here.now()
        assert (d.title, d.song, d.artist, d.can_pause, d.can_skip) == ("FIP", 0, "", False, False)
        here.play_songs(here.ids)
        assert here.now().song and here.player.opened[-1].endswith("Me - One.mp3")

    def test_play_after_stop_goes_on_with_that_song(self, here):
        here.play_songs(here.ids, 1)
        here.stop(HERE)
        assert not here.now().busy
        here._speaker.resume()
        assert here.now().title == "Three"

    def test_the_cover_comes_along(self, here, library):
        here.play_songs(library.queue(('album', "Moby", "Ambient"))[0])
        assert here.now().image.startswith("file://") and here.now().image.endswith(".jpg")


class TestWindow:
    @pytest.fixture
    def app(self, tmp_path, qapp, library):
        app = make_app(tmp_path)
        app.library.prepare()
        put_devices(app, speaker.Device(HERE, "NUC", kind="speaker", online=True))
        app.asked = []
        app.cast.play_songs = lambda songs, at=0: app.asked.append((songs, at))
        return app

    def test_from_the_shelves(self, app, library):
        page, shelves = app.remote_page, app.remote_page.shelves
        assert not page.own_tab.isHidden()
        page.show_own_music(True)
        assert page.sources.currentWidget() is shelves
        moby = names(shelves.listing).index("Moby")
        shelves.list.chosen.emit(moby)
        shelves.list.chosen.emit(0)
        assert names(shelves.listing) == ["Myopia", "Bad Days"]
        shelves.list.chosen.emit(1)
        assert app.asked == [library.queue(('album', "Moby", "Ambient"), shelves.listing.rows[1].song)]
        shelves.go_back()
        shelves.go_back()
        assert shelves.listing.place == ('artists',) and shelves.back.isHidden()

    def test_searching_on_the_screen(self, app):
        shelves = app.remote_page.shelves
        shelves.start_search()
        shelves.words.setText("halo")
        shelves._search()
        assert names(shelves.listing) == ["Halo"]
        shelves.go_back()
        assert shelves.words.isHidden()

    def test_letters_for_a_long_list(self, app):
        shelves = app.remote_page.shelves
        rows = [Row(f"{chr(65 + i // 10)} {i}") for i in range(100)]
        shelves._show(Listing(('artists',), "Artists", "", rows))
        assert not shelves.letters.isHidden()
        app.open_page(app.book.number('remote'))
        app.remote_page.show_own_music(True)
        QApplication.processEvents()
        shelves._to_letter("C")
        assert shelves.scroll.verticalScrollBar().value() == 20 * shelves.list.H

    def test_without_it_the_page_is_as_before(self, app):
        app.commands.run(['set', 'music.enabled', 'off'])
        assert app.remote_page.own_tab.isHidden() and app.remote_page.sources.currentWidget() is app.remote_page.radio
        answer = app.commands.run(['music', 'play', 'moby'])
        assert not answer['ok'] and "is off" in answer['text']

    def test_commands(self, app):
        run = app.commands.run
        assert "9 songs" in run(['music'])['text']
        assert run(['music', 'play', 'bad', 'days'])['text'] == "Playing Bad Days by Moby"
        assert run(['music', 'shuffle'])['ok'] and len(app.asked[-1][0]) == 9
        assert "Halo (Beyoncé, " not in run(['music', 'find', 'halo'])['text'] and "Halo" in run(['music', 'find', 'halo'])['text']
        assert not run(['music', 'play', 'xyzzy'])['ok']

    def test_an_agent_needs_a_yes_for_folders(self, app):
        assert app.commands.needs_yes(['set', 'music.folders', "All /etc"])
        assert not app.commands.needs_yes(['music', 'play', 'moby'])
        assert "a path that starts with /" in app.commands.run(['set', 'music.folders', "nothing"])['text']

    def test_the_sheet(self, app, drive):
        from ui.dialogs import FolderDialog, MusicDialog
        kept = []
        dialog = MusicDialog(app.library, app.config, lambda *a: (kept.append(a), app.config.set_nested('music', a[0], value=a[1])), lambda: str(drive), app)
        dialog._add()
        assert kept[-1] == ('folders', [f"Albums {drive}/Albums", f"Mine {drive}/Mine", f"drive {drive}"])
        dialog._add()
        assert len(kept) == 1       # Not twice

        def at_once(work, then, failed):
            try:
                then(work())
            except OSError as e:
                failed(e)
        chooser = FolderDialog(at_once, app)
        assert not chooser.use.isEnabled()
        chooser.open_folder(str(drive))
        assert [r.name for r in chooser.list.rows] == ["Albums", "Mine"]
        chooser.list.chosen.emit(1)
        chooser._use()
        assert chooser.path == f"{drive}/Mine"


class TestPhone:
    @pytest.fixture
    def ask(self, qapp, tmp_path, library):
        from api_server import PhoneApp, RemoteBridge
        from pairing import PairingManager
        from tests.test_pairing import call
        bridge = RemoteBridge()
        bridge.pairing = PairingManager(str(tmp_path / "devices.json"))
        cookie = bridge.pairing.confirm(*bridge.pairing.start('Phone'))
        bridge.library = library
        app, asked = PhoneApp(bridge).app, []
        bridge.sig_music.connect(lambda *a: asked.append(a))

        def ask(method, path, body=None, paired=True):
            status, headers, got = call(app, method, path, body, cookie=cookie if paired else None)
            return status, got
        ask.asked, ask.library = asked, library
        return ask

    def test_walking_and_playing(self, ask):
        from urllib.parse import quote
        status, body = ask("GET", "/api/music?place=" + quote(json.dumps(['artist', "Moby"])))
        got = json.loads(body)
        assert status == 200 and got['total'] == 2 and got['rows'][0]['go'] == ['album', "Moby", "Ambient"]
        number = got['rows'][1]['song']
        assert ask("POST", "/api/music/play", {'place': ['artist', "Moby"], 'song': number})[0] == 200
        assert ask.asked == [(('artist', "Moby"), number, False)]

    @pytest.mark.parametrize("place", ["nonsense", "{}", "[1]", '["a","b","c","d"]'])
    def test_places_that_are_not_right(self, ask, place):
        from urllib.parse import quote
        assert ask("GET", "/api/music?place=" + quote(place))[0] == 422

    def test_covers(self, ask):
        first = ask.library.browse(('album', "Moby", "Ambient")).rows[0].song
        status, body = ask("GET", f"/api/music/cover/{first}")
        assert status == 200 and body[:2] == b"\xff\xd8"
        assert ask("GET", "/api/music/cover/9999")[0] == 404

    def test_not_without_pairing_or_when_off(self, ask):
        assert ask("GET", "/api/music?place=[]", paired=False)[0] == 401
        ask.library._config.set_nested('music', 'enabled', value=False)
        assert ask("GET", "/api/music?place=[]")[0] == 404 and ask("GET", "/api/music/cover/1")[0] == 404
