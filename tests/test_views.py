"""Pages described in words: checking them, giving every block its place, drawing them."""

import json
import time
from dataclasses import replace
from pathlib import Path

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QLabel

import theme
from approved import Approvals, Ask, mark
from config import ConfigManager
from pagebook import PageBook
from pagelist import MOST_GROUPS, WIDGETS, Page
from readings import Value
from refusal import Refused
from ui.board import view as drawing
from ui.board.view import ViewPage, place_of
from ui.dialogs import CommandDialog, OwnPageDialog
from views import PRIVATE, SMALLEST, check, kept, output, read, rules, sketch, values

from .app import make_app, snapshot, turned

NAS = {"name": "NAS", "blocks": [
    {"type": "figure", "title": "Disk", "read": "disk /", "warn": 85},
    {"type": "chart", "title": "Network", "read": ["down", "up"], "range": "24h"},
    {"type": "list", "title": "Containers", "read": ["container redis", "container nginx-proxy"]},
    {"type": "button", "title": "Restart it", "do": ["container", "restart", "redis"]}]}


def look(view, **more):
    return check(json.dumps({**view, **more}), snapshot(), lambda words: None)


def cells(view):
    return [(c, r) for b in view.blocks for c in range(b.at[0], b.at[0] + b.at[2]) for r in range(b.at[1], b.at[1] + b.at[3])]


def test_blocks_get_a_place_and_fill_the_page():
    view = look(NAS)
    taken = cells(view)
    assert len(taken) == len(set(taken)) and set(taken) <= {(c, r) for c in range(1, 7) for r in range(1, 5)}
    assert view.blocks[0].warn == ('>', 85.0) and view.blocks[1].hours == 24 and view.blocks[0].at[:2] == (1, 1)
    assert look(NAS) == view                                  # The same every time


def test_a_chosen_place_stays():
    view = look({"name": "One", "blocks": [{"type": "figure", "read": "cpu", "at": [3, 2, 2, 1]}, {"type": "figure", "read": "ram"}]})
    assert view.blocks[0].at == (3, 2, 2, 1) and view.blocks[1].at[:2] == (1, 1)
    assert view.blocks[0].title == "Processor"                # Without a title it has the name of its reading


def test_all_problems_at_once():
    with pytest.raises(Refused) as e:
        look({"name": "X", "colour": 1, "blocks": [
            {"type": "figure", "read": "containers"}, {"type": "pie"}, {"type": "chart", "read": ["cpu"] * 3, "at": [6, 4, 3, 2]},
            {"type": "figure", "read": "cpu", "warn": "hot"}, {"type": "text", "command": 3}, {"type": "button", "title": "", "do": "x"}]})
    said = str(e.value).splitlines()
    assert "colour" in said[0]
    for number in range(1, 7):
        assert any(line.startswith(f"Block {number}") for line in said), number


@pytest.mark.parametrize("text", ["", "[]", "3", "null", "{", '{"name": 3, "blocks": []}', '{"name": "X", "blocks": {}}', '{"name": "X", "blocks": [3]}',
    '{"name": "X", "blocks": [{"type": ["figure"]}]}', '{"name": "X", "blocks": [{"type": "figure", "read": "cpu", "at": [1.5, 1, 2, 1]}]}',
    '{"name": "X", "blocks": [{"type": "figure", "read": "cpu", "at": [true, 1, 2, 1]}]}',
    '{"name": "X", "blocks": [{"type": "figure", "read": "cpu", "warn": NaN}]}', "[" * 30000,
    json.dumps({"name": "X", "blocks": [{"type": "figure", "read": "cpu"}] * 13})])
def test_nonsense_is_refused_in_words(text):
    with pytest.raises(Refused):
        check(text, snapshot(), lambda words: None)


UP = {"type": "text", "title": "Up", "command": "uptime -p", "every": "10m"}
COUNT = {"type": "figure", "title": "Files", "command": "ls /mnt/nas | wc -l", "folders": ["/mnt/nas"], "unit": "files", "warn": 90}


def test_a_command_in_a_description():
    block = look({"name": "A", "blocks": [COUNT]}).blocks[0]
    assert block.ask == Ask("ls /mnt/nas | wc -l", ("/mnt/nas",), 600) and block.unit == "files"
    assert look({"name": "A", "blocks": [{**UP, "command": "a  b "}, {**UP, "type": "list", "every": "24h"}]}).blocks[0].ask.command == "a  b "
    for wrong in ({"every": "30s"}, {"every": "2d"}, {"every": 5}, {"every": "0m"}, {"every": "25h"}, {"every": "\u0661m"}, {"command": "a\nb"}, {"command": "é"},
                  {"command": "x" * 201}, {"command": ""}, {"command": 3}, {"command": "a\u202eb"}, {"folders": ["/etc"]}, {"folders": "/srv"}, {"folders": [["/srv"]]},
                  {"folders": ["/a", "/b", "/c", "/d"]}, {"read": "uptime"}, {"text": "x"}, {"unit": "kg"}, {"type": "chart"}, {"type": "button"}):
        with pytest.raises(Refused):
            look({"name": "A", "blocks": [{**UP, **wrong}]})
    for wrong in ({"every": "5m"}, {"folders": ["/srv"]}, {"unit": "kg"}):
        with pytest.raises(Refused, match="only goes with"):
            look({"name": "A", "blocks": [{"type": "figure", "read": "cpu", **wrong}]})


def test_a_command_where_it_cannot_run():
    text = json.dumps({"name": "A", "blocks": [UP]})
    for data, said in ((snapshot(no_commands="No sandbox."), "No sandbox"), (snapshot(no_commands=None), "in a moment")):
        with pytest.raises(Refused, match=said):
            check(text, data, lambda words: None)
    block = read(json.dumps([{**UP, "at": [1, 1, 2, 1]}]))[0]
    assert not block.wrong and output(block, snapshot(no_commands="No sandbox.")).text == "No sandbox."


def test_what_a_command_said():
    figure, text = look({"name": "A", "blocks": [COUNT, UP]}).blocks

    def worth(block, *lines):
        return output(block, snapshot(outputs={block.ask: Value(lines=lines)}))
    assert worth(figure, "up 4 days").number == 4 and worth(figure, "up 4 days").text == "4 files"
    assert worth(figure, "x", "-3.5C").number == -3.5 and worth(figure, "none").state == 'broke' and worth(figure).state == 'broke'
    assert drawing.tone_of(figure, worth(figure, "91")) == 'warn' and drawing.tone_of(figure, worth(figure, "90")) is None
    assert worth(text, "up 4 days").text == "up 4 days" and worth(text, "a", "b").lines == ("a", "b") and worth(text).state == 'ok'
    assert output(text, snapshot()).state == 'waiting'


def test_what_an_agent_hears_of_a_command():
    block = look({"name": "A", "blocks": [UP]}).blocks[0]

    def told(found, readable=False):
        return values([block], snapshot(outputs={block.ask: found}), readable=lambda ask: readable and ask == block.ask)[0]['value']
    assert "person's yes" in told(Value(state='asks', text="Waiting for your yes"))
    assert told(Value(lines=("up 4 days",))) == PRIVATE and told(Value(lines=("up 4 days",)), True) == "up 4 days"
    broke = Value(state='broke', text="It failed (77)", lines=("secret",))
    assert told(broke) == PRIVATE and "secret" in told(broke, True)          # Whether it failed can be an answer too
    assert "is a link" in told(Value(state='failed', text="/a is a link to /b."))


def test_what_is_kept_can_go_bad():
    blocks = read(json.dumps([{"type": "widget", "widget": "gone", "at": [1, 1, 2, 2]}, {"type": "figure", "read": "cpu", "at": [3, 1, 2, 1]}, 7]))
    assert blocks[0].wrong and not blocks[1].wrong and len(blocks) == 2
    assert read("{") == ()


def test_the_rules_are_an_example_that_works():
    said = rules(snapshot())
    view, block = (json.loads(line) for line in said.splitlines() if line.strip().startswith("{"))
    assert look(view).blocks and look({"name": "A", "blocks": [block]}).blocks[0].ask and "disk" in said and "bitcoin" in said


def test_the_example_in_the_docs():
    page = (Path(__file__).parent.parent / 'docs' / 'customize' / 'views.md').read_text()
    assert look(json.loads(page.split("```json")[1].split("```")[0])).blocks


def test_the_sketch():
    assert sketch(look(NAS)).splitlines()[0].startswith("A A")


def test_what_is_kept_is_the_same_page():
    for view in (NAS, {"name": "T", "blocks": [{"type": "text", "text": "Hello"}, {"type": "widget", "widget": "clock"},
                                               {"type": "figure", "read": "cpu", "warn": "<20"}, {"type": "text", "read": "uptime"}]}):
        text = json.dumps(view)
        assert read(json.dumps(kept(text, snapshot(), lambda words: None))) == look(view).blocks


def test_small_ones_and_many():
    many = look({"name": "Many", "blocks": [{"type": "figure", "read": "cpu"}] * 12})
    assert {b.at[2:] for b in many.blocks} == {SMALLEST['figure']}
    with pytest.raises(Refused, match="room"):
        look({"name": "Full", "blocks": [{"type": "chart", "read": "cpu"}] * 5})
    with pytest.raises(Refused, match="small"):
        look({"name": "Small", "blocks": [{"type": "chart", "read": "cpu", "at": [1, 1, 2, 1]}]})
    with pytest.raises(Refused, match="lies over"):
        look({"name": "Twice", "blocks": [{"type": "figure", "read": "cpu", "at": [1, 1, 2, 1]}, {"type": "figure", "read": "ram", "at": [2, 1, 2, 1]}]})


def test_half_an_emoji_is_refused():
    for bad in ({"name": "N\ud800"}, {"blocks": [{"type": "text", "text": "\ud83d"}]}, {"blocks": [{"type": "figure", "read": "cpu", "title": "\ud800"}]},
                {"blocks": [{"type": "button", "title": "Go", "do": ["note", "\ud800"]}]}):
        with pytest.raises(Refused):
            look({**NAS, **bad})
    with pytest.raises(Refused):
        PageBook(ConfigManager()).add("N\ud800")


def test_text_that_fits_is_not_cut(qapp, text_size, monkeypatch):
    painted, real = [], drawing.draw_text
    monkeypatch.setattr(drawing, 'draw_text', lambda p, area, text, *a, **k: painted.append(text) or real(p, area, text, *a, **k))
    words = "Some words about the machine in the cupboard and its fan. " * 6
    for length in (60, 90, 150, 220, 300):
        for title in ({}, {"title": "About"}):
            view = look({"name": "A", "blocks": [{"type": "text", "text": words[:length].strip(), **title}]})
            block = view.blocks[0]
            small = {"type": "text", "text": block.text, **title, "at": [1, 1, *replace(block, at=(0, 0, 0, 0)).smallest]}
            assert look({"name": "A", "blocks": [small]})
            shown(small).grab()
    assert not any("…" in line for line in painted)


def test_a_button_takes_no_more_than_it_needs():
    view = look({"name": "A", "blocks": [{"type": "button", "title": "News", "do": ["page"]}, {"type": "figure", "read": "cpu"}, {"type": "chart", "read": "cpu"}]})
    assert view.blocks[0].at[2:] == (2, 1) and view.blocks[1].at[3] == 1 and view.blocks[2].at[2:] == (6, 3)


def test_a_button_is_asked_about():
    with pytest.raises(Refused, match="Block 4: Not that one"):
        check(json.dumps(NAS), snapshot(), lambda words: "Not that one" if words == ["container", "restart", "redis"] else None)


def test_two_lines_share_a_scale():
    assert look({"name": "A", "blocks": [{"type": "chart", "read": ["cpu", "container-cpu redis"]}]})
    with pytest.raises(Refused, match="scale"):
        look({"name": "A", "blocks": [{"type": "chart", "read": ["cpu", "ping"]}]})


# -- in the page book -----------------------------------------------------------------------
BLOCKS = [{"type": "figure", "title": "Disk", "read": "disk /", "warn": 85, "at": [1, 1, 3, 2]}, {"type": "widget", "widget": "clock", "at": [4, 1, 2, 2]}]


class TestBook:
    @pytest.fixture
    def book(self):
        return PageBook(ConfigManager())

    def test_a_view_is_a_page_of_your_own(self, book):
        assert book.add_view("NAS", BLOCKS, "Home lab") == 'nas' and book.add("Mine") == 'mine'
        page = book.pages['nas']
        assert (page.layout, page.widgets, json.loads(page.blocks)) == ("", ('clock',), BLOCKS)
        assert book.group_of('nas').name == "Home lab" and [p.id for p in book.own] == ['nas', 'mine']
        book.add_view("Box", BLOCKS, "home LAB")
        assert book.find_group("Home lab").pages == ('nas', 'box')
        book.set_view('nas', "NAS", BLOCKS[:1])
        book.rename('nas', "Disks")
        assert book.name('nas') == "Disks" and json.loads(book.pages['nas'].blocks) == BLOCKS[:1]
        for change in (lambda: book.put('nas', 1, 'clock'), lambda: book.set_layout('nas', 'one')):
            with pytest.raises(Refused, match="view change"):
                change()

    def test_a_refused_view_leaves_nothing(self, book):
        for i in range(MOST_GROUPS - 1):
            book.add_group(f"G{i}", [['news'], ['markets'], ['calendar']][i])
        before = book._config.snapshot()
        for name, group in (("NAS", "Another"), ("News", ""), ("", ""), ("x" * 15, ""), ("Lab", "Lab")):
            with pytest.raises(Refused):
                book.add_view(name, BLOCKS, group)
        assert book._config.snapshot() == before


# -- on the screen ----------------------------------------------------------------------------
EVERY = [{"type": "figure", "read": "cpu", "warn": 20}, {"type": "figure", "read": "container-memory gone"}, {"type": "text", "text": "Hello " * 50},
         {"type": "text", "read": "uptime"}, {"type": "text", "read": "containers"}, {"type": "list", "read": "containers"}, {"type": "list", "read": "logins"},
         {"type": "list", "read": ["cpu", "container gone", "service ssh", "containers", "price bitcoin", "ping", "updates", "disk /"]},
         {"type": "chart", "read": ["down", "up"]}, {"type": "chart", "read": "price bitcoin", "range": "24h"}, {"type": "chart", "read": "temp", "range": "7d"},
         {"type": "button", "title": "A button with a long name", "do": ["page", "open", "news"]}, *({"type": "widget", "widget": w} for w in WIDGETS),
         {"type": "pie"}]
DATA = {'full': snapshot(), 'empty': {}, 'new': {'cpu': 1},
        'failed': snapshot(readings={"service ssh": Value(state='failed')}, readable={'service': ["ssh"], 'logins': []})}


def shown(*blocks, data=None, size=(1280, 656)):
    page = ViewPage(Page('a', "A", blocks=json.dumps(list(blocks))))
    page.resize(*size)
    page.update_data(snapshot() if data is None else data)
    return page


@pytest.fixture(params=[1, 1.2])
def text_size(request):
    before = theme._scale
    theme._scale = request.param
    yield request.param
    theme._scale = before


@pytest.mark.parametrize("data", DATA.values(), ids=DATA)
def test_every_block_in_small_and_large(qapp, caplog, text_size, data):
    for block in EVERY:
        small = SMALLEST.get(block["type"], (2, 1))
        for size in ((small[0], small[1] + 1 if len(block.get("read", "")) == 8 or len(block.get("text", "")) > 90 else small[1]), (6, 4)):
            page = shown({**block, "at": [1, 1, *size]}, data=data)
            part, place = page.parts[0], place_of(page.blocks[0])
            assert not page.grab().isNull() and place.contains(part.geometry()), block
            assert all(part.rect().contains(c.geometry()) for c in part.findChildren(drawing.Drawing) if c.parent() is part and block["type"] == 'chart')
    assert not caplog.records


def test_nothing_is_painted_outside_or_as_markup(qapp, monkeypatch):
    painted, real = [], drawing.draw_text
    monkeypatch.setattr(drawing, 'draw_text', lambda p, area, text, *a, **k: painted.append((area, text, p.fontMetrics())) or real(p, area, text, *a, **k))
    bad = "<b>x</b><img src=http://x>"
    data = snapshot(containers=[{'id': "1", 'name': bad, 'status': 'running', 'cpu_perc': 1}, {'id': "2", 'name': "w" * 300, 'status': 'running', 'cpu_perc': 1}])
    page = shown({"type": "text", "title": bad, "text": "w" * 300, "at": [1, 1, 2, 2]}, {"type": "list", "title": "C", "read": "containers", "at": [3, 1, 2, 2]},
                 {"type": "figure", "title": bad, "read": "cpu", "at": [5, 1, 2, 1]}, data=data)
    page.grab()
    assert sum(text == bad for _, text, _ in painted) >= 3
    for area, _, metrics in painted:
        assert area.left() >= 0 and area.top() >= 0 and area.right() <= 357 and area.bottom() <= 290 and area.height() >= metrics.height() - 1


def test_the_tone_of_a_figure(qapp):
    for percent, warn, tone in ((91, 85, 'warn'), (19, "<20", 'warn'), (80, 85, None), (20, "<20", None)):
        block = shown({"type": "figure", "read": "cpu", "warn": warn, "at": [1, 1, 2, 1]}).blocks[0]
        assert drawing.tone_of(block, Value(percent, "x")) == tone


def test_one_that_fails_leaves_the_others(qapp, monkeypatch, caplog):
    real = drawing.value
    monkeypatch.setattr(drawing, 'value', lambda r, data: 1 / 0 if r == "cpu" else real(r, data))
    page = shown({"type": "figure", "read": "cpu", "at": [1, 1, 2, 1]}, {"type": "figure", "read": "ram", "at": [3, 1, 2, 1]})
    assert page.parts[1]._seen[0].text == "44%" and "Block figure failed" in caplog.text and not page.grab().isNull()


def test_a_busy_container_beside_the_processor(qapp):
    """Docker counts to 100% for each core."""
    page = shown({"type": "chart", "read": ["cpu", "container-cpu redis"], "at": [1, 1, 3, 2]}, {"type": "chart", "read": ["cpu", "ram"], "at": [4, 1, 3, 2]})
    assert page.parts[0].chart._y_max is None and page.parts[1].chart._y_max == 100


def test_a_price_has_its_day_at_once(qapp):
    page = shown({"type": "chart", "read": "price bitcoin", "range": "24h", "at": [1, 1, 3, 2]})
    assert len(page.parts[0].chart._values) == 300
    page.show_history({("price bitcoin", 24): [None, 1.0]})
    assert len(page.parts[0].chart._values) == 300              # The market knows it better than we do


class TestWindow:
    @pytest.fixture
    def app(self, qapp, tmp_path):
        return make_app(tmp_path)

    def view(self, app, *blocks, name="NAS"):
        page = app.book.add_view(name, list(blocks))
        app.apply_settings()
        app.show_page(page)
        QTest.qWait(500)
        return page

    def test_beside_other_pages(self, app):
        self.view(app, *BLOCKS)
        app.book.add("Mine", 'one', ['clock'])
        app.apply_settings()
        assert [type(p).__name__ for p in app.pages[-2:]] == ['ViewPage', 'OwnPage']
        assert app.stack.currentWidget() is app.pages[-2] and app.worker.open_page == 'nas'
        assert app.bridge.own[0] == {'id': 'nas', 'layout': "", 'widgets': ['clock']}
        app.book.set_view('nas', "NAS", BLOCKS[:1])
        app.apply_settings()
        assert app.stack.currentWidget().parts[0]._seen[0].text == "61%"         # Filled again at once
        app.book.remove('nas')
        app.apply_settings()
        assert app.stack.currentIndex() == app.book.number(app.book.main)

    def test_nonsense_in_the_config(self, app):
        app.config.set_nested('ui', 'own', value=[{'id': 'bad', 'name': "Bad", 'blocks': [
            3, None, {'type': "widget", 'widget': "gone", 'at': [1, 1, 2, 2]}, {'type': "figure", 'read': [], 'at': [3, 1, 2, 1]},
            {'type': "figure", 'read': "cpu", 'at': [5, 1, 2, 1]}]}, {'id': 'worse', 'name': "Worse", 'blocks': []}])
        app.apply_settings()
        app.show_page('bad')
        QTest.qWait(500)
        assert [b.wrong != "" for b in app.stack.currentWidget().blocks] == [True, True, False]
        assert "doesn't work any more" in app.stack.currentWidget().parts[0].block.wrong

    def test_a_longer_chart(self, app, monkeypatch):
        asked = []

        def load(fetch, then=None, failed=None):
            asked.append(1)
            then(fetch())
        monkeypatch.setattr(app, 'load', load)
        app.db.get_metrics_buckets.return_value = {'cpu': [1.0, None, 3.0], 'download': [5.0]}
        app.db.get_reading_buckets.return_value = [None, 7.0]
        self.view(app, {"type": "chart", "read": "cpu", "range": "24h", "at": [1, 1, 3, 2]}, {"type": "chart", "read": "ping", "range": "7d", "at": [4, 1, 3, 2]})
        asked.clear()
        app.stack.currentWidget().history_at = 0
        app.update_ui(snapshot())
        app.update_ui(snapshot())
        first, second = app.stack.currentWidget().parts
        assert asked == [1] and first.chart._series[0][0] == [1.0, None, 3.0] and second.chart._series[0][0] == [None, 7.0]
        app.db.get_reading_buckets.assert_called_with('ping', 168)

    def test_what_an_agent_hears(self, app):
        blocks = [*BLOCKS, {"type": "widget", "widget": "calendar", "at": [1, 3, 2, 2]}, {"type": "list", "read": "logins", "at": [3, 3, 2, 2]},
                  {"type": "list", "title": "Two", "read": ["ram", "updates"], "at": [5, 3, 2, 2]}]
        page = self.view(app, *blocks)
        data = snapshot(readings={'logins': Value(lines=("ada pts/0",))}, readable={'logins': []}, calendar={
            'calendars': [{'id': "a", 'name': "Home", 'color': "mint", 'why': "", 'at': time.time()}], 'events': [{'calendar': "a",
            'title': "Dentist", 'start': time.time() + 60, 'end': time.time() + 600, 'whole': False, 'place': ""}]})
        app.update_ui(data)
        name, told = app.looking_at()
        assert name == "NAS" and "Dentist" not in told and "ada" not in told
        found = json.loads(told)['blocks']
        assert found[0] == {'title': "Disk", 'value': "61%"} and found[2]['value'] == found[3]['value'] == PRIVATE
        assert found[4] == {'title': "Two", 'value': {'Memory': "44%", 'Updates': "3"}}
        assert "ada" in json.dumps(values(read(app.book.pages[page].blocks), data, logins=True))

    def test_its_sheet_has_only_a_name(self, app):
        page = self.view(app, *BLOCKS)
        dialog = OwnPageDialog(app.book, page, app)
        assert not dialog.cards
        dialog.name.setText("Box")
        dialog._save()
        assert app.book.name(page) == "Box" and json.loads(app.book.pages[page].blocks) == BLOCKS

    def test_holding_a_view_does_nothing(self, app):
        self.view(app, *BLOCKS)
        assert not hasattr(app.stack.currentWidget(), 'on_hold')


# -- commands and buttons ------------------------------------------------------------------------
class TestCommands:
    @pytest.fixture
    def app(self, qapp, tmp_path):
        return make_app(tmp_path)

    @pytest.fixture
    def run(self, app):
        return app.commands.run

    def test_a_view_from_begin_to_end(self, app, run):
        assert run(["view", "check", json.dumps(NAS)])['ok'] and app.book.own == []
        made = run(["view", "make", json.dumps({**NAS, "group": "Home lab"})])
        assert made['text'] == "NAS is a new page under Home lab" and app.book.group_of('nas').name == "Home lab"
        QTest.qWait(500)
        assert app.stack.currentIndex() == app.book.number('nas')          # The page itself is the preview
        kept_as = json.loads(run(["view", "show", "nas"])['text'])
        assert kept_as["blocks"][0]["read"] == "disk /" and kept_as["group"] == "Home lab"
        assert run(["view", "change", "nas", json.dumps(kept_as)])['text'].startswith("Nothing to change")      # What it shows can go back in
        assert run(["view", "values", "nas"])['data'][0] == {'title': "Disk", 'value': "61%"}
        assert run(["view", "change", "nas", json.dumps({"name": "Box", "blocks": NAS["blocks"][:1]})])['ok']
        assert app.book.name('nas') == "Box" and app.book.group_of('nas').name == "Home lab"
        assert run(["view", "change", "nas", json.dumps({"name": "Box", "group": "Server", "blocks": NAS["blocks"][:1]})])['ok']
        assert app.book.group_of('nas').name == "Server"
        for _ in range(3):
            assert run(["undo"])['ok']
        assert app.book.own == [] and app.book.find_group("Home lab") is None          # With its group, as one change

    def test_what_is_wrong_is_said_in_full(self, app, run):
        before = app.config.snapshot()
        said = run(["view", "make", json.dumps({"name": "X", "blocks": [{"type": "pie"}, {"type": "figure", "read": "nothing"}]})])
        assert not said['ok'] and "Block 1" in said['text'] and "Block 2" in said['text']
        for wrong in (["view", "make", "{"], ["view", "make", json.dumps({**NAS, "name": "News"})], ["view", "change", "news", json.dumps(NAS)],
                      ["view", "show", "news"], ["view", "values", "ai"], ["view", "eat"], ["view", "make"]):
            assert not run(wrong)['ok'], wrong
        assert "“News”" in run(["view", "check", json.dumps({**NAS, "name": "News"})])['text']
        assert app.config.snapshot() == before
        assert "Readings on this machine" in run(["view"])['text'] and "disk" in run(["view", "blocks"])['data']['readings']
        run(["view", "make", json.dumps(NAS)])
        assert "a view" in run(["widgets"])['text']

    def test_what_a_button_may_do(self, app):
        commands = app.commands
        for fine in (["page", "open", "news"], ["timer", "5m"], ["container", "restart", "redis"], ["speedtest"], ["music", "shuffle"]):
            assert commands.button_problem(fine) is None, fine
        for wrong in (["update"], ["restart", "docker"], ["set", "night.start", "3"], ["undo"], ["view", "make", "{}"], ["remember", "x"],
                      ["page", "remove", "nas"], ["container", "restart"], ["container", "restart", "nothing"], [], "x", [3], ["page", "open", "no"],
                      ["timer", "soon"], ["remote", "TV", "eat"], ["service", "restart", "nothing"], ["help"], ["note", "x"]):
            assert commands.button_problem(wrong), wrong
        bad = {"name": "X", "blocks": [{"type": "button", "title": "Go", "do": ["update"]}]}
        assert "Block 1" in commands.run(["view", "make", json.dumps(bad)])['text']

    def test_a_button_says_what_it_does(self, app, monkeypatch):
        asked, done, answer = [], [], [False]

        bodies = []

        def ask(title, body, *_more, **_kinds):
            asked.append(title)
            bodies.append(body)
            if answer[0] is None:         # The view changes while the sheet is open
                app.book.set_view('nas', "NAS", [{"type": "button", "title": "Show photos", "do": ["container", "stop", "pihole"], "at": [1, 1, 2, 1]}])
                app.apply_settings()
            return answer[0] is not False
        monkeypatch.setattr('window.ask', ask)
        long = "immich-machine-learning-production-server-cluster-1"
        app.update_ui(snapshot(containers=[{'id': n, 'name': n, 'status': 'running'} for n in (long, "redis", "pihole")]))
        app.press(["container", "restart", long])
        assert long in bodies.pop().replace("\u200b", "")         # The title may be cut off
        asked.clear()
        app.actions.restart_container = lambda name: done.append(name)
        app.actions.stop_container = lambda name: done.append(f"stop {name}")
        page = {"name": "NAS", "blocks": [{"type": "button", "title": "Show photos", "do": ["container", "restart", "redis"]},
                                          {"type": "button", "title": "News", "do": ["page", "open", "news"]}]}
        app.commands.run(["view", "make", json.dumps(page)])
        turned(app)
        for answer[0], after in ((False, []), (True, ['redis']), (None, ['redis', 'redis'])):
            app.stack.currentWidget().parts[0].click()
            QTest.qWait(50)
            assert done == after and asked[-1] == "Restart the container redis?"
        app.commands.run(["view", "change", "nas", json.dumps(page)])
        app.stack.currentWidget().parts[1].click()
        turned(app)
        assert len(asked) == 3 and app.book.ids[app.stack.currentIndex()] == 'news'

    def test_what_a_button_says_back(self, app, monkeypatch):
        said = []
        monkeypatch.setattr(app, 'tell', lambda message, alarm=False: said.append((message, alarm)))
        app.press(["timer", "5m"])
        app.press(["container", "restart", "gone"])
        app.press(["set", "night.start", "3"])
        assert said[0] == ("The timer has 5 min to go", False) and [alarm for _, alarm in said[1:]] == [True, True]
        app.press(["page", "open", "news"])
        assert len(said) == 3                    # The page says it already

    def test_gone_while_it_slides_in(self, app, run, caplog):
        run(["view", "make", json.dumps(NAS)])
        QTest.qWait(60)
        assert app.stack.moving and run(["undo"])['ok']
        QTest.qWait(300)
        assert app.book.ids[app.stack.currentIndex()] == 'home' and not [r for r in caplog.records if r.levelname in ('ERROR', 'CRITICAL')]

    def test_no_broken_words_from_anyone(self, app, run):
        assert not run(["note", "\ud800"])['ok'] and app.desk.note != "\ud800"

    def test_a_long_command_in_the_log(self, app, run, caplog):
        with caplog.at_level("INFO"):
            run(["view", "make", json.dumps({**NAS, "name": "NAS\nERROR"})])
        line = next(r.getMessage() for r in caplog.records if r.getMessage().startswith("Command: "))
        assert len(line) <= len("Command: ") + 200 and "\n" not in line


class TestApproving:
    ASK = Ask("ls /mnt/nas | wc -l", ("/mnt/nas",), 600)

    @pytest.fixture
    def app(self, qapp, tmp_path):
        app = make_app(tmp_path)
        assert app.commands.run(["view", "make", json.dumps({"name": "Files", "blocks": [{**COUNT, "at": [1, 1, 6, 4]}]})])['ok']
        QTest.qWait(500)
        app.update_ui(snapshot(outputs={self.ASK: Value(state='asks', text="Waiting for your yes")}))
        return app

    @staticmethod
    def sheet(app):
        """Opened by a tap in the middle of the page."""
        opened = []
        real = CommandDialog.exec
        with pytest.MonkeyPatch.context() as m:
            m.setattr(CommandDialog, 'exec', lambda self: opened.append(self))
            page = app.pages[app.stack.currentIndex()]
            QTest.mouseClick(page.childAt(page.rect().center()), Qt.MouseButton.LeftButton)
            QTest.qWait(20)
        assert real and len(opened) == 1
        return opened[0]

    def test_a_tap_asks_and_a_yes_counts(self, app):
        sheet = self.sheet(app)
        said = " ".join(label.text() for label in sheet.findChildren(QLabel)).replace("\u200b", "")
        assert self.ASK.command in said and "/mnt/nas" in said and "10 min" in said and "Hidden files too" in said
        assert not sheet.share.isChecked()
        app.commands.run(["view", "change", "files", json.dumps({"name": "Files", "blocks": [UP]})])       # Changed while it is open
        sheet.yes.click()
        assert app.approvals.allowed(self.ASK) and not app.approvals.readable(self.ASK) and not app.approvals.allowed(Ask("uptime -p"))

    def test_afterwards_it_can_be_shared_and_taken_back(self, app):
        first = self.sheet(app)
        first.share.setChecked(True)
        assert not app.approvals.allowed(self.ASK)              # Only with the yes
        first.yes.click()
        assert app.approvals.readable(self.ASK)
        again = self.sheet(app)
        assert again.share.isChecked() and again.yes.text() == "Done"
        again.share.setChecked(False)
        assert app.approvals.allowed(self.ASK) and not app.approvals.readable(self.ASK)
        app.commands.run(["view", "forbid", "files"])            # By the assistant, while it is open
        again.share.setChecked(True)
        assert not app.approvals.allowed(self.ASK) and not again.share.isChecked()
        again.no.click()
        assert not app.approvals.allowed(self.ASK) and not app.approvals.refused([self.ASK])

    def test_a_no_on_the_sheet(self, app):
        self.sheet(app).no.click()
        assert not app.approvals.allowed(self.ASK) and app.approvals.refused([self.ASK]) and app.approvals.refused([self.ASK, Ask("uptime -p")])
        sheet = self.sheet(app)                                  # A person can still say yes
        sheet.reject()
        sheet = self.sheet(app)
        sheet.yes.click()
        assert app.approvals.allowed(self.ASK) and not app.approvals.refused([self.ASK])

    def test_what_cannot_be_saved(self, app, monkeypatch):
        sheet = self.sheet(app)
        monkeypatch.setattr('approved.write_private', lambda *_: (_ for _ in ()).throw(OSError()))
        sheet.share.setChecked(True)
        sheet.yes.click()
        assert not app.approvals.allowed(self.ASK)

    def test_as_commands(self, app):
        run = app.commands.run
        assert "Files" in run(["view", "allow", "files", "x"])['text'] and mark([self.ASK]) in run(["view", "allow", "files", "x"])['text']
        assert run(["view", "allow", "files", mark([self.ASK])])['ok'] and app.approvals.allowed(self.ASK)
        run(["view", "make", json.dumps({"name": "Also", "blocks": [COUNT, UP]})])
        assert run(["view", "forbid", "also"])['ok'] and not app.approvals.allowed(self.ASK)          # Also where another view has it
        run(["undo"])
        assert not app.approvals.allowed(self.ASK)
        assert not run(["view", "forbid", "news"])['ok'] and not run(["view", "allow", "news", "x"])['ok']
        assert app.commands.button_problem(["view", "allow", "files", mark([self.ASK])])

    def test_no_more_than_eight(self, app):
        def many(name, count):
            return json.dumps({"name": name, "blocks": [{"type": "text", "command": f"echo {name} {i}"} for i in range(count)]})
        assert app.commands.run(["view", "make", many("A", 7)])['ok']
        for words in (["view", "make", many("B", 1)], ["view", "change", "a", many("A", 8)]):
            assert "8" in app.commands.run(words)['text'] and not app.commands.run(words)['ok']
        assert "8" in app.commands.run(["view", "check", many("B", 1)])['text']
        assert app.commands.run(["view", "make", json.dumps({"name": "C", "blocks": [COUNT]})])['ok']          # The same one counts once
        assert app.commands.run(["view", "change", "a", many("A", 6)])['ok']

    def test_the_rules_tell_about_commands(self, app):
        said = app.commands.run(["view", "blocks"])['text']
        for word in ("command", "every", "folders", "unit", "view allow", "first number"):
            assert word in said, word
        app.update_ui(snapshot(no_commands="No sandbox here."))
        said = app.commands.run(["view", "blocks"])['text']
        assert "No sandbox here." in said and "folders" not in said

    def test_markup_and_spaces_stay(self, qapp):
        sheet = CommandDialog(Ask("echo '<b>x</b>'     ; id"), Approvals())
        assert any(label.text() == "echo '<b>x</b>'     ; id" and label.textFormat() == Qt.TextFormat.PlainText for label in sheet.findChildren(QLabel))
        assert any("can't read your files" in label.text() for label in sheet.findChildren(QLabel))


@pytest.mark.parametrize("found", [Value(state='asks', text="Waiting for your yes"), Value(lines=("a", "<b>b</b>") * 10),
                                   Value(state='broke', text="It failed (1)", lines=("why",)),
                                   Value(state='failed', text="/mnt/a is a link to /mnt/b. Use that folder itself."), Value(), Value(state='waiting')])
def test_a_command_is_painted(qapp, text_size, found, monkeypatch):
    painted, real = [], drawing.draw_text
    monkeypatch.setattr(drawing, 'draw_text', lambda p, area, text, *a, **k: painted.append((text, a[0])) or real(p, area, text, *a, **k))
    blocks = [{**UP, "at": [1, 1, 2, 2]}, {**UP, "type": "list", "at": [3, 1, 2, 2]}, {**UP, "type": "figure", "at": [5, 1, 2, 2]}]
    page = ViewPage(Page('a', "A", blocks=json.dumps(blocks)))
    page.resize(1280, 640)
    page.update_data(snapshot(outputs={Ask("uptime -p"): found}))
    page.grab()
    said = " ".join(text for text, _ in painted)
    if found.state == 'asks':
        assert [ink for text, ink in painted if "Waiting" in text] == [theme.WARN] * 3
    elif found.state == 'broke':
        assert said.count("It failed (1)") >= 2 and said.count("why") >= 2
    elif found.lines:
        assert "<b>b</b>" in said
