"""Standing orders: the rule, watching, being told, the commands, and that what a command says stays private."""
import json
import os
import time
from datetime import date
from types import SimpleNamespace

import pytest
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QLabel

import briefing
import orders
from approved import Ask, mark
from orders import Orders, amount, asks, check, judge, reason, shown, wanted, words
from pagebook import Refused
from readings import Value
from tests.app import make_app, snapshot
from ui.dialogs import BriefingDialog, MemoryDialog, RemarkDialog

GB = 1e9
COUNT = "ls /mnt/nas/Backups | wc -l"
DATA = {
    'cpu': 50, 'ping': True, 'ping_latency': 12,
    'containers': [{'name': 'jellyfin', 'status': 'running'}],
    'disk_detailed': [{'mountpoint': '/mnt/nas', 'percent': 95, 'free': 2600 * GB, 'total': 44000 * GB}],
    'readings': {'failed-services': Value(lines=())}, 'readable': {'failed-services': []}, 'no_commands': "", 'outputs': {},
}


def made(**entry):
    """One order as the config has it."""
    return orders.read([{'id': 1, 'name': "Busy", 'for': "5m", **entry}])[0]


def cpu(percent=81, **entry):
    return made(read="cpu", when="over 80", **entry), {**DATA, 'cpu': percent}


def counting(*lines, state='ok', when="under 1"):
    order = made(command=COUNT, folders=["/mnt/nas/Backups"], every="1h", when=when, **{'for': "0"})
    return order, {**DATA, 'outputs': {order.ask: Value(lines=lines, state=state)}}


class TestRule:
    @pytest.mark.parametrize("text, expected", [
        ("80", 80), ("80%", 80), ("80 °C", 80), ("80°", 80), ("-5", -5), ("0.5", 0.5), ("500 GB", 5e11), ("1.5TB", 1.5e12), ("2 MB/s", 2e6), ("20 ms", 20),
        ("€90000", 90000), ("80 apples", None), ("nan", None), ("inf", None), ("1e400", None), ("", None), ("GB", None), ("²", None),
    ])
    def test_amounts(self, text, expected):
        assert amount(text) == expected

    def test_what_is_kept(self):
        assert check(json.dumps({'name': " Busy ", 'read': "cpu", 'when': "over 80"}), DATA) == {
            'name': "Busy", 'read': "cpu", 'when': "over 80", 'for': "5m", 'loud': False}
        found = check(json.dumps({'name': "Backups", 'command': COUNT, 'folders': ["/mnt/nas/Backups"], 'when': "under 1", 'loud': True}), DATA)
        assert found['for'] == "0" and found['every'] == "10m" and found['loud'] is True and found['command'] == COUNT

    @pytest.mark.parametrize("entry, says", [
        ({'name': ""}, "name"), ({'name': "x" * 61}, "60"), ({'name': "a\nb"}, "name"), ({'colour': "red"}, "colour"), ({'read': "nothing"}, "no reading"),
        ({'command': "ls"}, "Give one"), ({'read': None}, "reading"), ({'when': "above 80"}, "over"), ({'when': "over lots"}, "number"), ({'when': 80}, "over"),
        ({'read': "container jellyfin"}, "over"), ({'when': "is running"}, "number"), ({'read': "logins", 'when': "is empty"}, "private"),
        ({'read': "containers", 'when': "is x"}, "empty"), ({'for': "25h"}, "for"), ({'for': 5}, "for"), ({'loud': "yes"}, "loud"), ({'every': "1h"}, "every"),
    ])
    def test_refuses(self, entry, says):
        with pytest.raises(Refused, match=says):
            check(json.dumps({'name': "Busy", 'read': "cpu", 'when': "over 80", **entry}), DATA)

    def test_everything_wrong_at_once(self):
        with pytest.raises(Refused) as e:
            check('{"read": "nope", "when": "x", "for": "9d", "loud": 1}', DATA)
        assert len(str(e.value).splitlines()) == 5
        for text in ("", "[]", "{", "5", "null"):
            with pytest.raises(Refused):
                check(text, DATA)

    def test_commands_need_a_box(self):
        text = json.dumps({'name': "B", 'command': "ls", 'when': "is empty"})
        for missing in ("No bwrap.", None):
            with pytest.raises(Refused):
                check(text, {**DATA, 'no_commands': missing})

    def test_judging(self):
        assert [judge(*cpu(n)) for n in (81, 80)] == [True, False] and judge(cpu()[0], {}) is None
        runs = made(read="container jellyfin", when="is not Running")
        assert judge(runs, DATA) is False
        assert judge(runs, {**DATA, 'containers': [{'name': 'jellyfin', 'status': 'exited'}]}) is True
        assert judge(runs, {**DATA, 'containers': [{'name': 'other', 'status': 'running'}]}) is None
        ping = made(read="ping", when="over 100")
        assert judge(ping, DATA) is False and judge(ping, {**DATA, 'ping': False}) is None
        assert judge(made(read="ping", when="is no connection"), {**DATA, 'ping': False}) is True
        room = made(read="disk-free /mnt/nas", when="under 3 TB")
        assert judge(room, DATA) is True and judge(room, {**DATA, 'disk_detailed': []}) is None
        failed = made(read="failed-services", when="is not empty")
        assert judge(failed, DATA) is False
        assert judge(failed, {**DATA, 'readings': {'failed-services': Value(lines=("ssh",))}}) is True

    def test_judging_a_command(self):
        assert judge(*counting("0 files")) is True and judge(*counting("3")) is False
        assert judge(*counting()) is None and judge(*counting("none")) is None
        for state in ('asks', 'broke', 'failed', 'waiting'):
            assert judge(*counting("0", state=state)) is None
        assert judge(*counting(when="is empty")) is True and judge(*counting("a", when="is empty")) is False
        order, data = counting("0")
        assert judge(order, {**data, 'no_commands': "No box."}) is None and judge(order, DATA) is None

    def test_in_words(self):
        assert words(cpu()[0]) == "Processor: over 80% for 5 min"
        assert words(made(read="disk-free /mnt/nas", when="under 500 GB", **{'for': "1h"})) == "Free on /mnt/nas: under 500 GB for 1 h"
        assert words(made(read="container jellyfin", when="is not running", loud=True)) == "jellyfin: not “running” for 5 min, aloud"
        assert words(counting()[0]) == "A command: under 1, every 1 h"
        assert words(made(read="failed-services", when="is not empty", **{'for': "0"})) == "Failed services: not empty"
        assert shown(*cpu(91)) == "91%" and shown(*counting("3", "4")) == "3" and shown(*counting()) == "nothing"
        assert shown(*counting(state='asks')) == "Waiting for your yes"

    def test_shorter_under_the_message(self):
        assert reason(*counting("0")) == "Under 1. Now 0."
        assert reason(*cpu(91, loud=True)) == "Processor: over 80% for 5 min. Now 91%."

    def test_what_makes_no_sense_any_more(self):
        """Someone may have edited the file."""
        found = orders.read([5, {}, {'id': 3, 'name': "x"}, {'id': 4, 'name': "Busy", 'read': "cpu", 'when': "over 80"}, {'id': 4, 'name': "Twice"}])
        assert [bool(o.wrong) for o in found] == [True, True, True, False, True] and found[3].hold == 300
        assert len({o.id for o in found}) == 5
        assert orders.read(None) == orders.read("x") == [] and all(judge(o, DATA) is None for o in found if o.wrong)

    def test_what_they_need(self):
        some = [counting()[0], cpu()[0], made(read="failed-services", when="is not empty"), made(read="service ssh", when="is not x", paused=True)]
        assert asks(some) == [Ask(COUNT, ("/mnt/nas/Backups",), 3600)] and wanted(some) == {"failed-services"}


class TestWatching:
    @pytest.fixture
    def watch(self, tmp_path):
        """Looks each time at the next moment: watch(order, data, seconds later). Gives whether it went off just now."""
        class Watch:
            now, path = 1e9, str(tmp_path / 'o.json')

            def __init__(self):
                self.box = Orders(self.path, lambda: self.now)

            def __call__(self, order, data, later=60):
                self.now += later
                return bool(self.box.look([order], data))

        return Watch()

    def test_only_when_it_lasts(self, watch):
        assert [watch(*cpu(81)) for _ in range(5)] == [False] * 5
        assert watch(*cpu(80)) is False                     # A dip starts it anew
        assert [watch(*cpu(81)) for _ in range(6)] == [False] * 5 + [True]
        assert watch.box.off(1) == watch.now

    def test_said_once_until_it_is_over(self, watch):
        for _ in range(6):
            watch(*cpu(81))
        assert not any(watch(*cpu(81)) for _ in range(500)) and watch.box.off(1)
        for _ in range(5):
            watch(*cpu(20))
        assert watch.box.off(1)
        watch(*cpu(20))
        assert watch.box.off(1) is None
        assert sum(watch(*cpu(81)) for _ in range(10)) == 1

    def test_hopping_around_the_limit(self, watch):
        """Also one that goes off at once."""
        at_once = [watch(*cpu(81 if i % 2 == 0 else 79, **{'for': "0"}), 30) for i in range(100)]
        assert at_once == [True] + [False] * 99 and watch.box.off(1)

    def test_looked_at_twice_a_minute(self, watch):
        assert watch(*cpu(79, **{'for': "0"})) is False
        assert watch(*cpu(81, **{'for': "0"}), 29) is False and watch(*cpu(81, **{'for': "0"}), 1) is True

    def test_gone_is_neither(self, watch):
        """A NAS that is off for the night is no alarm, and doesn't end one."""
        for _ in range(4):
            watch(*cpu(81))
        watch(cpu()[0], {}, 8 * 3600)
        assert watch(*cpu(81)) is False and watch.box.off(1) is None
        for _ in range(5):
            watch(*cpu(81))
        assert watch.box.off(1)
        watch(cpu()[0], {}, 8 * 3600)
        assert watch.box.off(1) and not watch(*cpu(81))

    def test_no_answer_for_a_day(self, watch):
        for _ in range(23):
            watch(cpu()[0], {}, 3600)
        assert not watch.box.blind(1)
        watch(cpu()[0], {}, 3600)
        watch(cpu()[0], {}, 3600)
        assert watch.box.blind(1)
        watch(*cpu(20))
        assert not watch.box.blind(1)

    def test_a_dashboard_that_was_off_is_no_blind_order(self, watch):
        watch(cpu()[0], {})
        watch.now += 3 * 86400
        watch.box = Orders(watch.path, lambda: watch.now)
        watch(cpu()[0], {})
        assert not watch.box.blind(1)
        watch(cpu()[0], {}, 700)
        assert watch.box.blind(1)

    def test_waiting_for_a_yes_is_not_blind(self, watch):
        for _ in range(60):
            watch(*counting(state='asks'), 3600)
        assert not watch.box.blind(1)

    def test_paused_or_changed(self, watch):
        for _ in range(6):
            watch(*cpu(81))
        assert watch.box.off(1)
        watch(*cpu(81, paused=True))
        assert watch.box.off(1) is None
        assert sum(watch(*cpu(81)) for _ in range(8)) == 1
        watch(*cpu(81, **{'for': "10m"}))
        assert watch.box.off(1) is None
        assert sum(watch(*cpu(81, **{'for': "10m"})) for _ in range(12)) == 1
        watch(*cpu(81, name="Another name", loud=True, **{'for': "10m"}))
        assert watch.box.off(1)                     # The rule is the same

    def test_over_a_restart(self, watch):
        for _ in range(6):
            watch(*cpu(81))
        since = watch.box.off(1)
        watch.box = Orders(watch.path, lambda: watch.now)
        assert not any(watch(*cpu(81)) for _ in range(20)) and watch.box.off(1) == since

    def test_the_file(self, watch, caplog):
        order, data = counting("0 giraffes")
        assert watch(order, data)
        text = open(watch.path).read()
        assert "giraffe" not in text and "Backups" not in text and os.stat(watch.path).st_mode & 0o777 == 0o600
        for broken in ('{"1": "giraffe"}', "[giraffe", '[1]', '{"1": {"print": 1, "off": "x", "blind": null}}'):
            with open(watch.path, 'w') as f:
                f.write(broken)
            assert Orders(watch.path).off(1) is None
        assert "giraffe" not in caplog.text and "Could not read" in caplog.text

    def test_one_that_cannot_be_kept_still_goes_off(self, tmp_path):
        box = Orders(str(tmp_path / 'file' / 'o.json'), lambda: 1e9)
        (tmp_path / 'file').write_text("")
        assert box.look([counting("0")[0]], counting("0")[1])


BUSY = {"name": "The processor is busy", "read": "cpu", "when": "over 60", "for": "0"}
BACKUP = {"name": "No new backup", "command": COUNT, "folders": ["/mnt/nas/Backups"], "every": "1h", "when": "under 1"}
BACKUP_ASK = Ask(COUNT, ("/mnt/nas/Backups",), 3600)


@pytest.fixture
def app(qapp, tmp_path):
    window = make_app(tmp_path)
    window.assistant.errands._agent = lambda: None
    window.spoken = []
    window.voice.say = lambda text, *_: window.spoken.append(text)
    window.at = [time.time()]
    window.orders._clock = lambda: window.at[0]
    now(window)
    return window


def now(app, later=60, **data):
    """A next snapshot."""
    app.at[0] += later
    app.update_ui(snapshot(**{'no_commands': "", 'outputs': {}, **data}))
    QApplication.processEvents()


def run(app, *line):
    return app.commands.run([w if isinstance(w, str) else json.dumps(w) for w in line])


def add(app, entry):
    found = run(app, "order", "add", entry)
    assert found['ok'], found['text']
    return orders.read(app.config.get_nested('assistant', 'orders'))[-1].id


class TestBeingTold:
    def test_quietly_on_home(self, app):
        add(app, BUSY)
        now(app)
        assert not app.attention.all()
        now(app, cpu=70)
        found = app._last_data['remark']
        assert found['text'] == "The processor is busy" and found['why'] == "Processor: over 60%. Now 70%." and found['tone'] == 'warn'
        assert app.home_page.headline.text() == "The processor is busy"
        assert app.spoken == [] and not app.notices.all() and "busy" in run(app, "remarks")['text']
        for _ in range(6):
            now(app)
        assert not app.attention.all()

    def test_loud(self, app):
        add(app, {**BUSY, "loud": True})
        app.darken()
        for _ in range(4):
            now(app, cpu=70)
        assert app.spoken == ["The processor is busy."] and [n.text for n in app.notices.all()] == ["The processor is busy"] and app._night_screen.lit
        app.assistant.show_night()
        assert not app._night_screen.news.missed
        for _ in range(6):
            now(app)
        assert "The processor is busy" in app._night_screen.news.missed[0]
        app.db.save_alert.assert_not_called()

    def test_two_loud_ones_both_light_up_the_dark(self, app):
        add(app, {**BUSY, "loud": True})
        add(app, {"name": "Much memory", "read": "ram", "when": "over 90", "for": "0", "loud": True})
        app.darken()
        now(app, cpu=70)
        lit = []
        app._night_screen.flare = lambda: lit.append(1)
        now(app, cpu=70, ram={'total': 1, 'available': 0, 'percent': 95})
        assert lit == [1]

    def test_also_with_remarks_off_and_past_the_three_a_day(self, app):
        app.attention._kept['told'] = {str(i): str(date.today()) for i in range(3)}
        app.config.set_nested('assistant', 'remarks', value=False)
        add(app, BUSY)
        now(app, cpu=70)
        assert [r.text for r in app.attention.all()] == ["The processor is busy"]

    def test_not_now_and_stop_watching(self, app, monkeypatch):
        number, choice = add(app, BUSY), ['later']
        now(app, cpu=70)
        monkeypatch.setattr('assistant.RemarkDialog.choose', lambda self: choice[0])
        app.assistant.open_remark()
        now(app, cpu=70)
        assert not app.attention.all()
        app.attention._kept['away'].clear()
        now(app, cpu=70)
        choice[0] = 'never'
        app.assistant.open_remark()
        now(app, cpu=70)
        assert not app.attention.all() and orders.read(app.config.get_nested('assistant', 'orders'))[0].paused
        assert run(app, "undo")['ok'] and number == 1
        now(app, cpu=70)
        assert app.attention.all()

    def test_cannot_tell_any_more(self, app):
        add(app, {"name": "Room is short", "read": "disk-free /", "when": "under 5 GB", "loud": True})
        for _ in range(26):
            now(app, 3600, disk_detailed=[])
        assert [r.text for r in app.attention.all()] == ["I can't check “Room is short” any more"] and app.spoken == []
        now(app)
        assert not app.attention.all()

    def test_in_the_briefing(self, app):
        add(app, BUSY)
        now(app, cpu=70)
        brief = app.assistant._brief()
        assert brief['orders'] == ["The processor is busy"] and "The processor is busy." in briefing.spoken(brief, "", True)
        assert "The processor is busy" in briefing.question(brief, True)
        sheet = BriefingDialog(brief, "", app)
        assert "The processor is busy" in sheet.about()[1]

    def test_once_in_the_briefing_while_it_goes_on(self, app):
        add(app, {**BUSY, "loud": True})
        now(app, cpu=70)
        brief = app.assistant._brief()
        assert brief['orders'] == ["The processor is busy"] and not any("busy" in n for n in brief['night'])


class TestPrivate:
    """An agent never learns what an approved command said, nor that its order went off."""

    @pytest.fixture
    def off(self, app):
        app.approvals.allow(BACKUP_ASK)
        add(app, {**BACKUP, "loud": True})
        now(app, outputs={BACKUP_ASK: Value(lines=("0 giraffes",))})
        assert app._last_data['remark']['text'] == "No new backup" and "0 giraffes" in app._last_data['remark']['why']
        return app

    def told(self, app):
        """Everything an agent can get at."""
        brief = app.assistant._brief()
        found = [run(app, "remarks")['text'], run(app, "status")['text'], run(app, "order", "list")['text'], briefing.question(brief, True),
                 json.dumps(app.looking_at()), json.dumps(app.looking_at('home')), json.dumps(app.remote_state(), default=str)]
        for make in (lambda: RemarkDialog(app.attention.current, True, app), lambda: BriefingDialog(brief, "", app)):
            sheet = make()
            sheet.open()
            found.append(json.dumps(app.looking_at()))
            sheet.reject()
            QTest.qWait(300)
        return found

    def test_nothing_without_permission(self, off, caplog):
        app = off
        app.chat.may_read_calendar = lambda: True
        found = self.told(app)
        listed = found.pop(2)
        assert "No new backup" in listed and "kept private" in listed and "ent off" not in listed
        assert not any("giraffe" in f or "No new backup" in f for f in [*found, listed.replace("No new backup", "")])
        assert "giraffe" not in caplog.text
        app.db.save_alert.assert_not_called()

    def test_no_button_to_ask_about_it(self, off, monkeypatch):
        seen = []
        monkeypatch.setattr('assistant.RemarkDialog', lambda remark, can_ask, *_: seen.append(can_ask) or SimpleNamespace(choose=lambda: 'ask'))
        off.chat.agents, off.chat.may_read_calendar = {'x': 1}, lambda: True
        off.chat.send = lambda *_: seen.append("sent")
        off.assistant.open_remark()
        assert seen == [False]

    def test_with_permission(self, off):
        off.approvals.share(BACKUP_ASK, True)
        now(off, outputs={BACKUP_ASK: Value(lines=("0 giraffes",))})
        assert "0 giraffes" in run(off, "remarks")['text'] and "0 giraffes" in run(off, "order", "list")['text']
        assert "No new backup" in briefing.question(off.assistant._brief(), True)

    def test_a_failed_command_is_private_too(self, app):
        app.approvals.allow(BACKUP_ASK)
        add(app, BACKUP)
        for _ in range(26):
            now(app, 3600, outputs={BACKUP_ASK: Value(state='broke', text="It failed (2)", lines=("giraffe",))})
        assert "any more" in app.attention.current.text and "point out" in run(app, "remarks")['text']
        assert "failed" not in run(app, "order", "list")['text']


class TestCommands:
    def test_from_adding_to_removing(self, app):
        found = run(app, "order", "add", BUSY)
        assert found['ok'] and "Processor: over 60%" in found['text'] and "allow" not in found['text']
        now(app, cpu=70)
        listed = run(app, "orders")
        assert "1  The processor is busy" in listed['text'] and "70%" in listed['text'] and "Went off" in listed['text']
        assert listed['data'][0]['name'] == "The processor is busy" and listed['data'][0]['describe']['read'] == "cpu"
        assert run(app, "order", "change", "1", {**BUSY, "when": "over 95"})['ok'] and "over 95%" in run(app, "order", "list")['text']
        assert run(app, "order", "pause", "1")['ok'] and "Paused" in run(app, "order", "list")['text']
        assert run(app, "order", "pause", "1", "off")['ok'] and "Paused" not in run(app, "order", "list")['text']
        assert run(app, "order", "remove", "1")['ok'] and "no orders" in run(app, "order", "list")['text']
        for _ in range(5):
            assert run(app, "undo")['ok']
        assert not app.config.get_nested('assistant', 'orders')

    def test_what_is_refused(self, app):
        add(app, BUSY)
        assert not run(app, "order", "add", {**BUSY, "name": "the PROCESSOR is busy"})['ok']
        assert run(app, "order", "change", "1", BUSY)['ok']               # Its own name is fine
        for line in (["change", "7", BUSY], ["pause", "x"], ["remove", "0"], ["remove", "-1"], ["pause", "1", "maybe"], ["allow", "1", "x"], ["nope"]):
            assert not run(app, "order", *line)['ok'], line
        for i in range(9):
            add(app, {**BUSY, "name": f"Number {i}"})
        assert "10" in run(app, "order", "add", {**BUSY, "name": "One more"})['text']

    def test_commands_count_with_those_on_views(self, app):
        blocks = [{"type": "text", "command": f"echo {i}"} for i in range(7)]
        assert run(app, "view", "make", {"name": "Much", "blocks": blocks})['ok']
        add(app, BACKUP)
        assert "8 commands" in run(app, "order", "add", {**BACKUP, "name": "Two", "command": "id", "folders": []})['text']
        assert run(app, "order", "add", {**BACKUP, "name": "Same command"})['ok']
        assert not run(app, "view", "change", "much", {"name": "Much", "blocks": [*blocks, {"type": "text", "command": "id"}]})['ok']

    def test_rules(self, app):
        text = run(app, "order", "rules")['text']
        assert "logins" not in text and "cpu" in text and "/bin/sh" in text
        for line in text.splitlines()[1:3]:
            entry = json.loads(line)
            assert check(json.dumps(entry), {**DATA}) if 'read' in entry else entry['command']

    def test_what_an_agent_needs_a_yes_for(self, app):
        needs = lambda *line: app.commands.needs_yes(list(line))
        assert not needs("order", "add", "{}") and not needs("order", "list") and not needs("order", "rules")
        assert all(needs("order", *line) for line in (("change", "1", "{}"), ("pause", "1"), ("remove", "1"), ("allow", "1", "x")))
        add(app, BUSY)
        assert app.commands.undo_needs_person(["undo"])
        run(app, "order", "pause", "1")
        assert app.commands.undo_needs_person(["undo"])

    def test_hand_made_nonsense(self, app):
        app.config.set_nested('assistant', 'orders', value=[5, {'id': 2, 'name': "Broken", 'read': "zz"}, {'id': 3, **BUSY}])
        now(app, cpu=70)
        assert [r.text for r in app.attention.all()] == ["The processor is busy"]
        text = run(app, "order", "list")['text']
        assert "doesn't work any more" in text and run(app, "order", "remove", "2")['ok'] and add(app, {**BUSY, "name": "New"}) == 4


class TestTheYes:
    def test_waits_and_runs(self, app):
        found = run(app, "order", "add", BACKUP)['text']
        assert f"order allow 1 {mark([BACKUP_ASK])}" in found
        now(app, outputs={BACKUP_ASK: Value(state='asks')})
        assert "Waits" in run(app, "order", "list")['text'] and not app.attention.all()
        assert COUNT in run(app, "order", "allow", "1", "wrong")['text'] and not app.approvals.allowed(BACKUP_ASK)
        assert run(app, "order", "allow", "1", mark([BACKUP_ASK]))['ok'] and app.approvals.allowed(BACKUP_ASK)
        assert "Nothing" in run(app, "order", "allow", "1", mark([BACKUP_ASK]))['text']

    def test_changed_while_the_question_was_open(self, app, monkeypatch):
        monkeypatch.setattr('commands.watching.mark', lambda _asks: "same")
        add(app, BACKUP)
        words = ["order", "allow", "1", "same"]
        shown = app.commands.to_read(words)
        assert shown == [BACKUP_ASK]
        run(app, "order", "change", "1", {**BACKUP, "command": "id"})
        assert not app.commands.run_as_shown(words, shown)['ok']
        assert not app.approvals.allowed(BACKUP_ASK) and not app.approvals.allowed(Ask("id", ("/mnt/nas/Backups",), 3600))

    def test_a_no_stays_a_no(self, app):
        add(app, BACKUP)
        words = ["order", "allow", "1", mark([BACKUP_ASK])]
        app.commands.said_no(app.commands.to_read(words))
        with pytest.raises(Refused, match="said no"):
            app.commands.to_read(words)


class TestSheets:
    LONG = {**BACKUP, "name": "W" * 60, "command": "x" * 200}

    def test_the_list(self, app):
        from ui.dialogs import OrdersDialog
        empty = OrdersDialog(app, app)
        assert not empty.empty.isHidden() and not empty.rows
        add(app, BUSY)
        add(app, BACKUP)
        empty.follow()
        assert empty.empty.isHidden() and len(empty.rows) == 2
        now(app, cpu=70, outputs={BACKUP_ASK: Value(state='asks')})
        empty.fill()
        texts = [w.text() for w in empty.container.findChildren(QLabel)]
        assert "The processor is busy" in texts and "70%" in texts and "Waits for your yes" in texts
        assert not hasattr(empty, 'about')                  # An agent hears of the page under it

    def test_tones(self, app):
        from ui.dialogs.orders import standing
        add(app, BUSY)
        order = lambda: app.standing_orders()[0]
        now(app)
        assert standing(app, order()) == ('rise', "23%")
        now(app, cpu=70)
        assert standing(app, order()) == ('warn', "70%")
        run(app, "order", "pause", "1")
        assert standing(app, order()) == ('dim', "Paused")
        app.config.set_nested('assistant', 'orders', value=[{'id': 1}])
        assert standing(app, order())[0] == 'warn'

    def test_one_of_them(self, app, monkeypatch):
        from ui.dialogs import OrderDialog
        add(app, BACKUP)
        sheet, seen = OrderDialog(app, 1, app), []
        sheet.open()
        sheet.loud.setChecked(True)
        assert app.standing_orders()[0].loud
        sheet.pause.setChecked(True)
        assert app.standing_orders()[0].paused and app.standing_orders()[0].loud
        run(app, "undo")
        assert not sheet.pause.isChecked()                  # It follows
        monkeypatch.setattr(app.sheets, 'command', seen.append)
        sheet.read.click()
        assert seen == [BACKUP_ASK]
        monkeypatch.setattr('ui.dialogs.orders.ask', lambda *_args, **_more: False)
        sheet.gone.click()
        assert app.standing_orders()
        monkeypatch.setattr('ui.dialogs.orders.ask', lambda *_args, **_more: True)
        sheet.gone.click()
        assert not app.standing_orders()

    def test_loud_while_what_it_is_about_is_gone(self, app):
        add(app, {"name": "Room is short", "read": "disk-free /", "when": "under 5 GB"})
        now(app, disk_detailed=[])
        assert run(app, "order", "loud", "1")['ok'] and app.standing_orders()[0].loud
        assert run(app, "order", "loud", "1", "off")['ok'] and not app.standing_orders()[0].loud
        assert app.commands.needs_yes(["order", "loud", "1"])

    def test_ways_in(self, app, monkeypatch):
        opened = []
        monkeypatch.setattr('assistant.OrdersDialog', lambda *_: SimpleNamespace(exec=lambda: opened.append("all")))
        monkeypatch.setattr('assistant.OrderDialog', lambda _app, number, _parent: SimpleNamespace(exec=lambda: opened.append(number)))
        add(app, BUSY)
        now(app, cpu=70)
        monkeypatch.setattr('assistant.RemarkDialog.choose', lambda self: 'show')
        app.assistant.open_remark()
        memory = MemoryDialog(app.memory, app.attention, app)
        memory.orders_wanted.connect(app.assistant.open_orders)
        memory.orders.click()
        assert opened == [1, "all"]


class TestFromTheReview:
    def test_forbidding_it_on_a_page_needs_a_yes_too(self, app):
        """The same command on a page shares its yes: without it the order would be silent."""
        add(app, BACKUP)
        app.approvals.allow(BACKUP_ASK, Ask("id"))
        for name, command in (("Mine", BACKUP), ("Other", {"command": "id"})):
            block = {"type": "text", **{k: v for k, v in command.items() if k in ("command", "folders", "every")}}
            assert run(app, "view", "make", {"name": name, "blocks": [block]})['ok']
        assert app.commands.needs_yes(["VIEW", "forbid", "mine"]) and not app.commands.needs_yes(["view", "forbid", "other"])
        assert "No new backup" in app.commands.about(["view", "forbid", "mine"])

    def test_another_rule_is_not_put_away(self, app):
        add(app, BUSY)
        now(app, cpu=70)
        app.attention.put_away("order:1")
        now(app, cpu=70)
        assert not app.attention.all()
        run(app, "order", "loud", "1")
        now(app, cpu=70)
        assert not app.attention.all()                       # Still the same rule
        run(app, "order", "change", "1", {**BUSY, "name": "Busier", "when": "over 65"})
        now(app, cpu=70)
        assert [r.text for r in app.attention.all()] == ["Busier"]

    def test_nothing_of_it_over_the_lock(self, app):
        app.lock_screen.open()
        add(app, {**BUSY, "loud": True})
        now(app, cpu=70)
        assert app.spoken and "busy" not in app.spoken[0] and "busy" not in app.alert_overlay._now[0]
        assert [n.text for n in app.notices.all()] == ["The processor is busy"]
        app.darken()
        app.assistant.hear("ORDER: The processor is busy")
        app.assistant.show_night()
        news = app._night_screen.news
        assert news.tone == 'warn' and "busy" not in str(news) and "70" not in news.under
        for _ in range(6):
            now(app)
        app.assistant.show_night()
        assert app._night_screen.news.missed and "busy" not in str(app._night_screen.news.missed)

    def test_no_yes_any_more(self, app):
        app.approvals.allow(BACKUP_ASK)
        add(app, BACKUP)
        now(app, outputs={BACKUP_ASK: Value(lines=("0",))})
        assert app.attention.all()
        now(app, outputs={BACKUP_ASK: Value(state='asks')})
        assert not app.attention.all()

    def test_not_now_also_holds_for_the_voice(self, app):
        add(app, {**BUSY, "loud": True})
        now(app, cpu=70)
        app.attention.put_away("order:1")
        for _ in range(6):
            now(app)
        app.spoken.clear()
        app.assistant._spoken.clear()
        now(app, cpu=70)
        assert app.orders.off(1) and not app.spoken and len(app.notices.all()) == 1
