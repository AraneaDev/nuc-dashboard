"""Pages described in words: checking them, giving every block its place, drawing them."""

import json

import pytest

from pagebook import Refused
from views import SMALLEST, check, kept, read, rules, sketch

from .app import snapshot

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
            {"type": "figure", "read": "cpu", "warn": "hot"}, {"type": "text", "command": "id"}, {"type": "button", "title": "", "do": "x"}]})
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


def test_what_is_kept_can_go_bad():
    blocks = read(json.dumps([{"type": "widget", "widget": "gone", "at": [1, 1, 2, 2]}, {"type": "figure", "read": "cpu", "at": [3, 1, 2, 1]}, 7]))
    assert blocks[0].wrong and not blocks[1].wrong and len(blocks) == 2
    assert read("{") == ()


def test_the_rules_are_an_example_that_works():
    said = rules(snapshot())
    example = said[said.index("{"):said.rindex("}") + 1]
    assert check(example, snapshot(), lambda words: None).blocks and "disk" in said and "bitcoin" in said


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


def test_a_button_is_asked_about():
    with pytest.raises(Refused, match="Block 4: Not that one"):
        check(json.dumps(NAS), snapshot(), lambda words: "Not that one" if words == ["container", "restart", "redis"] else None)
