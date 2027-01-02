"""Somebody's own background and colours: reading the file, what follows from a few colours, and where it all shows."""
import json
import os
import re
import subprocess
import sys

import pytest
from PyQt6.QtCore import QSize
from PyQt6.QtGui import QColor, QImage

import look

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture
def home(tmp_path):
    """A folder of its own, and a way to put look.json in it."""
    def put(**what):
        (tmp_path / 'look.json').write_text(json.dumps(what))
        return look.read(str(tmp_path / 'look.json'))
    put.folder = tmp_path
    return put


def picture(path, color="#203040"):
    """A small picture of one colour."""
    image = QImage(64, 36, QImage.Format.Format_RGB32)
    image.fill(QColor(color))
    assert image.save(str(path))


class TestReading:
    """What stands in the file counts, and a mistake in it never costs more than itself."""

    def test_without_a_file_everything_is_as_it_was(self, tmp_path):
        found = look.read(str(tmp_path / 'look.json'))
        assert found.usual and not found.wrong and not found.background
        assert all(found.of(color) == color for colors in look.FAMILY.values() for color in colors)

    def test_a_colour_counts(self, home):
        found = home(colors={'accent': "#FFB000"})
        assert found.of("#3bff9e") == "#ffb000" and not found.usual and not found.wrong

    def test_short_colours_too(self, home):
        assert home(colors={'accent': "#fb0"}).of("#3bff9e") == "#ffbb00"

    def test_the_glass_takes_the_hue_of_the_accent(self, home):
        glass = QColor(home(colors={'accent': "#ffb000"}).of("#122f25"))
        assert abs(glass.hslHue() - 41) < 12 and glass.lightness() == pytest.approx(QColor("#122f25").lightness(), abs=3)

    def test_violet_and_warnings_stay_what_they_are(self, home):
        found = home(colors={'accent': "#ffb000"})
        assert [found.of(c) for c in ("#7a5cff", "#ffbd2e", "#ff5f56", "#edf3f6")] == ["#7a5cff", "#ffbd2e", "#ff5f56", "#edf3f6"]

    def test_what_someone_chose_goes_before_what_follows(self, home):
        found = home(colors={'accent': "#ffb000", 'glass': "#101c30"})
        assert found.of("#122f25") == "#101c30" and QColor(found.of("#06120e")).hslHue() == pytest.approx(QColor("#101c30").hslHue(), abs=12)

    @pytest.mark.parametrize('colors, about', [
        ({'accent': "orange"}, "accent"), ({'accent': 7}, "accent"), ({'acent': "#ffb000"}, "acent"),
        ({'glass': "#dddddd"}, "glass"), ({'ground': "#ffffff"}, "ground"), ({'text': "#333333"}, "text"), ({'accent': "#102010"}, "accent")])
    def test_a_colour_that_cant_be_used_is_named_and_left_out(self, home, colors, about):
        found = home(colors={**colors, 'second': "#4488ff"})
        assert len(found.wrong) == 1 and about in found.wrong[0]
        assert found.of("#3bff9e") == "#3bff9e" and found.of("#7a5cff") == "#4488ff"

    @pytest.mark.parametrize('text', ["", "{", "[]", "7", '{"colors": []}', '{"colors": null, "background": 3}', '{"dim": "much"}', '{"dim": true}', '{"dim": 1e999}'])
    def test_a_broken_file_gives_the_usual_look_and_says_so(self, tmp_path, text):
        (tmp_path / 'look.json').write_text(text)
        found = look.read(str(tmp_path / 'look.json'))
        assert found.wrong and found.of("#3bff9e") == "#3bff9e" and not found.background and found.dim == 0

    def test_a_file_that_isnt_text(self, tmp_path):
        (tmp_path / 'look.json').write_bytes(b"\xff\xfe\x00\x80")
        assert look.read(str(tmp_path / 'look.json')).wrong

    @pytest.mark.parametrize('accent', ["#ffb000", "#ff3b6b", "#3b9eff", "#ffffff", "#c0c0c0", "#b36bff"])
    def test_small_text_stays_readable_whatever_is_chosen(self, home, accent):
        found = home(colors={'accent': accent, 'glass': "#20242f"})
        assert not found.wrong
        for small in ("#c7d0db", "#9aa8b0", "#849a90", "#b3a1ff", "#ff8a80"):
            assert look.contrast(found.of(small), found.of("#122f25")) >= 4, (accent, small)
        assert look.contrast(found.ink, found.of("#3bff9e")) >= 4.5


class TestPicture:
    """A picture comes out of the dashboard's own folder."""

    def test_it_is_found(self, home):
        picture(home.folder / 'hills.png')
        found = home(background="hills.png")
        assert found.background == str(home.folder / 'hills.png') and not found.wrong and not found.usual

    @pytest.mark.parametrize('name', ["gone.png", "../hills.png", "/etc/hostname", "notes.txt", ".", ""])
    def test_what_isnt_a_picture_there_is_named(self, home, name):
        (home.folder / 'notes.txt').write_text("no picture")
        found = home(background=name)
        assert not found.background and len(found.wrong) == 1

    def test_a_bright_one_is_darkened_until_text_can_be_read(self, home):
        from ui.board.backdrop import artwork
        for color in ("#ffffff", "#c8d8f0", "#808080"):
            picture(home.folder / 'bright.png', color)
            shown = artwork(home(background="bright.png"), QSize(1280, 720))
            assert shown.size() == QSize(1280, 720)
            assert look.contrast(shown.pixelColor(300, 300).name(), "#edf3f6") >= 6.5

    def test_a_dark_one_is_left_alone(self, home):
        from ui.board.backdrop import artwork
        picture(home.folder / 'dark.png', "#101820")
        assert artwork(home(background="dark.png"), QSize(1280, 720)).pixelColor(300, 300).name() == "#101820"

    def test_it_can_be_darker(self, home):
        from ui.board.backdrop import artwork
        picture(home.folder / 'dark.png', "#101820")
        assert artwork(home(background="dark.png", dim=0.9), QSize(1280, 720)).pixelColor(300, 300).lightness() < 16

    def test_one_that_cant_be_read_gives_the_usual_picture(self, home, monkeypatch):
        from ui.board import backdrop
        from ui.board.backdrop import artwork
        monkeypatch.setattr(backdrop, 'UNREADABLE', [])       # A window made after this would tell about it
        (home.folder / 'cut.jpg').write_bytes(b"\xff\xd8\xff\xe0 and no more")
        usual = artwork(look.Look(), QSize(1280, 720))
        assert artwork(home(background="cut.jpg"), QSize(1280, 720)) == usual
        assert len(backdrop.UNREADABLE) == 1

    def test_our_own_picture_takes_the_accent(self, home):
        from ui.board.backdrop import artwork
        shown = artwork(home(colors={'accent': "#ff3b3b"}), QSize(1280, 720)).scaled(1, 1)
        assert shown.pixelColor(0, 0).red() > shown.pixelColor(0, 0).green()


class TestEverywhere:
    """The screen, the phone and the command line."""

    def run(self, home, code):
        """Something on a fresh start, as the colours are read then."""
        env = {**os.environ, 'NUCDASH_HOME': str(home.folder), 'PYTHONPATH': os.path.join(ROOT, 'src'), 'QT_QPA_PLATFORM': 'offscreen'}
        return subprocess.run([sys.executable, '-c', code], env=env, capture_output=True, text=True, timeout=60, check=True).stdout.split()

    def test_every_part_of_the_screen_gets_the_colours(self, home):
        home(colors={'accent': "#ffb000", 'text': "#fff4e0"})
        code = ("import theme, styles\nfrom ui.board import draw\nsheet = styles.board_theme()\n"
                "print(theme.MINT, draw.TONES['live'], theme.SECONDARY.replace(' ', ''), '#3bff9e' in sheet, '59, 255, 158' in sheet, '#ffb000' in sheet)")
        assert self.run(home, code) == ["#ffb000", "#ffb000", "rgba(255,244,224,0.78)", "False", "False", "True"]

    def test_no_colour_of_ours_stands_outside_the_list(self):
        """One that is written out somewhere else wouldn't change along."""
        known = {c for colors in look.FAMILY.values() for c in colors}
        marks = known | {", ".join(str(v) for v in look.rgb(c)) for c in known}
        allowed = {'look.py', 'backdrop.py', 'calendars.py', 'radio.py'}       # Calendars keep their colours, stations those of their logos
        for folder, _, files in os.walk(os.path.join(ROOT, 'src')):
            for name in files:
                if name.endswith('.py') and name not in allowed | {'theme.py'}:
                    with open(os.path.join(folder, name)) as f:
                        text = f.read()
                    assert not [m for m in marks if m in text], name

    def test_the_phone_knows_every_colour_in_its_page(self):
        with open(os.path.join(ROOT, 'src', 'ui', 'templates', 'mobile.html')) as f:
            page = f.read()
        style = page[:page.index("</style>")]
        known = {c for colors in look.FAMILY.values() for c in colors} | {"#000000", "#ffffff"}
        assert set(re.findall(r"#[0-9a-f]{6}\b", style)) <= known
        shades = {look.hexed(*map(int, found)) for found in re.findall(r"rgba\((\d+), (\d+), (\d+)", style)}
        assert shades <= known

    def test_the_phone_gets_them(self, home):
        page = "<style>a { color: #3bff9e; fill: rgba(59, 255, 158, 0.4); b: url(/assets/img/black-signal.jpg) }</style> #3bff9e"
        assert look.Look().page(page) == page
        picture(home.folder / 'hills.png')
        done = home(colors={'accent': "#ffb000"}, background="hills.png").page(page)
        assert "color: #ffb000" in done and "rgba(255, 176, 0, 0.4)" in done and done.endswith("</style> #3bff9e")
        assert "url(/api/background?" in done and "black-signal" not in done

    def test_the_command_line(self, home):
        def nucdash(*words):
            env = {**os.environ, 'NUCDASH_HOME': str(home.folder)}
            return subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'nucdash'), 'look', *words], env=env, capture_output=True, text=True, timeout=60)
        assert "nucdash look new" in nucdash().stdout
        assert nucdash('new').returncode == 0
        made = json.loads((home.folder / 'look.json').read_text())
        assert made['colors']['accent'] == "#3bff9e" and look.read(str(home.folder / 'look.json')).usual
        again = nucdash('new')
        assert again.returncode == 1 and "already" in again.stdout + again.stderr
        home(colors={'accent': "orange"})
        shown = nucdash()
        assert shown.returncode == 1 and "accent" in shown.stdout
        assert nucdash('now').returncode == 1

    def test_only_a_paired_phone_gets_the_background(self, tmp_path):
        """It may be a photo of their own."""
        from api_server import PhoneApp
        from bridge import RemoteBridge
        from pairing import PairingManager
        from tests.test_pairing import call
        bridge = RemoteBridge()
        bridge.pairing = PairingManager(str(tmp_path / 'devices.json'))
        app = PhoneApp(bridge).app
        assert call(app, 'GET', '/api/background')[0] == 401
        cookie = bridge.pairing.confirm(*bridge.pairing.start("Phone"))
        status, _, body = call(app, 'GET', '/api/background', cookie=cookie)
        assert status == 200 and body.startswith(b"\xff\xd8\xff")

    def test_the_signs_of_the_weather_too(self, home):
        home(colors={'accent': "#ffb000"})
        code = ("from PyQt6.QtWidgets import QApplication\napp = QApplication([])\nfrom PyQt6.QtGui import QColor\nfrom ui.board.kit import WeatherIcon\n"
                "sign = WeatherIcon(120)\nsign.set_icon('rain')\nimage = sign.grab().toImage()\n"
                "print({image.pixelColor(x, y).name() for x in range(120) for y in range(120)} & {'#3bff9e', '#ffb000'})")
        assert self.run(home, code) == ["{'#ffb000'}"]

    def test_the_dashboard_says_what_is_wrong(self, tmp_path, monkeypatch):
        import main
        from tests.app import make_app
        monkeypatch.setattr(main, 'LOOK', look.Look(wrong=("accent has to be a colour like #3bff9e.", "And more.")))
        said = []
        monkeypatch.setattr(main.DashboardApp, 'tell', lambda _self, message, alarm=False: said.append(message))
        make_app(tmp_path)
        assert said == ["Look: accent has to be a colour like #3bff9e. More with “nucdash look”."]

    def test_a_backup_brings_it_along_and_names_the_picture(self, tmp_path):
        from backup import make, read
        (tmp_path / 'home').mkdir()
        picture(tmp_path / 'home' / 'hills.png')
        (tmp_path / 'home' / 'config.json').write_text("{}")
        (tmp_path / 'home' / 'look.json').write_text(json.dumps({'background': "hills.png", 'colors': {'accent': "#ffb000", 'evil': "x"}, 'more': 1}))
        path, left_out = make(str(tmp_path / 'out'), "1.0", None, str(tmp_path / 'home'))
        assert json.loads(read(path).contents['look.json']) == {'colors': {'accent': "#ffb000"}, 'background': "hills.png"}
        assert "the picture behind the pages" in left_out

    def test_after_a_backup_with_other_colours_it_starts_over(self, monkeypatch):
        import main
        begun = []
        monkeypatch.setattr(main, 'options', lambda: None)
        monkeypatch.setattr(main, 'start_logging', lambda: None)
        monkeypatch.setattr(main, 'bring_back', lambda: True)
        monkeypatch.setattr(main.look, 'read', lambda: look.Look({'accent': "#ffb000"}))
        monkeypatch.setattr(main.sys, 'excepthook', sys.excepthook)
        monkeypatch.setattr(main.threading, 'excepthook', main.threading.excepthook)
        monkeypatch.setattr(main, 'start_over', lambda: begun.append(1) or (_ for _ in ()).throw(SystemExit))
        with pytest.raises(SystemExit):
            main.main()
        assert begun == [1]


class TestFading:
    """From one story's photo to the next."""

    def test_each_photo_is_made_ready_once(self, qtbot, monkeypatch):
        from PyQt6.QtGui import QPixmap

        from ui.board import backdrop
        made, real = [], backdrop.QLinearGradient
        monkeypatch.setattr(backdrop, 'QLinearGradient', lambda *args: made.append(1) or real(*args))
        behind = backdrop.Backdrop()
        qtbot.addWidget(behind)
        behind.resize(1280, 720)
        behind.show()
        photos = []
        for color in ("#aa0000", "#00aa00"):
            photo = QPixmap(1280, 800)
            photo.fill(QColor(color))
            photos.append(photo)
            behind.set_photo(photo)
            for part in (0.2, 0.5, 0.8, 1.0):
                behind._set_mix(part)
                behind.grab()
        assert len(made) == 2
        shown = behind.grab().toImage().pixelColor(600, 200)
        assert shown.green() > 90 > shown.red()
        behind.set_photo(None)
        behind._set_mix(1.0)
        assert behind.grab().toImage().pixelColor(600, 200).lightness() < 60

    def test_only_what_was_shown_lately_stays_unpacked(self, qtbot, monkeypatch):
        """Thirty photos that fill the screen took 130 MB."""
        from unittest.mock import MagicMock

        from PyQt6.QtCore import QBuffer, QByteArray

        from ui.board.news import Pictures
        image = QImage(1280, 800, QImage.Format.Format_RGB32)
        image.fill(QColor("#aa0000"))
        held = QBuffer()
        held.open(QBuffer.OpenModeFlag.WriteOnly)
        image.save(held, "JPEG")
        pictures = Pictures(lambda: None)
        for i in range(40):
            pictures._done(f"https://news.example/{i}", MagicMock(readAll=lambda: QByteArray(held.data())))
        assert len(pictures._have) == Pictures.LIMIT
        assert sum(p.width() * p.height() * 4 for p in pictures._open.values()) <= Pictures.OPEN_BYTES
        first = pictures.get("https://news.example/10")          # Unpacked again
        assert first.width() == 1280 and pictures.get("https://news.example/10") is first
        for i in range(11, 14):
            pictures.get(f"https://news.example/{i}")
        assert pictures.get("https://news.example/10") is first         # The story on screen and the next three fit


class TestOddFiles:
    """What a review found: files and pictures nobody expects."""

    def test_a_pipe_or_an_endless_file_doesnt_hold_up_the_start(self, tmp_path):
        os.mkfifo(tmp_path / 'look.json')
        assert look.read(str(tmp_path / 'look.json')).wrong
        (tmp_path / 'zero.json').symlink_to('/dev/zero')
        assert look.read(str(tmp_path / 'zero.json')).wrong
        (tmp_path / 'long.json').write_text(" " * 100_000 + "{}")
        assert look.read(str(tmp_path / 'long.json')).wrong

    def test_a_link_isnt_followed(self, home):
        picture(home.folder / 'real.png')
        (home.folder / 'link.png').symlink_to(home.folder / 'real.png')
        found = home(background="link.png")
        assert not found.background and "link" in found.wrong[0]

    def test_a_name_that_cant_be_printed(self, tmp_path):
        (tmp_path / 'look.json').write_text('{"background": "\\ud800x", "\\ud800": 1}')
        for line in look.read(str(tmp_path / 'look.json')).wrong:
            line.encode()

    def test_a_strip_takes_no_gigabytes(self, home, monkeypatch):
        from ui.board import backdrop
        image = QImage(2, 3000, QImage.Format.Format_RGB32)
        image.fill(QColor("#203040"))
        image.save(str(home.folder / 'strip.png'))
        largest, real = [0], QImage.scaled

        def scaled(self, *args):
            done = real(self, *args)
            largest[0] = max(largest[0], done.sizeInBytes())
            return done
        monkeypatch.setattr(QImage, 'scaled', scaled)
        image = QImage(2, 100, QImage.Format.Format_RGB32)
        image.fill(QColor("#203040"))
        image.save(str(home.folder / 'short.png'))
        assert backdrop.artwork(home(background="short.png"), QSize(1280, 720)).pixelColor(600, 300).name() == "#203040"
        assert largest[0] <= 1280 * 720 * 4

    def test_a_name_for_sharp_screens_still_fills_it(self, home):
        from ui.board.backdrop import artwork
        picture(home.folder / 'hills@2x.png')
        assert artwork(home(background="hills@2x.png"), QSize(1280, 720)).pixelColor(1270, 710).name() == "#203040"

    def test_lamps_in_the_dark_are_darkened_and_stars_are_not(self, home):
        from PyQt6.QtGui import QPainter

        from ui.board.backdrop import artwork
        for size, dark in ((30, True), (3, False)):
            image = QImage(1280, 720, QImage.Format.Format_RGB32)
            image.fill(QColor("#080808"))
            p = QPainter(image)
            for x in range(80, 1280, 160):
                for y in range(80, 720, 160):
                    p.fillRect(x, y, size, size, QColor("#ffffff"))
            p.end()
            image.save(str(home.folder / 'lamps.png'))
            shown = artwork(home(background="lamps.png"), QSize(1280, 720)).pixelColor(81, 81).name()
            assert (look.contrast(shown, "#edf3f6") > 6) is dark, size

    @pytest.mark.parametrize('fault', ["#ffffff", "#ffd0d0", "#ff3030"])
    def test_words_on_an_alert_can_be_read(self, home, fault):
        found = home(colors={'fault': fault})
        assert all(look.contrast(found.of("#edf3f6"), found.of(glass)) >= 9 for glass in ("#2a1a18", "#0d1512"))

    def test_a_colour_that_sinks_in_the_glass_is_named(self, home):
        found = home(colors={'glass': "#3a3a3a", 'accent': "#e03030"})
        assert "accent" in found.wrong[0] and found.of("#3bff9e") == "#3bff9e" and found.of("#122f25") == "#3a3a3a"

    def test_a_new_file_with_only_another_accent(self, home):
        assert home(colors={**look.BASE, 'accent': "#ffb000"}).of("#122f25") == home(colors={'accent': "#ffb000"}).of("#122f25")

    def test_a_phone_isnt_sent_for_a_picture_that_changed_since_the_start(self, home):
        picture(home.folder / 'hills.png')
        found = home(background="hills.png")
        before = found.mark
        picture(home.folder / 'hills.png', "#ff0000")
        os.utime(home.folder / 'hills.png', (1, 1))
        assert found.mark == before and look.read(str(home.folder / 'look.json')).mark != before

    def test_a_backup_goes_on_without_a_look_it_cant_read(self, tmp_path):
        from backup import make
        (tmp_path / 'home').mkdir()
        (tmp_path / 'home' / 'config.json').write_text("{}")
        (tmp_path / 'home' / 'look.json').write_text("[" * 60_000)
        assert "colours, as they can't be read" in make(str(tmp_path / 'out'), "1.0", None, str(tmp_path / 'home'))[1]

    def test_four_tall_photos_stay_unpacked(self, qtbot):
        """Each pushed out the one that was needed next, so the photo faded onto itself."""
        from PyQt6.QtGui import QPixmap

        from ui.board.news import Pictures
        pictures = Pictures(lambda: None)
        for i in range(4):
            pictures._have[str(i)] = b""
            pictures._keep_open(str(i), QPixmap(1200, 1800))
        first = [pictures.get(str(i)) for i in range(4)]
        assert [pictures.get(str(i)) for i in range(4)] == first


class TestLessWork:
    """What cost time over and over without anything to see."""

    def test_the_dark_screen_isnt_drawn_again_for_a_figure(self, qtbot):
        from PyQt6.QtWidgets import QWidget

        from ui.board.night import NightNews, NightScreen
        parent = QWidget()
        qtbot.addWidget(parent)
        parent.resize(1280, 720)
        screen, drawn = NightScreen(parent), []
        screen.update = lambda: drawn.append(1)
        screen.show_news(NightNews("All is well", figures=(("3%", None, "Processor"),)))
        assert len(drawn) == 1
        screen.show_news(NightNews("All is well", figures=(("4%", None, "Processor"),)))
        assert len(drawn) == 1 and screen.news.figures[0][0] == "4%"        # It comes along with the next minute
        screen.show_news(NightNews("All is well", figures=(("97%", 'fault', "Processor"),)))
        assert len(drawn) == 2
        screen.show_news(NightNews("Something stopped", 'fault', figures=(("97%", 'fault', "Processor"),)))
        assert len(drawn) == 3
        screen._minute = "before"
        screen._look()
        assert len(drawn) == 4

    def test_a_small_photo_is_scaled_once(self, qtbot, monkeypatch):
        from PyQt6.QtGui import QPixmap

        from ui.board.news import NextStory
        tile, made, real = NextStory(), [], QPixmap.scaled
        qtbot.addWidget(tile)
        tile.resize(380, 96)
        monkeypatch.setattr(QPixmap, 'scaled', lambda self, *args: made.append(1) or real(self, *args))
        photo = QPixmap(1280, 800)
        photo.fill(QColor("#aa0000"))
        tile.show_story("A headline", photo)
        for _ in range(5):
            shown = tile.grab().toImage()
        assert len(made) == 1 and shown.pixelColor(60, 50).name() == "#aa0000" == shown.pixelColor(2, 94).name()
        other = QPixmap(500, 1200)
        other.fill(QColor("#00aa00"))
        tile.show_story("A headline", other)
        assert tile.grab().toImage().pixelColor(60, 50).name() == "#00aa00" and len(made) == 2

    def test_a_feed_that_didnt_change_isnt_read_again(self, monkeypatch):
        import feedparser

        from logic import news
        read, real = [], feedparser.parse
        monkeypatch.setattr(feedparser, 'parse', lambda content: read.append(1) or real(content))
        monkeypatch.setattr(news, '_feeds', {})
        page = ("<rss version='2.0'><channel><title>T</title><lastBuildDate>{}</lastBuildDate><item><title>{}</title><link>https://x.example/1</link>"
                "<pubDate>Fri, 01 Jan 2027 10:00:00 GMT</pubDate></item></channel></rss>")
        answer = type('Answer', (), {'raise_for_status': lambda self: None})()
        monkeypatch.setattr(news.requests, 'get', lambda *_, **__: answer)
        feed = ('world', "X", "https://x.example/rss")
        answer.content = page.format("10:00", "One").encode()
        first = news.read_feed(feed)
        first[0]['title'] = "Changed by someone"
        answer.content = page.format("10:10", "One").encode()
        assert news.read_feed(feed)[0]['title'] == "One" and len(read) == 1
        answer.content = page.format("10:20", "Two").encode()
        assert news.read_feed(feed)[0]['title'] == "Two" and len(read) == 2
        assert news.read_feed(('tech', "Y", feed[2]))[0]['topic'] == 'tech'         # The same address under another name

    def test_the_bar_works_out_its_names_once(self, qtbot, monkeypatch):
        from ui.board.nav import BACK, NavRail
        rail = NavRail(["Home", "Media", "System", "Logs"])
        qtbot.addWidget(rail)
        rail.resize(1280, 64)
        rail.set_groups([("Server", [2, 3])])
        asked, real = [], NavRail._members
        monkeypatch.setattr(NavRail, '_members', lambda self, item: asked.append(1) or real(self, item))
        for _ in range(5):
            rail.grab()
        assert len(asked) <= 4
        rail.set_current(2)
        assert rail.items == [BACK, 2, 3]
        rail.set_current(0)
        rail.set_order([0, 3, 2, 1])
        assert len(rail.items) == 3 and rail.items[2] == 1
        rail.set_current(3, by_itself=True)
        assert BACK not in rail.items

    def test_a_fade_is_drawn_no_more_often_than_it_shows(self, qtbot):
        from ui.board.backdrop import Backdrop
        behind, drawn = Backdrop(), []
        qtbot.addWidget(behind)
        behind.update = lambda: drawn.append(behind._mix)
        for i in range(101):
            behind._set_mix(i / 100)
        assert len(drawn) <= 21 and drawn[-1] == 1

    def test_a_calendar_that_didnt_change_isnt_read_again(self, monkeypatch):
        """Writing out all repeats takes seconds. Google puts the time of asking with every event."""
        from types import SimpleNamespace

        import calendars
        now = [calendars.datetime(2027, 1, 4, 12).timestamp()]
        page = ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:1\r\nDTSTAMP:{}\r\nDTSTART:20270105T100000\r\n"
                "DTEND:20270105T110000\r\nSUMMARY:{}\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")
        sent, read, real = [page.format("20270104T110000Z", "Dentist")], [], calendars.read_calendar
        monkeypatch.setattr(calendars, 'read_calendar', lambda *args: read.append(1) or real(*args))
        book = SimpleNamespace(links=lambda: {'a': "https://x.example"}, all=lambda: [{'id': 'a', 'name': "A"}])
        monitor = calendars.CalendarMonitor(book, fetch=lambda _url: sent[0].encode(), clock=lambda: now[0])

        def again(text, later=calendars.EVERY + 1):
            sent[0], now[0] = text, now[0] + later
            monitor.refresh()
            return [e['title'] for e in monitor.snapshot()['events']]
        assert again(sent[0]) == ["Dentist"] and len(read) == 1
        assert again(page.format("20270104T113000Z", "Dentist")) == ["Dentist"] and len(read) == 1
        assert monitor.snapshot()['calendars'][0]['at'] == now[0]           # It was asked, and is up to date
        assert again(page.format("20270104T114000Z", "Doctor")) == ["Doctor"] and len(read) == 2
        assert again(sent[0], 86400) == ["Doctor"] and len(read) == 3        # Another day shows other weeks
        sent[0] = "not a calendar"
        assert again("not a calendar") == ["Doctor"] and monitor.snapshot()['calendars'][0]['why']

    def test_every_open_file_is_only_gone_through_for_new_ports(self, tmp_path, monkeypatch):
        """Which program listens takes a look at every file every program has open; the rest stands in four short lists."""
        from types import SimpleNamespace

        from logic import network
        head, asked = "  sl  local_address rem_address   st ...\n", []
        line = "   0: {} {} {} 00000000:00000000 00:00000000 00000000  1000        0 {} 1 0000000000000000\n"
        listening = line.format("00000000:0016", "00000000:0000", "0A", 11)
        again = line.format("00000000:0016", "00000000:0000", "0A", 21)       # A program with a worker per core opens its port for each
        talking = line.format("0A01A8C0:0016", "0B01A8C0:C000", "01", 12)
        mapped = line.format("0000000000000000FFFF00000A01A8C0:01BB", "0000000000000000FFFF00000C01A8C0:C001", "01", 13)
        for name, text in {'tcp': listening + again + talking, 'tcp6': mapped, 'udp': line.format("00000000:0035", "00000000:0000", "07", 14), 'udp6': ""}.items():
            (tmp_path / name).write_text(head + text)
        monkeypatch.setattr(network, 'SOCKETS', str(tmp_path))
        monkeypatch.setattr(network.psutil, 'net_connections', lambda kind: asked.append(1) or [
            SimpleNamespace(status='LISTEN', laddr=SimpleNamespace(ip="0.0.0.0", port=22), raddr=(), pid=None)])
        monitor = network.NetworkMonitor()
        ports, stats = monitor.get_connections()
        assert [p['port'] for p in ports] == [22] and len(asked) == 1
        assert (stats['ESTABLISHED'], stats['LISTEN'], stats['NONE'], stats['total']) == (2, 1, 1, 4)
        assert stats['top_remotes'] == [("192.168.1.x", 2)]
        (tmp_path / 'tcp').write_text(head + listening)
        assert monitor.get_connections()[1]['ESTABLISHED'] == 1 and len(asked) == 1
        (tmp_path / 'tcp').write_text(head + listening + line.format("00000000:0050", "00000000:0000", "0A", 15))
        monitor.get_connections()
        assert len(asked) == 2
        (tmp_path / 'tcp').unlink()         # Then as it was done before
        assert monitor.get_connections()[1]['LISTEN'] == 1 and len(asked) == 3

    def test_finding_open_sheets_asks_nothing_of_other_widgets(self, qtbot, monkeypatch):
        """A phone is told seven times a second what shows."""
        from PyQt6.QtWidgets import QWidget

        from ui import layers
        host, asked = QWidget(), []
        qtbot.addWidget(host)

        class Curious(QWidget):
            def __getattr__(self, name):
                asked.append(name)
                raise AttributeError(name)
        Curious(host)
        slab = layers.Slab(host, QWidget(), layers.SCREEN)
        assert layers.open_slabs(host) == []
        slab.is_open = True
        assert layers.open_slabs(host) == [slab] and 'is_slab' not in asked

    def test_a_turning_page_only_moves_the_line_in_the_bar(self, qtbot, monkeypatch):
        """The names, the time and the state stay where they are for all of its twenty frames."""
        from ui.board import nav
        bar, drawn, painted = nav.NavRail(["Home", "Media", "News"]), [], []
        qtbot.addWidget(bar)
        bar.resize(1280, 64)
        bar.set_order([0, 1, 2])
        bar.show()
        qtbot.waitExposed(bar)
        qtbot.wait(50)
        corner, line = nav.NavRail._paint_corner, nav.NavRail._paint_line
        monkeypatch.setattr(nav.NavRail, '_paint_corner', lambda self, p: drawn.append(1) or corner(self, p))
        monkeypatch.setattr(nav.NavRail, '_paint_line', lambda self, p, at: painted.append(at.left()) or line(self, p, at))
        for part in (0.2, 0.5, 0.8):
            bar.set_travel(0, 2, part)
            qtbot.wait(20)
        assert not drawn and len(painted) == 3 and painted == sorted(set(painted))
        bar.set_travel(0, 2, 1.0)           # Over: the line is back under the page that shows
        qtbot.wait(20)
        assert not drawn and painted[-1] == bar._line_of(0).left()
        bar.set_current(2)
        qtbot.wait(20)
        assert drawn

    def test_a_busy_program_is_only_met_once(self, monkeypatch):
        """Getting to know it again each time costs as much as its figures. Another one with the same number is another."""
        import psutil

        from logic.system import SystemMonitor
        monitor, met, real = SystemMonitor(), [], psutil.Process
        shares = {1: (50.0, 1.0)}
        started = [b"100"]

        def look():
            monitor._used = {(1, started[0]): 5}
            return shares
        monkeypatch.setattr(monitor, '_shares', look)
        monkeypatch.setattr(psutil, 'Process', lambda pid: met.append(pid) or real(pid))
        assert monitor.get_detailed_processes()[0]['pid'] == 1
        monitor.get_detailed_processes()
        assert met == [1]
        started[0] = b"200"
        monitor.get_detailed_processes()
        assert met == [1, 1]
        shares.clear()
        monitor.get_detailed_processes()
        assert not monitor._met         # Nothing is kept of what ended

    def test_nothing_goes_on_behind_the_dark_screen(self, tmp_path, qtbot):
        """News went on all night: every new story and every step of a fading photo painted the dark screen again."""
        from tests.app import make_app
        app = make_app(tmp_path)
        app.stack.setCurrentIndex(app.book.number('news'))
        page = app.news_page
        page._stories = [{'title': f"Story {i}", 'link': f"https://example.org/{i}"} for i in range(4)]
        page._show()
        qtbot.wait(50)
        assert page.isVisible() and page._timer.isActive()
        app.darken()
        qtbot.wait(50)
        assert app._night_screen.isVisible() and not page.isVisible() and not page._timer.isActive()
        app._woken()
        qtbot.wait(50)
        assert page.isVisible() and page._timer.isActive() and app.stack.currentWidget() is page
        app.darken()
        app.close()
