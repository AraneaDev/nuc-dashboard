"""Corners of somebody's own: cut, round or square, in every place that has a shape."""
import json
import os
import re
import subprocess
import sys

import pytest
from PyQt6.QtCore import QPointF, QRectF
from PyQt6.QtGui import QColor, QImage, QPainter

import look
from ui.board import draw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROUND = dict.fromkeys(look.CORNERS, 'round')
SQUARE = dict.fromkeys(look.CORNERS, 'square')
AREA = QRectF(0, 0, 200, 100)
TIPS = {'top_left': QPointF(1, 1), 'top_right': QPointF(199, 1), 'bottom_right': QPointF(199, 99), 'bottom_left': QPointF(1, 99)}


@pytest.fixture
def home(tmp_path):
    """A way to put look.json in a folder of its own."""
    def put(**what):
        (tmp_path / 'look.json').write_text(json.dumps(what))
        return look.read(str(tmp_path / 'look.json'))
    return put


@pytest.fixture
def wear(monkeypatch):
    """Draws with these corners from here on."""
    def put(size=1.0, **corners):
        monkeypatch.setattr(draw, 'LOOK', look.Look(corners=corners, size=size))
    return put


def page():
    """The phone's page as it lies on disk."""
    with open(os.path.join(ROOT, 'src/ui/templates/mobile.html'), encoding='utf-8') as f:
        return f.read()


class TestReading:
    """What stands in the file counts, and a mistake in it never costs more than itself."""

    def test_without_a_word_about_them_they_are_as_they_were(self, home):
        found = home(colors={'accent': "#ffb000"})
        assert found.shapes == ('cut', 'square', 'cut', 'square') and found.size == 1 and not found.wrong

    def test_one_corner_leaves_the_others(self, home):
        found = home(corners={'top_right': "round"})
        assert found.shapes == ('cut', 'round', 'cut', 'square') and not found.usual and not found.wrong

    def test_the_usual_ones_written_out_are_still_usual(self, home):
        assert home(corners={**look.CORNERS, 'size': 1}).usual

    def test_the_size(self, home):
        found = home(corners={'size': 1.5})
        assert found.size == 1.5 and not found.usual and not found.wrong

    @pytest.mark.parametrize('corners, about', [
        ({'top_left': "bevel"}, "top_left"), ({'top_left': 3}, "top_left"), ({'top_left': ["cut"]}, "top_left"), ({'left_top': "cut"}, "left_top"),
        ({'size': 4}, "size"), ({'size': 0}, "size"), ({'size': True}, "size"), ({'size': "big"}, "size"), ({'size': float('nan')}, "size")])
    def test_what_cant_be_used_is_named_and_left_out(self, home, corners, about):
        found = home(corners={**corners, 'bottom_left': "round"})
        assert len(found.wrong) == 1 and about in found.wrong[0]
        assert found.shapes == ('cut', 'square', 'cut', 'round') and found.size == 1

    @pytest.mark.parametrize('corners', [[], "round", 7, None])
    def test_something_else_than_corners(self, home, corners):
        found = home(corners=corners)
        assert len(found.wrong) == 1 and "corners" in found.wrong[0] and found.usual


class TestShape:
    """The one shape that everything on the screen is drawn with."""

    def test_as_it_comes_it_is_the_shape_it_was(self):
        path = draw.cut_path(AREA, 20)
        points = [(path.elementAt(i).x, path.elementAt(i).y) for i in range(path.elementCount())]
        assert points == [(20, 0), (200, 0), (200, 80), (180, 100), (0, 100), (0, 20), (20, 0)]

    @pytest.mark.parametrize('corner', look.CORNERS)
    @pytest.mark.parametrize('kind', look.SHAPES)
    def test_each_corner_by_itself(self, wear, corner, kind):
        wear(**{**SQUARE, corner: kind})
        path = draw.cut_path(AREA, 20)
        assert [name for name, tip in TIPS.items() if not path.contains(tip)] == ([] if kind == 'square' else [corner])
        assert path.boundingRect() == AREA

    def test_a_round_corner_bulges_past_a_cut_one(self, wear):
        between = QPointF(8, 8)         # Outside a cut of 20, inside a quarter circle of 20
        wear(**ROUND)
        assert draw.cut_path(AREA, 20).contains(between)
        wear(**dict.fromkeys(look.CORNERS, 'cut'))
        assert not draw.cut_path(AREA, 20).contains(between)

    def test_the_size_counts_and_never_takes_more_than_fits(self, wear):
        wear(1.5)
        assert draw.cut_path(AREA, 20).elementAt(0).x == 30
        assert draw.cut_path(QRectF(0, 0, 40, 40), 20).elementAt(0).x == 20

    @pytest.mark.parametrize('corners', [{}, ROUND, SQUARE, {'top_right': 'cut'}])
    def test_the_lit_edge_stays_on_the_glass(self, wear, corners):
        """Nothing is drawn outside the shape, also where the top right corner is gone."""
        wear(1.5, **corners)
        image = QImage(300, 200, QImage.Format.Format_ARGB32)
        image.fill(0)
        p = QPainter(image)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        area = QRectF(20, 20, 260, 160)
        draw.paint_glass(p, area, web=80)
        p.end()
        shape = draw.cut_path(area, draw.CUT)
        for x in range(300):
            for y in range(200):
                near = any(shape.contains(QPointF(x + 0.5 + dx, y + 0.5 + dy)) for dx in (-1, 0, 1) for dy in (-1, 0, 1))
                assert near or QColor(image.pixelColor(x, y)).alpha() == 0, (x, y)

    def test_a_square_corner_is_lit_up_to_the_end(self, wear):
        wear(**SQUARE)
        assert draw.lit_part(AREA, 20) == (0, 200)
        wear(**ROUND)
        assert draw.lit_part(AREA, 20) == (20, 180)

    def test_no_part_has_a_shape_of_its_own(self):
        """A rounded or cut rectangle that is drawn elsewhere wouldn't follow. Signs and lines that are part of a sign may."""
        for folder, _, names in os.walk(os.path.join(ROOT, 'src')):
            for name in names:
                if name.endswith('.py') and name not in ('controls.py', 'signs.py', 'nav.py', 'styles.py'):
                    with open(os.path.join(folder, name), encoding='utf-8') as f:
                        assert not re.search(r"(draw|add)RoundedRect|border-radius", f.read()), name


class TestPhone:
    """The phone's page has the same shape in its styles, and the server swaps it."""

    def test_as_it_comes_nothing_changes(self):
        assert look.Look().page(page()) == page()

    def test_every_shape_in_the_page_is_swapped(self):
        """What is left are the arrows of the ring."""
        styles = page().partition("</style>")[0]
        left = [line for line in re.findall(r"clip-path: [^;]+;", styles) if not look.SIGNATURE.search(line)]
        assert len(look.SIGNATURE.findall(styles)) == 8 and len(left) == 4
        assert all("50% " in line or "50%)" in line or "48.5%" in line for line in left)

    def test_square(self):
        found = look.Look(corners=SQUARE).page(page())
        assert found.count("polygon(0 0, 100% 0, 100% 100%, 0 100%)") == 8

    def test_cut_on_the_other_side(self):
        styles = "<style>a { clip-path: polygon(7px 0, 100% 0, 100% calc(100% - 7px), calc(100% - 7px) 100%, 0 100%, 0 7px); }</style>"
        found = look.Look(corners={**SQUARE, 'top_right': 'cut'}).page(styles)
        assert "polygon(0 0, calc(100% - 7px) 0, 100% 7px, 100% 100%, 0 100%)" in found

    def test_round_and_larger(self):
        found = look.Look(corners=ROUND, size=1.5).page(page())
        shapes = re.findall(r"polygon\((.*)\);", found)
        assert "calc((var(--c)) * 1.5" in found and max(shape.count("100%") for shape in shapes) > 15
        for text in re.findall(r"polygon\([^;]+;", found):
            assert text.count("(") == text.count(")"), text

    def test_the_lit_line_follows(self):
        lines = "left: var(--c); right: 0;"
        assert page().count(lines) == 2
        assert look.Look(corners=ROUND).page(page()).count("left: var(--c); right: var(--c);") == 2
        assert look.Look(corners=SQUARE).page(page()).count("left: 0; right: 0; top: 0; height: 2px") == 2
        assert look.Look(size=0.5).page(page()).count("left: calc((var(--c)) * 0.5); right: 0;") == 2


class TestAround:
    """The command line and a backup know them too."""

    def test_the_command_line(self, tmp_path):
        env = {**os.environ, 'NUCDASH_HOME': str(tmp_path)}

        def nucdash(*words):
            return subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'nucdash'), 'look', *words], env=env, capture_output=True, text=True, timeout=60)
        assert nucdash('new').returncode == 0
        told = json.loads((tmp_path / 'look.json').read_text())
        assert told['corners'] == {**look.CORNERS, 'size': 1}
        (tmp_path / 'look.json').write_text(json.dumps({'corners': {'top_right': "round", 'size': 1.2}}))
        shown = nucdash().stdout
        assert re.search(r"top_right +round", shown) and re.search(r"bottom_right +cut", shown) and re.search(r"size +1.2", shown)

    def test_a_backup_takes_what_is_right(self):
        kept = look.for_backup({'corners': {'top_left': "round", 'top_right': "odd", 'size': 1.2, 'x': "cut"}})
        assert kept['corners'] == {'top_left': "round", 'size': 1.2}
        assert 'corners' not in look.for_backup({'corners': [1]}) and 'corners' not in look.for_backup({})


class TestFields:
    """What you type in is a stock control: it can be round, and otherwise stays square."""

    def test_round_ones_follow(self, monkeypatch):
        import styles
        usual = styles.board_theme()
        monkeypatch.setattr(styles, 'LOOK', look.Look(corners={**SQUARE, 'top_left': 'round', 'bottom_right': 'cut'}, size=1.5))
        sheet = styles.board_theme()
        assert sheet.count("border-top-left-radius: 16px;") == 2 and "bottom-right-radius" not in sheet and "top-right-radius" not in sheet
        assert "-left-radius" not in usual
