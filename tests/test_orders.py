"""Standing orders: the rule, watching, being told, the commands, and that what a command says stays private."""
import json
import os

import pytest

import orders
from approved import Ask
from orders import Orders, amount, asks, check, judge, shown, wanted, words
from pagebook import Refused
from readings import Value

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
        assert words(made(read="disk-free /mnt/nas", when="under 500 GB", **{'for': "1h"})) == "Free on /mnt/nas: under 500.0 GB for 1 h"
        assert words(made(read="container jellyfin", when="is not running", loud=True)) == "jellyfin: not “running” for 5 min, aloud"
        assert words(counting()[0]) == "A command: under 1, every 1 h"
        assert words(made(read="failed-services", when="is not empty", **{'for': "0"})) == "Failed services: not empty"
        assert shown(*cpu(91)) == "91%" and shown(*counting("3", "4")) == "3" and shown(*counting()) == "nothing"
        assert shown(*counting(state='asks')) == "Waiting for your yes"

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
