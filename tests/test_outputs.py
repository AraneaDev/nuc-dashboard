"""Running what was approved: only that, one at a time, and what one that hangs does to the others."""

import logging
import threading
import time
from dataclasses import replace

import pytest

import outputs
import sandbox
from approved import Approvals, Ask
from outputs import Outputs, clean
from phone_state import build_live, build_state
from sandbox import NoBox, Said, TooLong

from .app import make_app, snapshot

UP, DATE = Ask("uptime -p", (), 600), Ask("date", (), 60)


def wait_for(done, seconds=3.0):
    end = time.monotonic() + seconds
    while not done():
        assert time.monotonic() < end, "it took too long"
        time.sleep(0.005)


class Box:
    """In place of the box."""

    def __init__(self):
        self.ran, self.says, self.holds = [], {}, {}

    def __call__(self, command, folders=()):
        self.ran.append(command)
        if command in self.holds:
            self.holds[command].wait(5)
        answer = self.says.get(command, Said(f"{command} said\n", "", 0))
        if isinstance(answer, Exception):
            raise answer
        return answer


@pytest.fixture
def box(monkeypatch):
    box = Box()
    monkeypatch.setattr(sandbox, 'run', box)
    return box


@pytest.fixture
def kept(tmp_path):
    return Approvals(str(tmp_path / 'approved.json'))


@pytest.fixture
def clock():
    return [100.0]


@pytest.fixture
def runner(box, kept, clock):
    return Outputs(kept, lambda: clock[0], missing="")


def turn(runner, *asks):
    """Start one and wait until it is done."""
    runner.refresh(asks)
    wait_for(lambda: runner._busy is None)


def test_nothing_without_a_yes(runner, box, kept):
    turn(runner, UP)
    assert box.ran == [] and runner.snapshot()[UP].state == 'asks'
    kept.allow(replace(UP, every=60))
    turn(runner, UP)
    assert box.ran == []
    kept.allow(UP)
    assert runner.snapshot()[UP].state == 'waiting'
    turn(runner, UP)
    assert box.ran == ["uptime -p"] and runner.snapshot()[UP].lines == ("uptime -p said",)
    kept.forbid(UP)
    assert runner.snapshot()[UP].state in ('asks', 'ok')
    turn(runner, UP)
    assert runner.snapshot()[UP].state == 'asks'


def test_a_yes_taken_back_meanwhile(runner, box, kept, monkeypatch):
    folder = Ask("ls /srv", ("/srv",))
    kept.allow(folder, UP)

    def slow(_path):
        kept.forbid(folder)
    monkeypatch.setattr(outputs, 'leads_elsewhere', slow)
    turn(runner, folder)
    assert box.ran == []
    box.holds["uptime -p"] = threading.Event()
    runner.refresh([UP])
    wait_for(lambda: box.ran)
    kept.forbid(UP)
    box.holds["uptime -p"].set()
    wait_for(lambda: runner._busy is None)
    kept.allow(UP)
    assert runner.snapshot()[UP].state == 'waiting'


def test_one_at_a_time_each_at_its_own_pace(runner, box, kept, clock):
    kept.allow(UP, DATE)
    box.holds["date"] = threading.Event()
    runner.refresh([DATE, UP, DATE])
    wait_for(lambda: box.ran)
    runner.refresh([DATE, UP])
    assert box.ran == ["date"]
    box.holds["date"].set()
    wait_for(lambda: runner._busy is None)
    turn(runner, DATE, UP)
    turn(runner, DATE, UP)
    assert box.ran == ["date", "uptime -p"]
    clock[0] += 61
    turn(runner, DATE, UP)
    turn(runner, DATE, UP)
    assert box.ran == ["date", "uptime -p", "date"]


def test_a_page_that_opens_again_waits_its_turn(runner, box, kept, clock):
    """The yes was for once a day, not for each time someone looks."""
    day = Ask("ls", (), 86400)
    kept.allow(day)
    turn(runner, day)
    turn(runner)
    assert runner.snapshot() == {}
    clock[0] += 3600
    turn(runner, day)
    assert box.ran == ["ls"] and runner.snapshot()[day].lines == ("ls said",)


def test_never_more_than_eight(runner, box, kept):
    asks = [Ask(f"echo {i}") for i in range(10)]
    kept.allow(*asks)
    for _ in range(12):
        turn(runner, *asks)
    assert len(box.ran) == 8 and "more than 8" in runner.snapshot()[asks[9]].text


def test_one_that_hangs(runner, box, kept, clock):
    kept.allow(UP, DATE)
    box.holds["uptime -p"] = threading.Event()
    runner.refresh([UP])
    wait_for(lambda: box.ran)
    clock[0] += 16
    turn(runner, UP, DATE)
    assert box.ran == ["uptime -p", "date"] and "too long" in runner.snapshot()[UP].text
    clock[0] += 3600
    turn(runner, UP)
    assert box.ran == ["uptime -p", "date"]               # Not while the old one hangs
    box.holds["uptime -p"].set()
    wait_for(lambda: not runner._hangs)
    clock[0] += 3600
    turn(runner, UP)
    assert box.ran.count("uptime -p") == 2


def test_a_process_that_cannot_be_stopped(runner, box, kept, clock):
    class Left:
        done = None

        def poll(self):
            return self.done
    left = Left()
    kept.allow(UP)
    box.says["uptime -p"] = TooLong(left)
    for _ in range(3):
        turn(runner, UP)
        clock[0] += 3600
    assert len(box.ran) == 1
    left.done = -9
    turn(runner, UP)
    assert len(box.ran) == 2


def test_what_goes_wrong(runner, box, kept, clock, monkeypatch, caplog):
    kept.allow(UP)
    for answer, state, text in ((Said("", "sh: no such secret\nmore", 127), 'broke', "It failed (127)"), (NoBox("No box."), 'failed', "No box."),
                                (TooLong(), 'failed', "It took too long"), (ValueError("secret"), 'failed', "It failed")):
        box.says["uptime -p"] = answer
        turn(runner, UP)
        found = runner.snapshot()[UP]
        assert (found.state, found.text) == (state, text)
        clock[0] += 601
    box.says["uptime -p"] = Said("", "", 0)
    turn(runner, UP)
    assert runner.snapshot()[UP].state == 'ok' and "secret" not in caplog.text
    folder = Ask("ls /srv", ("/srv",))
    kept.allow(folder)
    threads = []
    monkeypatch.setattr(outputs, 'leads_elsewhere', lambda path: threads.append(threading.current_thread()) or f"{path} is a link to /x.")
    turn(runner, folder)
    assert "is a link" in runner.snapshot()[folder].text and "ls /srv" not in box.ran and threads[0] is not threading.current_thread()


def test_a_failure_is_tried_again_soon(runner, box, kept, clock):
    day = Ask("ls", (), 86400)
    kept.allow(day)
    box.says["ls"] = Said("", "x", 1)
    turn(runner, day)
    box.says["ls"] = Said("fine", "", 0)
    for _ in range(3):
        clock[0] += 601
        turn(runner, day)
    assert box.ran == ["ls", "ls"]


def test_looking_for_the_box(box, kept, clock, monkeypatch):
    found, looks = ["No bwrap.", ""], []
    monkeypatch.setattr(sandbox, 'missing', lambda: looks.append(1) or found[len(looks) - 1])
    kept.allow(UP)
    runner = Outputs(kept, lambda: clock[0])
    assert runner.missing is None
    for _ in range(3):
        turn(runner, UP)
    assert runner.missing == "No bwrap." and len(looks) == 1 and not box.ran
    clock[0] += 601
    turn(runner, UP)
    turn(runner, UP)
    assert runner.missing == "" and box.ran == ["uptime -p"]


def test_only_text_stays():
    assert clean("\x1b[31mred\x1b[0m\ta\u202eb\u200b\x07\n\n\x1b]0;title\x07next\r\n") == ("red a" + "b", "next")
    assert len(clean("x\n" * 99)) == 20 and len(clean("y" * 9999)[0]) == 500 and clean("\udcff\ufffd") == ("\ufffd",)
    assert clean("<b>x</b>") == ("<b>x</b>",)


def test_the_output_goes_nowhere_else(qapp, tmp_path, runner, box, kept, caplog):
    caplog.set_level(logging.DEBUG)
    kept.allow(UP)
    box.says["uptime -p"] = Said("violetgiraffe", "violetgiraffe", 0)
    turn(runner, UP)
    app = make_app(tmp_path)
    data = snapshot(outputs=runner.snapshot())
    assert "violetgiraffe" in str(data)
    app.update_ui(data)
    assert "violetgiraffe" not in caplog.text + str(build_state(data, app.bridge)) + str(build_live(app.bridge)) + str(app.remote_state())
