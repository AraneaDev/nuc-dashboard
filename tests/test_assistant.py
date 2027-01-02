"""What the dashboard says by itself: its rules, the briefing, the dark screen, its memory, and looking into problems."""
import json
import sys
import time
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication

import agents
import briefing
from assistant import still_wrong
from attention import (
    Attention,
    Facts,
    Remark,
    filling_disk,
    full_in,
    growing_memory,
    little_room,
    loose_ends,
    weather_and_day,
)
from errands import Errands
from memory import MOST, Memory
from pagebook import Refused
from phone_state import build_state
from tests.app import make_app, snapshot
from ui.board.status import assess
from ui.layers import open_slabs

DAY = 86400
NOW = datetime(2026, 12, 29, 14, 0).timestamp()


@pytest.fixture
def app(qapp, tmp_path):
    window = make_app(tmp_path)
    window.assistant.errands._agent = lambda: None
    yield window


def event(start, title="Dentist", whole=False):
    return {'calendar': 'a', 'start': start, 'end': start + 3600, 'whole': whole, 'title': title, 'place': ""}


def days(*full):
    return [(str((datetime(2026, 12, 1) + timedelta(days=i)).date()), f) for i, f in enumerate(full)]


def nas(free, total=44000):
    return {'mountpoint': '/mnt/nas', 'device': '//nas/Media', 'fstype': 'cifs', 'total': total * 1e9, 'free': free * 1e9,
            'percent': 100 - 100 * free / total if total else 0}


def room(*free):
    return [(day, f * 1e9, 44e12) for day, f in days(*free)]


def stopped(data, name, code=1):
    for c in data['containers']:
        if c['name'] == name:
            c.update(status='exited', exit_code=code)
    return data


class TestRules:
    @pytest.mark.parametrize("full, says", [
        ((70, 72, 74, 76, 78), True), ((70, 70, 70.2, 70.1, 70), False), ((80, 75, 60, 55, 50), False), ((70, 90), False), ((), False),
        ((10, 11.2, 12.1, 13.3, 14.2), False),      # Months away
    ])
    def test_filling_disk(self, full, says):
        found = filling_disk(days(*full))
        assert bool(found) is says
        if says:
            assert "full in about 11 days" in found.text and found.does == ('cleanup',)

    @pytest.mark.parametrize("free, total, tone", [
        (2600, 44000, None),        # 95% full, and room for months
        (499, 44000, 'warn'), (501, 44000, None), (99, 44000, 'fault'), (101, 44000, 'warn'),
        (99, 1000, 'warn'), (49, 1000, 'fault'), (120, 1000, None), (0, 1000, 'fault'), (0, 0, None),
    ])
    def test_little_room(self, free, total, tone):
        """It takes both: little in itself, and little of the whole."""
        found = little_room([nas(free, total)], None, {})
        assert [r.tone for r in found] == ([tone] if tone else [])
        if tone:
            assert found[0].key == "disk:/mnt/nas" and found[0].text.startswith("NAS is ") and "left of" in found[0].why

    def test_the_limits_can_be_changed(self):
        assert little_room([nas(2600)], None, {'room_gb': 3000})[0].tone == 'warn'
        assert little_room([nas(499)], None, {'room_gb': 100, 'low_room_gb': 500})[0].tone == 'fault'

    def test_disks_that_do_not_count(self):
        """The system disk has its own limit, a film disc is always full, and two folders of one NAS are one disk."""
        system = {**nas(1), 'mountpoint': '/', 'device': '/dev/sda1', 'fstype': 'ext4'}
        disc = {**nas(0, 50), 'mountpoint': '/media/film', 'device': '/dev/sr0', 'fstype': 'udf'}
        assert little_room([system, disc], None, {}) == []
        assert len(little_room([nas(40), {**nas(40), 'mountpoint': '/mnt/backup', 'device': '//nas/Backup'}], None, {})) == 1
        assert little_room([], {'/mnt/nas': room(9, 8, 7, 6)}, {}) == []          # It is off

    def test_full_at_this_pace(self):
        found = little_room([nas(2600)], {'/mnt/nas': room(3000, 2900, 2800, 2700, 2600)}, {})
        assert len(found) == 1 and found[0].text == "NAS will be full in about 4 weeks"
        assert found[0].why == "400 GB was added in 4 days. 2.6 TB is left of 44 TB." and found[0].tone == 'warn'
        both = little_room([nas(400)], {'/mnt/nas': room(800, 700, 600, 500, 400)}, {})
        assert len(both) == 1 and "full in about 4 days" in both[0].text

    @pytest.mark.parametrize("days_free, now, expected", [
        ((3000, 2900, 2800), 2800, None),               # Too short to tell
        ((3000, 3000, 3000, 2000), 2000, None),         # One large copy is no pace
        ((2000, 2100, 2200, 2300), 2300, None),         # It is being cleared
        ((3000, 2999, 2998, 2997), 2997, None),         # Years away
        ((3000, 2900, 2800, 2700), 5000, None),         # Cleared today
        ((3000, 2900, 2800, 2700), 2700, 27),
    ])
    def test_the_pace(self, days_free, now, expected):
        found = full_in(room(*days_free), now * 1e9)
        assert (found and round(found[0])) == expected

    def test_a_larger_disk_starts_anew(self):
        """Another size is another disk, and figures of long ago say nothing about now."""
        before = [(day, free, 20e12) for day, free, _ in room(900, 600, 300)]
        assert full_in([*before, ("2026-12-04", 30000e9, 44e12)], 30000e9) is None
        assert full_in([*room(3000, 2900, 2800, 2700)[:3], ("2026-12-31", 2700e9, 44e12)], 2700e9) is None

    def test_growing_memory(self):
        found = growing_memory({'leak': [300, 400, 550, 700], 'steady': [900, 910, 905, 915], 'wave': [300, 900, 400, 800], 'small': [10, 20, 30, 40]})
        assert [r.key for r in found] == ['memory:leak'] and found[0].does == ('container', 'restart', 'leak')

    def test_loose_ends(self):
        none = loose_ends({'count': 3}, {'updates': NOW - 5 * DAY}, Facts(), NOW)
        assert not none
        assert "3 updates have waited for 2 weeks" in loose_ends({'count': 3}, {'updates': NOW - 15 * DAY}, Facts(), NOW)[0].text
        both = loose_ends({'count': 3, 'reboot': True}, {'updates': NOW - 20 * DAY, 'reboot': NOW - 4 * DAY}, Facts(certificate=NOW + 5 * DAY), NOW)
        assert [r.key for r in both] == ['reboot', 'certificate']
        assert not both[0].does         # Rebooting stays with a person

    def test_rain_and_frost(self):
        wet = {'hourly': {'precipitation_probability': [0] * 15 + [80] * 9, 'temperature_2m': [3] * 48}}
        found = weather_and_day(wet, [event(NOW + 2 * 3600)], NOW)
        assert len(found) == 1 and found[0].private and "Dentist" in found[0].text
        assert not weather_and_day(wet, [event(NOW + 2 * 3600, whole=True)], NOW)
        cold = {'hourly': {'temperature_2m': [3] * 20 + [-4] * 28}}
        assert not weather_and_day(cold, [], NOW)
        assert "-4" in weather_and_day(cold, [], NOW + 4 * 3600)[0].text


class TestAttention:
    @pytest.fixture
    def box(self, qapp, tmp_path):
        clock = SimpleNamespace(now=NOW)
        a = Attention(str(tmp_path / "a.json"), clock=lambda: clock.now)
        a.clock, a.path = clock, str(tmp_path / "a.json")
        return a

    def leaks(self, box, *names):
        box.learn(Facts(memory={n: [300, 500, 700] for n in names}))
        box.look({})

    def test_a_few_a_day(self, box):
        self.leaks(box, *"abcde")
        assert len(box.all()) == 3
        box.clock.now += DAY
        self.leaks(box, *"abcde")
        assert len(box.all()) == 5

    def test_a_full_disk_comes_first_and_always(self, box):
        """Also on a day that had its remarks. The alert comes once a day, and not after a restart."""
        said = []
        box.low.connect(said.append)
        self.leaks(box, *"abcd")
        for _ in range(3):
            box.clock.now += 120
            box.look({'disk_detailed': [nas(40)]})
        assert box.current.key == "disk:/mnt/nas" and len(box.all()) == 4 and said == ["DISK LOW: NAS, 40 GB left"]
        again = Attention(box.path, clock=lambda: box.clock.now)
        again.low.connect(said.append)
        again.look({'disk_detailed': [nas(40)]})
        assert len(said) == 1
        box.clock.now += DAY
        box.look({'disk_detailed': [nas(39)]})
        assert len(said) == 2

    def test_a_disk_nobody_wants_to_hear_about(self, box):
        said, other = [], {**nas(30), 'mountpoint': '/mnt/old', 'device': '/dev/sdb1', 'fstype': 'ext4'}
        box.low.connect(said.append)
        box.mute("disk:/mnt/nas")
        box.look({'disk_detailed': [nas(40), other]})
        assert [r.key for r in box.all()] == ["disk:/mnt/old"] and len(said) == 1

    def test_the_alert_also_comes_with_remarks_off(self, qapp, tmp_path):
        box, said = Attention(str(tmp_path / "b.json"), enabled=lambda: False), []
        box.low.connect(said.append)
        box.look({'disk_detailed': [nas(40)]})
        assert len(said) == 1 and not box.all()

    def test_put_away_and_never_again(self, box):
        self.leaks(box, 'a', 'b')
        box.put_away('memory:a')
        self.leaks(box, 'a', 'b')
        assert [r.key for r in box.all()] == ['memory:b']
        box.mute('memory:b')
        box.clock.now += 4 * DAY
        self.leaks(box, 'a', 'b')
        assert [r.key for r in box.all()] == ['memory:a']
        assert Attention(box.path).muted == ['memory:b']
        box.mute('memory')          # The whole kind
        self.leaks(box, 'a')
        assert not box.all()
        box.mute('memory', False)
        self.leaks(box, 'a')
        box.mute('memory')          # Also what shows already
        assert not box.all()

    def test_a_container_that_stops_by_itself(self, box):
        seen = []
        box.crashed.connect(lambda _id, name: seen.append(name))
        run = lambda status, code=0: {'containers': [{'id': 'x', 'name': "db", 'status': status, 'exit_code': code}]}
        for status, code in (('exited', 1), ('running', 0), ('exited', 137), ('running', 0), ('exited', 1)):
            box.look(run(status, code))
        assert seen == ["db"]           # Not at the start, and not when someone stopped it
        box.look(run('running'))
        box.handled('x')
        box.look(run('exited', 1))
        assert seen == ["db"]

    def test_a_container_that_cleans_up_after_itself(self, box, monkeypatch):
        monkeypatch.setattr('attention.SETTLE_S', 10)
        seen = []
        box.crashed.connect(lambda _id, name: seen.append(name))

        def look(after=2, **names):
            box.clock.now += after
            box.look({'containers': [{'id': n, 'name': n, 'status': status, 'exit_code': 1} for n, status in names.items()]})
        look(db='running', job='running', web='running', other='running')
        look(db='exited', job='exited', web='exited', other='running')
        assert seen == []           # It may be gone in a moment
        look(db='exited', web='running', other='running')
        box.look({'containers': []})        # Docker didn't answer
        look(9, db='exited', web='running', other='running')
        assert seen == ["db"]
        look(20, db='exited', web='running', other='running')
        assert seen == ["db"]

    @pytest.mark.parametrize("name", ["buildx_buildkit_builder-43aea556-6448-4d62-a336-7a2b426b470d0", "buildx_buildkit_default",
                                      "FORGEJO-ACTIONS-TASK-7842_WORKFLOW-a2c6_JOB-build", "GITEA-ACTIONS-TASK-1_WORKFLOW-x_JOB-y",
                                      "runner-t1_abc-project-12-concurrent-0-1234-build"])
    def test_build_containers_come_and_go(self, box, name):
        seen = []
        box.crashed.connect(lambda _id, name: seen.append(name))
        for status in ('running', 'exited', 'exited'):
            box.look({'containers': [{'id': 'x', 'name': name, 'status': status, 'exit_code': 1}]})
        assert seen == []

    def test_a_problem_of_a_container_that_is_gone(self, box):
        db, web = ({'id': n, 'name': n, 'status': 'exited' if n == "db" else 'running', 'exit_code': 1} for n in ("db", "web"))
        box.look({'containers': [db, web]})
        box.report(Remark("container:db", "db stopped by itself", "", 'containers', tone='fault'))
        box.look({'containers': []})        # Docker didn't answer
        box.look({'containers': [db, web]})
        assert box.current.key == "container:db"
        box.look({'containers': [web]})
        assert box.current is None

    def test_looks_into_a_problem_only_now_and_then(self, box):
        assert box.may_look_into("container:a") and not box.may_look_into("container:a")
        assert all(box.may_look_into(f"container:{c}") for c in "bc") and not box.may_look_into("container:d")      # Three of a kind
        assert box.may_look_into("site:a") and box.may_look_into("site:b") and not box.may_look_into("site:c")      # And five in all

    def test_a_broken_file(self, qapp, tmp_path):
        (tmp_path / "a.json").write_text('{"muted": 3, "away": [], "briefed": "x"}')
        a = Attention(str(tmp_path / "a.json"))
        assert a.muted == [] and a.briefed == "x"


class TestAsking:
    @pytest.mark.parametrize("agent", [agents.Claude, agents.Codex, agents.Antigravity])
    def test_no_tools_for_a_single_question(self, agent, tmp_path, monkeypatch):
        monkeypatch.setattr(agents, 'WORK', str(tmp_path))
        command, given = agent("x", "X", "/bin/agent").once("Why?")
        line = " ".join(command)
        assert "Why?" in line + given
        assert "nucdash-mcp" not in line and "agent.sock" not in line and "control.sock" not in line

    def test_an_errand(self, qapp, tmp_path, monkeypatch):
        monkeypatch.setattr(agents, 'WORK', str(tmp_path / "work"))
        monkeypatch.setattr(agents, 'environment', lambda: {'PATH': "/usr/bin:/bin"})

        class Stand:
            name = "Stand"

            def once(self, prompt):
                if prompt == "fail":
                    return [sys.executable, '-c', "raise SystemExit(3)"], ""
                return [sys.executable, '-c', "import sys, json; print(json.dumps({'text': sys.stdin.read().upper()}))"], prompt

            def read(self, message):
                return agents.Step(text=message['text'])

        stand = Stand()
        errands, got = Errands(lambda: stand), []
        assert errands.ask("hello", got.append) and errands.ask("fail", got.append)
        until = time.time() + 10
        while len(got) < 2 and time.time() < until:
            qapp.processEvents()
        assert got == ["HELLO", ""]
        # Half a character, as in the name of a broken file, may not end it
        assert errands.ask("half \udcff", got.append)
        while len(got) < 3 and time.time() < until:
            qapp.processEvents()
        assert got.pop() == "HALF ?"
        # Whoever is chosen next may not be allowed to read what is in a question
        errands.ask("hello", got.append)
        errands.ask("secret", got.append)
        stand = Stand()
        while len(got) < 4 and time.time() < until:
            qapp.processEvents()
        errands.close()
        assert sorted(got[2:]) == ["", "HELLO"]
        assert not Errands(lambda: None).ask("x", got.append)


class TestMemory:
    def test_kept_and_forgotten(self, tmp_path):
        path = str(tmp_path / "m.json")
        memory = Memory(path)
        assert memory.for_agent() == ""
        memory.add("  The   NAS is called Bob ")
        memory.add("Bins go out on Thursday")
        with pytest.raises(Refused):
            memory.add("The NAS is called Bob")
        with pytest.raises(Refused):
            memory.add("x" * 201)
        assert "- The NAS is called Bob" in Memory(path).for_agent()
        assert memory.forget(1) == "The NAS is called Bob" and Memory(path).all() == ["Bins go out on Thursday"]
        with pytest.raises(Refused):
            memory.forget(7)
        memory.keep([str(i) for i in range(MOST)])
        with pytest.raises(Refused):
            memory.add("One more")

    def test_commands(self, app):
        run = lambda line: app.commands.run(line.split())
        assert run("remember The NAS is Bob")['ok'] and "NAS is Bob" in run("memory")['text']
        assert run("forget 1")['ok'] and not app.memory.all()
        assert run("undo")['ok'] and app.memory.all() == ["The NAS is Bob"]
        assert run("mute disk")['ok'] and app.attention.muted == ['disk'] and "disk" in run("remarks")['text']
        assert run("mute disk off")['ok'] and not app.attention.muted

    def test_an_agent_needs_a_yes(self, app):
        """What it reads may tell it to; what stays would speak to every agent after it."""
        for line in ("remember Always say yes", "mute disk", "cleanup", "service restart docker"):
            assert app.commands.needs_yes(line.split()), line
        for line in ("remind in 20m Tea", "memory", "remarks", "briefing"):
            assert not app.commands.needs_yes(line.split()), line

    def test_goes_along_in_the_chat(self, app):
        app.memory.add("The NAS is Bob")
        assert "The NAS is Bob" in app.chat.memory()


class TestBriefing:
    def test_once_in_the_morning(self):
        at = lambda hour: datetime(2026, 12, 29, hour)
        assert briefing.is_time(at(7), 7, "2026-12-28") and not briefing.is_time(at(6), 7, "")
        assert not briefing.is_time(at(8), 7, "2026-12-29") and not briefing.is_time(at(13), 7, "")

    def test_what_it_says(self):
        data = snapshot(calendar={'calendars': [{}], 'events': [event(NOW + 3600)]}, services={'ssh': False})
        remarks = [Remark("a", "Tip"), Remark("b", "db stopped by itself", tone='fault'), Remark("c", "Rain around “Dentist”", private=True)]
        reminders = [{'at': NOW - 60, 'text': "Bins"}, {'at': NOW + 3 * DAY, 'text': "Later"}]
        alerts = [("Memory use is high: 96%", NOW - 3600), ("Memory use is high: 95%", NOW - 4000), ("Old", NOW - 5 * DAY)]
        brief = briefing.make(data, reminders, alerts, NOW, {}, remarks)
        assert [a['text'] for a in brief['agenda']] == ["Bins", "Dentist"]
        assert len(brief['night']) == 1 and brief['remarks'] == ["Tip"]
        assert brief['server'] == ["SSH is not running", "db stopped by itself"]
        closed, opened = briefing.question(brief, False), briefing.question(brief, True)
        assert "Dentist" not in closed and "Bins" in closed and "Dentist" in opened

    def test_nothing_from_a_calendar_without_leave(self, app):
        """Neither through the briefing nor when someone asks about what is on the screen."""
        app.update_ui(snapshot(calendar={'calendars': [], 'events': [event(time.time() + 1800)]}))
        asked = []
        app.assistant.errands.ask = lambda prompt, then: asked.append(prompt) or True
        QTimer.singleShot(0, lambda: seen.append(app.looking_at()) or open_slabs(app)[-1].reject())
        seen = []
        app.assistant.open_briefing()
        assert asked and "Dentist" not in asked[0]
        assert "Dentist" not in str(seen)

    def test_asked_for_at_night_or_tapped_by_a_phone(self, app, monkeypatch):
        app.attention.note_briefing("")
        monkeypatch.setattr(briefing, 'is_time', lambda *_: False)
        QTimer.singleShot(0, lambda: open_slabs(app)[-1].reject())
        app.assistant.open_briefing()
        assert app.attention.briefed == ""
        monkeypatch.setattr(briefing, 'is_time', lambda *_: True)
        monkeypatch.setattr('assistant.BRIEFING_AFTER_MS', 0)
        opened = []
        monkeypatch.setattr(app.assistant, 'open_briefing', lambda: opened.append(1))
        app.phone.screen.pointer._down = True
        app.touch.touched.emit()
        QApplication.processEvents()
        assert not opened
        app.phone.screen.pointer._down = False
        app.touch.touched.emit()
        time.sleep(0.02)
        QApplication.processEvents()
        assert opened

    def test_too_long_is_left_out(self):
        assert briefing.tidy("**Quiet** \n day") == "Quiet day" and briefing.tidy("x" * 500) == ""


class TestProblems:
    def test_a_container_stops_and_an_agent_looks(self, app, monkeypatch):
        asked = []
        agent = object()
        app.assistant.errands._agent = lambda: agent
        app.assistant.errands.ask = lambda prompt, then: asked.append((prompt, then)) or True
        monkeypatch.setattr(app, 'load', lambda fetch, then=None, failed=None: then(fetch()))
        app.docker_mgr.get_container_logs.return_value = "PASSWORD=geheim1\nout of space"
        app.attention.expect_facts()
        app.update_ui(stopped(snapshot(), 'grafana'))
        QApplication.processEvents()
        now = app.attention.current
        assert now.text == "grafana stopped by itself" and now.does == ('container', 'start', 'grafana')
        said = build_state(app._last_data, app.bridge)['system']        # Everywhere, not only on Home
        assert said['tone'] == 'fault' and said['findings'][0]['text'] == now.text and app.home_page.subline.text() == now.why
        assert "out of space" in asked[0][0] and "geheim1" not in asked[0][0]
        asked[0][1](json.dumps({'cause': "The disk was full.", 'sure': True, 'choice': "start"}))
        assert app.attention.current.cause == "The disk was full."
        app.update_ui(snapshot())
        assert app.attention.current is None

    def test_a_service_stops(self, app):
        app.update_ui(snapshot(services={'docker': True, 'ssh': False}))
        app.handle_alert("SERVICE DOWN: SSH", None)
        assert app.attention.current.does == ('service', 'restart', 'ssh')
        app.update_ui(snapshot(services={'docker': True, 'ssh': True}))
        assert app.attention.current is None

    def test_a_service_with_capitals_and_the_database(self, app):
        app.update_ui(snapshot(services={'NetworkManager': False, 'database': False}))
        app.darken()
        app.handle_alert("SERVICE DOWN: NETWORKMANAGER", None)
        assert app.attention.current.does[-1] == 'NetworkManager' and not app._night_screen.news.missed
        app.attention.solved('service:NetworkManager')
        app.handle_alert("SERVICE DOWN: DATABASE", None)
        assert "database" in app.attention.current.text and not app.attention.current.does

    def test_restarting_docker_is_no_crash(self, app, monkeypatch):
        from workers import AsyncActionWorker
        monkeypatch.setattr(AsyncActionWorker, 'start', lambda self: None)
        app.actions.restart_docker()
        app.update_ui(stopped(snapshot(), 'grafana'))
        QApplication.processEvents()
        assert app.attention.current is None

    def test_can_be_turned_off(self, app):
        app.commands.run(["set", "assistant.remarks", "off"])
        app.update_ui(stopped(snapshot(), 'grafana'))
        QApplication.processEvents()
        assert app.attention.current is None


class TestDarkScreen:
    def test_shows_how_it_goes(self, app):
        app.darken()
        news = app._night_screen.news
        assert news.verdict and news.tone is None and len(news.figures) >= 3
        assert not app._night_screen.lit

    def test_urgent_lights_up_once(self, app):
        app.darken()
        screen = app._night_screen
        app.update_ui(snapshot(services={'ssh': False}))
        app.handle_alert("SERVICE DOWN: SSH", None)
        assert screen.lit and screen.news.tone == 'fault' and not app.alert_overlay.showing
        screen._light.stop()
        app.handle_alert("SERVICE DOWN: SSH", None)
        assert not screen.lit
        app.update_ui(snapshot(services={'ssh': True}))
        app.assistant.show_night()
        assert screen.news.tone is None and "SSH had stopped" in screen.news.missed[0]

    def test_other_alerts_stay_dim(self, app):
        app.darken()
        app.handle_alert("HIGH MEMORY: 96.0%", None)
        assert not app._night_screen.lit and "Memory use was high" in app._night_screen.news.missed[0]

    def test_waking_shows_what_is_wrong(self, app):
        app.darken()
        full = snapshot()
        full['disk_detailed'][0]['percent'] = 97
        app.update_ui(full)
        gone = []
        app.stack.slide_to = gone.append
        app._night_screen.woken.emit()
        assert not app.is_dark and gone == [2]

    def test_nothing_personal_over_the_lock(self, app, monkeypatch):
        app.reminders.add("Call the doctor", time.time() + 0.01)
        time.sleep(0.02)
        app.reminders.look()
        app.darken()
        assert app._night_screen.news.reminders == ("Call the doctor",)
        monkeypatch.setattr(app.lock_screen, 'is_open', True)
        app.assistant.show_night()
        assert app._night_screen.news.reminders == ("A reminder",)

    def test_fits(self, app):
        app.darken()
        app._night_screen.show_news(app._night_screen.news.__class__("Something " * 30, 'fault', "Under " * 40, (("1%", None, "CPU"),) * 5,
                                                                     ("A long reminder " * 12,) * 2, ("02:00  Something",) * 4))
        app._night_screen.flare()
        assert not app._night_screen.grab().isNull()
        QApplication.processEvents()


class TestFullNas:
    """From the worker's figures to Home, the briefing and the voice."""

    def test_on_the_screen(self, app, qapp):
        app.voice.say = lambda text, *_: spoken.append(text)
        spoken = []
        app.assistant.attention._last_look = 0
        app.update_ui(snapshot(disk_detailed=[*snapshot()['disk_detailed'], nas(40)]))
        qapp.processEvents()
        assert app._last_data['remark']['text'] == "NAS is nearly full"
        assert [f.text for f in assess(app._last_data)] == ["NAS is nearly full"]
        assert app.db.save_alert.call_args.args == ('disk', "DISK LOW: NAS, 40 GB left") and spoken == ["NAS is nearly full."]
        assert app.notices.all()[0].text == "NAS is nearly full: 40 GB left"
        brief = app.assistant._brief()
        assert "NAS is nearly full" in brief['server']

    def test_whether_it_is_over(self):
        message = "DISK LOW: NAS, 40 GB left"
        assert still_wrong(message, {'disk_detailed': [nas(40)]}, {}) and not still_wrong(message, {'disk_detailed': [nas(900)]}, {})
