"""Every figure by its name: what it is worth in a snapshot, and what is offered on this machine."""

import pytest

from readings import KINDS, NUMBERS, Value, label, offered, problem, split, value

from .app import snapshot


@pytest.mark.parametrize("reading, number, text", [
    ("cpu", 23, "23%"), ("ram", 44, "44%"), ("temp", 52, "52°"), ("disk /", 61, "61%"), ("disk-free /", 3.9e11, "390.0 GB"),
    ("updates", 3, "3"), ("price bitcoin", 81234, "€81,234"), ("container-memory redis", 2e8, "200.0 MB"), ("container-cpu redis", 1.2, "1.2%"),
    ("down", 2.4e6, "2.4 MB/s"), ("up", 3.1e5, "310 KB/s"), ("load", 1.5, "1.50"), ("ping", 12.4, "12 ms")])
def test_numbers(reading, number, text):
    assert value(reading, snapshot(load_avg=(1.5, 1, 1), ping_latency=12.4)) == Value(number, text)
    assert split(reading)[0] in NUMBERS


def test_lines_and_words():
    data = snapshot(sites=[{'name': "Blog", 'up': False, 'ms': 0}, {'name': "New", 'up': None, 'ms': 0}], ping=False,
                    usage=[{'id': 'claude', 'name': "Claude", 'limits': [{'name': "5 h", 'left': 80.0}, {'name': "Week", 'left': 31.5}]}])
    assert value("containers", data).lines[0] == "paperless: stopped"            # Stopped ones first, as on their page
    assert value("container redis", data).text == "running" and value("container paperless", data) == Value(text="stopped", tone='fault')
    assert value("processes", data).lines[0] == "postgres: 9%"
    assert value("site Blog", data) == Value(text="down", tone='fault') and value("site New", data).state == 'waiting'
    assert value("usage claude", data) == Value(31.5, "32% left")                # The limit that is reached first
    assert value("ping", data) == Value(text="no connection", tone='fault')
    assert value("uptime", data).text == "10 days, 10 h" and value("public-ip", data).text == "203.0.113.7"


def test_what_went_or_never_was():
    assert value("container gone", snapshot()) == Value(state='gone', text="There is no container “gone” now")
    for reading in ("cpu", "container redis", "disk /", "price bitcoin", "containers", "updates"):
        assert value(reading, {}).state == 'waiting', reading
    assert value("nonsense", snapshot()).state == 'gone'
    assert problem("disk /", snapshot()) is None
    for wrong in ("disk /etc", "disk", "cpu now", "price dogecoin", "rm -rf /", "", 3, None, "container " + "x" * 500, "CPU", " cpu"):
        said = problem(wrong, snapshot())
        assert said and len(said) < 600, wrong
    assert "bitcoin" in problem("price dogecoin", snapshot())            # It says what there is


def test_what_is_offered_works():
    data = snapshot()
    there = offered(data)
    assert there['disk'][1] == ['/'] and there['cpu'][1] == [] and 'site' not in there         # No websites here
    for kind, (about, names) in there.items():
        assert about
        for reading in [f"{kind} {n}" for n in names] or [kind]:
            assert problem(reading, data) is None and value(reading, data).state != 'gone' and label(reading), reading


def test_one_that_stumbles_over_a_snapshot_has_failed():
    assert value("ram", snapshot(ram=3)).state == 'failed'
    assert all(kind.about for kind in KINDS.values())
