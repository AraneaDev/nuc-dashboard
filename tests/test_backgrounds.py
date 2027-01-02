"""The backgrounds that come with the dashboard: the usual picture, and ones it paints in somebody's own colours and corners."""
import json
import os
import re
import subprocess
import sys

import pytest
from PyQt6.QtCore import QSize, Qt
from PyQt6.QtGui import QColor, QImage

import look
from ui.board import backdrop, scenes
from ui.board.photo import ADD_YOURS, PhotoFace
from ui.board.widgets import PhotoPart

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SIZE = QSize(640, 360)


@pytest.fixture
def home(tmp_path):
    """A way to put look.json in a folder of its own."""
    def put(**what):
        (tmp_path / 'look.json').write_text(json.dumps(what))
        return look.read(str(tmp_path / 'look.json'))
    put.folder = tmp_path
    return put


class TestChoosing:
    """By a name without an extension."""

    def test_one_picture_and_ten_that_are_painted(self):
        assert list(look.BACKGROUNDS) == [look.USUAL, *look.PAINTED] and len(look.PAINTED) == 10 and set(look.PAINTED) == set(scenes.SCENES)

    def test_the_usual_one_by_its_name(self, home):
        found = home(background=look.USUAL)
        assert found.usual and not found.wrong

    def test_a_painted_one(self, home):
        found = home(background="plates")
        assert found.background == "plates" and not found.wrong and not found.usual and not found.own

    def test_a_picture_of_your_own_still_counts(self, home):
        image = QImage(64, 36, QImage.Format.Format_RGB32)
        image.fill(QColor("#203040"))
        image.save(str(home.folder / 'aurora.png'))
        found = home(background="aurora.png")
        assert found.own and found.background == str(home.folder / 'aurora.png')

    def test_a_name_that_doesnt_exist_gives_the_ones_that_do(self, home):
        found = home(background="aurorra")
        assert found.usual and len(found.wrong) == 1 and "nucdash look" in found.wrong[0]

    def test_the_command_line_names_them(self, tmp_path):
        env = {**os.environ, 'NUCDASH_HOME': str(tmp_path)}
        (tmp_path / 'look.json').write_text('{"background": "aurora"}')
        shown = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'nucdash'), 'look'], env=env, capture_output=True, text=True, timeout=60).stdout
        assert all(name in shown for name in look.BACKGROUNDS) and "aurora\n" in shown

    def test_a_backup_doesnt_miss_one_of_ours(self, tmp_path):
        from backup import make
        (tmp_path / 'home').mkdir()
        (tmp_path / 'home' / 'config.json').write_text("{}")
        (tmp_path / 'home' / 'look.json').write_text('{"background": "aurora"}')
        assert "the picture behind the pages" not in make(str(tmp_path / 'out'), "1.0", None, str(tmp_path / 'home'))[1]


class TestPainted:
    """They follow what someone chose, and words on them can be read."""

    @pytest.mark.parametrize('name', look.PAINTED)
    def test_the_same_each_time(self, name):
        assert backdrop.artwork(look.Look(background=name), SIZE) == backdrop.artwork(look.Look(background=name), SIZE)

    @pytest.mark.parametrize('name', look.PAINTED)
    @pytest.mark.parametrize('chosen', [{'accent': "#ffb454"}, {'second': "#ff8ad1"}])
    def test_both_colours_count(self, name, chosen):
        assert backdrop.artwork(look.Look(chosen, name), SIZE) != backdrop.artwork(look.Look(background=name), SIZE)

    @pytest.mark.parametrize('name', ["plates", "circuit", "racks", "skyline"])
    def test_what_has_corners_has_yours(self, name):
        usual = backdrop.artwork(look.Look(background=name), SIZE)
        assert usual != backdrop.artwork(look.Look(background=name, corners=dict.fromkeys(look.CORNERS, 'round')), SIZE)
        assert usual != backdrop.artwork(look.Look(background=name, size=1.5), SIZE)

    @pytest.mark.parametrize('name', look.BACKGROUNDS)
    @pytest.mark.parametrize('accent', ["#3bff9e", "#ffffff", "#ffb454"])
    def test_words_can_be_read_on_all_of_them(self, name, accent):
        """All but the brightest hundredth of a picture, as with one of your own."""
        chosen = look.Look({'accent': accent}, look.read_picture(name))
        small = backdrop.artwork(chosen, SIZE).scaled(160, 90, transformMode=Qt.TransformationMode.SmoothTransformation).convertToFormat(QImage.Format.Format_Grayscale8)
        bright = sorted(small.pixelColor(x, y).red() for x in range(160) for y in range(90))[-145]
        assert look.contrast(look.hexed(bright, bright, bright), chosen.of("#edf3f6")) >= (4.5 if name == look.USUAL else 6.5)       # That one is drawn as it always was

    def test_a_phone_fetches_it_again_when_what_it_is_painted_with_changes(self):
        marks = {look.Look(chosen, "plates", corners=corners, size=size).mark for chosen, corners, size in (
            ({}, {}, 1), ({'second': "#ff8ad1"}, {}, 1), ({}, {'top_left': "round"}, 1), ({}, {}, 1.5))}
        assert len(marks) == 4


class TestPhotosPage:
    """Without photos it shows ours, and says how to add your own."""

    @pytest.fixture
    def part(self, qtbot, monkeypatch):
        part = PhotoPart(600, 300)
        qtbot.addWidget(part)
        part.asked = []
        monkeypatch.setattr(part.face, 'show_photo', lambda path, line="", at_once=False: part.asked.append((path, line)))
        return part

    def test_ours_take_turns_until_there_is_one(self, part, monkeypatch):
        seen = set()
        for now in range(0, 1200, 60):
            monkeypatch.setattr('ui.board.photo.time.time', lambda now=now: now)
            part.fill({'photos': {'files': {}, 'seconds': 60, 'ready': True}})
            path, line = part.asked[-1]
            seen.add(path)
            assert "your own" in line
        assert seen == set(look.PAINTED) and part.behind() == ('photo', None)
        part.fill({'photos': {'files': {'a': "/mine.jpg"}, 'seconds': 60, 'ready': True}})
        assert part.asked[-1] == ("/mine.jpg", "") and part.behind() == ('photo', 'a')

    def test_nothing_of_ours_before_the_folder_was_looked_at(self, part):
        part.fill({'photos': {'files': {}, 'seconds': 60, 'ready': False}})
        assert not part.asked

    def test_a_preview_has_the_picture_at_once(self, qtbot):
        """A card under Add page is drawn once, so it can't wait for a file."""
        from pagebook import READY
        from ui.dialogs.own import ReadyCard
        card = ReadyCard(next(r for r in READY if r.name == "Photos"), {'photos': {'files': {}, 'seconds': 60, 'ready': True}})
        qtbot.addWidget(card)
        image = card._pictures[0][1].toImage()
        seen = {image.pixelColor(x, y).name() for x in range(0, image.width(), 20) for y in range(0, image.height(), 20)}
        assert len(seen) > 100

    def test_photos_say_when_they_were_looked_for(self, tmp_path):
        from photos import Photos
        photos = Photos(str(tmp_path))
        assert not photos.ready
        photos.refresh()
        assert photos.ready

    def test_the_line_is_drawn_and_goes_with_the_picture(self, qtbot):
        face = PhotoFace()
        qtbot.addWidget(face)
        face.resize(600, 300)
        path = look.read_picture("aurora")
        with qtbot.waitSignal(face.arrived):
            face.show_photo(path)
        plain = face.grab().toImage()
        face.show_photo(path, ADD_YOURS)
        assert face.grab().toImage() != plain
        face.show_photo(path)
        assert face.grab().toImage() == plain


class TestDocs:
    """What stands there can be copied."""

    def test_every_style_works_and_every_background_is_named(self):
        with open(os.path.join(ROOT, 'docs/customize/look.md'), encoding='utf-8') as f:
            page = f.read()
        styles = re.findall(r"^### (.+?)\n.*?```json\n(.+?)```", page, re.M | re.S)
        assert len(styles) == 6 and all(f"| `{name}` |" in page for name in look.BACKGROUNDS)
        for name, told in styles:
            assert json.loads(told)['background'] in look.BACKGROUNDS, name

    def test_the_styles_can_be_used(self, home):
        with open(os.path.join(ROOT, 'docs/customize/look.md'), encoding='utf-8') as f:
            styles = re.findall(r"^### .+?\n.*?```json\n(.+?)```", f.read(), re.M | re.S)
        assert [home(**json.loads(told)).wrong for told in styles] == [()] * 6
